from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional
import uuid

from fastapi import Header, HTTPException
from passlib.context import CryptContext

from .config import settings
from .excel_db import ExcelDB


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    return pwd_context.verify(password, password_hash)


def _token_from_auth_header(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2:
        return None
    if parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    return text in ["true", "1", "yes", "y", "\u0434\u0430"]


def _parse_dt(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _touch_user_last_seen(db: ExcelDB, user: Dict[str, Any]) -> None:
    user_id = user.get("user_id")
    if not user_id:
        return
    now = datetime.utcnow()
    last_seen = _parse_dt(user.get("last_seen_at"))
    if last_seen and (now - last_seen).total_seconds() < 60:
        return

    def _write(tables: Dict[str, Any]) -> None:
        for row in tables.get("Users", []):
            if row.get("user_id") == user_id:
                row["last_seen_at"] = now.isoformat()
                row["updated_at"] = now.isoformat()
                break

    db.with_write("auth_touch_user", "auth", {"user_id": user_id}, _write)


def create_session(db: ExcelDB, user: Dict[str, Any]) -> Dict[str, Any]:
    token = uuid.uuid4().hex
    now = datetime.utcnow()
    session_row = {
        "session_id": uuid.uuid4().hex,
        "token": token,
        "user_id": user.get("user_id"),
        "expires_at": (now + timedelta(days=settings.session_ttl_days)).isoformat(),
        "created_at": now.isoformat(),
        "revoked_at": "",
    }

    def _write(tables: Dict[str, Any]) -> None:
        tables["Sessions"].append(session_row)

    db.with_write("auth_create_session", "auth", {"user_id": user.get("user_id")}, _write)
    return session_row


def get_current_user(
    db: ExcelDB,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    token = _token_from_auth_header(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authorization required")

    tables = db.read_all()
    sessions = tables.get("Sessions", [])
    users = tables.get("Users", [])
    session = next((s for s in sessions if s.get("token") == token and not s.get("revoked_at")), None)
    if not session:
        raise HTTPException(status_code=401, detail="Session expired")
    expires_at = _parse_dt(session.get("expires_at"))
    if not expires_at or expires_at < datetime.utcnow():
        raise HTTPException(status_code=401, detail="Session expired")

    user = next(
        (
            u
            for u in users
            if u.get("user_id") == session.get("user_id") and _to_bool(u.get("is_active"))
        ),
        None,
    )
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    _touch_user_last_seen(db, user)
    return user


def get_optional_user(
    db: ExcelDB,
    authorization: Optional[str] = Header(None),
) -> Optional[Dict[str, Any]]:
    token = _token_from_auth_header(authorization)
    if not token:
        return None
    tables = db.read_all()
    sessions = tables.get("Sessions", [])
    users = tables.get("Users", [])
    session = next((s for s in sessions if s.get("token") == token and not s.get("revoked_at")), None)
    if not session:
        return None
    expires_at = _parse_dt(session.get("expires_at"))
    if not expires_at or expires_at < datetime.utcnow():
        return None
    user = next(
        (
            u
            for u in users
            if u.get("user_id") == session.get("user_id") and _to_bool(u.get("is_active"))
        ),
        None,
    )
    if user:
        _touch_user_last_seen(db, user)
    return user


def revoke_session(db: ExcelDB, token: str) -> None:
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        for session in tables.get("Sessions", []):
            if session.get("token") == token and not session.get("revoked_at"):
                session["revoked_at"] = now
                break

    db.with_write("auth_revoke_session", "auth", {"token": token}, _write)
