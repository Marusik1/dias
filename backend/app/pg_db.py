from __future__ import annotations

import json
from datetime import datetime
from threading import Lock
from typing import Any, Dict, List

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine

from .excel_db import HEADERS
from .pg_schema import build_metadata, ensure_schema


def _chunked(rows: List[Dict[str, Any]], size: int = 1000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


class PostgresDB:
    def __init__(self, database_url: str) -> None:
        self.engine: Engine = create_engine(database_url, pool_pre_ping=True)
        self.metadata, self.tables = build_metadata()
        self.lock = Lock()
        self._cache: Dict[str, List[Dict[str, Any]]] | None = None

    def ensure_db(self) -> None:
        ensure_schema(self.engine)

    def migrate_schema(self) -> None:
        self.ensure_db()
        with self.lock:
            tables = self._read_all_uncached()
            specs = tables.get("Specs", [])
            items = tables.get("Items", [])
            projects = tables.get("Projects", [])
            changed = False
            for project in projects:
                pid = project.get("project_id")
                if not pid:
                    continue
                project_items = [i for i in items if i.get("project_id") == pid]
                if not project_items:
                    continue
                if any(not i.get("spec_id") for i in project_items):
                    legacy_spec = next(
                        (
                            s
                            for s in specs
                            if s.get("project_id") == pid
                            and str(s.get("spec_id") or "").startswith("legacy_")
                        ),
                        None,
                    )
                    if legacy_spec is None:
                        legacy_spec = {
                            "spec_id": f"legacy_{pid}",
                            "project_id": pid,
                            "spec_name": "Legacy import",
                            "source_file": "",
                            "stored_path": "",
                            "imported_at": datetime.utcnow().isoformat(),
                            "hash": "",
                        }
                        specs.append(legacy_spec)
                        changed = True
                    for item in project_items:
                        if not item.get("spec_id"):
                            item["spec_id"] = legacy_spec["spec_id"]
                            changed = True
            if changed:
                log_row = {
                    "log_id": f"log_{datetime.utcnow().timestamp()}",
                    "ts": datetime.utcnow().isoformat(),
                    "actor": "system",
                    "action": "migrate_schema",
                    "payload_json": json.dumps({"schema_version": "pg_v1"}, ensure_ascii=False),
                }
                tables["Specs"] = specs
                tables["Items"] = items
                tables.setdefault("Logs", []).append(log_row)
                self._write_tables(tables)
                self._cache = tables

    def invalidate_cache(self) -> None:
        self._cache = None

    def _read_all_uncached(self) -> Dict[str, List[Dict[str, Any]]]:
        tables_out: Dict[str, List[Dict[str, Any]]] = {}
        with self.engine.connect() as conn:
            for sheet, table in self.tables.items():
                rows = conn.execute(select(table)).mappings().all()
                headers = HEADERS[sheet]
                tables_out[sheet] = [{h: row.get(h) for h in headers} for row in rows]
        return tables_out

    def read_all(self) -> Dict[str, List[Dict[str, Any]]]:
        self.ensure_db()
        if self._cache is not None:
            return self._cache
        tables = self._read_all_uncached()
        self._cache = tables
        return tables

    def _write_tables(self, tables: Dict[str, List[Dict[str, Any]]]) -> None:
        with self.engine.begin() as conn:
            for sheet, table in self.tables.items():
                conn.execute(table.delete())
                rows = tables.get(sheet, [])
                if not rows:
                    continue
                valid_cols = set(table.c.keys())
                normalized_rows = []
                for row in rows:
                    normalized = {col: "" for col in valid_cols}
                    for key, value in row.items():
                        if key in valid_cols:
                            normalized[key] = "" if value is None else str(value)
                    normalized_rows.append(normalized)
                for chunk in _chunked(normalized_rows, 1000):
                    conn.execute(table.insert(), chunk)

    def with_write(self, action: str, actor: str, payload: Dict[str, Any], fn):
        self.ensure_db()
        with self.lock:
            tables = self._read_all_uncached()
            result = fn(tables)
            log_row = {
                "log_id": f"log_{datetime.utcnow().timestamp()}",
                "ts": datetime.utcnow().isoformat(),
                "actor": actor,
                "action": action,
                "payload_json": json.dumps(payload, ensure_ascii=False),
            }
            tables.setdefault("Logs", []).append(log_row)
            self._write_tables(tables)
            self._cache = tables
        return result
