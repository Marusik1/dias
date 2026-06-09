from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


SUPPORTED_EXCEL_SUFFIXES = {".xlsx", ".xlsm", ".xltx", ".xltm"}
SUPPORTED_PDF_SUFFIXES = {".pdf"}
SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}


@dataclass
class XlsxPreview:
    rows: List[List[Any]]
    sheet_name: str
    sheet_names: List[str]
    row_count_total: int


@dataclass
class PdfPage:
    page_index: int
    width: float
    height: float


def normalize_table(rows: Iterable[Iterable[Any]]) -> List[List[Any]]:
    normalized = [["" if cell is None else cell for cell in row] for row in rows]
    width = max((len(row) for row in normalized), default=0)
    return [row + [""] * (width - len(row)) for row in normalized]


def clean_recognized_rows(rows: List[List[Any]]) -> List[List[Any]]:
    table = normalize_table(rows)
    table = [row for row in table if any(str(cell).strip() for cell in row)]
    if not table:
        return []

    keep_cols = [
        idx
        for idx in range(max((len(row) for row in table), default=0))
        if any(idx < len(row) and str(row[idx]).strip() for row in table)
    ]
    compact = [[row[idx] if idx < len(row) else "" for idx in keep_cols] for row in table]

    cleaned: List[List[Any]] = []
    header_key = tuple(str(cell).strip().lower() for cell in compact[0]) if compact else None
    for idx, row in enumerate(compact):
        key = tuple(str(cell).strip().lower() for cell in row)
        if idx > 0 and header_key and key == header_key:
            continue
        cleaned.append(row)
    return cleaned


def clean_pdf_table_rows(rows: List[List[Any]]) -> List[List[Any]]:
    table = normalize_table(rows)
    return [row for row in table if any(str(cell).strip() for cell in row)]


def _table_score(rows: List[List[Any]]) -> float:
    table = clean_recognized_rows(rows)
    if not table:
        return 0.0
    non_empty = sum(1 for row in table for cell in row if str(cell).strip())
    width = max((len(row) for row in table), default=0)
    header_text = " ".join(str(cell).lower() for cell in table[0])
    header_hits = sum(
        1
        for token in ["pos", "name", "qty", "поз", "наимен", "кол", "ед"]
        if token in header_text
    )
    return non_empty + len(table) * 2 + width * 1.5 + header_hits * 8


def choose_best_table(candidates: List[Tuple[str, List[List[Any]]]]) -> Dict[str, Any]:
    best = {"strategy": "none", "rows": [], "score": 0.0}
    for strategy, rows in candidates:
        cleaned = clean_recognized_rows(rows)
        score = _table_score(cleaned)
        if score > best["score"]:
            best = {"strategy": strategy, "rows": cleaned, "score": score}
    return best


def choose_pdf_extraction_rows(candidates: List[Tuple[str, List[List[Any]]]]) -> Dict[str, Any]:
    for strategy, rows in candidates:
        cleaned = clean_pdf_table_rows(rows)
        if cleaned:
            return {"strategy": strategy, "rows": cleaned, "score": _table_score(cleaned)}
    return {"strategy": "none", "rows": [], "score": 0.0}


def select_rows(rows: List[List[Any]], selected_indices: List[int]) -> List[List[Any]]:
    return [rows[idx] for idx in selected_indices if 0 <= idx < len(rows)]


def build_selected_workbook(rows: List[List[Any]]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Selected"

    table = normalize_table(rows)
    for row in table:
        ws.append(["" if cell is None else cell for cell in row])

    if table:
        header_fill = PatternFill("solid", fgColor="EAF2FF")
        header_font = Font(bold=True)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font

    wrap = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = wrap

    for col_idx in range(1, ws.max_column + 1):
        values = [ws.cell(row=row_idx, column=col_idx).value for row_idx in range(1, ws.max_row + 1)]
        width = max((len(str(value)) for value in values if value is not None), default=8)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(width + 2, 10), 48)

    ws.freeze_panes = "A2"
    return wb


