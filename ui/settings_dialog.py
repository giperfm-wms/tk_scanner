import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, List

from core.settings import AppSettings
from core.sound import list_sound_files, play_sound_async
from ui.theme import AppTheme
from ui.widgets import CardFrame


ARCHIVE_INFO_TEXT = (
    "Как работает поиск в archive:\n\n"
    "1. Что делает:\n"
    "Когда вы загружаете PDF-акты, программа автоматически сохраняет их копию "
    "в формате Excel (.xlsx) в папку archive/ рядом с программой.\n"
    "Если эта опция включена и отсканированный ШК НЕ найден в текущей сверке, "
    "программа дополнительно проверяет все прошлые файлы в папке archive/.\n\n"
    "2. На что опирается:\n"
    "Поиск идёт по столбцам «Внутренний номер ТК», «Наш номер заказа» и «ШК Заказчика» "
    "во всех .xlsx файлах внутри папки archive/ (от новых к старым).\n\n"
    "3. Пример:\n"
    "Кладовщик случайно отсканировал вчерашнюю посылку, которой нет в сегодняшнем PDF. "
    "Вместо «НЕ НАЙДЕНО» программа покажет жёлтый статус «В АРХИВЕ» и укажет, "
    "в каком вчерашнем файле (например, acts_2026-12-14_180500.xlsx) этот заказ был отгружен."
)

DISCLAIMER_TEXT = (
    "Данные датасета формируются автоматически на основе извлечённой из PDF информации и не являются "
    "истиной в последней инстанции — обязательно сверяйте количество строк и уникальных кодов, "
    "распознанных программой, с исходным PDF-файлом."
)


