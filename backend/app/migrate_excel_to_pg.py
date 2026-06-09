from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from .config import settings
from .excel_db import ExcelDB
from .pg_schema import build_metadata
from .excel_db import HEADERS


def _chunked(rows: List[Dict[str, Any]], size: int = 1000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def _get_engine() -> Engine:
    url = os.getenv("DATABASE_URL") or settings.database_url
    if not url:
        raise SystemExit("DATABASE_URL is not set")
    return create_engine(url)


def migrate() -> Dict[str, int]:
    excel_db_path = Path(os.getenv("EXCEL_DB_PATH") or settings.db_path)
    excel_versions_dir = Path(os.getenv("EXCEL_VERSIONS_DIR") or settings.versions_dir)
    excel_db = ExcelDB(excel_db_path, excel_versions_dir)
    tables_data = excel_db.read_all()
    extra_headers: Dict[str, List[str]] = {}
    for sheet_name, rows in tables_data.items():
        if sheet_name in HEADERS:
            continue
        if not rows:
            extra_headers[sheet_name] = []
            continue
        # union of keys to keep all columns for unknown sheets
        cols: List[str] = []
        seen = set()
        for row in rows:
            for key in row.keys():
                if key in seen:
                    continue
                seen.add(key)
                cols.append(key)
        extra_headers[sheet_name] = cols

    engine = _get_engine()
    metadata, tables = build_metadata(extra_headers)
    metadata.create_all(engine)

    with engine.begin() as conn:
        for sheet_name, rows in tables_data.items():
            table = tables.get(sheet_name)
            if table is None:
                continue
            # wipe table before insert
            conn.execute(table.delete())
            if not rows:
                continue
            # align row keys with columns
            valid_cols = set(table.c.keys())
            normalized_rows = [
                {k: "" if v is None else str(v) for k, v in row.items() if k in valid_cols}
                for row in rows
            ]
            for chunk in _chunked(normalized_rows, 1000):
                conn.execute(table.insert(), chunk)

    counts = {sheet: len(rows) for sheet, rows in tables_data.items()}
    return counts
