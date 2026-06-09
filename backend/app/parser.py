from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Dict, List, Tuple

from openpyxl import load_workbook


HEADER_HINTS = {
    "pos": ["Позиция", "№"],
    "name": ["Наименование", "Техническая"],
    "type_mark": ["Тип/марка", "Тип", "Марка"],
    "code": ["Код"],
    "vendor": ["Завод-изготовитель", "Завод изготовитель", "Завод-изготов", "Завод изготов"],
    "manufacturer": ["Производитель", "Изготовитель"],
    "article": ["Артикул", "Артик."],
    "unit": ["Ед. изм.", "Ед. изм", "Единиц"],
    "qty": ["Кол-во", "Количество", "Кол."],
    "mass": ["Масса"],
    "note": ["Примечание", "Прим", "Ссылка на характеристику"],
}


@dataclass
class ParseStats:
    items: int = 0
    sections: int = 0
    continuations: int = 0
    item_without_pos: int = 0


def _norm(text: Any) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).strip().lower())


def _norm_header(text: Any) -> str:
    if text is None:
        return ""
    cleaned = re.sub(r"[\s\./]+", "", str(text).strip().lower())
    return cleaned


def _find_header_row(sheet) -> Tuple[int, Dict[str, int], Dict[str, str]] | None:
    for row_idx in range(1, min(sheet.max_row, 50) + 1):
        row_values = [sheet.cell(row=row_idx, column=col).value for col in range(1, sheet.max_column + 1)]
        normalized = [_norm_header(v) for v in row_values]
        if not any(normalized):
            continue
        has_pos = any("позиция" in h or "№" in str(row_values[idx]).strip() for idx, h in enumerate(normalized))
        has_name = any("наименование" in h for h in normalized)
        if has_pos and has_name:
            col_map: Dict[str, int] = {}
            header_labels: Dict[str, str] = {}
            for col_idx, cell_val in enumerate(row_values, start=1):
                h = _norm_header(cell_val)
                for key, hints in HEADER_HINTS.items():
                    if any(_norm_header(hint) in h for hint in hints):
                        col_map[key] = col_idx
                        header_labels[key] = str(cell_val).strip() if cell_val is not None else ""
            # If all headers collapsed into one merged cell, skip and keep searching.
            if len(set(col_map.values())) >= 3:
                return row_idx, col_map, header_labels
    return None


def _cell(sheet, row: int, col: int | None) -> str:
    if col is None:
        return ""
    val = sheet.cell(row=row, column=col).value
    if val is None:
        return ""
    text = str(val)
    text = text.replace("\u00a0", " ").replace("\u202f", " ").replace("\u2007", " ")
    return text.strip()


def _row_has_yellow_fill(sheet, row: int, cols: List[int]) -> bool:
    yellow_rgbs = {
        "FFFFFF00",
        "FFFF00",
        "FFFFCC00",
        "FFFFEB9C",
        "FFFFF2CC",
        "FFFFEDBA",
    }
    for col in cols:
        if not col:
            continue
        cell = sheet.cell(row=row, column=col)
        fill = cell.fill
        if fill is None or fill.patternType is None:
            continue
        fg = fill.fgColor
        if fg is None:
            continue
        rgb = fg.rgb
        if rgb:
            rgb_value = str(rgb).upper()
            if rgb_value in yellow_rgbs:
                return True
    return False


def _parse_qty(val: str) -> float | None:
    if val == "" or val is None:
        return None
    if isinstance(val, (int, float)):
        value = float(val)
        return int(value) if value.is_integer() else value
    text = str(val).strip()
    if text == "":
        return None
    text = text.replace(" ", " ").replace(" ", " ").replace(" ", "")
    if "," in text and "." in text:
        text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    # multiplication like 2x3 or 2*3
    if any(sep in text for sep in ["x", "X", "\u00d7", "*"]):
        parts = re.split(r"[xX\u00d7*]", text)
        nums = []
        for part in parts:
            nums.extend(re.findall(r"[-+]?\d*\.?\d+", part))
        if len(nums) >= 2:
            value = 1.0
            for num in nums:
                try:
                    value *= float(num)
                except ValueError:
                    return None
            return value
    nums = re.findall(r"[-+]?\d*\.?\d+", text)
    if not nums:
        return None
    try:
        value = float(nums[0])
        return int(value) if value.is_integer() else value
    except ValueError:
        return None


