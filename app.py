import ctypes
import datetime
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from typing import Dict, List, Optional, Tuple

from pdf_parser import FileParseResult, ShipmentRecord, parse_pdf_file
from excel_io import (
    export_final_reconciliation,
    export_scan_log_to_excel,
    load_records_from_excel,
    save_records_to_excel,
    search_in_archive,
)
from scanner_com import ComScanner, list_available_ports
from sessions import ReconciliationSession, SessionManager, format_short_dt


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


FONT_UI = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
FONT_MONO = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"


def _register_bundled_fonts() -> None:
    fonts_dir = resource_path(os.path.join("assets", "fonts"))
    if not os.path.isdir(fonts_dir):
        return
    if sys.platform.startswith("win"):
        try:
            gdi32 = ctypes.windll.gdi32
            for fname in os.listdir(fonts_dir):
                if fname.lower().endswith((".ttf", ".otf")):
                    fpath = os.path.join(fonts_dir, fname)
                    gdi32.AddFontResourceExW(fpath, 0x10, 0)  # FR_PRIVATE
        except Exception:
            pass


def _resolve_fonts(root: tk.Tk) -> Tuple[str, str]:
    try:
        available = set(tkfont.families(root))
    except Exception:
        return FONT_UI, FONT_MONO

    ui_font = FONT_UI
    for candidate in ("Open Sans", "Segoe UI", "DejaVu Sans"):
        if candidate in available:
            ui_font = candidate
            break

    mono_font = FONT_MONO
    for candidate in ("giper IBM Plex Mono", "IBM Plex Mono", "Consolas", "DejaVu Sans Mono"):
        if candidate in available:
            mono_font = candidate
            break

    return ui_font, mono_font

# Палитра giper.fm
THEME = {
    "bg_page": "#F0F4F7",
    "bg_card": "#FFFFFF",
    "bg_dark": "#1F1F1F",
    "bg_dark_elevated": "#2C2C2C",
    "bg_subtle": "#F4F6F8",
    "border": "#DCE1E7",
    "text_primary": "#1F1F1F",
    "text_secondary": "#626262",
    "text_muted": "#828282",
    "blue": "#0A18EB",
    "blue_hover": "#0619F5",
    "lime": "#D7FD61",
    "lime_hover": "#C8F04A",
    "magenta": "#EA339A",
    "ok_bg": "#ECF9DF",
    "ok_fg": "#1B5E20",
    "ok_stripe": "#2E7D32",
    "warn_bg": "#FFF8E1",
    "warn_fg": "#856404",
    "warn_stripe": "#D97706",
    "err_bg": "#FFEBEE",
    "err_fg": "#B71C1C",
    "err_stripe": "#C62828",
    "info_bg": "#EAEFFF",
    "info_fg": "#0A18EB",
    "info_stripe": "#0A18EB",
    "neutral_bg": "#F4F6F8",
    "neutral_fg": "#1F1F1F",
    "neutral_stripe": "#CECECE",
}


