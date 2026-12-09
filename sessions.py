import datetime
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from pdf_parser import FileParseResult, ShipmentRecord


SESSION_STATUS_ACTIVE = "active"
SESSION_STATUS_CLOSED = "closed"


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def format_short_dt(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.datetime.fromisoformat(iso_str)
        return dt.strftime("%d.%m %H:%M")
    except Exception:
        return iso_str


def _record_to_dict(rec: ShipmentRecord) -> Dict[str, Any]:
    return asdict(rec)


def _record_from_dict(data: Optional[Dict[str, Any]]) -> Optional[ShipmentRecord]:
    if not data or not isinstance(data, dict):
        return None
    return ShipmentRecord(
        tk=str(data.get("tk", "")),
        source_file=str(data.get("source_file", "")),
        act_date=str(data.get("act_date", "")),
        row_num=str(data.get("row_num", "")),
        tk_code=str(data.get("tk_code", "")),
        our_code=str(data.get("our_code", "")),
        customer_barcode=str(data.get("customer_barcode", "")),
        weight=str(data.get("weight", "")),
        declared_value=str(data.get("declared_value", "")),
        places=str(data.get("places", "")),
        order_date=str(data.get("order_date", "")),
        cod_amount=str(data.get("cod_amount", "")),
    )


@dataclass
class SessionFileInfo:
    file_path: str
    file_name: str
    tk: str
    act_date: str
    unique_tk_codes: int = 0
    row_count: int = 0
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionFileInfo":
        return cls(
            file_path=str(data.get("file_path", "")),
            file_name=str(data.get("file_name", "")),
            tk=str(data.get("tk", "")),
            act_date=str(data.get("act_date", "")),
            unique_tk_codes=int(data.get("unique_tk_codes", 0) or 0),
            row_count=int(data.get("row_count", 0) or 0),
            error=data.get("error"),
        )

    @classmethod
    def from_parse_result(cls, res: FileParseResult) -> "SessionFileInfo":
        return cls(
            file_path=res.file_path,
            file_name=res.file_name,
            tk=res.tk,
            act_date=res.act_date,
            unique_tk_codes=res.unique_tk_codes,
            row_count=len(res.records),
            error=res.error,
        )


@dataclass
class ReconciliationSession:
    session_id: str
    name: str
    tk: str = ""
    act_date: str = ""
    status: str = SESSION_STATUS_ACTIVE
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    closed_at: Optional[str] = None
    source_files: List[SessionFileInfo] = field(default_factory=list)
    dataset_excel_path: Optional[str] = None
    records: List[ShipmentRecord] = field(default_factory=list)
    scan_log: List[Dict[str, Any]] = field(default_factory=list)
    dalli_scanned_places: Dict[int, Set[str]] = field(default_factory=dict)

    @property
    def is_closed(self) -> bool:
        return self.status == SESSION_STATUS_CLOSED

    @property
    def total_records(self) -> int:
        return len(self.records)

    @property
    def unique_tk_codes(self) -> int:
        return len({r.tk_code for r in self.records if r.tk_code})

    def get_progress(self) -> Tuple[int, int]:
        """Возвращает (найдено_строк, всего_строк)."""
        total = len(self.records)
        found_rows = {
            e["dataset_row"]
            for e in self.scan_log
            if e.get("status") == "НАЙДЕНО" and isinstance(e.get("dataset_row"), int)
        }
        return len(found_rows), total

    def get_status_label(self) -> str:
        if self.is_closed:
            return "Закрыта"
        found, total = self.get_progress()
        if total > 0 and found >= total:
            return "Готово к закрытию"
        if found > 0 or self.scan_log:
            return "В работе"
        return "Открыта"

    def touch(self) -> None:
        self.updated_at = _now_iso()

    def to_dict(self) -> Dict[str, Any]:
        serialized_log: List[Dict[str, Any]] = []
        for entry in self.scan_log:
            item = dict(entry)
            rec = item.get("record")
            if isinstance(rec, ShipmentRecord):
                item["record"] = _record_to_dict(rec)
            elif not isinstance(rec, dict):
                item["record"] = None
            serialized_log.append(item)

        serialized_dalli = {
            str(k): sorted(list(v))
            for k, v in self.dalli_scanned_places.items()
        }

        return {
            "version": 1,
            "session_id": self.session_id,
            "name": self.name,
            "tk": self.tk,
            "act_date": self.act_date,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "closed_at": self.closed_at,
            "source_files": [sf.to_dict() for sf in self.source_files],
            "dataset_excel_path": self.dataset_excel_path,
            "records": [_record_to_dict(r) for r in self.records],
            "scan_log": serialized_log,
            "dalli_scanned_places": serialized_dalli,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ReconciliationSession":
        records = [
            r for r in (_record_from_dict(item) for item in data.get("records", []))
            if r is not None
        ]
        scan_log: List[Dict[str, Any]] = []
        for entry in data.get("scan_log", []):
            if not isinstance(entry, dict):
                continue
            item = dict(entry)
            item["record"] = _record_from_dict(item.get("record"))
            scan_log.append(item)

        dalli_places: Dict[int, Set[str]] = {}
        raw_dalli = data.get("dalli_scanned_places", {})
        if isinstance(raw_dalli, dict):
            for k, v in raw_dalli.items():
                try:
                    row_idx = int(k)
                except (ValueError, TypeError):
                    continue
                if isinstance(v, list):
                    dalli_places[row_idx] = {str(x) for x in v}

        source_files = [
            SessionFileInfo.from_dict(sf)
            for sf in data.get("source_files", [])
            if isinstance(sf, dict)
        ]

        return cls(
            session_id=str(data.get("session_id") or uuid.uuid4().hex[:12]),
            name=str(data.get("name") or "Без названия"),
            tk=str(data.get("tk") or ""),
            act_date=str(data.get("act_date") or ""),
            status=str(data.get("status") or SESSION_STATUS_ACTIVE),
            created_at=str(data.get("created_at") or _now_iso()),
            updated_at=str(data.get("updated_at") or _now_iso()),
            closed_at=data.get("closed_at"),
            source_files=source_files,
            dataset_excel_path=data.get("dataset_excel_path"),
            records=records,
            scan_log=scan_log,
            dalli_scanned_places=dalli_places,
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
        """Загружает все сохранённые сессии и последнее состояние интерфейса."""
        self.sessions.clear()
        self.active_session_id = None
        self.ui_state = {}

        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                if isinstance(state, dict):
                    self.active_session_id = state.get("active_session_id")
                    self.ui_state = state.get("ui_state", {}) if isinstance(state.get("ui_state"), dict) else {}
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

        # Проверяем актуальность active_session_id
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

    def list_sessions(self, include_closed: bool = True) -> List[ReconciliationSession]:
        items = list(self.sessions.values())
        if not include_closed:
            items = [s for s in items if not s.is_closed]
        # Активные сверху, далее по времени обновления (свежие выше)
        items.sort(key=lambda s: (1 if s.is_closed else 0, -(self._parse_ts(s.updated_at))))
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
        sess.closed_at = _now_iso()
        self.save_session(sess)

        # Если закрыли активную — переключаемся на другую открытую, если есть
        if self.active_session_id == session_id:
            open_sessions = self.list_sessions(include_closed=False)
            self.active_session_id = open_sessions[0].session_id if open_sessions else session_id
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
