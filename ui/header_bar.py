import tkinter as tk
from tkinter import ttk
from typing import Callable, List

from ui.theme import AppTheme


class HeaderBar(tk.Frame):
    """Верхняя брендированная шапка giper.fm с управлением COM-сканером."""

    def __init__(
        self,
        parent: tk.Widget,
        theme: AppTheme,
        port_var: tk.StringVar,
        test_mode_var: tk.BooleanVar,
        on_refresh_ports: Callable[[], None],
        on_toggle_connect: Callable[[], None],
    ) -> None:
        c = theme.colors
        super().__init__(parent, bg=c["bg_dark"], bd=0)
        self.theme = theme
        self.port_var = port_var

        self.columnconfigure(1, weight=1)

        # --- Левая часть: логотип giper.fm и название ---
        brand = tk.Frame(self, bg=c["bg_dark"])
        brand.grid(row=0, column=0, sticky="w", padx=theme.px(16), pady=theme.px(10))

        logo_img = theme.load_header_logo(target_height_px=22)
        if logo_img is not None:
            tk.Label(brand, image=logo_img, bg=c["bg_dark"], bd=0).pack(side="left")
        else:
            tk.Label(
                brand,
                text="giper.fm",
                bg=c["bg_dark"],
                fg="#FFFFFF",
                font=(theme.font_ui, 14, "bold"),
            ).pack(side="left")

        tk.Frame(brand, bg="#3F3F46", width=1, height=theme.px(22)).pack(
            side="left", padx=theme.px(12)
        )
        tk.Label(
            brand,
            text="TK SCANNER",
            bg=c["lime"],
            fg=c["text_primary"],
            font=(theme.font_ui, 8, "bold"),
            padx=theme.px(7),
            pady=theme.px(2),
        ).pack(side="left")
        tk.Label(
            brand,
            text="Сверка актов ТК",
            bg=c["bg_dark"],
            fg="#D1D5DB",
            font=(theme.font_ui, 10),
        ).pack(side="left", padx=(theme.px(10), 0))

        # --- Правая часть: COM-сканер ---
        controls = tk.Frame(self, bg=c["bg_dark"])
        controls.grid(row=0, column=2, sticky="e", padx=theme.px(16), pady=theme.px(10))

        tk.Label(
            controls,
            text="COM-порт:",
            bg=c["bg_dark"],
            fg="#9CA3AF",
            font=(theme.font_ui, 9),
        ).pack(side="left", padx=(0, theme.px(6)))

        self.cmb_ports = ttk.Combobox(
            controls,
            textvariable=self.port_var,
            width=11,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.cmb_ports.pack(side="left", padx=(0, theme.px(6)))

        ttk.Button(
            controls,
            text="Обновить",
            style="Dark.TButton",
            command=on_refresh_ports,
        ).pack(side="left", padx=(0, theme.px(6)))

        self.btn_connect = ttk.Button(
            controls,
            text="Подключить",
            style="Lime.TButton",
            command=on_toggle_connect,
        )
        self.btn_connect.pack(side="left", padx=(0, theme.px(10)))

        self.lbl_status = tk.Label(
            controls,
            text="● Отключен",
            bg=c["bg_dark"],
            fg="#9CA3AF",
            font=(theme.font_ui, 9, "bold"),
        )
        self.lbl_status.pack(side="left", padx=(0, theme.px(12)))

        ttk.Checkbutton(
            controls,
            text="Тест сканера",
            variable=test_mode_var,
            style="Dark.TCheckbutton",
        ).pack(side="left")

    def set_ports(self, ports: List[str]) -> None:
        self.cmb_ports["values"] = ports
        if ports:
            if self.port_var.get() not in ports:
                self.port_var.set(ports[0])
        else:
            self.port_var.set("")

    def set_connection_state(self, state: str, label_text: str) -> None:
        """state: 'connected' | 'disconnected' | 'error'."""
        c = self.theme.colors
        if state == "connected":
            self.btn_connect.config(text="Отключить", style="Dark.TButton")
            self.lbl_status.config(text=f"● {label_text}", fg=c["lime"])
        elif state == "error":
            self.btn_connect.config(text="Подключить", style="Lime.TButton")
            self.lbl_status.config(text=f"● {label_text}", fg="#FF6B6B")
        else:
            self.btn_connect.config(text="Подключить", style="Lime.TButton")
            self.lbl_status.config(text="● Отключен", fg="#9CA3AF")
