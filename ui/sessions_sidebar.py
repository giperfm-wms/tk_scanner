import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from core.models import ReconciliationSession, format_full_dt
from ui.theme import AppTheme
from ui.widgets import CardFrame


class SessionsSidebar(CardFrame):
    """Левая панель управления сверками: дата начала, ТК, кол-во PDF, прогресс и цветной статус."""

    def __init__(
        self,
        parent: tk.Widget,
        theme: AppTheme,
        show_closed_var: tk.BooleanVar,
        on_new_pdf: Callable[[], None],
        on_load_excel: Callable[[], None],
        on_select_session: Callable[[str], None],
        on_toggle_close_reopen: Callable[[str], None],
        on_delete_session: Callable[[str], None],
        on_append_pdf: Callable[[str], None],
        on_filter_change: Callable[[], None],
        on_sort_change: Callable[[str], None],
    ) -> None:
        super().__init__(parent, theme, title="Сверки")
        c = theme.colors
        self._on_select_session = on_select_session
        self._on_toggle_close_reopen = on_toggle_close_reopen
        self._on_delete_session = on_delete_session
        self._on_append_pdf = on_append_pdf
        self._on_sort_change = on_sort_change

        self._sessions_by_id: Dict[str, ReconciliationSession] = {}
        self._active_id: Optional[str] = None
        self._row_widgets: Dict[str, tk.Frame] = {}
        self._header_labels: Dict[str, tk.Label] = {}
        self._sort_by = "date"
        self._sort_desc = True

        if self.actions is not None:
            ttk.Checkbutton(
                self.actions,
                text="Показать закрытые",
                variable=show_closed_var,
                command=on_filter_change,
            ).pack(side="right")

        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(1, weight=1)

        # --- Верхние кнопки создания сверки ---
        top_btns = tk.Frame(self.body, bg=c["bg_card"])
        top_btns.grid(row=0, column=0, sticky="ew", pady=(0, theme.px(8)))
        top_btns.columnconfigure(0, weight=3)
        top_btns.columnconfigure(1, weight=2)

        ttk.Button(
            top_btns,
            text="+ Новая сверка (PDF)",
            style="Accent.TButton",
            command=on_new_pdf,
        ).grid(row=0, column=0, sticky="ew", padx=(0, theme.px(6)))

        ttk.Button(
            top_btns,
            text="Из Excel...",
            command=on_load_excel,
        ).grid(row=0, column=1, sticky="ew")

        # --- Таблица сверок (кастомный список с цветной ячейкой статуса) ---
        table_wrap = tk.Frame(
            self.body,
            bg=c["bg_card"],
            highlightbackground=c["border"],
            highlightthickness=1,
        )
        table_wrap.grid(row=1, column=0, sticky="nsew")
        table_wrap.columnconfigure(0, weight=1)
        table_wrap.rowconfigure(1, weight=1)

        # Шапка таблицы (кликабельные заголовки для сортировки)
        hdr = tk.Frame(table_wrap, bg=c["bg_subtle"], highlightbackground=c["border"], highlightthickness=0)
        hdr.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._configure_grid_cols(hdr)

        col_defs = [
            ("date", "Дата начала", "w", True),
            ("tk", "ТК", "center", True),
            ("pdfs", "PDF", "center", False),
            ("prog", "Прогресс", "center", False),
            ("status", "Статус", "center", True),
        ]
        for idx, (key, title, anchor, sortable) in enumerate(col_defs):
            lbl = tk.Label(
                hdr,
                text=title,
                bg=c["bg_subtle"],
                fg=c["text_primary"],
                font=(theme.font_ui, 8, "bold"),
                anchor=anchor,
                padx=theme.px(6),
                pady=theme.px(6),
                cursor="hand2" if sortable else "",
            )
            lbl.grid(row=0, column=idx, sticky="ew")
            if sortable:
                lbl.bind("<Button-1>", lambda _e, k=key: self._on_sort_change(k))
            self._header_labels[key] = lbl

        tk.Frame(hdr, bg=c["border"], height=1).grid(
            row=1, column=0, columnspan=5, sticky="ew"
        )

        # Прокручиваемая область строк
        self._canvas = tk.Canvas(
            table_wrap, bg=c["bg_card"], highlightthickness=0, bd=0
        )
        self._canvas.grid(row=1, column=0, sticky="nsew")

        scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self._canvas.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self._canvas.configure(yscrollcommand=scroll.set)

        self._rows_frame = tk.Frame(self._canvas, bg=c["bg_card"])
        self._canvas_win = self._canvas.create_window((0, 0), window=self._rows_frame, anchor="nw")

        self._rows_frame.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._canvas_win, width=e.width),
        )
        self._canvas.bind("<MouseWheel>", self._on_mousewheel)
        self._rows_frame.bind("<MouseWheel>", self._on_mousewheel)

        # --- Нижняя панель действий ---
        bot_btns = tk.Frame(self.body, bg=c["bg_card"])
        bot_btns.grid(row=2, column=0, sticky="ew", pady=(theme.px(8), 0))
        bot_btns.columnconfigure(0, weight=1)

        self.btn_close_reopen = ttk.Button(
            bot_btns,
            text="Завершить сверку",
            command=self._trigger_close_reopen,
        )
        self.btn_close_reopen.grid(row=0, column=0, sticky="ew", padx=(0, theme.px(6)))

        self.btn_delete = ttk.Button(
            bot_btns,
            text="Удалить",
            style="Danger.TButton",
            command=self._trigger_delete,
        )
        self.btn_delete.grid(row=0, column=1, sticky="e")

        self._ctx_menu = tk.Menu(self, tearoff=0)

    def _configure_grid_cols(self, frame: tk.Frame) -> None:
        t = self.theme
        frame.columnconfigure(0, weight=3, minsize=t.px(116))  # Дата начала
        frame.columnconfigure(1, weight=2, minsize=t.px(64))   # ТК
        frame.columnconfigure(2, weight=1, minsize=t.px(38))   # PDF
        frame.columnconfigure(3, weight=2, minsize=t.px(68))   # Прогресс
        frame.columnconfigure(4, weight=2, minsize=t.px(82))   # Статус

    def _on_mousewheel(self, event: tk.Event) -> None:
        top, bot = self._canvas.yview()
        if top <= 0.0 and bot >= 1.0:
            return
        delta = -1 if event.delta > 0 else 1
        if delta < 0 and top <= 0.0:
            self._canvas.yview_moveto(0.0)
            return
        if delta > 0 and bot >= 1.0:
            return
        self._canvas.yview_scroll(delta, "units")
        new_top, _ = self._canvas.yview()
        if new_top < 0.0:
            self._canvas.yview_moveto(0.0)

    def set_sort_indicator(self, sort_by: str, sort_desc: bool) -> None:
        self._sort_by = sort_by
        self._sort_desc = sort_desc
        base_titles = {"date": "Дата начала", "tk": "ТК", "status": "Статус"}
        arrow = " ↓" if sort_desc else " ↑"
        for k, title in base_titles.items():
            lbl = self._header_labels.get(k)
            if lbl:
                lbl.config(text=f"{title}{arrow}" if k == sort_by else title)

    def selected_id(self) -> Optional[str]:
        return self._active_id

    def _trigger_close_reopen(self) -> None:
        if self._active_id:
            self._on_toggle_close_reopen(self._active_id)

    def _trigger_delete(self) -> None:
        if self._active_id:
            self._on_delete_session(self._active_id)

    def _show_context_menu(self, event: tk.Event, sid: str) -> None:
        self._on_select_session(sid)
        sess = self._sessions_by_id.get(sid)
        self._ctx_menu.delete(0, "end")
        if sess and not sess.is_closed:
            self._ctx_menu.add_command(
                label="Догрузить PDF в эту сверку...",
                command=lambda s=sid: self._on_append_pdf(s),
            )
            self._ctx_menu.add_command(
                label="Завершить сверку",
                command=lambda s=sid: self._on_toggle_close_reopen(s),
            )
        elif sess and sess.is_closed:
            self._ctx_menu.add_command(
                label="Вернуть сверку в работу",
                command=lambda s=sid: self._on_toggle_close_reopen(s),
            )
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(
            label="Удалить сверку",
            command=lambda s=sid: self._on_delete_session(s),
        )
        self._ctx_menu.tk_popup(event.x_root, event.y_root)

    def _status_colors(self, status_label: str) -> Tuple[str, str]:
        c = self.theme.colors
        if status_label == "Готово":
            return c["ok_bg"], c["ok_fg"]
        if status_label == "В работе":
            return c["info_bg"], c["info_fg"]
        if status_label == "Закрыта":
            return c["bg_subtle"], c["text_muted"]
        return c["warn_bg"], c["warn_fg"]

    def refresh(
        self,
        sessions: List[ReconciliationSession],
        active_id: Optional[str],
    ) -> None:
        c = self.theme.colors
        t = self.theme
        self._sessions_by_id = {s.session_id: s for s in sessions}
        self._active_id = active_id if active_id in self._sessions_by_id else None

        for child in self._rows_frame.winfo_children():
            child.destroy()
        self._row_widgets.clear()

        if not sessions:
            tk.Label(
                self._rows_frame,
                text="Нет сверок. Нажмите «+ Новая сверка (PDF)».",
                bg=c["bg_card"],
                fg=c["text_muted"],
                font=(t.font_ui, 9),
                pady=t.px(20),
            ).pack(fill="x")
        else:
            for s in sessions:
                is_cur = s.session_id == self._active_id
                row_bg = c["blue_soft"] if is_cur else c["bg_card"]
                row_fg = c["blue"] if is_cur else c["text_primary"]

                row = tk.Frame(self._rows_frame, bg=row_bg, cursor="hand2")
                row.pack(fill="x")
                self._configure_grid_cols(row)

                found, total = s.get_progress()
                status_lbl = s.get_status_label()
                st_bg, st_fg = self._status_colors(status_lbl)

                lbl_date = tk.Label(
                    row,
                    text=format_full_dt(s.created_at),
                    bg=row_bg,
                    fg=row_fg,
                    font=(t.font_ui, 8, "bold" if is_cur else "normal"),
                    anchor="w",
                    padx=t.px(6),
                    pady=t.px(7),
                )
                lbl_date.grid(row=0, column=0, sticky="ew")

                lbl_tk = tk.Label(
                    row,
                    text=s.tk or "-",
                    bg=row_bg,
                    fg=row_fg,
                    font=(t.font_ui, 9, "bold" if is_cur else "normal"),
                    anchor="center",
                    padx=t.px(4),
                )
                lbl_tk.grid(row=0, column=1, sticky="ew")

                lbl_pdfs = tk.Label(
                    row,
                    text=str(len(s.source_files)),
                    bg=row_bg,
                    fg=row_fg,
                    font=(t.font_ui, 9),
                    anchor="center",
                    padx=t.px(4),
                )
                lbl_pdfs.grid(row=0, column=2, sticky="ew")

                lbl_prog = tk.Label(
                    row,
                    text=f"{found}/{total}",
                    bg=row_bg,
                    fg=row_fg,
                    font=(t.font_ui, 9),
                    anchor="center",
                    padx=t.px(4),
                )
                lbl_prog.grid(row=0, column=3, sticky="ew")

                # Статус: окрашивается только бейдж статуса, а не вся строка
                status_wrap = tk.Frame(row, bg=row_bg)
                status_wrap.grid(row=0, column=4, sticky="ew", padx=t.px(4))
                lbl_status = tk.Label(
                    status_wrap,
                    text=status_lbl,
                    bg=st_bg,
                    fg=st_fg,
                    font=(t.font_ui, 8, "bold"),
                    padx=t.px(6),
                    pady=t.px(2),
                )
                lbl_status.pack(anchor="center")

                tk.Frame(row, bg=c["border"], height=1).grid(
                    row=1, column=0, columnspan=5, sticky="ew"
                )

                for w in (row, lbl_date, lbl_tk, lbl_pdfs, lbl_prog, status_wrap, lbl_status):
                    w.bind("<Button-1>", lambda _e, sid=s.session_id: self._on_select_session(sid))
                    w.bind("<Button-3>", lambda e, sid=s.session_id: self._show_context_menu(e, sid))
                    w.bind("<MouseWheel>", self._on_mousewheel)

                self._row_widgets[s.session_id] = row

        if self._active_id:
            cur = self._sessions_by_id[self._active_id]
            self.btn_close_reopen.config(
                state="normal",
                text="Вернуть в работу" if cur.is_closed else "Завершить сверку",
            )
            self.btn_delete.config(state="normal")
        else:
            self.btn_close_reopen.config(state="disabled", text="Завершить сверку")
            self.btn_delete.config(state="disabled")

        self._rows_frame.update_idletasks()
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._canvas.yview_moveto(0.0)
