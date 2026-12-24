import datetime
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import List, Optional

from core.excel_io import (
    enrich_yandex_records_with_tracks,
    export_final_reconciliation,
    export_scan_log_to_excel,
    inspect_yandex_tracking_excel,
    load_records_from_excel,
    load_yandex_tracking_map,
    save_records_to_excel,
)
from core.models import FileParseResult, ReconciliationSession, ShipmentRecord
from core.paths import get_app_dir, open_file_in_browser, open_file_in_os
from core.pdf_parser import parse_pdf_file
from core.reconciler import Reconciler
from core.scanner_com import ComScanner, list_available_ports
from core.sessions import SessionManager
from core.settings import AppSettings, SettingsManager
from core.sound import play_sound_async
from ui.header_bar import HeaderBar
from ui.sessions_sidebar import SessionsSidebar
from ui.settings_dialog import SettingsDialog
from ui.theme import AppTheme
from ui.workspace_panel import WorkspacePanel
from ui.yandex_tracks_dialog import YandexDateDialog


class TkScannerWindow:
    """Главное окно приложения: связывает UI-компоненты и ядро сверки."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.theme = AppTheme(root)
        t = self.theme

        self.root.title("giper.fm — Проверка актов ТК и сканер ШК")
        self.root.geometry(f"{t.px(1280)}x{t.px(850)}")
        self.root.minsize(t.px(1060), t.px(680))

        self.app_dir = get_app_dir()
        self.archive_dir = os.path.join(self.app_dir, "archive")
        self.sessions_dir = os.path.join(self.app_dir, "sessions")
        os.makedirs(self.archive_dir, exist_ok=True)
        os.makedirs(self.sessions_dir, exist_ok=True)

        self.settings_mgr = SettingsManager(os.path.join(self.sessions_dir, "settings.json"))
        self.settings = self.settings_mgr.load()

        self.session_mgr = SessionManager(self.sessions_dir)
        self.reconciler = Reconciler()
        self.current_session: Optional[ReconciliationSession] = None

        # Состояние контролов
        self.port_var = tk.StringVar()
        self.test_mode_var = tk.BooleanVar(value=False)
        self.show_closed_var = tk.BooleanVar(value=self.settings.show_closed_on_start)
        self.manual_code_var = tk.StringVar()
        self.search_mode_var = tk.StringVar(value=self.settings.default_search_mode)
        self.date_filter_var = tk.StringVar(value=WorkspacePanel.ALL_DATES_LABEL)

        self.scanner = ComScanner(
            on_scan=lambda code: self.root.after(0, self._handle_scan, code),
            on_error=lambda err: self.root.after(0, self._handle_scanner_error, err),
            baudrate=self.settings.com_baudrate,
        )

        self._build_layout()
        self.header.set_sound_state(self.settings.sound_enabled)
        self.sidebar.set_sort_indicator(
            self.settings.sessions_sort_by, self.settings.sessions_sort_desc
        )
        self._refresh_ports(auto_connect=self.settings.auto_connect_com)
        self._restore_state()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        t = self.theme
        c = t.colors

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        self.header = HeaderBar(
            self.root,
            t,
            port_var=self.port_var,
            test_mode_var=self.test_mode_var,
            on_refresh_ports=lambda: self._refresh_ports(auto_connect=False),
            on_toggle_connect=self._toggle_connect,
            on_toggle_sound=self._toggle_sound,
            on_open_settings=self._open_settings,
        )
        self.header.grid(row=0, column=0, sticky="ew")

        body = tk.Frame(self.root, bg=c["bg_page"])
        body.grid(row=1, column=0, sticky="nsew", padx=t.px(12), pady=(t.px(10), t.px(10)))
        body.columnconfigure(0, weight=0, minsize=t.px(420))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        self.sidebar = SessionsSidebar(
            body,
            t,
            show_closed_var=self.show_closed_var,
            on_new_pdf=self._load_new_pdfs,
            on_load_excel=self._load_excel,
            on_select_session=self._select_session_by_id,
            on_toggle_close_reopen=self._toggle_close_or_reopen,
            on_delete_session=self._delete_session,
            on_append_pdf=self._append_pdfs_to_session,
            on_filter_change=self._refresh_sessions_list,
            on_sort_change=self._on_sessions_sort_change,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, t.px(10)))

        self.workspace = WorkspacePanel(
            body,
            t,
            root=self.root,
            manual_code_var=self.manual_code_var,
            search_mode_var=self.search_mode_var,
            date_filter_var=self.date_filter_var,
            on_submit_code=self._on_manual_submit,
            on_append_pdf=lambda: self._append_pdfs_to_session(
                self.current_session.session_id if self.current_session else None
            ),
            on_save_excel=self._save_excel,
            on_open_dataset=self._open_current_dataset,
            on_open_pdf=self._open_pdf_path,
            on_export_log=self._export_log,
            on_export_final=self._export_final_reconciliation,
            on_date_filter_change=self._refresh_workspace_tables,
        )
        self.workspace.grid(row=0, column=1, sticky="nsew")

    # === Звук и Настройки ===
    def _toggle_sound(self) -> None:
        self.settings.sound_enabled = not self.settings.sound_enabled
        self.settings_mgr.save()
        self.header.set_sound_state(self.settings.sound_enabled)

    def _play_outcome_sound(self, kind: str) -> None:
        if not self.settings.sound_enabled:
            return
        if kind == "error":
            play_sound_async(self.settings.error_sound_file)
        elif kind in ("ok", "warn") and self.settings.success_sound_enabled:
            play_sound_async(self.settings.success_sound_file)

    def _open_settings(self) -> None:
        SettingsDialog(
            parent=self.root,
            theme=self.theme,
            settings=self.settings,
            on_apply=self._apply_settings,
            on_hard_reset=self._hard_reset,
        )

    def _apply_settings(self, updated: AppSettings) -> None:
        baud_changed = updated.com_baudrate != self.settings.com_baudrate
        self.settings = updated
        self.settings_mgr.settings = updated
        self.settings_mgr.save()
        self.header.set_sound_state(updated.sound_enabled)
        self.scanner._baudrate = updated.com_baudrate
        if baud_changed and self.scanner.is_connected and self.scanner.port_name:
            self._connect_port(self.scanner.port_name, silent=True)
        self._refresh_workspace_tables()

    def _hard_reset(self) -> None:
        self.session_mgr.clear_all()
        if os.path.isdir(self.sessions_dir):
            for fname in os.listdir(self.sessions_dir):
                fpath = os.path.join(self.sessions_dir, fname)
                if os.path.isfile(fpath) and fname.endswith(".json"):
                    try:
                        os.remove(fpath)
                    except Exception:
                        pass
        self.settings = self.settings_mgr.reset()
        self.current_session = None
        self.show_closed_var.set(self.settings.show_closed_on_start)
        self.search_mode_var.set(self.settings.default_search_mode)
        self.header.set_sound_state(self.settings.sound_enabled)
        self.sidebar.set_sort_indicator(
            self.settings.sessions_sort_by, self.settings.sessions_sort_desc
        )
        self._activate_session(None)
        self.workspace.banner.set_status(
            "info",
            "Выполнен полный сброс",
            "Все сверки удалены, настройки возвращены к исходным значениям.",
        )

    # === COM-сканер ===
    def _refresh_ports(self, auto_connect: bool = False) -> None:
        ports = list_available_ports()
        self.header.set_ports(ports)
        if ports and auto_connect and not self.scanner.is_connected:
            self._connect_port(ports[0], silent=True)

    def _toggle_connect(self) -> None:
        if self.scanner.is_connected:
            self.scanner.disconnect()
            self.header.set_connection_state("disconnected", "Отключен")
        else:
            port = self.port_var.get()
            if not port:
                messagebox.showwarning("Сканер", "Не выбран COM-порт.")
                return
            self._connect_port(port, silent=False)

    def _connect_port(self, port: str, silent: bool = False) -> bool:
        try:
            self.scanner.connect(port)
            self.header.set_connection_state("connected", f"Подключен: {port}")
            return True
        except Exception as exc:
            self.header.set_connection_state("error", f"Ошибка {port}")
            if not silent:
                messagebox.showerror("Ошибка COM-порта", f"Не удалось открыть {port}:\n{exc}")
            return False

    def _handle_scanner_error(self, err: str) -> None:
        self.scanner.disconnect()
        self.header.set_connection_state("error", "Ошибка связи")
        self.workspace.banner.set_status("error", "Ошибка COM-сканера", err)
        self._play_outcome_sound("error")

    # === Восстановление и управление сверками ===
    def _restore_state(self) -> None:
        self.session_mgr.load_all()
        ui = self.session_mgr.ui_state
        active_tab = ui.get("active_tab", "reverse")
        if active_tab in ("reverse", "log", "files"):
            self.workspace.tabs.select(active_tab, trigger=True)

        sess = self.session_mgr.get_active_session()
        if sess:
            self._activate_session(sess, banner_override=None)
            found, total = sess.get_progress()
            self.workspace.banner.set_status(
                "info",
                f"Восстановлена сверка ({sess.tk or '-'})",
                f"Отсканировано {found} из {total}. Можно продолжать сканирование.",
            )
        else:
            self._activate_session(None)

    def _on_sessions_sort_change(self, col_key: str) -> None:
        if self.settings.sessions_sort_by == col_key:
            self.settings.sessions_sort_desc = not self.settings.sessions_sort_desc
        else:
            self.settings.sessions_sort_by = col_key
            self.settings.sessions_sort_desc = (col_key == "date")
        self.settings_mgr.save()
        self.sidebar.set_sort_indicator(
            self.settings.sessions_sort_by, self.settings.sessions_sort_desc
        )
        self._refresh_sessions_list()

    def _refresh_sessions_list(self) -> None:
        sessions = self.session_mgr.list_sessions(
            include_closed=self.show_closed_var.get(),
            sort_by=self.settings.sessions_sort_by,
            sort_desc=self.settings.sessions_sort_desc,
        )
        cur_id = self.current_session.session_id if self.current_session else None
        self.sidebar.refresh(sessions, cur_id)

    def _activate_session(
        self,
        sess: Optional[ReconciliationSession],
        banner_override: Optional[tuple] = ("neutral",),
    ) -> None:
        if self.current_session is not None and self.current_session is not sess:
            self._persist_current()

        self.current_session = sess
        if sess is not None:
            self.session_mgr.set_active_session(sess.session_id)
            self.reconciler.bind_records(sess.records)
            self.workspace.set_available_dates(self.reconciler.get_available_dates())
        else:
            self.reconciler.bind_records([])
            self.workspace.set_available_dates([])

        self.workspace.set_session_meta(sess, self.reconciler.unique_tk_count)
        self.workspace.refresh_files(sess, os.path.exists)
        self._refresh_workspace_tables()
        self._refresh_sessions_list()

        if banner_override is not None:
            if sess is None:
                self.workspace.banner.set_status(
                    "neutral",
                    "Ожидание сканирования...",
                    "Создайте новую сверку из PDF-акта или выберите открытую сверку слева.",
                )
            elif sess.is_closed:
                self.workspace.banner.set_status(
                    "warn",
                    f"Сверка ({sess.tk or '-'}) закрыта",
                    "Нажмите «Вернуть в работу» слева, чтобы продолжить сканирование.",
                )
            else:
                found, total = sess.get_progress()
                self.workspace.banner.set_status(
                    "neutral",
                    f"Активная сверка ({sess.tk or '-'})",
                    f"Отсканировано {found} из {total}. Отсканируйте или введите ШК.",
                )
        if self.settings.auto_focus_input:
            self.workspace.focus_scan_input()

    def _refresh_workspace_tables(self, highlight_dataset_row: Optional[int] = None) -> None:
        if self.current_session is None:
            self.workspace.refresh_tables([], [])
            self.workspace.update_progress(0, 0)
            return

        date_filter = self.workspace.get_active_date_filter()
        reverse_rows = self.reconciler.build_reverse_rows(
            self.current_session.scan_log,
            self.current_session.dalli_scanned_places,
            date_filter=date_filter,
            yandex_multiplace_by_repeat=self.settings.yandex_multiplace_by_repeat,
        )
        self.workspace.refresh_tables(
            self.current_session.scan_log,
            reverse_rows,
            highlight_dataset_row=highlight_dataset_row,
        )
        self.workspace.refresh_files(self.current_session, os.path.exists)
        found, total = self.reconciler.get_filtered_progress(
            self.current_session.scan_log,
            date_filter=date_filter,
        )
        self.workspace.update_progress(found, total, date_filter=date_filter)
        self.workspace.set_session_meta(self.current_session, self.reconciler.unique_tk_count)

    def _persist_current(self) -> None:
        if self.current_session is not None:
            try:
                self.session_mgr.save_session(self.current_session)
            except Exception as exc:
                self.workspace.banner.set_status("error", "Ошибка автосохранения", str(exc))
        self._refresh_sessions_list()

    def _select_session_by_id(self, sid: str) -> None:
        sess = self.session_mgr.sessions.get(sid)
        if sess is not None and sess is not self.current_session:
            self._activate_session(sess)

    # === Работа с PDF и Excel (строго одна ТК на сверку) ===
    def _save_archive_snapshot(self, records: List[ShipmentRecord]) -> Optional[str]:
        if not records:
            return None
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        archive_path = os.path.join(self.archive_dir, f"acts_{stamp}.xlsx")
        try:
            save_records_to_excel(records, archive_path)
            return archive_path
        except Exception:
            return None

    def _validate_single_tk(
        self,
        results: List[FileParseResult],
        expected_tk: Optional[str] = None,
    ) -> bool:
        """Проверяет, что все выбранные PDF принадлежат строго одной ТК."""
        errors = [r for r in results if r.error]
        if errors and len(errors) == len(results):
            msg = "\n".join(f"• {r.file_name}: {r.error}" for r in errors)
            messagebox.showerror("Ошибка чтения PDF", msg)
            return False

        tks = sorted({r.tk for r in results if not r.error and r.tk})
        if len(tks) > 1:
            tk_list = ", ".join(tks)
            messagebox.showerror(
                "Разные транспортные компании",
                f"Выбраны акты разных ТК: {tk_list}.\n\n"
                "Одна сверка может содержать акты только одной транспортной компании.\n"
                "Сначала загрузите файлы одной ТК, затем создайте отдельную сверку для другой.",
            )
            return False

        if expected_tk and tks and tks[0] != expected_tk:
            messagebox.showerror(
                "Несовпадение ТК",
                f"Текущая сверка создана для ТК «{expected_tk}», а выбранный файл относится к «{tks[0]}».\n\n"
                "Создайте для другой ТК отдельную сверку кнопкой «+ Новая сверка (PDF)».",
            )
            return False

        return True

    def _load_new_pdfs(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Выберите PDF файлы актов одной ТК",
            filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
        )
        if not paths:
            return

        new_paths: List[str] = []
        for p in paths:
            existing = self.session_mgr.find_active_by_file_path(p)
            if existing:
                if messagebox.askyesno(
                    "Сверка уже начата",
                    f"Файл «{os.path.basename(p)}» уже есть в незакрытой сверке ({existing.tk}).\n\n"
                    "Продолжить эту сверку? (Нет — создать новую сверку с нуля)",
                ):
                    self._activate_session(existing)
                    continue
            new_paths.append(p)
        if not new_paths:
            return

        results: List[FileParseResult] = [parse_pdf_file(p) for p in new_paths]
        if not self._validate_single_tk(results):
            return

        all_records: List[ShipmentRecord] = []
        for res in results:
            all_records.extend(res.records)

        archive_path = self._save_archive_snapshot(all_records)
        sess = self.session_mgr.create_session_from_parse_results(results, dataset_excel_path=archive_path)
        self._activate_session(sess)
        self._maybe_enrich_yandex_tracks(sess)

    def _append_pdfs_to_session(self, sid: Optional[str]) -> None:
        if not sid or sid not in self.session_mgr.sessions:
            messagebox.showinfo("Догрузка PDF", "Сначала выберите или создайте сверку.")
            return
        sess = self.session_mgr.sessions[sid]
        if sess.is_closed:
            messagebox.showwarning("Сверка закрыта", "Сначала верните сверку в работу.")
            return

        paths = filedialog.askopenfilenames(
            title=f"Догрузить PDF ({sess.tk}) в сверку",
            filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
        )
        if not paths:
            return

        results = [parse_pdf_file(p) for p in paths]
        expected_tk = sess.tk if sess.tk and sess.tk != "-" else None
        if not self._validate_single_tk(results, expected_tk=expected_tk):
            return

        all_records = list(sess.records)
        for r in results:
            all_records.extend(r.records)
        archive_path = self._save_archive_snapshot(all_records)

        self.session_mgr.append_parse_results(sess, results, dataset_excel_path=archive_path)
        self._activate_session(sess)
        self._maybe_enrich_yandex_tracks(sess)

    def _maybe_enrich_yandex_tracks(self, sess: ReconciliationSession) -> None:
        if sess.tk != "Яндекс" or not sess.records:
            return
        if not messagebox.askyesno(
            "Трек-номера Яндекс",
            "Сопоставить заказы (ALICESTORE) с трек-номерами Яндекс из Excel-таблицы?\n\n"
            "После сопоставления можно сканировать трек-номера YD..., "
            "а также по-прежнему LO-... и номер заказа.",
        ):
            return

        xlsx_path = filedialog.askopenfilename(
            title="Выберите Excel-файл с трек-номерами Яндекс",
            filetypes=[("Excel файлы", "*.xlsx"), ("Все файлы", "*.*")],
        )
        if not xlsx_path:
            return

        try:
            dates, total_rows = inspect_yandex_tracking_excel(xlsx_path)
        except Exception as exc:
            messagebox.showerror("Ошибка чтения Excel", str(exc))
            return

        rec_dates = sorted({(r.act_date or "").strip() for r in sess.records if (r.act_date or "").strip()})
        default_date = rec_dates[0] if len(rec_dates) == 1 else None

        dlg = YandexDateDialog(self.root, self.theme, dates, total_rows, default_date=default_date)
        self.root.wait_window(dlg)
        if not dlg.confirmed:
            return

        try:
            track_map = load_yandex_tracking_map(xlsx_path, date_filter=dlg.selected_date)
        except Exception as exc:
            messagebox.showerror("Ошибка сопоставления", str(exc))
            return

        matched, missing, total = enrich_yandex_records_with_tracks(sess.records, track_map)
        archive_path = self._save_archive_snapshot(sess.records)
        if archive_path:
            sess.dataset_excel_path = archive_path
        self.session_mgr.save_session(sess)
        self._activate_session(sess)

        date_note = f" (дата: {dlg.selected_date})" if dlg.selected_date else " (все даты)"
        messagebox.showinfo(
            "Сопоставление завершено",
            f"Таблица трек-номеров загружена{date_note}.\n\n"
            f"Всего заказов Яндекс: {total}\n"
            f"Сопоставлено с трек-номерами: {matched}\n"
            f"Без трек-номера: {missing}",
        )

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

        tks = sorted({r.tk for r in recs if r.tk})
        if len(tks) > 1:
            messagebox.showerror(
                "Разные транспортные компании",
                f"В выбранном Excel-файле смешаны разные ТК: {', '.join(tks)}.\n"
                "Загрузите файл, содержащий отправления одной ТК.",
            )
            return

        sess = self.session_mgr.create_session_from_excel(path, recs)
        self._activate_session(sess)

    def _save_excel(self) -> None:
        if not self.current_session or not self.current_session.records:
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
            save_records_to_excel(self.current_session.records, out_path)
            self.current_session.dataset_excel_path = out_path
            self._persist_current()
            messagebox.showinfo("Готово", f"Файл сохранен:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка сохранения", str(exc))

    def _open_current_dataset(self) -> None:
        path = self.current_session.dataset_excel_path if self.current_session else None
        if not path or not os.path.exists(path):
            messagebox.showwarning("Датасет", "Сначала загрузите PDF файлы или Excel датасет.")
            return
        open_file_in_os(path)

    def _open_pdf_path(self, path: str) -> None:
        if not path or not os.path.exists(path):
            messagebox.showwarning("Открытие PDF", "Выберите существующий PDF файл во вкладке «Файлы акта».")
            return
        open_file_in_browser(path)

    # === Закрытие / Переоткрытие / Удаление сверок ===
    def _toggle_close_or_reopen(self, sid: str) -> None:
        sess = self.session_mgr.sessions.get(sid)
        if not sess:
            return
        if sess.is_closed:
            self.session_mgr.reopen_session(sid)
            self._activate_session(sess)
            return

        found, total = sess.get_progress()
        msg = f"Завершить сверку ({sess.tk or '-'})?\nОтсканировано: {found} из {total}."
        if found < total:
            msg += f"\n\nВнимание: не отсканировано {total - found} строк."
        if not messagebox.askyesno("Завершить сверку", msg):
            return
        if messagebox.askyesno("Итоговая сверка", "Выгрузить итоговую сверку в Excel перед закрытием?"):
            if self.current_session is not sess:
                self._activate_session(sess)
            self._export_final_reconciliation()

        self.session_mgr.close_session(sid)
        nxt = self.session_mgr.get_active_session()
        self._activate_session(nxt if nxt and not nxt.is_closed else None)

    def _delete_session(self, sid: str) -> None:
        sess = self.session_mgr.sessions.get(sid)
        if not sess:
            return
        if not messagebox.askyesno(
            "Удалить сверку",
            f"Удалить сверку ({sess.tk or '-'}) вместе с журналом сканирования?\nДействие необратимо.",
        ):
            return
        was_current = self.current_session is sess
        self.session_mgr.delete_session(sid)
        if was_current:
            self.current_session = None
            self._activate_session(self.session_mgr.get_active_session())
        else:
            self._refresh_sessions_list()

    # === Сканирование и экспорт ===
    def _on_manual_submit(self) -> None:
        code = self.manual_code_var.get().strip()
        if not code:
            return
        self.manual_code_var.set("")
        self._handle_scan(code)

    def _handle_scan(self, raw_code: str) -> None:
        code = raw_code.strip()
        if not code:
            return

        if self.test_mode_var.get():
            self.workspace.banner.set_status(
                "info",
                f"ТЕСТ СКАНЕРА — ШК: {code}",
                f"Длина: {len(code)} симв. (в журнал не записано)",
            )
            return

        if self.current_session is None:
            self.workspace.banner.set_status(
                "error",
                "Нет активной сверки",
                "Нажмите «+ Новая сверка (PDF)» или выберите сверку в списке слева.",
            )
            self._play_outcome_sound("error")
            return

        if self.current_session.is_closed:
            self.workspace.banner.set_status(
                "warn",
                f"Сверка ({self.current_session.tk or '-'}) закрыта",
                "Нажмите «Вернуть в работу» слева, чтобы продолжить сканирование.",
            )
            self._play_outcome_sound("error")
            return

        outcome = self.reconciler.process_scan(
            session=self.current_session,
            code=code,
            partial=(self.search_mode_var.get() == "partial"),
            search_archive=self.settings.search_archive,
            archive_dir=self.archive_dir,
            yandex_multiplace_by_repeat=self.settings.yandex_multiplace_by_repeat,
        )
        self.workspace.banner.set_status(outcome.kind, outcome.banner_title, outcome.banner_detail)
        self._play_outcome_sound(outcome.kind)
        self._refresh_workspace_tables(highlight_dataset_row=outcome.dataset_row)
        self._persist_current()

    def _export_log(self) -> None:
        if not self.current_session or not self.current_session.scan_log:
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
            export_scan_log_to_excel(self.current_session.scan_log, out_path)
            messagebox.showinfo("Готово", f"Журнал выгружен:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка выгрузки", str(exc))

    def _export_final_reconciliation(self) -> None:
        if not self.current_session or not self.current_session.records:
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
            export_final_reconciliation(
                self.current_session.records,
                self.current_session.scan_log,
                out_path,
            )
            messagebox.showinfo("Готово", f"Итоговая сверка сохранена:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Ошибка выгрузки", str(exc))

    def _on_close(self) -> None:
        self._persist_current()
        try:
            self.session_mgr.save_state({
                "active_tab": self.workspace.tabs.active_key,
            })
        except Exception:
            pass
        self.scanner.disconnect()
        self.root.destroy()
