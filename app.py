import datetime
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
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


def open_file_in_os(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class TkScannerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Проверка актов ТК и сканер ШК")
        self.root.geometry("1120x820")
        self.root.minsize(940, 680)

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

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.configure(bg="#F4F6F9")
        style.configure("TFrame", background="#F4F6F9")
        style.configure("TLabelframe", background="#F4F6F9", font=("Segoe UI", 10, "bold"))
        style.configure("TLabelframe.Label", background="#F4F6F9", foreground="#1F4E78", font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background="#F4F6F9", font=("Segoe UI", 9))
        style.configure("TCheckbutton", background="#F4F6F9", font=("Segoe UI", 9))
        style.configure("TRadiobutton", background="#F4F6F9", font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 9), padding=(8, 4))
        style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"), padding=(10, 5), background="#1F4E78", foreground="#FFFFFF")
        style.map("Accent.TButton", background=[("active", "#163A59")])
        style.configure("Treeview", rowheight=24, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#E2E8F0", foreground="#1E293B")

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}

        # --- 1. Сканер ---
        frm_scan_cfg = ttk.LabelFrame(self.root, text="1. Сканер (COM-порт)")
        frm_scan_cfg.pack(fill="x", **pad)

        ttk.Label(frm_scan_cfg, text="Порт:").pack(side="left", padx=(8, 4), pady=6)
        self.cmb_ports = ttk.Combobox(frm_scan_cfg, textvariable=self.port_var, width=16, state="readonly")
        self.cmb_ports.pack(side="left", padx=4, pady=6)

        ttk.Button(frm_scan_cfg, text="Обновить", command=lambda: self._refresh_ports(False)).pack(side="left", padx=4)
        self.btn_connect = ttk.Button(frm_scan_cfg, text="Подключить", command=self._toggle_connect)
        self.btn_connect.pack(side="left", padx=4)

        self.lbl_port_status = ttk.Label(frm_scan_cfg, text="Отключен", foreground="gray")
        self.lbl_port_status.pack(side="left", padx=10)

        ttk.Checkbutton(
            frm_scan_cfg,
            text="Тест сканера (показывать вывод без записи в журнал)",
            variable=self.test_mode,
        ).pack(side="right", padx=8)

        # --- Сверки (сессии) ---
        frm_sess = ttk.LabelFrame(self.root, text="Сверки (сохраняются автоматически)")
        frm_sess.pack(fill="x", **pad)
        frm_sess_btns = ttk.Frame(frm_sess)
        frm_sess_btns.pack(fill="x", padx=6, pady=4)
        ttk.Button(frm_sess_btns, text="Продолжить выбранную", style="Accent.TButton", command=self._switch_to_selected_session).pack(side="left", padx=4)
        ttk.Button(frm_sess_btns, text="Закрыть сверку", command=self._close_selected_session).pack(side="left", padx=4)
        ttk.Button(frm_sess_btns, text="Переоткрыть", command=self._reopen_selected_session).pack(side="left", padx=4)
        ttk.Button(frm_sess_btns, text="Удалить", command=self._delete_selected_session).pack(side="left", padx=4)
        ttk.Checkbutton(frm_sess_btns, text="Показывать закрытые", variable=self.show_closed_var, command=self._refresh_sessions_view).pack(side="right", padx=6)

        cols_sess = ("active", "name", "tk", "date", "progress", "status", "updated")
        self.tree_sessions = ttk.Treeview(frm_sess, columns=cols_sess, show="headings", height=4)
        for col, title, width, anchor in (
            ("active", "", 30, "center"),
            ("name", "Сверка", 300, "w"),
            ("tk", "ТК", 100, "center"),
            ("date", "Дата акта", 100, "center"),
            ("progress", "Отсканировано", 120, "center"),
            ("status", "Статус", 140, "center"),
            ("updated", "Изменена", 110, "center"),
        ):
            self.tree_sessions.heading(col, text=title)
            self.tree_sessions.column(col, width=width, anchor=anchor)
        self.tree_sessions.tag_configure("current", background="#E3F2FD", font=("Segoe UI", 9, "bold"))
        self.tree_sessions.tag_configure("closed", foreground="#9E9E9E")
        self.tree_sessions.tag_configure("done", foreground="#1B5E20")
        self.tree_sessions.pack(fill="x", padx=6, pady=(2, 6))
        self.tree_sessions.bind("<Double-1>", lambda _e: self._switch_to_selected_session())

        # --- 2. Загрузка PDF и Excel ---
        frm_data = ttk.LabelFrame(self.root, text="2. Акты ТК (PDF) и датасет (Excel)")
        frm_data.pack(fill="x", **pad)

        frm_btns = ttk.Frame(frm_data)
        frm_btns.pack(fill="x", padx=6, pady=4)

        ttk.Button(frm_btns, text="Загрузить PDF акты...", style="Accent.TButton", command=self._load_pdfs).pack(side="left", padx=4)
        ttk.Button(frm_btns, text="Открыть PDF в браузере", command=self._open_selected_pdf).pack(side="left", padx=4)
        ttk.Button(frm_btns, text="Сохранить в Excel (.xlsx)...", command=self._save_excel).pack(side="left", padx=4)
        ttk.Button(frm_btns, text="Загрузить прошлый Excel...", command=self._load_excel).pack(side="left", padx=4)

        ttk.Checkbutton(
            frm_btns,
            text="Искать также в прошлых файлах (archive)",
            variable=self.search_archive_var,
        ).pack(side="right", padx=6)

        cols_files = ("file", "tk", "date", "unique", "rows", "status")
        self.tree_files = ttk.Treeview(frm_data, columns=cols_files, show="headings", height=5)
        file_headings = {
            "file": "Файл",
            "tk": "ТК",
            "date": "Дата акта",
            "unique": "Уникальных кодов",
            "rows": "Всего строк",
            "status": "Статус",
        }
        for col, title in file_headings.items():
            self.tree_files.heading(
                col,
                text=title,
                command=lambda c=col: self._sort_treeview(self.tree_files, c, False),
            )

        self.tree_files.column("file", width=250)
        self.tree_files.column("tk", width=100, anchor="center")
        self.tree_files.column("date", width=100, anchor="center")
        self.tree_files.column("unique", width=130, anchor="center")
        self.tree_files.column("rows", width=100, anchor="center")
        self.tree_files.column("status", width=280)
        self.tree_files.pack(fill="x", padx=6, pady=(2, 4))
        self._bind_copy_and_menu(self.tree_files, is_files=True)

        self.lbl_dataset_summary = ttk.Label(
            frm_data,
            text="Датасет пуст. Загрузите PDF файлы или прошлый Excel.",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_dataset_summary.pack(anchor="w", padx=8, pady=(0, 6))

        # --- 3. Сканирование и результат ---
        frm_check = ttk.LabelFrame(self.root, text="3. Сканирование и проверка")
        frm_check.pack(fill="both", expand=True, **pad)

        frm_controls = ttk.Frame(frm_check)
        frm_controls.pack(fill="x", padx=6, pady=4)

        ttk.Label(frm_controls, text="Ручной ввод / скан:").pack(side="left", padx=(0, 6))
        self.ent_manual = ttk.Entry(frm_controls, textvariable=self.manual_code_var, width=30, font=("Segoe UI", 11))
        self.ent_manual.pack(side="left", padx=4)
        self.ent_manual.bind("<Return>", lambda _e: self._on_manual_submit())
        self._bind_entry_clipboard(self.ent_manual)
        ttk.Button(frm_controls, text="Проверить", command=self._on_manual_submit).pack(side="left", padx=4)

        ttk.Label(frm_controls, text="Поиск:").pack(side="left", padx=(10, 4))
        ttk.Radiobutton(
            frm_controls, text="По части строки", variable=self.search_mode_var, value="partial"
        ).pack(side="left", padx=2)
        ttk.Radiobutton(
            frm_controls, text="Целый номер", variable=self.search_mode_var, value="exact"
        ).pack(side="left", padx=2)

        ttk.Checkbutton(
            frm_controls,
            text="Обратная сверка (датасет)",
            variable=self.reverse_view_var,
            command=self._refresh_history_view,
        ).pack(side="left", padx=(12, 4))

        ttk.Button(
            frm_controls, text="Выгрузить журнал (.xlsx)...", command=self._export_log
        ).pack(side="right", padx=4)

        frm_banner_row = ttk.Frame(frm_check)
        frm_banner_row.pack(fill="x", padx=6, pady=6)

        self.lbl_result_banner = tk.Label(
            frm_banner_row,
            text="Ожидание сканирования...",
            font=("Segoe UI", 12, "bold"),
            bg="#E9ECEF",
            fg="#212529",
            anchor="w",
            justify="left",
            padx=12,
            pady=10,
            relief="groove",
        )
        self.lbl_result_banner.pack(side="left", fill="x", expand=True)

        self.btn_open_dataset = ttk.Button(
            frm_banner_row, text="Открыть датасет", command=self._open_current_dataset
        )
        self.btn_open_dataset.pack(side="right", padx=(8, 0), fill="y")

        cols_hist = ("time", "scanned", "status", "tk", "our_code", "dataset_row", "source")
        self.tree_history = ttk.Treeview(frm_check, columns=cols_hist, show="headings", height=10)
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

        self.tree_history.column("time", width=75, anchor="center")
        self.tree_history.column("scanned", width=170)
        self.tree_history.column("status", width=115, anchor="center")
        self.tree_history.column("tk", width=85, anchor="center")
        self.tree_history.column("our_code", width=170)
        self.tree_history.column("dataset_row", width=80, anchor="center")
        self.tree_history.column("source", width=240)

        scrollbar = ttk.Scrollbar(frm_check, orient="vertical", command=self.tree_history.yview)
        self.tree_history.configure(yscrollcommand=scrollbar.set)
        self.tree_history.tag_configure("found", background="#E8F5E9", foreground="#1B5E20")
        self.tree_history.tag_configure("archive", background="#FFF8E1", foreground="#8D6E00")
        self.tree_history.tag_configure("partial_dalli", background="#FFF8E1", foreground="#8D6E00")
        self.tree_history.tag_configure("missing", background="#FFEBEE", foreground="#B71C1C")
        self.tree_history.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=(0, 6))
        scrollbar.pack(side="right", fill="y", padx=(0, 6), pady=(0, 6))
        self._bind_copy_and_menu(self.tree_history, is_files=False)

        # --- 4. Финализация и итоговая сверка ---
        frm_final = ttk.LabelFrame(self.root, text="4. Финализация и итоговая сверка")
        frm_final.pack(fill="x", **pad)

        self.lbl_final_stats = ttk.Label(
            frm_final,
            text="Отсканировано из датасета: 0 из 0 | Не отсканировано: 0",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_final_stats.pack(side="left", padx=10, pady=8)

        ttk.Button(
            frm_final,
            text="Выгрузить итоговую сверку (.xlsx)...",
            style="Accent.TButton",
            command=self._export_final_reconciliation,
        ).pack(side="right", padx=10, pady=6)

        # --- Ватермарка / Дисклеймер ---
        lbl_disclaimer = ttk.Label(
            self.root,
            text=(
                "Данные датасета формируются на основе заложенной в программу информации и не являются истиной в последней инстанции — "
                "обязательно сверяйте как минимум количество строк, распознанных программой, с исходным PDF-файлом."
            ),
            foreground="#6C757D",
            font=("Segoe UI", 8, "italic"),
            wraplength=1080,
            justify="center",
        )
        lbl_disclaimer.pack(fill="x", padx=10, pady=(0, 6))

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
            self.btn_connect.config(text="Подключить")
            self.lbl_port_status.config(text="Отключен", foreground="gray")
        else:
            port = self.port_var.get()
            if not port:
                messagebox.showwarning("Сканер", "Не выбран COM-порт.")
                return
            self._connect_port(port, silent=False)

    def _connect_port(self, port: str, silent: bool = False) -> None:
        try:
            self.scanner.connect(port)
            self.btn_connect.config(text="Отключить")
            self.lbl_port_status.config(text=f"Подключен: {port}", foreground="green")
        except Exception as exc:
            self.btn_connect.config(text="Подключить")
            self.lbl_port_status.config(text=f"Ошибка {port}", foreground="red")
            if not silent:
                messagebox.showerror("Ошибка COM-порта", f"Не удалось открыть {port}:\n{exc}")

    def _handle_scanner_error(self, err: str) -> None:
        self.scanner.disconnect()
        self.btn_connect.config(text="Подключить")
        self.lbl_port_status.config(text="Ошибка связи", foreground="red")
        self._set_banner(f"Ошибка сканера: {err}", "#F8D7DA", "#721C24")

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
        self.lbl_final_stats.config(
            text=f"Отсканировано из датасета: {found_cnt} из {total} | Не отсканировано: {missing_cnt}"
        )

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
    root = tk.Tk()
    TkScannerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
