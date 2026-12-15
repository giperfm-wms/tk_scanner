import datetime
import json
import os
import uuid
from typing import Any, Dict, List, Optional

from core.models import (
    SESSION_STATUS_ACTIVE,
    SESSION_STATUS_CLOSED,
    FileParseResult,
    ReconciliationSession,
    SessionFileInfo,
    ShipmentRecord,
    now_iso,
)


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


class SessionManager:
    """Управляет сохранением, восстановлением и переключением сессий сверки."""

    def __init__(self, sessions_dir: str) -> None:
        self.sessions_dir = sessions_dir
        os.makedirs(self.sessions_dir, exist_ok=True)
        self.state_path = os.path.join(self.sessions_dir, "state.json")
        self.sessions: Dict[str, ReconciliationSession] = {}
        self.active_session_id: Optional[str] = None
        self.ui_state: Dict[str, Any] = {}

    def _session_path(self, session_id: str) -> str:
        return os.path.join(self.sessions_dir, f"session_{session_id}.json")

    def load_all(self) -> None:
        self.sessions.clear()
        self.active_session_id = None
        self.ui_state = {}

        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                if isinstance(state, dict):
                    self.active_session_id = state.get("active_session_id")
                    if isinstance(state.get("ui_state"), dict):
                        self.ui_state = state["ui_state"]
            except Exception:
                pass

        for fname in sorted(os.listdir(self.sessions_dir)):
            if not (fname.startswith("session_") and fname.endswith(".json")):
                continue
            fpath = os.path.join(self.sessions_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                sess = ReconciliationSession.from_dict(data)
                self.sessions[sess.session_id] = sess
            except Exception:
                continue

        if self.active_session_id and self.active_session_id not in self.sessions:
            self.active_session_id = None

        if self.active_session_id is None:
            open_sessions = self.list_sessions(include_closed=False)
            if open_sessions:
                self.active_session_id = open_sessions[0].session_id

    def save_state(self, ui_state: Optional[Dict[str, Any]] = None) -> None:
        if ui_state is not None:
            self.ui_state.update(ui_state)
        _atomic_write_json(
            self.state_path,
            {
                "active_session_id": self.active_session_id,
                "ui_state": self.ui_state,
            },
        )

    def save_session(self, session: ReconciliationSession) -> None:
        session.touch()
        self.sessions[session.session_id] = session
        _atomic_write_json(self._session_path(session.session_id), session.to_dict())

    def get_active_session(self) -> Optional[ReconciliationSession]:
        if not self.active_session_id:
            return None
        return self.sessions.get(self.active_session_id)

    def set_active_session(self, session_id: Optional[str]) -> Optional[ReconciliationSession]:
        if session_id is not None and session_id not in self.sessions:
            return None
        self.active_session_id = session_id
        self.save_state()
        return self.get_active_session()

    def list_sessions(
        self,
        include_closed: bool = True,
        sort_by: str = "date",
        sort_desc: bool = True,
    ) -> List[ReconciliationSession]:
        items = list(self.sessions.values())
        if not include_closed:
            items = [s for s in items if not s.is_closed]

        if sort_by == "tk":
            items.sort(
                key=lambda s: ((s.tk or "").lower(), -(self._parse_ts(s.created_at)), s.session_id),
                reverse=sort_desc,
            )
        elif sort_by == "status":
            order_map = {"Открыта": 0, "В работе": 1, "Готово": 2, "Закрыта": 3}
            items.sort(
                key=lambda s: (order_map.get(s.get_status_label(), 9), -(self._parse_ts(s.created_at)), s.session_id),
                reverse=sort_desc,
            )
        else:
            items.sort(
                key=lambda s: (self._parse_ts(s.created_at), s.session_id),
                reverse=sort_desc,
            )
        return items

    @staticmethod
    def _parse_ts(iso_str: str) -> float:
        try:
            return datetime.datetime.fromisoformat(iso_str).timestamp()
        except Exception:
            return 0.0

    def find_active_by_file_path(self, file_path: str) -> Optional[ReconciliationSession]:
        norm = os.path.normcase(os.path.abspath(file_path))
        for sess in self.sessions.values():
            if sess.is_closed:
                continue
            for sf in sess.source_files:
                if sf.file_path and os.path.normcase(os.path.abspath(sf.file_path)) == norm:
                    return sess
        return None

    def create_session_from_parse_results(
        self,
        results: List[FileParseResult],
        dataset_excel_path: Optional[str] = None,
        custom_name: Optional[str] = None,
    ) -> ReconciliationSession:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        sid = f"{stamp}_{uuid.uuid4().hex[:6]}"

        source_files = [SessionFileInfo.from_parse_result(r) for r in results]
        records: List[ShipmentRecord] = []
        for r in results:
            records.extend(r.records)

        if custom_name:
            name = custom_name
        elif len(results) == 1:
            name = results[0].file_name
        else:
            name = f"Пакет ({len(results)} PDF): {results[0].file_name}"

        tks = sorted({r.tk for r in results if r.tk and r.tk != "Ошибка"})
        tk_label = tks[0] if len(tks) == 1 else (", ".join(tks) if tks else "-")
        dates = sorted({r.act_date for r in results if r.act_date})
        date_label = dates[0] if len(dates) == 1 else (", ".join(dates) if dates else "-")

        sess = ReconciliationSession(
            session_id=sid,
            name=name,
            tk=tk_label,
            act_date=date_label,
            status=SESSION_STATUS_ACTIVE,
            source_files=source_files,
            dataset_excel_path=dataset_excel_path,
            records=records,
        )
        self.save_session(sess)
        self.set_active_session(sid)
        return sess

    def create_session_from_excel(
        self,
        excel_path: str,
        records: List[ShipmentRecord],
    ) -> ReconciliationSession:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        sid = f"{stamp}_{uuid.uuid4().hex[:6]}"

        fname = os.path.basename(excel_path)
        tks = sorted({r.tk for r in records if r.tk})
        tk_label = tks[0] if len(tks) == 1 else ("Из Excel" if not tks else ", ".join(tks))
        dates = sorted({r.act_date for r in records if r.act_date})
        date_label = dates[0] if len(dates) == 1 else "-"

        sf = SessionFileInfo(
            file_path=excel_path,
            file_name=fname,
            tk=tk_label,
            act_date=date_label,
            unique_tk_codes=len({r.tk_code for r in records if r.tk_code}),
            row_count=len(records),
        )
        sess = ReconciliationSession(
            session_id=sid,
            name=fname,
            tk=tk_label,
            act_date=date_label,
            status=SESSION_STATUS_ACTIVE,
            source_files=[sf],
            dataset_excel_path=excel_path,
            records=records,
        )
        self.save_session(sess)
        self.set_active_session(sid)
        return sess

    def append_parse_results(
        self,
        session: ReconciliationSession,
        results: List[FileParseResult],
        dataset_excel_path: Optional[str] = None,
    ) -> None:
        for r in results:
            session.source_files.append(SessionFileInfo.from_parse_result(r))
            session.records.extend(r.records)

        if dataset_excel_path:
            session.dataset_excel_path = dataset_excel_path

        tks = sorted({sf.tk for sf in session.source_files if sf.tk and sf.tk != "Ошибка"})
        session.tk = tks[0] if len(tks) == 1 else (", ".join(tks) if tks else session.tk)
        dates = sorted({sf.act_date for sf in session.source_files if sf.act_date})
        session.act_date = dates[0] if len(dates) == 1 else (", ".join(dates) if dates else session.act_date)
        if len(session.source_files) > 1 and not session.name.startswith("Пакет"):
            session.name = f"Пакет ({len(session.source_files)} PDF): {session.source_files[0].file_name}"

        self.save_session(session)

    def close_session(self, session_id: str) -> None:
        sess = self.sessions.get(session_id)
        if not sess:
            return
        sess.status = SESSION_STATUS_CLOSED
        sess.closed_at = now_iso()
        self.save_session(sess)

        if self.active_session_id == session_id:
            open_sessions = self.list_sessions(include_closed=False)
            self.active_session_id = open_sessions[0].session_id if open_sessions else None
            self.save_state()

    def reopen_session(self, session_id: str) -> None:
        sess = self.sessions.get(session_id)
        if not sess:
            return
        sess.status = SESSION_STATUS_ACTIVE
        sess.closed_at = None
        self.save_session(sess)
        self.set_active_session(session_id)

    def delete_session(self, session_id: str) -> None:
        if session_id not in self.sessions:
            return
        del self.sessions[session_id]
        fpath = self._session_path(session_id)
        if os.path.exists(fpath):
            try:
                os.remove(fpath)
            except Exception:
                pass

        if self.active_session_id == session_id:
            open_sessions = self.list_sessions(include_closed=False)
            all_sessions = self.list_sessions(include_closed=True)
            if open_sessions:
                self.active_session_id = open_sessions[0].session_id
            elif all_sessions:
                self.active_session_id = all_sessions[0].session_id
            else:
                self.active_session_id = None
            self.save_state()

    def clear_all(self) -> None:
        """Полный сброс: удаляет все сверки и состояние с диска."""
        self.sessions.clear()
        self.active_session_id = None
        self.ui_state = {}
        if os.path.isdir(self.sessions_dir):
            for fname in os.listdir(self.sessions_dir):
                if fname.startswith("session_") and fname.endswith(".json"):
                    try:
                        os.remove(os.path.join(self.sessions_dir, fname))
                    except Exception:
                        pass
        if os.path.exists(self.state_path):
            try:
                os.remove(self.state_path)
            except Exception:
                pass