def _worksheet_rows_with_merged_values(sheet: Any) -> List[List[Any]]:
    merged_values: Dict[Tuple[int, int], Any] = {}
    for merged_range in sheet.merged_cells.ranges:
        value = sheet.cell(merged_range.min_row, merged_range.min_col).value
        for row_idx in range(merged_range.min_row, merged_range.max_row + 1):
            for col_idx in range(merged_range.min_col, merged_range.max_col + 1):
                merged_values[(row_idx, col_idx)] = value

    rows = []
    for row_idx in range(1, sheet.max_row + 1):
        row = []
        for col_idx in range(1, sheet.max_column + 1):
            value = sheet.cell(row_idx, col_idx).value
            if value is None and (row_idx, col_idx) in merged_values:
                value = merged_values[(row_idx, col_idx)]
            row.append("" if value is None else value)
        rows.append(row)
    return normalize_table(rows)


def _worksheet_score(sheet: Any) -> float:
    return _table_score(_worksheet_rows_with_merged_values(sheet))


def read_xlsx_preview(content: bytes, sheet_name: Optional[str] = None, limit: int = 200) -> XlsxPreview:
    wb = load_workbook(BytesIO(content), data_only=True)
    try:
        if sheet_name and sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
        else:
            sheet = max(wb.worksheets, key=lambda candidate: _worksheet_score(candidate))
        all_rows = clean_recognized_rows(_worksheet_rows_with_merged_values(sheet))
        return XlsxPreview(
            rows=all_rows[:limit],
            sheet_name=sheet.title,
            sheet_names=list(wb.sheetnames),
            row_count_total=len(all_rows),
        )
    finally:
        wb.close()


def get_pdf_pages(content: bytes) -> List[PdfPage]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber is not installed") from exc

    pages = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        for idx, page in enumerate(pdf.pages):
            pages.append(PdfPage(page_index=idx, width=float(page.width), height=float(page.height)))
    return pages


def render_pdf_page_png(content: bytes, page_index: int, resolution: int = 150) -> bytes:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber is not installed") from exc

    with pdfplumber.open(BytesIO(content)) as pdf:
        if page_index < 0 or page_index >= len(pdf.pages):
            raise ValueError("page_index out of range")
        image = pdf.pages[page_index].to_image(resolution=resolution).original
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def bbox_norm_to_pdf(page: Any, bbox_norm: List[float], padding: float = 0.01) -> Tuple[float, float, float, float]:
    if len(bbox_norm) != 4:
        raise ValueError("bbox_norm must contain four numbers")
    x0, y0, x1, y1 = [float(value) for value in bbox_norm]
    x0 = min(max(x0 - padding, 0.0), 1.0)
    y0 = min(max(y0 - padding, 0.0), 1.0)
    x1 = min(max(x1 + padding, 0.0), 1.0)
    y1 = min(max(y1 + padding, 0.0), 1.0)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("selected area is empty")
    return (
        round(x0 * page.width, 6),
        round(y0 * page.height, 6),
        round(x1 * page.width, 6),
        round(y1 * page.height, 6),
    )


def _clean_pdf_table(table: List[List[Any]]) -> List[List[Any]]:
    rows = []
    for row in table:
        if row is None:
            continue
        cleaned = ["" if cell is None else str(cell).strip() for cell in row]
        if any(cleaned):
            rows.append(cleaned)
    return clean_pdf_table_rows(rows)


