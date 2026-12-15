import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from core.models import ReconciliationSession, ShipmentRecord, format_full_dt
from ui.theme import AppTheme
from ui.widgets import (
    CardFrame,
    SegmentedTabs,
    StatusBanner,
    bind_entry_clipboard,
    sort_treeview,
)


class WorkspacePanel(tk.Frame):
    """Правая рабочая область: метаданные сверки, ввод ШК, фильтр даты, вкладки и прогресс."""

    ALL_DATES_LABEL = "Все даты"

    def __init__(
        self,
        parent: tk.Widget,
        theme: AppTheme,
        root: tk.Tk,
        manual_code_var: tk.StringVar,
        search_mode_var: tk.StringVar,
        date_filter_var: tk.StringVar,
        on_submit_code: Callable[[], None],
        on_append_pdf: Callable[[], None],
        on_save_excel: Callable[[], None],
        on_open_dataset: Callable[[], None],
        on_open_pdf: Callable[[str], None],
        on_export_log: Callable[[], None],
        on_export_final: Callable[[], None],
        on_date_filter_change: Callable[[], None],
    ) -> None:
        c = theme.colors
        super().__init__(parent, bg=c["bg_page"])
        self.theme = theme
        self.root = root
        self._on_open_pdf = on_open_pdf
        self._file_paths_by_iid: Dict[str, str] = {}
        self.date_filter_var = date_filter_var

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # === 1. Карточка активной сверки и сканирования ===
        top_card = CardFrame(self, theme, title="Активная сверка и сканирование", padding=(14, 10))
        top_card.grid(row=0, column=0, sticky="ew", pady=(0, theme.px(10)))

        if top_card.actions is not None:
            ttk.Button(
                top_card.actions, text="+ Догрузить PDF", command=on_append_pdf
            ).pack(side="left", padx=(0, theme.px(6)))
            ttk.Button(
                top_card.actions, text="Сохранить Excel...", command=on_save_excel
            ).pack(side="left", padx=(0, theme.px(6)))
            ttk.Button(
                top_card.actions, text="Открыть датасет", command=on_open_dataset
            ).pack(side="left")

        body_top = top_card.body
        body_top.columnconfigure(1, weight=1)

        # --- Панель метаданных сверки (без точек, чистые блоки + Начата / Завершена) ---
        meta_box = tk.Frame(
            body_top,
            bg=c["bg_subtle"],
            highlightbackground=c["border"],
            highlightthickness=1,
            padx=theme.px(10),
            pady=theme.px(7),
        )
        meta_box.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, theme.px(10)))

        meta_row1 = tk.Frame(meta_box, bg=c["bg_subtle"])
        meta_row1.pack(fill="x")

        self._meta_vals: Dict[str, tk.Label] = {}
        for key, title in (
            ("tk", "ТК"),
            ("files", "PDF"),
            ("rows", "Строк"),
            ("unique", "Уник. кодов"),
            ("status", "Статус"),
        ):
            cell = tk.Frame(meta_row1, bg=c["bg_subtle"])
            cell.pack(side="left", padx=(0, theme.px(18)))
            tk.Label(
                cell, text=f"{title}:", bg=c["bg_subtle"], fg=c["text_muted"],
                font=(theme.font_ui, 8),
            ).pack(side="left", padx=(0, theme.px(4)))
            val = tk.Label(
                cell, text="—", bg=c["bg_subtle"], fg=c["text_primary"],
                font=(theme.font_ui, 9, "bold"),
            )
            val.pack(side="left")
            self._meta_vals[key] = val

        meta_row2 = tk.Frame(meta_box, bg=c["bg_subtle"])
        meta_row2.pack(fill="x", pady=(theme.px(5), 0))

        for key, title in (
            ("started", "Начата"),
            ("closed", "Завершена"),
        ):
            cell = tk.Frame(meta_row2, bg=c["bg_subtle"])
            cell.pack(side="left", padx=(0, theme.px(22)))
            tk.Label(
                cell, text=f"{title}:", bg=c["bg_subtle"], fg=c["text_muted"],
                font=(theme.font_ui, 8),
            ).pack(side="left", padx=(0, theme.px(4)))
            val = tk.Label(
                cell, text="—", bg=c["bg_subtle"], fg=c["text_secondary"],
                font=(theme.font_ui, 8, "bold"),
            )
            val.pack(side="left")
            self._meta_vals[key] = val

        date_box = tk.Frame(meta_row2, bg=c["bg_subtle"])
        date_box.pack(side="right")
        tk.Label(
            date_box, text="Дата из акта:", bg=c["bg_subtle"], fg=c["text_muted"],
            font=(theme.font_ui, 8),
        ).pack(side="left", padx=(0, theme.px(6)))
        self.cmb_date_filter = ttk.Combobox(
            date_box,
            textvariable=self.date_filter_var,
            values=[self.ALL_DATES_LABEL],
            state="readonly",
            width=13,
        )
        self.cmb_date_filter.pack(side="left")
        self.cmb_date_filter.bind("<<ComboboxSelected>>", lambda _e: on_date_filter_change())

        # --- Ряд ввода штрихкода ---
        ttk.Label(body_top, text="ШК / номер:").grid(
            row=1, column=0, sticky="w", padx=(0, theme.px(8)), pady=(0, theme.px(6))
        )
        self.ent_manual = tk.Entry(
            body_top,
            textvariable=manual_code_var,
            font=(theme.font_mono, 11),
            bg="#FFFFFF",
            fg=c["text_primary"],
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["blue"],
        )
        self.ent_manual.grid(
            row=1, column=1, sticky="ew", padx=(0, theme.px(8)), ipady=theme.px(4), pady=(0, theme.px(6))
        )
        self.ent_manual.bind("<Return>", lambda _e: on_submit_code())
        bind_entry_clipboard(root, self.ent_manual)

        self.btn_submit = ttk.Button(
            body_top,
            text="Проверить",
            style="Accent.TButton",
            command=on_submit_code,
        )
        self.btn_submit.grid(row=1, column=2, sticky="e", pady=(0, theme.px(6)))

        # --- Ряд опций поиска и фильтра по дню отгрузки ---
        ttk.Label(body_top, text="Поиск:", style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, theme.px(8)), pady=(0, theme.px(8))
        )
        opts_row = tk.Frame(body_top, bg=c["bg_card"])
        opts_row.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(0, theme.px(8)))

        ttk.Radiobutton(
            opts_row, text="По части строки", variable=search_mode_var, value="partial"
        ).pack(side="left", padx=(0, theme.px(12)))
        ttk.Radiobutton(
            opts_row, text="Целый номер", variable=search_mode_var, value="exact"
        ).pack(side="left")

        # --- Баннер результата ---
        self.banner = StatusBanner(body_top, theme)
        self.banner.grid(row=3, column=0, columnspan=3, sticky="ew")

        # === 2. Карточка таблиц с вкладками ===
        table_card = CardFrame(self, theme, padding=(14, 12))
        table_card.grid(row=1, column=0, sticky="nsew", pady=(0, theme.px(10)))
        table_card.body.columnconfigure(0, weight=1)
        table_card.body.rowconfigure(1, weight=1)

        tabs_bar = tk.Frame(table_card.body, bg=c["bg_card"])
        tabs_bar.grid(row=0, column=0, sticky="ew", pady=(0, theme.px(10)))
        tabs_bar.columnconfigure(1, weight=1)

        self.tabs = SegmentedTabs(
            tabs_bar,
            theme,
            tabs=[
                ("reverse", "Последовательная сверка (0)"),
                ("log", "Журнал сканирования (0)"),
                ("files", "Файлы акта (0)"),
            ],
            on_change=self._switch_tab,
            initial="reverse",
        )
        self.tabs.grid(row=0, column=0, sticky="w")

        tab_actions = tk.Frame(tabs_bar, bg=c["bg_card"])
        tab_actions.grid(row=0, column=2, sticky="e")
        self.btn_open_pdf = ttk.Button(
            tab_actions,
            text="Открыть PDF в браузере",
            command=self._open_selected_pdf,
        )
        self.btn_export_log = ttk.Button(
            tab_actions,
            text="Выгрузить журнал (.xlsx)...",
            command=on_export_log,
        )
        self.btn_export_log.pack(side="right")

        self._tab_container = tk.Frame(table_card.body, bg=c["bg_card"])
        self._tab_container.grid(row=1, column=0, sticky="nsew")
        self._tab_container.columnconfigure(0, weight=1)
        self._tab_container.rowconfigure(0, weight=1)

        self._frame_reverse = self._build_scan_tree(self._tab_container, is_reverse=True)
        self._frame_log = self._build_scan_tree(self._tab_container, is_reverse=False)
        self._frame_files = self._build_files_tree(self._tab_container)

        self._frame_reverse.grid(row=0, column=0, sticky="nsew")
        self._frame_log.grid(row=0, column=0, sticky="nsew")
        self._frame_files.grid(row=0, column=0, sticky="nsew")
        self._frame_reverse.tkraise()

        # === 3. Нижняя карточка: Прогресс и итоговая сверка ===
        final_card = CardFrame(self, theme, padding=(14, 10))
        final_card.grid(row=2, column=0, sticky="ew")
        final_body = final_card.body
        final_body.columnconfigure(0, weight=1)
        final_body.rowconfigure(0, weight=1)

        prog_box = tk.Frame(final_body, bg=c["bg_card"])
        prog_box.grid(row=0, column=0, sticky="ew", padx=(0, theme.px(16)))

        self.lbl_final_stats = ttk.Label(
            prog_box,
            text="Отсканировано из датасета: 0 из 0 (0%) | Не отсканировано: 0",
            font=(theme.font_ui, 10, "bold"),
        )
        self.lbl_final_stats.pack(anchor="w")

        self.progress_bar = ttk.Progressbar(
            prog_box,
            style="Giper.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            maximum=100,
            value=0,
        )
        self.progress_bar.pack(fill="x", pady=(theme.px(5), 0))

        ttk.Button(
            final_body,
            text="Выгрузить итоговую сверку (.xlsx)...",
            style="Accent.TButton",
            command=on_export_final,
        ).grid(row=0, column=1, sticky="nse")

    def _build_scan_tree(self, parent: tk.Widget, is_reverse: bool) -> tk.Frame:
        c = self.theme.colors
        t = self.theme
        frame = tk.Frame(parent, bg=c["bg_card"])
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        cols = ("time", "scanned", "status", "tk", "our_code", "dataset_row", "source")
        tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        headings = {
            "time": "Время",
            "scanned": "Отсканирован ШК" if not is_reverse else "ШК в датасете",
            "status": "Результат",
            "tk": "ТК",
            "our_code": "Наш номер заказа",
            "dataset_row": "№ строки",
            "source": "Файл / Источник",
        }
        col_specs = [
            ("time", t.px(76), t.px(64), "center", False),
            ("scanned", t.px(170), t.px(110), "w", True),
            ("status", t.px(125), t.px(95), "center", False),
            ("tk", t.px(82), t.px(65), "center", False),
            ("our_code", t.px(160), t.px(100), "w", True),
            ("dataset_row", t.px(78), t.px(64), "center", False),
            ("source", t.px(210), t.px(120), "w", True),
        ]
        for col, width, minw, anchor, stretch in col_specs:
            tree.heading(
                col,
                text=headings[col],
                command=lambda k=col, tr=tree: sort_treeview(tr, k, False),
            )
            tree.column(col, width=width, minwidth=minw, anchor=anchor, stretch=stretch)

        tree.tag_configure("found", background=c["ok_bg"], foreground=c["ok_fg"])
        tree.tag_configure("archive", background=c["warn_bg"], foreground=c["warn_fg"])
        tree.tag_configure("partial_dalli", background=c["warn_bg"], foreground=c["warn_fg"])
        tree.tag_configure("missing", background=c["err_bg"], foreground=c["err_fg"])

        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self._bind_scan_tree_menu(tree)

        if is_reverse:
            self.tree_reverse = tree
        else:
            self.tree_log = tree
        return frame

    def _build_files_tree(self, parent: tk.Widget) -> tk.Frame:
        c = self.theme.colors
        t = self.theme
        frame = tk.Frame(parent, bg=c["bg_card"])
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        cols = ("file", "tk", "date", "added", "unique", "rows", "status")
        self.tree_files = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        headings = {
            "file": "Файл",
            "tk": "ТК",
            "date": "Дата акта",
            "added": "Дата добавления",
            "unique": "Уник. кодов",
            "rows": "Всего строк",
            "status": "Статус",
        }
        col_specs = [
            ("file", t.px(195), t.px(120), "w", True),
            ("tk", t.px(75), t.px(60), "center", False),
            ("date", t.px(88), t.px(75), "center", False),
            ("added", t.px(122), t.px(105), "center", False),
            ("unique", t.px(84), t.px(68), "center", False),
            ("rows", t.px(84), t.px(68), "center", False),
            ("status", t.px(175), t.px(120), "center", True),
        ]
        for col, width, minw, anchor, stretch in col_specs:
            self.tree_files.heading(
                col,
                text=headings[col],
                command=lambda k=col: sort_treeview(self.tree_files, k, False),
            )
            self.tree_files.column(col, width=width, minwidth=minw, anchor=anchor, stretch=stretch)

        self.tree_files.tag_configure("found", background=c["ok_bg"], foreground=c["ok_fg"])
        self.tree_files.tag_configure("partial_dalli", background=c["warn_bg"], foreground=c["warn_fg"])
        self.tree_files.tag_configure("missing", background=c["err_bg"], foreground=c["err_fg"])

        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree_files.yview)
        self.tree_files.configure(yscrollcommand=scroll.set)
        self.tree_files.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self._bind_files_tree_menu()
        self.tree_files.bind("<Double-1>", lambda _e: self._open_selected_pdf())
        return frame

    def _copy_text(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _bind_scan_tree_menu(self, tree: ttk.Treeview) -> None:
        menu = tk.Menu(self.root, tearoff=0)

        def _copy_col(col_idx: int) -> None:
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0], "values")
                if col_idx < len(vals):
                    self._copy_text(str(vals[col_idx]))

        def _copy_row() -> None:
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0], "values")
                self._copy_text("\t".join(str(v) for v in vals))

        menu.add_command(label="Копировать ШК", command=lambda: _copy_col(1))
        menu.add_command(label="Копировать наш номер заказа", command=lambda: _copy_col(4))
        menu.add_command(label="Копировать всю строку", command=_copy_row)

        def _on_rclick(event: tk.Event) -> None:
            row_id = tree.identify_row(event.y)
            if row_id:
                tree.selection_set(row_id)
                menu.tk_popup(event.x_root, event.y_root)

        tree.bind("<Button-3>", _on_rclick)
        tree.bind("<Control-c>", lambda _e: _copy_col(1))

    def _bind_files_tree_menu(self) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Открыть PDF в браузере", command=self._open_selected_pdf)
        menu.add_separator()
        menu.add_command(
            label="Копировать имя файла",
            command=lambda: self._copy_file_col(0),
        )

        def _on_rclick(event: tk.Event) -> None:
            row_id = self.tree_files.identify_row(event.y)
            if row_id:
                self.tree_files.selection_set(row_id)
                menu.tk_popup(event.x_root, event.y_root)

        self.tree_files.bind("<Button-3>", _on_rclick)

    def _copy_file_col(self, col_idx: int) -> None:
        sel = self.tree_files.selection()
        if sel:
            vals = self.tree_files.item(sel[0], "values")
            if col_idx < len(vals):
                self._copy_text(str(vals[col_idx]))

    def _open_selected_pdf(self) -> None:
        sel = self.tree_files.selection()
        path = self._file_paths_by_iid.get(sel[0], "") if sel else ""
        self._on_open_pdf(path)

    def _switch_tab(self, key: str) -> None:
        if key == "reverse":
            self._frame_reverse.tkraise()
            self.btn_open_pdf.pack_forget()
            self.btn_export_log.pack(side="right")
        elif key == "log":
            self._frame_log.tkraise()
            self.btn_open_pdf.pack_forget()
            self.btn_export_log.pack(side="right")
        else:
            self._frame_files.tkraise()
            self.btn_export_log.pack_forget()
            self.btn_open_pdf.pack(side="right")

    def focus_scan_input(self) -> None:
        self.ent_manual.focus_set()

    def set_available_dates(self, dates: List[str]) -> None:
        values = [self.ALL_DATES_LABEL] + dates
        self.cmb_date_filter["values"] = values
        if self.date_filter_var.get() not in values:
            self.date_filter_var.set(self.ALL_DATES_LABEL)

    def get_active_date_filter(self) -> Optional[str]:
        val = self.date_filter_var.get()
        if not val or val == self.ALL_DATES_LABEL:
            return None
        return val

    def set_session_meta(self, sess: Optional[ReconciliationSession], unique_tk_count: int) -> None:
        c = self.theme.colors
        if sess is None:
            for k in self._meta_vals:
                self._meta_vals[k].config(text="—", fg=c["text_muted"])
            return

        status_lbl = sess.get_status_label()
        st_fg = c["ok_fg"] if status_lbl == "Готово" else (c["blue"] if status_lbl == "В работе" else c["text_primary"])

        self._meta_vals["tk"].config(text=sess.tk or "—", fg=c["text_primary"])
        self._meta_vals["files"].config(text=str(len(sess.source_files)), fg=c["text_primary"])
        self._meta_vals["rows"].config(text=str(len(sess.records)), fg=c["text_primary"])
        self._meta_vals["unique"].config(text=str(unique_tk_count), fg=c["text_primary"])
        self._meta_vals["status"].config(text=status_lbl, fg=st_fg)
        self._meta_vals["started"].config(text=format_full_dt(sess.created_at), fg=c["text_primary"])
        self._meta_vals["closed"].config(
            text=format_full_dt(sess.closed_at) if sess.closed_at else "—",
            fg=c["text_primary"] if sess.closed_at else c["text_muted"],
        )

    def refresh_files(self, sess: Optional[ReconciliationSession], exists_fn: Callable[[str], bool]) -> None:
        for item in self.tree_files.get_children():
            self.tree_files.delete(item)
        self._file_paths_by_iid.clear()

        if sess is None:
            self.tabs.set_label("files", "Файлы акта (0)")
            return

        found_rows = {
            e["dataset_row"]
            for e in sess.scan_log
            if e.get("status") == "НАЙДЕНО" and isinstance(e.get("dataset_row"), int)
        }
        file_totals: Dict[str, int] = {}
        file_found: Dict[str, int] = {}
        for idx, rec in enumerate(sess.records, start=1):
            fname = rec.source_file
            file_totals[fname] = file_totals.get(fname, 0) + 1
            if idx in found_rows:
                file_found[fname] = file_found.get(fname, 0) + 1

        for sf in sess.source_files:
            added_str = format_full_dt(sf.added_at or sess.created_at)
            total_f = file_totals.get(sf.file_name, sf.row_count)
            found_f = file_found.get(sf.file_name, 0)

            if sf.error:
                status = f"Ошибка: {sf.error}"
                tag = "missing"
            elif total_f > 0 and found_f >= total_f:
                status = f"Отсканировано всё ({found_f}/{total_f})"
                tag = "found"
            elif found_f > 0:
                status = f"В работе ({found_f}/{total_f})"
                tag = "partial_dalli"
            else:
                status = f"Не отсканировано (0/{total_f})"
                tag = "missing"

            if sf.file_path and not exists_fn(sf.file_path):
                status += " • нет PDF"

            iid = self.tree_files.insert(
                "",
                "end",
                values=(
                    sf.file_name,
                    sf.tk,
                    sf.act_date or "-",
                    added_str,
                    sf.unique_tk_codes,
                    sf.row_count,
                    status,
                ),
                tags=(tag,),
            )
            self._file_paths_by_iid[iid] = sf.file_path

        self.tabs.set_label("files", f"Файлы акта ({len(sess.source_files)})")

    def refresh_tables(
        self,
        scan_log: List[dict],
        reverse_rows: List[Tuple[tuple, str]],
        highlight_dataset_row: Optional[int] = None,
    ) -> None:
        for item in self.tree_log.get_children():
            self.tree_log.delete(item)

        for e in reversed(scan_log):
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
            self.tree_log.insert(
                "",
                "end",
                values=(
                    e.get("time", ""),
                    e.get("scanned", ""),
                    e.get("status_display", st),
                    rec.tk if rec else "-",
                    rec.our_code if rec else "-",
                    e.get("dataset_row", "-"),
                    e.get("source", "-"),
                ),
                tags=(tag,),
            )

        for item in self.tree_reverse.get_children():
            self.tree_reverse.delete(item)
        for values, tag in reverse_rows:
            # values[5] — № строки в датасете (1-based int)
            row_iid = str(values[5]) if len(values) > 5 else ""
            if row_iid and not self.tree_reverse.exists(row_iid):
                self.tree_reverse.insert("", "end", iid=row_iid, values=values, tags=(tag,))
            else:
                self.tree_reverse.insert("", "end", values=values, tags=(tag,))

        if highlight_dataset_row is not None:
            target_iid = str(highlight_dataset_row)
            if self.tree_reverse.exists(target_iid):
                self.tree_reverse.selection_set(target_iid)
                self.tree_reverse.focus(target_iid)
                self.tree_reverse.see(target_iid)

        self.tabs.set_label("reverse", f"Последовательная сверка ({len(reverse_rows)})")
        self.tabs.set_label("log", f"Журнал сканирования ({len(scan_log)})")

    def update_progress(self, found_cnt: int, total: int, date_filter: Optional[str] = None) -> None:
        missing_cnt = max(0, total - found_cnt)
        pct = int(round((found_cnt / total) * 100)) if total > 0 else 0
        prefix = f"Отсканировано ({date_filter})" if date_filter else "Отсканировано из датасета"
        self.lbl_final_stats.config(
            text=f"{prefix}: {found_cnt} из {total} ({pct}%) | Не отсканировано: {missing_cnt}"
        )
        self.progress_bar["value"] = pct
        self.progress_bar.configure(
            style="GiperDone.Horizontal.TProgressbar"
            if (total > 0 and found_cnt >= total)
            else "Giper.Horizontal.TProgressbar"
        )
