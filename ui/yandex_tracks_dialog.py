import tkinter as tk
from tkinter import ttk
from typing import List, Optional

from ui.theme import AppTheme


class YandexDateDialog(tk.Toplevel):
    """Выбор даты отгрузки из Excel-таблицы трек-номеров Яндекса."""

    def __init__(
        self,
        parent: tk.Tk,
        theme: AppTheme,
        dates: List[str],
        total_rows: int,
        default_date: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self.theme = theme
        self.c = theme.colors
        self.selected_date: Optional[str] = None
        self.confirmed: bool = False

        self.title("Дата отгрузки — трек-номера Яндекс")
        self.configure(bg=self.c["bg_page"])
        self.resizable(False, False)
        self.transient(parent)

        options = ["Все даты"] + dates
        init_val = default_date if (default_date and default_date in dates) else (dates[0] if len(dates) == 1 else "Все даты")
        self.var_date = tk.StringVar(value=init_val)

        card = tk.Frame(
            self,
            bg=self.c["bg_card"],
            highlightbackground=self.c["border"],
            highlightthickness=1,
            padx=20,
            pady=16,
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        tk.Label(
            card,
            text="Сопоставление трек-номеров Яндекс",
            font=(theme.font_ui, 11, "bold"),
            bg=self.c["bg_card"],
            fg=self.c["text_primary"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        tk.Label(
            card,
            text=f"Найдено строк в таблице: {total_rows}. Выберите дату отгрузки:",
            font=(theme.font_ui, 9),
            bg=self.c["bg_card"],
            fg=self.c["text_muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        self.combo = ttk.Combobox(
            card,
            textvariable=self.var_date,
            values=options,
            state="readonly",
            width=26,
            font=(theme.font_ui, 9),
        )
        self.combo.pack(fill="x", pady=(0, 14))

        btns = tk.Frame(card, bg=self.c["bg_card"])
        btns.pack(fill="x")

        ttk.Button(
            btns,
            text="Сопоставить",
            style="Accent.TButton",
            command=self._on_ok,
        ).pack(side="right", padx=(8, 0))

        ttk.Button(
            btns,
            text="Пропустить",
            style="TButton",
            command=self._on_cancel,
        ).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.update_idletasks()
        px = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.winfo_width()) // 2)
        py = parent.winfo_rooty() + max(0, (parent.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{px}+{py}")
        self.grab_set()
        self.focus_set()

    def _on_ok(self) -> None:
        val = self.var_date.get().strip()
        self.selected_date = None if (not val or val == "Все даты") else val
        self.confirmed = True
        self.destroy()

    def _on_cancel(self) -> None:
        self.confirmed = False
        self.destroy()
