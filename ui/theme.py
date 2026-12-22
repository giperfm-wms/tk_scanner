import ctypes
import os
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Dict, Optional, Tuple

from core.paths import resource_path


# Фирменная палитра giper.fm
COLORS: Dict[str, str] = {
    "bg_page": "#F0F4F7",
    "bg_card": "#FFFFFF",
    "bg_dark": "#1F1F1F",
    "bg_dark_elevated": "#2C2C2C",
    "bg_subtle": "#F4F6F8",
    "bg_hover": "#E6EBF1",
    "border": "#DCE1E7",
    "border_strong": "#C5CCD6",
    "text_primary": "#1F1F1F",
    "text_secondary": "#5A6068",
    "text_muted": "#828890",
    "blue": "#0A18EB",
    "blue_hover": "#0619F5",
    "blue_soft": "#EAEFFF",
    "lime": "#D7FD61",
    "lime_hover": "#C7EE4C",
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
    "neutral_stripe": "#C5CCD6",
}


def enable_windows_dpi_awareness() -> None:
    """Включает нативное DPI-масштабирование и AppUserModelID для иконки на панели задач Windows."""
    if not sys.platform.startswith("win"):
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("giperfm.tk_scanner.app")
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def register_bundled_fonts() -> None:
    """Регистрирует шрифты из assets/fonts до инициализации окна Tk."""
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


