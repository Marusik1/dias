from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from filelock import FileLock
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from zipfile import BadZipFile
from zlib import error as ZlibError


HEADERS = {
    "Projects": [
        "project_id",
        "project_name",
        "object_name",
        "created_at",
        "source_files_json",
        "emails_json",
        "include_missing_price",
        "created_by_name",
    ],
    "Specs": [
        "spec_id",
        "project_id",
        "spec_name",
        "system_unz",
        "system_name",
        "source_file",
        "stored_path",
        "imported_at",
        "hash",
        "created_by_name",
        "archived_at",
        "archived_by",
    ],
    "Items": [
        "item_id",
        "project_id",
        "spec_id",
        "source_file",
        "source_sheet",
        "source_row_start",
        "source_row_end",
        "section",
        "pos",
        "name",
        "type_mark",
        "code",
        "vendor",
        "manufacturer",
        "article",
        "unit",
        "qty",
        "mass",
        "note",
        "extra_lines",
        "is_section",
        "normalized_key",
        "created_at",
    ],
    "Procurement": [
        "procurement_id",
        "item_id",
        "purchased",
        "price",
        "currency",
        "supplier",
        "comment",
        "updated_at",
    ],
    "SupplyReports": [
        "report_id",
        "project_id",
        "request_type",
        "spec_id",
        "system_unz",
        "system_name",
        "created_at",
        "updated_at",
        "created_by_name",
    ],
    "SupplyReportItems": [
        "report_item_id",
        "report_id",
        "item_key",
        "source_item_id",
        "pos",
        "name",
        "type_mark",
        "code",
        "manufacturer",
        "unit",
        "qty",
        "actual_shipped",
        "note",
        "doc_note",
        "updated_at",
    ],
    "SupplyReportDocs": [
        "doc_id",
        "report_item_id",
        "name",
        "path",
        "uploaded_at",
    ],
    "Approvals": [
        "approval_id",
        "project_id",
        "status",
        "token",
        "submitted_at",
        "decision_at",
        "decision_comment",
    ],
    "Tasks": [
        "task_id",
        "project_id",
        "type",
        "request_id",
        "title",
        "description",
        "assignee",
        "executor_name",
        "author_name",
        "author_phone",
        "due_date",
        "status",
        "created_at",
        "started_at",
        "done_at",
        "completed_by_name",
    ],
    "Assignments": [
        "assignment_id",
        "assigned_by_id",
        "assigned_by_name",
        "assignee_id",
        "assignee_name",
        "due_date",
        "priority",
        "description",
        "attachment_name",
        "attachment_path",
        "status",
        "created_at",
        "completed_at",
        "completed_by_id",
        "completed_by_name",
        "result_note",
        "result_worked_minutes",
        "result_file_name",
        "result_file_path",
    ],
    "ChatMessages": [
        "message_id",
        "project_id",
        "user_id",
        "user_name",
        "user_phone",
        "text",
        "attachments_json",
        "created_at",
        "edited_at",
        "deleted_at",
    ],
    "Notifications": [
        "notification_id",
        "user_id",
        "type",
        "title",
        "message",
        "entity_type",
        "entity_id",
        "data_json",
        "created_at",
        "read_at",
    ],
    "ItemFieldProvenance": [
        "prov_id",
        "item_id",
        "field_name",
        "spec_id",
        "source_file",
        "source_sheet",
        "source_row",
        "source_col_header",
        "raw_value",
    ],
    "Requests": [
        "request_id",
        "unz",
        "created_at",
        "sent_at",
        "type",
        "project_id",
        "spec_ids_json",
        "emails_json",
        "export_path",
        "is_deleted",
        "deleted_at",
        "status",
        "closed_at",
        "author_id",
        "created_by_name",
        "created_by_phone",
        "author_phone_snapshot",
        "assigned_by_name",
        "assigned_by_phone",
        "executor_name",
        "executor_phone",
        "system_unz",
        "system_name",
        "priority",
        "priority_sla_hours",
        "has_not_purchased",
    ],
    "RequestItems": [
        "request_item_id",
        "request_id",
        "source",
        "source_item_id",
        "name",
        "type_mark",
        "code",
        "manufacturer",
        "article",
        "unit",
        "qty_request",
        "note_request",
        "created_at",
        "purchased_qty",
        "state",
        "not_purchased",
        "note_task",
        "updated_at",
    ],
    "Users": [
        "user_id",
        "full_name",
        "username",
        "phone",
        "role",
        "password_hash",
        "is_active",
        "must_change_password",
        "created_at",
        "updated_at",
        "last_seen_at",
    ],
    "ProcurementResponsibles": [
        "responsible_id",
        "full_name",
        "phone",
        "role",
        "is_active",
        "created_at",
        "updated_at",
    ],
    "Sessions": [
        "session_id",
        "token",
        "user_id",
        "expires_at",
        "created_at",
        "revoked_at",
    ],
    "Invites": [
        "invite_id",
        "token",
        "full_name",
        "email",
        "expires_at",
        "multi_use",
        "used_at",
        "created_at",
        "created_by",
    ],
    "Systems": [
        "system_id",
        "unz",
        "name",
        "is_active",
        "created_at",
    ],
    "Logs": [
        "log_id",
        "ts",
        "actor",
        "action",
        "payload_json",
    ],
}