def _looks_like_section(name: str) -> bool:
    if name == "":
        return False
    if len(name) > 120:
        return False
    return not any(ch.isdigit() for ch in name)


def _looks_like_explicit_section_title(name: str) -> bool:
    lowered = name.strip().lower()
    return bool(re.match(r"^(раздел|секция|глава|часть)\b", lowered))


def _is_section_row(
    pos: str,
    name: str,
    type_mark: str,
    code: str,
    vendor: str,
    manufacturer: str,
    article: str,
    unit: str,
    qty_raw: str,
    mass: str,
    note: str,
) -> bool:
    if type_mark or code or vendor or manufacturer or article or unit or qty_raw or mass or note:
        return False
    if name == "" and pos == "":
        return False
    candidate = name or pos
    lowered = candidate.lower()
    if _looks_like_explicit_section_title(candidate):
        return True
    if _looks_like_section(candidate):
        return True
    if re.match(r"^\d+[.)]", candidate.strip()):
        return True
    if "пом." in lowered:
        return True
    return False


def parse_spec(content: bytes, filename: str) -> Tuple[List[Dict[str, Any]], ParseStats]:
    wb = load_workbook(BytesIO(content), data_only=True)
    all_items: List[Dict[str, Any]] = []
    stats = ParseStats()
    for sheet in wb.worksheets:
        header = _find_header_row(sheet)
        if header is None:
            continue
        header_row, col_map, header_labels = header
        current_section = ""
        prev_item = None
        for row_idx in range(header_row + 1, sheet.max_row + 1):
            pos = _cell(sheet, row_idx, col_map.get("pos"))
            name = _cell(sheet, row_idx, col_map.get("name"))
            type_mark = _cell(sheet, row_idx, col_map.get("type_mark"))
            code = _cell(sheet, row_idx, col_map.get("code"))
            vendor = _cell(sheet, row_idx, col_map.get("vendor"))
            manufacturer = _cell(sheet, row_idx, col_map.get("manufacturer"))
            article = _cell(sheet, row_idx, col_map.get("article"))
            unit = _cell(sheet, row_idx, col_map.get("unit"))
            qty_raw = _cell(sheet, row_idx, col_map.get("qty"))
            mass = _cell(sheet, row_idx, col_map.get("mass"))
            note = _cell(sheet, row_idx, col_map.get("note"))

            if not any([pos, name, type_mark, code, vendor, manufacturer, article, unit, qty_raw, mass, note]):
                continue

            qty = _parse_qty(qty_raw)
            is_yellow = _row_has_yellow_fill(sheet, row_idx, list(col_map.values()))
            is_continuation = (
                pos == ""
                and name != ""
                and not _looks_like_explicit_section_title(name)
                and unit == ""
                and qty_raw == ""
                and vendor == ""
                and type_mark == ""
                and code == ""
                and mass == ""
                and manufacturer == ""
                and article == ""
            )
            if is_continuation and prev_item is not None:
                extra = prev_item.get("extra_lines") or ""
                extra = extra + ("\n" if extra else "") + name
                prev_item["extra_lines"] = extra
                prev_item["source_row_end"] = row_idx
                stats.continuations += 1
                continue

            is_section = _is_section_row(
                pos,
                name,
                type_mark,
                code,
                vendor,
                manufacturer,
                article,
                unit,
                qty_raw,
                mass,
                note,
            )
            if is_yellow and not any([qty_raw, unit, vendor, type_mark, code, manufacturer, article, mass, note]):
                is_section = True
            if is_section:
                if not name and not pos:
                    continue
                current_section = name or pos
                stats.sections += 1
                prev_item = None
                continue

            if is_continuation and prev_item is None:
                current_section = name
                stats.sections += 1
                continue

            has_item_signs = any([unit, qty_raw, vendor, type_mark, code, manufacturer, article])
            is_item_without_pos = pos == "" and has_item_signs
            if is_item_without_pos:
                stats.item_without_pos += 1

            if pos == "" and not has_item_signs and name == "":
                continue

            item = {
                "source_file": filename,
                "source_sheet": sheet.title,
                "source_row_start": row_idx,
                "source_row_end": row_idx,
                "section": current_section,
                "pos": pos or "",
                "name": name,
                "type_mark": type_mark,
                "code": code,
                "vendor": vendor,
                "manufacturer": manufacturer,
                "article": article,
                "unit": unit,
                "qty": qty,
                "mass": mass,
                "note": note,
                "extra_lines": "",
                "is_section": False,
                "field_headers": {
                    "name": header_labels.get("name", ""),
                    "manufacturer": header_labels.get("manufacturer", ""),
                    "article": header_labels.get("article", ""),
                },
            }
            all_items.append(item)
            stats.items += 1
            prev_item = item
    wb.close()
    return all_items, stats