def open_file_in_os(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class TkScannerApp:
    def __init__(self, root: tk.Tk) -> None:
        global FONT_UI, FONT_MONO
        self.root = root
        _register_bundled_fonts()
        FONT_UI, FONT_MONO = _resolve_fonts(self.root)
        self.root.title("giper.fm — Проверка актов ТК и сканер ШК")
        self.root.geometry("1240x860")
        self.root.minsize(1040, 720)
        self._logo_img: Optional[tk.PhotoImage] = None
        self._icon_img: Optional[tk.PhotoImage] = None
        self._widget_imgs: Dict[str, object] = {}
        self._apply_window_icon()

        self.app_dir = get_app_dir()
        self.archive_dir = os.path.join(self.app_dir, "archive")
        os.makedirs(self.archive_dir, exist_ok=True)
        self.session_mgr = SessionManager(os.path.join(self.app_dir, "sessions"))
        self.current_session: Optional[ReconciliationSession] = None
        self.show_closed_var = tk.BooleanVar(value=False)

        self.records: List[ShipmentRecord] = []
        self.current_dataset_path: Optional[str] = None
        self.file_paths_by_iid: Dict[str, str] = {}
        self.scan_log: List[dict] = []

        self.index_tk: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}
        self.index_our: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}
        self.index_cust: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}

        self.test_mode = tk.BooleanVar(value=False)
        self.search_archive_var = tk.BooleanVar(value=False)
        self.search_mode_var = tk.StringVar(value="partial")  # "partial" | "exact"
        self.reverse_view_var = tk.BooleanVar(value=False)
        self.dalli_scanned_places: Dict[int, set] = {}
        self.manual_code_var = tk.StringVar()
        self.port_var = tk.StringVar()

        self.scanner = ComScanner(
            on_scan=lambda code: self.root.after(0, self._handle_scan, code),
            on_error=lambda err: self.root.after(0, self._handle_scanner_error, err),
        )

        self._configure_style()
        self._build_ui()
        self._refresh_ports(auto_connect=True)
        self._restore_sessions()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_window_icon(self) -> None:
        ico_path = resource_path(os.path.join("assets", "icon.ico"))
        png_path = resource_path(os.path.join("assets", "icon.png"))
        if sys.platform.startswith("win") and os.path.exists(ico_path):
            try:
                self.root.iconbitmap(ico_path)
            except Exception:
                pass
        if os.path.exists(png_path):
            try:
                self._icon_img = tk.PhotoImage(file=png_path)
                self.root.iconphoto(True, self._icon_img)
            except Exception:
                pass

    def _install_custom_indicators(self, style: ttk.Style) -> None:
        """Создаёт сглаженные чекбоксы и радиокнопки в стиле giper.fm."""
        try:
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return

        t = THEME
        s = 32  # 2x supersampling -> 16x16

        def _make_check(bg: str, border: str, check_col: Optional[str]) -> "ImageTk.PhotoImage":
            im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([2, 2, s - 3, s - 3], radius=7, fill=bg, outline=border, width=3)
            if check_col:
                d.line([(8, 17), (14, 23), (24, 10)], fill=check_col, width=4, joint="curve")
            return ImageTk.PhotoImage(im.resize((16, 16), Image.LANCZOS))

        def _make_radio(bg: str, border: str, dot_col: Optional[str], ring_fill: Optional[str] = None) -> "ImageTk.PhotoImage":
            im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.ellipse([2, 2, s - 3, s - 3], fill=ring_fill or bg, outline=border, width=3)
            if dot_col:
                d.ellipse([10, 10, s - 11, s - 11], fill=dot_col)
            return ImageTk.PhotoImage(im.resize((16, 16), Image.LANCZOS))

        imgs = {
            "chk_off": _make_check("#FFFFFF", "#BFC6CF", None),
            "chk_off_h": _make_check("#FFFFFF", t["blue"], None),
            "chk_on": _make_check(t["blue"], t["blue"], "#FFFFFF"),
            "chk_on_h": _make_check(t["blue_hover"], t["blue_hover"], "#FFFFFF"),
            "dchk_off": _make_check("#2C2C2C", "#6B7280", None),
            "dchk_off_h": _make_check("#363636", t["lime"], None),
            "dchk_on": _make_check(t["lime"], t["lime"], t["text_primary"]),
            "dchk_on_h": _make_check(t["lime_hover"], t["lime_hover"], t["text_primary"]),
            "rad_off": _make_radio("#FFFFFF", "#BFC6CF", None),
            "rad_off_h": _make_radio("#FFFFFF", t["blue"], None),
            "rad_on": _make_radio(t["blue"], t["blue"], "#FFFFFF", ring_fill=t["blue"]),
            "rad_on_h": _make_radio(t["blue_hover"], t["blue_hover"], "#FFFFFF", ring_fill=t["blue_hover"]),
        }
        self._widget_imgs.update(imgs)

        if "GiperCheck.indicator" not in style.element_names():
            style.element_create(
                "GiperCheck.indicator", "image", imgs["chk_off"],
                ("selected", "active", imgs["chk_on_h"]),
                ("selected", imgs["chk_on"]),
                ("active", imgs["chk_off_h"]),
                sticky="w", padding=(0, 0, 6, 0),
            )
        style.layout("TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("GiperCheck.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

        if "GiperDarkCheck.indicator" not in style.element_names():
            style.element_create(
                "GiperDarkCheck.indicator", "image", imgs["dchk_off"],
                ("selected", "active", imgs["dchk_on_h"]),
                ("selected", imgs["dchk_on"]),
                ("active", imgs["dchk_off_h"]),
                sticky="w", padding=(0, 0, 6, 0),
            )
        style.layout("Dark.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("GiperDarkCheck.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

        if "GiperRadio.indicator" not in style.element_names():
            style.element_create(
                "GiperRadio.indicator", "image", imgs["rad_off"],
                ("selected", "active", imgs["rad_on_h"]),
                ("selected", imgs["rad_on"]),
                ("active", imgs["rad_off_h"]),
                sticky="w", padding=(0, 0, 6, 0),
            )
        style.layout("TRadiobutton", [
            ("Radiobutton.padding", {"sticky": "nswe", "children": [
                ("GiperRadio.indicator", {"side": "left", "sticky": ""}),
                ("Radiobutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        t = THEME
        self.root.configure(bg=t["bg_page"])
        self._install_custom_indicators(style)

        style.configure("TFrame", background=t["bg_page"])
        style.configure("Card.TFrame", background=t["bg_card"])
        style.configure("Dark.TFrame", background=t["bg_dark"])

        style.configure("TLabel", background=t["bg_card"], foreground=t["text_primary"], font=(FONT_UI, 9))
        style.configure("Muted.TLabel", background=t["bg_card"], foreground=t["text_secondary"], font=(FONT_UI, 9))
        style.configure("CardTitle.TLabel", background=t["bg_card"], foreground=t["text_primary"], font=(FONT_UI, 10, "bold"))
        style.configure("PageFooter.TLabel", background=t["bg_page"], foreground=t["text_muted"], font=(FONT_UI, 8))

        style.configure("TCheckbutton", background=t["bg_card"], foreground=t["text_primary"], font=(FONT_UI, 9), padding=(2, 2))
        style.map("TCheckbutton", background=[("active", t["bg_card"])])
        style.configure("Dark.TCheckbutton", background=t["bg_dark"], foreground="#E5E7EB", font=(FONT_UI, 9), padding=(2, 2))
        style.map("Dark.TCheckbutton", background=[("active", t["bg_dark"])], foreground=[("active", "#FFFFFF")])

        style.configure("TRadiobutton", background=t["bg_card"], foreground=t["text_primary"], font=(FONT_UI, 9), padding=(2, 2))
        style.map("TRadiobutton", background=[("active", t["bg_card"])])

        style.configure(
            "Dark.TCombobox",
            fieldbackground=t["bg_dark_elevated"],
            background="#3A3A3A",
            foreground="#FFFFFF",
            arrowcolor=t["lime"],
            bordercolor="#3F3F46",
            lightcolor="#3F3F46",
            darkcolor="#3F3F46",
            padding=(6, 4),
            font=(FONT_UI, 9),
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", t["bg_dark_elevated"])],
            foreground=[("readonly", "#FFFFFF")],
            selectbackground=[("readonly", t["bg_dark_elevated"])],
            selectforeground=[("readonly", "#FFFFFF")],
        )
        self.root.option_add("*TCombobox*Listbox.background", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.foreground", t["text_primary"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", t["blue"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.font", (FONT_UI, 9))

        style.configure(
            "Vertical.TScrollbar",
            troughcolor=t["bg_page"],
            background="#CBD2D9",
            arrowcolor=t["text_secondary"],
            bordercolor=t["bg_page"],
            lightcolor="#CBD2D9",
            darkcolor="#CBD2D9",
            relief="flat",
            width=10,
        )
        style.map("Vertical.TScrollbar", background=[("active", "#9AA5B1")])

        style.configure(
            "TButton",
            font=(FONT_UI, 9),
            padding=(10, 5),
            background=t["bg_subtle"],
            foreground=t["text_primary"],
            bordercolor=t["border"],
            focusthickness=0,
            relief="flat",
        )
        style.map(
            "TButton",
            background=[("active", "#E4E8EE"), ("pressed", "#D9DFE7")],
        )

        style.configure(
            "Accent.TButton",
            font=(FONT_UI, 9, "bold"),
            padding=(12, 5),
            background=t["blue"],
            foreground="#FFFFFF",
            bordercolor=t["blue"],
            focusthickness=0,
            relief="flat",
        )
        style.map(
            "Accent.TButton",
            background=[("active", t["blue_hover"]), ("pressed", "#0512C4")],
            foreground=[("active", "#FFFFFF")],
        )

        style.configure(
            "Dark.TButton",
            font=(FONT_UI, 9),
            padding=(9, 4),
            background=t["bg_dark_elevated"],
            foreground="#F3F4F6",
            bordercolor="#3F3F46",
            focusthickness=0,
            relief="flat",
        )
        style.map(
            "Dark.TButton",
            background=[("active", "#3A3A3A")],
            foreground=[("active", "#FFFFFF")],
        )

        style.configure(
            "Lime.TButton",
            font=(FONT_UI, 9, "bold"),
            padding=(10, 4),
            background=t["lime"],
            foreground=t["text_primary"],
            bordercolor=t["lime"],
            focusthickness=0,
            relief="flat",
        )
        style.map(
            "Lime.TButton",
            background=[("active", t["lime_hover"])],
        )

        style.configure(
            "Treeview",
            rowheight=25,
            font=(FONT_UI, 9),
            background=t["bg_card"],
            fieldbackground=t["bg_card"],
            foreground=t["text_primary"],
            bordercolor=t["border"],
        )
        style.map(
            "Treeview",
            background=[("selected", t["blue"])],
            foreground=[("selected", "#FFFFFF")],
        )
        style.configure(
            "Treeview.Heading",
            font=(FONT_UI, 9, "bold"),
            background=t["bg_subtle"],
            foreground=t["text_primary"],
            bordercolor=t["border"],
            relief="flat",
            padding=(6, 5),
        )
        style.map("Treeview.Heading", background=[("active", "#E5EAF0")])

        style.configure(
            "Giper.Horizontal.TProgressbar",
            troughcolor=t["bg_subtle"],
            background=t["blue"],
            bordercolor=t["border"],
            thickness=8,
        )

    def _make_card(self, parent: tk.Widget, title: str, subtitle: str = "") -> Tuple[tk.Frame, tk.Frame]:
        t = THEME
        outer = tk.Frame(
            parent,
            bg=t["bg_card"],
            highlightbackground=t["border"],
            highlightthickness=1,
            bd=0,
        )
        hdr = tk.Frame(outer, bg=t["bg_card"])
        hdr.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(
            hdr, text=title, bg=t["bg_card"], fg=t["text_primary"],
            font=(FONT_UI, 10, "bold"),
        ).pack(side="left")
        if subtitle:
            tk.Label(
                hdr, text=subtitle, bg=t["bg_card"], fg=t["text_muted"],
                font=(FONT_UI, 8),
            ).pack(side="left", padx=(8, 0))
        body = tk.Frame(outer, bg=t["bg_card"])
        body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        return outer, body

    def _build_ui(self) -> None:
        t = THEME

        # === Верхняя брендированная панель giper.fm + сканер ===
        header = tk.Frame(self.root, bg=t["bg_dark"], height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        brand_box = tk.Frame(header, bg=t["bg_dark"])
        brand_box.pack(side="left", padx=14, pady=8)

        logo_path = resource_path(os.path.join("assets", "logo_light.png"))
        if os.path.exists(logo_path):
            try:
                self._logo_img = tk.PhotoImage(file=logo_path).subsample(2, 2)
                tk.Label(brand_box, image=self._logo_img, bg=t["bg_dark"], bd=0).pack(side="left")
            except Exception:
                self._logo_img = None
        if self._logo_img is None:
            tk.Label(
                brand_box, text="giper.fm", bg=t["bg_dark"], fg="#FFFFFF",
                font=(FONT_UI, 15, "bold"),
            ).pack(side="left")

        tk.Frame(brand_box, bg="#3F3F46", width=1, height=24).pack(side="left", padx=12)
        tk.Label(
            brand_box, text="TK SCANNER", bg=t["lime"], fg=t["text_primary"],
            font=(FONT_UI, 8, "bold"), padx=7, pady=2,
        ).pack(side="left")
        tk.Label(
            brand_box, text="Сверка актов ТК", bg=t["bg_dark"], fg="#D1D5DB",
            font=(FONT_UI, 10),
        ).pack(side="left", padx=(8, 0))

        # Правая часть шапки: COM-сканер
        scan_bar = tk.Frame(header, bg=t["bg_dark"])
        scan_bar.pack(side="right", padx=14, pady=8)

        ttk.Checkbutton(
            scan_bar,
            text="Тест сканера",
            variable=self.test_mode,
            style="Dark.TCheckbutton",
        ).pack(side="right", padx=(10, 0))

        self.lbl_port_status = tk.Label(
            scan_bar, text="● Отключен", bg=t["bg_dark"], fg="#9CA3AF",
            font=(FONT_UI, 9, "bold"),
        )
        self.lbl_port_status.pack(side="right", padx=(10, 6))

        self.btn_connect = ttk.Button(
            scan_bar, text="Подключить", style="Lime.TButton", command=self._toggle_connect,
        )
        self.btn_connect.pack(side="right", padx=4)

        ttk.Button(
            scan_bar, text="Обновить", style="Dark.TButton", command=lambda: self._refresh_ports(False),
        ).pack(side="right", padx=4)

        self.cmb_ports = ttk.Combobox(
            scan_bar, textvariable=self.port_var, width=11, state="readonly", style="Dark.TCombobox",
        )
        self.cmb_ports.pack(side="right", padx=4)

        tk.Label(
            scan_bar, text="COM-порт:", bg=t["bg_dark"], fg="#9CA3AF",
            font=(FONT_UI, 9),
        ).pack(side="right", padx=(0, 4))

        # === Основная область контента ===
        main_area = tk.Frame(self.root, bg=t["bg_page"])
        main_area.pack(fill="both", expand=True, padx=12, pady=10)
        main_area.columnconfigure(0, weight=1)
        main_area.rowconfigure(0, weight=0)
        main_area.rowconfigure(1, weight=1)
        main_area.rowconfigure(2, weight=0)

        # --- Верхний ряд (2 карточки: Сверки + Файлы текущей сверки) ---
        top_row = tk.Frame(main_area, bg=t["bg_page"])
        top_row.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        top_row.columnconfigure(0, weight=11, uniform="top_cards")
        top_row.columnconfigure(1, weight=9, uniform="top_cards")
        top_row.rowconfigure(0, weight=1)

        # Левая карточка: Сверки (сессии)
        card_sess, body_sess = self._make_card(
            top_row, "Сверки", "автосохранение после каждого скана"
        )
        card_sess.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        frm_sess_btns = tk.Frame(body_sess, bg=t["bg_card"])
        frm_sess_btns.pack(fill="x", pady=(0, 6))
        ttk.Button(frm_sess_btns, text="Продолжить", style="Accent.TButton", command=self._switch_to_selected_session).pack(side="left", padx=(0, 4))
        ttk.Button(frm_sess_btns, text="Закрыть", command=self._close_selected_session).pack(side="left", padx=2)
        ttk.Button(frm_sess_btns, text="Переоткрыть", command=self._reopen_selected_session).pack(side="left", padx=2)
        ttk.Button(frm_sess_btns, text="Удалить", command=self._delete_selected_session).pack(side="left", padx=2)
        ttk.Checkbutton(
            frm_sess_btns, text="Закрытые", variable=self.show_closed_var, command=self._refresh_sessions_view
        ).pack(side="right")

        frm_sess_tree = tk.Frame(body_sess, bg=t["bg_card"])
        frm_sess_tree.pack(fill="both", expand=True)

        cols_sess = ("active", "name", "tk", "date", "progress", "status", "updated")
        self.tree_sessions = ttk.Treeview(frm_sess_tree, columns=cols_sess, show="headings", height=4)
        for col, title, width, minw, anchor, stretch in (
            ("active", "", 26, 26, "center", False),
            ("name", "Сверка", 170, 120, "w", True),
            ("tk", "ТК", 66, 55, "center", False),
            ("date", "Дата", 74, 65, "center", False),
            ("progress", "Прогресс", 72, 65, "center", False),
            ("status", "Статус", 98, 80, "center", False),
            ("updated", "Обновлена", 80, 72, "center", False),
        ):
            self.tree_sessions.heading(col, text=title)
            self.tree_sessions.column(col, width=width, minwidth=minw, anchor=anchor, stretch=stretch)
        self.tree_sessions.tag_configure("current", background="#EAEFFF", foreground=t["blue"], font=(FONT_UI, 9, "bold"))
        self.tree_sessions.tag_configure("closed", foreground=t["text_muted"])
        self.tree_sessions.tag_configure("done", foreground=t["ok_fg"])
        sess_scroll = ttk.Scrollbar(frm_sess_tree, orient="vertical", command=self.tree_sessions.yview)
        self.tree_sessions.configure(yscrollcommand=sess_scroll.set)
        self.tree_sessions.pack(side="left", fill="both", expand=True)
        sess_scroll.pack(side="right", fill="y")
        self.tree_sessions.bind("<Double-1>", lambda _e: self._switch_to_selected_session())

        # Правая карточка: Акты ТК (PDF) и датасет (Excel)
        card_data, body_data = self._make_card(
            top_row, "Акты ТК и датасет", "PDF / Excel"
        )
        card_data.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        frm_btns = tk.Frame(body_data, bg=t["bg_card"])
        frm_btns.pack(fill="x", pady=(0, 6))
        ttk.Button(frm_btns, text="+ Загрузить PDF...", style="Accent.TButton", command=self._load_pdfs).pack(side="left", padx=(0, 4))
        ttk.Button(frm_btns, text="Открыть PDF", command=self._open_selected_pdf).pack(side="left", padx=2)
        ttk.Button(frm_btns, text="В Excel...", command=self._save_excel).pack(side="left", padx=2)
        ttk.Button(frm_btns, text="Из Excel...", command=self._load_excel).pack(side="left", padx=2)

        frm_files_tree = tk.Frame(body_data, bg=t["bg_card"])
        frm_files_tree.pack(fill="both", expand=True)

        cols_files = ("file", "tk", "date", "unique", "rows", "status")
        self.tree_files = ttk.Treeview(frm_files_tree, columns=cols_files, show="headings", height=3)
        file_headings = {
            "file": "Файл",
            "tk": "ТК",
            "date": "Дата",
            "unique": "Уник.",
            "rows": "Строк",
            "status": "Статус",
        }
        for col, title in file_headings.items():
            self.tree_files.heading(
                col,
                text=title,
                command=lambda c=col: self._sort_treeview(self.tree_files, c, False),
            )
        self.tree_files.column("file", width=150, minwidth=100, stretch=True)
        self.tree_files.column("tk", width=64, minwidth=50, anchor="center", stretch=False)
        self.tree_files.column("date", width=72, minwidth=65, anchor="center", stretch=False)
        self.tree_files.column("unique", width=48, minwidth=42, anchor="center", stretch=False)
        self.tree_files.column("rows", width=48, minwidth=42, anchor="center", stretch=False)
        self.tree_files.column("status", width=92, minwidth=70, stretch=True)
        files_scroll = ttk.Scrollbar(frm_files_tree, orient="vertical", command=self.tree_files.yview)
        self.tree_files.configure(yscrollcommand=files_scroll.set)
        self.tree_files.pack(side="left", fill="both", expand=True)
        files_scroll.pack(side="right", fill="y")
        self._bind_copy_and_menu(self.tree_files, is_files=True)

        frm_data_foot = tk.Frame(body_data, bg=t["bg_card"])
        frm_data_foot.pack(fill="x", pady=(6, 0))
        self.lbl_dataset_summary = ttk.Label(
            frm_data_foot,
            text="Датасет пуст. Загрузите PDF файлы или прошлый Excel.",
            font=(FONT_UI, 8, "bold"),
            foreground=t["text_secondary"],
        )
        self.lbl_dataset_summary.pack(side="left")
        ttk.Checkbutton(
            frm_data_foot,
            text="Искать в archive",
            variable=self.search_archive_var,
        ).pack(side="right")

        # --- Основная карточка: Сканирование и проверка ---
        card_check, body_check = self._make_card(
            main_area, "Сканирование и проверка", "введите ШК вручную или отсканируйте"
        )
        card_check.grid(row=1, column=0, sticky="nsew", pady=(0, 8))

        frm_controls = tk.Frame(body_check, bg=t["bg_card"])
        frm_controls.pack(fill="x", pady=(0, 8))
        frm_controls.columnconfigure(1, weight=1)

        # Ряд 0: поле ввода + Проверить + Выгрузить журнал
        ttk.Label(frm_controls, text="ШК / номер:").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 6))
        self.ent_manual = tk.Entry(
            frm_controls,
            textvariable=self.manual_code_var,
            font=(FONT_MONO, 11),
            bg="#FFFFFF",
            fg=t["text_primary"],
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=t["border"],
            highlightcolor=t["blue"],
        )
        self.ent_manual.grid(row=0, column=1, sticky="ew", padx=(0, 6), ipady=3, pady=(0, 6))
        self.ent_manual.bind("<Return>", lambda _e: self._on_manual_submit())
        self._bind_entry_clipboard(self.ent_manual)
        ttk.Button(
            frm_controls, text="Проверить", style="Accent.TButton", command=self._on_manual_submit
        ).grid(row=0, column=2, sticky="w", padx=(0, 12), pady=(0, 6))
        ttk.Button(
            frm_controls, text="Выгрузить журнал (.xlsx)...", command=self._export_log
        ).grid(row=0, column=3, sticky="e", pady=(0, 6))

        # Ряд 1: режим поиска + обратная сверка
        ttk.Label(frm_controls, text="Поиск:", style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8))
        frm_opts = tk.Frame(frm_controls, bg=t["bg_card"])
        frm_opts.grid(row=1, column=1, columnspan=3, sticky="w")
        ttk.Radiobutton(
            frm_opts, text="По части строки", variable=self.search_mode_var, value="partial"
        ).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(
            frm_opts, text="Целый номер", variable=self.search_mode_var, value="exact"
        ).pack(side="left", padx=(0, 18))
        ttk.Checkbutton(
            frm_opts,
            text="Обратная сверка (показать весь датасет)",
            variable=self.reverse_view_var,
            command=self._refresh_history_view,
        ).pack(side="left")

        # Баннер результата с левой цветной полосой
        frm_banner_row = tk.Frame(body_check, bg=t["bg_card"])
        frm_banner_row.pack(fill="x", pady=(0, 8))
        frm_banner_row.columnconfigure(0, weight=1)

        self._banner_box = tk.Frame(
            frm_banner_row,
            bg=t["neutral_bg"],
            highlightbackground=t["border"],
            highlightthickness=1,
        )
        self._banner_box.grid(row=0, column=0, sticky="nsew")

        self._banner_stripe = tk.Frame(self._banner_box, bg=t["neutral_stripe"], width=5)
        self._banner_stripe.pack(side="left", fill="y")

        self.lbl_result_banner = tk.Label(
            self._banner_box,
            text="Ожидание сканирования...",
            font=(FONT_UI, 11, "bold"),
            bg=t["neutral_bg"],
            fg=t["neutral_fg"],
            anchor="w",
            justify="left",
            padx=12,
            pady=9,
        )
        self.lbl_result_banner.pack(side="left", fill="both", expand=True)

        self.btn_open_dataset = ttk.Button(
            frm_banner_row, text="Открыть датасет", command=self._open_current_dataset
        )
        self.btn_open_dataset.grid(row=0, column=1, sticky="ns", padx=(8, 0))

        # Таблица журнала / обратной сверки
        frm_hist_table = tk.Frame(body_check, bg=t["bg_card"])
        frm_hist_table.pack(fill="both", expand=True)

        cols_hist = ("time", "scanned", "status", "tk", "our_code", "dataset_row", "source")
        self.tree_history = ttk.Treeview(frm_hist_table, columns=cols_hist, show="headings", height=10)
        hist_headings = {
            "time": "Время",
            "scanned": "Отсканирован ШК",
            "status": "Результат",
            "tk": "ТК",
            "our_code": "Наш номер заказа",
            "dataset_row": "№ строки",
            "source": "Файл / Источник",
        }
        for col, title in hist_headings.items():
            self.tree_history.heading(
                col,
                text=title,
                command=lambda c=col: self._sort_treeview(self.tree_history, c, False),
            )

        self.tree_history.column("time", width=75, minwidth=65, anchor="center", stretch=False)
        self.tree_history.column("scanned", width=180, minwidth=120, stretch=True)
        self.tree_history.column("status", width=120, minwidth=95, anchor="center", stretch=False)
        self.tree_history.column("tk", width=85, minwidth=65, anchor="center", stretch=False)
        self.tree_history.column("our_code", width=170, minwidth=110, stretch=True)
        self.tree_history.column("dataset_row", width=80, minwidth=65, anchor="center", stretch=False)
        self.tree_history.column("source", width=240, minwidth=140, stretch=True)

        scrollbar = ttk.Scrollbar(frm_hist_table, orient="vertical", command=self.tree_history.yview)
        self.tree_history.configure(yscrollcommand=scrollbar.set)
        self.tree_history.tag_configure("found", background=t["ok_bg"], foreground=t["ok_fg"])
        self.tree_history.tag_configure("archive", background=t["warn_bg"], foreground=t["warn_fg"])
        self.tree_history.tag_configure("partial_dalli", background=t["warn_bg"], foreground=t["warn_fg"])
        self.tree_history.tag_configure("missing", background=t["err_bg"], foreground=t["err_fg"])
        self.tree_history.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._bind_copy_and_menu(self.tree_history, is_files=False)

        # --- Нижняя карточка: Финализация и прогресс ---
        card_final = tk.Frame(
            main_area,
            bg=t["bg_card"],
            highlightbackground=t["border"],
            highlightthickness=1,
        )
        card_final.grid(row=2, column=0, sticky="ew")

        frm_final_inner = tk.Frame(card_final, bg=t["bg_card"])
        frm_final_inner.pack(fill="x", padx=12, pady=10)
        frm_final_inner.columnconfigure(0, weight=1)
        frm_final_inner.rowconfigure(0, weight=1)

        frm_prog = tk.Frame(frm_final_inner, bg=t["bg_card"])
        frm_prog.grid(row=0, column=0, sticky="ew", padx=(0, 16))

        self.lbl_final_stats = ttk.Label(
            frm_prog,
            text="Отсканировано из датасета: 0 из 0 | Не отсканировано: 0",
            font=(FONT_UI, 10, "bold"),
        )
        self.lbl_final_stats.pack(anchor="w")

        self.progress_bar = ttk.Progressbar(
            frm_prog,
            style="Giper.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            maximum=100,
            value=0,
        )
        self.progress_bar.pack(fill="x", pady=(5, 0))

        ttk.Button(
            frm_final_inner,
            text="Выгрузить итоговую сверку (.xlsx)...",
            style="Accent.TButton",
            command=self._export_final_reconciliation,
        ).grid(row=0, column=1, sticky="nse")

        # --- Дисклеймер ---
        lbl_disclaimer = ttk.Label(
            self.root,
            text=(
                "Данные датасета формируются на основе заложенной в программу информации и не являются истиной в последней инстанции — "
                "обязательно сверяйте количество строк, распознанных программой, с исходным PDF-файлом."
            ),
            style="PageFooter.TLabel",
            wraplength=1140,
            justify="center",
        )
        lbl_disclaimer.pack(fill="x", padx=12, pady=(0, 6))

    def _bind_entry_clipboard(self, entry: ttk.Entry) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Вставить", command=lambda: entry.event_generate("<<Paste>>"))
        menu.add_command(label="Копировать", command=lambda: entry.event_generate("<<Copy>>"))
        menu.add_command(label="Вырезать", command=lambda: entry.event_generate("<<Cut>>"))
        menu.add_separator()
        menu.add_command(label="Очистить", command=lambda: entry.delete(0, "end"))

        entry.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

        def _on_ctrl_key(event: tk.Event):
            # Поддержка Ctrl+C/V/X/A при любой раскладке (русская/английская)
            ks = event.keysym.lower()
            kc = getattr(event, "keycode", 0)
            if kc == 86 or ks in ("v", "cyrillic_em"):
                entry.event_generate("<<Paste>>")
                return "break"
            if kc == 67 or ks in ("c", "cyrillic_es"):
                entry.event_generate("<<Copy>>")
                return "break"
            if kc == 88 or ks in ("x", "cyrillic_che"):
                entry.event_generate("<<Cut>>")
                return "break"
            if kc == 65 or ks in ("a", "cyrillic_ef"):
                entry.select_range(0, "end")
                entry.icursor("end")
                return "break"

        entry.bind("<Control-KeyPress>", _on_ctrl_key)

    # --- Сортировка и копирование в таблицах ---
    def _sort_treeview(self, tree: ttk.Treeview, col: str, reverse: bool) -> None:
        items = [(tree.set(k, col), k) for k in tree.get_children("")]
        def _key(pair: Tuple[str, str]):
            val = pair[0].strip()
            try:
                return (0, float(val.replace(",", ".")), "")
            except ValueError:
                return (1, 0.0, val.lower())
        items.sort(key=_key, reverse=reverse)
        for idx, (_, k) in enumerate(items):
            tree.move(k, "", idx)
        tree.heading(col, command=lambda c=col: self._sort_treeview(tree, c, not reverse))

    def _copy_text(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _bind_copy_and_menu(self, tree: ttk.Treeview, is_files: bool) -> None:
        menu = tk.Menu(self.root, tearoff=0)

        def _copy_col(col_idx: int) -> None:
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            if col_idx < len(vals):
                self._copy_text(str(vals[col_idx]))

        def _copy_row() -> None:
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            self._copy_text("\t".join(str(v) for v in vals))

        if is_files:
            menu.add_command(label="Открыть PDF в браузере", command=self._open_selected_pdf)
            menu.add_separator()
            menu.add_command(label="Копировать имя файла", command=lambda: _copy_col(0))
            menu.add_command(label="Копировать всю строку", command=_copy_row)
        else:
            menu.add_command(label="Копировать отсканированный ШК", command=lambda: _copy_col(1))
            menu.add_command(label="Копировать наш номер заказа", command=lambda: _copy_col(4))
            menu.add_command(label="Копировать всю строку", command=_copy_row)

        def _on_right_click(event: tk.Event) -> None:
            row_id = tree.identify_row(event.y)
            if row_id:
                tree.selection_set(row_id)
                menu.tk_popup(event.x_root, event.y_root)

        tree.bind("<Button-3>", _on_right_click)
        tree.bind("<Control-c>", lambda _e: _copy_col(0 if is_files else 1))

    # --- COM Port ---
    def _refresh_ports(self, auto_connect: bool = False) -> None:
        ports = list_available_ports()
        self.cmb_ports["values"] = ports
        if ports:
            if self.port_var.get() not in ports:
                self.port_var.set(ports[0])
            if auto_connect and not self.scanner.is_connected:
                self._connect_port(ports[0], silent=True)
        else:
            self.port_var.set("")

    def _toggle_connect(self) -> None:
        if self.scanner.is_connected:
            self.scanner.disconnect()
            self.btn_connect.config(text="Подключить", style="Lime.TButton")
            self.lbl_port_status.config(text="● Отключен", fg="#9CA3AF")
        else:
            port = self.port_var.get()
            if not port:
                messagebox.showwarning("Сканер", "Не выбран COM-порт.")
                return
            self._connect_port(port, silent=False)

    def _connect_port(self, port: str, silent: bool = False) -> None:
        try:
            self.scanner.connect(port)
            self.btn_connect.config(text="Отключить", style="Dark.TButton")
            self.lbl_port_status.config(text=f"● Подключен: {port}", fg=THEME["lime"])
        except Exception as exc:
            self.btn_connect.config(text="Подключить", style="Lime.TButton")
            self.lbl_port_status.config(text=f"● Ошибка {port}", fg="#FF6B6B")
            if not silent:
                messagebox.showerror("Ошибка COM-порта", f"Не удалось открыть {port}:\n{exc}")

    def _handle_scanner_error(self, err: str) -> None:
        self.scanner.disconnect()
        self.btn_connect.config(text="Подключить", style="Lime.TButton")
        self.lbl_port_status.config(text="● Ошибка связи", fg="#FF6B6B")
        self._set_banner(f"Ошибка сканера: {err}", THEME["err_bg"], THEME["err_fg"])

    # --- Dataset ---
    def _rebuild_index(self) -> None:
        self.index_tk.clear()
        self.index_our.clear()
        self.index_cust.clear()
        for idx, r in enumerate(self.records, start=1):
            if r.tk_code:
                self.index_tk.setdefault(r.tk_code.upper(), []).append((idx, r))
            if r.our_code:
                self.index_our.setdefault(r.our_code.upper(), []).append((idx, r))
            if r.customer_barcode:
                self.index_cust.setdefault(r.customer_barcode.upper(), []).append((idx, r))

        unique_tk = len(self.index_tk)
        self.lbl_dataset_summary.config(
            text=f"Всего загружено строк: {len(self.records)} | Уникальных внутренних кодов ТК: {unique_tk}"
        )
        self._update_final_stats()
        self._refresh_history_view()

    def _update_final_stats(self) -> None:
        total = len(self.records)
        found_rows = {
            e["dataset_row"]
            for e in self.scan_log
            if e.get("status") == "НАЙДЕНО" and isinstance(e.get("dataset_row"), int)
        }
        found_cnt = len(found_rows)
        missing_cnt = max(0, total - found_cnt)
        pct = int(round((found_cnt / total) * 100)) if total > 0 else 0
        self.lbl_final_stats.config(
            text=f"Отсканировано из датасета: {found_cnt} из {total} ({pct}%) | Не отсканировано: {missing_cnt}"
        )
        if hasattr(self, "progress_bar"):
            self.progress_bar["value"] = pct

    def _load_pdfs(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Выберите PDF файлы актов ТК",
            filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
        )
        if not paths:
            return

        # Файлы, которые уже открыты в незакрытых сверках, — предлагаем продолжить
        new_paths: List[str] = []
        for p in paths:
            existing = self.session_mgr.find_active_by_file_path(p)
            if existing:
                if messagebox.askyesno(
                    "Сверка уже начата",
                    f"Файл «{os.path.basename(p)}» уже есть в незакрытой сверке\n«{existing.name}».\n\n"
                    "Продолжить эту сверку? (Нет — создать новую сверку с нуля)",
                ):
                    self._activate_session(existing)
                    continue
            new_paths.append(p)
        if not new_paths:
            return

        results: List[FileParseResult] = [parse_pdf_file(p) for p in new_paths]
        all_records: List[ShipmentRecord] = []
        for res in results:
            all_records.extend(res.records)

        archive_path: Optional[str] = None
        if all_records:
            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
            archive_path = os.path.join(self.archive_dir, f"acts_{stamp}.xlsx")
            try:
                save_records_to_excel(all_records, archive_path)
            except Exception:
                archive_path = None

        sess = self.session_mgr.create_session_from_parse_results(results, dataset_excel_path=archive_path)
        self._activate_session(sess)

    def _open_selected_pdf(self) -> None:
        sel = self.tree_files.selection()
        if not sel:
            messagebox.showinfo("Открытие PDF", "Выберите строку с PDF файлом в таблице.")
            return
        path = self.file_paths_by_iid.get(sel[0])
        if not path or not os.path.exists(path):
            messagebox.showwarning("Открытие PDF", "Исходный PDF файл не найден.")
            return
        webbrowser.open(Path(path).resolve().as_uri())

    def _open_current_dataset(self) -> None:
        if not self.current_dataset_path or not os.path.exists(self.current_dataset_path):
            messagebox.showwarning("Датасет", "Сначала загрузите PDF файлы или Excel датасет.")
            return
        open_file_in_os(self.current_dataset_path)

    def _save_excel(self) -> None:
        if not self.records:
            messagebox.showwarning("Нет данных", "Сначала загрузите PDF файлы или Excel.")
            return
        default_name = f"acts_{datetime.datetime.now().strftime('%Y-%m-%d')}.xlsx"
        out_path = filedialog.asksaveasfilename(
            title="Сохранить консолидированный Excel",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel файлы", "*.xlsx")],
        )
        if not out_path:
            return
        try:
            save_records_to_excel(self.records, out_path)
            self.current_dataset_path = out_path
            messagebox.showinfo("Готово", f"Файл сохранен:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка сохранения", str(exc))

    def _load_excel(self) -> None:
        path = filedialog.askopenfilename(
            title="Выберите сохраненный Excel файл",
            initialdir=self.archive_dir,
            filetypes=[("Excel файлы", "*.xlsx"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        try:
            recs = load_records_from_excel(path)
        except Exception as exc:
            messagebox.showerror("Ошибка чтения Excel", str(exc))
            return

        sess = self.session_mgr.create_session_from_excel(path, recs)
        self._activate_session(sess)

    # --- Scanning & Lookup ---
    def _on_manual_submit(self) -> None:
        code = self.manual_code_var.get().strip()
        if not code:
            return
        self.manual_code_var.set("")
        self._handle_scan(code)

    def _set_banner(self, text: str, bg: str, fg: str) -> None:
        t = THEME
        stripe = t["neutral_stripe"]
        if bg in ("#D4EDDA", "#E8F5E9", t["ok_bg"]):
            bg, fg, stripe = t["ok_bg"], t["ok_fg"], t["ok_stripe"]
        elif bg in ("#FFF3CD", "#FFF8E1", t["warn_bg"]):
            bg, fg, stripe = t["warn_bg"], t["warn_fg"], t["warn_stripe"]
        elif bg in ("#F8D7DA", "#FFEBEE", t["err_bg"]):
            bg, fg, stripe = t["err_bg"], t["err_fg"], t["err_stripe"]
        elif bg in ("#D1ECF1", t["info_bg"]):
            bg, fg, stripe = t["info_bg"], t["info_fg"], t["info_stripe"]
        elif bg in ("#E9ECEF", t["neutral_bg"]):
            bg, fg, stripe = t["neutral_bg"], t["neutral_fg"], t["neutral_stripe"]

        if hasattr(self, "_banner_box"):
            self._banner_box.config(bg=bg)
            self._banner_stripe.config(bg=stripe)
        self.lbl_result_banner.config(text=text, bg=bg, fg=fg)

    def _refresh_history_view(self) -> None:
        for item in self.tree_history.get_children():
            self.tree_history.delete(item)

        if self.reverse_view_var.get():
            # Обратная сверка: показываем весь датасет
            found_times: Dict[int, str] = {}
            for e in self.scan_log:
                if e.get("status") in ("НАЙДЕНО", "ЧАСТИЧНО") and isinstance(e.get("dataset_row"), int):
                    found_times.setdefault(e["dataset_row"], e.get("time", ""))

            for idx, rec in enumerate(self.records, start=1):
                is_dalli_multi = (
                    rec.tk == "Далли"
                    and rec.tk_code.endswith("__")
                    and rec.places.isdigit()
                    and int(rec.places) > 1
                )
                if is_dalli_multi:
                    total_places = int(rec.places)
                    scanned_cnt = len(self.dalli_scanned_places.get(idx, set()))
                    if scanned_cnt >= total_places:
                        status, tag = f"НАЙДЕНО ({scanned_cnt}/{total_places})", "found"
                    elif scanned_cnt > 0:
                        status, tag = f"ЧАСТИЧНО ({scanned_cnt}/{total_places})", "partial_dalli"
                    else:
                        status, tag = f"НЕ НАЙДЕНО (0/{total_places})", "missing"
                else:
                    if idx in found_times:
                        status, tag = "НАЙДЕНО", "found"
                    else:
                        status, tag = "НЕ НАЙДЕНО", "missing"

                self.tree_history.insert("", "end", values=(
                    found_times.get(idx, "-"),
                    rec.tk_code,
                    status,
                    rec.tk,
                    rec.our_code or "-",
                    idx,
                    rec.source_file,
                ), tags=(tag,))
        else:
            # Обычный журнал сканирований (свежие сверху)
            for e in reversed(self.scan_log):
                rec: Optional[ShipmentRecord] = e.get("record")
                st = e.get("status", "")
                if st == "НАЙДЕНО":
                    tag = "found"
                elif st == "В АРХИВЕ":
                    tag = "archive"
                elif st == "ЧАСТИЧНО":
                    tag = "partial_dalli"
                else:
                    tag = "missing"
                self.tree_history.insert("", "end", values=(
                    e.get("time", ""),
                    e.get("scanned", ""),
                    e.get("status_display", st),
                    rec.tk if rec else "-",
                    rec.our_code if rec else "-",
                    e.get("dataset_row", "-"),
                    e.get("source", "-"),
                ), tags=(tag,))

    def _dalli_physical_codes(self, rec: ShipmentRecord) -> List[str]:
        if rec.tk == "Далли" and rec.tk_code.endswith("__"):
            base = rec.tk_code[:-2].upper()
            cnt = int(rec.places) if rec.places.isdigit() and int(rec.places) > 0 else 1
            return [f"{base}{i:02d}" for i in range(1, cnt + 1)]
        return []

    def _normalize_scan_code(self, code: str) -> str:
        key = code.strip().upper()
        if key.startswith("[CDK]"):
            return key[5:].strip()
        return key

    def _find_in_current(self, code: str, partial: bool) -> Optional[Tuple[int, ShipmentRecord, str]]:
        key = self._normalize_scan_code(code)
        if not partial:
            hits = self.index_tk.get(key) or self.index_our.get(key) or self.index_cust.get(key)
            if hits:
                idx, rec = hits[0]
                return (idx, rec, "")
            for idx, rec in enumerate(self.records, start=1):
                for phys in self._dalli_physical_codes(rec):
                    if key == phys:
                        return (idx, rec, phys)
            return None

        for idx, rec in enumerate(self.records, start=1):
            fields = [rec.tk_code.upper(), rec.our_code.upper(), rec.customer_barcode.upper()]
            if any(key in f for f in fields if f):
                return (idx, rec, "")
            for phys in self._dalli_physical_codes(rec):
                if key in phys:
                    return (idx, rec, phys)
        return None

    def _handle_scan(self, raw_code: str) -> None:
        code = raw_code.strip()
        if not code:
            return

        if self.test_mode.get():
            self._set_banner(
                f"ТЕСТ СКАНЕРА: отсканирован ШК '{code}' (длина: {len(code)} симв.)",
                "#D1ECF1",
                "#0C5460",
            )
            return

        if self.current_session is None:
            self._set_banner("Нет открытой сверки. Загрузите PDF или выберите сверку из списка.", "#F8D7DA", "#721C24")
            return
        if self.current_session.is_closed:
            self._set_banner("Сверка закрыта. Нажмите «Переоткрыть», чтобы продолжить сканирование.", "#FFF3CD", "#856404")
            return

        try:
            self._process_scan(code)
        finally:
            self._persist_current()

    def _process_scan(self, code: str) -> None:
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        partial = self.search_mode_var.get() == "partial"
        mode_label = "По части" if partial else "Целый"

        hit = self._find_in_current(code, partial=partial)
        if hit:
            row_idx, rec, matched_phys = hit
            phys_codes = self._dalli_physical_codes(rec)
            if phys_codes and len(phys_codes) > 1:
                places_set = self.dalli_scanned_places.setdefault(row_idx, set())
                places_set.add(matched_phys or code.upper())
                scanned_cnt = len(places_set)
                total_cnt = len(phys_codes)
                if scanned_cnt < total_cnt:
                    status_key = "ЧАСТИЧНО"
                    status_disp = f"ЧАСТИЧНО ({scanned_cnt}/{total_cnt})"
                    banner_bg, banner_fg = "#FFF3CD", "#856404"
                else:
                    status_key = "НАЙДЕНО"
                    status_disp = f"НАЙДЕНО ({scanned_cnt}/{total_cnt})"
                    banner_bg, banner_fg = "#D4EDDA", "#155724"
            else:
                status_key = "НАЙДЕНО"
                status_disp = "НАЙДЕНО"
                banner_bg, banner_fg = "#D4EDDA", "#155724"

            msg = (
                f"{status_disp} | Отсканирован ШК: {code}\n"
                f"ТК: {rec.tk} | Файл: {rec.source_file} | Наш номер: {rec.our_code or '-'} | № строки: {row_idx}"
            )
            self._set_banner(msg, banner_bg, banner_fg)
            self.scan_log.append({
                "time": now_str,
                "scanned": code,
                "mode": mode_label,
                "status": status_key,
                "status_display": status_disp,
                "dataset_row": row_idx,
                "source": rec.source_file,
                "record": rec,
            })
            self._update_final_stats()
            self._refresh_history_view()
            return

        if self.search_archive_var.get():
            arch_matches = search_in_archive(self.archive_dir, code, partial=partial)
            if arch_matches:
                fname, row_idx, rec = arch_matches[0]
                msg = (
                    f"НАЙДЕНО В АРХИВЕ | Отсканирован ШК: {code}\n"
                    f"Архив: {fname} | ТК: {rec.tk} | Наш номер: {rec.our_code or '-'} | № строки: {row_idx}"
                )
                self._set_banner(msg, "#FFF3CD", "#856404")
                self.scan_log.append({
                    "time": now_str,
                    "scanned": code,
                    "mode": mode_label,
                    "status": "В АРХИВЕ",
                    "status_display": "В АРХИВЕ",
                    "dataset_row": row_idx,
                    "source": fname,
                    "record": rec,
                })
                self._refresh_history_view()
                return

        self._set_banner(
            f"НЕ НАЙДЕНО | Отсканирован ШК: {code}\nКод отсутствует в загруженном датасете.",
            "#F8D7DA",
            "#721C24",
        )
        self.scan_log.append({
            "time": now_str,
            "scanned": code,
            "mode": mode_label,
            "status": "НЕ НАЙДЕНО",
            "status_display": "НЕ НАЙДЕНО",
            "dataset_row": "-",
            "source": "-",
            "record": None,
        })
        self._refresh_history_view()

    def _export_log(self) -> None:
        if not self.scan_log:
            messagebox.showwarning("Журнал пуст", "Нет записей сканирования для выгрузки.")
            return
        default_name = f"scan_log_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M')}.xlsx"
        out_path = filedialog.asksaveasfilename(
            title="Выгрузить журнал сканирования в Excel",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel файлы", "*.xlsx")],
        )
        if not out_path:
            return
        try:
            export_scan_log_to_excel(self.scan_log, out_path)
            messagebox.showinfo("Готово", f"Журнал выгружен:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка выгрузки", str(exc))

    def _export_final_reconciliation(self) -> None:
        if not self.records:
            messagebox.showwarning("Нет датасета", "Сначала загрузите PDF файлы или Excel датасет.")
            return
        default_name = f"reconciliation_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M')}.xlsx"
        out_path = filedialog.asksaveasfilename(
            title="Выгрузить итоговую сверку в Excel",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel файлы", "*.xlsx")],
        )
        if not out_path:
            return
        try:
            export_final_reconciliation(self.records, self.scan_log, out_path)
            messagebox.showinfo("Готово", f"Итоговая сверка сохранена:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка выгрузки", str(exc))

    # --- Сессии сверки ---
    def _restore_sessions(self) -> None:
        self.session_mgr.load_all()
        ui = self.session_mgr.ui_state
        self.search_mode_var.set(ui.get("search_mode", "partial"))
        self.search_archive_var.set(bool(ui.get("search_archive", False)))
        self.reverse_view_var.set(bool(ui.get("reverse_view", False)))
        sess = self.session_mgr.get_active_session()
        if sess:
            self._activate_session(sess)
            found, total = sess.get_progress()
            self._set_banner(
                f"Восстановлена сверка «{sess.name}»: отсканировано {found} из {total}. Можно продолжать.",
                "#D1ECF1", "#0C5460",
            )
        else:
            self._refresh_sessions_view()

    def _activate_session(self, sess: Optional[ReconciliationSession]) -> None:
        if self.current_session is not None and self.current_session is not sess:
            self._persist_current()
        self.current_session = sess
        if sess is not None:
            self.session_mgr.set_active_session(sess.session_id)
            self.records = sess.records
            self.scan_log = sess.scan_log
            self.dalli_scanned_places = sess.dalli_scanned_places
            self.current_dataset_path = sess.dataset_excel_path
        else:
            self.records, self.scan_log, self.dalli_scanned_places = [], [], {}
            self.current_dataset_path = None

        for item in self.tree_files.get_children():
            self.tree_files.delete(item)
        self.file_paths_by_iid.clear()
        if sess is not None:
            for sf in sess.source_files:
                status = "OK" if not sf.error else f"Ошибка: {sf.error}"
                if sf.file_path and not os.path.exists(sf.file_path):
                    status += " (исходный файл не найден)"
                iid = self.tree_files.insert("", "end", values=(
                    sf.file_name, sf.tk, sf.act_date or "-", sf.unique_tk_codes, sf.row_count, status,
                ))
                self.file_paths_by_iid[iid] = sf.file_path

        self._rebuild_index()
        self._refresh_sessions_view()
        if sess is not None:
            self._set_banner(f"Текущая сверка: «{sess.name}» ({sess.get_status_label()})", "#E9ECEF", "#212529")

    def _persist_current(self) -> None:
        if self.current_session is not None:
            try:
                self.session_mgr.save_session(self.current_session)
            except Exception as exc:
                self._set_banner(f"Ошибка автосохранения: {exc}", "#F8D7DA", "#721C24")
        self._refresh_sessions_view()

    def _refresh_sessions_view(self) -> None:
        if not hasattr(self, "tree_sessions"):
            return
        for item in self.tree_sessions.get_children():
            self.tree_sessions.delete(item)
        cur_id = self.current_session.session_id if self.current_session else None
        for s in self.session_mgr.list_sessions(include_closed=self.show_closed_var.get()):
            found, total = s.get_progress()
            label = s.get_status_label()
            tags = []
            if s.session_id == cur_id:
                tags.append("current")
            if s.is_closed:
                tags.append("closed")
            elif total and found >= total:
                tags.append("done")
            self.tree_sessions.insert("", "end", iid=s.session_id, values=(
                "▶" if s.session_id == cur_id else "",
                s.name, s.tk or "-", s.act_date or "-", f"{found} / {total}", label, format_short_dt(s.updated_at),
            ), tags=tuple(tags))

    def _selected_session_id(self) -> Optional[str]:
        sel = self.tree_sessions.selection()
        if not sel:
            messagebox.showinfo("Сверки", "Выберите сверку в списке.")
            return None
        return sel[0]

    def _switch_to_selected_session(self) -> None:
        sid = self._selected_session_id()
        if sid and sid in self.session_mgr.sessions:
            self._activate_session(self.session_mgr.sessions[sid])

    def _close_selected_session(self) -> None:
        sid = self._selected_session_id()
        if not sid:
            return
        sess = self.session_mgr.sessions.get(sid)
        if not sess or sess.is_closed:
            return
        found, total = sess.get_progress()
        msg = f"Закрыть сверку «{sess.name}»?\nОтсканировано: {found} из {total}."
        if found < total:
            msg += f"\n\nВнимание: не отсканировано {total - found} строк."
        if not messagebox.askyesno("Закрыть сверку", msg):
            return
        if messagebox.askyesno("Итоговая сверка", "Выгрузить итоговую сверку в Excel перед закрытием?"):
            if self.current_session is not sess:
                self._activate_session(sess)
            self._export_final_reconciliation()
        self.session_mgr.close_session(sid)
        nxt = self.session_mgr.get_active_session()
        self._activate_session(nxt if nxt and not nxt.is_closed else None)
        if self.current_session is None:
            self._set_banner("Сверка закрыта. Загрузите новый PDF или выберите сверку.", "#E9ECEF", "#212529")

    def _reopen_selected_session(self) -> None:
        sid = self._selected_session_id()
        if sid:
            self.session_mgr.reopen_session(sid)
            self._activate_session(self.session_mgr.sessions.get(sid))

    def _delete_selected_session(self) -> None:
        sid = self._selected_session_id()
        if not sid:
            return
        sess = self.session_mgr.sessions.get(sid)
        if not sess or not messagebox.askyesno("Удалить сверку", f"Удалить сверку «{sess.name}» вместе с журналом сканирования?\nДействие необратимо."):
            return
        was_current = self.current_session is sess
        self.session_mgr.delete_session(sid)
        if was_current:
            self.current_session = None
            self._activate_session(self.session_mgr.get_active_session())
        else:
            self._refresh_sessions_view()

    def _on_close(self) -> None:
        self._persist_current()
        try:
            self.session_mgr.save_state({
                "search_mode": self.search_mode_var.get(),
                "search_archive": self.search_archive_var.get(),
                "reverse_view": self.reverse_view_var.get(),
            })
        except Exception:
            pass
        self.scanner.disconnect()
        self.root.destroy()


def main() -> None:
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    root = tk.Tk()
    TkScannerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
