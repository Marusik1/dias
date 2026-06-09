from __future__ import annotations

import re
from typing import Dict, List, Tuple, Optional

from sqlalchemy import Column, Index, MetaData, Table, Text, inspect, text

from .excel_db import HEADERS


def _to_snake(name: str) -> str:
    step1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    step2 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", step1)
    return step2.lower()


TABLE_NAME_MAP: Dict[str, str] = {sheet: _to_snake(sheet) for sheet in HEADERS.keys()}


INDEX_COLUMNS: Dict[str, List[str]] = {
    "projects": ["project_id", "project_name"],
    "specs": ["spec_id", "project_id", "system_unz"],
    "items": ["item_id", "project_id", "spec_id", "normalized_key"],
    "procurement": ["procurement_id", "item_id"],
    "supply_reports": ["report_id", "project_id", "request_type", "spec_id", "system_unz"],
    "supply_report_items": ["report_item_id", "report_id", "item_key", "source_item_id"],
    "supply_report_docs": ["doc_id", "report_item_id"],
    "approvals": ["approval_id", "project_id", "status"],
    "tasks": ["task_id", "request_id", "project_id", "status", "executor_name"],
    "assignments": ["assignment_id", "assignee_id", "assigned_by_id", "status"],
    "chat_messages": ["message_id", "project_id", "user_id"],
    "notifications": ["notification_id", "user_id", "type", "read_at"],
    "item_field_provenance": ["prov_id", "item_id", "spec_id"],
    "requests": ["request_id", "project_id", "unz", "type", "system_unz", "created_at"],
    "request_items": ["request_item_id", "request_id", "source_item_id"],
    "users": ["user_id", "username", "role"],
    "procurement_responsibles": ["responsible_id", "full_name", "role"],
    "sessions": ["session_id", "user_id", "token"],
    "invites": ["invite_id", "token", "used_at"],
    "systems": ["system_id", "unz", "name"],
    "logs": ["log_id", "ts", "actor", "action"],
}


def build_metadata(extra_headers: Optional[Dict[str, List[str]]] = None) -> Tuple[MetaData, Dict[str, Table]]:
    metadata = MetaData()
    tables: Dict[str, Table] = {}
    merged_headers: Dict[str, List[str]] = dict(HEADERS)
    if extra_headers:
        for sheet, headers in extra_headers.items():
            if sheet not in merged_headers:
                merged_headers[sheet] = headers
    for sheet, headers in merged_headers.items():
        table_name = TABLE_NAME_MAP.get(sheet) or _to_snake(sheet)
        columns = [Column(col, Text, nullable=True) for col in headers]
        table = Table(table_name, metadata, *columns)
        tables[sheet] = table
        for col_name in INDEX_COLUMNS.get(table_name, []):
            if col_name in table.c:
                Index(f"idx_{table_name}_{col_name}", table.c[col_name])
    return metadata, tables


def ensure_schema(engine) -> None:
    metadata, _ = build_metadata()
    metadata.create_all(engine)
    inspector = inspect(engine)
    for table in metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        existing_cols = {col["name"] for col in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing_cols:
                continue
            ddl = text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" TEXT')
            with engine.begin() as conn:
                conn.execute(ddl)