class ExcelDB:
    def __init__(self, db_path: Path, versions_dir: Path) -> None:
        self.db_path = db_path
        self.versions_dir = versions_dir
        self.lock = FileLock(str(db_path) + ".lock")
        self._cache: Dict[str, List[Dict[str, Any]]] | None = None
        self._cache_mtime: float | None = None

    def ensure_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.versions_dir.mkdir(parents=True, exist_ok=True)
        if self.db_path.exists():
            return
        self._create_fresh_db()

    def _create_fresh_db(self) -> None:
        wb = Workbook()
        default = wb.active
        wb.remove(default)
        for sheet, headers in HEADERS.items():
            ws = wb.create_sheet(sheet)
            ws.append(headers)
        wb.save(self.db_path)

    def _restore_corrupt_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.versions_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        if self.db_path.exists():
            corrupt_path = self.db_path.with_name(f"db_corrupt_{ts}.xlsx")
            try:
                self.db_path.replace(corrupt_path)
            except OSError:
                try:
                    shutil.copy2(self.db_path, corrupt_path)
                except OSError:
                    pass
        latest_version = None
        try:
            versions = sorted(
                self.versions_dir.glob("db_*.xlsx"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if versions:
                latest_version = versions[0]
        except OSError:
            latest_version = None
        if latest_version and latest_version.exists():
            shutil.copy2(latest_version, self.db_path)
        else:
            self._create_fresh_db()

    def _safe_load_workbook(self, **kwargs):
        try:
            return load_workbook(self.db_path, **kwargs)
        except (BadZipFile, InvalidFileException, OSError, KeyError, ValueError, ZlibError):
            self._restore_corrupt_db()
            try:
                return load_workbook(self.db_path, **kwargs)
            except (BadZipFile, InvalidFileException, OSError, KeyError, ValueError, ZlibError):
                self._create_fresh_db()
                return load_workbook(self.db_path, **kwargs)

    def migrate_schema(self) -> None:
        self.ensure_db()
        with self.lock:
            wb = self._safe_load_workbook()
            tables = self._read_tables_from_wb(wb)
            need_write = False
            for sheet, headers in HEADERS.items():
                if sheet not in wb.sheetnames:
                    ws = wb.create_sheet(sheet)
                    ws.append(headers)
                    need_write = True
                else:
                    ws = wb[sheet]
                    existing_headers = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []
                    if existing_headers != headers:
                        need_write = True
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
                missing_spec = any(not i.get("spec_id") for i in project_items)
                if missing_spec:
                    legacy_spec = next(
                        (
                            s
                            for s in specs
                            if s.get("project_id") == pid and str(s.get("spec_id") or "").startswith("legacy_")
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
            for spec in specs:
                if "archived_at" not in spec:
                    spec["archived_at"] = ""
                    changed = True
                if "archived_by" not in spec:
                    spec["archived_by"] = ""
                    changed = True
            if need_write or changed:
                log_row = {
                    "log_id": f"log_{datetime.utcnow().timestamp()}",
                    "ts": datetime.utcnow().isoformat(),
                    "actor": "system",
                    "action": "migrate_schema",
                    "payload_json": json.dumps({"schema_version": "specs_v1"}, ensure_ascii=False),
                }
                tables["Specs"] = specs
                tables["Items"] = items
                tables.setdefault("Logs", []).append(log_row)
                self._write_tables_to_wb(wb, tables)
                wb.save(self.db_path)
            wb.close()
        self.invalidate_cache()

    def invalidate_cache(self) -> None:
        self._cache = None
        self._cache_mtime = None

    def _read_tables_from_wb(self, wb) -> Dict[str, List[Dict[str, Any]]]:
        tables: Dict[str, List[Dict[str, Any]]] = {}
        for sheet, headers in HEADERS.items():
            if sheet not in wb.sheetnames:
                tables[sheet] = []
                continue
            ws = wb[sheet]
            existing_headers = [cell.value for cell in ws[1]] if ws.max_row >= 1 else []
            if not existing_headers or not any(existing_headers):
                existing_headers = headers
            rows: List[Dict[str, Any]] = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row is None:
                    continue
                if all(cell is None or str(cell).strip() == "" for cell in row):
                    continue
                raw = {
                    existing_headers[i]: row[i] if i < len(row) else None
                    for i in range(len(existing_headers))
                    if existing_headers[i] is not None
                }
                record = {h: raw.get(h) for h in headers}
                rows.append(record)
            tables[sheet] = rows
        return tables

    def read_all(self) -> Dict[str, List[Dict[str, Any]]]:
        self.ensure_db()
        mtime = self.db_path.stat().st_mtime
        if self._cache is not None and self._cache_mtime == mtime:
            return self._cache
        wb = self._safe_load_workbook(data_only=True, read_only=True)
        tables = self._read_tables_from_wb(wb)
        wb.close()
        self._cache = tables
        self._cache_mtime = mtime
        return tables

    def _write_tables_to_wb(self, wb, tables: Dict[str, List[Dict[str, Any]]]) -> None:
        for sheet, headers in HEADERS.items():
            if sheet not in wb.sheetnames:
                ws = wb.create_sheet(sheet)
            else:
                ws = wb[sheet]
            if ws.max_row > 1:
                ws.delete_rows(2, ws.max_row - 1)
            if ws.max_row == 0:
                ws.append(headers)
            else:
                existing_headers = [cell.value for cell in ws[1]]
                if existing_headers != headers:
                    ws.delete_rows(1, ws.max_row)
                    ws.append(headers)
            for record in tables.get(sheet, []):
                ws.append([record.get(h) for h in headers])

    def with_write(self, action: str, actor: str, payload: Dict[str, Any], fn):
        self.ensure_db()
        with self.lock:
            wb = self._safe_load_workbook()
            tables = self._read_tables_from_wb(wb)
            result = fn(tables)
            log_row = {
                "log_id": f"log_{datetime.utcnow().timestamp()}",
                "ts": datetime.utcnow().isoformat(),
                "actor": actor,
                "action": action,
                "payload_json": json.dumps(payload, ensure_ascii=False),
            }
            tables["Logs"].append(log_row)
            if self.db_path.exists():
                ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                version_path = self.versions_dir / f"db_{ts}.xlsx"
                try:
                    shutil.copy2(self.db_path, version_path)
                except FileNotFoundError:
                    pass
            self._write_tables_to_wb(wb, tables)
            wb.save(self.db_path)
            wb.close()
        self.invalidate_cache()
        return result