def _extract_words_as_rows(page: Any) -> List[List[Any]]:
    words = page.extract_words(keep_blank_chars=True, use_text_flow=True) or []
    grouped: List[List[Dict[str, Any]]] = []
    for word in sorted(words, key=lambda item: item["top"]):
        target = None
        for row in grouped:
            if abs(row[0]["top"] - word["top"]) <= 3:
                target = row
                break
        if target is None:
            grouped.append([word])
        else:
            target.append(word)

    rows = []
    for row in grouped:
        row.sort(key=lambda item: item["x0"])
        cells: List[str] = []
        current = ""
        prev_x1 = None
        for word in row:
            gap = 0 if prev_x1 is None else float(word["x0"]) - float(prev_x1)
            if prev_x1 is not None and gap > 14 and current:
                cells.append(current.strip())
                current = str(word["text"])
            else:
                current = (current + " " + str(word["text"])).strip()
            prev_x1 = word["x1"]
        if current:
            cells.append(current.strip())
        rows.append(cells)
    return rows


def extract_pdf_selected_tables(content: bytes, areas: List[Dict[str, Any]]) -> List[List[Any]]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("pdfplumber is not installed") from exc

    rows: List[List[Any]] = []
    table_settings = {
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "intersection_tolerance": 5,
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "min_words_vertical": 1,
        "min_words_horizontal": 1,
    }
    fallback_settings = {
        **table_settings,
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
    }

    with pdfplumber.open(BytesIO(content)) as pdf:
        sorted_areas = sorted(
            areas,
            key=lambda item: (int(item.get("page_index", 0)), item.get("bbox_norm", [0, 0, 0, 0])[1]),
        )
        for area in sorted_areas:
            page_index = int(area.get("page_index", 0))
            if page_index < 0 or page_index >= len(pdf.pages):
                raise ValueError(f"page_index out of range: {page_index}")
            page = pdf.pages[page_index]
            cropped = page.crop(bbox_norm_to_pdf(page, list(area.get("bbox_norm", []))))

            candidates: List[Tuple[str, List[List[Any]]]] = []
            for strategy_name, settings in [("lines", table_settings), ("text", fallback_settings)]:
                strategy_rows: List[List[Any]] = []
                for table in cropped.extract_tables(settings) or []:
                    strategy_rows.extend(_clean_pdf_table(table))
                candidates.append((strategy_name, strategy_rows))

            single_table = cropped.extract_table()
            candidates.append(("single", _clean_pdf_table(single_table) if single_table else []))
            candidates.append(("words", _extract_words_as_rows(cropped)))

            best = choose_pdf_extraction_rows(candidates)
            rows.extend(best["rows"])

    return clean_pdf_table_rows(rows)


def looks_like_supported_suffix(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in SUPPORTED_EXCEL_SUFFIXES | SUPPORTED_PDF_SUFFIXES | SUPPORTED_IMAGE_SUFFIXES:
        return suffix
    raise ValueError("Supported files: PDF, XLSX/XLSM, PNG/JPG images")


def summarize_rows(rows: List[List[Any]]) -> Dict[str, Any]:
    non_empty_rows = [row for row in rows if any(str(cell).strip() for cell in row)]
    return {
        "rows": len(non_empty_rows),
        "columns": max((len(row) for row in rows), default=0),
        "empty": len(non_empty_rows) == 0,
    }


def detect_column_roles(row: List[Any]) -> List[str]:
    roles = []
    for idx, value in enumerate(row, start=1):
        text = re.sub(r"\s+", " ", str(value or "").strip().lower())
        if "pos" in text or "поз" in text or text in {"№", "n"}:
            roles.append("position")
        elif "name" in text or "наимен" in text:
            roles.append("name")
        elif "code" in text or "код" in text or "артик" in text:
            roles.append("article/code")
        elif "qty" in text or "quantity" in text or "кол" in text:
            roles.append("quantity")
        elif text.startswith("unit") or text.startswith("ед") or "ед. изм" in text:
            roles.append("unit")
        elif "price" in text or "цен" in text:
            roles.append("price")
        elif "sum" in text or "сум" in text:
            roles.append("total")
        elif "note" in text or "прим" in text:
            roles.append("note")
        else:
            roles.append(f"column {idx}")
    return roles
