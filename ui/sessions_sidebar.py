import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional

from core.models import ReconciliationSession
from ui.theme import AppTheme
from ui.widgets import CardFrame, sort_treeview


class SessionsSidebar(CardFrame):
    """Левая панель управления сверками (сессиями документов)."""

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
    ) -> None:
        super().__init__(parent, theme, title="Сверки")
        c = theme.colors
        self._on_select_session = on_select_session
        self._on_toggle_close_reopen = on_toggle_close_reopen
        self._on_delete_session = on_delete_session
        self._on_append_pdf = on_append_pdf
        self._suppress_select = False
        self._sessions_by_id: dict[str, ReconciliationSession] = {}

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

        # --- Таблица сверок ---
        tree_box = tk.Frame(self.body, bg=c["bg_card"])
        tree_box.grid(row=1, column=0, sticky="nsew")
        tree_box.columnconfigure(0, weight=1)
        tree_box.rowconfigure(0, weight=1)

        cols = ("name", "tk", "progress", "status")
        self.tree = ttk.Treeview(
            tree_box,
            columns=cols,
            show="headings",
            selectmode="browse",
        )
        col_specs = [
            ("name", "Документ", theme.px(148), theme.px(105), "w", True),
            ("tk", "ТК", theme.px(66), theme.px(54), "center", False),
            ("progress", "Прогресс", theme.px(74), theme.px(62), "center", False),
            ("status", "Статус", theme.px(82), theme.px(68), "center", False),
        ]
        for col, title, width, minw, anchor, stretch in col_specs:
            self.tree.heading(
                col,
                text=title,
                command=lambda k=col: sort_treeview(self.tree, k, False),
            )
            self.tree.column(col, width=width, minwidth=minw, anchor=anchor, stretch=stretch)

        self.tree.tag_configure(
            "current",
            background=c["blue_soft"],
            foreground=c["blue"],
            font=(theme.font_ui, 9, "bold"),
        )
        self.tree.tag_configure("done", foreground=c["ok_fg"])
        self.tree.tag_configure("closed", foreground=c["text_muted"])

        scroll = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        self.tree.bind("<<TreeviewSelect>>", self._handle_tree_select)
        self._bind_context_menu()

        # --- Нижняя панель действий над выбранной сверкой ---
        bot_btns = tk.Frame(self.body, bg=c["bg_card"])
        bot_btns.grid(row=2, column=0, sticky="ew", pady=(theme.px(8), 0))
        bot_btns.columnconfigure(0, weight=1)
        bot_btns.columnconfigure(1, weight=0)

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

    def _bind_context_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)

        def _on_right_click(event: tk.Event) -> None:
            row_id = self.tree.identify_row(event.y)
            if not row_id:
                return
            self._suppress_select = True
            try:
                self.tree.selection_set(row_id)
            finally:
                self._suppress_select = False
            self._on_select_session(row_id)

            sess = self._sessions_by_id.get(row_id)
            menu.delete(0, "end")
            if sess and not sess.is_closed:
                menu.add_command(
                    label="Догрузить PDF в эту сверку...",
                    command=lambda sid=row_id: self._on_append_pdf(sid),
                )
                menu.add_command(
                    label="Завершить сверку",
                    command=lambda sid=row_id: self._on_toggle_close_reopen(sid),
                )
            elif sess and sess.is_closed:
                menu.add_command(
                    label="Вернуть сверку в работу",
                    command=lambda sid=row_id: self._on_toggle_close_reopen(sid),
                )
            menu.add_separator()
            menu.add_command(
                label="Удалить сверку",
                command=lambda sid=row_id: self._on_delete_session(sid),
            )
            menu.tk_popup(event.x_root, event.y_root)

        self.tree.bind("<Button-3>", _on_right_click)

    def _handle_tree_select(self, _event: tk.Event) -> None:
        if self._suppress_select:
            return
        sel = self.tree.selection()
        if sel:
            self._on_select_session(sel[0])

    def selected_id(self) -> Optional[str]:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _trigger_close_reopen(self) -> None:
        sid = self.selected_id()
        if sid:
            self._on_toggle_close_reopen(sid)

    def _trigger_delete(self) -> None:
        sid = self.selected_id()
        if sid:
            self._on_delete_session(sid)

    def refresh(
        self,
        sessions: List[ReconciliationSession],
        active_id: Optional[str],
    ) -> None:
        self._suppress_select = True
        try:
            self._sessions_by_id = {s.session_id: s for s in sessions}
            for item in self.tree.get_children():
                self.tree.delete(item)

            for s in sessions:
                found, total = s.get_progress()
                status_lbl = s.get_status_label()
                is_cur = s.session_id == active_id
                prefix = "● " if is_cur else ""
                tags: List[str] = []
                if is_cur:
                    tags.append("current")
                if s.is_closed:
                    tags.append("closed")
                elif total > 0 and found >= total:
                    tags.append("done")

                self.tree.insert(
                    "",
                    "end",
                    iid=s.session_id,
                    values=(
                        f"{prefix}{s.name}",
                        s.tk or "-",
                        f"{found} / {total}",
                        status_lbl,
                    ),
                    tags=tuple(tags),
                )

            if active_id and active_id in self._sessions_by_id:
                self.tree.selection_set(active_id)
                self.tree.see(active_id)
                cur = self._sessions_by_id[active_id]
                self.btn_close_reopen.config(
                    state="normal",
                    text="Вернуть в работу" if cur.is_closed else "Завершить сверку",
                )
                self.btn_delete.config(state="normal")
            else:
                self.btn_close_reopen.config(state="disabled", text="Завершить сверку")
                self.btn_delete.config(state="disabled")
        finally:
            self._suppress_select = False
