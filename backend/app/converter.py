from __future__ import annotations

from dataclasses import dataclass
import re
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment

READY_HEADERS = [
    "Поз.",
    "Наименование и техническая характеристика",
    "Тип, марка,обозначение документа, опросного листа",
    "Код изделия",
    "Завод изготовитель",
    "Eд. измерения",
    "Кол-во",
    "Масса 1 ед., кг.",
    "Примечание",
]

READY_KEYS = [
    "poz",
    "name",
    "type",
    "code",
    "manufacturer",
    "unit",
    "qty",
    "mass",
    "note",
]

HEADER_SYNONYMS = {
    "pos": ["позиция", "поз", "номер"],
    "name": ["наименование", "техническая"],
    "type_mark": ["тип", "марка", "обозначение"],
    "code": ["код"],
    "vendor": ["завод", "изготов"],
    "unit": ["ед", "ед.", "едизм", "eд"],
    "qty": ["кол", "кол-во", "количество"],
    "mass": ["масса"],
    "note": ["примеч"],
}

TITLE_BLOCK_KEYWORDS = [
    "разработал",
    "проверил",
    "н.контр",
    "нконтр",
    "гип",
    "стадия",
    "листов",
    "заказчик",
    "подпись",
    "№док",
    "№ док",
    "измен",
]


@dataclass
class ReadyStats:
    sections: int = 0
    items: int = 0
    continuations: int = 0


@dataclass
class RawPreview:
    headers: List[str]
    rows: List[List[str]]
    row_count_total: int
    meta: Dict[str, Any]
    suggested_mapping: Dict[str, Optional[int]]
    pdf_debug: Optional[Dict[str, Any]] = None


def _norm(text: Any) -> str:
    if text is None:
        return ""
    return str(text).strip().lower()


def _norm_header(text: Any) -> str:
    if text is None:
        return ""
    return "".join(ch for ch in str(text).strip().lower() if ch.isalnum())


def _header_like_row(row: List[Any]) -> bool:
    cells = [_norm_header(c) for c in row if c]
    if not cells:
        return False
    hits = 0
    for cell in cells:
        for hints in HEADER_SYNONYMS.values():
            for hint in hints:
                if _norm_header(hint) in cell:
                    hits += 1
                    break
    return hits >= 3


def _suggest_mapping(headers: List[str], sample_rows: List[List[str]]) -> Dict[str, Optional[int]]:
    mapping: Dict[str, Optional[int]] = {
        "poz": None,
        "name": None,
        "type": None,
        "code": None,
        "manufacturer": None,
        "unit": None,
        "qty": None,
        "mass": None,
        "note": None,
    }
    normalized = [_norm_header(h) for h in headers]
    for idx, header in enumerate(normalized):
        if not header:
            continue
        if "поз" in header or "позиция" in header:
            mapping["poz"] = idx
        elif "наимен" in header:
            mapping["name"] = idx
        elif "тип" in header or "марка" in header or "документ" in header:
            mapping["type"] = idx
        elif "код" in header:
            mapping["code"] = idx
        elif "завод" in header or "изготов" in header:
            mapping["manufacturer"] = idx
        elif header.startswith("ед") or "едиз" in header:
            mapping["unit"] = idx
        elif "кол" in header:
            mapping["qty"] = idx
        elif "масса" in header:
            mapping["mass"] = idx
        elif "примеч" in header:
            mapping["note"] = idx

    if mapping["poz"] is None and sample_rows:
        for idx in range(0, min(3, len(sample_rows[0]))):
            if any(_looks_like_pos(_norm(r[idx])) for r in sample_rows if idx < len(r)):
                mapping["poz"] = idx
                break

    if mapping["unit"] is None:
        unit_candidates = {"шт", "м", "кг", "т", "компл", "шт./квт", "шт/квт", "квт"}
        for idx in range(len(headers)):
            if any(_norm(r[idx]) in unit_candidates for r in sample_rows if idx < len(r)):
                mapping["unit"] = idx
                break

    return mapping


def _normalize_mapping(mapping: Dict[str, Any]) -> Dict[str, List[int]]:
    normalized: Dict[str, List[int]] = {}

    def _coerce_cols(value: Any) -> List[int]:
        if isinstance(value, dict):
            value = value.get("cols")
        if isinstance(value, list):
            cols: List[int] = []
            for item in value:
                if isinstance(item, bool):
                    continue
                if isinstance(item, int):
                    cols.append(item)
                elif isinstance(item, float):
                    cols.append(int(item))
                elif isinstance(item, str) and item.strip().lstrip("-").isdigit():
                    cols.append(int(item))
            return cols
        if isinstance(value, bool):
            return []
        if isinstance(value, int):
            return [value]
        if isinstance(value, float):
            return [int(value)]
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return [int(value)]
        return []

    for key in READY_KEYS:
        cols_raw = _coerce_cols(mapping.get(key))
        seen = set()
        ordered: List[int] = []
        for col in cols_raw:
            if col < 0:
                continue
            if col in seen:
                continue
            seen.add(col)
            ordered.append(col)
        normalized[key] = ordered

    return normalized


