import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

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

YANDEX_MULTIPLACE_INFO_TEXT = (
    "Временный режим для многоместных отправлений Яндекс:\n\n"
    "1. Зачем нужен:\n"
    "Пока в PDF-актах Яндекса у многоместных заказов нет отдельных кодов мест "
    "(вида 12345-1, 12345-2), но в таблице указано количество мест (например, 2).\n\n"
    "2. Как работает (только для ТК Яндекс):\n"
    "• 1-й скан ШК → засчитывается как 1/2 (ЧАСТИЧНО, без ошибки).\n"
    "• 2-й скан того же ШК → засчитывается как 2/2 (НАЙДЕНО).\n"
    "• 3-й скан того же ШК → выдаёт «ПОВТОР СКАНИРОВАНИЯ» и звук ошибки.\n\n"
    "Для всех остальных ТК (5 Пост, СДЭК, Далли, Логсис) любой повтор без "
    "привязки к отдельному коду места по-прежнему считается ошибкой.\n\n"
    "Режим временный — когда Яндекс добавит суффиксы мест в акты, его можно будет отключить."
)

DISCLAIMER_TEXT = (
    "Данные датасета формируются автоматически на основе извлечённой из PDF информации и не являются "
    "истиной в последней инстанции — обязательно сверяйте количество строк и уникальных кодов, "
    "распознанных программой, с исходным PDF-файлом."
)


