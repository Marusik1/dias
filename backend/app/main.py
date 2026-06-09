from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
import zipfile
import random
import string
import mimetypes
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from copy import copy
from pydantic import BaseModel
from copy import copy
import tempfile
from typing import Any, Dict, List, Optional, Tuple

import smtplib
from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from .auth_excel import (
    create_session,
    get_current_user,
    get_optional_user,
    hash_password,
    revoke_session,
    verify_password,
)
from .config import parse_cors_origins, settings
from .core.file_security import ensure_allowed_suffix, validate_upload_size
from .core.rate_limit import FixedWindowRateLimiter
from .converter import (
    READY_HEADERS,
    build_ready_workbook,
    extract_raw_excel,
    extract_raw_pdf,
    get_pdf_pages_meta,
    render_pdf_page_png,
    suggest_pdf_table_areas,
    transform_pdf_areas_to_ready,
    transform_raw_to_ready,
)
from .diff import diff_items, filter_changes
from .excel_db import ExcelDB
from .pg_db import PostgresDB
from .reference_import_service import sync_reference_data
from .request_template_b64 import load_request_template_wb
from .migrate_excel_to_pg import migrate
from .parser import normalized_key, parse_ready_rows, parse_spec


class KpPreviewRequest(BaseModel):
    spec_id: str
    mode: str
    system_name: Optional[str] = None
    address: Optional[str] = None


class KpExportRequest(BaseModel):
    spec_id: str
    mode: str
    rows: List[Dict[str, Any]]
    persist: Optional[bool] = False
    system_name: Optional[str] = None
    address: Optional[str] = None


class RequestSendItem(BaseModel):
    source: str
    source_item_id: Optional[str] = None
    name: Optional[str] = None
    type_mark: Optional[str] = None
    code: Optional[str] = None
    manufacturer: Optional[str] = None
    article: Optional[str] = None
    unit: Optional[str] = None
    qty_request: Any
    note_request: Optional[str] = None


class RequestSendPayload(BaseModel):
    type: str
    project_id: Optional[str] = None
    spec_ids: Optional[List[str]] = None
    items: List[RequestSendItem]
    author_id: Optional[str] = None
    created_by_name: Optional[str] = None
    created_by_phone: Optional[str] = None
    assigned_by_name: Optional[str] = None
    executor_name: Optional[str] = None
    system_unz: Optional[str] = None
    priority: Optional[str] = None
    priority_sla_hours: Optional[int] = None
    emails: Optional[str] = None


class LoginPayload(BaseModel):
    username: str
    password: str


class ChangePasswordPayload(BaseModel):
    old_password: str
    new_password: str


class UpdateProfilePayload(BaseModel):
    full_name: Optional[str] = None
    username: Optional[str] = None
    phone: Optional[str] = None