def _score_table(table: List[List[Any]]) -> float:
    if not table:
        return 0.0
    total_cells = sum(len(row) for row in table if row)
    empty_cells = 0
    header_hits = 0
    for row in table:
        if not row:
            continue
        empty_cells += sum(1 for cell in row if cell is None or str(cell).strip() == "")
        if _header_like_row(row):
            header_hits += 1
    empty_ratio = empty_cells / max(total_cells, 1)
    return (1 - empty_ratio) * 100 + header_hits * 20 + len(table)


def _group_words_to_rows(words: List[Dict[str, Any]], y_tolerance: float = 3.0) -> List[List[Dict[str, Any]]]:
    rows: List[List[Dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: w["top"]):
        placed = False
        for row in rows:
            if abs(row[0]["top"] - word["top"]) <= y_tolerance:
                row.append(word)
                placed = True
                break
        if not placed:
            rows.append([word])
    for row in rows:
        row.sort(key=lambda w: w["x0"])
    return rows


def _build_column_guides_from_header(row_words: List[Dict[str, Any]]) -> List[Tuple[float, float]]:
    guides = []
    for word in row_words:
        guides.append((word["x0"], word["x1"]))
    guides.sort()
    merged: List[Tuple[float, float]] = []
    for start, end in guides:
        if not merged or start - merged[-1][1] > 6:
            merged.append([start, end])  # type: ignore[list-item]
        else:
            merged[-1][1] = max(merged[-1][1], end)  # type: ignore[index]
    return [(float(s), float(e)) for s, e in merged]


def _assign_words_to_columns(row_words: List[Dict[str, Any]], guides: List[Tuple[float, float]]) -> List[str]:
    cols = [""] * max(len(guides), 1)
    for word in row_words:
        x0 = word["x0"]
        idx = 0
        if guides:
            distances = [abs((g[0] + g[1]) / 2 - x0) for g in guides]
            idx = distances.index(min(distances))
        cols[idx] = (cols[idx] + " " + word["text"]).strip()
    return cols


def _auto_realign_row(
    row: List[str],
    mapping: Dict[str, Optional[int]],
    warnings: List[str],
    row_idx: int,
) -> Dict[str, str]:
    def _get(idx: Optional[int]) -> str:
        if idx is None:
            return ""
        if idx < 0 or idx >= len(row):
            return ""
        return str(row[idx]).strip()

    def _valid_unit(text: str) -> bool:
        if not text:
            return False
        if len(text) > 10:
            return False
        return bool(re.fullmatch(r"[A-Za-zА-Яа-я0-9./]+", text))

    def _valid_number(text: str) -> bool:
        return bool(re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", text))

    base = {
        "unit": _get(mapping.get("unit")),
        "qty": _get(mapping.get("qty")),
        "mass": _get(mapping.get("mass")),
    }
    base_score = int(_valid_unit(base["unit"])) + int(_valid_number(base["qty"])) + int(_valid_number(base["mass"]))
    best = base.copy()
    best_score = base_score
    best_shift = 0

    for shift in [-2, -1, 1, 2]:
        shifted = {
            "unit": _get((mapping.get("unit") or 0) + shift if mapping.get("unit") is not None else None),
            "qty": _get((mapping.get("qty") or 0) + shift if mapping.get("qty") is not None else None),
            "mass": _get((mapping.get("mass") or 0) + shift if mapping.get("mass") is not None else None),
        }
        score = int(_valid_unit(shifted["unit"])) + int(_valid_number(shifted["qty"])) + int(_valid_number(shifted["mass"]))
        if score > best_score:
            best_score = score
            best = shifted
            best_shift = shift

    if best_shift != 0:
        warnings.append(f"auto-realign applied: shift {best_shift:+} on row {row_idx + 1}")

    return best


def _parse_number_opt(value: Any, warnings: List[str], context: str, decimal_comma: bool) -> Optional[float]:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text == "":
        return None
    lower_text = text.lower()
    if context == "qty" and "лист" in lower_text:
        return None
    if context == "mass" and "вариант" in lower_text:
        return None
    text = text.replace(" ", " ").replace(" ", " ").replace(" ", "")
    if decimal_comma:
        text = text.replace(",", ".")
    if "," in text and "." in text:
        text = text.replace(",", "")
    if any(sep in text for sep in ["x", "X", "×", "*"]):
        parts = re.split(r"[xX×*]", text)
        nums = []
        for part in parts:
            nums.extend(re.findall(r"[-+]?\d*\.?\d+", part))
        if len(nums) >= 2:
            value_out = 1.0
            for num in nums:
                try:
                    value_out *= float(num)
                except ValueError:
                    warnings.append(f"Failed to parse number: {context}='{value}'")
                    return None
            return value_out
    nums = re.findall(r"[-+]?\d*\.?\d+", text)
    if not nums:
        warnings.append(f"Failed to parse number: {context}='{value}'")
        return None
    try:
        return float(nums[0])
    except ValueError:
        warnings.append(f"Failed to parse number: {context}='{value}'")
        return None


def transform_raw_to_ready(
    raw_rows: List[List[str]],
    mapping: Dict[str, Any],
    *,
    header_rows_to_skip: int = 0,
    decimal_comma: bool = True,
    drop_empty_rows: bool = True,
) -> Tuple[List[List[Any]], ReadyStats, List[str]]:
    warnings: List[str] = []
    stats = ReadyStats()
    rows_ready: List[List[Any]] = []

    mapping_cols = _normalize_mapping(mapping)
    mapping_idx = {key: (cols[0] if cols else None) for key, cols in mapping_cols.items()}

    def _join_cols(row: List[str], cols: List[int]) -> str:
        parts: List[str] = []
        for col in cols:
            if col < 0 or col >= len(row):
                continue
            value = str(row[col]).strip()
            if value:
                parts.append(value)
        return " ".join(parts).strip()

    for idx, row in enumerate(raw_rows):
        if idx < header_rows_to_skip:
            continue
        if _header_like_row(row):
            continue
        if drop_empty_rows and not any(str(cell).strip() for cell in row):
            continue

        realigned = _auto_realign_row(row, mapping_idx, warnings, idx)

        def _get(name: str) -> str:
            cols = mapping_cols.get(name) or []
            if not cols:
                return ""
            return _join_cols(row, cols)

        fields = {
            "pos": _get("poz"),
            "name": _get("name"),
            "type_mark": _get("type"),
            "code": _get("code"),
            "vendor": _get("manufacturer"),
            "unit": realigned.get("unit", _get("unit")),
            "qty_raw": realigned.get("qty", _get("qty")),
            "mass_raw": realigned.get("mass", _get("mass")),
            "note": _get("note"),
        }

        if _is_sheet_label(fields) or _is_sheet_value(fields) or _is_column_index_row(fields) or _is_single_number_row(fields):
            continue

        row_type = _classify_row(fields)
        if row_type == "skip":
            continue
        if row_type == "section":
            rows_ready.append([fields.get("name") or "", "", "", "", "", "", "", "", ""])
            stats.sections += 1
            continue
        if row_type == "continuation":
            rows_ready.append(_continuation_row(fields))
            stats.continuations += 1
            continue

        qty = _parse_number_opt(fields.get("qty_raw"), warnings, "qty", decimal_comma)
        mass = _parse_number_opt(fields.get("mass_raw"), warnings, "mass", decimal_comma)
        rows_ready.append(
            [
                fields.get("pos") or "",
                fields.get("name") or "",
                fields.get("type_mark") or "",
                fields.get("code") or "",
                fields.get("vendor") or "",
                fields.get("unit") or "",
                qty if qty is not None else "",
                mass if mass is not None else "",
                fields.get("note") or "",
            ]
        )
        stats.items += 1

    return rows_ready, stats, warnings


def _extract_raw_from_excel(content: bytes) -> Tuple[RawPreview, List[List[str]]]:
    wb = load_workbook(BytesIO(content), data_only=True)
    sheet = wb.active
    rows: List[List[str]] = []
    for row in sheet.iter_rows(values_only=True):
        rows.append(["" if c is None else str(c).strip() for c in row])
    headers = rows[0] if rows else []
    sample = rows[1:25] if len(rows) > 1 else []
    preview = RawPreview(
        headers=headers or [f"Column {i+1}" for i in range(len(rows[0]) if rows else 0)],
        rows=rows[:50],
        row_count_total=len(rows),
        meta={"detected_header_row_index": 0 if headers else None, "warnings": []},
        suggested_mapping=_suggest_mapping(headers, sample),
    )
    wb.close()
    return preview, rows


def _extract_raw_from_pdf(content: bytes) -> Tuple[RawPreview, List[List[str]]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    warnings: List[str] = []
    best_tables: List[List[Any]] = []
    strategy_used = "none"
    quality_score = 0.0

    table_settings = [
        {
            "vertical_strategy": "lines",
            "horizontal_strategy": "lines",
            "intersection_tolerance": 5,
            "snap_tolerance": 3,
            "join_tolerance": 3,
            "edge_min_length": 20,
        },
        {
            "vertical_strategy": "text",
            "horizontal_strategy": "text",
            "intersection_tolerance": 5,
            "snap_tolerance": 3,
            "join_tolerance": 3,
            "edge_min_length": 20,
        },
    ]

    with pdfplumber.open(BytesIO(content)) as pdf:
        for settings in table_settings:
            tables: List[List[Any]] = []
            for page in pdf.pages:
                page_tables = page.extract_tables(settings) or []
                tables.extend(page_tables)
            score = sum(_score_table(t) for t in tables)
            if score > quality_score:
                quality_score = score
                best_tables = tables
                strategy_used = "table"

        if not best_tables:
            for page in pdf.pages:
                words = page.extract_words(keep_blank_chars=True, use_text_flow=True)
                if not words:
                    continue
                rows_words = _group_words_to_rows(words, y_tolerance=3.0)
                header_row = None
                for row in rows_words:
                    if _header_like_row([w["text"] for w in row]):
                        header_row = row
                        break
                guides = _build_column_guides_from_header(header_row) if header_row else []
                page_rows: List[List[Any]] = []
                for row in rows_words:
                    page_rows.append(_assign_words_to_columns(row, guides))
                best_tables.extend(page_rows)
            if best_tables:
                strategy_used = "words"
            else:
                warnings.append("No table found in PDF")

    rows_raw = []
    for row in best_tables:
        if row is None:
            continue
        rows_raw.append(["" if c is None else str(c).strip() for c in row])

    headers = []
    detected_header_row_index = None
    for idx, row in enumerate(rows_raw[:10]):
        if _header_like_row(row):
            headers = row
            detected_header_row_index = idx
            break
    if not headers and rows_raw:
        headers = [f"Column {i+1}" for i in range(max(len(r) for r in rows_raw))]

    preview = RawPreview(
        headers=headers,
        rows=rows_raw[:50],
        row_count_total=len(rows_raw),
        meta={"pages": None, "detected_header_row_index": detected_header_row_index, "warnings": warnings},
        suggested_mapping=_suggest_mapping(headers, rows_raw[:25]),
        pdf_debug={
            "strategyUsed": strategy_used,
            "qualityScore": quality_score,
        },
    )
    return preview, rows_raw


def extract_raw_excel(content: bytes) -> Tuple[RawPreview, List[List[str]]]:
    return _extract_raw_from_excel(content)


def extract_raw_pdf(content: bytes) -> Tuple[RawPreview, List[List[str]]]:
    return _extract_raw_from_pdf(content)


def get_pdf_pages_meta(content: bytes) -> List[Dict[str, Any]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    pages: List[Dict[str, Any]] = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        for idx, page in enumerate(pdf.pages):
            pages.append({"page_index": idx, "width": float(page.width), "height": float(page.height)})
    return pages


def render_pdf_page_png(content: bytes, page_index: int, resolution: int = 150) -> bytes:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    with pdfplumber.open(BytesIO(content)) as pdf:
        if page_index < 0 or page_index >= len(pdf.pages):
            raise ValueError("page_index out of range")
        page = pdf.pages[page_index]
        image = page.to_image(resolution=resolution).original
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def _clamp_norm(value: Any) -> float:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return 0.0
    if val < 0:
        return 0.0
    if val > 1:
        return 1.0
    return val


def _bbox_norm_to_pdf(page: Any, bbox_norm: List[float]) -> Tuple[float, float, float, float]:
    if len(bbox_norm) != 4:
        raise ValueError("bbox_norm must be [x0,y0,x1,y1]")
    x0, y0, x1, y1 = (_clamp_norm(v) for v in bbox_norm)
    left = min(x0, x1) * page.width
    right = max(x0, x1) * page.width
    top = min(y0, y1) * page.height
    bottom = max(y0, y1) * page.height
    return (left, top, right, bottom)


def _bbox_pdf_to_norm(page: Any, bbox_pdf: Tuple[float, float, float, float]) -> List[float]:
    left, top, right, bottom = bbox_pdf
    if page.width == 0 or page.height == 0:
        return [0.0, 0.0, 0.0, 0.0]
    return [
        left / page.width,
        top / page.height,
        right / page.width,
        bottom / page.height,
    ]


def _auto_detect_table_bbox(page: Any, warnings: List[str]) -> Optional[Tuple[float, float, float, float]]:
    table_settings_primary = {
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }
    table_settings_fallback = {
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }

    candidates: List[Tuple[float, float, Tuple[float, float, float, float]]] = []
    for settings in (table_settings_primary, table_settings_fallback):
        try:
            tables = page.find_tables(settings) or []
        except Exception:
            tables = []
        for table in tables:
            try:
                rows = table.extract() or []
            except Exception:
                rows = []
            if not rows or len(rows) < 3:
                continue
            header_hits = sum(1 for row in rows[:5] if _header_like_row(row))
            score = _score_table(rows) + header_hits * 30
            bbox = table.bbox
            width = max(bbox[2] - bbox[0], 0)
            height = max(bbox[3] - bbox[1], 0)
            area_ratio = (width * height) / max(page.width * page.height, 1)
            if area_ratio < 0.05:
                continue
            candidates.append((score, area_ratio, bbox))

    if candidates:
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return candidates[0][2]

    words = page.extract_words(keep_blank_chars=True, use_text_flow=True) or []
    if not words:
        return None
    rows_words = _group_words_to_rows(words, y_tolerance=3.0)
    header_row = None
    for row in rows_words:
        if _header_like_row([w.get("text", "") for w in row]):
            header_row = row
            break
    if not header_row:
        return None
    header_x0 = min(w["x0"] for w in header_row)
    header_x1 = max(w["x1"] for w in header_row)
    header_top = min(w["top"] for w in header_row)

    footer_top: Optional[float] = None
    for row in rows_words:
        if row[0]["top"] <= header_top:
            continue
        row_text = " ".join(_norm(w.get("text", "")) for w in row)
        if any(kw in row_text for kw in TITLE_BLOCK_KEYWORDS):
            footer_top = row[0]["top"] if footer_top is None else min(footer_top, row[0]["top"])

    candidate_words = [
        w
        for w in words
        if w["top"] >= header_top
        and w["x0"] >= header_x0 - 2
        and w["x1"] <= header_x1 + 2
    ]
    if not candidate_words:
        return None
    bottom = max(w["bottom"] for w in candidate_words)
    if footer_top is not None:
        bottom = min(bottom, footer_top)
    if bottom <= header_top:
        return None
    return (header_x0, header_top, header_x1, bottom)


def suggest_pdf_table_areas(content: bytes) -> Tuple[List[Dict[str, Any]], List[int], List[str]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    areas: List[Dict[str, Any]] = []
    missing_pages: List[int] = []
    warnings: List[str] = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        for idx, page in enumerate(pdf.pages):
            bbox = _auto_detect_table_bbox(page, warnings)
            if not bbox:
                missing_pages.append(idx)
                continue
            bbox_norm = _bbox_pdf_to_norm(page, bbox)
            areas.append({"page_index": idx, "bbox_norm": bbox_norm, "kind": "table"})

    if missing_pages:
        warnings.append(f"auto-detect missing pages: {', '.join(str(p + 1) for p in missing_pages)}")
    return areas, missing_pages, warnings


def _extract_tables_from_area(page: Any, warnings: List[str]) -> Tuple[List[List[Any]], Dict[str, Any]]:
    table_settings_primary = {
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }
    table_settings_fallback = {
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }

    def _words_fallback() -> List[List[Any]]:
        words = page.extract_words(keep_blank_chars=True, use_text_flow=True)
        if not words:
            return []
        rows_words = _group_words_to_rows(words, y_tolerance=3.0)
        header_row = None
        for row in rows_words:
            if _header_like_row([w["text"] for w in row]):
                header_row = row
                break
        guides = _build_column_guides_from_header(header_row) if header_row else []
        rows = []
        for row in rows_words:
            rows.append(_assign_words_to_columns(row, guides))
        return [rows]

    def _empty_ratio(rows: List[List[Any]]) -> float:
        if not rows:
            return 1.0
        total_cells = sum(len(row) for row in rows if row)
        if total_cells == 0:
            return 1.0
        empty_cells = 0
        for row in rows:
            if not row:
                continue
            empty_cells += sum(1 for cell in row if cell is None or str(cell).strip() == "")
        return empty_cells / total_cells

    tables = page.extract_tables(table_settings_primary) or []
    strategy = "table"
    if not tables:
        tables = page.extract_tables(table_settings_fallback) or []

    quality_score = sum(_score_table(t) for t in tables) if tables else 0.0
    if tables and quality_score < 10:
        words_tables = _words_fallback()
        words_score = sum(_score_table(t) for t in words_tables) if words_tables else 0.0
        if words_tables and words_score > quality_score:
            tables = words_tables
            strategy = "words"
            quality_score = words_score
            warnings.append("fallback words-based used")

    if not tables:
        words_tables = _words_fallback()
        if words_tables:
            tables = words_tables
            strategy = "words"
            quality_score = sum(_score_table(t) for t in tables)
            warnings.append("fallback words-based used")
        else:
            warnings.append("No table found in PDF area")

    if tables:
        empty_ratio = _empty_ratio(tables)
        if empty_ratio > 0.7:
            warnings.append(f"low table quality: empty ratio {empty_ratio:.2f}")
        elif quality_score < 10:
            warnings.append(f"low table quality: {quality_score:.1f}")

    return tables, {"strategy": strategy, "qualityScore": quality_score}


def _row_contains_title_keywords(row: List[Any]) -> bool:
    parts = [_norm(cell) for cell in row if cell]
    if not parts:
        return False
    text = " ".join(parts)
    return any(kw in text for kw in TITLE_BLOCK_KEYWORDS)


def _parse_number(value: Any, warnings: List[str], context: str) -> Optional[float]:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text == "":
        return None
    lower_text = text.lower()
    if context == "qty" and "лист" in lower_text:
        return None
    if context == "mass" and "вариант" in text.lower():
        return None
    text = text.replace(" ", " ").replace(" ", " ").replace(" ", "")
    if "," in text and "." in text:
        text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    if any(sep in text for sep in ["x", "X", "×", "*"]):
        parts = re.split(r"[xX×*]", text)
        nums = []
        for part in parts:
            nums.extend(re.findall(r"[-+]?\d*\.?\d+", part))
        if len(nums) >= 2:
            value_out = 1.0
            for num in nums:
                try:
                    value_out *= float(num)
                except ValueError:
                    warnings.append(f"Failed to parse number: {context}='{value}'")
                    return None
            return value_out
    nums = re.findall(r"[-+]?\d*\.?\d+", text)
    if not nums:
        warnings.append(f"Failed to parse number: {context}='{value}'")
        return None
    try:
        return float(nums[0])
    except ValueError:
        warnings.append(f"Failed to parse number: {context}='{value}'")
        return None


def _detect_header_map(row: List[Any]) -> Optional[Dict[str, Optional[int]]]:
    normalized = [_norm_header(c) for c in row]
    if not any(normalized):
        return None
    has_name = any("наименование" in n for n in normalized)
    has_pos = any("позиция" in n or n == "№" or n == "поз" for n in normalized)
    if not has_name:
        return None
    col_map: Dict[str, Optional[int]] = {}
    for idx, cell in enumerate(row):
        h = _norm_header(cell)
        if "масса" in h:
            col_map["mass"] = idx
            continue
        for key, hints in HEADER_SYNONYMS.items():
            if key == "unit" and "масса" in h:
                continue
            norm_hints = [_norm_header(hint) for hint in hints]
            norm_hints = [nh for nh in norm_hints if nh]
            if any(nh in h for nh in norm_hints):
                col_map[key] = idx
    if not has_pos and "pos" not in col_map:
        col_map["pos"] = None
    return col_map


def _looks_like_pos(value: str) -> bool:
    if not value:
        return False
    if len(value) > 12:
        return False
    if re.fullmatch(r"\d+(\.\d+)?", value):
        return True
    return bool(re.fullmatch(r"[A-Za-zА-Яа-я]{1,4}[.\-]?\d+([.\-]\d+)?", value))


def _infer_pos_index(sample_rows: List[List[Any]], col_map: Dict[str, Optional[int]]) -> Optional[int]:
    name_idx = col_map.get("name")
    if name_idx is None or not sample_rows:
        return None
    max_cols = max(len(r) for r in sample_rows)
    best_idx = None
    best_score = 0
    for idx in range(0, min(name_idx, max_cols)):
        score = 0
        for row in sample_rows:
            if idx >= len(row):
                continue
            val = _norm(row[idx])
            if _looks_like_pos(val):
                score += 1
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_score >= 2:
        return best_idx
    return None


def _looks_like_item(fields: Dict[str, Any]) -> bool:
    if fields.get("pos"):
        return True
    if fields.get("name") and (fields.get("unit") or fields.get("qty_raw") or fields.get("code")):
        return True
    return False


def _row_to_fields(row: List[Any], col_map: Dict[str, Optional[int]]) -> Dict[str, Any]:
    def _get(key: str) -> str:
        idx = col_map.get(key)
        if idx is None:
            return ""
        if idx >= len(row):
            return ""
        val = row[idx]
        return "" if val is None else str(val).strip()

    fields = {
        "pos": _get("pos"),
        "name": _get("name"),
        "type_mark": _get("type_mark"),
        "code": _get("code"),
        "vendor": _get("vendor"),
        "unit": _get("unit"),
        "qty_raw": _get("qty"),
        "mass_raw": _get("mass"),
        "note": _get("note"),
    }
    if fields["name"] == "" and fields["pos"] and _looks_like_section(fields["pos"]):
        fields["name"] = fields["pos"]
        fields["pos"] = ""
    if fields["note"] == "" and "вариант" in fields["mass_raw"].lower():
        fields["note"] = fields["mass_raw"]
        fields["mass_raw"] = ""
    return fields


def _looks_like_section(text: str) -> bool:
    if text == "":
        return False
    if len(text) > 140:
        return False
    return not any(ch.isdigit() for ch in text)


def _classify_row(fields: Dict[str, Any]) -> str:
    pos = fields["pos"]
    name = fields["name"]
    unit = fields["unit"]
    qty_raw = fields["qty_raw"]
    type_mark = fields["type_mark"]
    code = fields["code"]
    vendor = fields["vendor"]
    mass_raw = fields["mass_raw"]
    note = fields["note"]

    if not any([pos, name, type_mark, code, vendor, unit, qty_raw, mass_raw, note]):
        return "skip"

    is_section = pos == "" and unit == "" and qty_raw == "" and name != "" and _looks_like_section(name)
    if is_section:
        return "section"

    is_continuation = (
        pos == ""
        and (name != "" or type_mark != "" or note != "")
        and unit == ""
        and qty_raw == ""
        and mass_raw == ""
    )
    if is_continuation:
        return "continuation"

    return "item"


def _is_sheet_label(fields: Dict[str, Any]) -> bool:
    values = {key: _norm(fields.get(key)) for key in fields.keys()}
    non_empty = {k: v for k, v in values.items() if v}
    if len(non_empty) != 1:
        return False
    only_value = next(iter(non_empty.values()))
    return "лист" in only_value


def _is_sheet_value(fields: Dict[str, Any]) -> bool:
    values = {key: _norm(fields.get(key)) for key in fields.keys()}
    non_empty = {k: v for k, v in values.items() if v}
    if len(non_empty) != 1:
        return False
    only_value = next(iter(non_empty.values()))
    return bool(re.fullmatch(r"\d+([.,]\d+)?", only_value))


def _is_column_index_row(fields: Dict[str, Any]) -> bool:
    values = [_norm(fields.get(key)) for key in fields.keys()]
    nums = [v for v in values if v and re.fullmatch(r"\d+", v)]
    if len(nums) < 4:
        return False
    allowed = {str(i) for i in range(1, 10)}
    if any(n not in allowed for n in nums):
        return False
    non_empty = [v for v in values if v]
    return len(non_empty) == len(nums)


def _is_single_number_row(fields: Dict[str, Any]) -> bool:
    values = {key: _norm(fields.get(key)) for key in fields.keys()}
    non_empty = {k: v for k, v in values.items() if v}
    if len(non_empty) != 1:
        return False
    only_value = next(iter(non_empty.values()))
    return bool(re.fullmatch(r"\d+([.,]\d+)?", only_value))


def _fields_to_ready_row(fields: Dict[str, Any], warnings: List[str]) -> List[Any]:
    qty = _parse_number(fields.get("qty_raw"), warnings, "qty")
    mass = _parse_number(fields.get("mass_raw"), warnings, "mass")
    return [
        fields.get("pos") or "",
        fields.get("name") or "",
        fields.get("type_mark") or "",
        fields.get("code") or "",
        fields.get("vendor") or "",
        fields.get("unit") or "",
        qty if qty is not None else "",
        mass if mass is not None else "",
        fields.get("note") or "",
    ]


def _continuation_row(fields: Dict[str, Any]) -> List[Any]:
    return [
        "",
        fields.get("name") or "",
        fields.get("type_mark") or "",
        "",
        "",
        "",
        "",
        "",
        fields.get("note") or "",
    ]


def parse_raw_excel(content: bytes, filename: str) -> Tuple[List[List[Any]], ReadyStats, List[str]]:
    wb = load_workbook(BytesIO(content), data_only=True)
    rows_ready: List[List[Any]] = []
    warnings: List[str] = []
    stats = ReadyStats()

    for sheet in wb.worksheets:
        header_row = None
        col_map = None
        for row_idx in range(1, min(sheet.max_row, 80) + 1):
            row = [sheet.cell(row=row_idx, column=col).value for col in range(1, sheet.max_column + 1)]
            candidate = _detect_header_map(row)
            if candidate:
                header_row = row_idx
                col_map = candidate
                break
        if header_row is None or col_map is None:
            continue
        if col_map.get("pos") is None:
            sample_rows = []
            for row_idx in range(header_row + 1, min(sheet.max_row, header_row + 20) + 1):
                row = [sheet.cell(row=row_idx, column=col).value for col in range(1, sheet.max_column + 1)]
                sample_rows.append(row)
            inferred = _infer_pos_index(sample_rows, col_map)
            if inferred is not None:
                col_map["pos"] = inferred

        skip_sheet_value = False
        for row_idx in range(header_row + 1, sheet.max_row + 1):
            row = [sheet.cell(row=row_idx, column=col).value for col in range(1, sheet.max_column + 1)]
            if _row_contains_title_keywords(row):
                fields_probe = _row_to_fields(row, col_map)
                if not _looks_like_item(fields_probe):
                    continue
            fields = _row_to_fields(row, col_map)
            if _is_sheet_label(fields):
                skip_sheet_value = True
                continue
            if skip_sheet_value and _is_sheet_value(fields):
                skip_sheet_value = False
                continue
            if _is_column_index_row(fields):
                continue
            if _is_single_number_row(fields):
                continue
            skip_sheet_value = False
            row_type = _classify_row(fields)
            if row_type == "skip":
                continue
            if row_type == "section":
                rows_ready.append([fields.get("name") or "", "", "", "", "", "", "", "", ""])
                stats.sections += 1
                continue
            if row_type == "continuation":
                rows_ready.append(_continuation_row(fields))
                stats.continuations += 1
                continue
            rows_ready.append(_fields_to_ready_row(fields, warnings))
            stats.items += 1

    wb.close()
    if not rows_ready:
        warnings.append("No table found in Excel")
    return rows_ready, stats, warnings


def parse_raw_pdf(content: bytes) -> Tuple[List[List[Any]], ReadyStats, List[str]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    rows_ready: List[List[Any]] = []
    warnings: List[str] = []
    stats = ReadyStats()

    table_settings_primary = {
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }
    table_settings_fallback = {
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }

    with pdfplumber.open(BytesIO(content)) as pdf:
        col_map = None
        skip_sheet_value = False
        for page in pdf.pages:
            tables = page.extract_tables(table_settings_primary) or []
            if not tables:
                tables = page.extract_tables(table_settings_fallback) or []
            if not tables:
                single = page.extract_table()
                if single:
                    tables = [single]
            if not tables:
                continue
            for table in tables:
                if not table:
                    continue
                for row in table:
                    if row is None:
                        continue
                    if _row_contains_title_keywords(row):
                        if col_map:
                            fields_probe = _row_to_fields(row, col_map)
                            if not _looks_like_item(fields_probe):
                                continue
                    candidate = _detect_header_map(row)
                    if candidate:
                        col_map = candidate
                        continue
                    if col_map is None:
                        continue
                    if col_map.get("pos") is None:
                        sample_rows: List[List[Any]] = []
                        start_idx = table.index(row) + 1
                        for sample in table[start_idx : start_idx + 20]:
                            if sample is None:
                                continue
                            sample_rows.append(sample)
                        inferred = _infer_pos_index(sample_rows, col_map)
                        if inferred is not None:
                            col_map["pos"] = inferred
                    fields = _row_to_fields(row, col_map)
                    if _is_sheet_label(fields):
                        skip_sheet_value = True
                        continue
                    if skip_sheet_value and _is_sheet_value(fields):
                        skip_sheet_value = False
                        continue
                    if _is_column_index_row(fields):
                        continue
                    if _is_single_number_row(fields):
                        continue
                    skip_sheet_value = False
                    row_type = _classify_row(fields)
                    if row_type == "skip":
                        continue
                    if row_type == "section":
                        rows_ready.append([fields.get("name") or "", "", "", "", "", "", "", "", ""])
                        stats.sections += 1
                        continue
                    if row_type == "continuation":
                        rows_ready.append(_continuation_row(fields))
                        stats.continuations += 1
                        continue
                    rows_ready.append(_fields_to_ready_row(fields, warnings))
                    stats.items += 1

    if not rows_ready:
        warnings.append("No table found in PDF")
    return rows_ready, stats, warnings


def transform_pdf_areas_to_ready(
    content: bytes,
    areas: List[Dict[str, Any]],
    *,
    decimal_comma: bool = True,
    drop_empty_rows: bool = True,
    header_detection: bool = True,
) -> Tuple[List[List[Any]], ReadyStats, List[str]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber не установлен") from exc

    rows_ready: List[List[Any]] = []
    warnings: List[str] = []
    stats = ReadyStats()

    if not areas:
        warnings.append("No areas provided")
        return rows_ready, stats, warnings

    sorted_areas = sorted(
        areas,
        key=lambda a: (int(a.get("page_index", 0)), float(a.get("bbox_norm", [0, 0, 0, 0])[1])),
    )

    with pdfplumber.open(BytesIO(content)) as pdf:
        col_map: Optional[Dict[str, Optional[int]]] = None
        skip_sheet_value = False
        row_counter = 0

        for area in sorted_areas:
            page_index = int(area.get("page_index", 0))
            if page_index < 0 or page_index >= len(pdf.pages):
                warnings.append(f"area page_index out of range: {page_index}")
                continue

            page = pdf.pages[page_index]
            try:
                bbox = _bbox_norm_to_pdf(page, area.get("bbox_norm", []))
            except ValueError:
                warnings.append("invalid bbox_norm")
                continue

            try:
                cropped = page.crop(bbox)
            except Exception:
                warnings.append("failed to crop PDF area")
                continue

            tables, _debug = _extract_tables_from_area(cropped, warnings)
            if not tables:
                continue

            for table in tables:
                if not table:
                    continue
                for idx, row in enumerate(table):
                    if row is None:
                        continue
                    if drop_empty_rows and not any(str(cell).strip() for cell in row):
                        continue

                    if _row_contains_title_keywords(row):
                        if col_map:
                            fields_probe = _row_to_fields(row, col_map)
                            if not _looks_like_item(fields_probe):
                                continue

                    if header_detection:
                        candidate = _detect_header_map(row)
                        if candidate:
                            col_map = candidate
                            continue
                        if _header_like_row(row):
                            continue

                    if col_map is None:
                        continue

                    if col_map.get("pos") is None:
                        sample_rows: List[List[Any]] = []
                        for sample in table[idx + 1 : idx + 21]:
                            if sample is None:
                                continue
                            sample_rows.append(sample)
                        inferred = _infer_pos_index(sample_rows, col_map)
                        if inferred is not None:
                            col_map["pos"] = inferred

                    fields = _row_to_fields(row, col_map)

                    mapping_idx = {
                        "unit": col_map.get("unit"),
                        "qty": col_map.get("qty"),
                        "mass": col_map.get("mass"),
                    }
                    realigned = _auto_realign_row(
                        ["" if c is None else str(c).strip() for c in row],
                        mapping_idx,
                        warnings,
                        row_counter,
                    )
                    if realigned.get("unit"):
                        fields["unit"] = realigned["unit"]
                    if realigned.get("qty"):
                        fields["qty_raw"] = realigned["qty"]
                    if realigned.get("mass"):
                        fields["mass_raw"] = realigned["mass"]

                    if _is_sheet_label(fields):
                        skip_sheet_value = True
                        continue
                    if skip_sheet_value and _is_sheet_value(fields):
                        skip_sheet_value = False
                        continue
                    if _is_column_index_row(fields):
                        continue
                    if _is_single_number_row(fields):
                        continue
                    skip_sheet_value = False

                    row_type = _classify_row(fields)
                    if row_type == "skip":
                        continue
                    if row_type == "section":
                        rows_ready.append([fields.get("name") or "", "", "", "", "", "", "", "", ""])
                        stats.sections += 1
                        continue
                    if row_type == "continuation":
                        rows_ready.append(_continuation_row(fields))
                        stats.continuations += 1
                        continue

                    qty = _parse_number_opt(fields.get("qty_raw"), warnings, "qty", decimal_comma)
                    mass = _parse_number_opt(fields.get("mass_raw"), warnings, "mass", decimal_comma)
                    rows_ready.append(
                        [
                            fields.get("pos") or "",
                            fields.get("name") or "",
                            fields.get("type_mark") or "",
                            fields.get("code") or "",
                            fields.get("vendor") or "",
                            fields.get("unit") or "",
                            qty if qty is not None else "",
                            mass if mass is not None else "",
                            fields.get("note") or "",
                        ]
                    )
                    stats.items += 1
                    row_counter += 1

    if not rows_ready:
        warnings.append("No table found in PDF")
    return rows_ready, stats, warnings


def build_ready_workbook(rows: List[List[Any]]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Лист1"
    ws.append([None])
    ws.append([None] + READY_HEADERS)
    ws.append([None])
    for row in rows:
        ws.append([None] + row)
    wrap = Alignment(wrap_text=True)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for idx in [3, 4, 10]:
            row[idx - 1].alignment = wrap
    return wb