class AppTheme:
    """Управляет шрифтами, DPI-метриками, иконками и ttk-стилями приложения."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.colors = COLORS
        self._images: Dict[str, object] = {}

        try:
            dpi = float(root.winfo_fpixels("1i"))
        except Exception:
            dpi = 96.0
        self.scale = max(1.0, min(dpi / 96.0, 2.5))

        self.font_ui, self.font_mono = self._resolve_fonts()
        self.style = ttk.Style(self.root)
        self._apply_window_icon()
        self._configure_ttk_styles()

    def px(self, value: int) -> int:
        """Масштабирует пиксельный размер с учётом системного DPI."""
        return int(round(value * self.scale))

    def _resolve_fonts(self) -> Tuple[str, str]:
        fallback_ui = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
        fallback_mono = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"
        try:
            available = set(tkfont.families(self.root))
        except Exception:
            return fallback_ui, fallback_mono

        ui_family = fallback_ui
        for candidate in ("Open Sans", "Segoe UI", "DejaVu Sans"):
            if candidate in available:
                ui_family = candidate
                break

        mono_family = fallback_mono
        for candidate in ("giper IBM Plex Mono", "IBM Plex Mono", "Consolas", "DejaVu Sans Mono"):
            if candidate in available:
                mono_family = candidate
                break

        return ui_family, mono_family

    def _apply_window_icon(self) -> None:
        ico_path = resource_path(os.path.join("assets", "icon.ico"))
        png_path = resource_path(os.path.join("assets", "icon.png"))
        if sys.platform.startswith("win") and os.path.exists(ico_path):
            try:
                self.root.iconbitmap(default=ico_path)
                self.root.iconbitmap(ico_path)
                return
            except Exception:
                pass
        if os.path.exists(png_path):
            try:
                icon_img = tk.PhotoImage(file=png_path)
                self._images["window_icon"] = icon_img
                self.root.iconphoto(True, icon_img)
            except Exception:
                pass

    def load_header_logo(self, target_height_px: int = 24) -> Optional[object]:
        """Возвращает чёткое изображение логотипа giper.fm под текущий DPI."""
        logo_path = resource_path(os.path.join("assets", "logo_light.png"))
        if not os.path.exists(logo_path):
            return None
        target_h = self.px(target_height_px)
        try:
            from PIL import Image, ImageTk
            im = Image.open(logo_path).convert("RGBA")
            ratio = target_h / float(im.height)
            target_w = max(1, int(round(im.width * ratio)))
            resized = im.resize((target_w, target_h), Image.LANCZOS)
            photo = ImageTk.PhotoImage(resized)
            self._images["header_logo"] = photo
            return photo
        except Exception:
            try:
                photo = tk.PhotoImage(file=logo_path).subsample(2, 2)
                self._images["header_logo"] = photo
                return photo
            except Exception:
                return None

    def get_sound_icon(self, enabled: bool) -> Optional[object]:
        """Возвращает векторную иконку динамика (вкл/выкл) без emoji."""
        key = f"icon_sound_{'on' if enabled else 'off'}"
        if key in self._images:
            return self._images[key]
        try:
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return None

        sz = max(18, self.px(18))
        hi = sz * 2
        im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        col = self.colors["lime"] if enabled else "#9CA3AF"

        # Корпус динамика + диффузор
        d.polygon(
            [(6, 13), (12, 13), (20, 6), (20, 30), (12, 23), (6, 23)],
            fill=col,
        )
        if enabled:
            d.arc([20, 10, 29, 26], start=-55, end=55, fill=col, width=3)
            d.arc([22, 6, 34, 30], start=-55, end=55, fill=col, width=3)
        else:
            d.line([(23, 12), (32, 24)], fill="#FF6B6B", width=3)
            d.line([(32, 12), (23, 24)], fill="#FF6B6B", width=3)

        photo = ImageTk.PhotoImage(im.resize((sz, sz), Image.LANCZOS))
        self._images[key] = photo
        return photo

    def get_settings_icon(self) -> Optional[object]:
        """Возвращает векторную иконку шестерёнки без emoji."""
        key = "icon_settings"
        if key in self._images:
            return self._images[key]
        try:
            import math
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return None

        sz = max(18, self.px(18))
        hi = sz * 2
        im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        col = "#E5E7EB"
        cx, cy = hi / 2, hi / 2

        for i in range(8):
            ang = math.radians(i * 45)
            x1 = cx + math.cos(ang) * (hi * 0.28)
            y1 = cy + math.sin(ang) * (hi * 0.28)
            x2 = cx + math.cos(ang) * (hi * 0.42)
            y2 = cy + math.sin(ang) * (hi * 0.42)
            d.line([(x1, y1), (x2, y2)], fill=col, width=max(4, hi // 7))

        r_out = hi * 0.30
        r_in = hi * 0.14
        d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=col)
        d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=self.colors["bg_dark"])

        photo = ImageTk.PhotoImage(im.resize((sz, sz), Image.LANCZOS))
        self._images[key] = photo
        return photo

    def get_info_icon(self) -> Optional[object]:
        """Возвращает векторную иконку информации (i)."""
        key = "icon_info"
        if key in self._images:
            return self._images[key]
        try:
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return None

        sz = max(16, self.px(16))
        hi = sz * 2
        im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        col = self.colors["blue"]
        d.ellipse([2, 2, hi - 3, hi - 3], outline=col, width=3)
        d.ellipse([hi // 2 - 2, 7, hi // 2 + 2, 11], fill=col)
        d.line([(hi // 2, 14), (hi // 2, hi - 8)], fill=col, width=3)

        photo = ImageTk.PhotoImage(im.resize((sz, sz), Image.LANCZOS))
        self._images[key] = photo
        return photo

    def _install_custom_indicators(self) -> None:
        """Рисует сглаженные чекбоксы и радиокнопки под текущий масштаб экрана."""
        try:
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return

        c = self.colors
        box_px = max(16, self.px(16))
        gap_px = max(6, self.px(6))
        hi = box_px * 2  # 2x supersampling
        total_w = box_px + gap_px

        def _make_check(bg: str, border: str, check_col: Optional[str]):
            im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bw = max(2, hi // 11)
            rad = max(4, hi // 5)
            d.rounded_rectangle([2, 2, hi - 3, hi - 3], radius=rad, fill=bg, outline=border, width=bw)
            if check_col:
                p1 = (int(hi * 0.25), int(hi * 0.53))
                p2 = (int(hi * 0.44), int(hi * 0.72))
                p3 = (int(hi * 0.76), int(hi * 0.31))
                d.line([p1, p2, p3], fill=check_col, width=max(3, hi // 8), joint="curve")
            small = im.resize((box_px, box_px), Image.LANCZOS)
            canvas = Image.new("RGBA", (total_w, box_px), (0, 0, 0, 0))
            canvas.paste(small, (0, 0))
            return ImageTk.PhotoImage(canvas)

        def _make_radio(bg: str, border: str, dot_col: Optional[str], fill_ring: Optional[str] = None):
            im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            bw = max(2, hi // 11)
            d.ellipse([2, 2, hi - 3, hi - 3], fill=fill_ring or bg, outline=border, width=bw)
            if dot_col:
                m = int(hi * 0.31)
                d.ellipse([m, m, hi - m - 1, hi - m - 1], fill=dot_col)
            small = im.resize((box_px, box_px), Image.LANCZOS)
            canvas = Image.new("RGBA", (total_w, box_px), (0, 0, 0, 0))
            canvas.paste(small, (0, 0))
            return ImageTk.PhotoImage(canvas)

        imgs = {
            "chk_off": _make_check("#FFFFFF", "#B8C0CC", None),
            "chk_off_h": _make_check("#FFFFFF", c["blue"], None),
            "chk_on": _make_check(c["blue"], c["blue"], "#FFFFFF"),
            "chk_on_h": _make_check(c["blue_hover"], c["blue_hover"], "#FFFFFF"),
            "dchk_off": _make_check("#2C2C2C", "#6B7280", None),
            "dchk_off_h": _make_check("#383838", c["lime"], None),
            "dchk_on": _make_check(c["lime"], c["lime"], c["text_primary"]),
            "dchk_on_h": _make_check(c["lime_hover"], c["lime_hover"], c["text_primary"]),
            "rad_off": _make_radio("#FFFFFF", "#B8C0CC", None),
            "rad_off_h": _make_radio("#FFFFFF", c["blue"], None),
            "rad_on": _make_radio(c["blue"], c["blue"], "#FFFFFF", fill_ring=c["blue"]),
            "rad_on_h": _make_radio(c["blue_hover"], c["blue_hover"], "#FFFFFF", fill_ring=c["blue_hover"]),
        }
        self._images.update(imgs)

        st = self.style
        if "GiperCheck.indicator" not in st.element_names():
            st.element_create(
                "GiperCheck.indicator", "image", imgs["chk_off"],
                ("selected", "active", imgs["chk_on_h"]),
                ("selected", imgs["chk_on"]),
                ("active", imgs["chk_off_h"]),
                sticky="w",
            )
        st.layout("TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("GiperCheck.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

        if "GiperDarkCheck.indicator" not in st.element_names():
            st.element_create(
                "GiperDarkCheck.indicator", "image", imgs["dchk_off"],
                ("selected", "active", imgs["dchk_on_h"]),
                ("selected", imgs["dchk_on"]),
                ("active", imgs["dchk_off_h"]),
                sticky="w",
            )
        st.layout("Dark.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("GiperDarkCheck.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

        if "GiperRadio.indicator" not in st.element_names():
            st.element_create(
                "GiperRadio.indicator", "image", imgs["rad_off"],
                ("selected", "active", imgs["rad_on_h"]),
                ("selected", imgs["rad_on"]),
                ("active", imgs["rad_off_h"]),
                sticky="w",
            )
        st.layout("TRadiobutton", [
            ("Radiobutton.padding", {"sticky": "nswe", "children": [
                ("GiperRadio.indicator", {"side": "left", "sticky": ""}),
                ("Radiobutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ])

    def _configure_ttk_styles(self) -> None:
        st = self.style
        c = self.colors
        if "clam" in st.theme_names():
            st.theme_use("clam")

        self.root.configure(bg=c["bg_page"])
        self._install_custom_indicators()

        # Вычисляем реальную высоту строки шрифта, чтобы текст в таблицах никогда не обрезался
        try:
            body_linespace = tkfont.Font(root=self.root, family=self.font_ui, size=9).metrics("linespace")
        except Exception:
            body_linespace = self.px(16)
        row_h = max(self.px(28), body_linespace + self.px(10))

        st.configure("TFrame", background=c["bg_page"])
        st.configure("Card.TFrame", background=c["bg_card"])
        st.configure("Dark.TFrame", background=c["bg_dark"])

        st.configure("TLabel", background=c["bg_card"], foreground=c["text_primary"], font=(self.font_ui, 9))
        st.configure("Muted.TLabel", background=c["bg_card"], foreground=c["text_secondary"], font=(self.font_ui, 9))
        st.configure("PageFooter.TLabel", background=c["bg_page"], foreground=c["text_muted"], font=(self.font_ui, 8))

        st.configure("TCheckbutton", background=c["bg_card"], foreground=c["text_primary"], font=(self.font_ui, 9), padding=(2, 3))
        st.map("TCheckbutton", background=[("active", c["bg_card"])])

        st.configure("Dark.TCheckbutton", background=c["bg_dark"], foreground="#E5E7EB", font=(self.font_ui, 9), padding=(2, 3))
        st.map("Dark.TCheckbutton", background=[("active", c["bg_dark"])], foreground=[("active", "#FFFFFF")])

        st.configure("TRadiobutton", background=c["bg_card"], foreground=c["text_primary"], font=(self.font_ui, 9), padding=(2, 3))
        st.map("TRadiobutton", background=[("active", c["bg_card"])])

        # Выпадающие списки (светлые карточки и тёмная шапка)
        st.configure(
            "TCombobox",
            fieldbackground="#FFFFFF",
            background=c["bg_subtle"],
            foreground=c["text_primary"],
            arrowcolor=c["blue"],
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
            padding=(self.px(8), self.px(5)),
            font=(self.font_ui, 9),
        )
        st.map(
            "TCombobox",
            fieldbackground=[("readonly", "#FFFFFF"), ("disabled", c["bg_subtle"])],
            foreground=[("readonly", c["text_primary"]), ("disabled", c["text_muted"])],
            selectbackground=[("readonly", "#FFFFFF")],
            selectforeground=[("readonly", c["text_primary"])],
            background=[("active", c["bg_hover"])],
        )

        st.configure(
            "Dark.TCombobox",
            fieldbackground=c["bg_dark_elevated"],
            background="#3A3A3A",
            foreground="#FFFFFF",
            arrowcolor=c["lime"],
            bordercolor="#3F3F46",
            lightcolor="#3F3F46",
            darkcolor="#3F3F46",
            padding=(self.px(6), self.px(4)),
            font=(self.font_ui, 9),
        )
        st.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", c["bg_dark_elevated"])],
            foreground=[("readonly", "#FFFFFF")],
            selectbackground=[("readonly", c["bg_dark_elevated"])],
            selectforeground=[("readonly", "#FFFFFF")],
        )
        self.root.option_add("*TCombobox*Listbox.background", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.foreground", c["text_primary"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["blue"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.font", (self.font_ui, 9))

        # Скроллбары
        st.configure(
            "Vertical.TScrollbar",
            troughcolor=c["bg_subtle"],
            background="#CBD2D9",
            arrowcolor=c["text_secondary"],
            bordercolor=c["bg_subtle"],
            lightcolor="#CBD2D9",
            darkcolor="#CBD2D9",
            relief="flat",
            width=self.px(10),
        )
        st.map("Vertical.TScrollbar", background=[("active", "#9AA5B1")])

        # Кнопки
        btn_pad = (self.px(11), self.px(6))
        st.configure(
            "TButton",
            font=(self.font_ui, 9),
            padding=btn_pad,
            background=c["bg_subtle"],
            foreground=c["text_primary"],
            bordercolor=c["border"],
            lightcolor=c["bg_subtle"],
            darkcolor=c["bg_subtle"],
            focusthickness=0,
            relief="flat",
        )
        st.map(
            "TButton",
            background=[("disabled", "#F4F6F8"), ("pressed", "#D8DFE8"), ("active", c["bg_hover"])],
            foreground=[("disabled", c["text_muted"])],
        )

        st.configure(
            "Accent.TButton",
            font=(self.font_ui, 9, "bold"),
            padding=(self.px(13), self.px(6)),
            background=c["blue"],
            foreground="#FFFFFF",
            bordercolor=c["blue"],
            lightcolor=c["blue"],
            darkcolor=c["blue"],
            focusthickness=0,
            relief="flat",
        )
        st.map(
            "Accent.TButton",
            background=[("disabled", "#A5B4FC"), ("pressed", "#0512C4"), ("active", c["blue_hover"])],
            foreground=[("disabled", "#FFFFFF"), ("active", "#FFFFFF")],
        )

        st.configure(
            "Danger.TButton",
            font=(self.font_ui, 9),
            padding=btn_pad,
            background=c["bg_subtle"],
            foreground="#B71C1C",
            bordercolor=c["border"],
            lightcolor=c["bg_subtle"],
            darkcolor=c["bg_subtle"],
            focusthickness=0,
            relief="flat",
        )
        st.map(
            "Danger.TButton",
            background=[("disabled", "#F4F6F8"), ("active", "#FFEBEE")],
            foreground=[("disabled", c["text_muted"]), ("active", "#991B1B")],
        )

        st.configure(
            "Dark.TButton",
            font=(self.font_ui, 9),
            padding=(self.px(10), self.px(5)),
            background=c["bg_dark_elevated"],
            foreground="#F3F4F6",
            bordercolor="#3F3F46",
            lightcolor=c["bg_dark_elevated"],
            darkcolor=c["bg_dark_elevated"],
            focusthickness=0,
            relief="flat",
        )
        st.map(
            "Dark.TButton",
            background=[("active", "#3A3A3A")],
            foreground=[("active", "#FFFFFF")],
        )

        st.configure(
            "Lime.TButton",
            font=(self.font_ui, 9, "bold"),
            padding=(self.px(11), self.px(5)),
            background=c["lime"],
            foreground=c["text_primary"],
            bordercolor=c["lime"],
            lightcolor=c["lime"],
            darkcolor=c["lime"],
            focusthickness=0,
            relief="flat",
        )
        st.map("Lime.TButton", background=[("active", c["lime_hover"])])

        # Таблицы
        st.configure(
            "Treeview",
            rowheight=row_h,
            font=(self.font_ui, 9),
            background=c["bg_card"],
            fieldbackground=c["bg_card"],
            foreground=c["text_primary"],
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
        )
        st.map(
            "Treeview",
            background=[("selected", c["blue"])],
            foreground=[("selected", "#FFFFFF")],
        )
        st.configure(
            "Treeview.Heading",
            font=(self.font_ui, 9, "bold"),
            background=c["bg_subtle"],
            foreground=c["text_primary"],
            bordercolor=c["border"],
            lightcolor=c["bg_subtle"],
            darkcolor=c["border"],
            relief="flat",
            padding=(self.px(8), self.px(6)),
        )
        st.map("Treeview.Heading", background=[("active", c["bg_hover"])])

        # Полосы прогресса
        st.configure(
            "Giper.Horizontal.TProgressbar",
            troughcolor=c["bg_subtle"],
            background=c["blue"],
            bordercolor=c["border"],
            lightcolor=c["blue"],
            darkcolor=c["blue"],
            thickness=self.px(8),
        )
        st.configure(
            "GiperDone.Horizontal.TProgressbar",
            troughcolor=c["bg_subtle"],
            background=c["ok_stripe"],
            bordercolor=c["border"],
            lightcolor=c["ok_stripe"],
            darkcolor=c["ok_stripe"],
            thickness=self.px(8),
        )