class SettingsDialog(tk.Toplevel):
    """Окно настроек приложения в стиле giper.fm (3 последовательных блока)."""

    def __init__(
        self,
        parent: tk.Tk,
        theme: AppTheme,
        settings: AppSettings,
        on_apply: Callable[[AppSettings], None],
        on_hard_reset: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.theme = theme
        self.c = theme.colors
        self._settings = settings
        self._on_apply = on_apply
        self._on_hard_reset = on_hard_reset

        self.title("Настройки — giper.fm TK Scanner")
        self.configure(bg=self.c["bg_page"])
        self.resizable(False, False)
        self.transient(parent)

        self.var_sound_enabled = tk.BooleanVar(value=settings.sound_enabled)
        self.var_error_sound = tk.StringVar(value=settings.error_sound_file)
        self.var_success_sound_enabled = tk.BooleanVar(value=settings.success_sound_enabled)
        self.var_success_sound = tk.StringVar(value=settings.success_sound_file)
        self.var_default_mode = tk.StringVar(value=settings.default_search_mode)
        self.var_search_archive = tk.BooleanVar(value=settings.search_archive)
        self.var_auto_connect = tk.BooleanVar(value=settings.auto_connect_com)
        self.var_auto_focus = tk.BooleanVar(value=settings.auto_focus_input)
        self.var_show_closed = tk.BooleanVar(value=settings.show_closed_on_start)
        self.var_yandex_repeat = tk.BooleanVar(value=settings.yandex_multiplace_by_repeat)

        self._build_ui()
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

    def _build_ui(self) -> None:
        t = self.theme
        c = self.c
        error_sounds = list_sound_files("error") or ["error-alert_sound.mp3", "error_beep.wav"]
        good_sounds = list_sound_files("good") or ["good-ok_sound.wav"]
        if self.var_error_sound.get() not in error_sounds:
            self.var_error_sound.set(error_sounds[0])
        if self.var_success_sound.get() not in good_sounds:
            self.var_success_sound.set(good_sounds[0])

        wrap = tk.Frame(self, bg=c["bg_page"])
        wrap.pack(fill="both", expand=True, padx=t.px(14), pady=t.px(12))
        wrap.columnconfigure(0, weight=1, minsize=t.px(500))

        # === 1. Звуковые уведомления ===
        card_snd = CardFrame(wrap, t, title="1. Звуковые уведомления", padding=(14, 10))
        card_snd.grid(row=0, column=0, sticky="ew", pady=(0, t.px(10)))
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
        ttk.Combobox(
            sb, textvariable=self.var_error_sound, values=error_sounds, state="readonly", width=26
        ).grid(row=1, column=1, sticky="ew", padx=(0, t.px(6)), pady=t.px(3))
        ttk.Button(
            sb, text="Тест", command=lambda: play_sound_async(self.var_error_sound.get())
        ).grid(row=1, column=2, sticky="e", pady=t.px(3))

        ttk.Checkbutton(
            sb,
            text="Звук успеха:",
            variable=self.var_success_sound_enabled,
        ).grid(row=2, column=0, sticky="w", padx=(0, t.px(8)), pady=t.px(3))
        ttk.Combobox(
            sb, textvariable=self.var_success_sound, values=good_sounds, state="readonly", width=26
        ).grid(row=2, column=1, sticky="ew", padx=(0, t.px(6)), pady=t.px(3))
        ttk.Button(
            sb, text="Тест", command=lambda: play_sound_async(self.var_success_sound.get())
        ).grid(row=2, column=2, sticky="e", pady=t.px(3))

        # === 2. Сканирование и поведение ===
        card_scan = CardFrame(wrap, t, title="2. Сканирование и поведение", padding=(14, 10))
        card_scan.grid(row=1, column=0, sticky="ew", pady=(0, t.px(10)))
        cb = card_scan.body
        cb.columnconfigure(0, weight=1)

        ttk.Label(cb, text="Режим поиска по умолчанию при запуске:").grid(
            row=0, column=0, sticky="w", pady=(0, t.px(4))
        )
        mode_row = tk.Frame(cb, bg=c["bg_card"])
        mode_row.grid(row=1, column=0, sticky="w", pady=(0, t.px(8)))
        ttk.Radiobutton(
            mode_row, text="По части строки", variable=self.var_default_mode, value="partial"
        ).pack(side="left", padx=(0, t.px(14)))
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
            text="Автоподключение к первому COM-порту при запуске",
            variable=self.var_auto_connect,
        ).grid(row=3, column=0, sticky="w", pady=t.px(2))

        ttk.Checkbutton(
            cb,
            text="Автофокус на поле ШК после переключения сверки",
            variable=self.var_auto_focus,
        ).grid(row=4, column=0, sticky="w", pady=t.px(2))

        ttk.Checkbutton(
            cb,
            text="Показывать закрытые сверки при запуске",
            variable=self.var_show_closed,
        ).grid(row=5, column=0, sticky="w", pady=t.px(2))

        ydx_row = tk.Frame(cb, bg=c["bg_card"])
        ydx_row.grid(row=6, column=0, sticky="w", pady=(t.px(4), 0))
        ttk.Checkbutton(
            ydx_row,
            text="Яндекс (временно): считать повторный скан за следующее место",
            variable=self.var_yandex_repeat,
        ).pack(side="left")
        btn_ydx_info = tk.Label(
            ydx_row,
            image=info_img if info_img else None,
            text="" if info_img else "(i)",
            bg=c["bg_card"],
            fg=c["blue"],
            font=(t.font_ui, 9, "bold"),
            cursor="hand2",
            padx=t.px(6),
        )
        btn_ydx_info.pack(side="left")
        btn_ydx_info.bind(
            "<Button-1>",
            lambda _e: messagebox.showinfo("Режим мест для Яндекс", YANDEX_MULTIPLACE_INFO_TEXT, parent=self),
        )

        # === 3. Информация и сброс данных ===
        card_sys = CardFrame(wrap, t, title="3. Информация и сброс данных", padding=(14, 10))
        card_sys.grid(row=2, column=0, sticky="ew", pady=(0, t.px(12)))
        sysb = card_sys.body
        sysb.columnconfigure(0, weight=1)

        tk.Label(
            sysb,
            text=DISCLAIMER_TEXT,
            bg=c["bg_card"],
            fg=c["text_muted"],
            font=(t.font_ui, 8),
            justify="left",
            wraplength=t.px(470),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, t.px(10)))

        ttk.Button(
            sysb,
            text="Удалить все сверки и сбросить настройки",
            style="Danger.TButton",
            command=self._handle_hard_reset,
        ).grid(row=1, column=0, sticky="w")

        # === Нижние кнопки ===
        footer = tk.Frame(wrap, bg=c["bg_page"])
        footer.grid(row=3, column=0, sticky="ew")
        ttk.Button(footer, text="Отмена", command=self.destroy).pack(side="right")
        ttk.Button(
            footer, text="Сохранить настройки", style="Accent.TButton", command=self._save_and_close
        ).pack(side="right", padx=(0, t.px(8)))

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
        updated = AppSettings(
            sound_enabled=self.var_sound_enabled.get(),
            error_sound_file=self.var_error_sound.get(),
            success_sound_enabled=self.var_success_sound_enabled.get(),
            success_sound_file=self.var_success_sound.get(),
            default_search_mode=self.var_default_mode.get(),
            search_archive=self.var_search_archive.get(),
            auto_connect_com=self.var_auto_connect.get(),
            com_baudrate=self._settings.com_baudrate,
            auto_focus_input=self.var_auto_focus.get(),
            show_closed_on_start=self.var_show_closed.get(),
            yandex_multiplace_by_repeat=self.var_yandex_repeat.get(),
            sessions_sort_by=self._settings.sessions_sort_by,
            sessions_sort_desc=self._settings.sessions_sort_desc,
        )
        self._on_apply(updated)
        self.destroy()
