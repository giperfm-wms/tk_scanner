import datetime
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from core.excel_io import (
    export_final_reconciliation,
    export_scan_log_to_excel,
    load_records_from_excel,
    save_records_to_excel,
)
from core.models import FileParseResult, ReconciliationSession, ShipmentRecord
from core.paths import get_app_dir, open_file_in_browser, open_file_in_os
from core.pdf_parser import parse_pdf_file
from core.reconciler import Reconciler
from core.scanner_com import ComScanner, list_available_ports
from core.sessions import SessionManager
from ui.header_bar import HeaderBar
from ui.sessions_sidebar import SessionsSidebar
from ui.theme import AppTheme
from ui.workspace_panel import WorkspacePanel


class TkScannerWindow:
    """Главное окно приложения: связывает UI-компоненты и ядро сверки."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.theme = AppTheme(root)
        t = self.theme

        self.root.title("giper.fm — Проверка актов ТК и сканер ШК")
        self.root.geometry(f"{t.px(1260)}x{t.px(840)}")
        self.root.minsize(t.px(1020), t.px(680))

        self.app_dir = get_app_dir()
        self.archive_dir = os.path.join(self.app_dir, "archive")
        os.makedirs(self.archive_dir, exist_ok=True)

        self.session_mgr = SessionManager(os.path.join(self.app_dir, "sessions"))
        self.reconciler = Reconciler()
        self.current_session: Optional[ReconciliationSession] = None

        # Состояние контролов
        self.port_var = tk.StringVar()
        self.test_mode_var = tk.BooleanVar(value=False)
        self.show_closed_var = tk.BooleanVar(value=False)
        self.manual_code_var = tk.StringVar()
        self.search_mode_var = tk.StringVar(value="partial")
        self.search_archive_var = tk.BooleanVar(value=False)

        self.scanner = ComScanner(
            on_scan=lambda code: self.root.after(0, self._handle_scan, code),
            on_error=lambda err: self.root.after(0, self._handle_scanner_error, err),
        )

        self._build_layout()
        self._refresh_ports(auto_connect=True)
        self._restore_state()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        t = self.theme
        c = t.colors

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # 1. Верхняя шапка
        self.header = HeaderBar(
            self.root,
            t,
            port_var=self.port_var,
            test_mode_var=self.test_mode_var,
            on_refresh_ports=lambda: self._refresh_ports(auto_connect=False),
            on_toggle_connect=self._toggle_connect,
        )
        self.header.grid(row=0, column=0, sticky="ew")

        # 2. Основная двухколоночная область: Слева Сверки | Справа Рабочая область
        body = tk.Frame(self.root, bg=c["bg_page"])
        body.grid(row=1, column=0, sticky="nsew", padx=t.px(12), pady=(t.px(10), t.px(4)))
        body.columnconfigure(0, weight=0, minsize=t.px(370))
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
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, t.px(10)))

        self.workspace = WorkspacePanel(
            body,
            t,
            root=self.root,
            manual_code_var=self.manual_code_var,
            search_mode_var=self.search_mode_var,
            search_archive_var=self.search_archive_var,
            on_submit_code=self._on_manual_submit,
            on_append_pdf=lambda: self._append_pdfs_to_session(
                self.current_session.session_id if self.current_session else None
            ),
            on_save_excel=self._save_excel,
            on_open_dataset=self._open_current_dataset,
            on_open_pdf=self._open_pdf_path,
            on_export_log=self._export_log,
            on_export_final=self._export_final_reconciliation,
        )
        self.workspace.grid(row=0, column=1, sticky="nsew")

        # 3. Дисклеймер
        ttk.Label(
            self.root,
            text=(
                "Данные датасета формируются на основе заложенной в программу информации и не являются истиной в последней инстанции — "
                "обязательно сверяйте количество строк, распознанных программой, с исходным PDF-файлом."
            ),
            style="PageFooter.TLabel",
            justify="center",
        ).grid(row=2, column=0, sticky="ew", padx=t.px(12), pady=(0, t.px(6)))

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

    def _connect_port(self, port: str, silent: bool = False) -> None:
        try:
            self.scanner.connect(port)
            self.header.set_connection_state("connected", f"Подключен: {port}")
        except Exception as exc:
            self.header.set_connection_state("error", f"Ошибка {port}")
            if not silent:
                messagebox.showerror("Ошибка COM-порта", f"Не удалось открыть {port}:\n{exc}")

    def _handle_scanner_error(self, err: str) -> None:
        self.scanner.disconnect()
        self.header.set_connection_state("error", "Ошибка связи")
        self.workspace.banner.set_status("error", "Ошибка COM-сканера", err)

    # === Восстановление и управление сверками ===
    def _restore_state(self) -> None:
        self.session_mgr.load_all()
        ui = self.session_mgr.ui_state
        self.search_mode_var.set(ui.get("search_mode", "partial"))
        self.search_archive_var.set(bool(ui.get("search_archive", False)))
        self.show_closed_var.set(bool(ui.get("show_closed", False)))
        active_tab = ui.get("active_tab", "reverse")
        if active_tab in ("log", "reverse", "files"):
            self.workspace.tabs.select(active_tab, trigger=True)

        sess = self.session_mgr.get_active_session()
        if sess:
            self._activate_session(sess, banner_override=None)
            found, total = sess.get_progress()
            self.workspace.banner.set_status(
                "info",
                f"Восстановлена сверка «{sess.name}»",
                f"Отсканировано {found} из {total}. Можно продолжать сканирование.",
            )
        else:
            self._activate_session(None)

    def _refresh_sessions_list(self) -> None:
        sessions = self.session_mgr.list_sessions(include_closed=self.show_closed_var.get())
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
        else:
            self.reconciler.bind_records([])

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
                    f"Сверка «{sess.name}» закрыта",
                    "Нажмите «Вернуть в работу» слева, чтобы продолжить сканирование.",
                )
            else:
                found, total = sess.get_progress()
                self.workspace.banner.set_status(
                    "neutral",
                    f"Активная сверка: «{sess.name}»",
                    f"Отсканировано {found} из {total}. Отсканируйте или введите ШК.",
                )
        self.workspace.focus_scan_input()

    def _refresh_workspace_tables(self) -> None:
        if self.current_session is None:
            self.workspace.refresh_tables([], [])
            self.workspace.update_progress(0, 0)
            return

        reverse_rows = self.reconciler.build_reverse_rows(
            self.current_session.scan_log,
            self.current_session.dalli_scanned_places,
        )
        self.workspace.refresh_tables(self.current_session.scan_log, reverse_rows)
        found, total = self.current_session.get_progress()
        self.workspace.update_progress(found, total)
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

    # === Работа с PDF и Excel ===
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

    def _load_new_pdfs(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Выберите PDF файлы актов ТК",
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

        archive_path = self._save_archive_snapshot(all_records)
        sess = self.session_mgr.create_session_from_parse_results(results, dataset_excel_path=archive_path)
        self._activate_session(sess)

    def _append_pdfs_to_session(self, sid: Optional[str]) -> None:
        if not sid or sid not in self.session_mgr.sessions:
            messagebox.showinfo("Догрузка PDF", "Сначала выберите или создайте сверку.")
            return
        sess = self.session_mgr.sessions[sid]
        if sess.is_closed:
            messagebox.showwarning("Сверка закрыта", "Сначала верните сверку в работу.")
            return

        paths = filedialog.askopenfilenames(
            title=f"Догрузить PDF в сверку «{sess.name}»",
            filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
        )
        if not paths:
            return

        results = [parse_pdf_file(p) for p in paths]
        all_records = list(sess.records)
        for r in results:
            all_records.extend(r.records)
        archive_path = self._save_archive_snapshot(all_records)

        self.session_mgr.append_parse_results(sess, results, dataset_excel_path=archive_path)
        self._activate_session(sess)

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
        msg = f"Завершить сверку «{sess.name}»?\nОтсканировано: {found} из {total}."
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
            f"Удалить сверку «{sess.name}» вместе с журналом сканирования?\nДействие необратимо.",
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
            return

        if self.current_session.is_closed:
            self.workspace.banner.set_status(
                "warn",
                f"Сверка «{self.current_session.name}» закрыта",
                "Нажмите «Вернуть в работу» слева, чтобы продолжить сканирование.",
            )
            return

        outcome = self.reconciler.process_scan(
            session=self.current_session,
            code=code,
            partial=(self.search_mode_var.get() == "partial"),
            search_archive=self.search_archive_var.get(),
            archive_dir=self.archive_dir,
        )
        self.workspace.banner.set_status(outcome.kind, outcome.banner_title, outcome.banner_detail)
        self._refresh_workspace_tables()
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
                "search_mode": self.search_mode_var.get(),
                "search_archive": self.search_archive_var.get(),
                "show_closed": self.show_closed_var.get(),
                "active_tab": self.workspace.tabs.active_key,
            })
        except Exception:
            pass
        self.scanner.disconnect()
        self.root.destroy()
