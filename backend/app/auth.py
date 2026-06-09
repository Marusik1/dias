from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional
import uuid

from fastapi import Header, HTTPException
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .config import settings
from .db.models import Session as DbSession
from .db.models import User


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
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


def create_session(db: Session, user: User) -> DbSession:
    token = uuid.uuid4().hex
    expires_at = datetime.utcnow() + timedelta(days=settings.session_ttl_days)
    session = DbSession(token=token, user_id=user.id, expires_at=expires_at)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_current_user(
    db: Session,
    authorization: Optional[str] = Header(None),
) -> User:
    token = _token_from_auth_header(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authorization required")

    session = (
        db.query(DbSession)
        .filter(DbSession.token == token, DbSession.revoked_at.is_(None))
        .first()
    )
    if not session or session.expires_at < datetime.utcnow():
        raise HTTPException(status_code=401, detail="Session expired")

    user = db.query(User).filter(User.id == session.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def get_optional_user(
    db: Session,
    authorization: Optional[str] = Header(None),
) -> Optional[User]:
    token = _token_from_auth_header(authorization)
    if not token:
        return None
    session = (
        db.query(DbSession)
        .filter(DbSession.token == token, DbSession.revoked_at.is_(None))
        .first()
    )
    if not session or session.expires_at < datetime.utcnow():
        return None
    return db.query(User).filter(User.id == session.user_id, User.is_active.is_(True)).first()


def revoke_session(db: Session, token: str) -> None:
    session = db.query(DbSession).filter(DbSession.token == token, DbSession.revoked_at.is_(None)).first()
    if not session:
        return
    session.revoked_at = datetime.utcnow()
    db.commit()
