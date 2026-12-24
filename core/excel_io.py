import datetime
import os
import re
from typing import Dict, List, Optional, Tuple
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from core.models import ShipmentRecord

EXCEL_HEADERS = [
    "ТК",
    "Файл PDF",
    "Дата акта",
    "№ строки",
    "Внутренний номер ТК",
    "Наш номер заказа",
    "ШК Заказчика",
    "Вес (кг)",
    "Объявленная ценность",
    "Кол. мест",
    "Дата заказа",
    "Налож. платеж",
]


def _autosize_columns(ws) -> None:
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 12), 45)


def save_records_to_excel(records: List[ShipmentRecord], output_path: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Все отправления"

    header_fill = PatternFill(start_color="1F1F1F", end_color="1F1F1F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(EXCEL_HEADERS)
    for col_idx in range(1, len(EXCEL_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for idx, rec in enumerate(records, start=1):
        ws.append([
            rec.tk,
            rec.source_file,
            rec.act_date,
            idx,
            rec.tk_code,
            rec.our_code,
            rec.customer_barcode,
            rec.weight,
            rec.declared_value,
            rec.places,
            rec.order_date,
            rec.cod_amount,
        ])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:L{max(1, len(records) + 1)}"
    _autosize_columns(ws)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    wb.save(output_path)


_LEGACY_PREFIX_RE = re.compile(r"^\d+\s*-\s*")


def _normalize_excel_date(val) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime.datetime):
        return val.strftime("%d.%m.%Y")
    if isinstance(val, datetime.date):
        return val.strftime("%d.%m.%Y")
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return s


def _clean_yandex_track_token(token: str) -> str:
    s = token.strip()
    if not s or s in ("-", "—", "None", "null"):
        return ""
    s = _LEGACY_PREFIX_RE.sub("", s).strip()
    if not s or s in ("-", "—"):
        return ""
    return s.upper()


def _parse_yandex_track_cell(raw_val) -> List[str]:
    if raw_val is None:
        return []
    raw_str = str(raw_val).strip()
    if not raw_str:
        return []
    result: List[str] = []
    seen = set()
    for part in re.split(r"[,;\n]+", raw_str):
        cleaned = _clean_yandex_track_token(part)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _detect_yandex_track_columns(header: Optional[tuple]) -> Tuple[int, int, int]:
    """Определяет индексы колонок (номер заказа, дата отгрузки, трек-номер)."""
    idx_order, idx_date, idx_track = 0, 1, 2
    if not header:
        return idx_order, idx_date, idx_track
    for idx, cell in enumerate(header):
        name = str(cell or "").strip().lower()
        if not name:
            continue
        if "номер" in name and "шк" not in name and "трек" not in name:
            idx_order = idx
        elif "дата" in name:
            idx_date = idx
        elif "шк" in name or "трек" in name or "грузомест" in name:
            idx_track = idx
    return idx_order, idx_date, idx_track


def inspect_yandex_tracking_excel(excel_path: str) -> Tuple[List[str], int]:
    """Возвращает (отсортированные уникальные даты, кол-во строк) из Excel-таблицы треков Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, _ = _detect_yandex_track_columns(header)

    dates = set()
    row_count = 0
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_val = str(row[idx_order] or "").strip()
        if not order_val:
            continue
        row_count += 1
        if len(row) > idx_date:
            d = _normalize_excel_date(row[idx_date])
            if d:
                dates.add(d)
    wb.close()

    def _sort_key(d: str):
        parts = d.split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            return (0, int(parts[2]), int(parts[1]), int(parts[0]), d)
        return (1, 0, 0, 0, d)

    return sorted(dates, key=_sort_key), row_count


def load_yandex_tracking_map(
    excel_path: str,
    date_filter: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Загружает словарь {OUR_CODE: [TRACK1, ...]} из Excel-таблицы Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, idx_track = _detect_yandex_track_columns(header)

    target_date = (date_filter or "").strip()
    track_map: Dict[str, List[str]] = {}
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_code = str(row[idx_order] or "").strip().upper()
        if not order_code:
            continue
        if target_date:
            row_date = _normalize_excel_date(row[idx_date]) if len(row) > idx_date else ""
            if row_date != target_date:
                continue
        raw_track = row[idx_track] if len(row) > idx_track else None
        tracks = _parse_yandex_track_cell(raw_track)
        if not tracks:
            continue
        existing = track_map.setdefault(order_code, [])
        for t in tracks:
            if t not in existing:
                existing.append(t)
    wb.close()
    return track_map


def enrich_yandex_records_with_tracks(
    records: List[ShipmentRecord],
    track_map: Dict[str, List[str]],
) -> Tuple[int, int, int]:
    """Проставляет трек-номера Яндекса в customer_barcode. Возвращает (сопоставлено, без_трека, всего)."""
    matched = 0
    missing = 0
    total = 0
    for rec in records:
        if rec.tk != "Яндекс":
            continue
        total += 1
        key = (rec.our_code or "").strip().upper()
        tracks = track_map.get(key)
        if tracks:
            rec.customer_barcode = ", ".join(tracks)
            matched += 1
        else:
            missing += 1
    return matched, missing, total


def load_records_from_excel(excel_path: str) -> List[ShipmentRecord]:
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    records: List[ShipmentRecord] = []
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    if not header:
        wb.close()
        return records

    for row in rows:
        vals = [str(v).strip() if v is not None else "" for v in row]
        if len(vals) < 6:
            continue
        vals += [""] * (12 - len(vals))
        records.append(ShipmentRecord(
            tk=vals[0],
            source_file=vals[1],
            act_date=vals[2],
            row_num=vals[3],
            tk_code=vals[4],
            our_code=vals[5],
            customer_barcode=vals[6],
            weight=vals[7],
            declared_value=vals[8],
            places=vals[9],
            order_date=vals[10],
            cod_amount=vals[11],
        ))
    wb.close()
    return records


def search_in_archive(archive_dir: str, query_code: str, partial: bool = True) -> List[Tuple[str, int, ShipmentRecord]]:
    """Ищет код во всех .xlsx файлах в папке archive_dir."""
    matches: List[Tuple[str, int, ShipmentRecord]] = []
    if not os.path.isdir(archive_dir):
        return matches

    q = query_code.strip().upper()
    if q.startswith("[CDK]"):
        q = q[5:].strip()
    if not q:
        return matches

    files = sorted(
        (f for f in os.listdir(archive_dir) if f.lower().endswith(".xlsx") and not f.startswith("~$")),
        reverse=True,
    )
    for fname in files:
        fpath = os.path.join(archive_dir, fname)
        try:
            recs = load_records_from_excel(fpath)
        except Exception:
            continue
        for idx, rec in enumerate(recs, start=1):
            fields = [rec.tk_code.upper(), rec.our_code.upper(), rec.customer_barcode.upper()]
            hit = any((q in f if partial else q == f) for f in fields if f)
            if hit:
                matches.append((fname, idx, rec))
    return matches


def export_scan_log_to_excel(log_rows: List[dict], output_path: str) -> None:
    """Выгружает журнал сканирования со всеми полями в Excel."""
    headers = [
        "Время",
        "Отсканирован ШК",
        "Режим поиска",
        "Результат",
        "ТК",
        "Наш номер заказа",
        "Внутренний номер ТК",
        "ШК Заказчика",
        "№ строки в датасете",
        "Файл / Источник",
        "Дата акта",
        "Вес (кг)",
        "Объявленная ценность",
        "Кол. мест",
        "Дата заказа",
        "Налож. платеж",
    ]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Журнал сканирования"

    header_fill = PatternFill(start_color="1F1F1F", end_color="1F1F1F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in log_rows:
        rec: ShipmentRecord = row.get("record")
        ws.append([
            row.get("time", ""),
            row.get("scanned", ""),
            row.get("mode", ""),
            row.get("status", ""),
            rec.tk if rec else "-",
            rec.our_code if rec else "-",
            rec.tk_code if rec else "-",
            rec.customer_barcode if rec else "",
            row.get("dataset_row", "-"),
            row.get("source", "-"),
            rec.act_date if rec else "",
            rec.weight if rec else "",
            rec.declared_value if rec else "",
            rec.places if rec else "",
            rec.order_date if rec else "",
            rec.cod_amount if rec else "",
        ])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:P{max(1, len(log_rows) + 1)}"
    _autosize_columns(ws)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    wb.save(output_path)


_LEGACY_PREFIX_RE = re.compile(r"^\d+\s*-\s*")


def _normalize_excel_date(val) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime.datetime):
        return val.strftime("%d.%m.%Y")
    if isinstance(val, datetime.date):
        return val.strftime("%d.%m.%Y")
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return s


def _clean_yandex_track_token(token: str) -> str:
    s = token.strip()
    if not s or s in ("-", "—", "None", "null"):
        return ""
    s = _LEGACY_PREFIX_RE.sub("", s).strip()
    if not s or s in ("-", "—"):
        return ""
    return s.upper()


def _parse_yandex_track_cell(raw_val) -> List[str]:
    if raw_val is None:
        return []
    raw_str = str(raw_val).strip()
    if not raw_str:
        return []
    result: List[str] = []
    seen = set()
    for part in re.split(r"[,;\n]+", raw_str):
        cleaned = _clean_yandex_track_token(part)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _detect_yandex_track_columns(header: Optional[tuple]) -> Tuple[int, int, int]:
    """Определяет индексы колонок (номер заказа, дата отгрузки, трек-номер)."""
    idx_order, idx_date, idx_track = 0, 1, 2
    if not header:
        return idx_order, idx_date, idx_track
    for idx, cell in enumerate(header):
        name = str(cell or "").strip().lower()
        if not name:
            continue
        if "номер" in name and "шк" not in name and "трек" not in name:
            idx_order = idx
        elif "дата" in name:
            idx_date = idx
        elif "шк" in name or "трек" in name or "грузомест" in name:
            idx_track = idx
    return idx_order, idx_date, idx_track


def inspect_yandex_tracking_excel(excel_path: str) -> Tuple[List[str], int]:
    """Возвращает (отсортированные уникальные даты, кол-во строк) из Excel-таблицы треков Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, _ = _detect_yandex_track_columns(header)

    dates = set()
    row_count = 0
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_val = str(row[idx_order] or "").strip()
        if not order_val:
            continue
        row_count += 1
        if len(row) > idx_date:
            d = _normalize_excel_date(row[idx_date])
            if d:
                dates.add(d)
    wb.close()

    def _sort_key(d: str):
        parts = d.split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            return (0, int(parts[2]), int(parts[1]), int(parts[0]), d)
        return (1, 0, 0, 0, d)

    return sorted(dates, key=_sort_key), row_count


def load_yandex_tracking_map(
    excel_path: str,
    date_filter: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Загружает словарь {OUR_CODE: [TRACK1, ...]} из Excel-таблицы Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, idx_track = _detect_yandex_track_columns(header)

    target_date = (date_filter or "").strip()
    track_map: Dict[str, List[str]] = {}
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_code = str(row[idx_order] or "").strip().upper()
        if not order_code:
            continue
        if target_date:
            row_date = _normalize_excel_date(row[idx_date]) if len(row) > idx_date else ""
            if row_date != target_date:
                continue
        raw_track = row[idx_track] if len(row) > idx_track else None
        tracks = _parse_yandex_track_cell(raw_track)
        if not tracks:
            continue
        existing = track_map.setdefault(order_code, [])
        for t in tracks:
            if t not in existing:
                existing.append(t)
    wb.close()
    return track_map


def enrich_yandex_records_with_tracks(
    records: List[ShipmentRecord],
    track_map: Dict[str, List[str]],
) -> Tuple[int, int, int]:
    """Проставляет трек-номера Яндекса в customer_barcode. Возвращает (сопоставлено, без_трека, всего)."""
    matched = 0
    missing = 0
    total = 0
    for rec in records:
        if rec.tk != "Яндекс":
            continue
        total += 1
        key = (rec.our_code or "").strip().upper()
        tracks = track_map.get(key)
        if tracks:
            rec.customer_barcode = ", ".join(tracks)
            matched += 1
        else:
            missing += 1
    return matched, missing, total


def export_final_reconciliation(
    records: List[ShipmentRecord],
    scan_log: List[dict],
    output_path: str,
) -> None:
    """Создает итоговый файл сверки: Лист 1 'Сверка с датасетом', Лист 2 'Отсканированное'."""
    scanned_by_row: dict = {}
    for entry in scan_log:
        if entry.get("status") == "НАЙДЕНО":
            r_idx = entry.get("dataset_row")
            if isinstance(r_idx, int) and r_idx not in scanned_by_row:
                scanned_by_row[r_idx] = entry.get("time", "")

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1F1F1F", end_color="1F1F1F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    found_fill = PatternFill(start_color="D4EDDA", end_color="D4EDDA", fill_type="solid")
    missing_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")

    ws1 = wb.active
    ws1.title = "Сверка с датасетом"
    headers1 = EXCEL_HEADERS + ["Статус сверки", "Время сканирования"]
    ws1.append(headers1)
    for col_idx in range(1, len(headers1) + 1):
        cell = ws1.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for idx, rec in enumerate(records, start=1):
        scan_time = scanned_by_row.get(idx, "")
        status_text = "НАЙДЕНО" if idx in scanned_by_row else "НЕ НАЙДЕНО"
        ws1.append([
            rec.tk,
            rec.source_file,
            rec.act_date,
            idx,
            rec.tk_code,
            rec.our_code,
            rec.customer_barcode,
            rec.weight,
            rec.declared_value,
            rec.places,
            rec.order_date,
            rec.cod_amount,
            status_text,
            scan_time,
        ])
        status_cell = ws1.cell(row=idx + 1, column=len(EXCEL_HEADERS) + 1)
        status_cell.fill = found_fill if idx in scanned_by_row else missing_fill
        status_cell.alignment = Alignment(horizontal="center")

    ws1.freeze_panes = "A2"
    ws1.auto_filter.ref = f"A1:N{max(1, len(records) + 1)}"
    _autosize_columns(ws1)

    ws2 = wb.create_sheet(title="Отсканированное")
    headers2 = [
        "Время",
        "Отсканирован ШК",
        "Режим поиска",
        "Результат",
        "ТК",
        "Наш номер заказа",
        "Внутренний номер ТК",
        "№ строки в датасете",
        "Файл / Источник",
    ]
    ws2.append(headers2)
    for col_idx in range(1, len(headers2) + 1):
        cell = ws2.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for entry in scan_log:
        rec: ShipmentRecord = entry.get("record")
        ws2.append([
            entry.get("time", ""),
            entry.get("scanned", ""),
            entry.get("mode", ""),
            entry.get("status", ""),
            rec.tk if rec else "-",
            rec.our_code if rec else "-",
            rec.tk_code if rec else "-",
            entry.get("dataset_row", "-"),
            entry.get("source", "-"),
        ])

    ws2.freeze_panes = "A2"
    ws2.auto_filter.ref = f"A1:I{max(1, len(scan_log) + 1)}"
    _autosize_columns(ws2)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    wb.save(output_path)


_LEGACY_PREFIX_RE = re.compile(r"^\d+\s*-\s*")


def _normalize_excel_date(val) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime.datetime):
        return val.strftime("%d.%m.%Y")
    if isinstance(val, datetime.date):
        return val.strftime("%d.%m.%Y")
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return s


def _clean_yandex_track_token(token: str) -> str:
    s = token.strip()
    if not s or s in ("-", "—", "None", "null"):
        return ""
    s = _LEGACY_PREFIX_RE.sub("", s).strip()
    if not s or s in ("-", "—"):
        return ""
    return s.upper()


def _parse_yandex_track_cell(raw_val) -> List[str]:
    if raw_val is None:
        return []
    raw_str = str(raw_val).strip()
    if not raw_str:
        return []
    result: List[str] = []
    seen = set()
    for part in re.split(r"[,;\n]+", raw_str):
        cleaned = _clean_yandex_track_token(part)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _detect_yandex_track_columns(header: Optional[tuple]) -> Tuple[int, int, int]:
    """Определяет индексы колонок (номер заказа, дата отгрузки, трек-номер)."""
    idx_order, idx_date, idx_track = 0, 1, 2
    if not header:
        return idx_order, idx_date, idx_track
    for idx, cell in enumerate(header):
        name = str(cell or "").strip().lower()
        if not name:
            continue
        if "номер" in name and "шк" not in name and "трек" not in name:
            idx_order = idx
        elif "дата" in name:
            idx_date = idx
        elif "шк" in name or "трек" in name or "грузомест" in name:
            idx_track = idx
    return idx_order, idx_date, idx_track


def inspect_yandex_tracking_excel(excel_path: str) -> Tuple[List[str], int]:
    """Возвращает (отсортированные уникальные даты, кол-во строк) из Excel-таблицы треков Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, _ = _detect_yandex_track_columns(header)

    dates = set()
    row_count = 0
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_val = str(row[idx_order] or "").strip()
        if not order_val:
            continue
        row_count += 1
        if len(row) > idx_date:
            d = _normalize_excel_date(row[idx_date])
            if d:
                dates.add(d)
    wb.close()

    def _sort_key(d: str):
        parts = d.split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            return (0, int(parts[2]), int(parts[1]), int(parts[0]), d)
        return (1, 0, 0, 0, d)

    return sorted(dates, key=_sort_key), row_count


def load_yandex_tracking_map(
    excel_path: str,
    date_filter: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Загружает словарь {OUR_CODE: [TRACK1, ...]} из Excel-таблицы Яндекса."""
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    idx_order, idx_date, idx_track = _detect_yandex_track_columns(header)

    target_date = (date_filter or "").strip()
    track_map: Dict[str, List[str]] = {}
    for row in rows:
        if not row or len(row) <= idx_order:
            continue
        order_code = str(row[idx_order] or "").strip().upper()
        if not order_code:
            continue
        if target_date:
            row_date = _normalize_excel_date(row[idx_date]) if len(row) > idx_date else ""
            if row_date != target_date:
                continue
        raw_track = row[idx_track] if len(row) > idx_track else None
        tracks = _parse_yandex_track_cell(raw_track)
        if not tracks:
            continue
        existing = track_map.setdefault(order_code, [])
        for t in tracks:
            if t not in existing:
                existing.append(t)
    wb.close()
    return track_map


def enrich_yandex_records_with_tracks(
    records: List[ShipmentRecord],
    track_map: Dict[str, List[str]],
) -> Tuple[int, int, int]:
    """Проставляет трек-номера Яндекса в customer_barcode. Возвращает (сопоставлено, без_трека, всего)."""
    matched = 0
    missing = 0
    total = 0
    for rec in records:
        if rec.tk != "Яндекс":
            continue
        total += 1
        key = (rec.our_code or "").strip().upper()
        tracks = track_map.get(key)
        if tracks:
            rec.customer_barcode = ", ".join(tracks)
            matched += 1
        else:
            missing += 1
    return matched, missing, total
