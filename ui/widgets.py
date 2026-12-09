import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from ui.theme import AppTheme


class CardFrame(tk.Frame):
    """Белая карточка giper.fm с рамкой 1px, заголовком и контейнером контента."""

    def __init__(
        self,
        parent: tk.Widget,
        theme: AppTheme,
        title: str = "",
        subtitle: str = "",
        padding: Tuple[int, int] = (14, 12),
    ) -> None:
        c = theme.colors
        super().__init__(
            parent,
            bg=c["bg_card"],
            highlightbackground=c["border"],
            highlightthickness=1,
            bd=0,
        )
        self.theme = theme
        px_x = theme.px(padding[0])
        px_y = theme.px(padding[1])

        self.columnconfigure(0, weight=1)

        self.header: Optional[tk.Frame] = None
        self.title_label: Optional[tk.Label] = None
        self.subtitle_label: Optional[tk.Label] = None
        self.actions: Optional[tk.Frame] = None

        row_idx = 0
        if title or subtitle:
            self.header = tk.Frame(self, bg=c["bg_card"])
            self.header.grid(row=0, column=0, sticky="ew", padx=px_x, pady=(px_y, theme.px(6)))
            self.header.columnconfigure(1, weight=1)

            titles_box = tk.Frame(self.header, bg=c["bg_card"])
            titles_box.grid(row=0, column=0, sticky="w")

            self.title_label = tk.Label(
                titles_box,
                text=title,
                bg=c["bg_card"],
                fg=c["text_primary"],
                font=(theme.font_ui, 10, "bold"),
            )
            self.title_label.pack(side="left")

            if subtitle:
                self.subtitle_label = tk.Label(
                    titles_box,
                    text=subtitle,
                    bg=c["bg_card"],
                    fg=c["text_muted"],
                    font=(theme.font_ui, 8),
                )
                self.subtitle_label.pack(side="left", padx=(theme.px(8), 0))

            self.actions = tk.Frame(self.header, bg=c["bg_card"])
            self.actions.grid(row=0, column=2, sticky="e")
            row_idx = 1

        self.rowconfigure(row_idx, weight=1)
        top_pad = 0 if row_idx == 1 else px_y
        self.body = tk.Frame(self, bg=c["bg_card"])
        self.body.grid(row=row_idx, column=0, sticky="nsew", padx=px_x, pady=(top_pad, px_y))


class SegmentedTabs(tk.Frame):
    """Переключатель вкладок в стиле сегментированных кнопок giper.fm."""

    def __init__(
        self,
        parent: tk.Widget,
        theme: AppTheme,
        tabs: List[Tuple[str, str]],
        on_change: Callable[[str], None],
        initial: Optional[str] = None,
    ) -> None:
        c = theme.colors
        super().__init__(
            parent,
            bg=c["bg_subtle"],
            highlightbackground=c["border"],
            highlightthickness=1,
            padx=theme.px(3),
            pady=theme.px(3),
        )
        self.theme = theme
        self._on_change = on_change
        self._buttons: Dict[str, tk.Label] = {}
        self.active_key: str = initial or (tabs[0][0] if tabs else "")

        for key, label in tabs:
            btn = tk.Label(
                self,
                text=label,
                padx=theme.px(12),
                pady=theme.px(5),
                cursor="hand2",
                font=(theme.font_ui, 9, "bold"),
            )
            btn.pack(side="left", padx=theme.px(1))
            btn.bind("<Button-1>", lambda _e, k=key: self.select(k))
            self._buttons[key] = btn

        self._refresh_visuals()

    def set_label(self, key: str, text: str) -> None:
        btn = self._buttons.get(key)
        if btn:
            btn.config(text=text)

    def select(self, key: str, trigger: bool = True) -> None:
        if key not in self._buttons:
            return
        changed = self.active_key != key
        self.active_key = key
        self._refresh_visuals()
        if changed and trigger:
            self._on_change(key)

    def _refresh_visuals(self) -> None:
        c = self.theme.colors
        for key, btn in self._buttons.items():
            if key == self.active_key:
                btn.config(bg=c["bg_dark"], fg="#FFFFFF")
            else:
                btn.config(bg=c["bg_subtle"], fg=c["text_secondary"])