def normalized_key(name: str, type_mark: str, vendor: str, unit: str) -> str:
    combined = f"{name} {type_mark} {vendor} {unit}"
    return re.sub(r"\s+", " ", combined.strip().lower())


def parse_ready_rows(rows: List[List[Any]], filename: str) -> Tuple[List[Dict[str, Any]], ParseStats]:
    all_items: List[Dict[str, Any]] = []
    stats = ParseStats()
    current_section = ""
    prev_item = None
    for idx, row in enumerate(rows, start=1):
        if not row:
            continue
        pos = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
        name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
        type_mark = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""
        code = str(row[3]).strip() if len(row) > 3 and row[3] is not None else ""
        vendor = str(row[4]).strip() if len(row) > 4 and row[4] is not None else ""
        unit = str(row[5]).strip() if len(row) > 5 and row[5] is not None else ""
        qty_raw = str(row[6]).strip() if len(row) > 6 and row[6] is not None else ""
        mass = str(row[7]).strip() if len(row) > 7 and row[7] is not None else ""
        note = str(row[8]).strip() if len(row) > 8 and row[8] is not None else ""

        if not any([pos, name, type_mark, code, vendor, unit, qty_raw, mass, note]):
            continue

        is_section = _is_section_row(
            pos,
            name,
            type_mark,
            code,
            vendor,
            "",
            "",
            unit,
            qty_raw,
            mass,
            note,
        )
        if is_section:
            current_section = name or pos
            stats.sections += 1
            all_items.append(
                {
                    "source_file": filename,
                    "source_sheet": "PDF",
                    "source_row_start": idx,
                    "source_row_end": idx,
                    "section": current_section,
                    "pos": "",
                    "name": current_section,
                    "type_mark": "",
                    "code": "",
                    "vendor": "",
                    "manufacturer": "",
                    "article": "",
                    "unit": "",
                    "qty": None,
                    "mass": "",
                    "note": "",
                    "extra_lines": "",
                    "is_section": True,
                    "field_headers": {
                        "name": "Наименование",
                        "manufacturer": "",
                        "article": "",
                    },
                }
            )
            stats.items += 1
            prev_item = None
            continue

        is_continuation = (
            pos == ""
            and (name != "" or type_mark != "" or note != "")
            and unit == ""
            and qty_raw == ""
            and mass == ""
            and code == ""
            and vendor == ""
        )
        if is_continuation and prev_item is not None:
            extra = prev_item.get("extra_lines") or ""
            extra = extra + ("\n" if extra else "") + " ".join([v for v in [name, type_mark, note] if v])
            prev_item["extra_lines"] = extra
            prev_item["source_row_end"] = idx
            stats.continuations += 1
            continue
        if is_continuation and prev_item is None:
            current_section = name or pos
            stats.sections += 1
            continue

        def _is_number(value: str) -> bool:
            if value is None:
                return False
            text = str(value).strip().replace(",", ".")
            return bool(re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text))

        # Heuristic: if unit looks numeric and mass empty or same numeric, shift numeric to mass.
        if unit and _is_number(unit):
            if not mass or mass == unit:
                mass = unit
                unit = ""

        qty = _parse_qty(qty_raw)
        has_item_signs = any([unit, qty_raw, vendor, type_mark, code])
        is_item_without_pos = pos == "" and has_item_signs
        if is_item_without_pos:
            stats.item_without_pos += 1

        item = {
            "source_file": filename,
            "source_sheet": "PDF",
            "source_row_start": idx,
            "source_row_end": idx,
            "section": current_section,
            "pos": pos or "",
            "name": name,
            "type_mark": type_mark,
            "code": code,
            "vendor": vendor,
            "manufacturer": "",
            "article": "",
            "unit": unit,
            "qty": qty,
            "mass": mass,
            "note": note,
            "extra_lines": "",
            "is_section": False,
            "field_headers": {
                "name": "Наименование",
                "manufacturer": "",
                "article": "",
            },
        }
        all_items.append(item)
        stats.items += 1
        prev_item = item
    return all_items, stats
