import datetime
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from core.excel_io import search_in_archive
from core.models import ReconciliationSession, ShipmentRecord


@dataclass
class ScanOutcome:
    """Результат проверки одного отсканированного штрихкода."""
    kind: str               # "ok" | "warn" | "error"
    banner_title: str
    banner_detail: str
    log_entry: dict
    dataset_row: Optional[int] = None


def normalize_scan_code(code: str) -> str:
    key = code.strip().upper()
    if key.startswith("[CDK]"):
        return key[5:].strip()
    return key


def dalli_physical_codes(rec: ShipmentRecord) -> List[str]:
    if rec.tk == "Далли" and rec.tk_code.endswith("__"):
        base = rec.tk_code[:-2].upper()
        cnt = int(rec.places) if rec.places.isdigit() and int(rec.places) > 0 else 1
        return [f"{base}{i:02d}" for i in range(1, cnt + 1)]
    if rec.tk == "Яндекс" and rec.customer_barcode and "," in rec.customer_barcode:
        return [p.strip().upper() for p in rec.customer_barcode.split(",") if p.strip()]
    return []


class Reconciler:
    """Индексация записей текущей сверки и обработка сканирований."""

    def __init__(self) -> None:
        self.records: List[ShipmentRecord] = []
        self.index_tk: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}
        self.index_our: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}
        self.index_cust: Dict[str, List[Tuple[int, ShipmentRecord]]] = {}

    @property
    def unique_tk_count(self) -> int:
        return len(self.index_tk)

    @staticmethod
    def record_date(rec: ShipmentRecord) -> str:
        """Возвращает дату акта приёма-передачи (не дату заказа)."""
        return (rec.act_date or "").strip()

    def get_available_dates(self) -> List[str]:
        """Возвращает отсортированный список уникальных дат отгрузки из записей."""
        dates = {self.record_date(r) for r in self.records if self.record_date(r)}

        def _sort_key(d: str):
            parts = d.split(".")
            if len(parts) == 3 and all(p.isdigit() for p in parts):
                return (0, int(parts[2]), int(parts[1]), int(parts[0]), d)
            return (1, 0, 0, 0, d)

        return sorted(dates, key=_sort_key)

    def get_filtered_progress(
        self,
        scan_log: List[dict],
        date_filter: Optional[str] = None,
    ) -> Tuple[int, int]:
        """Возвращает (найдено, всего) с учётом фильтра по дню отгрузки."""
        if not date_filter:
            total = len(self.records)
            found_rows = {
                e["dataset_row"]
                for e in scan_log
                if e.get("status") == "НАЙДЕНО" and isinstance(e.get("dataset_row"), int)
            }
            return len(found_rows), total

        target_indices = {
            idx for idx, r in enumerate(self.records, start=1)
            if self.record_date(r) == date_filter
        }
        found_rows = {
            e["dataset_row"]
            for e in scan_log
            if e.get("status") == "НАЙДЕНО"
            and isinstance(e.get("dataset_row"), int)
            and e["dataset_row"] in target_indices
        }
        return len(found_rows), len(target_indices)

    def bind_records(self, records: List[ShipmentRecord]) -> None:
        self.records = records
        self.index_tk.clear()
        self.index_our.clear()
        self.index_cust.clear()
        for idx, rec in enumerate(self.records, start=1):
            if rec.tk_code:
                self.index_tk.setdefault(rec.tk_code.upper(), []).append((idx, rec))
            if rec.our_code:
                self.index_our.setdefault(rec.our_code.upper(), []).append((idx, rec))
            if rec.customer_barcode:
                if "," in rec.customer_barcode:
                    for part in rec.customer_barcode.split(","):
                        p = part.strip().upper()
                        if p:
                            self.index_cust.setdefault(p, []).append((idx, rec))
                else:
                    self.index_cust.setdefault(rec.customer_barcode.upper(), []).append((idx, rec))

    def find_in_current(self, code: str, partial: bool) -> Optional[Tuple[int, ShipmentRecord, str]]:
        key = normalize_scan_code(code)
        if not key:
            return None

        if not partial:
            hits = self.index_tk.get(key) or self.index_our.get(key) or self.index_cust.get(key)
            if hits:
                idx, rec = hits[0]
                phys_codes = dalli_physical_codes(rec)
                matched_phys = key if key in phys_codes else ""
                return (idx, rec, matched_phys)
            for idx, rec in enumerate(self.records, start=1):
                for phys in dalli_physical_codes(rec):
                    if key == phys:
                        return (idx, rec, phys)
            return None

        for idx, rec in enumerate(self.records, start=1):
            for phys in dalli_physical_codes(rec):
                if key in phys:
                    return (idx, rec, phys)
            fields = [rec.tk_code.upper(), rec.our_code.upper(), rec.customer_barcode.upper()]
            if any(key in f for f in fields if f):
                return (idx, rec, "")
        return None

    def process_scan(
        self,
        session: ReconciliationSession,
        code: str,
        partial: bool,
        search_archive: bool,
        archive_dir: str,
        yandex_multiplace_by_repeat: bool = False,
    ) -> ScanOutcome:
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        mode_label = "По части" if partial else "Целый"

        hit = self.find_in_current(code, partial=partial)
        if hit:
            row_idx, rec, matched_phys = hit
            phys_codes = dalli_physical_codes(rec)
            if phys_codes and len(phys_codes) > 1:
                places_set = session.dalli_scanned_places.setdefault(row_idx, set())
                phys_key = (matched_phys or code).upper()
                if phys_key in places_set:
                    scanned_cnt = len(places_set)
                    total_cnt = len(phys_codes)
                    entry = {
                        "time": now_str,
                        "scanned": code,
                        "mode": mode_label,
                        "status": "ПОВТОР",
                        "status_display": f"ПОВТОР ({scanned_cnt}/{total_cnt})",
                        "dataset_row": row_idx,
                        "source": rec.source_file,
                        "record": rec,
                    }
                    session.scan_log.append(entry)
                    return ScanOutcome(
                        kind="error",
                        banner_title=f"ПОВТОР СКАНИРОВАНИЯ — ШК: {code}",
                        banner_detail=(
                            f"Уже есть в списке (место {phys_key}, {scanned_cnt}/{total_cnt})  •  "
                            f"ТК: {rec.tk}  •  Наш заказ: {rec.our_code or '-'}  •  Строка №{row_idx}"
                        ),
                        log_entry=entry,
                        dataset_row=row_idx,
                    )

                places_set.add(phys_key)
                scanned_cnt = len(places_set)
                total_cnt = len(phys_codes)
                if scanned_cnt < total_cnt:
                    status_key = "ЧАСТИЧНО"
                    status_disp = f"ЧАСТИЧНО ({scanned_cnt}/{total_cnt})"
                    kind = "warn"
                else:
                    status_key = "НАЙДЕНО"
                    status_disp = f"НАЙДЕНО ({scanned_cnt}/{total_cnt})"
                    kind = "ok"
            elif (
                yandex_multiplace_by_repeat
                and rec.tk == "Яндекс"
                and rec.places.isdigit()
                and int(rec.places) > 1
            ):
                total_cnt = int(rec.places)
                prev_cnt = sum(
                    1
                    for e in session.scan_log
                    if e.get("dataset_row") == row_idx
                    and e.get("status") in ("ЧАСТИЧНО", "НАЙДЕНО")
                )
                if prev_cnt >= total_cnt:
                    entry = {
                        "time": now_str,
                        "scanned": code,
                        "mode": mode_label,
                        "status": "ПОВТОР",
                        "status_display": f"ПОВТОР ({total_cnt}/{total_cnt})",
                        "dataset_row": row_idx,
                        "source": rec.source_file,
                        "record": rec,
                    }
                    session.scan_log.append(entry)
                    return ScanOutcome(
                        kind="error",
                        banner_title=f"ПОВТОР СКАНИРОВАНИЯ — ШК: {code}",
                        banner_detail=(
                            f"Все места уже отсканированы ({total_cnt}/{total_cnt})  •  "
                            f"ТК: {rec.tk}  •  Наш заказ: {rec.our_code or '-'}  •  Строка №{row_idx}"
                        ),
                        log_entry=entry,
                        dataset_row=row_idx,
                    )

                new_cnt = prev_cnt + 1
                if new_cnt < total_cnt:
                    status_key = "ЧАСТИЧНО"
                    status_disp = f"ЧАСТИЧНО ({new_cnt}/{total_cnt})"
                    kind = "warn"
                else:
                    status_key = "НАЙДЕНО"
                    status_disp = f"НАЙДЕНО ({new_cnt}/{total_cnt})"
                    kind = "ok"
            else:
                prev_time = next(
                    (
                        e.get("time", "")
                        for e in session.scan_log
                        if e.get("status") == "НАЙДЕНО" and e.get("dataset_row") == row_idx
                    ),
                    None,
                )
                if prev_time is not None:
                    entry = {
                        "time": now_str,
                        "scanned": code,
                        "mode": mode_label,
                        "status": "ПОВТОР",
                        "status_display": "ПОВТОР",
                        "dataset_row": row_idx,
                        "source": rec.source_file,
                        "record": rec,
                    }
                    session.scan_log.append(entry)
                    return ScanOutcome(
                        kind="error",
                        banner_title=f"ПОВТОР СКАНИРОВАНИЯ — ШК: {code}",
                        banner_detail=(
                            f"Уже есть в списке (отсканирован в {prev_time})  •  "
                            f"ТК: {rec.tk}  •  Наш заказ: {rec.our_code or '-'}  •  Строка №{row_idx}"
                        ),
                        log_entry=entry,
                        dataset_row=row_idx,
                    )

                status_key = "НАЙДЕНО"
                status_disp = "НАЙДЕНО"
                kind = "ok"

            entry = {
                "time": now_str,
                "scanned": code,
                "mode": mode_label,
                "status": status_key,
                "status_display": status_disp,
                "dataset_row": row_idx,
                "source": rec.source_file,
                "record": rec,
            }
            session.scan_log.append(entry)
            return ScanOutcome(
                kind=kind,
                banner_title=f"{status_disp} — ШК: {code}",
                banner_detail=(
                    f"ТК: {rec.tk}  •  Наш заказ: {rec.our_code or '-'}  •  "
                    f"Строка №{row_idx}  •  Файл: {rec.source_file}"
                ),
                log_entry=entry,
                dataset_row=row_idx,
            )

        if search_archive:
            arch_matches = search_in_archive(archive_dir, code, partial=partial)
            if arch_matches:
                fname, row_idx, rec = arch_matches[0]
                entry = {
                    "time": now_str,
                    "scanned": code,
                    "mode": mode_label,
                    "status": "В АРХИВЕ",
                    "status_display": "В АРХИВЕ",
                    "dataset_row": row_idx,
                    "source": fname,
                    "record": rec,
                }
                session.scan_log.append(entry)
                return ScanOutcome(
                    kind="warn",
                    banner_title=f"НАЙДЕНО В АРХИВЕ — ШК: {code}",
                    banner_detail=(
                        f"Архив: {fname}  •  ТК: {rec.tk}  •  "
                        f"Наш заказ: {rec.our_code or '-'}  •  Строка №{row_idx}"
                    ),
                    log_entry=entry,
                )

        entry = {
            "time": now_str,
            "scanned": code,
            "mode": mode_label,
            "status": "НЕ НАЙДЕНО",
            "status_display": "НЕ НАЙДЕНО",
            "dataset_row": "-",
            "source": "-",
            "record": None,
        }
        session.scan_log.append(entry)
        return ScanOutcome(
            kind="error",
            banner_title=f"НЕ НАЙДЕНО — ШК: {code}",
            banner_detail="Код отсутствует в текущей сверке.",
            log_entry=entry,
        )

    def build_reverse_rows(
        self,
        scan_log: List[dict],
        dalli_scanned_places: Dict[int, Set[str]],
        date_filter: Optional[str] = None,
        yandex_multiplace_by_repeat: bool = False,
    ) -> List[Tuple[tuple, str]]:
        """Формирует строки последовательной сверки: [(values_tuple, tag)]."""
        found_times: Dict[int, str] = {}
        scan_counts: Dict[int, int] = {}
        for e in scan_log:
            if e.get("status") in ("НАЙДЕНО", "ЧАСТИЧНО") and isinstance(e.get("dataset_row"), int):
                r_id = e["dataset_row"]
                found_times.setdefault(r_id, e.get("time", ""))
                scan_counts[r_id] = scan_counts.get(r_id, 0) + 1

        rows: List[Tuple[tuple, str]] = []
        for idx, rec in enumerate(self.records, start=1):
            if date_filter and self.record_date(rec) != date_filter:
                continue
            phys_codes = dalli_physical_codes(rec)
            is_phys_multi = len(phys_codes) > 1
            is_yandex_multi = (
                yandex_multiplace_by_repeat
                and rec.tk == "Яндекс"
                and rec.places.isdigit()
                and int(rec.places) > 1
            )
            if is_phys_multi:
                total_places = len(phys_codes)
                scanned_cnt = len(dalli_scanned_places.get(idx, set()))
                if scanned_cnt >= total_places:
                    status, tag = f"НАЙДЕНО ({scanned_cnt}/{total_places})", "found"
                elif scanned_cnt > 0:
                    status, tag = f"ЧАСТИЧНО ({scanned_cnt}/{total_places})", "partial_dalli"
                else:
                    status, tag = f"НЕ НАЙДЕНО (0/{total_places})", "missing"
            elif is_yandex_multi:
                total_places = int(rec.places)
                scanned_cnt = min(total_places, scan_counts.get(idx, 0))
                if scanned_cnt >= total_places:
                    status, tag = f"НАЙДЕНО ({scanned_cnt}/{total_places})", "found"
                elif scanned_cnt > 0:
                    status, tag = f"ЧАСТИЧНО ({scanned_cnt}/{total_places})", "partial_dalli"
                else:
                    status, tag = f"НЕ НАЙДЕНО (0/{total_places})", "missing"
            else:
                if idx in found_times:
                    status, tag = "НАЙДЕНО", "found"
                else:
                    status, tag = "НЕ НАЙДЕНО", "missing"

            tk_col = (
                f"{rec.tk_code} / {rec.customer_barcode}"
                if (rec.tk == "Яндекс" and rec.customer_barcode)
                else rec.tk_code
            )
            values = (
                found_times.get(idx, "-"),
                tk_col,
                status,
                rec.tk,
                rec.our_code or "-",
                idx,
                rec.source_file,
            )
            rows.append((values, tag))
        return rows
