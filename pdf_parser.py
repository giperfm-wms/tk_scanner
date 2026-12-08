import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import pdfplumber


@dataclass
class ShipmentRecord:
    tk: str
    source_file: str
    act_date: str
    row_num: str
    tk_code: str          # Внутренний номер ТК (ШК Исполнителя / № отправления / № заказа агента)
    our_code: str         # Наш внутренний номер (ALICESTORE-... / № заказа заказчика)
    customer_barcode: str = ""  # ШК Заказчика (если отличается от tk_code, напр. в 5 Пост)
    weight: str = ""
    declared_value: str = ""
    places: str = ""
    order_date: str = ""
    cod_amount: str = ""  # Налож. платеж


@dataclass
class FileParseResult:
    file_path: str
    file_name: str
    tk: str
    act_date: str
    records: List[ShipmentRecord] = field(default_factory=list)
    unique_tk_codes: int = 0
    error: Optional[str] = None


def _clean(val: Optional[str]) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def _detect_tk_and_date(first_page_text: str, file_name: str) -> Tuple[str, str]:
    text_upper = first_page_text.upper()
    act_date = ""
    date_match = re.search(r"(\d{2}\.\d{2}\.\d{4})", first_page_text)
    if date_match:
        act_date = date_match.group(1)

    if "5 ПОСТ" in text_upper or "5ПОСТ" in text_upper or "5 ПОСТ" in file_name.upper():
        return "5 Пост", act_date
    if "ДАЛЛИ" in text_upper or "ДАЛЛИ" in file_name.upper():
        return "Далли", act_date
    if "ЯНДЕКС" in text_upper or "YANDEX" in text_upper or "ЯНДЕКС" in file_name.upper():
        return "Яндекс", act_date
    if "СДЭК" in text_upper or "CDEK" in text_upper or "№ ЗАКАЗА ИМ" in text_upper or "СДЭК" in file_name.upper():
        return "СДЭК", act_date
    return "Неизвестная ТК", act_date


def _parse_5post(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 4:
                continue
            if not cells[0].isdigit():
                continue
            row_num = cells[0]
            customer_bc = cells[1]
            our_code = cells[2]
            tk_code = cells[3]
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
            ))
    return records


def _parse_dalli(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 6:
                continue
            if not cells[0].isdigit():
                continue
            records.append(ShipmentRecord(
                tk="Далли",
                source_file=file_name,
                act_date=act_date,
                row_num=cells[0],
                our_code=cells[1],
                tk_code=cells[2],
                order_date=cells[3],
                declared_value=cells[4],
                places=cells[5],
            ))
    return records


def _parse_cdek(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 7:
                continue
            if not cells[0].isdigit():
                continue
            # В СДЭК "ALICESTORE-\n169324" после _clean может стать "ALICESTORE- 169324"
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
            ))
    return records


def _parse_yandex(tables: List[List[List[str]]], file_name: str, act_date: str) -> List[ShipmentRecord]:
    records: List[ShipmentRecord] = []
    for table in tables:
        for row in table:
            cells = [_clean(c) for c in row]
            if len(cells) < 6:
                continue
            if not cells[0].isdigit():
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
            ))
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
            for page in pdf.pages:
                tables = page.extract_tables() or []
                all_tables.extend(tables)

            if tk == "5 Пост":
                records = _parse_5post(all_tables, file_name, act_date)
            elif tk == "Далли":
                records = _parse_dalli(all_tables, file_name, act_date)
            elif tk == "СДЭК":
                records = _parse_cdek(all_tables, file_name, act_date)
            elif tk == "Яндекс":
                records = _parse_yandex(all_tables, file_name, act_date)
            else:
                return FileParseResult(
                    file_path, file_name, tk, act_date,
                    error="Не удалось определить формат ТК (поддерживаются: 5 Пост, Далли, СДЭК, Яндекс)"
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