class StatusBanner(tk.Frame):
    """Информационный баннер результата сканирования с цветной полосой и авто-переносом."""

    def __init__(self, parent: tk.Widget, theme: AppTheme) -> None:
        c = theme.colors
        super().__init__(
            parent,
            bg=c["neutral_bg"],
            highlightbackground=c["border"],
            highlightthickness=1,
        )
        self.theme = theme
        self.columnconfigure(1, weight=1)

        self._stripe = tk.Frame(self, bg=c["neutral_stripe"], width=theme.px(5))
        self._stripe.grid(row=0, column=0, rowspan=2, sticky="ns")

        self._lbl_title = tk.Label(
            self,
            text="Ожидание сканирования...",
            font=(theme.font_ui, 11, "bold"),
            bg=c["neutral_bg"],
            fg=c["neutral_fg"],
            anchor="w",
            justify="left",
        )
        self._lbl_title.grid(
            row=0, column=1, sticky="ew",
            padx=theme.px(12), pady=(theme.px(8), theme.px(1)),
        )

        self._lbl_detail = tk.Label(
            self,
            text="Создайте новую сверку из PDF-акта или выберите открытую сверку слева.",
            font=(theme.font_ui, 9),
            bg=c["neutral_bg"],
            fg=c["text_secondary"],
            anchor="w",
            justify="left",
        )
        self._lbl_detail.grid(
            row=1, column=1, sticky="ew",
            padx=theme.px(12), pady=(0, theme.px(8)),
        )

        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event: tk.Event) -> None:
        wrap = max(240, event.width - self.theme.px(36))
        self._lbl_title.config(wraplength=wrap)
        self._lbl_detail.config(wraplength=wrap)

    def set_status(self, kind: str, title: str, detail: str = "") -> None:
        """kind: 'neutral' | 'info' | 'ok' | 'warn' | 'error'."""
        c = self.theme.colors
        palette = {
            "ok": (c["ok_bg"], c["ok_fg"], c["ok_fg"], c["ok_stripe"]),
            "warn": (c["warn_bg"], c["warn_fg"], c["warn_fg"], c["warn_stripe"]),
            "error": (c["err_bg"], c["err_fg"], c["err_fg"], c["err_stripe"]),
            "info": (c["info_bg"], c["info_fg"], c["text_secondary"], c["info_stripe"]),
            "neutral": (c["neutral_bg"], c["neutral_fg"], c["text_secondary"], c["neutral_stripe"]),
        }
        bg, fg_title, fg_detail, stripe = palette.get(kind, palette["neutral"])
        self.config(bg=bg)
        self._stripe.config(bg=stripe)
        self._lbl_title.config(text=title, bg=bg, fg=fg_title)
        self._lbl_detail.config(text=detail or " ", bg=bg, fg=fg_detail)


def bind_entry_clipboard(root: tk.Tk, entry: tk.Entry) -> None:
    """Поддержка контекстного меню и Ctrl+C/V/X/A при русской и английской раскладках."""
    menu = tk.Menu(root, tearoff=0)
    menu.add_command(label="Вставить", command=lambda: entry.event_generate("<<Paste>>"))
    menu.add_command(label="Копировать", command=lambda: entry.event_generate("<<Copy>>"))
    menu.add_command(label="Вырезать", command=lambda: entry.event_generate("<<Cut>>"))
    menu.add_separator()
    menu.add_command(label="Очистить", command=lambda: entry.delete(0, "end"))

    entry.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

    def _on_ctrl_key(event: tk.Event):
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
        return None

    entry.bind("<Control-KeyPress>", _on_ctrl_key)


def sort_treeview(tree: ttk.Treeview, col: str, reverse: bool) -> None:
    """Сортирует строки ttk.Treeview по выбранному столбцу (числа или строки)."""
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
    tree.heading(col, command=lambda c=col: sort_treeview(tree, c, not reverse))
