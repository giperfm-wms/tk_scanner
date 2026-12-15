import datetime
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


SESSION_STATUS_ACTIVE = "active"
SESSION_STATUS_CLOSED = "closed"


def now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def format_short_dt(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.datetime.fromisoformat(iso_str)
        return dt.strftime("%d.%m %H:%M")
    except Exception:
        return iso_str


def format_full_dt(iso_str: Optional[str]) -> str:
    """Форматирует ISO-дату в dd.mm.yyyy HH:MM."""
    if not iso_str:
        return "—"
    try:
        dt = datetime.datetime.fromisoformat(iso_str)
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return iso_str


@dataclass
class ShipmentRecord:
    tk: str
    source_file: str
    act_date: str
    row_num: str
    tk_code: str                # Внутренний номер ТК (ШК Исполнителя / № отправления / № заказа агента)
    our_code: str               # Наш внутренний номер (ALICESTORE-... / № заказа заказчика)
    customer_barcode: str = ""  # ШК Заказчика (если отличается от tk_code, напр. в 5 Пост)
    weight: str = ""
    declared_value: str = ""
    places: str = ""
    order_date: str = ""
    cod_amount: str = ""        # Налож. платеж

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> Optional["ShipmentRecord"]:
        if not data or not isinstance(data, dict):
            return None
        return cls(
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
class FileParseResult:
    file_path: str
    file_name: str
    tk: str
    act_date: str
    records: List[ShipmentRecord] = field(default_factory=list)
    unique_tk_codes: int = 0
    error: Optional[str] = None


@dataclass
class SessionFileInfo:
    file_path: str
    file_name: str
    tk: str
    act_date: str
    unique_tk_codes: int = 0
    row_count: int = 0
    error: Optional[str] = None
    added_at: str = field(default_factory=now_iso)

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
            added_at=str(data.get("added_at") or ""),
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
            added_at=now_iso(),
        )


@dataclass
class ReconciliationSession:
    session_id: str
    name: str
    tk: str = ""
    act_date: str = ""
    status: str = SESSION_STATUS_ACTIVE
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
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
            return "Готово"
        if found > 0 or self.scan_log:
            return "В работе"
        return "Открыта"

    def touch(self) -> None:
        self.updated_at = now_iso()

    def to_dict(self) -> Dict[str, Any]:
        serialized_log: List[Dict[str, Any]] = []
        for entry in self.scan_log:
            item = dict(entry)
            rec = item.get("record")
            if isinstance(rec, ShipmentRecord):
                item["record"] = rec.to_dict()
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
            "records": [r.to_dict() for r in self.records],
            "scan_log": serialized_log,
            "dalli_scanned_places": serialized_dalli,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ReconciliationSession":
        records = [
            r for r in (ShipmentRecord.from_dict(item) for item in data.get("records", []))
            if r is not None
        ]
        scan_log: List[Dict[str, Any]] = []
        for entry in data.get("scan_log", []):
            if not isinstance(entry, dict):
                continue
            item = dict(entry)
            item["record"] = ShipmentRecord.from_dict(item.get("record"))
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
            created_at=str(data.get("created_at") or now_iso()),
            updated_at=str(data.get("updated_at") or now_iso()),
            closed_at=data.get("closed_at"),
            source_files=source_files,
            dataset_excel_path=data.get("dataset_excel_path"),
            records=records,
            scan_log=scan_log,
            dalli_scanned_places=dalli_places,
        )