class SettingsDialog(tk.Toplevel):
    """Окно настроек приложения в стиле giper.fm."""

    def __init__(
        self,
        parent: tk.Tk,
        theme: AppTheme,
        settings: AppSettings,
        ports: List[str],
        current_port: str,
        is_connected: bool,
        on_apply: Callable[[AppSettings], None],
        on_refresh_ports: Callable[[], List[str]],
        on_connect_port: Callable[[str], bool],
        on_disconnect_port: Callable[[], None],
        on_hard_reset: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.theme = theme
        self.c = theme.colors
        self._settings = settings
        self._on_apply = on_apply
        self._on_refresh_ports = on_refresh_ports
        self._on_connect_port = on_connect_port
        self._on_disconnect_port = on_disconnect_port
        self._on_hard_reset = on_hard_reset

        self.title("Настройки — giper.fm TK Scanner")
        self.configure(bg=self.c["bg_page"])
        self.resizable(False, False)
        self.transient(parent)

        # Локальные переменные формы
        self.var_sound_enabled = tk.BooleanVar(value=settings.sound_enabled)
        self.var_error_sound = tk.StringVar(value=settings.error_sound_file)
        self.var_success_sound_enabled = tk.BooleanVar(value=settings.success_sound_enabled)
        self.var_success_sound = tk.StringVar(value=settings.success_sound_file)
        self.var_default_mode = tk.StringVar(value=settings.default_search_mode)
        self.var_search_archive = tk.BooleanVar(value=settings.search_archive)
        self.var_auto_connect = tk.BooleanVar(value=settings.auto_connect_com)
        self.var_baudrate = tk.StringVar(value=str(settings.com_baudrate))
        self.var_auto_focus = tk.BooleanVar(value=settings.auto_focus_input)
        self.var_show_closed = tk.BooleanVar(value=settings.show_closed_on_start)
        self.var_port = tk.StringVar(value=current_port or "")

        self._build_ui(ports or [], is_connected)
        self._center_over_parent(parent)
        self.grab_set()

    def _center_over_parent(self, parent: tk.Tk) -> None:
        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_x(), parent.winfo_y()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = px + max(0, (pw - w) // 2)
        y = py + max(0, (ph - h) // 2)
        self.geometry(f"+{x}+{y}")

    def _build_ui(self, ports: List[str], is_connected: bool) -> None:
        t = self.theme
        c = self.c
        sounds = list_sound_files() or ["alert_sound.mp3", "error_beep.wav", "ok_sound.wav"]

        wrap = tk.Frame(self, bg=c["bg_page"])
        wrap.pack(fill="both", expand=True, padx=t.px(14), pady=t.px(12))
        wrap.columnconfigure(0, weight=1, uniform="settings_cols")
        wrap.columnconfigure(1, weight=1, uniform="settings_cols")

        # === 1. Левая колонка: Звуковые уведомления ===
        card_snd = CardFrame(wrap, t, title="Звуковые уведомления", padding=(12, 10))
        card_snd.grid(row=0, column=0, sticky="nsew", padx=(0, t.px(6)), pady=(0, t.px(10)))
        sb = card_snd.body
        sb.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            sb,
            text="Включить звуковые уведомления",
            variable=self.var_sound_enabled,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, t.px(6)))

        ttk.Label(sb, text="Звук ошибки / не найден:").grid(
            row=1, column=0, sticky="w", padx=(0, t.px(8)), pady=t.px(3)
        )
        self.cmb_err_snd = ttk.Combobox(
            sb, textvariable=self.var_error_sound, values=sounds, state="readonly", width=18
        )
        self.cmb_err_snd.grid(row=1, column=1, sticky="ew", padx=(0, t.px(6)), pady=t.px(3))
        ttk.Button(
            sb, text="Тест", command=lambda: play_sound_async(self.var_error_sound.get())
        ).grid(row=1, column=2, sticky="e", pady=t.px(3))

        ttk.Checkbutton(
            sb,
            text="Звук успеха:",
            variable=self.var_success_sound_enabled,
        ).grid(row=2, column=0, sticky="w", padx=(0, t.px(8)), pady=t.px(3))
        self.cmb_ok_snd = ttk.Combobox(
            sb, textvariable=self.var_success_sound, values=sounds, state="readonly", width=18
        )
        self.cmb_ok_snd.grid(row=2, column=1, sticky="ew", padx=(0, t.px(6)), pady=t.px(3))
        ttk.Button(
            sb, text="Тест", command=lambda: play_sound_async(self.var_success_sound.get())
        ).grid(row=2, column=2, sticky="e", pady=t.px(3))

        # === 2. Левая колонка: Сканирование и поведение ===
        card_scan = CardFrame(wrap, t, title="Сканирование и поведение", padding=(12, 10))
        card_scan.grid(row=1, column=0, sticky="nsew", padx=(0, t.px(6)), pady=(0, t.px(10)))
        cb = card_scan.body
        cb.columnconfigure(0, weight=1)

        ttk.Label(cb, text="Режим поиска при запуске:").grid(
            row=0, column=0, sticky="w", pady=(0, t.px(4))
        )
        mode_row = tk.Frame(cb, bg=c["bg_card"])
        mode_row.grid(row=1, column=0, sticky="w", pady=(0, t.px(8)))
        ttk.Radiobutton(
            mode_row, text="По части строки", variable=self.var_default_mode, value="partial"
        ).pack(side="left", padx=(0, t.px(12)))
        ttk.Radiobutton(
            mode_row, text="Целый номер", variable=self.var_default_mode, value="exact"
        ).pack(side="left")

        arch_row = tk.Frame(cb, bg=c["bg_card"])
        arch_row.grid(row=2, column=0, sticky="w", pady=(0, t.px(4)))
        ttk.Checkbutton(
            arch_row,
            text="Искать также в archive (прошлые датасеты)",
            variable=self.var_search_archive,
        ).pack(side="left")

        info_img = t.get_info_icon()
        btn_info = tk.Label(
            arch_row,
            image=info_img if info_img else None,
            text="" if info_img else "(i)",
            bg=c["bg_card"],
            fg=c["blue"],
            font=(t.font_ui, 9, "bold"),
            cursor="hand2",
            padx=t.px(6),
        )
        btn_info.pack(side="left")
        btn_info.bind(
            "<Button-1>",
            lambda _e: messagebox.showinfo("Поиск в archive", ARCHIVE_INFO_TEXT, parent=self),
        )

        ttk.Checkbutton(
            cb,
            text="Автофокус на поле ШК после переключения сверки",
            variable=self.var_auto_focus,
        ).grid(row=3, column=0, sticky="w", pady=t.px(2))

        ttk.Checkbutton(
            cb,
            text="Показывать закрытые сверки при запуске",
            variable=self.var_show_closed,
        ).grid(row=4, column=0, sticky="w", pady=t.px(2))

        # === 3. Правая колонка: Сканер (COM-порт) ===
        card_com = CardFrame(wrap, t, title="Сканер (COM-порт)", padding=(12, 10))
        card_com.grid(row=0, column=1, sticky="nsew", padx=(t.px(6), 0), pady=(0, t.px(10)))
        comb = card_com.body
        comb.columnconfigure(1, weight=1)

        try:
            port_disp = current_port or "не выбран"
            self.lbl_com_state = tk.Label(
                comb,
                text=f"Состояние: {'Подключен (' + port_disp + ')' if is_connected else 'Отключен'}",
                bg=c["bg_card"],
                fg=c["ok_fg"] if is_connected else c["text_secondary"],
                font=(t.font_ui, 9, "bold"),
                anchor="w",
            )
            self.lbl_com_state.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, t.px(6)))

            ttk.Label(comb, text="COM-порт:").grid(row=1, column=0, sticky="w", padx=(0, t.px(8)))
            self.cmb_port = ttk.Combobox(
                comb, textvariable=self.var_port, values=ports, state="readonly", width=12
            )
            self.cmb_port.grid(row=1, column=1, sticky="ew", padx=(0, t.px(6)))

            com_btns = tk.Frame(comb, bg=c["bg_card"])
            com_btns.grid(row=1, column=2, sticky="e")
            ttk.Button(com_btns, text="Обновить", command=self._refresh_ports).pack(side="left", padx=(0, t.px(4)))
            self.btn_com_toggle = ttk.Button(
                com_btns,
                text="Отключить" if is_connected else "Подключить",
                command=lambda: self._toggle_com(is_connected),
            )
            self.btn_com_toggle.pack(side="left")

            ttk.Label(comb, text="Скорость:").grid(
                row=2, column=0, sticky="w", padx=(0, t.px(8)), pady=(t.px(6), 0)
            )
            ttk.Combobox(
                comb,
                textvariable=self.var_baudrate,
                values=["9600", "19200", "38400", "57600", "115200"],
                state="readonly",
                width=12,
            ).grid(row=2, column=1, sticky="ew", pady=(t.px(6), 0))

            ttk.Checkbutton(
                comb,
                text="Автоподключение при запуске",
                variable=self.var_auto_connect,
            ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(t.px(8), 0))
        except Exception as exc:
            tk.Label(comb, text=f"Ошибка COM-блока: {exc}", bg=c["bg_card"], fg=c["err_fg"]).grid(row=0, column=0, sticky="w")

        # === 4. Правая колонка: Дисклеймер и сброс ===
        card_sys = CardFrame(wrap, t, title="Информация и сброс данных", padding=(12, 10))
        card_sys.grid(row=1, column=1, sticky="nsew", padx=(t.px(6), 0), pady=(0, t.px(10)))
        sysb = card_sys.body
        sysb.columnconfigure(0, weight=1)

        tk.Label(
            sysb,
            text=DISCLAIMER_TEXT,
            bg=c["bg_card"],
            fg=c["text_muted"],
            font=(t.font_ui, 8),
            justify="left",
            wraplength=t.px(360),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, t.px(10)))

        ttk.Button(
            sysb,
            text="Удалить все сверки и сбросить настройки",
            style="Danger.TButton",
            command=self._handle_hard_reset,
        ).grid(row=1, column=0, sticky="w")

        # === Нижние кнопки Сохранить / Отмена ===
        footer = tk.Frame(wrap, bg=c["bg_page"])
        footer.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Button(footer, text="Отмена", command=self.destroy).pack(side="right")
        ttk.Button(
            footer, text="Сохранить настройки", style="Accent.TButton", command=self._save_and_close
        ).pack(side="right", padx=(0, t.px(8)))

    def _refresh_ports(self) -> None:
        ports = self._on_refresh_ports()
        self.cmb_port["values"] = ports
        if ports and self.var_port.get() not in ports:
            self.var_port.set(ports[0])

    def _toggle_com(self, _initial: bool) -> None:
        if self.btn_com_toggle.cget("text") == "Отключить":
            self._on_disconnect_port()
            self.btn_com_toggle.config(text="Подключить")
            self.lbl_com_state.config(text="Состояние: Отключен", fg=self.c["text_secondary"])
        else:
            port = self.var_port.get()
            if not port:
                messagebox.showwarning("Сканер", "Не выбран COM-порт.", parent=self)
                return
            if self._on_connect_port(port):
                self.btn_com_toggle.config(text="Отключить")
                self.lbl_com_state.config(text=f"Состояние: Подключен ({port})", fg=self.c["ok_fg"])

    def _handle_hard_reset(self) -> None:
        if not messagebox.askyesno(
            "Полный сброс",
            "Удалить ВСЕ сохранённые сверки (включая журналы сканирования) и сбросить настройки к состоянию первого запуска?",
            parent=self,
        ):
            return
        if not messagebox.askyesno(
            "Подтверждение",
            "Действие необратимо. Вы уверены, что хотите очистить все сверки?",
            parent=self,
        ):
            return
        self._on_hard_reset()
        self.destroy()

    def _save_and_close(self) -> None:
        try:
            baud = int(self.var_baudrate.get())
        except ValueError:
            baud = 9600
        updated = AppSettings(
            sound_enabled=self.var_sound_enabled.get(),
            error_sound_file=self.var_error_sound.get(),
            success_sound_enabled=self.var_success_sound_enabled.get(),
            success_sound_file=self.var_success_sound.get(),
            default_search_mode=self.var_default_mode.get(),
            search_archive=self.var_search_archive.get(),
            auto_connect_com=self.var_auto_connect.get(),
            com_baudrate=baud,
            auto_focus_input=self.var_auto_focus.get(),
            show_closed_on_start=self.var_show_closed.get(),
            sessions_sort_by=self._settings.sessions_sort_by,
            sessions_sort_desc=self._settings.sessions_sort_desc,
        )
        self._on_apply(updated)
        self.destroy()
