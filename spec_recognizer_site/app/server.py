from __future__ import annotations

from io import BytesIO
import json
import os
from pathlib import Path
from time import perf_counter
from typing import Any, Dict, List
from urllib.parse import quote
import uuid

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from .recognition import (
    SUPPORTED_EXCEL_SUFFIXES,
    SUPPORTED_IMAGE_SUFFIXES,
    SUPPORTED_PDF_SUFFIXES,
    build_selected_workbook,
    detect_column_roles,
    extract_pdf_selected_tables,
    get_pdf_pages,
    looks_like_supported_suffix,
    read_xlsx_preview,
    render_pdf_page_png,
    select_rows,
    summarize_rows,
)


BASE_DIR = Path(__file__).resolve().parents[1]
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = Path(os.getenv("DATA_DIR") or ("/data" if Path("/data").exists() else BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

STORE: Dict[str, Dict[str, Any]] = {}

app = FastAPI(title="Specification Recognizer")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _record_or_404(file_id: str) -> Dict[str, Any]:
    record = STORE.get(file_id)
    if not record:
        raise HTTPException(status_code=404, detail="file_id not found")
    return record


def _cache_key(payload: Dict[str, Any]) -> str:
    return json.dumps(
        {
            "areas": payload.get("areas") or [],
            "selected_rows": payload.get("selected_rows"),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _payload_rows(payload: Dict[str, Any], record: Dict[str, Any]) -> tuple[List[List[Any]], Dict[str, Any]]:
    if isinstance(payload.get("rows"), list):
        return payload["rows"], {"cache_hit": True, "source": "confirmed"}

    kind = record["kind"]
    if kind == "xlsx":
        rows = record.get("rows") or []
        selected_rows = payload.get("selected_rows")
        if selected_rows is None:
            selected_rows = list(range(len(rows)))
        selected = select_rows(rows, [int(idx) for idx in selected_rows])
        return selected, {"cache_hit": True, "source": "xlsx"}

    if kind == "pdf":
        areas = payload.get("areas") or []
        if areas:
            key = _cache_key(payload)
            cache = record.setdefault("result_cache", {})
            if key in cache:
                return cache[key], {"cache_hit": True, "source": "pdf"}
            rows = extract_pdf_selected_tables(Path(record["path"]).read_bytes(), areas)
            cache[key] = rows
            record["last_rows"] = rows
            return rows, {"cache_hit": False, "source": "pdf"}
        rows = record.get("last_rows") or []
        if rows:
            return rows, {"cache_hit": True, "source": "pdf"}
        raise HTTPException(status_code=400, detail="Select a specification area first")

    raise HTTPException(status_code=400, detail="Image OCR is not connected yet")


def store_upload(filename: str, content: bytes) -> Dict[str, Any]:
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")

    try:
        suffix = looks_like_supported_suffix(filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if suffix in SUPPORTED_IMAGE_SUFFIXES:
        raise HTTPException(status_code=400, detail="Images require OCR; current version supports PDF and XLSX")

    file_id = str(uuid.uuid4())
    target = UPLOAD_DIR / f"{file_id}{suffix}"
    target.write_bytes(content)
    base = {"file_id": file_id, "filename": filename, "suffix": suffix, "path": str(target)}

    if suffix in SUPPORTED_PDF_SUFFIXES:
        pages = get_pdf_pages(content)
        record = {**base, "kind": "pdf"}
        STORE[file_id] = record
        return {
            "file_id": file_id,
            "kind": "pdf",
            "filename": filename,
            "pages": [
                {
                    "page_index": page.page_index,
                    "width": page.width,
                    "height": page.height,
                    "image_url": f"/api/file/{file_id}/page/{page.page_index}.png",
                }
                for page in pages
            ],
        }

    if suffix in SUPPORTED_EXCEL_SUFFIXES:
        preview = read_xlsx_preview(content, limit=5000)
        record = {
            **base,
            "kind": "xlsx",
            "rows": preview.rows,
            "sheet_name": preview.sheet_name,
            "sheet_names": preview.sheet_names,
        }
        STORE[file_id] = record
        return {
            "file_id": file_id,
            "kind": "xlsx",
            "filename": filename,
            "sheet_name": preview.sheet_name,
            "sheet_names": preview.sheet_names,
            "rows": preview.rows[:200],
            "row_count_total": preview.row_count_total,
        }

    raise HTTPException(status_code=400, detail="Unsupported file type")


def recognize_selection(payload: Dict[str, Any]) -> Dict[str, Any]:
    started = perf_counter()
    file_id = str(payload.get("file_id") or "")
    record = _record_or_404(file_id)
    rows, meta = _payload_rows(payload, record)
    summary = summarize_rows(rows)
    return {
        "file_id": file_id,
        "filename": record["filename"],
        "kind": record["kind"],
        "rows": rows,
        "summary": summary,
        "column_roles": detect_column_roles(rows[0]) if rows else [],
        "warnings": ["Selected area has no recognized rows"] if summary["empty"] else [],
        "meta": {**meta, "elapsed_ms": round((perf_counter() - started) * 1000, 2)},
    }


def export_selection(payload: Dict[str, Any]) -> Dict[str, Any]:
    file_id = str(payload.get("file_id") or "")
    record = _record_or_404(file_id)
    rows, _meta = _payload_rows(payload, record)
    workbook = build_selected_workbook(rows)
    buffer = BytesIO()
    workbook.save(buffer)
    stem = Path(record["filename"]).stem or "specification"
    return {
        "filename": f"{stem}_selected.xlsx",
        "content": buffer.getvalue(),
    }


def _download_headers(filename: str) -> Dict[str, str]:
    encoded = quote(filename, safe="")
    return {"Content-Disposition": f'attachment; filename="selected.xlsx"; filename*=UTF-8\'\'{encoded}'}


@app.get("/")
def index() -> Response:
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse("<h1>Specification Recognizer</h1>")


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)) -> Dict[str, Any]:
    return store_upload(file.filename or "upload", await file.read())


@app.get("/api/file/{file_id}/page/{page_index}.png")
def pdf_page(file_id: str, page_index: int) -> Response:
    record = _record_or_404(file_id)
    if record["kind"] != "pdf":
        raise HTTPException(status_code=400, detail="Not a PDF file")
    try:
        png = render_pdf_page_png(Path(record["path"]).read_bytes(), page_index)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")


@app.post("/api/recognize")
def recognize(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    return recognize_selection(payload)


@app.post("/api/export")
def export(payload: Dict[str, Any] = Body(...)) -> Response:
    exported = export_selection(payload)
    return Response(
        content=exported["content"],
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=_download_headers(exported["filename"]),
    )
