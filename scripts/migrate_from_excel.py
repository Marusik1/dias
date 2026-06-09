from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Iterable, Optional

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.auth import hash_password  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.db.models import System, User  # noqa: E402


DEFAULT_EXECUTORS = ["Рыбалко Полина", "Галочкина Мария", "Рогатень Вадим"]


CYRILLIC_MAP = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "i",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def translit(text: str) -> str:
    result = []
    for ch in text.lower():
        if ch in CYRILLIC_MAP:
            result.append(CYRILLIC_MAP[ch])
        else:
            result.append(ch)
    return "".join(result)


def slugify(text: str) -> str:
    raw = translit(text)
    raw = re.sub(r"[^a-z0-9]+", ".", raw).strip(".")
    return raw or "user"


def unique_username(db, base: str) -> str:
    candidate = base
    idx = 1
    while db.query(User).filter(User.username == candidate).first():
        idx += 1
        candidate = f"{base}{idx}"
    return candidate


def ensure_admin(db) -> None:
    if db.query(User).filter(User.username == "admin").first():
        return
    user = User(
        full_name="Administrator",
        username="admin",
        password_hash=hash_password(settings.admin_password),
        role="admin",
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.commit()


def ensure_executor(db, full_name: str) -> None:
    base = slugify(full_name)
    username = unique_username(db, base)
    if db.query(User).filter(User.full_name == full_name).first():
        return
    user = User(
        full_name=full_name,
        username=username,
        password_hash=hash_password("ChangeMe123!"),
        role="executor",
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    db.commit()


def add_user_if_missing(db, full_name: str, role: str = "user") -> None:
    if db.query(User).filter(User.full_name == full_name).first():
        return
    base = slugify(full_name)
    username = unique_username(db, base)
    user = User(
        full_name=full_name,
        username=username,
        password_hash=hash_password("ChangeMe123!"),
        role=role,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    db.commit()


def find_systems_file() -> Optional[Path]:
    patterns = ["*Список*систем*.xlsx", "*список*систем*.xlsx"]
    for pattern in patterns:
        matches = list(ROOT.rglob(pattern))
        if matches:
            return matches[0]
    return None


def _find_header_row(ws, keywords: Iterable[str], max_scan: int = 10) -> Optional[int]:
    for row_idx in range(1, max_scan + 1):
        row = [str(cell.value or "").strip().lower() for cell in ws[row_idx]]
        if any(any(k in cell for k in keywords) for cell in row):
            return row_idx
    return None


def import_systems(db, path: Path) -> None:
    wb = load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        header_row = _find_header_row(ws, ["унз", "код", "система"])
        if not header_row:
            continue
        headers = [str(cell.value or "").strip().lower() for cell in ws[header_row]]
        try:
            code_idx = next(i for i, h in enumerate(headers) if "унз" in h or "код" in h)
        except StopIteration:
            code_idx = None
        try:
            name_idx = next(i for i, h in enumerate(headers) if "систем" in h or "наимен" in h)
        except StopIteration:
            name_idx = None
        if code_idx is None:
            continue
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            code = str(row[code_idx] or "").strip()
            if not code:
                continue
            name = None
            if name_idx is not None and name_idx < len(row):
                name = str(row[name_idx] or "").strip() or None
            existing = db.query(System).filter(System.code == code).first()
            if existing:
                if name and not existing.name:
                    existing.name = name
                    db.commit()
                continue
            db.add(System(code=code, name=name, is_active=True))
        db.commit()
    wb.close()


def import_users_from_file(db, path: Path) -> None:
    wb = load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        header_row = _find_header_row(ws, ["фио", "имя", "сотрудник", "исполнитель"], max_scan=5)
        if not header_row:
            continue
        headers = [str(cell.value or "").strip().lower() for cell in ws[header_row]]
        name_idx = None
        for i, h in enumerate(headers):
            if "фио" in h or "имя" in h:
                name_idx = i
                break
        if name_idx is None:
            continue
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            full_name = str(row[name_idx] or "").strip()
            if not full_name:
                continue
            add_user_if_missing(db, full_name, role="user")
        db.commit()
    wb.close()


def main() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        ensure_admin(db)
        for full_name in DEFAULT_EXECUTORS:
            ensure_executor(db, full_name)

        systems_file = find_systems_file()
        if systems_file:
            import_systems(db, systems_file)
            import_users_from_file(db, systems_file)
    finally:
        db.close()


if __name__ == "__main__":
    main()