class InviteCreatePayload(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    ttl_days: Optional[int] = None
    multi_use: Optional[bool] = None


class InviteCompletePayload(BaseModel):
    token: str
    username: str
    password: str
    full_name: Optional[str] = None


class AdminUserPayload(BaseModel):
    full_name: str
    username: str
    password: Optional[str] = None
    role: Optional[str] = None


class AdminUserDeletePayload(BaseModel):
    full_name: str


class TaskPurchasePayload(BaseModel):
    request_item_id: str
    action: str
    purchased_qty: Optional[float] = None


class TaskUpdateItemPayload(BaseModel):
    request_item_id: str
    purchased: bool = False
    not_purchased: bool = False
    purchased_qty: Optional[float] = None
    note: Optional[str] = None


class TaskUpdatePayload(BaseModel):
    items: List[TaskUpdateItemPayload]


class TaskAssignPayload(BaseModel):
    executor_name: str


class ConverterApplyPayload(BaseModel):
    file_id: str
    mapping: Dict[str, Any]
    header_rows_to_skip: Optional[int] = 0
    decimal_comma: Optional[bool] = True
    drop_empty_rows: Optional[bool] = True


class ConverterArea(BaseModel):
    page_index: int
    bbox_norm: List[float]
    kind: Optional[str] = "table"


class ConverterAreasPayload(BaseModel):
    file_id: str
    areas: List[ConverterArea]
    decimal_comma: Optional[bool] = True
    drop_empty_rows: Optional[bool] = True
    header_detection: Optional[bool] = True


class ConverterExportPayload(BaseModel):
    file_id: str
    mapping: Optional[Dict[str, Any]] = None
    areas: Optional[List[ConverterArea]] = None
    header_rows_to_skip: Optional[int] = 0
    decimal_comma: Optional[bool] = True
    drop_empty_rows: Optional[bool] = True
    header_detection: Optional[bool] = True


class SupplyReportItemPayload(BaseModel):
    item_key: str
    source_item_id: Optional[str] = None
    pos: Optional[str] = None
    name: Optional[str] = None
    type_mark: Optional[str] = None
    code: Optional[str] = None
    manufacturer: Optional[str] = None
    unit: Optional[str] = None
    qty: Optional[Any] = None
    actual_shipped: Optional[Any] = None
    note: Optional[str] = None
    doc_note: Optional[str] = None


class SupplyReportSavePayload(BaseModel):
    project_id: str
    request_type: str
    spec_id: Optional[str] = None
    system_unz: Optional[str] = None
    system_name: Optional[str] = None
    items: List[SupplyReportItemPayload]


app = FastAPI(title="Specs Procurement Approval")
login_rate_limiter = FixedWindowRateLimiter(
    settings.login_rate_limit_attempts,
    settings.login_rate_limit_window_seconds,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


def _is_postgres_url(url: str) -> bool:
    return url.startswith("postgresql://") or url.startswith("postgres://")


db = PostgresDB(settings.database_url) if _is_postgres_url(settings.database_url) else ExcelDB(
    settings.db_path, settings.versions_dir
)


def _mask_db_url(raw: str) -> str:
    if "://" not in raw or "@" not in raw:
        return raw
    scheme, rest = raw.split("://", 1)
    creds, host = rest.split("@", 1)
    if ":" in creds:
        user, _ = creds.split(":", 1)
        creds = f"{user}:***"
    else:
        creds = "***"
    return f"{scheme}://{creds}@{host}"


print(f"DB backend: {'postgres' if _is_postgres_url(settings.database_url) else 'excel'}; url={_mask_db_url(settings.database_url)}")
converter_cache: Dict[str, Dict[str, Any]] = {}

EXECUTORS = [
    "\u0420\u044b\u0431\u0430\u043b\u043a\u043e \u041f\u043e\u043b\u0438\u043d\u0430",
    "\u0413\u0430\u043b\u043e\u0447\u043a\u0438\u043d\u0430 \u041c\u0430\u0440\u0438\u044f",
    "\u0420\u043e\u0433\u0430\u0442\u0435\u043d\u044c \u0412\u0430\u0434\u0438\u043c",
]
PROCUREMENT_RESPONSIBLES = [
    {
        "full_name": "\u041d\u0438\u0437\u043e\u0432\u0446\u0435\u0432 \u041c\u0438\u0445\u0430\u0438\u043b \u041d\u0438\u043a\u043e\u043b\u0430\u0435\u0432\u0438\u0447",
        "phone": "89851980033",
        "role": "author",
    },
    {
        "full_name": "\u0414\u0436\u0438\u0448\u043a\u0430\u0440\u0438\u0430\u043d\u0438 \u041b\u0430\u0448\u0430 \u0421\u0438\u043c\u043e\u043d\u043e\u0432\u0438\u0447",
        "phone": "89175298831",
        "role": "author",
    },
    {
        "full_name": "\u041c\u043e\u043b\u043e\u0447\u043d\u043e\u0432 \u0410\u043d\u0442\u043e\u043d \u0410\u043b\u0435\u043a\u0441\u0430\u043d\u0434\u0440\u043e\u0432\u0438\u0447",
        "phone": "89267772827",
        "role": "author",
    },
    {
        "full_name": "\u0413\u0440\u0438\u0431\u0430\u043d\u043e\u0432 \u041a\u0438\u0440\u0438\u043b\u043b \u0421\u0435\u0440\u0433\u0435\u0435\u0432\u0438\u0447",
        "phone": "89199944464",
        "role": "author",
    },
    {
        "full_name": "\u0415\u0440\u0435\u043c\u0438\u043d \u0414\u0435\u043d\u0438\u0441 \u042e\u0440\u044c\u0435\u0432\u0438\u0447",
        "phone": "89296175112",
        "role": "author",
    },
    {
        "full_name": "\u0423\u0441\u0430\u043d\u043e\u0432 \u041f\u0430\u0432\u0435\u043b \u041d\u0438\u043a\u043e\u043b\u0430\u0435\u0432\u0438\u0447",
        "phone": "89684443358",
        "role": "author",
    },
    {
        "full_name": "\u0422\u043e\u043b\u043a\u043e\u0432 \u0412\u0438\u043a\u0442\u043e\u0440 \u0410\u043b\u0435\u043a\u0441\u0430\u043d\u0434\u0440\u043e\u0432\u0438\u0447",
        "phone": "",
        "role": "author",
    },
]

DEFAULT_USER_PASSWORD = settings.default_user_password
INVITES_ENABLED = False

PRIORITY_SLA = {
    "\u041a\u0440\u0438\u0442\u0438\u0447\u043d\u044b\u0439": 24,
    "\u0412\u044b\u0441\u043e\u043a\u0438\u0439": 48,
    "\u0421\u0440\u0435\u0434\u043d\u0438\u0439": 72,
    "\u041d\u0438\u0437\u043a\u0438\u0439": 96,
}

ROLE_PROCUREMENT_AUTHOR = "procurement_author"
ROLE_TASK_EXECUTOR = "task_executor"
ROLE_TECH = ROLE_PROCUREMENT_AUTHOR
ROLE_LEAD = "\u0420\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c"
ROLE_ALIASES = {
    "procurement_author": ROLE_PROCUREMENT_AUTHOR,
    "task_executor": ROLE_TASK_EXECUTOR,
    "\u0442\u0435\u0445 \u043e\u0442\u0434\u0435\u043b": ROLE_TECH,
    "\u0442\u0435\u0445\u043e\u0442\u0434\u0435\u043b": ROLE_TECH,
    "\u0442\u0435\u0445": ROLE_TECH,
    "\u0442\u0435\u0445\u043d\u0438\u0447\u0435\u0441\u043a\u0438\u0439": ROLE_TECH,
    "\u0442\u0435\u0445\u043d\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u0441\u043f\u0435\u0446\u0438\u0430\u043b\u0438\u0441\u0442": ROLE_TECH,
    "\u0441\u043f\u0435\u0446\u0438\u0430\u043b\u0438\u0441\u0442": ROLE_TECH,
    "\u0430\u0432\u0442\u043e\u0440 \u0437\u0430\u044f\u0432\u043a\u0438": ROLE_PROCUREMENT_AUTHOR,
    "author": ROLE_PROCUREMENT_AUTHOR,
    "\u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c": ROLE_TASK_EXECUTOR,
    "executor": ROLE_TASK_EXECUTOR,
    "\u0440\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c": ROLE_LEAD,
    "\u0440\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u0438": ROLE_LEAD,
    "\u043b\u0438\u0434\u0435\u0440": ROLE_LEAD,
}

TASK_STATUS_UNASSIGNED = "Unassigned"
TASK_STATUS_IN_PROGRESS = "InProgress"
TASK_STATUS_DONE = "Done"
ASSIGNMENT_STATUS_OPEN = "Open"
ASSIGNMENT_STATUS_DONE = "Done"
NOTIFY_ASSIGNMENT_NEW = "assignment_new"
NOTIFY_ASSIGNMENT_DONE = "assignment_done"
NOTIFY_ASSIGNMENT_OVERDUE = "assignment_overdue"


@app.on_event("startup")
def startup() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    settings.templates_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    (settings.uploads_dir / "converter").mkdir(parents=True, exist_ok=True)
    (settings.uploads_dir / "assignments").mkdir(parents=True, exist_ok=True)
    (settings.uploads_dir / "chat").mkdir(parents=True, exist_ok=True)
    (settings.uploads_dir / "supply_reports").mkdir(parents=True, exist_ok=True)
    settings.trash_dir.mkdir(parents=True, exist_ok=True)
    _ensure_requests_dirs()
    db.ensure_db()
    db.migrate_schema()
    _ensure_reference_data()
    _ensure_admin_user()
    ensure_default_users()
    ensure_procurement_responsibles()
    ensure_tasks_schema()
    ensure_assignments_schema()
    ensure_notifications_schema()
    ensure_chat_schema()
    ensure_kp_template()


def _ensure_admin_user() -> None:
    tables = db.read_all()
    users = tables.get("Users", [])
    existing_admin = next(
        (u for u in users if str(u.get("username") or "").strip().lower() == "admin"),
        None,
    )
    if existing_admin is not None:
        # keep admin password in sync with env to avoid lockouts after migration
        def _write(tables: Dict[str, Any]) -> None:
            for row in tables.get("Users", []):
                if str(row.get("username") or "").strip().lower() == "admin":
                    row["password_hash"] = hash_password(settings.admin_password)
                    row["is_active"] = True
                    row["must_change_password"] = False
                    row["updated_at"] = datetime.utcnow().isoformat()
                    break

        db.with_write("ensure_admin_user", "system", {"username": "admin"}, _write)
        return

    now = datetime.utcnow().isoformat()
    admin_user = {
        "user_id": uuid.uuid4().hex,
        "full_name": "Admin",
        "username": "admin",
        "password_hash": hash_password(settings.admin_password),
        "is_active": True,
        "must_change_password": False,
        "created_at": now,
        "updated_at": now,
        "last_seen_at": "",
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Users"].append(admin_user)

    db.with_write("ensure_admin_user", "system", {"username": "admin"}, _write)


def ensure_default_users() -> None:
    tables = db.read_all()
    users = tables.get("Users", [])
    now = datetime.utcnow().isoformat()
    default_users = [
        {
            "full_name": "\u041d\u0438\u0437\u043e\u0432\u0446\u0435\u0432 \u041c\u0438\u0445\u0430\u0438\u043b \u041d\u0438\u043a\u043e\u043b\u0430\u0435\u0432\u0438\u0447",
            "username": "nizovtsev",
            "phone": "89851980033",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u0414\u0436\u0438\u0448\u043a\u0430\u0440\u0438\u0430\u043d\u0438 \u041b\u0430\u0448\u0430 \u0421\u0438\u043c\u043e\u043d\u043e\u0432\u0438\u0447",
            "username": "dzhishkariani",
            "phone": "89175298831",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u041c\u043e\u043b\u043e\u0447\u043d\u043e\u0432 \u0410\u043d\u0442\u043e\u043d \u0410\u043b\u0435\u043a\u0441\u0430\u043d\u0434\u0440\u043e\u0432\u0438\u0447",
            "username": "molochnov",
            "phone": "89267772827",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u0413\u0440\u0438\u0431\u0430\u043d\u043e\u0432 \u041a\u0438\u0440\u0438\u043b\u043b \u0421\u0435\u0440\u0433\u0435\u0435\u0432\u0438\u0447",
            "username": "gribanov",
            "phone": "89199944464",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u0415\u0440\u0435\u043c\u0438\u043d \u0414\u0435\u043d\u0438\u0441 \u042e\u0440\u044c\u0435\u0432\u0438\u0447",
            "username": "eremin",
            "phone": "89296175112",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u0423\u0441\u0430\u043d\u043e\u0432 \u041f\u0430\u0432\u0435\u043b \u041d\u0438\u043a\u043e\u043b\u0430\u0435\u0432\u0438\u0447",
            "username": "usanov",
            "phone": "89684443358",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {
            "full_name": "\u0422\u043e\u043b\u043a\u043e\u0432 \u0412\u0438\u043a\u0442\u043e\u0440 \u0410\u043b\u0435\u043a\u0441\u0430\u043d\u0434\u0440\u043e\u0432\u0438\u0447",
            "username": "tolkov",
            "phone": "",
            "role": ROLE_PROCUREMENT_AUTHOR,
        },
        {"full_name": EXECUTORS[0], "username": "polina", "phone": "79873630141", "role": ROLE_TASK_EXECUTOR},
        {"full_name": EXECUTORS[1], "username": "masha", "phone": "79167299710", "role": ROLE_TASK_EXECUTOR},
        {"full_name": EXECUTORS[2], "username": "vadim", "phone": "89063142003", "role": ROLE_TASK_EXECUTOR},
        {"full_name": "Мельякьян Эрнест", "username": "melikyan", "phone": "", "role": ROLE_LEAD},
        {"full_name": "Роман Владимирович Карпук", "username": "karpuk", "phone": "", "role": ROLE_LEAD},
    ]

    def _write(tables: Dict[str, Any]) -> None:
        nonlocal users
        users = tables.get("Users", [])
        by_name_local = {
            str(u.get("full_name") or "").strip().lower(): u for u in users if u.get("full_name")
        }
        by_username_local = {
            str(u.get("username") or "").strip().lower(): u for u in users if u.get("username")
        }

        for entry in default_users:
            full_name = entry["full_name"]
            username = entry["username"]
            phone = _normalize_phone(entry.get("phone"))
            role = entry["role"]
            key_name = str(full_name).strip().lower()
            key_username = str(username).strip().lower()
            existing = by_name_local.get(key_name) or by_username_local.get(key_username)
            if existing:
                existing["full_name"] = full_name
                existing["username"] = username
                existing["phone"] = phone
                existing["role"] = role
                if not existing.get("password_hash"):
                    existing["password_hash"] = hash_password(DEFAULT_USER_PASSWORD)
                existing["is_active"] = True
                if "must_change_password" not in existing:
                    existing["must_change_password"] = True
                existing["updated_at"] = now
                if "last_seen_at" not in existing:
                    existing["last_seen_at"] = ""
            else:
                users.append(
                    {
                        "user_id": uuid.uuid4().hex,
                        "full_name": full_name,
                        "username": username,
                        "phone": phone,
                        "role": role,
                        "password_hash": hash_password(DEFAULT_USER_PASSWORD),
                        "is_active": True,
                        "must_change_password": True,
                        "created_at": now,
                        "updated_at": now,
                        "last_seen_at": "",
                    }
                )

        for user in users:
            username = str(user.get("username") or "").strip().lower()
            if username == "admin":
                continue
            if _normalize_name(user.get("full_name")).lower() not in {
                _normalize_name(u["full_name"]).lower() for u in default_users
            }:
                user["is_active"] = False
                user["updated_at"] = now
            if "last_seen_at" not in user:
                user["last_seen_at"] = ""

    db.with_write("ensure_default_users", "system", {"count": len(default_users)}, _write)


def _normalize_phone(value: Any) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _phone_by_name_map(users: List[Dict[str, Any]]) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for row in users:
        name = _normalize_name(row.get("full_name")).lower()
        if not name:
            continue
        phone = _normalize_phone(row.get("phone"))
        if phone:
            result[name] = phone
    return result


def _resolve_phone_for_name(name: Any, users_phone_map: Dict[str, str], fallback: Any = "") -> str:
    normalized_name = _normalize_name(name).lower()
    if normalized_name:
        found = _normalize_phone(users_phone_map.get(normalized_name))
        if found:
            return found
    return _normalize_phone(fallback)


def ensure_procurement_responsibles() -> None:
    tables = db.read_all()
    responsibles = tables.get("ProcurementResponsibles", [])
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        responsibles_local = tables.get("ProcurementResponsibles", [])
        by_name = {
            str(r.get("full_name") or "").strip().lower(): r for r in responsibles_local if r.get("full_name")
        }
        for entry in PROCUREMENT_RESPONSIBLES:
            full_name = str(entry.get("full_name") or "").strip()
            phone = _normalize_phone(entry.get("phone"))
            role = str(entry.get("role") or "author").strip()
            if not full_name:
                continue
            existing = by_name.get(full_name.lower())
            if existing:
                existing["full_name"] = full_name
                existing["phone"] = phone
                existing["role"] = role
                existing["is_active"] = True
                existing["updated_at"] = now
            else:
                responsibles_local.append(
                    {
                        "responsible_id": uuid.uuid4().hex,
                        "full_name": full_name,
                        "phone": phone,
                        "role": role,
                        "is_active": True,
                        "created_at": now,
                        "updated_at": now,
                    }
                )

    db.with_write(
        "ensure_procurement_responsibles",
        "system",
        {"count": len(PROCUREMENT_RESPONSIBLES)},
        _write,
    )


def ensure_tasks_schema() -> None:
    tables = db.read_all()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for task in tables.get("Tasks", []):
            status = str(task.get("status") or "").strip()
            executor_name = str(task.get("executor_name") or "").strip()
            assignee = str(task.get("assignee") or "").strip()
            if not executor_name and assignee:
                executor_name = assignee
                task["executor_name"] = executor_name

            if status in ["Todo", ""]:
                if executor_name:
                    task["status"] = TASK_STATUS_IN_PROGRESS
                    if not task.get("started_at"):
                        task["started_at"] = now
                else:
                    task["status"] = TASK_STATUS_UNASSIGNED

            if status == TASK_STATUS_IN_PROGRESS and not task.get("started_at"):
                task["started_at"] = now

            if "author_name" not in task:
                task["author_name"] = ""
            if "author_phone" not in task:
                task["author_phone"] = ""
            if "executor_name" not in task:
                task["executor_name"] = executor_name

    db.with_write("ensure_tasks_schema", "system", {}, _write)


def ensure_assignments_schema() -> None:
    tables = db.read_all()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for assignment in tables.get("Assignments", []):
            if not assignment.get("status"):
                assignment["status"] = ASSIGNMENT_STATUS_OPEN
            if not assignment.get("created_at"):
                assignment["created_at"] = now
            if "assigned_by_id" not in assignment:
                assignment["assigned_by_id"] = ""
            if "assigned_by_name" not in assignment:
                assignment["assigned_by_name"] = ""
            if "assignee_id" not in assignment:
                assignment["assignee_id"] = ""
            if "assignee_name" not in assignment:
                assignment["assignee_name"] = ""
            if "due_date" not in assignment:
                assignment["due_date"] = ""
            if "priority" not in assignment:
                assignment["priority"] = ""
            if "description" not in assignment:
                assignment["description"] = ""
            if "attachment_name" not in assignment:
                assignment["attachment_name"] = ""
            if "attachment_path" not in assignment:
                assignment["attachment_path"] = ""
            if "completed_at" not in assignment:
                assignment["completed_at"] = ""
            if "completed_by_id" not in assignment:
                assignment["completed_by_id"] = ""
            if "completed_by_name" not in assignment:
                assignment["completed_by_name"] = ""
            if "result_note" not in assignment:
                assignment["result_note"] = ""
            if "result_worked_minutes" not in assignment:
                assignment["result_worked_minutes"] = ""
            if "result_file_name" not in assignment:
                assignment["result_file_name"] = ""
            if "result_file_path" not in assignment:
                assignment["result_file_path"] = ""

    db.with_write("ensure_assignments_schema", "system", {}, _write)


def ensure_notifications_schema() -> None:
    tables = db.read_all()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for note in tables.get("Notifications", []):
            if "notification_id" not in note:
                note["notification_id"] = uuid.uuid4().hex
            if "user_id" not in note:
                note["user_id"] = ""
            if "type" not in note:
                note["type"] = ""
            if "title" not in note:
                note["title"] = ""
            if "message" not in note:
                note["message"] = ""
            if "entity_type" not in note:
                note["entity_type"] = ""
            if "entity_id" not in note:
                note["entity_id"] = ""
            if "data_json" not in note:
                note["data_json"] = ""
            if "created_at" not in note:
                note["created_at"] = now
            if "read_at" not in note:
                note["read_at"] = ""

    db.with_write("ensure_notifications_schema", "system", {}, _write)


def ensure_chat_schema() -> None:
    tables = db.read_all()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for msg in tables.get("ChatMessages", []):
            if "message_id" not in msg:
                msg["message_id"] = uuid.uuid4().hex
            if "project_id" not in msg:
                msg["project_id"] = ""
            if "user_id" not in msg:
                msg["user_id"] = ""
            if "user_name" not in msg:
                msg["user_name"] = ""
            if "user_phone" not in msg:
                msg["user_phone"] = ""
            if "text" not in msg:
                msg["text"] = ""
            if "attachments_json" not in msg:
                msg["attachments_json"] = "[]"
            if "created_at" not in msg:
                msg["created_at"] = now
            if "edited_at" not in msg:
                msg["edited_at"] = ""
            if "deleted_at" not in msg:
                msg["deleted_at"] = ""

    db.with_write("ensure_chat_schema", "system", {}, _write)

def _ensure_reference_data() -> None:
    source_path = settings.data_dir / "СОШ Минская Список систем.xlsx"
    if not source_path.exists():
        return
    tables = db.read_all()
    if tables.get("Systems"):
        return
    try:
        sync_reference_data(db, source_path)
    except Exception:
        # keep startup alive even if reference file has issues
        pass


def ensure_kp_template() -> None:
    template_path = settings.templates_dir / "KP_template.xlsx"
    if template_path.exists():
        return
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "KP"
    ws["A1"] = "Проект:"
    ws["A2"] = "Дата:"
    ws.append(["№", "Наименование", "Кол-во", "Ед.", "Цена", "Сумма", "Примечание"])
    wb.save(template_path)


def _decode_admin_header(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    if raw.startswith("b64:"):
        try:
            import base64

            return base64.b64decode(raw[4:]).decode("utf-8")
        except Exception:
            return None
    return raw


def _is_admin_header(x_admin_password: Optional[str]) -> bool:
    if not settings.allow_admin_header:
        return False
    decoded = _decode_admin_header(x_admin_password)
    return decoded is not None and decoded == settings.admin_password


def _bearer_token(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    parts = raw.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def admin_required(
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
) -> None:
    if settings.allow_admin_header:
        decoded = _decode_admin_header(x_admin_password)
        if decoded is not None and decoded == settings.admin_password:
            return
    user = get_optional_user(db, authorization)
    if user:
        role = _normalize_role(user.get("role"))
        username = str(user.get("username") or "").strip().lower()
        if role == ROLE_LEAD or username == "admin":
            return
    raise HTTPException(status_code=401, detail="Admin access required")


def user_required(
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
) -> Optional[Dict[str, Any]]:
    if settings.allow_admin_header:
        decoded = _decode_admin_header(x_admin_password)
        if decoded is not None and decoded == settings.admin_password:
            return None
    user = get_optional_user(db, authorization)
    if user:
        return user
    raise HTTPException(status_code=401, detail="Authorization required")


def _to_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ["true", "1", "yes", "y", "да"]:
        return True
    if text in ["false", "0", "no", "n", "нет"]:
        return False
    return None


def _parse_dt(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _normalize_name(value: Any) -> str:
    text = str(value or "").strip()
    while "  " in text:
        text = text.replace("  ", " ")
    return text


def _normalize_role(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    key = raw.lower()
    return ROLE_ALIASES.get(key, raw)


def _normalize_number(value: Any) -> Any:
    if value is None:
        return value
    if isinstance(value, (int, float)):
        fval = float(value)
        return int(fval) if fval.is_integer() else fval
    text = str(value).strip()
    if text == "":
        return value
    try:
        fval = float(text.replace(",", "."))
        return int(fval) if fval.is_integer() else fval
    except ValueError:
        return value


def _is_tech_user(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    role = _normalize_role(user.get("role"))
    return role in {ROLE_PROCUREMENT_AUTHOR, ROLE_TASK_EXECUTOR}


def _is_lead_user(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    role = _normalize_role(user.get("role"))
    username = str(user.get("username") or "").strip().lower()
    return role == ROLE_LEAD or username == "admin"


def _is_admin_user(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    username = str(user.get("username") or "").strip().lower()
    role = _normalize_role(user.get("role"))
    return username == "admin" or role == ROLE_LEAD


def _is_executor_user(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    role = _normalize_role(user.get("role"))
    if role != ROLE_TASK_EXECUTOR:
        return False
    name = _normalize_name(user.get("full_name"))
    return bool(name) and name in EXECUTORS


def _request_visible_to_user(request_row: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
    if not _is_tech_user(user):
        return True
    if _is_admin_user(user):
        return True
    if _is_executor_user(user):
        return True
    req_name = _normalize_name(request_row.get("created_by_name"))
    user_name = _normalize_name(user.get("full_name"))
    if not req_name or not user_name:
        return False
    if req_name.lower() == user_name.lower():
        return True
    executor_name = _normalize_name(request_row.get("executor_name"))
    return executor_name.lower() == user_name.lower()


def _project_visible_to_user(project_row: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
    return True


def _spec_visible_to_user(spec_row: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
    return not _spec_is_archived(spec_row)


def _spec_is_archived(spec_row: Dict[str, Any]) -> bool:
    return bool(str(spec_row.get("archived_at") or "").strip())


def _system_label(unz: Optional[str], name: Optional[str]) -> str:
    if name:
        return str(name).strip()
    text = str(unz or "").strip()
    if "—" in text:
        parts = [p.strip() for p in text.split("—") if p.strip()]
        if len(parts) > 1:
            return parts[-1]
    if " - " in text:
        parts = [p.strip() for p in text.split(" - ") if p.strip()]
        if len(parts) > 1:
            return parts[-1]
    return text


def _priority_sla(priority: Optional[str]) -> Optional[int]:
    if not priority:
        return None
    return PRIORITY_SLA.get(str(priority).strip())


def _assignment_assigned_to_user(assignment: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    user_id = str(user.get("user_id") or "").strip()
    if user_id and str(assignment.get("assignee_id") or "").strip() == user_id:
        return True
    return _normalize_name(assignment.get("assignee_name")).lower() == _normalize_name(
        user.get("full_name")
    ).lower()


def _assignment_assigned_by_user(assignment: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    user_id = str(user.get("user_id") or "").strip()
    if user_id and str(assignment.get("assigned_by_id") or "").strip() == user_id:
        return True
    return _normalize_name(assignment.get("assigned_by_name")).lower() == _normalize_name(
        user.get("full_name")
    ).lower()


def _store_assignment_file(assignment_id: str, file: UploadFile, prefix: str) -> Tuple[str, str]:
    safe_name = Path(file.filename).name if file.filename else f"{prefix}.bin"
    suffix = Path(safe_name).suffix
    target_dir = settings.uploads_dir / "assignments" / assignment_id
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_path = target_dir / f"{prefix}_{uuid.uuid4().hex}{suffix}"
    content = file.file.read()
    stored_path.write_bytes(content)
    return safe_name, str(stored_path)


def _store_supply_report_files(
    report_id: str, report_item_id: str, files: List[UploadFile]
) -> List[Dict[str, str]]:
    target_dir = settings.uploads_dir / "supply_reports" / report_id / report_item_id
    target_dir.mkdir(parents=True, exist_ok=True)
    attachments = []
    for file in files:
        safe_name = Path(file.filename).name if file.filename else "document.bin"
        suffix = Path(safe_name).suffix
        doc_id = f"doc_{uuid.uuid4().hex}"
        stored_path = target_dir / f"{doc_id}{suffix}"
        content = file.file.read()
        stored_path.write_bytes(content)
        attachments.append({"doc_id": doc_id, "name": safe_name, "path": str(stored_path)})
    return attachments


def _assignment_file_url(assignment_id: str, kind: str) -> str:
    return f"/assignments/{assignment_id}/{kind}"


def _assignment_payload(assignment: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(assignment)
    assignment_id = str(row.get("assignment_id") or "")
    if row.get("attachment_path"):
        row["attachment_url"] = _assignment_file_url(assignment_id, "file")
    else:
        row["attachment_url"] = ""
    if row.get("result_file_path"):
        row["result_file_url"] = _assignment_file_url(assignment_id, "result")
    else:
        row["result_file_url"] = ""
    raw_minutes = row.get("result_worked_minutes")
    if raw_minutes in ("", None):
        row["result_worked_minutes"] = None
    else:
        try:
            row["result_worked_minutes"] = int(raw_minutes)
        except (TypeError, ValueError):
            row["result_worked_minutes"] = None
    return row


def _parse_due_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            base = datetime.fromisoformat(text)
            return base.replace(hour=23, minute=59, second=59, microsecond=0)
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _create_notification_row(
    user_id: str,
    note_type: str,
    title: str,
    message: str,
    entity_type: str = "",
    entity_id: str = "",
    data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    now = datetime.utcnow().isoformat()
    return {
        "notification_id": uuid.uuid4().hex,
        "user_id": user_id,
        "type": note_type,
        "title": title,
        "message": message,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "data_json": json.dumps(data or {}, ensure_ascii=False),
        "created_at": now,
        "read_at": "",
    }


def _notification_payload(note: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(note)
    data_raw = row.get("data_json") or ""
    try:
        row["data"] = json.loads(data_raw) if data_raw else {}
    except json.JSONDecodeError:
        row["data"] = {}
    row["is_read"] = bool(row.get("read_at"))
    return row


def _send_notification_external(title: str, message: str) -> None:
    # External notifications for in-app events are disabled by default.
    # Keep this function as a no-op unless explicitly enabled later.
    _ = (title, message)


def _build_overdue_notifications_for_user(
    user: Dict[str, Any], tables: Dict[str, Any]
) -> List[Dict[str, Any]]:
    user_id = str(user.get("user_id") or "").strip()
    if not user_id:
        return []
    now = datetime.now()
    assignments = tables.get("Assignments", [])
    notifications = tables.get("Notifications", [])
    existing = {
        (str(n.get("user_id") or ""), str(n.get("type") or ""), str(n.get("entity_id") or ""))
        for n in notifications
    }
    new_notes: List[Dict[str, Any]] = []
    for assignment in assignments:
        if str(assignment.get("status") or "") == ASSIGNMENT_STATUS_DONE:
            continue
        if not (
            str(assignment.get("assignee_id") or "") == user_id
            or str(assignment.get("assigned_by_id") or "") == user_id
        ):
            continue
        due_dt = _parse_due_date(assignment.get("due_date"))
        if not due_dt or due_dt >= now:
            continue
        key = (user_id, NOTIFY_ASSIGNMENT_OVERDUE, str(assignment.get("assignment_id") or ""))
        if key in existing:
            continue
        title = "Просрочено поручение"
        message = (
            f"{assignment.get('description') or 'Поручение'} · Дедлайн: {assignment.get('due_date') or '—'}"
        )
        new_notes.append(
            _create_notification_row(
                user_id,
                NOTIFY_ASSIGNMENT_OVERDUE,
                title,
                message,
                entity_type="assignment",
                entity_id=str(assignment.get("assignment_id") or ""),
                data={
                    "assignment_id": assignment.get("assignment_id"),
                    "due_date": assignment.get("due_date") or "",
                },
            )
        )
    return new_notes


def _store_chat_files(message_id: str, files: List[UploadFile]) -> List[Dict[str, str]]:
    attachments: List[Dict[str, str]] = []
    target_dir = settings.uploads_dir / "chat" / message_id
    target_dir.mkdir(parents=True, exist_ok=True)
    for file in files:
        if not file:
            continue
        safe_name = Path(file.filename).name if file.filename else "file"
        suffix = Path(safe_name).suffix
        file_id = uuid.uuid4().hex
        stored_path = target_dir / f"{file_id}{suffix}"
        content = file.file.read()
        stored_path.write_bytes(content)
        attachments.append({"file_id": file_id, "name": safe_name, "path": str(stored_path)})
    return attachments


def _chat_file_url(message_id: str, file_id: str) -> str:
    return f"/chat/messages/{message_id}/file/{file_id}"


def _chat_payload(row: Dict[str, Any]) -> Dict[str, Any]:
    data = dict(row)
    raw = data.get("attachments_json") or "[]"
    try:
        attachments = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        attachments = []
    payload_attachments = []
    for item in attachments:
        file_id = str(item.get("file_id") or "")
        if not file_id:
            continue
        payload_attachments.append(
            {
                "file_id": file_id,
                "name": item.get("name") or "",
                "url": _chat_file_url(str(data.get("message_id") or ""), file_id),
            }
        )
    data["attachments"] = payload_attachments
    data["is_deleted"] = bool(data.get("deleted_at"))
    data["is_edited"] = bool(data.get("edited_at"))
    return data


def _user_payload(user: Any) -> Dict[str, Any]:
    if hasattr(user, "id"):
        role = getattr(user, "role", None)
        username = getattr(user, "username", "") or ""
        if not role and str(username).strip().lower() == "admin":
            role = ROLE_LEAD
        return {
            "id": user.id,
            "full_name": user.full_name,
            "username": user.username,
            "phone": getattr(user, "phone", None),
            "is_active": user.is_active,
            "must_change_password": user.must_change_password,
            "role": role,
        }
    role = user.get("role")
    username = user.get("username") or ""
    if not role and str(username).strip().lower() == "admin":
        role = ROLE_LEAD
    return {
        "id": user.get("user_id") or user.get("id"),
        "full_name": user.get("full_name"),
        "username": user.get("username"),
        "phone": user.get("phone"),
        "is_active": user.get("is_active"),
        "must_change_password": user.get("must_change_password"),
        "role": role,
    }


def _hash_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _store_spec_file(project_id: str, spec_id: str, filename: str, content: bytes) -> Path:
    project_dir = settings.uploads_dir / project_id / spec_id
    project_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    dest = project_dir / safe_name
    dest.write_bytes(content)
    return dest


def _parse_emails(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    raw = raw.strip()
    if raw.startswith("["):
        try:
            data = json.loads(raw)
            return [str(v).strip() for v in data if str(v).strip()]
        except json.JSONDecodeError:
            return []
    raw = raw.replace(";", ",")
    return [part.strip() for part in raw.split(",") if part.strip()]


def _latest_approval(approvals: List[Dict[str, Any]], project_id: str) -> Optional[Dict[str, Any]]:
    items = [a for a in approvals if a.get("project_id") == project_id]
    if not items:
        return None
    return items[-1]


def _join_items_procurement(
    items: List[Dict[str, Any]],
    procurement: List[Dict[str, Any]],
    specs: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    proc_map = {p.get("item_id"): p for p in procurement}
    spec_map = {s.get("spec_id"): s for s in (specs or [])}
    joined = []
    for item in items:
        proc = proc_map.get(item.get("item_id"))
        spec = spec_map.get(item.get("spec_id"))
        merged = dict(item)
        merged.update(
            {
                "is_section": _to_bool(item.get("is_section")),
                "procurement_id": proc.get("procurement_id") if proc else None,
                "purchased": _to_bool(proc.get("purchased")) if proc else False,
                "price": proc.get("price") if proc else None,
                "currency": proc.get("currency") if proc else "RUB",
                "supplier": proc.get("supplier") if proc else "",
                "comment": proc.get("comment") if proc else "",
                "updated_at": proc.get("updated_at") if proc else None,
                "spec_name": spec.get("spec_name") if spec else "",
            }
        )
        joined.append(merged)
    return joined


def _filter_items(
    items: List[Dict[str, Any]],
    q: Optional[str],
    spec_id: Optional[str],
    manufacturer: Optional[str],
    article: Optional[str],
    purchased: Optional[bool],
    missing_price: Optional[bool],
    has_comment: Optional[bool],
    has_note: Optional[bool],
    supplier: Optional[str],
    section: Optional[str],
) -> List[Dict[str, Any]]:
    result = []
    q_norm = (q or "").strip().lower()
    spec_norm = (spec_id or "").strip().lower()
    manufacturer_norm = (manufacturer or "").strip().lower()
    article_norm = (article or "").strip().lower()
    supplier_norm = (supplier or "").strip().lower()
    section_norm = (section or "").strip().lower()
    for item in items:
        if q_norm:
            hay = " ".join(
                str(item.get(k) or "")
                for k in [
                    "name",
                    "type_mark",
                    "vendor",
                    "manufacturer",
                    "article",
                    "code",
                    "note",
                    "extra_lines",
                ]
            ).lower()
            if q_norm not in hay:
                continue
        if spec_norm and spec_norm != str(item.get("spec_id") or "").strip().lower():
            continue
        if manufacturer_norm and manufacturer_norm not in str(item.get("manufacturer") or "").lower():
            continue
        if article_norm and article_norm not in str(item.get("article") or "").lower():
            continue
        if purchased is True and item.get("purchased") is not True:
            continue
        if purchased is False and item.get("purchased") is True:
            continue
        if missing_price is True:
            if not (item.get("purchased") and (item.get("price") is None or item.get("price") == "")):
                continue
        if has_comment is True and not str(item.get("comment") or "").strip():
            continue
        if has_note is True and not str(item.get("note") or "").strip():
            continue
        if supplier_norm and supplier_norm not in str(item.get("supplier") or "").lower():
            continue
        if section_norm and section_norm != str(item.get("section") or "").strip().lower():
            continue
        result.append(item)
    return result


def _request_match_key(item: Dict[str, Any]) -> str:
    unit_raw = str(item.get("unit") or "").strip()
    article_raw = str(item.get("article") or "").strip()
    code_raw = str(item.get("code") or "").strip()
    name_raw = str(item.get("name") or "").strip()
    type_mark_raw = str(item.get("type_mark") or "").strip()
    vendor_raw = str(item.get("vendor") or item.get("manufacturer") or "").strip()

    unit = unit_raw.lower()
    article = article_raw.lower()
    code = code_raw.lower()
    name = name_raw.lower()
    normalized_raw = item.get("normalized_key") or (
        normalized_key(name_raw, type_mark_raw, vendor_raw, unit_raw) if name_raw else ""
    )
    normalized = str(normalized_raw or "").strip().lower()
    if article:
        return f"article:{article}|unit:{unit}"
    if code:
        return f"code:{code}|unit:{unit}"
    if normalized:
        return f"norm:{normalized}|unit:{unit}"
    return f"name:{name}|unit:{unit}"


def _find_supply_report(
    tables: Dict[str, List[Dict[str, Any]]],
    project_id: str,
    request_type: str,
    spec_id: Optional[str],
    system_unz: Optional[str],
) -> Optional[Dict[str, Any]]:
    spec_id_norm = str(spec_id or "").strip()
    system_norm = _normalize_name(system_unz).lower()
    for report in tables.get("SupplyReports", []):
        if str(report.get("project_id") or "").strip() != project_id:
            continue
        if str(report.get("request_type") or "").strip() != request_type:
            continue
        if str(report.get("spec_id") or "").strip() != spec_id_norm:
            continue
        report_system = _normalize_name(report.get("system_unz")).lower()
        if report_system != system_norm:
            continue
        return report
    return None


def _pos_sort_key(pos: Any) -> Any:
    text = str(pos or "").strip()
    if not text:
        return (1, ())
    parts: List[int] = []
    chunk = ""
    for ch in text:
        if ch.isdigit():
            chunk += ch
            continue
        if chunk:
            parts.append(int(chunk))
            chunk = ""
    if chunk:
        parts.append(int(chunk))
    if parts:
        return (0, tuple(parts))
    return (1, (text.lower(),))


def _default_item_sort_key(item: Dict[str, Any]) -> Any:
    source_row = item.get("source_row_start")
    try:
        row_key = int(source_row)
    except (TypeError, ValueError):
        row_key = None
    if row_key is not None and row_key > 0:
        return (0, row_key)
    return (1, _pos_sort_key(item.get("pos")))


def _sort_items(items: List[Dict[str, Any]], sort: Optional[str], order: str) -> List[Dict[str, Any]]:
    if not sort:
        return sorted(items, key=_default_item_sort_key)
    reverse = order.lower() == "desc"
    if sort == "pos":
        return sorted(items, key=lambda x: _pos_sort_key(x.get("pos")), reverse=reverse)
    if sort == "name":
        return sorted(items, key=lambda x: str(x.get("name") or ""), reverse=reverse)
    if sort == "qty":
        return sorted(items, key=lambda x: x.get("qty") or 0, reverse=reverse)
    if sort == "vendor":
        return sorted(items, key=lambda x: str(x.get("vendor") or ""), reverse=reverse)
    if sort == "price":
        return sorted(items, key=lambda x: x.get("price") or 0, reverse=reverse)
    return items


def _send_email(to_list: List[str], subject: str, html_body: str) -> None:
    if not settings.smtp_host:
        raise HTTPException(status_code=400, detail="SMTP not configured")
    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = ", ".join(to_list)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_pass)
        server.sendmail(settings.smtp_from, to_list, msg.as_string())


def _send_email_with_attachment(to_list: List[str], subject: str, body: str, attachment_path: Path) -> None:
    if not settings.smtp_host:
        raise HTTPException(status_code=400, detail="SMTP not configured")
    msg = MIMEMultipart()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = ", ".join(to_list)
    msg.attach(MIMEText(body, "plain", "utf-8"))
    part = MIMEBase("application", "octet-stream")
    part.set_payload(attachment_path.read_bytes())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", f'attachment; filename="{attachment_path.name}"')
    msg.attach(part)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_pass)
        server.sendmail(settings.smtp_from, to_list, msg.as_string())


def _telegram_enabled() -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def _send_telegram_message(text: str) -> None:
    if not _telegram_enabled():
        return
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    payload = {"chat_id": settings.telegram_chat_id, "text": text}
    if settings.telegram_thread_id:
        payload["message_thread_id"] = settings.telegram_thread_id
    data = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=15):
        pass


def _send_telegram_document(file_path: Path, caption: str) -> None:
    if not _telegram_enabled():
        return
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendDocument"
    boundary = f"----tg{uuid.uuid4().hex}"
    body = bytearray()

    def _append_line(line: str) -> None:
        body.extend(line.encode("utf-8"))
        body.extend(b"\r\n")

    _append_line(f"--{boundary}")
    _append_line('Content-Disposition: form-data; name="chat_id"')
    _append_line("")
    _append_line(settings.telegram_chat_id)

    if settings.telegram_thread_id:
        _append_line(f"--{boundary}")
        _append_line('Content-Disposition: form-data; name="message_thread_id"')
        _append_line("")
        _append_line(settings.telegram_thread_id)

    if caption:
        _append_line(f"--{boundary}")
        _append_line('Content-Disposition: form-data; name="caption"')
        _append_line("")
        _append_line(caption)

    filename = file_path.name
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    _append_line(f"--{boundary}")
    _append_line(f'Content-Disposition: form-data; name="document"; filename="{filename}"')
    _append_line(f"Content-Type: {content_type}")
    _append_line("")
    body.extend(file_path.read_bytes())
    body.extend(b"\r\n")
    _append_line(f"--{boundary}--")

    req = urllib.request.Request(url, data=body)
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Content-Length", str(len(body)))
    with urllib.request.urlopen(req, timeout=30):
        pass


def _format_request_telegram_text(
    unz: str, meta: Dict[str, Any], request_items: List[Dict[str, Any]], sent_at: str
) -> str:
    try:
        dt = datetime.fromisoformat(sent_at)
        sent_at_fmt = dt.strftime("%d.%m.%y")
    except Exception:
        sent_at_fmt = sent_at

    system = _system_label(meta.get("system_unz"), meta.get("system_name"))
    project_name = meta.get("project_name") or ""
    assigned_by = meta.get("assigned_by_name") or ""
    executor = meta.get("executor_name") or ""
    priority = meta.get("priority") or ""

    names: List[str] = []
    for item in request_items:
        name = str(item.get("name") or "").strip()
        if name:
            names.append(name)
    desc_parts = names[:3]
    description = ", ".join(desc_parts)
    if description and len(names) > 3:
        description = f"{description} …"

    lines = [f"Заявка №{unz}"]
    if project_name:
        lines.append(f"Объект: {project_name}")
    if system:
        lines.append(f"Система: {system}")
    req_type = str(meta.get("type") or "").strip() or "spec"
    if req_type == "spec":
        lines.append("Основание: На основе спецификации")
        spec_name = meta.get("spec_name") or ""
        if spec_name:
            lines.append(f"Спецификация: {spec_name}")
    else:
        lines.append("Основание: На основе прочих данных")
    if priority:
        lines.append(f"Приоритет: {priority}")
    if description:
        lines.append(f"Описание: {description}")
    if sent_at_fmt:
        lines.append(f"Дата заявки: {sent_at_fmt}")
    if assigned_by:
        lines.append(f"Кто поручил: {assigned_by}")
    if executor:
        lines.append(f"Исполнитель: {executor}")
    return "\n".join(lines)



def _generate_unz(existing: set[str]) -> str:
    while True:
        letters = "".join(random.choice(string.ascii_uppercase) for _ in range(2))
        digits = "".join(random.choice(string.digits) for _ in range(4))
        unz = f"{letters}{digits}"
        if unz not in existing:
            return unz


def _ensure_requests_dirs() -> None:
    (settings.exports_dir / "requests").mkdir(parents=True, exist_ok=True)
    (settings.trash_dir / "requests").mkdir(parents=True, exist_ok=True)


def _get_request_template_path() -> Optional[Path]:
    search_dirs = [
        settings.templates_dir,
        settings.data_dir / "templates",
        settings.base_dir / "data" / "templates",
        settings.base_dir / "backend" / "data" / "templates",
        settings.base_dir / "backend" / "templates",
    ]
    preferred_name = "Заявка №9.xlsx"
    seen: set[Path] = set()
    dirs: List[Path] = []
    for directory in search_dirs:
        if not directory or directory in seen:
            continue
        seen.add(directory)
        if not directory.exists():
            continue
        dirs.append(directory)
    for directory in dirs:
        preferred_path = directory / preferred_name
        if preferred_path.exists():
            return preferred_path
    for directory in dirs:
        candidates = list(directory.glob("Заявка*.xlsx"))
        if not candidates:
            candidates = list(directory.glob("*.xlsx"))
        if candidates:
            return candidates[0]
    return None


def _safe_filename(text: str) -> str:
    cleaned = "".join(ch for ch in text if ch not in '<>:"/\\|?*').strip()
    while "  " in cleaned:
        cleaned = cleaned.replace("  ", " ")
    return cleaned or "export"


def _unique_export_path(base_name: str, export_dir: Path) -> Path:
    safe_name = _safe_filename(base_name)
    candidate = export_dir / f"{safe_name}.xlsx"
    if not candidate.exists():
        return candidate
    suffix = 1
    while True:
        candidate = export_dir / f"{safe_name}_{suffix}.xlsx"
        if not candidate.exists():
            return candidate
        suffix += 1


def _build_request_excel(path: Path, meta: Dict[str, Any], items: List[Dict[str, Any]]) -> None:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Border, Side
    from copy import copy as _copy

    wb = load_request_template_wb()
    template_path = None
    if wb is None:
        template_path = _get_request_template_path()
    if wb is None and (not template_path or not template_path.exists()):
        wb = Workbook()
        ws = wb.active
        ws.title = "Заявка"
        ws.append(["УНЗ", meta.get("unz")])
        ws.append(["Дата", meta.get("sent_at")])
        ws.append(["Тип заявки", "Из спецификации" if meta.get("type") == "spec" else "Прочие данные"])
        ws.append(["Проект", meta.get("project_name") or "—"])
        ws.append([])
        ws.append(
            [
                "№",
                "Наименование материала по спецификации",
                "Тип, марка, обозначение документа, опросного листа",
                "Код оборудования, изделия, материала",
                "Завод-изготовитель",
                "Ед. изм",
                "Количество",
                "Примечание",
            ]
        )
        for idx, item in enumerate(items, start=1):
            ws.append(
                [
                    idx,
                    item.get("name"),
                    item.get("type_mark"),
                    item.get("code") or item.get("article"),
                    item.get("vendor") or item.get("manufacturer"),
                    item.get("unit"),
                    item.get("qty_request"),
                    item.get("note_request"),
                ]
            )
        wb.save(path)
        return

    if wb is None:
        wb = load_workbook(template_path)
    ws = wb.active

    header_row = None
    header_cells: Dict[str, int] = {}
    for r in range(1, ws.max_row + 1):
        vals = [str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)]
        if any("наименование" in v for v in vals):
            header_row = r
            for c, v in enumerate(vals, start=1):
                if not v:
                    continue
                if "наименование" in v:
                    header_cells["name"] = c
                elif "тип" in v or "марка" in v or "обознач" in v or "документ" in v or "опрос" in v:
                    header_cells["type_mark"] = c
                elif "код" in v:
                    header_cells["code"] = c
                elif "модель" in v:
                    header_cells["model"] = c
                elif "производ" in v or "изготов" in v:
                    header_cells["manufacturer"] = c
                elif "упак" in v:
                    header_cells["pack"] = c
                elif "завод" in v:
                    header_cells["vendor"] = c
                elif "ед" in v:
                    header_cells["unit"] = c
                elif "кол" in v:
                    header_cells["qty"] = c
                elif "примеч" in v or "замен" in v:
                    header_cells["note"] = c
                elif v in {"№", "номер", "no"}:
                    header_cells["idx"] = c
            break
    if header_row is None:
        header_row = 8

    def _apply_style(src, dst) -> None:
        if src.has_style:
            dst.font = _copy(src.font)
            dst.border = _copy(src.border)
            dst.fill = _copy(src.fill)
            dst.number_format = src.number_format
            dst.protection = _copy(src.protection)
            dst.alignment = _copy(src.alignment)

    def _format_date(text: str) -> str:
        dt = _parse_dt(text)
        if not dt:
            return text
        return dt.strftime("%d.%m.%y")

    desired_headers = [
        ("idx", "№"),
        ("name", "Наименование материала по спецификации"),
        ("type_mark", "Тип, марка, обозначение документа, опросного листа"),
        ("code", "Код оборудования, изделия, материала"),
        ("vendor", "Завод-изготовитель"),
        ("unit", "Ед. изм"),
        ("qty", "Количество"),
        ("note", "Примечание"),
    ]
    table_width = len(desired_headers)
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )

    needed_cols = len(desired_headers)
    if ws.max_column < needed_cols:
        ws.insert_cols(ws.max_column + 1, amount=needed_cols - ws.max_column)

    # Apply consistent header labels in desired order.
    for idx, (key, label) in enumerate(desired_headers, start=1):
        cell = ws.cell(header_row, idx)
        if label:
            cell.value = label
        header_cells[key] = idx
        # try to reuse style from the first header cell
        _apply_style(ws.cell(header_row, 1), cell)
        cell.border = thin_border

    # Make the "Примечание" column wider for longer notes.
    try:
        from openpyxl.utils import get_column_letter

        note_col = header_cells.get("note")
        if note_col:
            col_letter = get_column_letter(note_col)
            current_width = ws.column_dimensions[col_letter].width or 0
            ws.column_dimensions[col_letter].width = max(current_width, 45)
    except Exception:
        pass

    data_start = header_row + 1
    template_row = data_start
    template_cells = [ws.cell(template_row, col) for col in range(1, ws.max_column + 1)]
    template_height = ws.row_dimensions[template_row].height

    # Unmerge any ranges that touch the data area to avoid rows being visually "eaten".
    for merged in list(ws.merged_cells.ranges):
        if merged.max_row >= data_start:
            try:
                ws.unmerge_cells(str(merged))
            except Exception:
                pass

    if ws.max_row >= data_start:
        ws.delete_rows(data_start, ws.max_row - header_row)

    if items:
        ws.insert_rows(data_start, amount=len(items))

    # Unmerge any ranges that now overlap the data rows (insertion can shift ranges).
    last_data_row = data_start + len(items) - 1
    if items:
        for merged in list(ws.merged_cells.ranges):
            if merged.max_row >= data_start and merged.min_row <= last_data_row:
                try:
                    ws.unmerge_cells(str(merged))
                except Exception:
                    pass

    sent_at = meta.get("sent_at") or ""
    project_name = meta.get("project_name") or ""
    system_name = _system_label(meta.get("system_unz"), meta.get("system_name"))
    created_by = str(meta.get("created_by_name") or "").strip()
    created_by_phone = str(meta.get("created_by_phone") or "").strip()
    author_line = ""
    if created_by:
        author_line = f"Автор заявки {created_by}"
        if created_by_phone:
            author_line = f"{author_line}. Тел: {created_by_phone}"

    assigned_by = str(meta.get("assigned_by_name") or "").strip()
    assigned_by_phone = str(meta.get("assigned_by_phone") or "").strip()
    receiver_line = ""
    if assigned_by or assigned_by_phone:
        receiver_line = f"Получатель {assigned_by}".strip()
        if assigned_by_phone:
            receiver_line = f"{receiver_line}. Тел: {assigned_by_phone}".strip()

    executor = str(meta.get("executor_name") or "").strip()
    executor_phone = str(meta.get("executor_phone") or "").strip()
    executor_line = ""
    if executor or executor_phone:
        executor_line = f"Исполнитель {executor}".strip()
        if executor_phone:
            executor_line = f"{executor_line}. Тел: {executor_phone}".strip()

    for r in range(1, header_row):
        for c in range(1, ws.max_column + 1):
            val = ws.cell(r, c).value
            if not isinstance(val, str):
                continue
            low = val.strip().lower()
            if "заявка" in low and "приобрет" in low:
                ws.cell(r, c).value = "Заявка"
            if "дата" in low:
                ws.cell(r, c).value = f"дата {_format_date(sent_at)}"
                for cc in range(1, table_width + 1):
                    cell = ws.cell(r, cc)
                    cell.border = thin_border
                ws.cell(r, c).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            elif "объект" in low and project_name:
                ws.cell(r, c).value = f"объект {project_name}"
                for cc in range(1, table_width + 1):
                    cell = ws.cell(r, cc)
                    cell.border = thin_border
                ws.cell(r, c).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            elif "система" in low and system_name:
                ws.cell(r, c).value = f"система {system_name}"
                for cc in range(1, table_width + 1):
                    cell = ws.cell(r, cc)
                    cell.border = thin_border
                ws.cell(r, c).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            elif "автор" in low and author_line:
                ws.cell(r, c).value = author_line

    idx_col = header_cells.get("idx", 1)
    name_col = header_cells.get("name", 2)
    type_mark_col = header_cells.get("type_mark")
    code_col = header_cells.get("code")
    vendor_col = header_cells.get("vendor")
    unit_col = header_cells.get("unit", 6)
    qty_col = header_cells.get("qty", 7)
    note_col = header_cells.get("note", 8)

    for idx, item in enumerate(items, start=1):
        row_idx = data_start + idx - 1
        if template_height:
            ws.row_dimensions[row_idx].height = template_height
        else:
            if ws.row_dimensions[row_idx].height in (None, 0):
                ws.row_dimensions[row_idx].height = 18
        for col in range(1, len(template_cells) + 1):
            dst = ws.cell(row_idx, col)
            _apply_style(template_cells[col - 1], dst)
        for col in range(1, table_width + 1):
            dst = ws.cell(row_idx, col)
            dst.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            dst.border = thin_border
        ws.cell(row_idx, idx_col).value = idx
        name_val = item.get("name")
        if name_val is None or str(name_val).strip() == "":
            name_val = item.get("type_mark") or item.get("code") or item.get("article") or ""
        ws.cell(row_idx, name_col).value = name_val
        if type_mark_col:
            ws.cell(row_idx, type_mark_col).value = item.get("type_mark")
        if code_col:
            code_val = str(item.get("code") or "").strip() or str(item.get("article") or "").strip()
            ws.cell(row_idx, code_col).value = code_val
        if vendor_col:
            vendor_val = item.get("vendor") or item.get("manufacturer")
            ws.cell(row_idx, vendor_col).value = vendor_val
        ws.cell(row_idx, unit_col).value = item.get("unit")
        ws.cell(row_idx, qty_col).value = item.get("qty_request")
        ws.cell(row_idx, note_col).value = item.get("note_request")

    if author_line:
        for r in range(1, ws.max_row + 1):
            for c in range(1, ws.max_column + 1):
                val = ws.cell(r, c).value
                if isinstance(val, str) and "автор" in val.strip().lower():
                    ws.cell(r, c).value = author_line

    footer_row = data_start + len(items) + 2
    footer_lines = [
        ("получатель", receiver_line),
        ("исполнитель", executor_line),
    ]
    for key, line in footer_lines:
        if not line:
            continue
        replaced = False
        for r in range(1, ws.max_row + 1):
            for c in range(1, ws.max_column + 1):
                val = ws.cell(r, c).value
                if isinstance(val, str) and key in val.strip().lower():
                    ws.cell(r, c).value = line
                    replaced = True
                    break
            if replaced:
                break
        if not replaced:
            ws.cell(footer_row, 1).value = line
            footer_row += 1

    wb.save(path)


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db")
def health_db() -> Dict[str, str]:
    backend = "postgres" if _is_postgres_url(settings.database_url) else "excel"
    url = _mask_db_url(settings.database_url) if settings.database_url else ""
    return {"status": "ok", "backend": backend, "url": url}


@app.get("/admin/check")
def admin_check(_: None = Depends(admin_required)) -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/admin/test-telegram")
def admin_test_telegram(
    payload: Dict[str, Any] = Body(default={}),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    if not _telegram_enabled():
        raise HTTPException(status_code=400, detail="Telegram not configured")
    text = str(payload.get("text") or "test message").strip()
    try:
        _send_telegram_message(text)
        return {"status": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Telegram error: {exc}")


@app.post("/admin/test-email")
def admin_test_email(
    payload: Dict[str, Any] = Body(default={}),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    to_raw = str(payload.get("to") or settings.requests_to_email or "").strip()
    if not to_raw:
        raise HTTPException(status_code=400, detail="email to required")
    if not settings.smtp_host:
        raise HTTPException(status_code=400, detail="SMTP not configured")
    subject = str(payload.get("subject") or "test email").strip()
    body = str(payload.get("body") or "test").strip()
    try:
        _send_email_with_attachment([to_raw], subject, body, settings.base_dir / "favicon.jpg")
        return {"status": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Email error: {exc}")


@app.get("/admin/env-check")
def admin_env_check(_: None = Depends(admin_required)) -> Dict[str, Any]:
    token = settings.telegram_bot_token or ""
    chat_id = settings.telegram_chat_id or ""
    thread_id = settings.telegram_thread_id or ""
    return {
        "base_dir": str(settings.base_dir),
        "data_dir": str(settings.data_dir),
        "telegram_configured": bool(token and chat_id),
        "telegram_token_tail": token[-6:] if token else "",
        "telegram_chat_id": chat_id,
        "telegram_thread_id": thread_id,
        "smtp_host": settings.smtp_host,
        "requests_to_email": settings.requests_to_email,
    }


@app.post("/auth/login")
def auth_login(payload: LoginPayload) -> Dict[str, Any]:
    username = payload.username.strip().lower()
    if not login_rate_limiter.hit(username or "unknown"):
        raise HTTPException(status_code=429, detail="Too many login attempts")

    tables = db.read_all()
    users = tables.get("Users", [])
    user = next(
        (
            u
            for u in users
            if str(u.get("username") or "").strip().lower() == username and _to_bool(u.get("is_active"))
        ),
        None,
    )
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(payload.password, str(user.get("password_hash") or "")):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    session = create_session(db, user)
    return {
        "token": session.get("token"),
        "user": _user_payload(user),
        "must_change_password": _to_bool(user.get("must_change_password")),
    }


@app.post("/auth/logout")
def auth_logout(
    authorization: Optional[str] = Header(None),
) -> Dict[str, str]:
    token = _bearer_token(authorization)
    if token:
        revoke_session(db, token)
    return {"status": "ok"}


@app.get("/auth/me")
def auth_me(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_current_user(db, authorization)
    return {"user": _user_payload(user)}


@app.get("/me/activity")
def me_activity(
    authorization: Optional[str] = Header(None),
    limit: int = 50,
) -> Dict[str, Any]:
    user = get_current_user(db, authorization)
    full_name = str(user.get("full_name") or "").strip().lower()
    username = str(user.get("username") or "").strip().lower()

    tables = db.read_all()
    logs = list(tables.get("Logs", []))[-limit:]
    logs_out: List[Dict[str, Any]] = []

    for row in reversed(logs):
        actor = str(row.get("actor") or "")
        actor_l = actor.strip().lower()
        payload_json = row.get("payload_json") or ""
        payload = None
        try:
            payload = json.loads(payload_json) if payload_json else None
        except Exception:
            payload = None

        def _payload_has_name(obj: Any) -> bool:
            if obj is None:
                return False
            if isinstance(obj, str):
                val = obj.strip().lower()
                return val in [full_name, username] and val != ""
            if isinstance(obj, dict):
                return any(_payload_has_name(v) for v in obj.values())
            if isinstance(obj, list):
                return any(_payload_has_name(v) for v in obj)
            return False

        mine = False
        if actor_l and actor_l in [full_name, username]:
            mine = True
        elif _payload_has_name(payload):
            mine = True
        elif username == "admin" and actor_l == "admin":
            mine = True

        logs_out.append(
            {
                "ts": row.get("ts"),
                "action": row.get("action"),
                "actor": actor,
                "payload": payload if payload is not None else payload_json,
                "mine": mine,
            }
        )

    return {"user": _user_payload(user), "logs": logs_out}


@app.post("/auth/change-password")
def auth_change_password(
    payload: ChangePasswordPayload,
    authorization: Optional[str] = Header(None),
) -> Dict[str, str]:
    user = get_current_user(db, authorization)
    if not verify_password(payload.old_password, str(user.get("password_hash") or "")):
        raise HTTPException(status_code=400, detail="Invalid password")

    def _write(tables: Dict[str, Any]) -> None:
        for row in tables.get("Users", []):
            if row.get("user_id") == user.get("user_id"):
                row["password_hash"] = hash_password(payload.new_password)
                row["must_change_password"] = False
                row["is_active"] = True
                row["updated_at"] = datetime.utcnow().isoformat()
                break

    db.with_write("auth_change_password", "auth", {"user_id": user.get("user_id")}, _write)
    return {"status": "ok"}


@app.post("/auth/update-profile")
def auth_update_profile(
    payload: UpdateProfilePayload,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_current_user(db, authorization)
    if payload.full_name is None and payload.username is None and payload.phone is None:
        raise HTTPException(status_code=400, detail="No changes provided")

    full_name = _normalize_name(payload.full_name) if payload.full_name is not None else None
    username = str(payload.username or "").strip() if payload.username is not None else None
    phone = _normalize_phone(payload.phone) if payload.phone is not None else None
    user_role = _normalize_role(user.get("role"))

    if payload.full_name is not None and not full_name:
        raise HTTPException(status_code=400, detail="full_name required")
    if payload.username is not None:
        if not username:
            raise HTTPException(status_code=400, detail="username required")
        if username.strip().lower() != str(user.get("username") or "").strip().lower():
            raise HTTPException(status_code=400, detail="username is read-only")
    if user_role == ROLE_PROCUREMENT_AUTHOR and payload.phone is not None and not phone:
        raise HTTPException(status_code=400, detail="phone required for procurement_author")

    tables = db.read_all()
    if username is not None:
        for row in tables.get("Users", []):
            if row.get("user_id") == user.get("user_id"):
                continue
            if str(row.get("username") or "").strip().lower() == username.lower():
                raise HTTPException(status_code=409, detail="Username already taken")

    def _write(tables: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        updated = None
        for row in tables.get("Users", []):
            if row.get("user_id") == user.get("user_id"):
                if full_name is not None:
                    row["full_name"] = full_name
                if username is not None:
                    row["username"] = username
                if phone is not None:
                    row["phone"] = phone
                row["updated_at"] = datetime.utcnow().isoformat()
                updated = row
                break
        return updated

    updated = db.with_write("auth_update_profile", "auth", {"user_id": user.get("user_id")}, _write)
    return {"user": _user_payload(updated or user)}


@app.post("/admin/invites")
def admin_create_invite(
    payload: InviteCreatePayload,
    _: None = Depends(admin_required),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    if not INVITES_ENABLED:
        raise HTTPException(status_code=403, detail="Invites disabled")
    ttl_days = payload.ttl_days or settings.invite_ttl_days
    token = uuid.uuid4().hex
    expires_at = datetime.utcnow() + timedelta(days=ttl_days)
    created_by = get_optional_user(db, authorization)
    multi_use = bool(getattr(payload, "multi_use", True))
    invite_row = {
        "invite_id": uuid.uuid4().hex,
        "token": token,
        "full_name": payload.full_name or "",
        "email": payload.email or "",
        "expires_at": expires_at.isoformat(),
        "multi_use": multi_use,
        "used_at": "",
        "created_at": datetime.utcnow().isoformat(),
        "created_by": (created_by.get("full_name") if created_by else ""),
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Invites"].append(invite_row)

    db.with_write("admin_create_invite", "admin", {"token": token}, _write)
    return {
        "invite_url": f"{settings.app_base_url.rstrip('/')}/invite/{token}",
        "token": token,
        "expires_at": expires_at.isoformat(),
    }


@app.get("/auth/invite/{token}")
def auth_check_invite(token: str) -> Dict[str, Any]:
    if not INVITES_ENABLED:
        raise HTTPException(status_code=403, detail="Invites disabled")
    tables = db.read_all()
    invite = next((i for i in tables.get("Invites", []) if i.get("token") == token), None)
    if not invite:
        return {"ok": False, "message": "Invite not found"}
    expires_at = invite.get("expires_at")
    if expires_at and _parse_dt(expires_at) and _parse_dt(expires_at) < datetime.utcnow():
        return {"ok": False, "message": "Invite expired"}
    if invite.get("used_at") and not _to_bool(invite.get("multi_use")):
        return {"ok": False, "message": "Invite already used"}
    return {
        "ok": True,
        "full_name": invite.get("full_name") or "",
        "role": ROLE_TECH,
        "expires_at": invite.get("expires_at") or "",
    }


@app.post("/auth/complete-invite")
def auth_complete_invite(payload: InviteCompletePayload) -> Dict[str, Any]:
    if not INVITES_ENABLED:
        raise HTTPException(status_code=403, detail="Invites disabled")
    tables = db.read_all()
    invite = next((i for i in tables.get("Invites", []) if i.get("token") == payload.token), None)
    if not invite:
        raise HTTPException(status_code=400, detail="Invite not found")
    expires_at = invite.get("expires_at")
    if expires_at and _parse_dt(expires_at) and _parse_dt(expires_at) < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invite expired")
    if invite.get("used_at") and not _to_bool(invite.get("multi_use")):
        raise HTTPException(status_code=400, detail="Invite already used")

    username = payload.username.strip()
    if not username:
        raise HTTPException(status_code=400, detail="Username required")
    users = tables.get("Users", [])
    if any(str(u.get("username") or "").strip().lower() == username.lower() for u in users):
        raise HTTPException(status_code=409, detail="Username already taken")

    full_name = _normalize_name(invite.get("full_name") or payload.full_name or payload.username)
    now = datetime.utcnow().isoformat()
    user_row = {
        "user_id": uuid.uuid4().hex,
        "full_name": full_name,
        "username": username,
        "phone": "",
        "password_hash": hash_password(payload.password),
        "role": ROLE_TECH,
        "is_active": True,
        "must_change_password": False,
        "created_at": now,
        "updated_at": now,
        "last_seen_at": "",
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Users"].append(user_row)
        if not _to_bool(invite.get("multi_use")):
            for row in tables.get("Invites", []):
                if row.get("token") == payload.token:
                    row["used_at"] = now
                    break

    db.with_write("auth_complete_invite", "auth", {"token": payload.token}, _write)
    session = create_session(db, user_row)
    return {
        "token": session.get("token"),
        "user": _user_payload(user_row),
        "must_change_password": _to_bool(user_row.get("must_change_password")),
    }


@app.get("/users")
def list_users() -> List[Dict[str, Any]]:
    tables = db.read_all()
    users = [
        u
        for u in tables.get("Users", [])
        if u.get("full_name") and _to_bool(u.get("is_active")) is not False
    ]
    users.sort(key=lambda u: str(u.get("full_name") or ""))
    return [
        {"id": u.get("user_id"), "full_name": u.get("full_name"), "phone": u.get("phone") or ""}
        for u in users
    ]


@app.post("/admin/users")
def admin_upsert_user(
    payload: AdminUserPayload,
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    full_name = _normalize_name(payload.full_name)
    username = str(payload.username or "").strip()
    role = _normalize_role(payload.role) if payload.role is not None else ""
    if not full_name or not username:
        raise HTTPException(status_code=400, detail="full_name and username required")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        users = tables.get("Users", [])
        now = datetime.utcnow().isoformat()
        existing = next(
            (
                u
                for u in users
                if str(u.get("username") or "").strip().lower() == username.lower()
                or _normalize_name(u.get("full_name")).lower() == full_name.lower()
            ),
            None,
        )
        if existing:
            existing["full_name"] = full_name
            existing["username"] = username
            if role:
                existing["role"] = role
            if payload.password:
                existing["password_hash"] = hash_password(payload.password)
                existing["must_change_password"] = False
            existing["is_active"] = True
            existing["updated_at"] = now
            return existing
        if not payload.password:
            raise HTTPException(status_code=400, detail="password required for new user")
        user_row = {
            "user_id": uuid.uuid4().hex,
            "full_name": full_name,
            "username": username,
            "phone": "",
            "role": role or ROLE_TECH,
            "password_hash": hash_password(payload.password),
            "is_active": True,
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
            "last_seen_at": "",
        }
        users.append(user_row)
        return user_row

    user = db.with_write("admin_upsert_user", "admin", {"username": username}, _write)
    return {"user": _user_payload(user)}


@app.post("/admin/users/delete")
def admin_delete_user(
    payload: AdminUserDeletePayload,
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    target_name = _normalize_name(payload.full_name)
    if not target_name:
        raise HTTPException(status_code=400, detail="full_name required")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        users = tables.get("Users", [])
        now = datetime.utcnow().isoformat()
        removed = 0
        for user in users:
            if _normalize_name(user.get("full_name")).lower() == target_name.lower():
                user["is_active"] = False
                user["updated_at"] = now
                removed += 1
        return {"removed": removed}

    result = db.with_write("admin_delete_user", "admin", {"full_name": target_name}, _write)
    return result


@app.post("/admin/sync-reference-data")
def admin_sync_reference_data(
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    source_path = settings.data_dir / "\u0421\u041e\u0428 \u041c\u0438\u043d\u0441\u043a\u0430\u044f \u0421\u043f\u0438\u0441\u043e\u043a \u0441\u0438\u0441\u0442\u0435\u043c.xlsx"
    if not source_path.exists():
        raise HTTPException(status_code=404, detail=f"Reference Excel not found at {source_path}")
    try:
        return sync_reference_data(db, source_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Reference sync failed: {exc}") from exc


@app.get("/reference/systems")
def reference_systems() -> List[Dict[str, Any]]:
    tables = db.read_all()
    systems = [s for s in tables.get("Systems", []) if s.get("unz")]
    if not systems:
        source_path = settings.data_dir / "СОШ Минская Список систем.xlsx"
        if source_path.exists():
            try:
                sync_reference_data(db, source_path)
            except Exception:
                pass
            tables = db.read_all()
            systems = [s for s in tables.get("Systems", []) if s.get("unz")]
    systems.sort(key=lambda s: str(s.get("unz") or ""))
    return [{"id": s.get("system_id"), "unz": s.get("unz"), "name": s.get("name") or ""} for s in systems]


@app.get("/reference/users")
def reference_users(role: Optional[str] = None) -> List[Dict[str, Any]]:
    tables = db.read_all()
    normalized_role = _normalize_role(role) if role else None
    users = [
        u
        for u in tables.get("Users", [])
        if u.get("full_name") and _to_bool(u.get("is_active")) is not False
    ]
    if normalized_role:
        users = [u for u in users if _normalize_role(u.get("role")) == normalized_role]
        if normalized_role == ROLE_PROCUREMENT_AUTHOR:
            users = [
                u
                for u in users
                if _normalize_name(u.get("full_name")) not in EXECUTORS
                and _normalize_role(u.get("role")) != ROLE_TASK_EXECUTOR
                and str(u.get("username") or "").strip().lower() != "admin"
            ]
    if not users:
        source_path = settings.data_dir / "СОШ Минская Список систем.xlsx"
        if source_path.exists():
            try:
                sync_reference_data(db, source_path)
            except Exception:
                pass
            tables = db.read_all()
            users = [u for u in tables.get("Users", []) if u.get("full_name")]
    users.sort(key=lambda u: str(u.get("full_name") or ""))
    return [
        {
            "id": u.get("user_id"),
            "full_name": u.get("full_name"),
            "phone": u.get("phone") or "",
            "role": u.get("role") or "",
            "username": u.get("username") or "",
            "last_seen_at": u.get("last_seen_at") or "",
        }
        for u in users
    ]


@app.get("/reference/procurement-responsibles")
def reference_procurement_responsibles() -> List[Dict[str, Any]]:
    users = reference_users(role=ROLE_PROCUREMENT_AUTHOR)
    return [
        {
            "id": u.get("id"),
            "full_name": u.get("full_name"),
            "phone": _normalize_phone(u.get("phone") or ""),
            "role": ROLE_PROCUREMENT_AUTHOR,
        }
        for u in users
    ]


@app.get("/reference/executors")
def reference_executors() -> List[str]:
    users = reference_users(role=ROLE_TASK_EXECUTOR)
    names = [_normalize_name(u.get("full_name")) for u in users]
    return [n for n in names if n]


@app.post("/projects")
def create_project(
    project_name: str = Form(...),
    object_name: Optional[str] = Form(None),
    emails: Optional[str] = Form(None),
    include_missing_price: bool = Form(False),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    project_id = str(uuid.uuid4())
    emails_list = _parse_emails(emails)
    created_by_name = _normalize_name(user.get("full_name")) if user else "admin"
    project_row = {
        "project_id": project_id,
        "project_name": project_name,
        "object_name": object_name or "",
        "created_at": datetime.utcnow().isoformat(),
        "source_files_json": json.dumps([], ensure_ascii=False),
        "emails_json": json.dumps(emails_list, ensure_ascii=False),
        "include_missing_price": bool(include_missing_price),
        "created_by_name": created_by_name,
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Projects"].append(project_row)

    db.with_write("create_project", "admin", {"project_id": project_id}, _write)
    return project_row


@app.get("/projects")
def list_projects(authorization: Optional[str] = Header(None)) -> List[Dict[str, Any]]:
    tables = db.read_all()
    user = get_optional_user(db, authorization)
    projects = tables["Projects"]
    if _is_tech_user(user):
        projects = [p for p in projects if _project_visible_to_user(p, user)]
    return projects


@app.get("/projects/{project_id}")
def get_project(project_id: str, authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    user = get_optional_user(db, authorization)
    if _is_tech_user(user) and not _project_visible_to_user(project, user):
        raise HTTPException(status_code=404, detail="Project not found")
    approval = _latest_approval(tables["Approvals"], project_id)
    project = dict(project)
    project["approval_status"] = approval.get("status") if approval else "Draft"
    project["approval_token"] = approval.get("token") if approval else None
    return project


@app.get("/projects/{project_id}/specs")
def list_specs(
    project_id: str,
    include_archived: bool = False,
    authorization: Optional[str] = Header(None),
) -> List[Dict[str, Any]]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    user = get_optional_user(db, authorization)
    if _is_tech_user(user) and not _project_visible_to_user(project, user):
        raise HTTPException(status_code=404, detail="Project not found")
    specs = [s for s in tables.get("Specs", []) if s.get("project_id") == project_id]
    if not include_archived:
        specs = [s for s in specs if _spec_visible_to_user(s, user)]
    return specs


@app.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    project_name: Optional[str] = Form(None),
    object_name: Optional[str] = Form(None),
    emails: Optional[str] = Form(None),
    include_missing_price: Optional[bool] = Form(None),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    emails_list = _parse_emails(emails) if emails is not None else None

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for proj in tables["Projects"]:
            if proj.get("project_id") != project_id:
                continue
            if project_name is not None and project_name.strip():
                proj["project_name"] = project_name.strip()
            if object_name is not None:
                proj["object_name"] = object_name.strip()
            if emails is not None:
                proj["emails_json"] = json.dumps(emails_list or [], ensure_ascii=False)
            if include_missing_price is not None:
                proj["include_missing_price"] = bool(include_missing_price)
            return proj
        raise HTTPException(status_code=404, detail="Project not found")

    updated = db.with_write("update_project", "admin", {"project_id": project_id}, _write)
    return updated


@app.post("/projects/{project_id}/specs")
def upload_spec(
    project_id: str,
    files: List[UploadFile] = File(...),
    system_unz: Optional[str] = Form(None),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if _is_tech_user(user) and not _project_visible_to_user(project, user):
        raise HTTPException(status_code=403, detail="Project access denied")
    system_name = ""
    if not system_unz:
        raise HTTPException(status_code=400, detail="system_unz required")
    normalized_unz = _normalize_name(system_unz)
    system_row = next(
        (s for s in tables.get("Systems", []) if _normalize_name(s.get("unz")).lower() == normalized_unz.lower()),
        None,
    )
    if not system_row:
        raise HTTPException(status_code=400, detail="system_unz not found")
    system_unz = system_row.get("unz") or system_unz
    system_name = system_row.get("name") or ""
    source_files = [file.filename for file in files]
    specs_rows, items, provenance, stats = _import_specs_for_project(
        project_id,
        files,
        system_unz=system_unz,
        system_name=system_name,
    )
    created_by_name = _normalize_name(user.get("full_name")) if user else "admin"
    for spec_row in specs_rows:
        spec_row["created_by_name"] = created_by_name

    def _write(tables: Dict[str, Any]) -> None:
        for proj in tables["Projects"]:
            if proj.get("project_id") == project_id:
                existing_files = json.loads(proj.get("source_files_json") or "[]")
                proj["source_files_json"] = json.dumps(
                    list({*existing_files, *source_files}), ensure_ascii=False
                )
        tables["Specs"].extend(specs_rows)
        tables["Items"].extend(items)
        tables["ItemFieldProvenance"].extend(provenance)

    db.with_write(
        "upload_spec",
        "admin",
        {"project_id": project_id, "files": source_files, "specs": [s["spec_id"] for s in specs_rows]},
        _write,
    )
    return {"project_id": project_id, "stats": stats, "specs": specs_rows}


@app.patch("/specs/{spec_id}")
def update_spec(
    spec_id: str,
    spec_name: str = Form(...),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for spec in tables.get("Specs", []):
            if spec.get("spec_id") == spec_id:
                spec["spec_name"] = spec_name.strip()
                return spec
        raise HTTPException(status_code=404, detail="Spec not found")

    updated = db.with_write("update_spec", "admin", {"spec_id": spec_id}, _write)
    return updated


@app.post("/specs/{spec_id}/archive")
def archive_spec(spec_id: str, user: Optional[Dict[str, Any]] = Depends(user_required)) -> Dict[str, Any]:
    if not _is_admin_user(user):
        raise HTTPException(status_code=403, detail="Forbidden")
    now = datetime.utcnow().isoformat()
    actor = _normalize_name(user.get("full_name")) or str(user.get("username") or "admin")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for spec in tables.get("Specs", []):
            if spec.get("spec_id") == spec_id:
                spec["archived_at"] = now
                spec["archived_by"] = actor
                return spec
        raise HTTPException(status_code=404, detail="Spec not found")

    updated = db.with_write("archive_spec", actor, {"spec_id": spec_id}, _write)
    return updated


@app.post("/specs/{spec_id}/restore")
def restore_spec(spec_id: str, user: Optional[Dict[str, Any]] = Depends(user_required)) -> Dict[str, Any]:
    if not _is_admin_user(user):
        raise HTTPException(status_code=403, detail="Forbidden")
    actor = _normalize_name(user.get("full_name")) or str(user.get("username") or "admin")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for spec in tables.get("Specs", []):
            if spec.get("spec_id") == spec_id:
                spec["archived_at"] = ""
                spec["archived_by"] = ""
                return spec
        raise HTTPException(status_code=404, detail="Spec not found")

    updated = db.with_write("restore_spec", actor, {"spec_id": spec_id}, _write)
    return updated


@app.delete("/projects/{project_id}/specs/{spec_id}")
def delete_spec(project_id: str, spec_id: str, _: None = Depends(admin_required)) -> Dict[str, Any]:
    tables = db.read_all()
    spec = next((s for s in tables.get("Specs", []) if s.get("spec_id") == spec_id), None)
    if not spec or spec.get("project_id") != project_id:
        raise HTTPException(status_code=404, detail="Spec not found")

    def _write(tables: Dict[str, Any]) -> None:
        items = [i for i in tables["Items"] if i.get("spec_id") == spec_id]
        item_ids = {i.get("item_id") for i in items}
        tables["Items"] = [i for i in tables["Items"] if i.get("spec_id") != spec_id]
        tables["Procurement"] = [p for p in tables["Procurement"] if p.get("item_id") not in item_ids]
        tables["ItemFieldProvenance"] = [
            pr
            for pr in tables.get("ItemFieldProvenance", [])
            if pr.get("item_id") not in item_ids and pr.get("spec_id") != spec_id
        ]
        tables["Specs"] = [s for s in tables.get("Specs", []) if s.get("spec_id") != spec_id]
        for proj in tables["Projects"]:
            if proj.get("project_id") == project_id:
                files = [
                    s.get("source_file")
                    for s in tables.get("Specs", [])
                    if s.get("project_id") == project_id and s.get("source_file")
                ]
                proj["source_files_json"] = json.dumps(files, ensure_ascii=False)

    db.with_write("delete_spec", "admin", {"project_id": project_id, "spec_id": spec_id}, _write)

    stored_path = Path(spec.get("stored_path") or "")
    if stored_path.exists():
        trash_base = settings.trash_dir / project_id / spec_id
        trash_base.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(stored_path), str(trash_base / stored_path.name))
        except shutil.Error:
            pass
    return {"status": "deleted"}


@app.delete("/projects/{project_id}")
def delete_project(project_id: str, _: None = Depends(admin_required)) -> Dict[str, Any]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    project_name = project.get("project_name") or project_id

    def _write(tables: Dict[str, Any]) -> None:
        items = [i for i in tables["Items"] if i.get("project_id") == project_id]
        item_ids = {i.get("item_id") for i in items}
        spec_ids = {s.get("spec_id") for s in tables.get("Specs", []) if s.get("project_id") == project_id}
        tables["Projects"] = [p for p in tables["Projects"] if p.get("project_id") != project_id]
        tables["Items"] = [i for i in tables["Items"] if i.get("project_id") != project_id]
        tables["Procurement"] = [p for p in tables["Procurement"] if p.get("item_id") not in item_ids]
        tables["Approvals"] = [a for a in tables["Approvals"] if a.get("project_id") != project_id]
        tables["Tasks"] = [t for t in tables["Tasks"] if t.get("project_id") != project_id]
        tables["Specs"] = [s for s in tables.get("Specs", []) if s.get("project_id") != project_id]
        tables["ItemFieldProvenance"] = [
            pr
            for pr in tables.get("ItemFieldProvenance", [])
            if pr.get("item_id") not in item_ids and pr.get("spec_id") not in spec_ids
        ]

    db.with_write("delete_project", "admin", {"project_id": project_id}, _write)

    trash_base = settings.trash_dir / project_id
    trash_base.mkdir(parents=True, exist_ok=True)
    uploads_dir = settings.uploads_dir / project_id
    if uploads_dir.exists():
        try:
            shutil.move(str(uploads_dir), str(trash_base / "uploads"))
        except shutil.Error:
            pass
    exports_dir = settings.exports_dir
    export_target = trash_base / "exports"
    export_target.mkdir(parents=True, exist_ok=True)
    for file in exports_dir.glob("*.xlsx"):
        if project_name in file.name:
            try:
                shutil.move(str(file), str(export_target / file.name))
            except shutil.Error:
                pass
    return {"status": "deleted"}


@app.get("/projects/{project_id}/summary")
def project_summary(
    project_id: str,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    tables = db.read_all()
    user = get_optional_user(db, authorization)
    project = next((p for p in tables.get("Projects", []) if p.get("project_id") == project_id), None)
    if not project or (_is_tech_user(user) and not _project_visible_to_user(project, user)):
        raise HTTPException(status_code=404, detail="Project not found")
    items = [i for i in tables["Items"] if i.get("project_id") == project_id]
    joined = _join_items_procurement(items, tables["Procurement"], tables.get("Specs", []))
    total = len(joined)
    purchased = len([i for i in joined if i.get("purchased")])
    missing_price = len([i for i in joined if i.get("purchased") and (i.get("price") in [None, ""])])
    not_purchased = total - purchased
    approval = _latest_approval(tables["Approvals"], project_id)
    return {
        "total": total,
        "purchased": purchased,
        "missing_price": missing_price,
        "not_purchased": not_purchased,
        "approval_status": approval.get("status") if approval else "Draft",
    }


def _import_specs_for_project(
    project_id: str,
    files: List[UploadFile],
    system_unz: Optional[str] = None,
    system_name: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    specs_rows: List[Dict[str, Any]] = []
    items: List[Dict[str, Any]] = []
    provenance: List[Dict[str, Any]] = []
    stats = {"items": 0, "sections": 0, "continuations": 0, "item_without_pos": 0}
    for file in files:
        content = file.file.read()
        if not content:
            continue
        suffix = Path(file.filename).suffix.lower()
        if suffix not in [".xlsx", ".xlsm", ".xltx", ".xltm", ".pdf"]:
            raise HTTPException(
                status_code=400,
                detail="Файл спецификации должен быть .xlsx или .pdf.",
            )
        spec_id = str(uuid.uuid4())
        spec_name = Path(file.filename).stem
        stored_path = _store_spec_file(project_id, spec_id, file.filename, content)
        file_hash = _hash_bytes(content)
        spec_row = {
            "spec_id": spec_id,
            "project_id": project_id,
            "spec_name": spec_name,
            "system_unz": system_unz or "",
            "system_name": system_name or "",
            "source_file": file.filename,
            "stored_path": str(stored_path),
            "imported_at": datetime.utcnow().isoformat(),
            "hash": file_hash,
            "archived_at": "",
            "archived_by": "",
        }
        specs_rows.append(spec_row)
        try:
            if suffix == ".pdf":
                rows, pdf_stats, _warnings = parse_raw_pdf(content)
                parsed_items, parsed_stats = parse_ready_rows(rows, file.filename)
                parsed_stats.sections += pdf_stats.sections
                parsed_stats.continuations += pdf_stats.continuations
            else:
                parsed_items, parsed_stats = parse_spec(content, file.filename)
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Файл спецификации поврежден или не является .xlsx.")
        stats["items"] += parsed_stats.items
        stats["sections"] += parsed_stats.sections
        stats["continuations"] += parsed_stats.continuations
        stats["item_without_pos"] += parsed_stats.item_without_pos
        for item in parsed_items:
            item_id = str(uuid.uuid4())
            field_headers = item.pop("field_headers", {})
            item["item_id"] = item_id
            item["project_id"] = project_id
            item["spec_id"] = spec_id
            item["created_at"] = datetime.utcnow().isoformat()
            item["normalized_key"] = normalized_key(
                item.get("name") or "",
                item.get("type_mark") or "",
                item.get("vendor") or "",
                item.get("unit") or "",
            )
            items.append(item)
            for field in ["name", "manufacturer", "article"]:
                raw = item.get(field)
                if raw is None or str(raw).strip() == "":
                    continue
                provenance.append(
                    {
                        "prov_id": str(uuid.uuid4()),
                        "item_id": item_id,
                        "field_name": field,
                        "spec_id": spec_id,
                        "source_file": item.get("source_file"),
                        "source_sheet": item.get("source_sheet"),
                        "source_row": item.get("source_row_start"),
                        "source_col_header": field_headers.get(field, ""),
                        "raw_value": raw,
                    }
                )
    return specs_rows, items, provenance, stats


@app.post("/import")
def import_specs(
    files: List[UploadFile] = File(...),
    project_id: Optional[str] = Form(None),
    project_name: Optional[str] = Form(None),
    emails: Optional[str] = Form(None),
    include_missing_price: bool = Form(False),
    system_unz: Optional[str] = Form(None),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    tables = db.read_all()
    is_new_project = False
    if project_id:
        project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        if _is_tech_user(user) and not _project_visible_to_user(project, user):
            raise HTTPException(status_code=403, detail="Project access denied")
        project_name = project.get("project_name")
    else:
        project_id = str(uuid.uuid4())
        if not project_name:
            project_name = Path(files[0].filename).stem
        is_new_project = True
    created_by_name = _normalize_name(user.get("full_name")) if user else "admin"
    emails_list = _parse_emails(emails)
    source_files = [file.filename for file in files]
    system_name = ""
    if system_unz:
        normalized_unz = _normalize_name(system_unz)
        system_row = next(
            (s for s in tables.get("Systems", []) if _normalize_name(s.get("unz")).lower() == normalized_unz.lower()),
            None,
        )
        if not system_row:
            raise HTTPException(status_code=400, detail="system_unz not found")
        system_unz = system_row.get("unz") or system_unz
        system_name = system_row.get("name") or ""
    specs_rows, items, provenance, stats = _import_specs_for_project(
        project_id,
        files,
        system_unz=system_unz,
        system_name=system_name,
    )
    for spec_row in specs_rows:
        spec_row["created_by_name"] = created_by_name
    project_row = {
        "project_id": project_id,
        "project_name": project_name,
        "created_at": datetime.utcnow().isoformat(),
        "source_files_json": json.dumps(source_files, ensure_ascii=False),
        "emails_json": json.dumps(emails_list, ensure_ascii=False),
        "include_missing_price": bool(include_missing_price),
        "created_by_name": created_by_name,
    }

    def _write(tables: Dict[str, Any]) -> None:
        if is_new_project:
            tables["Projects"].append(project_row)
        else:
            for proj in tables["Projects"]:
                if proj.get("project_id") == project_id:
                    existing_files = json.loads(proj.get("source_files_json") or "[]")
                    proj["source_files_json"] = json.dumps(
                        list({*existing_files, *source_files}), ensure_ascii=False
                    )
        tables["Specs"].extend(specs_rows)
        tables["Items"].extend(items)
        tables["ItemFieldProvenance"].extend(provenance)

    db.with_write(
        "import_specs",
        "admin",
        {"project_id": project_id, "files": source_files, "specs": [s["spec_id"] for s in specs_rows]},
        _write,
    )
    return {"project_id": project_id, "project_name": project_name, "stats": stats, "specs": specs_rows}


@app.get("/items")
def list_items(
    project_id: Optional[str] = None,
    spec_id: Optional[str] = None,
    q: Optional[str] = None,
    manufacturer: Optional[str] = None,
    article: Optional[str] = None,
    purchased: Optional[bool] = None,
    missing_price: Optional[bool] = None,
    has_comment: Optional[bool] = None,
    has_note: Optional[bool] = None,
    supplier: Optional[str] = None,
    section: Optional[str] = None,
    sort: Optional[str] = None,
    order: str = "asc",
    limit: int = 50,
    offset: int = 0,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    tables = db.read_all()
    items = tables["Items"]
    specs = tables.get("Specs", [])
    user = get_optional_user(db, authorization)
    if _is_tech_user(user):
        visible_projects = {p.get("project_id") for p in tables.get("Projects", []) if _project_visible_to_user(p, user)}
        visible_specs = {s.get("spec_id") for s in specs if _spec_visible_to_user(s, user)}
        items = [
            i
            for i in items
            if (not i.get("project_id") or i.get("project_id") in visible_projects)
            and (not i.get("spec_id") or i.get("spec_id") in visible_specs)
        ]
    if project_id:
        items = [i for i in items if i.get("project_id") == project_id]
    joined = _join_items_procurement(items, tables["Procurement"], specs)
    filtered = _filter_items(
        joined, q, spec_id, manufacturer, article, purchased, missing_price, has_comment, has_note, supplier, section
    )
    sorted_items = _sort_items(filtered, sort, order)
    total = len(sorted_items)
    paged = []
    for row in sorted_items[offset : offset + limit]:
        row = dict(row)
        row["qty"] = _normalize_number(row.get("qty"))
        row["purchased_qty"] = _normalize_number(row.get("purchased_qty"))
        row["not_purchased_qty"] = _normalize_number(row.get("not_purchased_qty"))
        paged.append(row)
    sections = sorted({str(i.get("section") or "") for i in joined if i.get("section")})
    manufacturers = sorted({str(i.get("manufacturer") or "") for i in joined if i.get("manufacturer")})
    return {
        "items": paged,
        "total": total,
        "limit": limit,
        "offset": offset,
        "sections": sections,
        "manufacturers": manufacturers,
    }


@app.get("/request-base")
def request_base(
    project_id: Optional[str] = None,
    spec_id: Optional[str] = None,
    q: Optional[str] = None,
    manufacturer: Optional[str] = None,
    article: Optional[str] = None,
    request_type: Optional[str] = None,
    system_unz: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    if request_type and request_type not in ["spec", "manual"]:
        raise HTTPException(status_code=400, detail="request_type must be spec or manual")
    rows = _build_request_base_rows(
        tables,
        project_id,
        spec_id,
        q,
        manufacturer,
        article,
        request_type,
        system_unz,
    )
    total = len(rows)
    paged = rows[offset : offset + limit]
    return {"items": paged, "total": total, "limit": limit, "offset": offset}


@app.get("/supply-report")
def get_supply_report(
    project_id: str,
    request_type: str,
    spec_id: Optional[str] = None,
    system_unz: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    if request_type not in ["spec", "manual"]:
        raise HTTPException(status_code=400, detail="request_type must be spec or manual")
    tables = db.read_all()
    report = _find_supply_report(tables, project_id, request_type, spec_id, system_unz)
    report_id = report.get("report_id") if report else ""
    rows = _build_request_base_rows(
        tables,
        project_id,
        spec_id,
        None,
        None,
        None,
        request_type,
        system_unz,
        request_type != "spec",
    )
    report_items = [r for r in tables.get("SupplyReportItems", []) if r.get("report_id") == report_id]
    report_items_map = {str(r.get("item_key") or ""): r for r in report_items if r.get("item_key")}
    docs_map: Dict[str, List[Dict[str, Any]]] = {}
    for doc in tables.get("SupplyReportDocs", []):
        rid = str(doc.get("report_item_id") or "")
        if rid:
            docs_map.setdefault(rid, []).append({"doc_id": doc.get("doc_id"), "name": doc.get("name")})
    items = []
    for row in rows:
        key = str(row.get("key") or "")
        saved = report_items_map.get(key)
        merged = dict(row)
        if merged.get("qty") in (None, ""):
            merged["qty"] = merged.get("spec_qty")
        if saved:
            merged["report_item_id"] = saved.get("report_item_id")
            merged["pos"] = saved.get("pos") or merged.get("pos")
            merged["name"] = saved.get("name") or merged.get("name")
            merged["type_mark"] = saved.get("type_mark") or merged.get("type_mark")
            merged["code"] = saved.get("code") or merged.get("code")
            merged["manufacturer"] = saved.get("manufacturer") or merged.get("manufacturer")
            merged["unit"] = saved.get("unit") or merged.get("unit")
            merged["qty"] = saved.get("qty") if saved.get("qty") not in (None, "") else merged.get("qty")
            merged["actual_shipped"] = (
                saved.get("actual_shipped")
                if saved.get("actual_shipped") not in (None, "")
                else merged.get("actual_shipped")
            )
            merged["note"] = saved.get("note") or merged.get("note")
            merged["doc_note"] = saved.get("doc_note") or ""
            merged["documents"] = docs_map.get(str(saved.get("report_item_id") or ""), [])
        else:
            merged["report_item_id"] = ""
            merged["doc_note"] = ""
            merged["actual_shipped"] = merged.get("actual_shipped")
            merged["documents"] = []
        items.append(merged)
    return {"report_id": report_id, "items": items}


@app.post("/supply-report/save")
def save_supply_report(
    payload: SupplyReportSavePayload,
    authorization: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    if payload.request_type not in ["spec", "manual"]:
        raise HTTPException(status_code=400, detail="request_type must be spec or manual")
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        report = _find_supply_report(
            tables, payload.project_id, payload.request_type, payload.spec_id, payload.system_unz
        )
        if report is None:
            report = {
                "report_id": str(uuid.uuid4()),
                "project_id": payload.project_id,
                "request_type": payload.request_type,
                "spec_id": payload.spec_id or "",
                "system_unz": payload.system_unz or "",
                "system_name": payload.system_name or "",
                "created_at": now,
                "updated_at": now,
                "created_by_name": "",
            }
            tables.setdefault("SupplyReports", []).append(report)
        else:
            report["updated_at"] = now
            if payload.system_name:
                report["system_name"] = payload.system_name

        report_id = report.get("report_id")
        items = tables.setdefault("SupplyReportItems", [])
        existing_map: Dict[str, Dict[str, Any]] = {}
        for row in items:
            if row.get("report_id") == report_id and row.get("item_key"):
                existing_map[str(row.get("item_key"))] = row

        for item in payload.items:
            key = str(item.item_key or "").strip()
            if not key:
                continue
            row = existing_map.get(key)
            if row is None:
                row = {
                    "report_item_id": str(uuid.uuid4()),
                    "report_id": report_id,
                    "item_key": key,
                    "source_item_id": item.source_item_id or "",
                }
                items.append(row)
                existing_map[key] = row
            row["pos"] = item.pos or row.get("pos") or ""
            row["name"] = item.name or row.get("name") or ""
            row["type_mark"] = item.type_mark or row.get("type_mark") or ""
            row["code"] = item.code or row.get("code") or ""
            row["manufacturer"] = item.manufacturer or row.get("manufacturer") or ""
            row["unit"] = item.unit or row.get("unit") or ""
            row["qty"] = item.qty if item.qty is not None else row.get("qty")
            row["actual_shipped"] = (
                item.actual_shipped if item.actual_shipped is not None else row.get("actual_shipped")
            )
            row["note"] = item.note if item.note is not None else row.get("note")
            row["doc_note"] = item.doc_note if item.doc_note is not None else row.get("doc_note")
            row["updated_at"] = now

        return {"report_id": report_id}

    result = db.with_write("supply_report_save", "user", payload.dict(), _write)
    return result


@app.post("/supply-report/{report_id}/items/{report_item_id}/documents")
def upload_supply_report_documents(
    report_id: str,
    report_item_id: str,
    files: List[UploadFile] = File(...),
    authorization: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    report_item = next(
        (
            r
            for r in tables.get("SupplyReportItems", [])
            if str(r.get("report_item_id") or "") == report_item_id
            and str(r.get("report_id") or "") == report_id
        ),
        None,
    )
    if report_item is None:
        raise HTTPException(status_code=404, detail="Report item not found")
    attachments = _store_supply_report_files(report_id, report_item_id, files)
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        docs = tables.setdefault("SupplyReportDocs", [])
        for doc in attachments:
            docs.append(
                {
                    "doc_id": doc.get("doc_id"),
                    "report_item_id": report_item_id,
                    "name": doc.get("name"),
                    "path": doc.get("path"),
                    "uploaded_at": now,
                }
            )
        return {"documents": [{"doc_id": d.get("doc_id"), "name": d.get("name")} for d in attachments]}

    return db.with_write(
        "supply_report_upload_docs",
        "user",
        {"report_id": report_id, "report_item_id": report_item_id},
        _write,
    )


@app.get("/supply-report/documents/{doc_id}")
def download_supply_report_document(
    doc_id: str,
    authorization: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> FileResponse:
    tables = db.read_all()
    match = next((d for d in tables.get("SupplyReportDocs", []) if d.get("doc_id") == doc_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Document not found")
    stored_path = Path(match.get("path") or "")
    if not stored_path.exists():
        raise HTTPException(status_code=404, detail="Document file not found")
    filename = match.get("name") or stored_path.name
    return FileResponse(stored_path, filename=filename)


@app.delete("/supply-report/documents/{doc_id}")
def delete_supply_report_document(
    doc_id: str,
    authorization: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        docs = tables.get("SupplyReportDocs", [])
        idx = next((i for i, d in enumerate(docs) if d.get("doc_id") == doc_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Document not found")
        row = docs.pop(idx)
        stored_path = Path(row.get("path") or "")
        if stored_path.exists():
            try:
                stored_path.unlink()
            except OSError:
                pass
        return {"status": "ok"}

    return db.with_write(
        "supply_report_delete_doc",
        "user",
        {"doc_id": doc_id},
        _write,
    )


def _build_request_base_rows(
    tables: Dict[str, List[Dict[str, Any]]],
    project_id: Optional[str],
    spec_id: Optional[str],
    q: Optional[str],
    manufacturer: Optional[str],
    article: Optional[str],
    request_type: Optional[str] = None,
    system_unz: Optional[str] = None,
    aggregate: bool = True,
) -> List[Dict[str, Any]]:
    # Do not restrict base registry by role; everyone sees full base.
    items = tables["Items"]
    specs = tables.get("Specs", [])
    if request_type == "manual":
        items = []
    if project_id:
        items = [i for i in items if i.get("project_id") == project_id]
    if spec_id:
        items = [i for i in items if i.get("spec_id") == spec_id]
    if system_unz and request_type != "manual":
        system_norm = _normalize_name(system_unz).lower()
        allowed_specs = {
            s.get("spec_id")
            for s in specs
            if _normalize_name(s.get("system_unz")).lower() == system_norm
            or _normalize_name(s.get("system_name")).lower() == system_norm
        }
        if allowed_specs:
            items = [i for i in items if i.get("spec_id") in allowed_specs]
    joined = _join_items_procurement(items, tables["Procurement"], tables.get("Specs", []))
    filtered = _filter_items(joined, q, spec_id, manufacturer, article, None, None, None, None, None, None)

    aggregated: Dict[str, Dict[str, Any]] = {}
    item_entry_key: Dict[str, str] = {}
    if aggregate:
        for item in filtered:
            key = _request_match_key(item)
            entry = aggregated.get(key)
            if entry is None:
                entry = {
                    "key": key,
                    "pos": item.get("pos"),
                    "name": item.get("name"),
                    "type_mark": item.get("type_mark"),
                    "code": item.get("code"),
                    "vendor": item.get("vendor") or item.get("manufacturer"),
                    "manufacturer": item.get("manufacturer"),
                    "article": item.get("article"),
                    "unit": item.get("unit"),
                    "note": item.get("note") or item.get("extra_lines") or "",
                    "is_section": _to_bool(item.get("is_section")),
                    "sort_key": item.get("source_row_start") or 0,
                    "spec_qty": 0.0,
                    "requested_qty": 0.0,
                    "purchased_qty": 0.0,
                    "not_purchased_qty": 0.0,
                }
                aggregated[key] = entry
            item_id = str(item.get("item_id") or "").strip()
            if item_id:
                item_entry_key[item_id] = key
            try:
                entry["spec_qty"] += float(item.get("qty") or 0)
            except (TypeError, ValueError):
                pass
            if item.get("source_row_start"):
                try:
                    entry["sort_key"] = min(entry.get("sort_key") or 0, int(item.get("source_row_start")))
                except (TypeError, ValueError):
                    pass
            if _to_bool(item.get("is_section")):
                entry["is_section"] = True
            if not entry.get("vendor") and (item.get("vendor") or item.get("manufacturer")):
                entry["vendor"] = item.get("vendor") or item.get("manufacturer")
            if not entry.get("note") and (item.get("note") or item.get("extra_lines")):
                entry["note"] = item.get("note") or item.get("extra_lines") or ""

    req_map = {r.get("request_id"): r for r in tables.get("Requests", [])}
    item_map = {i.get("item_id"): i for i in tables.get("Items", [])}
    task_status_map: Dict[str, str] = {}
    for task in tables.get("Tasks", []):
        if task.get("type") != "purchase_request":
            continue
        rid = task.get("request_id")
        if not rid:
            continue
        status = TASK_STATUS_UNASSIGNED
        if task.get("status") == TASK_STATUS_DONE or task.get("done_at"):
            status = TASK_STATUS_DONE
        elif task.get("executor_name") or task.get("assignee"):
            status = TASK_STATUS_IN_PROGRESS
        current = task_status_map.get(rid)
        if current == TASK_STATUS_DONE:
            continue
        if status == TASK_STATUS_DONE:
            task_status_map[rid] = status
        elif status == TASK_STATUS_IN_PROGRESS and current != TASK_STATUS_IN_PROGRESS:
            task_status_map[rid] = status
        elif current is None:
            task_status_map[rid] = status
    allowed_item_ids = {i.get("item_id") for i in items} if spec_id and request_type != "manual" else None
    system_filter = _normalize_name(system_unz).lower()
    item_totals: Dict[str, Dict[str, float]] = {}
    for req_item in tables.get("RequestItems", []):
        req = req_map.get(req_item.get("request_id"))
        if not req or _to_bool(req.get("is_deleted")):
            continue
        if req.get("status") in ["deleted"]:
            continue
        if request_type and req.get("type") != request_type:
            continue
        if system_filter:
            row_system_unz = _normalize_name(req.get("system_unz")).lower()
            row_system_name = _normalize_name(req.get("system_name")).lower()
            if row_system_unz != system_filter and row_system_name != system_filter:
                continue
        if project_id and req.get("project_id") != project_id:
            continue
        if allowed_item_ids is not None:
            source_id = req_item.get("source_item_id")
            if not source_id or source_id not in allowed_item_ids:
                continue
        state = req_item.get("state") or "in_request"
        if state == "cancelled":
            continue
        base_item = item_map.get(req_item.get("source_item_id"))
        hydrated = {
            "name": req_item.get("name") or (base_item.get("name") if base_item else ""),
            "type_mark": req_item.get("type_mark") or (base_item.get("type_mark") if base_item else ""),
            "manufacturer": req_item.get("manufacturer") or (base_item.get("manufacturer") if base_item else ""),
            "article": req_item.get("article") or (base_item.get("article") if base_item else ""),
            "unit": req_item.get("unit") or (base_item.get("unit") if base_item else ""),
            "code": req_item.get("code") or (base_item.get("code") if base_item else ""),
            "vendor": (base_item.get("vendor") if base_item else "")
            or (base_item.get("manufacturer") if base_item else ""),
            "note": (base_item.get("note") if base_item else "")
            or (base_item.get("extra_lines") if base_item else ""),
            "normalized_key": base_item.get("normalized_key") if base_item else "",
        }
        source_id = str(req_item.get("source_item_id") or "").strip()
        requested = float(req_item.get("qty_request") or 0)
        purchased_actual = float(req_item.get("purchased_qty") or 0)
        task_status = task_status_map.get(req.get("request_id"))
        if not task_status:
            # Fallback: if executor assigned on request, treat as in-progress.
            if str(req.get("executor_name") or "").strip():
                task_status = TASK_STATUS_IN_PROGRESS
            else:
                task_status = TASK_STATUS_UNASSIGNED
        is_not_purchased = _to_bool(req_item.get("not_purchased"))
        if aggregate:
            key = item_entry_key.get(source_id) or _request_match_key(hydrated)
            entry = aggregated.get(key)
            if entry is None:
                entry = {
                    "key": key,
                    "pos": "",
                    "name": hydrated.get("name"),
                    "type_mark": hydrated.get("type_mark") or "",
                    "code": hydrated.get("code") or "",
                    "vendor": hydrated.get("vendor") or "",
                    "manufacturer": hydrated.get("manufacturer"),
                    "article": hydrated.get("article"),
                    "unit": hydrated.get("unit"),
                    "note": hydrated.get("note") or "",
                    "is_section": False,
                    "sort_key": 10**9,
                    "spec_qty": 0.0,
                    "requested_qty": 0.0,
                    "purchased_qty": 0.0,
                    "not_purchased_qty": 0.0,
                }
                aggregated[key] = entry
            if task_status == TASK_STATUS_DONE:
                if is_not_purchased:
                    entry["not_purchased_qty"] += requested
                else:
                    entry["purchased_qty"] += purchased_actual
            else:
                entry["requested_qty"] += requested
            if request_type == "manual":
                entry["spec_qty"] += requested
        else:
            if not source_id:
                continue
            totals = item_totals.setdefault(
                source_id,
                {"requested_qty": 0.0, "purchased_qty": 0.0, "not_purchased_qty": 0.0},
            )
            if task_status == TASK_STATUS_DONE:
                if is_not_purchased:
                    totals["not_purchased_qty"] += requested
                else:
                    totals["purchased_qty"] += purchased_actual
            else:
                totals["requested_qty"] += requested

    if aggregate:
        # "Не закуплено" = количество по спецификации минус закуплено минус в закупке,
        # но не меньше уже явно отмеченного "не закуплено".
        for entry in aggregated.values():
            explicit_not_purchased = float(entry.get("not_purchased_qty") or 0)
            try:
                spec_qty = float(entry.get("spec_qty") or 0)
            except (TypeError, ValueError):
                spec_qty = 0.0
            try:
                purchased_qty = float(entry.get("purchased_qty") or 0)
            except (TypeError, ValueError):
                purchased_qty = 0.0
            try:
                in_proc_qty = float(entry.get("requested_qty") or 0)
            except (TypeError, ValueError):
                in_proc_qty = 0.0
            remaining = max(spec_qty - purchased_qty - in_proc_qty - explicit_not_purchased, 0.0)
            entry["not_purchased_qty"] = explicit_not_purchased + remaining
            entry["spec_qty"] = _normalize_number(spec_qty)
            entry["requested_qty"] = _normalize_number(in_proc_qty)
            entry["purchased_qty"] = _normalize_number(purchased_qty)
            entry["not_purchased_qty"] = _normalize_number(entry.get("not_purchased_qty"))

        rows = list(aggregated.values())
    else:
        rows = []
        for item in filtered:
            item_id = str(item.get("item_id") or "").strip()
            totals = item_totals.get(item_id, {"requested_qty": 0.0, "purchased_qty": 0.0, "not_purchased_qty": 0.0})
            try:
                spec_qty = float(item.get("qty") or 0)
            except (TypeError, ValueError):
                spec_qty = 0.0
            purchased_qty = float(totals.get("purchased_qty") or 0)
            requested_qty = float(totals.get("requested_qty") or 0)
            explicit_not_purchased = float(totals.get("not_purchased_qty") or 0)
            remaining = max(spec_qty - purchased_qty - requested_qty - explicit_not_purchased, 0.0)
            not_purchased_qty = explicit_not_purchased + remaining
            rows.append(
                {
                    "key": item_id or _request_match_key(item),
                    "pos": item.get("pos"),
                    "name": item.get("name"),
                    "type_mark": item.get("type_mark"),
                    "code": item.get("code"),
                    "vendor": item.get("vendor") or item.get("manufacturer"),
                    "manufacturer": item.get("manufacturer"),
                    "article": item.get("article"),
                    "unit": item.get("unit"),
                    "note": item.get("note") or item.get("extra_lines") or "",
                    "is_section": _to_bool(item.get("is_section")),
                    "sort_key": item.get("source_row_start") or 0,
                    "spec_qty": _normalize_number(spec_qty),
                    "requested_qty": _normalize_number(requested_qty),
                    "purchased_qty": _normalize_number(purchased_qty),
                    "not_purchased_qty": _normalize_number(not_purchased_qty),
                }
            )
    def _request_base_sort_key(row: Dict[str, Any]) -> Any:
        sort_key = row.get("sort_key")
        try:
            sort_key_int = int(sort_key)
        except (TypeError, ValueError):
            sort_key_int = None
        if sort_key_int is not None and sort_key_int > 0:
            return (0, sort_key_int)
        return (1, _pos_sort_key(row.get("pos")))

    rows.sort(key=_request_base_sort_key)
    return rows


@app.get("/request-base/export")
def export_request_base(
    project_id: Optional[str] = None,
    spec_id: Optional[str] = None,
    q: Optional[str] = None,
    manufacturer: Optional[str] = None,
    article: Optional[str] = None,
    request_type: Optional[str] = None,
    system_unz: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> FileResponse:
    _ = (authorization, x_admin_password)
    tables = db.read_all()
    if request_type and request_type not in ["spec", "manual"]:
        raise HTTPException(status_code=400, detail="request_type must be spec or manual")
    rows = _build_request_base_rows(
        tables,
        project_id,
        spec_id,
        q,
        manufacturer,
        article,
        request_type,
        system_unz,
    )

    project_name = ""
    spec_name = ""
    if project_id:
        project = next((p for p in tables.get("Projects", []) if p.get("project_id") == project_id), None)
        project_name = project.get("project_name") if project else ""
    if spec_id:
        spec = next((s for s in tables.get("Specs", []) if s.get("spec_id") == spec_id), None)
        spec_name = spec.get("spec_name") if spec else ""

    if spec_name:
        base_name = f"База заявок {spec_name}"
    elif project_name:
        base_name = f"База заявок {project_name}"
    else:
        base_name = "База заявок"

    export_dir = settings.exports_dir / "request_base"
    export_dir.mkdir(parents=True, exist_ok=True)
    export_path = _unique_export_path(base_name, export_dir)

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "База заявок"
    ws.append(
        [
            "Позиция",
            "Наименование",
            "Тип/марка",
            "Код",
            "Производитель",
            "Артикул",
            "Ед.",
            "По спецификации",
            "Закуплено",
            "В закупке",
            "Не закуплено",
        ]
    )
    header_font = Font(bold=True)
    for col in range(1, 12):
        ws.cell(1, col).font = header_font
        ws.cell(1, col).alignment = Alignment(horizontal="center", vertical="center")

    for row in rows:
        is_section = _to_bool(row.get("is_section"))
        ws.append(
            [
                "" if is_section else row.get("pos") or "",
                row.get("name") or "",
                "" if is_section else row.get("type_mark") or "",
                "" if is_section else row.get("code") or "",
                "" if is_section else row.get("manufacturer") or "",
                "" if is_section else row.get("article") or "",
                "" if is_section else row.get("unit") or "",
                "" if is_section else row.get("spec_qty") or 0,
                "" if is_section else row.get("purchased_qty") or 0,
                "" if is_section else row.get("requested_qty") or 0,
                "" if is_section else row.get("not_purchased_qty") or 0,
            ]
        )

    try:
        for col_idx in range(1, 12):
            ws.column_dimensions[chr(64 + col_idx)].width = 18
    except Exception:
        pass

    wb.save(export_path)
    return FileResponse(export_path, filename=export_path.name)


@app.patch("/procurement/{item_id}")
def update_procurement(
    item_id: str,
    purchased: Optional[bool] = Form(None),
    price: Optional[str] = Form(None),
    currency: Optional[str] = Form(None),
    supplier: Optional[str] = Form(None),
    comment: Optional[str] = Form(None),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    item = next((i for i in tables["Items"] if i.get("item_id") == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        proc_list = tables["Procurement"]
        proc = next((p for p in proc_list if p.get("item_id") == item_id), None)
        if proc is None:
            proc = {
                "procurement_id": str(uuid.uuid4()),
                "item_id": item_id,
                "purchased": False,
                "price": None,
                "currency": "RUB",
                "supplier": "",
                "comment": "",
                "updated_at": datetime.utcnow().isoformat(),
            }
            proc_list.append(proc)
        if purchased is not None:
            proc["purchased"] = bool(purchased)
        if price is not None:
            try:
                proc["price"] = float(price) if str(price).strip() != "" else None
            except ValueError:
                proc["price"] = None
        if currency is not None:
            proc["currency"] = currency
        if supplier is not None:
            proc["supplier"] = supplier
        if comment is not None:
            proc["comment"] = comment
        proc["updated_at"] = datetime.utcnow().isoformat()
        return proc

    updated = db.with_write(
        "update_procurement",
        "admin",
        {"item_id": item_id, "purchased": purchased, "price": price},
        _write,
    )
    return updated


@app.get("/logs")
def list_logs(project_id: Optional[str] = None, item_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    tables = db.read_all()
    logs = tables["Logs"]
    if project_id:
        logs = [l for l in logs if project_id in str(l.get("payload_json") or "")]
    if item_id:
        logs = [l for l in logs if item_id in str(l.get("payload_json") or "")]
    return logs[-limit:]


@app.get("/items/{item_id}/provenance")
def item_provenance(item_id: str) -> List[Dict[str, Any]]:
    tables = db.read_all()
    prov = [p for p in tables.get("ItemFieldProvenance", []) if p.get("item_id") == item_id]
    spec_map = {s.get("spec_id"): s for s in tables.get("Specs", [])}
    item_map = {i.get("item_id"): i for i in tables.get("Items", [])}
    request_items_map: Dict[str, List[Dict[str, Any]]] = {}
    for ri in tables.get("RequestItems", []):
        rid = ri.get("request_id")
        if rid:
            request_items_map.setdefault(rid, []).append(ri)
    for row in prov:
        spec = spec_map.get(row.get("spec_id"))
        row["spec_name"] = spec.get("spec_name") if spec else ""
    return prov


@app.delete("/items/{item_id}")
def delete_item(item_id: str, _: None = Depends(admin_required)) -> Dict[str, Any]:
    tables = db.read_all()
    item = next((i for i in tables["Items"] if i.get("item_id") == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    def _write(tables: Dict[str, Any]) -> None:
        tables["Items"] = [i for i in tables["Items"] if i.get("item_id") != item_id]
        tables["Procurement"] = [p for p in tables["Procurement"] if p.get("item_id") != item_id]
        tables["ItemFieldProvenance"] = [
            pr for pr in tables.get("ItemFieldProvenance", []) if pr.get("item_id") != item_id
        ]

    db.with_write("delete_item", "admin", {"item_id": item_id}, _write)
    return {"status": "deleted"}


@app.post("/converter/preview")
def converter_preview(file: UploadFile = File(...)) -> Dict[str, Any]:
    content = file.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")
    validate_upload_size(content, settings.max_upload_bytes)
    suffix = ensure_allowed_suffix(file.filename or "", {".pdf", ".xlsx", ".xlsm"})
    file_id = str(uuid.uuid4())
    stored_path = settings.uploads_dir / "converter" / f"{file_id}{suffix}"
    stored_path.write_bytes(content)
    converter_cache[file_id] = {
        "filename": file.filename,
        "suffix": suffix,
        "path": str(stored_path),
    }

    try:
        if suffix == ".pdf":
            pages_meta = get_pdf_pages_meta(content)
            pages = [
                {
                    **page,
                    "image_url": f"/converter/file/{file_id}/page/{page['page_index']}.png",
                }
                for page in pages_meta
            ]
            suggested_areas, missing_pages, warnings = suggest_pdf_table_areas(content)
            return {
                "file_id": file_id,
                "pages": pages,
                "warnings": warnings,
                "suggested_areas": suggested_areas,
                "missing_pages": missing_pages,
            }
        preview, raw_rows = extract_raw_excel(content)
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="Файл поврежден или не является .xlsx.")
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    converter_cache[file_id].update(
        {
            "raw_rows": raw_rows,
            "raw_headers": preview.headers,
            "meta": preview.meta,
        }
    )
    return {
        "file_id": file_id,
        "raw": {
            "headers": preview.headers,
            "rows": preview.rows,
            "row_count_total": preview.row_count_total,
        },
        "meta": preview.meta,
        "suggested_mapping": preview.suggested_mapping,
        "pdf_debug": preview.pdf_debug,
    }


@app.get("/converter/file/{file_id}/page/{page_index}.png")
def converter_pdf_page(file_id: str, page_index: int) -> Response:
    cache = converter_cache.get(file_id)
    if not cache:
        raise HTTPException(status_code=404, detail="file_id not found")
    if cache.get("suffix") != ".pdf":
        raise HTTPException(status_code=400, detail="Not a PDF file")
    path = Path(cache.get("path") or "")
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF file not found")
    try:
        png_bytes = render_pdf_page_png(path.read_bytes(), page_index)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return Response(content=png_bytes, media_type="image/png")


@app.post("/converter/apply-mapping")
def converter_apply_mapping(payload: ConverterApplyPayload = Body(...)) -> Dict[str, Any]:
    cache = converter_cache.get(payload.file_id)
    if not cache:
        raise HTTPException(status_code=404, detail="file_id not found")
    raw_rows = cache.get("raw_rows") or []
    rows, stats, warnings = transform_raw_to_ready(
        raw_rows,
        payload.mapping,
        header_rows_to_skip=payload.header_rows_to_skip or 0,
        decimal_comma=bool(payload.decimal_comma) if payload.decimal_comma is not None else True,
        drop_empty_rows=bool(payload.drop_empty_rows) if payload.drop_empty_rows is not None else True,
    )
    return {
        "headers": READY_HEADERS,
        "rows": rows,
        "stats": {"sections": stats.sections, "items": stats.items, "continuations": stats.continuations},
        "warnings": warnings,
    }


@app.post("/converter/apply-areas")
def converter_apply_areas(payload: ConverterAreasPayload = Body(...)) -> Dict[str, Any]:
    cache = converter_cache.get(payload.file_id)
    if not cache:
        raise HTTPException(status_code=404, detail="file_id not found")
    if cache.get("suffix") != ".pdf":
        raise HTTPException(status_code=400, detail="Areas apply only for PDF")
    path = Path(cache.get("path") or "")
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF file not found")
    rows, stats, warnings = transform_pdf_areas_to_ready(
        path.read_bytes(),
        [area.dict() for area in payload.areas],
        decimal_comma=bool(payload.decimal_comma) if payload.decimal_comma is not None else True,
        drop_empty_rows=bool(payload.drop_empty_rows) if payload.drop_empty_rows is not None else True,
        header_detection=bool(payload.header_detection) if payload.header_detection is not None else True,
    )
    return {
        "headers": READY_HEADERS,
        "rows": rows,
        "stats": {"sections": stats.sections, "items": stats.items, "continuations": stats.continuations},
        "warnings": warnings,
    }


@app.post("/converter/export")
def converter_export(payload: ConverterExportPayload = Body(...)) -> FileResponse:
    cache = converter_cache.get(payload.file_id)
    if not cache:
        raise HTTPException(status_code=404, detail="file_id not found")

    filename = cache.get("filename") or "ready.xlsx"
    rows: List[List[Any]] = []
    if cache.get("suffix") == ".pdf":
        if not payload.areas:
            raise HTTPException(status_code=400, detail="areas are required for PDF export")
        path = Path(cache.get("path") or "")
        if not path.exists():
            raise HTTPException(status_code=404, detail="PDF file not found")
        rows, _, _ = transform_pdf_areas_to_ready(
            path.read_bytes(),
            [area.dict() for area in payload.areas],
            decimal_comma=bool(payload.decimal_comma) if payload.decimal_comma is not None else True,
            drop_empty_rows=bool(payload.drop_empty_rows) if payload.drop_empty_rows is not None else True,
            header_detection=bool(payload.header_detection) if payload.header_detection is not None else True,
        )
    else:
        raw_rows = cache.get("raw_rows") or []
        if not payload.mapping:
            raise HTTPException(status_code=400, detail="mapping is required for XLSX export")
        rows, _, _ = transform_raw_to_ready(
            raw_rows,
            payload.mapping,
            header_rows_to_skip=payload.header_rows_to_skip or 0,
            decimal_comma=bool(payload.decimal_comma) if payload.decimal_comma is not None else True,
            drop_empty_rows=bool(payload.drop_empty_rows) if payload.drop_empty_rows is not None else True,
        )

    wb = build_ready_workbook(rows)
    date_str = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    base_name = Path(filename).stem or "READY"
    export_path = _unique_export_path(base_name, settings.exports_dir)
    wb.save(export_path)
    return FileResponse(export_path, filename=export_path.name)


@app.post("/projects/{project_id}/send-report")
def send_report(project_id: str, _: None = Depends(admin_required)) -> Dict[str, Any]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    emails = json.loads(project.get("emails_json") or "[]")
    if not emails:
        raise HTTPException(status_code=400, detail="No recipients configured")
    items = [i for i in tables["Items"] if i.get("project_id") == project_id]
    joined = _join_items_procurement(items, tables["Procurement"])
    with_price = [i for i in joined if i.get("purchased") and i.get("price") not in [None, ""]]
    without_price = [i for i in joined if i.get("purchased") and i.get("price") in [None, ""]]
    not_purchased = [i for i in joined if not i.get("purchased")]

    def _rows(data: List[Dict[str, Any]]) -> str:
        return "".join(
            f"<tr><td>{i.get('pos') or ''}</td><td>{i.get('name') or ''}</td><td>{i.get('qty') or ''}</td><td>{i.get('unit') or ''}</td><td>{i.get('price') or ''}</td></tr>"
            for i in data
        )

    html = f"""
    <h2>Отчет по проекту: {project.get('project_name')}</h2>
    <h3>Закуплено + цена</h3>
    <table border='1' cellpadding='4'>{_rows(with_price)}</table>
    <h3 style='color:#b45309'>Закуплено без цены</h3>
    <table border='1' cellpadding='4'>{_rows(without_price)}</table>
    <h3>Не закуплено</h3>
    <table border='1' cellpadding='4'>{_rows(not_purchased)}</table>
    """
    _send_email(emails, f"Отчет по проекту {project.get('project_name')}", html)
    db.with_write("send_report", "admin", {"project_id": project_id, "to": emails}, lambda t: None)
    return {"status": "sent"}


@app.post("/projects/{project_id}/send-approval")
def send_approval(project_id: str, _: None = Depends(admin_required)) -> Dict[str, Any]:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    emails = json.loads(project.get("emails_json") or "[]")
    if not emails:
        raise HTTPException(status_code=400, detail="No recipients configured")
    token = uuid.uuid4().hex + uuid.uuid4().hex
    approval_row = {
        "approval_id": str(uuid.uuid4()),
        "project_id": project_id,
        "status": "OnApproval",
        "token": token,
        "submitted_at": datetime.utcnow().isoformat(),
        "decision_at": None,
        "decision_comment": "",
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Approvals"].append(approval_row)

    db.with_write("send_approval", "admin", {"project_id": project_id, "token": token}, _write)
    link = f"{settings.app_base_url}/approve/{token}"
    html = f"""<p>Проект {project.get('project_name')} отправлен на согласование.</p>
    <p>Ссылка: <a href='{link}'>{link}</a></p>"""
    _send_email(emails, f"Согласование проекта {project.get('project_name')}", html)
    return {"status": "sent", "token": token}


@app.get("/approve/{token}")
def approve_view(token: str) -> Dict[str, Any]:
    tables = db.read_all()
    approval = next((a for a in tables["Approvals"] if a.get("token") == token), None)
    if not approval:
        raise HTTPException(status_code=404, detail="Token not found")
    project = next((p for p in tables["Projects"] if p.get("project_id") == approval.get("project_id")), None)
    items = [i for i in tables["Items"] if i.get("project_id") == approval.get("project_id")]
    joined = _join_items_procurement(items, tables["Procurement"])
    purchased = [i for i in joined if i.get("purchased")]
    missing_price = [i for i in purchased if i.get("price") in [None, ""]]
    return {
        "project": project,
        "approval": approval,
        "items": purchased,
        "missing_price": missing_price,
    }


@app.post("/approve/{token}/decision")
def approve_decision(
    token: str,
    decision: str = Form(...),
    comment: Optional[str] = Form(None),
) -> Dict[str, Any]:
    decision = decision.strip()
    if decision not in ["Approved", "Rejected"]:
        raise HTTPException(status_code=400, detail="Decision must be Approved or Rejected")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        approval = next((a for a in tables["Approvals"] if a.get("token") == token), None)
        if not approval:
            raise HTTPException(status_code=404, detail="Token not found")
        approval["status"] = decision
        approval["decision_at"] = datetime.utcnow().isoformat()
        approval["decision_comment"] = comment or ""
        return approval

    updated = db.with_write(
        "approval_decision",
        "approver_token",
        {"token": token, "decision": decision},
        _write,
    )
    return {"status": updated.get("status")}


@app.get("/projects/{project_id}/approval")
def approval_status(project_id: str) -> Dict[str, Any]:
    tables = db.read_all()
    approval = _latest_approval(tables["Approvals"], project_id)
    if not approval:
        return {"status": "Draft"}
    return approval


@app.get("/projects/{project_id}/export-quote")
def export_quote(project_id: str, _: None = Depends(admin_required)) -> FileResponse:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    approval = _latest_approval(tables["Approvals"], project_id)
    if not approval or approval.get("status") != "Approved":
        raise HTTPException(status_code=409, detail="Project not approved")
    items = [i for i in tables["Items"] if i.get("project_id") == project_id]
    joined = _join_items_procurement(items, tables["Procurement"])
    include_missing = _to_bool(project.get("include_missing_price")) or False
    project_name = str(project.get("project_name") or "KP").strip()
    export_path = _unique_export_path(project_name, settings.exports_dir)
    _generate_kp_from_template(
        export_path,
        project=project,
        items=joined,
        spec_name="",
        object_name=str(project.get("object_name") or project.get("project_name") or "").strip(),
        include_missing=include_missing,
        mode="with_price",
        logo_path=None,
    )
    return FileResponse(export_path, filename=export_path.name)

@app.get("/projects/{project_id}/export-quote-no-price")
def export_quote_no_price(project_id: str, _: None = Depends(admin_required)) -> FileResponse:
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    items = [i for i in tables["Items"] if i.get("project_id") == project_id]
    joined = _join_items_procurement(items, tables["Procurement"])
    project_name = str(project.get("project_name") or "KP").strip()
    export_path = _unique_export_path(f"{project_name} без цен", settings.exports_dir)
    _generate_kp_from_template(
        export_path,
        project=project,
        items=joined,
        spec_name="",
        object_name=str(project.get("object_name") or project.get("project_name") or "").strip(),
        include_missing=False,
        mode="without_price",
        logo_path=None,
    )
    return FileResponse(export_path, filename=export_path.name)


@app.post("/projects/{project_id}/exports/kp")
def export_kp(
    project_id: str,
    spec_id: str = Form(...),
    mode: str = Form(...),
    object_name: str = Form(...),
    logo_file: Optional[UploadFile] = File(None),
    _: None = Depends(admin_required),
) -> FileResponse:
    if mode not in ["with_price", "without_price"]:
        raise HTTPException(status_code=400, detail="mode must be with_price or without_price")
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    spec = next((s for s in tables.get("Specs", []) if s.get("spec_id") == spec_id), None)
    if not spec or spec.get("project_id") != project_id:
        raise HTTPException(status_code=404, detail="Spec not found")

    template_path = _get_kp_template_path()
    if not template_path.exists():
        raise HTTPException(
            status_code=400,
            detail="Template not found: форма КП работы.xlsx (place in /backend/templates)",
        )

    items = [i for i in tables["Items"] if i.get("project_id") == project_id and i.get("spec_id") == spec_id]
    joined = _join_items_procurement(items, tables["Procurement"])
    include_missing = _to_bool(project.get("include_missing_price")) or False

    rows: List[Dict[str, Any]] = []
    for item in joined:
        rows.append(
            {
                "row_id": item.get("item_id"),
                "seq": len(rows) + 1,
                "name": item.get("name"),
                "type_mark": item.get("type_mark"),
                "code": item.get("code"),
                "manufacturer": item.get("manufacturer"),
                "unit": item.get("unit"),
                "qty": item.get("qty"),
                "price": item.get("price") if mode == "with_price" else None,
                "note": item.get("note"),
                "source_item_id": item.get("item_id"),
            }
        )

    spec_name = str(spec.get("spec_name") or "KP").strip()
    export_path = _unique_export_path(spec_name, settings.exports_dir)
    _write_kp_from_rows(
        template_path,
        export_path,
        rows,
        mode,
        system_name=payload.system_name,
        address=payload.address,
    )
    return FileResponse(export_path, filename=export_path.name)


@app.post("/projects/{project_id}/kp/preview")
def kp_preview(
    project_id: str,
    payload: KpPreviewRequest = Body(...),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    if payload.mode not in ["with_price", "without_price"]:
        raise HTTPException(status_code=400, detail="mode must be with_price or without_price")
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    spec = next((s for s in tables.get("Specs", []) if s.get("spec_id") == payload.spec_id), None)
    if not spec or spec.get("project_id") != project_id:
        raise HTTPException(status_code=404, detail="Spec not found")
    items = [
        i
        for i in tables["Items"]
        if i.get("project_id") == project_id and i.get("spec_id") == payload.spec_id
    ]
    joined = _join_items_procurement(items, tables["Procurement"])
    include_missing = _to_bool(project.get("include_missing_price")) or False

    rows: List[Dict[str, Any]] = []
    missing_price = 0
    for idx, item in enumerate(joined, start=1):
        price = item.get("price")
        if payload.mode == "with_price":
            if price in [None, ""]:
                if include_missing:
                    missing_price += 1
                price_val: Any = "" if include_missing else ""
            else:
                price_val = price
        else:
            price_val = None
        rows.append(
            {
                "row_id": item.get("item_id"),
                "seq": len(rows) + 1,
                "name": item.get("name"),
                "type_mark": item.get("type_mark"),
                "code": item.get("code"),
                "manufacturer": item.get("manufacturer"),
                "unit": item.get("unit"),
                "qty": item.get("qty"),
                "price": price_val,
                "note": item.get("note"),
                "source_item_id": item.get("item_id"),
            }
        )

    return {
        "rows": rows,
        "stats": {"count": len(rows), "missing_price": missing_price},
    }


@app.post("/projects/{project_id}/kp/export")
def kp_export(
    project_id: str,
    payload: KpExportRequest = Body(...),
    _: None = Depends(admin_required),
) -> FileResponse:
    if payload.mode not in ["with_price", "without_price"]:
        raise HTTPException(status_code=400, detail="mode must be with_price or without_price")
    tables = db.read_all()
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    spec = next((s for s in tables.get("Specs", []) if s.get("spec_id") == payload.spec_id), None)
    if not spec or spec.get("project_id") != project_id:
        raise HTTPException(status_code=404, detail="Spec not found")

    template_path = _get_kp_template_path()
    if not template_path.exists():
        raise HTTPException(
            status_code=400,
            detail="Template not found: форма КП работы.xlsx (place in /backend/templates)",
        )

    spec_name = str(spec.get("spec_name") or "KP").strip()
    export_path = _unique_export_path(spec_name, settings.exports_dir)
    _write_kp_from_rows(
        template_path,
        export_path,
        payload.rows,
        payload.mode,
        system_name=payload.system_name,
        address=payload.address,
    )

    if payload.persist:
        _apply_kp_rows_to_db(tables, payload.rows, payload.mode)
        db.with_write(
            "kp_persist_rows",
            "admin",
            {"project_id": project_id, "spec_id": payload.spec_id, "count": len(payload.rows)},
            lambda t: t.update({"Items": tables["Items"], "Procurement": tables["Procurement"]}),
        )
    else:
        db.with_write(
            "kp_export",
            "admin",
            {"project_id": project_id, "spec_id": payload.spec_id, "count": len(payload.rows)},
            lambda t: None,
        )

    return FileResponse(export_path, filename=export_path.name)


@app.get("/export/db")
def export_db(_: None = Depends(admin_required)) -> FileResponse:
    if not hasattr(db, "db_path"):
        raise HTTPException(status_code=400, detail="DB export is not supported for Postgres")
    export_name = f"db_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx"
    export_path = settings.exports_dir / export_name
    with db.lock:
        shutil.copy2(db.db_path, export_path)
    db.with_write("export_db", "admin", {"export_path": str(export_path)}, lambda t: None)
    return FileResponse(export_path, filename=export_name)


@app.post("/admin/migrate/excel-to-pg")
def admin_migrate_excel_to_pg(_: None = Depends(admin_required)) -> Dict[str, Any]:
    if not _is_postgres_url(settings.database_url):
        raise HTTPException(status_code=400, detail="Postgres DATABASE_URL is not configured")
    if not os.getenv("EXCEL_DB_PATH"):
        os.environ["EXCEL_DB_PATH"] = str(settings.data_dir / "db.xlsx")
    counts = migrate()
    return {"status": "ok", "counts": counts}


@app.post("/admin/migrate/excel-to-pg/upload")
def admin_migrate_excel_to_pg_upload(
    file: UploadFile = File(...),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    if not _is_postgres_url(settings.database_url):
        raise HTTPException(status_code=400, detail="Postgres DATABASE_URL is not configured")
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx file is supported")
    target_dir = settings.uploads_dir / "migrations"
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_path = target_dir / f"excel_db_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx"
    content = file.file.read()
    stored_path.write_bytes(content)
    os.environ["EXCEL_DB_PATH"] = str(stored_path)
    counts = migrate()
    return {"status": "ok", "counts": counts, "source": str(stored_path)}


def _normalize_qty(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(",", ".")
    if text == "":
        raise ValueError("qty_request required")
    return float(text)


def _validate_request_payload(payload: RequestSendPayload, tables: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if payload.type not in ["spec", "manual"]:
        raise HTTPException(status_code=400, detail="type must be spec or manual")
    if not payload.items:
        raise HTTPException(status_code=400, detail="items required")

    project = None
    if payload.project_id:
        project = next((p for p in tables["Projects"] if p.get("project_id") == payload.project_id), None)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
    elif payload.type == "manual":
        raise HTTPException(status_code=400, detail="project_id required for manual requests")

    users = tables.get("Users", [])
    users_phone_map = _phone_by_name_map(users) if isinstance(users, list) else {}
    author_id = str(payload.author_id or "").strip()
    author_row = next((u for u in users if str(u.get("user_id") or "").strip() == author_id), None)
    if not author_row:
        raise HTTPException(status_code=400, detail="author_id required")
    if _normalize_role(author_row.get("role")) != ROLE_PROCUREMENT_AUTHOR:
        raise HTTPException(status_code=403, detail="author_id must be procurement_author")
    if _to_bool(author_row.get("is_active")) is False:
        raise HTTPException(status_code=403, detail="author user inactive")

    created_by_name = _normalize_name(author_row.get("full_name"))
    if not created_by_name:
        raise HTTPException(status_code=400, detail="author full_name required")

    created_by_phone = _normalize_phone(author_row.get("phone"))
    if not created_by_phone:
        raise HTTPException(status_code=400, detail="author phone missing")

    assigned_by_name = _normalize_name(payload.assigned_by_name) or created_by_name
    assigned_by_phone = _resolve_phone_for_name(
        assigned_by_name,
        users_phone_map,
        fallback=created_by_phone,
    )

    executor_name = _normalize_name(payload.executor_name)
    if executor_name:
        raise HTTPException(status_code=403, detail="executor assignment is only allowed in tasks")

    system_unz = _normalize_name(payload.system_unz)
    if not system_unz:
        raise HTTPException(status_code=400, detail="system_unz required")
    system_row = next(
        (s for s in tables.get("Systems", []) if _normalize_name(s.get("unz")).lower() == system_unz.lower()),
        None,
    )
    if not system_row:
        raise HTTPException(status_code=400, detail="system_unz not found")

    priority = str(payload.priority or "").strip() or "\u0421\u0440\u0435\u0434\u043d\u0438\u0439"
    if priority not in PRIORITY_SLA:
        raise HTTPException(status_code=400, detail="priority required")
    priority_sla_hours = payload.priority_sla_hours or PRIORITY_SLA[priority]

    item_map = {i.get("item_id"): i for i in tables["Items"]}
    rows: List[Dict[str, Any]] = []
    for item in payload.items:
        try:
            qty = _normalize_qty(item.qty_request)
        except Exception:
            raise HTTPException(status_code=400, detail="qty_request must be a number > 0")
        if qty <= 0:
            raise HTTPException(status_code=400, detail="qty_request must be > 0")
        note = str(item.note_request or "").strip()
        if not note:
            raise HTTPException(status_code=400, detail="note_request required")

        if item.source == "spec":
            if not item.source_item_id:
                raise HTTPException(status_code=400, detail="source_item_id required for spec items")
            src = item_map.get(item.source_item_id)
            if not src:
                raise HTTPException(status_code=404, detail="source_item_id not found")
            src_name = str(src.get("name") or "").strip()
            if not src_name:
                src_name = str(item.name or "").strip()
            if not src_name:
                src_name = (
                    str(src.get("type_mark") or "").strip()
                    or str(src.get("code") or "").strip()
                    or str(src.get("article") or "").strip()
                )
            rows.append(
                {
                    "source": "spec",
                    "source_item_id": src.get("item_id"),
                    "name": src_name,
                    "type_mark": src.get("type_mark"),
                    "code": src.get("code"),
                    "vendor": src.get("vendor"),
                    "manufacturer": src.get("manufacturer"),
                    "article": src.get("article"),
                    "unit": src.get("unit"),
                    "qty_request": qty,
                    "note_request": note,
                }
            )
        elif item.source == "manual":
            name = str(item.name or "").strip()
            if not name:
                raise HTTPException(status_code=400, detail="name required for manual items")
            rows.append(
                {
                    "source": "manual",
                    "source_item_id": "",
                    "name": name,
                    "type_mark": str(item.type_mark or "").strip(),
                    "code": str(item.code or "").strip(),
                    "vendor": "",
                    "manufacturer": str(item.manufacturer or "").strip(),
                    "article": str(item.article or "").strip(),
                    "unit": str(item.unit or "").strip(),
                    "qty_request": qty,
                    "note_request": note,
                }
            )
        else:
            raise HTTPException(status_code=400, detail="source must be spec or manual")

    meta = {
        "type": payload.type,
        "project_id": payload.project_id or "",
        "project_name": project.get("project_name") if project else "",
        "spec_ids": payload.spec_ids or [],
        "author_id": author_id,
        "created_by_name": created_by_name,
        "created_by_phone": created_by_phone,
        "author_phone_snapshot": created_by_phone,
        "assigned_by_name": assigned_by_name,
        "assigned_by_phone": assigned_by_phone,
        "executor_name": executor_name,
        "executor_phone": "",
        "system_unz": system_row.get("unz") if system_row else system_unz,
        "system_name": system_row.get("name") if system_row else "",
        "priority": priority,
        "priority_sla_hours": priority_sla_hours,
    }
    return rows, meta


@app.post("/requests/send")
def send_request(
    payload: RequestSendPayload = Body(...),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    try:
        if not user:
            raise HTTPException(status_code=401, detail="Authorization required")
        is_admin = _is_admin_user(user)
        if _normalize_role(user.get("role")) != ROLE_PROCUREMENT_AUTHOR and not is_admin:
            raise HTTPException(status_code=403, detail="Only procurement_author can create request")
        tables = db.read_all()
        rows, meta = _validate_request_payload(payload, tables)
        if not is_admin and str(meta.get("author_id") or "") != str(user.get("user_id") or ""):
            raise HTTPException(status_code=403, detail="author_id must match current user")

        existing_unz = {str(r.get("unz") or "") for r in tables.get("Requests", [])}
        unz = _generate_unz(existing_unz)
        now = datetime.utcnow().isoformat()

        export_dir = settings.exports_dir / "requests"
        export_dir.mkdir(parents=True, exist_ok=True)
        spec_name = ""
        spec_ids = meta.get("spec_ids") or []
        if spec_ids:
            spec_map = {s.get("spec_id"): s for s in tables.get("Specs", [])}
            for spec_id in spec_ids:
                spec = spec_map.get(spec_id)
                if spec and spec.get("spec_name"):
                    spec_name = str(spec.get("spec_name") or "").strip()
                    if spec_name:
                        break
        base_name = spec_name or meta.get("project_name") or f"REQUEST_{unz}"
        safe_name = _safe_filename(str(base_name))
        export_name = f"{safe_name}.xlsx"
        export_path = export_dir / export_name
        if export_path.exists():
            export_name = f"{safe_name}_{unz}.xlsx"
            export_path = export_dir / export_name

        request_id = str(uuid.uuid4())
        request_row = {
            "request_id": request_id,
            "unz": unz,
            "created_at": now,
            "sent_at": now,
            "type": meta["type"],
            "project_id": meta["project_id"],
            "spec_ids_json": json.dumps(meta["spec_ids"], ensure_ascii=False),
            "emails_json": json.dumps(_parse_emails(payload.emails) if payload.emails else [], ensure_ascii=False),
            "export_path": str(export_path),
            "is_deleted": False,
            "deleted_at": "",
            "status": "sent",
            "closed_at": "",
            "author_id": meta.get("author_id") or "",
            "created_by_name": meta.get("created_by_name") or "",
            "created_by_phone": meta.get("created_by_phone") or "",
            "author_phone_snapshot": meta.get("author_phone_snapshot") or meta.get("created_by_phone") or "",
            "assigned_by_name": meta.get("assigned_by_name") or "",
            "assigned_by_phone": meta.get("assigned_by_phone") or meta.get("created_by_phone") or "",
            "executor_name": meta.get("executor_name") or "",
            "executor_phone": meta.get("executor_phone") or "",
            "system_unz": meta.get("system_unz") or "",
            "system_name": meta.get("system_name") or "",
            "priority": meta.get("priority") or "",
            "priority_sla_hours": meta.get("priority_sla_hours") or "",
            "has_not_purchased": False,
        }

        request_items: List[Dict[str, Any]] = []
        for row in rows:
            request_items.append(
                {
                    "request_item_id": str(uuid.uuid4()),
                    "request_id": request_id,
                    "source": row.get("source"),
                    "source_item_id": row.get("source_item_id"),
                    "name": row.get("name"),
                    "type_mark": row.get("type_mark"),
                    "code": row.get("code"),
                    "vendor": row.get("vendor"),
                    "manufacturer": row.get("manufacturer"),
                    "article": row.get("article"),
                    "unit": row.get("unit"),
                    "qty_request": row.get("qty_request"),
                    "note_request": row.get("note_request"),
                    "created_at": now,
                    "purchased_qty": 0,
                    "state": "in_request",
                    "not_purchased": False,
                    "note_task": "",
                    "updated_at": now,
                }
            )

        try:
            _build_request_excel(
                export_path,
                {
                    "unz": unz,
                    "sent_at": now,
                    "type": meta["type"],
                    "project_name": meta["project_name"],
                    "system_unz": meta.get("system_unz") or "",
                    "system_name": meta.get("system_name") or "",
                    "created_by_name": meta.get("created_by_name") or "",
                    "created_by_phone": meta.get("created_by_phone") or "",
                    "assigned_by_name": meta.get("assigned_by_name") or "",
                    "assigned_by_phone": meta.get("assigned_by_phone") or "",
                    "executor_name": meta.get("executor_name") or "",
                    "executor_phone": meta.get("executor_phone") or "",
                },
                request_items,
            )
        except Exception as exc:
            # Fallback to a simple workbook to avoid request failure.
            try:
                from openpyxl import Workbook
                from openpyxl.styles import Alignment, Border, Side

                wb = Workbook()
                ws = wb.active
                ws.title = "Заявка"
                ws.append(["УНЗ", unz])
                ws.append(["Дата", now])
                ws.append(["Проект", meta.get("project_name") or "—"])
                ws.append(["Система", meta.get("system_name") or meta.get("system_unz") or "—"])
                ws.append([])
                ws.append(
                    [
                        "Позиция",
                        "Наименование",
                        "Производитель",
                        "Артикул",
                        "Кол-во",
                        "Ед.",
                        "Примечание",
                    ]
                )
                thin_border = Border(
                    left=Side(style="thin"),
                    right=Side(style="thin"),
                    top=Side(style="thin"),
                    bottom=Side(style="thin"),
                )
                # Make date/object/system rows look like a grid.
                for row_idx in [2, 4]:
                    for col_idx in range(1, 8):
                        ws.cell(row_idx, col_idx).border = thin_border
                # Center header + data cells.
                for col_idx in range(1, 8):
                    ws.cell(6, col_idx).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                for idx, item in enumerate(request_items, start=1):
                    ws.append(
                        [
                            idx,
                            item.get("name"),
                            item.get("manufacturer"),
                            item.get("article") or item.get("code"),
                            item.get("qty_request"),
                            item.get("unit"),
                            item.get("note_request"),
                        ]
                    )
                    row_idx = ws.max_row
                    for col_idx in range(1, 8):
                        ws.cell(row_idx, col_idx).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                try:
                    from openpyxl.utils import get_column_letter

                    note_col_letter = get_column_letter(7)
                    current_width = ws.column_dimensions[note_col_letter].width or 0
                    ws.column_dimensions[note_col_letter].width = max(current_width, 45)
                except Exception:
                    pass
                ws.append([])
                created_by = meta.get("created_by_name") or ""
                created_by_phone = meta.get("created_by_phone") or ""
                if created_by or created_by_phone:
                    line = f"Автор заявки {created_by}".strip()
                    if created_by_phone:
                        line = f"{line}. Тел: {created_by_phone}".strip()
                    ws.append([line])
                assigned_by = meta.get("assigned_by_name") or ""
                assigned_by_phone = meta.get("assigned_by_phone") or ""
                if assigned_by or assigned_by_phone:
                    line = f"Получатель {assigned_by}".strip()
                    if assigned_by_phone:
                        line = f"{line}. Тел: {assigned_by_phone}".strip()
                    ws.append([line])
                executor = meta.get("executor_name") or ""
                executor_phone = meta.get("executor_phone") or ""
                if executor or executor_phone:
                    line = f"Исполнитель {executor}".strip()
                    if executor_phone:
                        line = f"{line}. Тел: {executor_phone}".strip()
                    ws.append([line])
                wb.save(export_path)
            except Exception:
                raise HTTPException(status_code=500, detail=f"Excel build failed: {exc}") from exc

        emails_list = _parse_emails(payload.emails) if payload.emails else []
        if not emails_list and settings.requests_to_email:
            emails_list = [settings.requests_to_email]

        email_sent = False
        email_error = ""
        if emails_list and settings.smtp_host:
            try:
                _send_email_with_attachment(
                    emails_list,
                    f"Заявка {unz}",
                    f"Заявка {unz} сформирована и отправлена.",
                    export_path,
                )
                email_sent = True
            except Exception as exc:
                email_error = str(exc)

        telegram_sent = False
        telegram_error = ""
        if _telegram_enabled():
            try:
                caption = _format_request_telegram_text(unz, meta, request_items, now)
                _send_telegram_document(export_path, caption)
                telegram_sent = True
            except Exception as exc:
                telegram_error = str(exc)

        def _write(tables: Dict[str, Any]) -> None:
            tables["Requests"].append(request_row)
            tables["RequestItems"].extend(request_items)
            tables["Tasks"].append(
                {
                    "task_id": str(uuid.uuid4()),
                    "project_id": meta["project_id"],
                    "type": "purchase_request",
                    "request_id": request_id,
                    "title": f"Закупить по заявке {unz}",
                    "description": "",
                    "assignee": "",
                    "executor_name": meta.get("executor_name") or "",
                    "author_name": meta.get("created_by_name") or "",
                    "author_phone": meta.get("created_by_phone") or "",
                    "due_date": "",
                    "status": TASK_STATUS_UNASSIGNED,
                    "created_at": now,
                    "started_at": "",
                    "done_at": "",
                    "completed_by_name": "",
                }
            )

        db.with_write(
            "send_request",
            "admin",
            {"unz": unz, "type": meta["type"], "count": len(request_items)},
            _write,
        )
        if email_error or telegram_error:
            db.with_write(
                "send_request_notify_error",
                "admin",
                {"unz": unz, "email_error": email_error, "telegram_error": telegram_error},
                lambda t: None,
            )

        return {
            "unz": unz,
            "download_url": f"/requests/{unz}/download",
            "email_sent": email_sent,
            "email_error": email_error,
            "telegram_sent": telegram_sent,
            "telegram_error": telegram_error,
        }
    except HTTPException:
        raise
    except Exception as exc:
        import traceback

        trace = traceback.format_exc()

        def _log(tables: Dict[str, Any]) -> None:
            tables.get("Logs", []).append(
                {
                    "log_id": f"log_{datetime.utcnow().timestamp()}",
                    "ts": datetime.utcnow().isoformat(),
                    "actor": "system",
                    "action": "send_request_error",
                    "payload_json": json.dumps({"error": str(exc), "trace": trace}, ensure_ascii=False),
                }
            )

        try:
            db.with_write("send_request_error", "system", {"error": str(exc)}, _log)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Send request failed: {exc}") from exc


@app.get("/requests")
def list_requests(
    search_unz: Optional[str] = None,
    project_id: Optional[str] = None,
    type: Optional[str] = None,
    system_unz: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    user = None if _is_admin_header(x_admin_password) else get_optional_user(db, authorization)
    tables = db.read_all()
    requests = [
        r
        for r in tables.get("Requests", [])
        if not _to_bool(r.get("is_deleted")) and _request_visible_to_user(r, user)
    ]
    if search_unz:
        requests = [r for r in requests if search_unz.strip().upper() in str(r.get("unz") or "").upper()]
    if project_id:
        requests = [r for r in requests if r.get("project_id") == project_id]
    if type:
        requests = [r for r in requests if r.get("type") == type]
    if system_unz:
        system_norm = _normalize_name(system_unz).lower()
        requests = [
            r
            for r in requests
            if _normalize_name(r.get("system_unz")).lower() == system_norm
            or _normalize_name(r.get("system_name")).lower() == system_norm
        ]
    if date_from:
        requests = [r for r in requests if str(r.get("sent_at") or "") >= date_from]
    if date_to:
        requests = [r for r in requests if str(r.get("sent_at") or "") <= date_to]

    requests.sort(
        key=lambda r: _parse_dt(r.get("sent_at") or r.get("created_at")) or datetime.min,
        reverse=True,
    )

    total = len(requests)
    if page < 1:
        page = 1
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 1
    if total_pages > 0 and page > total_pages:
        page = total_pages
    start = max((page - 1) * page_size, 0)
    end = start + page_size
    page_rows = requests[start:end]

    item_counts: Dict[str, int] = {}
    qty_sums: Dict[str, Dict[str, float]] = {}
    for item in tables.get("RequestItems", []):
        rid = item.get("request_id")
        if rid:
            item_counts[rid] = item_counts.get(rid, 0) + 1
            state = item.get("state") or "in_request"
            if state == "cancelled":
                continue
            requested = float(item.get("qty_request") or 0)
            purchased = float(item.get("purchased_qty") or 0)
            remaining = max(requested - purchased, 0)
            entry = qty_sums.setdefault(rid, {"requested_qty": 0.0, "purchased_qty": 0.0})
            entry["requested_qty"] += remaining
            entry["purchased_qty"] += purchased

    project_map = {p.get("project_id"): p for p in tables.get("Projects", [])}
    task_map = {
        t.get("request_id"): t
        for t in tables.get("Tasks", [])
        if t.get("type") == "purchase_request" and t.get("request_id")
    }
    users_phone_map = _phone_by_name_map(tables.get("Users", []))
    result = []
    for r in page_rows:
        project = project_map.get(r.get("project_id"))
        assigned_by_name = r.get("assigned_by_name") or ""
        executor_name = r.get("executor_name") or ""
        if not executor_name:
            task = task_map.get(r.get("request_id"))
            executor_name = (task.get("executor_name") or task.get("assignee") or "") if task else ""
        assigned_by_phone = _resolve_phone_for_name(
            assigned_by_name,
            users_phone_map,
            fallback=r.get("assigned_by_phone") or r.get("created_by_phone") or "",
        )
        executor_phone = _resolve_phone_for_name(
            executor_name,
            users_phone_map,
            fallback=r.get("executor_phone") or "",
        )
        result.append(
            {
                **r,
                "project_name": project.get("project_name") if project else "",
                "items_count": item_counts.get(r.get("request_id"), 0),
                "requested_qty": qty_sums.get(r.get("request_id"), {}).get("requested_qty", 0.0),
                "purchased_qty": qty_sums.get(r.get("request_id"), {}).get("purchased_qty", 0.0),
                "assigned_by_phone": assigned_by_phone,
                "executor_phone": executor_phone,
            }
        )
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@app.get("/requests/{unz}")
def get_request_details(
    unz: str,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    user = None if _is_admin_header(x_admin_password) else get_optional_user(db, authorization)
    tables = db.read_all()
    req = next((r for r in tables.get("Requests", []) if r.get("unz") == unz), None)
    if not req or _to_bool(req.get("is_deleted")):
        raise HTTPException(status_code=404, detail="Request not found")
    if not _request_visible_to_user(req, user):
        raise HTTPException(status_code=403, detail="Forbidden")
    users_phone_map = _phone_by_name_map(tables.get("Users", []))
    req_payload = dict(req)
    req_payload["assigned_by_phone"] = _resolve_phone_for_name(
        req_payload.get("assigned_by_name"),
        users_phone_map,
        fallback=req_payload.get("assigned_by_phone") or req_payload.get("created_by_phone") or "",
    )
    if not req_payload.get("executor_name") and task_for_request:
        req_payload["executor_name"] = task_for_request.get("executor_name") or task_for_request.get("assignee") or ""
    req_payload["executor_phone"] = _resolve_phone_for_name(
        req_payload.get("executor_name"),
        users_phone_map,
        fallback=req_payload.get("executor_phone") or "",
    )
    items = [i for i in tables.get("RequestItems", []) if i.get("request_id") == req.get("request_id")]
    return {"request": req_payload, "items": items}


@app.get("/requests/{unz}/download")
def download_request(
    unz: str,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> FileResponse:
    user = None if _is_admin_header(x_admin_password) else get_optional_user(db, authorization)
    tables = db.read_all()
    req = next((r for r in tables.get("Requests", []) if r.get("unz") == unz), None)
    if not req or _to_bool(req.get("is_deleted")):
        raise HTTPException(status_code=404, detail="Request not found")
    if not _request_visible_to_user(req, user):
        raise HTTPException(status_code=403, detail="Forbidden")
    export_path = Path(req.get("export_path") or "")
    if not export_path.exists():
        raise HTTPException(status_code=404, detail="Export not found")
    db.with_write("download_request", "admin", {"unz": unz}, lambda t: None)
    return FileResponse(export_path, filename=export_path.name)


@app.delete("/requests/{unz}")
def delete_request(
    unz: str,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
    _: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    user = None if _is_admin_header(x_admin_password) else get_optional_user(db, authorization)
    tables = db.read_all()
    req = next((r for r in tables.get("Requests", []) if r.get("unz") == unz), None)
    if not req or _to_bool(req.get("is_deleted")):
        raise HTTPException(status_code=404, detail="Request not found")
    if not _request_visible_to_user(req, user):
        raise HTTPException(status_code=403, detail="Forbidden")
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for r in tables.get("Requests", []):
            if r.get("unz") == unz:
                r["is_deleted"] = True
                r["deleted_at"] = now
                r["status"] = "deleted"
                if not r.get("closed_at"):
                    r["closed_at"] = now

    db.with_write("delete_request", "admin", {"unz": unz}, _write)

    export_path = Path(req.get("export_path") or "")
    if export_path.exists():
        trash_dir = settings.trash_dir / "requests" / unz
        trash_dir.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(export_path), str(trash_dir / export_path.name))
        except shutil.Error:
            pass
    return {"status": "deleted"}


def _generate_kp_from_template(
    path: Path,
    project: Dict[str, Any],
    items: List[Dict[str, Any]],
    spec_name: str,
    object_name: str,
    include_missing: bool,
    mode: str,
    logo_path: Optional[Path],
) -> None:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    from openpyxl.formula.translate import Translator
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment

    template_path = settings.templates_dir / "форма КП работы.xlsx"
    if not template_path.exists():
        raise HTTPException(
            status_code=400,
            detail="Template not found: форма КП работы.xlsx (place in /backend/templates)",
        )

    wb = load_workbook(template_path)
    ws = wb["Лист1"] if "Лист1" in wb.sheetnames else wb.active

    ws["B5"] = 'ООО "ДИАСС" Расчет стоимости работ'
    ws["B7"] = f"{object_name}\n{spec_name}".strip()
    if ws["B7"].alignment:
        align = copy(ws["B7"].alignment)
        align.wrap_text = True
        ws["B7"].alignment = align
    else:
        ws["B7"].alignment = Alignment(wrap_text=True)

    if logo_path:
        anchor = None
        if getattr(ws, "_images", None) and ws._images:
            anchor = ws._images[0].anchor
        ws._images = []
        img = XLImage(str(logo_path))
        if anchor:
            img.anchor = anchor
        else:
            img.anchor = "C4"
        try:
            from PIL import Image as PILImage

            with PILImage.open(str(logo_path)) as pil_img:
                width, height = pil_img.size
            max_height = 80
            max_width = 240
            scale = min(max_height / height, max_width / width, 1.0)
            img.width = int(width * scale)
            img.height = int(height * scale)
        except Exception:
            pass
        ws.add_image(img)

    header_row = None
    header_map: Dict[str, int] = {}
    for row in range(1, min(200, ws.max_row + 1)):
        values = [ws.cell(row, col).value for col in range(1, ws.max_column + 1)]
        if any(v == "№" for v in values):
            header_row = row
            for col in range(1, ws.max_column + 1):
                val = ws.cell(row, col).value
                if not val:
                    continue
                norm = str(val).strip().lower().replace(" ", "")
                if norm in ["№", "no"]:
                    header_map["pos"] = col
                elif "наименован" in norm:
                    header_map["name"] = col
                elif "кол-во" in norm or "количество" in norm:
                    header_map["qty"] = col
                elif "ед." in norm or "ед" == norm or "ед.изм" in norm or "едизмер" in norm:
                    header_map["unit"] = col
                elif "цена" in norm:
                    header_map["price"] = col
                elif "сумма" in norm:
                    header_map["amount"] = col
                elif "примеч" in norm:
                    header_map["note"] = col
            break
    if header_row is None:
        raise HTTPException(status_code=400, detail="Header row not found in template")

    total_row = None
    for row in range(header_row + 1, ws.max_row + 1):
        for col in range(1, ws.max_column + 1):
            if str(ws.cell(row, col).value or "").strip().lower() == "итого":
                total_row = row
                break
        if total_row:
            break
    if total_row is None:
        raise HTTPException(status_code=400, detail="Total row not found in template")

    data_start = header_row + 1
    existing_count = max(total_row - data_start, 0)

    data_items: List[Dict[str, Any]] = []
    for item in items:
        if not item.get("purchased"):
            continue
        if mode == "with_price":
            price = item.get("price")
            if price in [None, ""]:
                if not include_missing:
                    continue
        data_items.append(item)

    target_count = len(data_items)
    template_row = data_start
    template_cells = [ws.cell(template_row, col) for col in range(1, ws.max_column + 1)]

    if target_count > existing_count:
        ws.insert_rows(total_row, target_count - existing_count)
        total_row += target_count - existing_count
    elif target_count < existing_count:
        ws.delete_rows(data_start + target_count, existing_count - target_count)
        total_row -= existing_count - target_count

    for idx, item in enumerate(data_items):
        row_idx = data_start + idx
        for col in range(1, ws.max_column + 1):
            src = template_cells[col - 1]
            dst = ws.cell(row_idx, col)
            if src.has_style:
                dst.font = copy(src.font)
                dst.border = copy(src.border)
                dst.fill = copy(src.fill)
                dst.number_format = src.number_format
                dst.protection = copy(src.protection)
                dst.alignment = copy(src.alignment)
            if src.value is not None and isinstance(src.value, str) and src.value.startswith("="):
                try:
                    dst.value = Translator(src.value, origin=src.coordinate).translate_formula(dst.coordinate)
                except Exception:
                    dst.value = src.value
            elif src.data_type == "f":
                try:
                    dst.value = Translator(src.value, origin=src.coordinate).translate_formula(dst.coordinate)
                except Exception:
                    dst.value = src.value
            else:
                dst.value = None

        if "pos" in header_map:
            ws.cell(row_idx, header_map["pos"]).value = item.get("pos")
        if "name" in header_map:
            ws.cell(row_idx, header_map["name"]).value = item.get("name")
        if "qty" in header_map:
            ws.cell(row_idx, header_map["qty"]).value = item.get("qty")
        if "unit" in header_map:
            ws.cell(row_idx, header_map["unit"]).value = item.get("unit")
        if "price" in header_map:
            if mode == "without_price":
                ws.cell(row_idx, header_map["price"]).value = ""
            else:
                price_val = item.get("price")
                if price_val in [None, ""] and include_missing:
                    ws.cell(row_idx, header_map["price"]).value = "цена уточняется"
                else:
                    ws.cell(row_idx, header_map["price"]).value = price_val or ""
        if "note" in header_map:
            ws.cell(row_idx, header_map["note"]).value = item.get("note")
        row_dim = ws.row_dimensions.get(template_row)
        if row_dim and row_dim.height:
            ws.row_dimensions[row_idx].height = row_dim.height

    if "amount" in header_map:
        amount_col = header_map["amount"]
        col_letter = get_column_letter(amount_col)
        if target_count > 0:
            ws.cell(total_row, amount_col).value = f"=SUM({col_letter}{data_start}:{col_letter}{data_start + target_count - 1})"
        else:
            ws.cell(total_row, amount_col).value = f"=SUM({col_letter}{data_start}:{col_letter}{data_start})"

    wb.save(path)


def _get_kp_template_path() -> Path:
    backend_path = settings.base_dir / "backend" / "templates" / "форма КП работы.xlsx"
    if backend_path.exists():
        return backend_path
    base_path = settings.base_dir / "templates" / "форма КП работы.xlsx"
    if base_path.exists():
        return base_path
    return settings.templates_dir / "форма КП работы.xlsx"


def _find_kp_anchors(ws) -> Tuple[int, int, int]:
    header_row = None
    first_data_row = None
    totals_row = None
    max_row = ws.max_row
    for row in range(1, max_row + 1):
        b_val = str(ws.cell(row, 2).value or "").strip().lower()
        if b_val.replace(" ", "") in ["№п/п", "№пп", "№", "no"]:
            header_row = row
            break
    if header_row is None:
        raise HTTPException(status_code=400, detail="Header row not found in KP template")
    for row in range(header_row + 1, max_row + 1):
        cell = ws.cell(row, 10)
        if cell.data_type == "f" or (isinstance(cell.value, str) and cell.value.startswith("=")):
            first_data_row = row
            break
    if first_data_row is None:
        raise HTTPException(status_code=400, detail="First data row not found in KP template")
    for row in range(first_data_row, max_row + 1):
        for col in range(1, ws.max_column + 1):
            c_val = str(ws.cell(row, col).value or "").strip().lower()
            if c_val == "итого":
                totals_row = row
                break
        if totals_row:
            break
    if totals_row is None:
        # Fallback: use last row that has a formula in column J after data rows.
        for row in range(max_row, first_data_row - 1, -1):
            cell = ws.cell(row, 10)
            if cell.data_type == "f" or (isinstance(cell.value, str) and cell.value.startswith("=")):
                totals_row = row
                break
    if totals_row is None:
        raise HTTPException(status_code=400, detail="Totals row not found in KP template")
    return header_row, first_data_row, totals_row


def _write_kp_from_rows(
    template_path: Path,
    export_path: Path,
    rows: List[Dict[str, Any]],
    mode: str,
    system_name: Optional[str] = None,
    address: Optional[str] = None,
) -> None:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wb = load_workbook(template_path)
    ws = wb["Лист1"] if "Лист1" in wb.sheetnames else wb.active
    _, first_data_row, totals_row = _find_kp_anchors(ws)

    def _norm_text(value: Any) -> str:
        import re

        text = str(value or "").strip().lower()
        # Remove all non-alphanumeric chars to match variants like "пуско‑наладочные" or line breaks.
        return re.sub(r"[^0-9a-zа-я]+", "", text, flags=re.IGNORECASE)

    def _set_merged_value(row: int, col: int, value: str) -> None:
        for merged in ws.merged_cells.ranges:
            if merged.min_row <= row <= merged.max_row and merged.min_col <= col <= merged.max_col:
                ws.cell(merged.min_row, merged.min_col).value = value
                return
        ws.cell(row, col).value = value

    # Force values into the exact merged ranges for system/address.
    if "B6:K6" not in [str(rng) for rng in ws.merged_cells.ranges]:
        ws.merge_cells("B6:K6")
    if "B7:K7" not in [str(rng) for rng in ws.merged_cells.ranges]:
        ws.merge_cells("B7:K7")

    # Clear existing text in those merged ranges before writing new values.
    def _clear_range(cell_range: str) -> None:
        min_col, min_row, max_col, max_row = ws[cell_range][0][0].column, ws[cell_range][0][0].row, ws[cell_range][-1][-1].column, ws[cell_range][-1][-1].row
        # Only write to top-left cell to avoid MergedCell errors.
        ws.cell(min_row, min_col).value = None
        # Clear any non-merged cells inside the range (safety).
        for r in range(min_row, max_row + 1):
            for c in range(min_col, max_col + 1):
                cell = ws.cell(r, c)
                if cell.coordinate == ws.cell(min_row, min_col).coordinate:
                    continue
                if cell.__class__.__name__ == "MergedCell":
                    continue
                cell.value = None

    def _safe_set(cell, value) -> None:
        if cell.__class__.__name__ == "MergedCell":
            return
        cell.value = value

    _clear_range("B6:K6")
    _clear_range("B7:K7")

    if system_name:
        _set_merged_value(6, 2, system_name)
        sys_cell = ws.cell(6, 2)
        if sys_cell.alignment:
            align = copy(sys_cell.alignment)
            align.wrap_text = True
            sys_cell.alignment = align
        else:
            from openpyxl.styles import Alignment

            sys_cell.alignment = Alignment(wrap_text=True)
    if address:
        _set_merged_value(7, 2, address)
        addr_cell = ws.cell(7, 2)
        if addr_cell.alignment:
            align = copy(addr_cell.alignment)
            align.wrap_text = True
            addr_cell.alignment = align
        else:
            from openpyxl.styles import Alignment

            addr_cell.alignment = Alignment(wrap_text=True)

    pnr_row = None
    totals_row_label = None
    vat_row_label = None
    for r in range(1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            cell_val = ws.cell(r, c).value
            if not isinstance(cell_val, str):
                continue
            norm_val = _norm_text(cell_val)
            if "пусконаладочныеработы" in norm_val:
                pnr_row = r
            if "итого" in norm_val:
                totals_row_label = r
            if "ндс" in norm_val:
                vat_row_label = r

    if vat_row_label:
        if vat_row_label > 1:
            totals_row = vat_row_label - 1
            totals_row_label = totals_row
        if totals_row > 1:
            pnr_row = totals_row - 1
            _safe_set(ws.cell(pnr_row, 3), "Пусконаладочные работы")
    elif totals_row_label:
        totals_row = totals_row_label

    count = len(rows)
    data_end_row = (pnr_row - 1) if pnr_row else (totals_row - 1)
    available = max(data_end_row - first_data_row + 1, 0)

    template_cells = [ws.cell(first_data_row, col) for col in range(1, ws.max_column + 1)]
    template_height = ws.row_dimensions[first_data_row].height

    if count > available:
        insert_at = pnr_row or totals_row
        ws.insert_rows(insert_at, count - available)
        if pnr_row:
            pnr_row += count - available
        totals_row += count - available
        if vat_row_label and vat_row_label >= insert_at:
            vat_row_label += count - available
        for r in range(first_data_row, totals_row):
            if ws.cell(r, 10).value is None:
                ws.cell(r, 10).value = f"=I{r}*H{r}"
    elif count < available:
        for r in range(first_data_row + count, data_end_row + 1):
            for col in [2, 3, 4, 5, 6, 7, 8, 9, 11]:
                _safe_set(ws.cell(r, col), None)

    for idx, row in enumerate(rows, start=0):
        r = first_data_row + idx
        for col in range(1, ws.max_column + 1):
            src = template_cells[col - 1]
            dst = ws.cell(r, col)
            if src.has_style:
                dst.font = copy(src.font)
                dst.border = copy(src.border)
                dst.fill = copy(src.fill)
                dst.number_format = src.number_format
                dst.protection = copy(src.protection)
                dst.alignment = copy(src.alignment)
        if template_height:
            ws.row_dimensions[r].height = template_height
        def _to_number(value: Any) -> Any:
            if value is None:
                return None
            if isinstance(value, (int, float)):
                return value
            text = str(value).strip().replace(",", ".")
            if text == "":
                return None
            try:
                return float(text)
            except ValueError:
                return value

        _safe_set(ws.cell(r, 2), idx + 1)
        _safe_set(ws.cell(r, 3), row.get("name"))
        _safe_set(ws.cell(r, 4), row.get("type_mark"))
        _safe_set(ws.cell(r, 5), row.get("code"))
        _safe_set(ws.cell(r, 6), row.get("manufacturer"))
        _safe_set(ws.cell(r, 7), row.get("unit"))
        _safe_set(ws.cell(r, 8), _to_number(row.get("qty")))
        _safe_set(ws.cell(r, 9), None if mode == "without_price" else _to_number(row.get("price")))
        _safe_set(ws.cell(r, 11), row.get("note"))

    # Keep totals + VAT formulas as in template, but update the range end.
    totals_col = 10  # Column J
    if vat_row_label:
        totals_row = vat_row_label - 1
        totals_formula = f"=ОКРУГЛ(СУММ(J15:J{totals_row - 1});2)"
        _set_merged_value(totals_row, totals_col, totals_formula)
        _set_merged_value(vat_row_label, totals_col, f"=J{totals_row}*20/120")

    wb.save(export_path)


def _apply_kp_rows_to_db(tables: Dict[str, Any], rows: List[Dict[str, Any]], mode: str) -> None:
    item_map = {i.get("item_id"): i for i in tables["Items"]}
    proc_map = {p.get("item_id"): p for p in tables["Procurement"]}
    for row in rows:
        item_id = row.get("source_item_id")
        if not item_id:
            continue
        item = item_map.get(item_id)
        if item:
            item["name"] = row.get("name")
            item["type_mark"] = row.get("type_mark")
            item["code"] = row.get("code")
            item["manufacturer"] = row.get("manufacturer")
            item["unit"] = row.get("unit")
            item["qty"] = row.get("qty")
            item["note"] = row.get("note")
        if mode == "with_price":
            proc = proc_map.get(item_id)
            if proc is None:
                proc = {
                    "procurement_id": str(uuid.uuid4()),
                    "item_id": item_id,
                    "purchased": True,
                    "price": None,
                    "currency": "RUB",
                    "supplier": "",
                    "comment": "",
                    "updated_at": datetime.utcnow().isoformat(),
                }
                tables["Procurement"].append(proc)
                proc_map[item_id] = proc
            proc["price"] = row.get("price")
            proc["updated_at"] = datetime.utcnow().isoformat()


@app.get("/tasks")
def list_tasks(
    project_id: Optional[str] = None,
    type: Optional[str] = None,
    status: Optional[str] = None,
    system_unz: Optional[str] = None,
    request_type: Optional[str] = None,
    authorization: Optional[str] = Header(None),
) -> List[Dict[str, Any]]:
    user = get_optional_user(db, authorization)
    is_admin = _is_admin_user(user)
    is_executor = _is_executor_user(user)
    user_name = _normalize_name(user.get("full_name")) if user else ""
    tables = db.read_all()
    tasks = tables.get("Tasks", [])
    if project_id:
        tasks = [t for t in tasks if t.get("project_id") == project_id]
    if type:
        tasks = [t for t in tasks if t.get("type") == type]
    def _effective_task_status(task: Dict[str, Any], request: Optional[Dict[str, Any]] = None) -> str:
        raw_status = str(task.get("status") or "").strip()
        if raw_status == TASK_STATUS_DONE or task.get("done_at"):
            return TASK_STATUS_DONE
        executor_name = (
            str(task.get("executor_name") or task.get("assignee") or "").strip()
            or str((request or {}).get("executor_name") or "").strip()
        )
        return TASK_STATUS_IN_PROGRESS if executor_name else TASK_STATUS_UNASSIGNED

    request_map = {r.get("request_id"): r for r in tables.get("Requests", [])}
    project_map = {p.get("project_id"): p for p in tables.get("Projects", [])}
    spec_map = {s.get("spec_id"): s for s in tables.get("Specs", [])}
    users_phone_map = _phone_by_name_map(tables.get("Users", []))
    item_map = {i.get("item_id"): i for i in tables.get("Items", [])}
    request_items_map: Dict[str, List[Dict[str, Any]]] = {}
    for ri in tables.get("RequestItems", []):
        rid = ri.get("request_id")
        if rid:
            request_items_map.setdefault(rid, []).append(ri)

    system_filter = _normalize_name(system_unz).lower()
    enriched = []
    for task in tasks:
        row = dict(task)
        request = None
        if task.get("type") == "purchase_request":
            request = request_map.get(task.get("request_id"))
        row_status = _effective_task_status(task, request)
        row["status"] = row_status
        if task.get("type") == "purchase_request":
            if request:
                if request_type and str(request.get("type") or "") != request_type:
                    continue
                if not _request_visible_to_user(request, user):
                    continue
                project = project_map.get(request.get("project_id"))
                spec_name = ""
                try:
                    spec_ids = json.loads(request.get("spec_ids_json") or "[]")
                except json.JSONDecodeError:
                    spec_ids = []
                if spec_ids:
                    spec = spec_map.get(spec_ids[0])
                    spec_name = spec.get("spec_name") if spec else ""
                if not spec_name:
                    for ri in request_items_map.get(request.get("request_id"), []):
                        src_id = ri.get("source_item_id")
                        src_item = item_map.get(src_id) if src_id else None
                        spec_id = src_item.get("spec_id") if src_item else None
                        if spec_id:
                            spec = spec_map.get(spec_id)
                            spec_name = spec.get("spec_name") if spec else ""
                            if spec_name:
                                break
                executor_name = (
                    str(task.get("executor_name") or "").strip()
                    or str(task.get("assignee") or "").strip()
                    or str(request.get("executor_name") or "").strip()
                )
                assigned_by_name = request.get("assigned_by_name") or ""
                assigned_by_phone = _resolve_phone_for_name(
                    assigned_by_name,
                    users_phone_map,
                    fallback=request.get("assigned_by_phone") or request.get("created_by_phone") or "",
                )
                executor_phone = _resolve_phone_for_name(
                    executor_name,
                    users_phone_map,
                    fallback=request.get("executor_phone") or "",
                )
                row.update(
                    {
                        "project_name": project.get("project_name") if project else "",
                        "spec_name": spec_name,
                        "request_type": request.get("type") or "spec",
                        "system_unz": request.get("system_unz") or "",
                        "system_name": request.get("system_name") or "",
                        "assigned_by_name": assigned_by_name,
                        "assigned_by_phone": assigned_by_phone,
                        "executor_name": executor_name,
                        "executor_phone": executor_phone,
                        "author_name": task.get("author_name") or request.get("created_by_name") or "",
                        "author_phone": task.get("author_phone") or request.get("created_by_phone") or "",
                        "priority": request.get("priority") or "",
                    }
                )
        resolved_executor = _normalize_name(
            row.get("executor_name")
            or row.get("assignee")
            or (request.get("executor_name") if request else "")
            or ""
        )
        if is_executor and not is_admin:
            if row_status != TASK_STATUS_UNASSIGNED and resolved_executor.lower() != user_name.lower():
                continue
        if status and row_status != status:
            continue
        if system_filter:
            row_system_unz = _normalize_name(row.get("system_unz")).lower()
            row_system_name = _normalize_name(row.get("system_name")).lower()
            if row_system_unz != system_filter and row_system_name != system_filter:
                continue
        enriched.append(row)
    return enriched


@app.post("/tasks")
def create_task(
    project_id: str = Form(...),
    title: str = Form(...),
    description: Optional[str] = Form(None),
    assignee: Optional[str] = Form(None),
    due_date: Optional[str] = Form(None),
    type: str = Form("generic"),
    request_id: Optional[str] = Form(None),
    status: str = Form("Todo"),
    _: None = Depends(admin_required),
) -> Dict[str, Any]:
    task = {
        "task_id": str(uuid.uuid4()),
        "project_id": project_id,
        "type": type,
        "request_id": request_id or "",
        "title": title,
        "description": description or "",
        "assignee": assignee or "",
        "due_date": due_date or "",
        "status": status,
        "created_at": datetime.utcnow().isoformat(),
        "done_at": "",
        "completed_by_name": "",
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Tasks"].append(task)

    db.with_write("create_task", "admin", {"project_id": project_id, "title": title}, _write)
    return task


@app.get("/tasks/{task_id}")
def get_task(task_id: str, authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    tables = db.read_all()
    task = next((t for t in tables["Tasks"] if t.get("task_id") == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("type") != "purchase_request":
        return {"task": task}

    request = next((r for r in tables["Requests"] if r.get("request_id") == task.get("request_id")), None)
    if request and not _request_visible_to_user(request, user):
        raise HTTPException(status_code=403, detail="Forbidden")
    users_phone_map = _phone_by_name_map(tables.get("Users", []))
    request_payload = dict(request) if request else None
    if request_payload:
        request_payload["assigned_by_phone"] = _resolve_phone_for_name(
            request_payload.get("assigned_by_name"),
            users_phone_map,
            fallback=request_payload.get("assigned_by_phone") or request_payload.get("created_by_phone") or "",
        )
        request_payload["executor_phone"] = _resolve_phone_for_name(
            request_payload.get("executor_name"),
            users_phone_map,
            fallback=request_payload.get("executor_phone") or "",
        )
    task_payload = dict(task)
    task_executor_name = _normalize_name(
        task_payload.get("executor_name")
        or task_payload.get("assignee")
        or (request_payload or {}).get("executor_name")
        or ""
    )
    task_payload["assigned_by_phone"] = _resolve_phone_for_name(
        request_payload.get("assigned_by_name") if request_payload else "",
        users_phone_map,
        fallback=(request_payload or {}).get("assigned_by_phone") or "",
    )
    task_payload["executor_phone"] = _resolve_phone_for_name(
        task_executor_name,
        users_phone_map,
        fallback=(request_payload or {}).get("executor_phone") or "",
    )
    items = [i for i in tables.get("RequestItems", []) if i.get("request_id") == task.get("request_id")]
    # Attach spec qty for spec-sourced items.
    item_map = {i.get("item_id"): i for i in tables.get("Items", [])}
    enriched_items = []
    for item in items:
        spec_qty = None
        source_item_id = item.get("source_item_id")
        if source_item_id and source_item_id in item_map:
            spec_qty = item_map[source_item_id].get("qty")
        row = dict(item)
        row["spec_qty"] = spec_qty
        enriched_items.append(row)
    return {"task": task_payload, "request": request_payload, "items": enriched_items}


@app.post("/tasks/{task_id}/assign")
def assign_task(
    task_id: str,
    payload: TaskAssignPayload = Body(...),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    is_admin = _is_admin_user(user)
    if not _is_executor_user(user) and not is_admin:
        raise HTTPException(status_code=403, detail="Only task_executor can assign task to self")
    tables = db.read_all()
    task = next((t for t in tables["Tasks"] if t.get("task_id") == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("type") != "purchase_request":
        raise HTTPException(status_code=400, detail="Task is not purchase_request")
    if task.get("status") == TASK_STATUS_DONE or task.get("done_at"):
        raise HTTPException(status_code=400, detail="Task already completed")

    requested_executor = _normalize_name(payload.executor_name)
    executor_name = _normalize_name(user.get("full_name"))
    if is_admin:
        if not requested_executor:
            raise HTTPException(status_code=400, detail="executor_name required for admin assignment")
        if requested_executor not in EXECUTORS:
            raise HTTPException(status_code=400, detail="executor_name must be one of configured executors")
        executor_name = requested_executor
    else:
        if not executor_name or executor_name not in EXECUTORS:
            raise HTTPException(status_code=403, detail="Only configured executors can assign task")
        if requested_executor and requested_executor != executor_name:
            raise HTTPException(status_code=403, detail="Executor can assign only self")
    current_executor = _normalize_name(task.get("executor_name") or task.get("assignee"))
    if not is_admin and current_executor and current_executor != executor_name:
        raise HTTPException(status_code=409, detail="Task already assigned to another executor")

    request = next((r for r in tables["Requests"] if r.get("request_id") == task.get("request_id")), None)
    if request and not _request_visible_to_user(request, user):
        raise HTTPException(status_code=403, detail="Forbidden")

    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        updated_task: Dict[str, Any] = {}
        for row in tables.get("Tasks", []):
            if row.get("task_id") == task_id:
                row["executor_name"] = executor_name
                row["assignee"] = executor_name
                row["status"] = TASK_STATUS_IN_PROGRESS
                if not row.get("started_at"):
                    row["started_at"] = now
                updated_task = dict(row)
                break
        if request:
            users_phone_map = _phone_by_name_map(tables.get("Users", []))
            executor_phone = _resolve_phone_for_name(executor_name, users_phone_map, fallback=user.get("phone"))
            for row in tables.get("Requests", []):
                if row.get("request_id") == request.get("request_id"):
                    row["executor_name"] = executor_name
                    row["executor_phone"] = executor_phone
                    break
        return updated_task

    updated_task = db.with_write(
        "task_assign_executor",
        "admin",
        {"task_id": task_id, "executor_name": executor_name},
        _write,
    )
    return {"status": "ok", "task": updated_task}


@app.post("/tasks/{task_id}/update")
def update_task(
    task_id: str,
    payload: TaskUpdatePayload = Body(...),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    is_admin = _is_admin_user(user)
    tables = db.read_all()
    task = next((t for t in tables["Tasks"] if t.get("task_id") == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("type") != "purchase_request":
        raise HTTPException(status_code=400, detail="Task is not purchase_request")
    if task.get("status") == TASK_STATUS_DONE:
        raise HTTPException(status_code=400, detail="Task already completed")

    if not _is_executor_user(user) and not is_admin:
        raise HTTPException(status_code=403, detail="Only executor can update task")
    executor_name = str(task.get("executor_name") or task.get("assignee") or "").strip()
    if not executor_name:
        raise HTTPException(status_code=400, detail="Task executor not assigned")
    if not is_admin and _normalize_name(user.get("full_name")) != executor_name:
        raise HTTPException(status_code=403, detail="Only assigned executor can update task")

    request = next((r for r in tables["Requests"] if r.get("request_id") == task.get("request_id")), None)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found for task")
    if not _request_visible_to_user(request, user):
        raise HTTPException(status_code=403, detail="Forbidden")

    items_by_id = {i.get("request_item_id"): i for i in tables.get("RequestItems", [])}
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        req_items = [i for i in tables.get("RequestItems", []) if i.get("request_id") == request.get("request_id")]
        item_map = {i.get("request_item_id"): i for i in req_items}
        for entry in payload.items:
            item = item_map.get(entry.request_item_id)
            if not item:
                continue
            req_qty = float(item.get("qty_request") or 0)
            if req_qty <= 0:
                if (
                    entry.purchased
                    or entry.not_purchased
                    or (entry.purchased_qty not in (None, "", 0, 0.0))
                    or (entry.note or "").strip()
                ):
                    raise HTTPException(status_code=400, detail="Cannot update items without qty_request")
                continue
            purchased = bool(entry.purchased)
            not_purchased = bool(entry.not_purchased)
            if purchased and not_purchased:
                raise HTTPException(status_code=400, detail="purchased and not_purchased are mutually exclusive")
            if not_purchased and not (entry.note or "").strip():
                raise HTTPException(status_code=400, detail="note required for not_purchased")

            purchased_qty: Optional[float]
            if entry.purchased_qty is None or entry.purchased_qty == "":
                purchased_qty = None
            else:
                try:
                    purchased_qty = float(entry.purchased_qty)
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail="purchased_qty must be a number")
            if not_purchased and purchased_qty not in (None, 0, 0.0):
                raise HTTPException(status_code=400, detail="not_purchased cannot have purchased_qty")

            if purchased:
                if purchased_qty is None:
                    purchased_qty = req_qty
                item["purchased_qty"] = purchased_qty
                item["state"] = "purchased"
                item["not_purchased"] = False
            elif not_purchased:
                item["not_purchased"] = True
                item["purchased_qty"] = 0
                item["state"] = "cancelled"
            else:
                item["not_purchased"] = False
                if purchased_qty is not None:
                    if purchased_qty < 0:
                        raise HTTPException(status_code=400, detail="purchased_qty must be >= 0")
                    item["purchased_qty"] = purchased_qty
                    if purchased_qty >= req_qty and req_qty > 0:
                        item["state"] = "purchased"
                    else:
                        item["state"] = "in_request"
                else:
                    if float(item.get("purchased_qty") or 0) <= 0:
                        item["state"] = "in_request"

            item["note_task"] = (entry.note or "").strip()
            item["updated_at"] = now

        has_not_purchased = any(_to_bool(i.get("not_purchased")) for i in req_items)
        request["has_not_purchased"] = bool(has_not_purchased)
        for row in tables.get("Tasks", []):
            if row.get("task_id") == task_id:
                if row.get("status") in ["", "Todo", TASK_STATUS_UNASSIGNED]:
                    row["status"] = TASK_STATUS_IN_PROGRESS
                    if not row.get("started_at"):
                        row["started_at"] = now
                break
        return request

    updated_request = db.with_write(
        "task_update_items",
        "admin",
        {"task_id": task_id, "count": len(payload.items)},
        _write,
    )
    return {"status": "ok", "request": updated_request}


def _task_item_resolved(item: Dict[str, Any]) -> bool:
    if _to_bool(item.get("not_purchased")):
        return True
    req_qty = float(item.get("qty_request") or 0)
    purchased_qty = float(item.get("purchased_qty") or 0)
    if req_qty <= 0:
        return True
    return purchased_qty > 0


@app.post("/tasks/{task_id}/complete")
def complete_task(
    task_id: str,
    authorization: Optional[str] = Header(None),
    x_admin_password: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    is_admin = _is_admin_user(user)
    tables = db.read_all()
    task = next((t for t in tables["Tasks"] if t.get("task_id") == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("type") != "purchase_request":
        raise HTTPException(status_code=400, detail="Task is not purchase_request")
    if task.get("status") == TASK_STATUS_DONE:
        return {"status": "ok", "task": task}

    if not _is_executor_user(user) and not is_admin:
        raise HTTPException(status_code=403, detail="Only executor can complete task")
    executor_name = str(task.get("executor_name") or task.get("assignee") or "").strip()
    if not executor_name and not is_admin:
        raise HTTPException(status_code=400, detail="Task executor not assigned")
    if not is_admin and _normalize_name(user.get("full_name")) != executor_name:
        raise HTTPException(status_code=403, detail="Only assigned executor can complete task")

    request = next((r for r in tables["Requests"] if r.get("request_id") == task.get("request_id")), None)
    if request and not _request_visible_to_user(request, user):
        raise HTTPException(status_code=403, detail="Forbidden")

    req_items = [i for i in tables.get("RequestItems", []) if i.get("request_id") == task.get("request_id")]
    if not req_items:
        raise HTTPException(status_code=400, detail="Task has no items")

    completed_by = _normalize_name(user.get("full_name")) if user else ""
    if not completed_by:
        completed_by = executor_name
    if not completed_by and is_admin:
        completed_by = "admin"
    done_at = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for row in tables.get("Tasks", []):
            if row.get("task_id") == task_id:
                row["status"] = TASK_STATUS_DONE
                row["done_at"] = done_at
                row["completed_by_name"] = completed_by
                return row
        return {}

    updated_task = db.with_write(
        "task_complete",
        "admin",
        {"task_id": task_id},
        _write,
    )
    return {"status": "ok", "task": updated_task}


@app.delete("/tasks/{task_id}")
def delete_task(task_id: str, authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    tables = db.read_all()
    task = next((t for t in tables["Tasks"] if t.get("task_id") == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("type") == "purchase_request":
        request = next(
            (r for r in tables["Requests"] if r.get("request_id") == task.get("request_id")), None
        )
        if request and not _request_visible_to_user(request, user):
            raise HTTPException(status_code=403, detail="Forbidden")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        tables["Tasks"] = [t for t in tables.get("Tasks", []) if t.get("task_id") != task_id]
        return {"status": "ok"}

    return db.with_write("delete_task", "admin", {"task_id": task_id}, _write)


@app.get("/assignments")
def list_assignments(
    scope: Optional[str] = None,
    status: Optional[str] = None,
    assigned_by_id: Optional[str] = None,
    assignee_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
) -> List[Dict[str, Any]]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    is_admin = _is_admin_user(user)
    tables = db.read_all()
    assignments = tables.get("Assignments", [])

    if is_admin and scope in {"created", "assigned"}:
        scope = None
    if scope == "created":
        assignments = [a for a in assignments if _assignment_assigned_by_user(a, user)]
    elif scope == "assigned":
        assignments = [a for a in assignments if _assignment_assigned_to_user(a, user)]
    else:
        if not is_admin:
            assignments = [
                a
                for a in assignments
                if _assignment_assigned_by_user(a, user) or _assignment_assigned_to_user(a, user)
            ]

    if assigned_by_id:
        if not is_admin and assigned_by_id != str(user.get("user_id") or ""):
            raise HTTPException(status_code=403, detail="Forbidden")
        assignments = [a for a in assignments if str(a.get("assigned_by_id") or "") == assigned_by_id]

    if assignee_id:
        if not is_admin and assignee_id != str(user.get("user_id") or ""):
            raise HTTPException(status_code=403, detail="Forbidden")
        assignments = [a for a in assignments if str(a.get("assignee_id") or "") == assignee_id]

    if status:
        assignments = [a for a in assignments if str(a.get("status") or "") == status]

    assignments.sort(key=lambda a: str(a.get("created_at") or ""), reverse=True)
    return [_assignment_payload(a) for a in assignments]


@app.post("/assignments")
def create_assignment(
    assigned_by_id: Optional[str] = Form(None),
    assignee_id: Optional[str] = Form(None),
    due_date: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    users = [
        u
        for u in tables.get("Users", [])
        if u.get("full_name") and _to_bool(u.get("is_active")) is not False
    ]
    users_by_id = {str(u.get("user_id") or ""): u for u in users if u.get("user_id")}

    assigned_by_user = users_by_id.get(str(assigned_by_id or "").strip()) if assigned_by_id else user
    if not assigned_by_user:
        raise HTTPException(status_code=400, detail="assigned_by_id required")
    if not assignee_id:
        raise HTTPException(status_code=400, detail="assignee_id required")
    assignee_user = users_by_id.get(str(assignee_id).strip())
    if not assignee_user:
        raise HTTPException(status_code=400, detail="assignee_id not found")

    assignment_id = uuid.uuid4().hex
    attachment_name = ""
    attachment_path = ""
    if file is not None:
        attachment_name, attachment_path = _store_assignment_file(assignment_id, file, "task")

    assignment = {
        "assignment_id": assignment_id,
        "assigned_by_id": str(assigned_by_user.get("user_id") or ""),
        "assigned_by_name": _normalize_name(assigned_by_user.get("full_name")),
        "assignee_id": str(assignee_user.get("user_id") or ""),
        "assignee_name": _normalize_name(assignee_user.get("full_name")),
        "due_date": (due_date or "").strip(),
        "priority": (priority or "").strip(),
        "description": (description or "").strip(),
        "attachment_name": attachment_name,
        "attachment_path": attachment_path,
        "status": ASSIGNMENT_STATUS_OPEN,
        "created_at": datetime.utcnow().isoformat(),
        "completed_at": "",
        "completed_by_id": "",
        "completed_by_name": "",
        "result_note": "",
        "result_worked_minutes": "",
        "result_file_name": "",
        "result_file_path": "",
    }
    notify_row = _create_notification_row(
        assignment["assignee_id"],
        NOTIFY_ASSIGNMENT_NEW,
        "Новое поручение",
        f"{assignment.get('description') or 'Поручение'} · От: {assignment.get('assigned_by_name') or ''}",
        entity_type="assignment",
        entity_id=assignment_id,
        data={"assignment_id": assignment_id},
    )

    def _write(tables: Dict[str, Any]) -> None:
        tables["Assignments"].append(assignment)
        tables["Notifications"].append(notify_row)

    actor = str(user.get("username") or user.get("full_name") or "user")
    db.with_write(
        "create_assignment",
        actor,
        {"assignment_id": assignment_id, "assignee_id": assignee_user.get("user_id")},
        _write,
    )
    return _assignment_payload(assignment)


@app.post("/assignments/{assignment_id}/complete")
def complete_assignment(
    assignment_id: str,
    result_note: Optional[str] = Form(None),
    worked_hours: Optional[str] = Form(None),
    worked_minutes: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    tables = db.read_all()
    assignment = next(
        (a for a in tables.get("Assignments", []) if a.get("assignment_id") == assignment_id),
        None,
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    is_admin = _is_admin_user(user)
    if not is_admin and not _assignment_assigned_to_user(assignment, user):
        raise HTTPException(status_code=403, detail="Forbidden")
    if assignment.get("status") == ASSIGNMENT_STATUS_DONE:
        return _assignment_payload(assignment)

    def _parse_int(value: Optional[str]) -> Optional[int]:
        if value is None:
            return None
        text = str(value).strip()
        if text == "":
            return None
        try:
            return int(text)
        except ValueError:
            return None

    hours = _parse_int(worked_hours)
    minutes = _parse_int(worked_minutes)
    if hours is None and minutes is None:
        total_minutes: Optional[int] = None
    else:
        hours = max(0, hours or 0)
        minutes = max(0, minutes or 0)
        total_minutes = hours * 60 + minutes

    result_file_name = assignment.get("result_file_name") or ""
    result_file_path = assignment.get("result_file_path") or ""
    if file is not None:
        result_file_name, result_file_path = _store_assignment_file(assignment_id, file, "result")

    completed_by_name = _normalize_name(user.get("full_name"))
    completed_by_id = str(user.get("user_id") or "")
    completed_at = datetime.utcnow().isoformat()
    notify_rows: List[Dict[str, Any]] = []
    assigned_by_id = str(assignment.get("assigned_by_id") or "").strip()
    if assigned_by_id:
        notify_rows.append(
            _create_notification_row(
                assigned_by_id,
                NOTIFY_ASSIGNMENT_DONE,
                "Поручение выполнено",
                f"{assignment.get('description') or 'Поручение'} · Исполнитель: {assignment.get('assignee_name') or ''}",
                entity_type="assignment",
                entity_id=assignment_id,
                data={"assignment_id": assignment_id},
            )
        )

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for row in tables.get("Assignments", []):
            if row.get("assignment_id") != assignment_id:
                continue
            row["status"] = ASSIGNMENT_STATUS_DONE
            row["completed_at"] = completed_at
            row["completed_by_id"] = completed_by_id
            row["completed_by_name"] = completed_by_name
            row["result_note"] = (result_note or "").strip()
            row["result_worked_minutes"] = "" if total_minutes is None else total_minutes
            row["result_file_name"] = result_file_name
            row["result_file_path"] = result_file_path
            if notify_rows:
                tables["Notifications"].extend(notify_rows)
            return dict(row)
        return {}

    actor = str(user.get("username") or user.get("full_name") or "user")
    updated = db.with_write(
        "complete_assignment",
        actor,
        {"assignment_id": assignment_id},
        _write,
    )
    return _assignment_payload(updated)


@app.get("/assignments/{assignment_id}/file")
def assignment_file(
    assignment_id: str,
    authorization: Optional[str] = Header(None),
) -> Response:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    assignment = next(
        (a for a in tables.get("Assignments", []) if a.get("assignment_id") == assignment_id),
        None,
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if not _is_admin_user(user) and not (
        _assignment_assigned_by_user(assignment, user) or _assignment_assigned_to_user(assignment, user)
    ):
        raise HTTPException(status_code=403, detail="Forbidden")
    stored_path = Path(assignment.get("attachment_path") or "")
    if not stored_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    filename = assignment.get("attachment_name") or stored_path.name
    return FileResponse(stored_path, filename=filename)


@app.get("/assignments/{assignment_id}/result")
def assignment_result_file(
    assignment_id: str,
    authorization: Optional[str] = Header(None),
) -> Response:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    assignment = next(
        (a for a in tables.get("Assignments", []) if a.get("assignment_id") == assignment_id),
        None,
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if not _is_admin_user(user) and not (
        _assignment_assigned_by_user(assignment, user) or _assignment_assigned_to_user(assignment, user)
    ):
        raise HTTPException(status_code=403, detail="Forbidden")
    stored_path = Path(assignment.get("result_file_path") or "")
    if not stored_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    filename = assignment.get("result_file_name") or stored_path.name
    return FileResponse(stored_path, filename=filename)


@app.delete("/assignments/{assignment_id}")
def delete_assignment(
    assignment_id: str,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    assignment = next(
        (a for a in tables.get("Assignments", []) if a.get("assignment_id") == assignment_id),
        None,
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if not _is_admin_user(user) and not _assignment_assigned_by_user(assignment, user):
        raise HTTPException(status_code=403, detail="Forbidden")

    attachment_path = str(assignment.get("attachment_path") or "")
    result_file_path = str(assignment.get("result_file_path") or "")

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        tables["Assignments"] = [
            a for a in tables.get("Assignments", []) if a.get("assignment_id") != assignment_id
        ]
        return {"status": "ok"}

    result = db.with_write("delete_assignment", "admin", {"assignment_id": assignment_id}, _write)

    for path in [attachment_path, result_file_path]:
        if not path:
            continue
        file_path = Path(path)
        if file_path.exists():
            try:
                file_path.unlink()
            except Exception:
                pass
    assignment_dir = settings.uploads_dir / "assignments" / assignment_id
    if assignment_dir.exists():
        try:
            assignment_dir.rmdir()
        except Exception:
            pass
    return result


@app.get("/notifications")
def list_notifications(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    overdue_notes = _build_overdue_notifications_for_user(user, tables)
    if overdue_notes:
        actor = str(user.get("username") or user.get("full_name") or "user")

        def _write(tables: Dict[str, Any]) -> None:
            tables["Notifications"].extend(overdue_notes)

        db.with_write("notify_overdue", actor, {"count": len(overdue_notes)}, _write)
        tables = db.read_all()

    user_id = str(user.get("user_id") or "").strip()
    notes = [n for n in tables.get("Notifications", []) if str(n.get("user_id") or "") == user_id]
    notes.sort(key=lambda n: str(n.get("created_at") or ""), reverse=True)
    payload = [_notification_payload(n) for n in notes]
    unread_count = len([n for n in payload if not n.get("is_read")])
    return {"items": payload, "unread_count": unread_count}


@app.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    user_id = str(user.get("user_id") or "").strip()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for row in tables.get("Notifications", []):
            if row.get("notification_id") == notification_id and str(row.get("user_id") or "") == user_id:
                row["read_at"] = now
                return dict(row)
        raise HTTPException(status_code=404, detail="Notification not found")

    updated = db.with_write(
        "notification_read",
        str(user.get("username") or user.get("full_name") or "user"),
        {"notification_id": notification_id},
        _write,
    )
    return _notification_payload(updated)


@app.post("/notifications/read-all")
def mark_all_notifications_read(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    user_id = str(user.get("user_id") or "").strip()
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        count = 0
        for row in tables.get("Notifications", []):
            if str(row.get("user_id") or "") == user_id and not row.get("read_at"):
                row["read_at"] = now
                count += 1
        return {"updated": count}

    result = db.with_write(
        "notification_read_all",
        str(user.get("username") or user.get("full_name") or "user"),
        {"user_id": user_id},
        _write,
    )
    return result


@app.post("/notifications/clear")
def clear_notifications(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    user_id = str(user.get("user_id") or "").strip()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        before = len(tables.get("Notifications", []))
        tables["Notifications"] = [
            n for n in tables.get("Notifications", []) if str(n.get("user_id") or "") != user_id
        ]
        after = len(tables.get("Notifications", []))
        return {"deleted": before - after}

    result = db.with_write(
        "notification_clear",
        str(user.get("username") or user.get("full_name") or "user"),
        {"user_id": user_id},
        _write,
    )
    return result


@app.get("/chat/messages")
def list_chat_messages(
    project_id: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id required")
    tables = db.read_all()
    messages = [m for m in tables.get("ChatMessages", []) if m.get("project_id") == project_id]
    messages.sort(key=lambda m: str(m.get("created_at") or ""))
    total = len(messages)
    start = max(0, offset)
    end = start + max(1, min(limit, 500))
    sliced = messages[start:end]
    return {"items": [_chat_payload(m) for m in sliced], "total": total}


@app.post("/chat/messages")
def create_chat_message(
    project_id: str = Form(...),
    text: Optional[str] = Form(None),
    files: List[UploadFile] = File(None),
    user: Optional[Dict[str, Any]] = Depends(user_required),
) -> Dict[str, Any]:
    safe_text = (text or "").strip()
    files_list = [f for f in (files or []) if f]
    if not safe_text and not files_list:
        raise HTTPException(status_code=400, detail="text or file required")
    message_id = uuid.uuid4().hex
    attachments = _store_chat_files(message_id, files_list) if files_list else []
    now = datetime.utcnow().isoformat()
    message = {
        "message_id": message_id,
        "project_id": project_id,
        "user_id": str(user.get("user_id") or ""),
        "user_name": _normalize_name(user.get("full_name")),
        "user_phone": _normalize_phone(user.get("phone")),
        "text": safe_text,
        "attachments_json": json.dumps(attachments, ensure_ascii=False),
        "created_at": now,
        "edited_at": "",
        "deleted_at": "",
    }

    def _delete_message_files(row: Dict[str, Any]) -> None:
        raw = row.get("attachments_json") or "[]"
        try:
            parsed = json.loads(raw) if raw else []
        except json.JSONDecodeError:
            parsed = []
        for item in parsed:
            path = Path(item.get("path") or "")
            if path.exists():
                try:
                    path.unlink()
                except Exception:
                    pass
        msg_dir = settings.uploads_dir / "chat" / str(row.get("message_id") or "")
        if msg_dir.exists():
            try:
                msg_dir.rmdir()
            except Exception:
                pass

    def _write(tables: Dict[str, Any]) -> None:
        tables["ChatMessages"].append(message)
        project_messages = [m for m in tables.get("ChatMessages", []) if m.get("project_id") == project_id]
        project_messages.sort(key=lambda m: str(m.get("created_at") or ""))
        while len(project_messages) > 200:
            oldest = project_messages.pop(0)
            tables["ChatMessages"] = [
                m for m in tables.get("ChatMessages", []) if m.get("message_id") != oldest.get("message_id")
            ]
            _delete_message_files(oldest)

    db.with_write(
        "chat_message_create",
        str(user.get("username") or user.get("full_name") or "user"),
        {"project_id": project_id, "message_id": message_id},
        _write,
    )
    return _chat_payload(message)


class ChatUpdatePayload(BaseModel):
    text: str


@app.patch("/chat/messages/{message_id}")
def update_chat_message(
    message_id: str,
    payload: ChatUpdatePayload,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    msg = next((m for m in tables.get("ChatMessages", []) if m.get("message_id") == message_id), None)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    if msg.get("deleted_at"):
        raise HTTPException(status_code=400, detail="Message deleted")
    is_admin = _is_admin_user(user)
    if not is_admin and str(msg.get("user_id") or "") != str(user.get("user_id") or ""):
        raise HTTPException(status_code=403, detail="Forbidden")
    new_text = str(payload.text or "").strip()
    if not new_text:
        raise HTTPException(status_code=400, detail="text required")
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for row in tables.get("ChatMessages", []):
            if row.get("message_id") == message_id:
                row["text"] = new_text
                row["edited_at"] = now
                return dict(row)
        raise HTTPException(status_code=404, detail="Message not found")

    updated = db.with_write(
        "chat_message_update",
        str(user.get("username") or user.get("full_name") or "user"),
        {"message_id": message_id},
        _write,
    )
    return _chat_payload(updated)


@app.delete("/chat/messages/{message_id}")
def delete_chat_message(
    message_id: str,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    msg = next((m for m in tables.get("ChatMessages", []) if m.get("message_id") == message_id), None)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    is_admin = _is_admin_user(user)
    if not is_admin and str(msg.get("user_id") or "") != str(user.get("user_id") or ""):
        raise HTTPException(status_code=403, detail="Forbidden")
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> Dict[str, Any]:
        for row in tables.get("ChatMessages", []):
            if row.get("message_id") == message_id:
                row["deleted_at"] = now
                row["edited_at"] = row.get("edited_at") or ""
                return dict(row)
        raise HTTPException(status_code=404, detail="Message not found")

    deleted = db.with_write(
        "chat_message_delete",
        str(user.get("username") or user.get("full_name") or "user"),
        {"message_id": message_id},
        _write,
    )
    return _chat_payload(deleted)


@app.get("/chat/messages/{message_id}/file/{file_id}")
def chat_message_file(
    message_id: str,
    file_id: str,
    authorization: Optional[str] = Header(None),
) -> Response:
    user = get_optional_user(db, authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Authorization required")
    tables = db.read_all()
    msg = next((m for m in tables.get("ChatMessages", []) if m.get("message_id") == message_id), None)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    raw = msg.get("attachments_json") or "[]"
    try:
        parsed = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        parsed = []
    match = next((a for a in parsed if str(a.get("file_id") or "") == file_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="File not found")
    stored_path = Path(match.get("path") or "")
    if not stored_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    filename = match.get("name") or stored_path.name
    return FileResponse(stored_path, filename=filename)

def _filter_diff_q(diff: Dict[str, Any], q: Optional[str]) -> Dict[str, Any]:
    if not q:
        return diff
    q_norm = q.strip().lower()

    def _match(item: Dict[str, Any]) -> bool:
        hay = " ".join(
            str(item.get(k) or "")
            for k in ["name", "type_mark", "vendor", "manufacturer", "article", "code", "note"]
        ).lower()
        return q_norm in hay

    return {
        "added": [i for i in diff.get("added", []) if _match(i)],
        "removed": [i for i in diff.get("removed", []) if _match(i)],
        "changed": [c for c in diff.get("changed", []) if _match(c.get("after", {}))],
    }


@app.get("/compare/specs")
def compare_specs(
    project_id: str,
    spec_a: str,
    spec_b: str,
    only_qty: bool = False,
    only_mfg_article: bool = False,
    q: Optional[str] = None,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    tables = db.read_all()
    user = get_optional_user(db, authorization)
    project = next((p for p in tables["Projects"] if p.get("project_id") == project_id), None)
    if not project or (_is_tech_user(user) and not _project_visible_to_user(project, user)):
        raise HTTPException(status_code=404, detail="Project not found")
    items = [i for i in tables["Items"] if i.get("project_id") == project_id]
    items_a = [i for i in items if i.get("spec_id") == spec_a]
    items_b = [i for i in items if i.get("spec_id") == spec_b]
    diff = diff_items(items_a, items_b)
    diff = filter_changes(diff, only_qty=only_qty, only_mfg_article=only_mfg_article)
    diff = _filter_diff_q(diff, q)
    return diff


@app.get("/compare/projects")
def compare_projects(
    project_a: str,
    project_b: str,
    only_qty: bool = False,
    only_mfg_article: bool = False,
    q: Optional[str] = None,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    tables = db.read_all()
    user = get_optional_user(db, authorization)
    if _is_tech_user(user):
        proj_map = {p.get("project_id"): p for p in tables.get("Projects", [])}
        pa = proj_map.get(project_a)
        pb = proj_map.get(project_b)
        if not pa or not pb:
            raise HTTPException(status_code=404, detail="Project not found")
        if not _project_visible_to_user(pa, user) or not _project_visible_to_user(pb, user):
            raise HTTPException(status_code=404, detail="Project not found")
    items_a = [i for i in tables["Items"] if i.get("project_id") == project_a]
    items_b = [i for i in tables["Items"] if i.get("project_id") == project_b]
    diff = diff_items(items_a, items_b)
    diff = filter_changes(diff, only_qty=only_qty, only_mfg_article=only_mfg_article)
    diff = _filter_diff_q(diff, q)
    return diff
