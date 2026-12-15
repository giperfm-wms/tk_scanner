import os
import re
from typing import Dict, List, Optional, Tuple
import pdfplumber

from core.models import FileParseResult, ShipmentRecord


_RU_MONTHS: Dict[str, str] = {
    "январ": "01",
    "феврал": "02",
    "март": "03",
    "апрел": "04",
    "мая": "05",
    "май": "05",
    "июн": "06",
    "июл": "07",
    "август": "08",
    "сентябр": "09",
    "октябр": "10",
    "ноябр": "11",
    "декабр": "12",
}

_LOGSIS_CODE_RE = re.compile(r"\bLG\d+-\d+(?:-\d+)?\b", re.IGNORECASE)


def _clean(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def normalize_date_str(text: str) -> str:
    """Извлекает дату в формате dd.mm.yyyy (поддерживает dd.mm.yyyy, yyyy-mm-dd и русские месяцы)."""
    if not text:
        return ""

    m_dot = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", text)
    if m_dot:
        return m_dot.group(1)

    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m_iso:
        return f"{m_iso.group(3)}.{m_iso.group(2)}.{m_iso.group(1)}"

    m_ru = re.search(r"\b(\d{1,2})\s+([а-яА-ЯёЁ]+)\s+(\d{4})\b", text)
    if m_ru:
        day = m_ru.group(1).zfill(2)
        mon_word = m_ru.group(2).lower()
        year = m_ru.group(3)
        for prefix, mon_num in _RU_MONTHS.items():
            if mon_word.startswith(prefix):
                return f"{day}.{mon_num}.{year}"
    return ""


def _detect_tk_and_date(first_page_text: str, file_name: str) -> Tuple[str, str]:
    text_upper = first_page_text.upper()
    act_date = normalize_date_str(first_page_text) or normalize_date_str(file_name)

    if "5 ПОСТ" in text_upper or "5ПОСТ" in text_upper or "5 ПОСТ" in file_name.upper():
        return "5 Пост", act_date
    if "ДАЛЛИ" in text_upper or "ДАЛЛИ" in file_name.upper():
        return "Далли", act_date
    if "ЯНДЕКС" in text_upper or "YANDEX" in text_upper or "ЯНДЕКС" in file_name.upper():
        return "Яндекс", act_date
    if "СДЭК" in text_upper or "CDEK" in text_upper or "№ ЗАКАЗА ИМ" in text_upper or "СДЭК" in file_name.upper():
        return "СДЭК", act_date
    if (
        "LOGSIS" in text_upper
        or "ЛОГСИС" in text_upper
        or "LOGSIS" in file_name.upper()
        or "ЛОГСИС" in file_name.upper()
        or ("НОМЕР МЕСТА" in text_upper and _LOGSIS_CODE_RE.search(first_page_text))
    ):
        return "Логсис", act_date
    return "Неизвестная ТК", act_date


def _parse_5post(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 4 or not cells[0].isdigit():
                continue
            row_num, customer_bc, our_code, tk_code = cells[0], cells[1], cells[2], cells[3]
            if not tk_code and not our_code:
                continue
            records.append(ShipmentRecord(
                tk="5 Пост",
                source_file=file_name,
                act_date=act_date,
                row_num=row_num,
                tk_code=tk_code,
                our_code=our_code,
                customer_barcode=customer_bc,
                order_date=act_date,
            ))
    return records


def _parse_dalli(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 6 or not cells[0].isdigit():
                continue
            row_date = normalize_date_str(cells[3]) or act_date
            records.append(ShipmentRecord(
                tk="Далли",
                source_file=file_name,
                act_date=act_date,
                row_num=cells[0],
                our_code=cells[1],
                tk_code=cells[2],
                order_date=row_date,
                declared_value=cells[4],
                places=cells[5],
            ))
    return records


def _parse_cdek(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 7 or not cells[0].isdigit():
                continue
            our_code = cells[1].replace("- ", "-")
            records.append(ShipmentRecord(
                tk="СДЭК",
                source_file=file_name,
                act_date=act_date,
                row_num=cells[0],
                our_code=our_code,
                tk_code=cells[2],
                weight=cells[3],
                declared_value=cells[4],
                places=cells[5],
                cod_amount=cells[6],
                order_date=act_date,
            ))
    return records


def _parse_yandex(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 6 or not cells[0].isdigit():
                continue
            records.append(ShipmentRecord(
                tk="Яндекс",
                source_file=file_name,
                act_date=act_date,
                row_num=cells[0],
                our_code=cells[1],
                tk_code=cells[2],
                declared_value=cells[3],
                weight=cells[4],
                places=cells[5],
                order_date=act_date,
            ))
    return records


def _detect_logsis_columns(header_cells: List[str]) -> Dict[str, int]:
    """Определяет индексы колонок в таблице Логсис по заголовкам."""
    mapping: Dict[str, int] = {}
    for idx, raw in enumerate(header_cells):
        h = raw.lower()
        if not h:
            continue
        if "номер места" in h or ("штрих" in h and "мест" in h):
            mapping["place"] = idx
        elif h == "место" or ("кол" in h and "мест" in h):
            mapping.setdefault("places", idx)
        elif "дата" in h:
            mapping.setdefault("date", idx)
        elif "принципал" in h or (("заказ" in h or "им" in h or "клиент" in h) and "мест" not in h and "ценност" not in h):
            mapping.setdefault("our", idx)
        elif "агент" in h or "отправлен" in h or "наклад" in h or "трек" in h:
            mapping.setdefault("agent", idx)
        elif "вес" in h:
            mapping.setdefault("weight", idx)
        elif "ценност" in h or "стоимост" in h:
            mapping.setdefault("value", idx)
        elif "налож" in h or "оплат" in h or "итого" in h:
            mapping.setdefault("cod", idx)
    return mapping


def _parse_logsis(
    tables: List[List[List[str]]],
    all_text: str,
    file_name: str,
    act_date: str,
) -> List[ShipmentRecord]:
    """Парсит акт ТК Логсис по столбцу «Номер места» (LG5834-64296, LG5834-64381-1 / -2)."""
    records: List[ShipmentRecord] = []
    col_map: Dict[str, int] = {}
    seq = 1

    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if not any(cells):
                continue

            joined_lower = " ".join(cells).lower()
            if "номер места" in joined_lower:
                detected = _detect_logsis_columns(cells)
                if detected:
                    col_map = detected
                continue

            place_cell = cells[col_map["place"]] if "place" in col_map and col_map["place"] < len(cells) else ""
            place_codes = _LOGSIS_CODE_RE.findall(place_cell)
            if not place_codes:
                # Если в ячейке "Номер места" пусто — ищем по строке (исключая колонку "Номер агента", если есть)
                agent_idx = col_map.get("agent")
                for idx_c, c in enumerate(cells):
                    if idx_c == agent_idx:
                        continue
                    found = _LOGSIS_CODE_RE.findall(c)
                    if found:
                        place_codes.extend(found)
                if not place_codes and agent_idx is not None and agent_idx < len(cells):
                    place_codes = _LOGSIS_CODE_RE.findall(cells[agent_idx])

            if not place_codes and not (cells[0].isdigit() and place_cell):
                continue

            if not place_codes:
                place_codes = [place_cell]

            row_num = cells[0] if cells[0].isdigit() else str(seq)

            def _get(key: str) -> str:
                i = col_map.get(key)
                if i is not None and i < len(cells):
                    return cells[i]
                return ""

            our_code = _get("our")
            if not our_code:
                for idx_c, val_c in enumerate(cells):
                    if idx_c == 0 and val_c.isdigit():
                        continue
                    if val_c and val_c not in place_codes and ("ALICESTORE" in val_c.upper() or (not _LOGSIS_CODE_RE.search(val_c) and len(val_c) >= 4)):
                        if not normalize_date_str(val_c):
                            our_code = val_c
                            break

            row_date = normalize_date_str(_get("date")) or act_date
            places_cnt = _get("places") or str(len(place_codes))
            weight = _get("weight")
            declared_value = _get("value")
            cod_amount = _get("cod")

            for p_code in place_codes:
                records.append(ShipmentRecord(
                    tk="Логсис",
                    source_file=file_name,
                    act_date=act_date,
                    row_num=row_num,
                    tk_code=p_code.strip(),
                    our_code=our_code,
                    weight=weight,
                    declared_value=declared_value,
                    places=places_cnt,
                    order_date=row_date,
                    cod_amount=cod_amount,
                ))
                seq += 1

    # Запасной разбор по тексту, если pdfplumber не выделил рамки таблицы
    if not records and all_text:
        for line in all_text.splitlines():
            codes = _LOGSIS_CODE_RE.findall(line)
            if not codes:
                continue
            row_date = normalize_date_str(line) or act_date
            m_our = re.search(r"\b(ALICESTORE-[\w-]+)\b", line, re.IGNORECASE)
            our_code = m_our.group(1) if m_our else ""
            # В текстовой строке Логсис идут: # Номер_агента Номер_принципала Номер_места ...
            p_code = codes[-1]
            records.append(ShipmentRecord(
                tk="Логсис",
                source_file=file_name,
                act_date=act_date,
                row_num=str(seq),
                tk_code=p_code.strip(),
                our_code=our_code,
                places="1",
                order_date=row_date,
            ))
            seq += 1

    return records


def parse_pdf_file(file_path: str) -> FileParseResult:
    file_name = os.path.basename(file_path)
    try:
        with pdfplumber.open(file_path) as pdf:
            if not pdf.pages:
                return FileParseResult(file_path, file_name, "Неизвестная ТК", "", error="Пустой PDF")

            first_text = pdf.pages[0].extract_text() or ""
            tk, act_date = _detect_tk_and_date(first_text, file_name)

            all_tables: List[List[List[str]]] = []
            page_texts: List[str] = []
            for page in pdf.pages:
                tables = page.extract_tables() or []
                all_tables.extend(tables)
                page_texts.append(page.extract_text() or "")

            if tk == "5 Пост":
                records = _parse_5post(all_tables, file_name, act_date)
            elif tk == "Далли":
                records = _parse_dalli(all_tables, file_name, act_date)
            elif tk == "СДЭК":
                records = _parse_cdek(all_tables, file_name, act_date)
            elif tk == "Яндекс":
                records = _parse_yandex(all_tables, file_name, act_date)
            elif tk == "Логсис":
                records = _parse_logsis(all_tables, "\n".join(page_texts), file_name, act_date)
            else:
                return FileParseResult(
                    file_path, file_name, tk, act_date,
                    error="Не удалось определить формат ТК (поддерживаются: 5 Пост, Далли, СДЭК, Яндекс, Логсис)",
                )

            unique_codes = len({r.tk_code for r in records if r.tk_code})
            return FileParseResult(
                file_path=file_path,
                file_name=file_name,
                tk=tk,
                act_date=act_date,
                records=records,
                unique_tk_codes=unique_codes,
            )
    except Exception as exc:
        return FileParseResult(file_path, file_name, "Ошибка", "", error=str(exc))
