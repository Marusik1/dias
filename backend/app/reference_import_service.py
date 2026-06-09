from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from openpyxl import load_workbook
from .excel_db import ExcelDB


logger = logging.getLogger(__name__)

DEFAULT_ROLE = "\u0421\u043f\u0435\u0446\u0438\u0430\u043b\u0438\u0441\u0442"
ALLOW_USER_AUTOCREATE = False


HEADER_UNZ_KEYWORDS = [
    "\u0448\u0438\u0444\u0440 \u043f\u0440\u043e\u0435\u043a\u0442\u0430",
    "\u0443\u043d\u0437",
    "\u0448\u0438\u0444\u0440",
]
HEADER_SYSTEM_KEYWORDS = [
    "\u0441\u0438\u0441\u0442\u0435\u043c\u0430",
    "\u043d\u0430\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435 \u0441\u0438\u0441\u0442\u0435\u043c\u044b",
]
HEADER_PEOPLE_KEYWORDS = [
    "\u043e\u0442\u0432\u0435\u0442\u0441\u0442\u0432\u0435\u043d\u043d\u044b\u0435 \u0434\u043b\u044f \u043e\u0444\u043e\u0440\u043c\u043b\u0435\u043d\u0438\u044f \u0437\u0430\u043a\u0443\u043f\u043a\u0438",
    "\u043e\u0442\u0432\u0435\u0442\u0441\u0442\u0432\u0435\u043d\u043d\u044b\u0435",
    "\u043f\u043e\u0441\u0442\u0430\u043d\u043e\u0432\u0449\u0438\u043a",
    "\u043a\u0442\u043e \u043c\u043e\u0436\u0435\u0442 \u0434\u0430\u0432\u0430\u0442\u044c \u0437\u0430\u0434\u0430\u0447\u0438",
    "\u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c",
]


def _norm_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"\s+", " ", text)
    return text


def _normalize_name(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _split_unz_name(unz: str, name_val: str) -> Tuple[str, str]:
    if name_val:
        return unz, name_val
    text = unz.strip()
    if "—" in text:
        parts = [p.strip() for p in text.split("—") if p.strip()]
        if len(parts) > 1:
            return parts[0], parts[-1]
    if " - " in text:
        parts = [p.strip() for p in text.split(" - ") if p.strip()]
        if len(parts) > 1:
            return parts[0], parts[-1]
    return unz, name_val


def _split_people(raw: Any) -> List[str]:
    if not raw:
        return []
    text = str(raw)
    for sep in ["\r", "\n", ";"]:
        text = text.replace(sep, ",")
    parts = [p.strip() for p in text.split(",")]
    return [p for p in parts if p]


def _find_header_index(headers: List[str], keywords: List[str]) -> Optional[int]:
    for idx, header in enumerate(headers):
        norm = _norm_text(header)
        for key in keywords:
            if key in norm:
                return idx
    return None


def _slugify_name(text: str) -> str:
    mapping = {
        "\u0430": "a",
        "\u0431": "b",
        "\u0432": "v",
        "\u0433": "g",
        "\u0434": "d",
        "\u0435": "e",
        "\u0451": "e",
        "\u0436": "zh",
        "\u0437": "z",
        "\u0438": "i",
        "\u0439": "y",
        "\u043a": "k",
        "\u043b": "l",
        "\u043c": "m",
        "\u043d": "n",
        "\u043e": "o",
        "\u043f": "p",
        "\u0440": "r",
        "\u0441": "s",
        "\u0442": "t",
        "\u0443": "u",
        "\u0444": "f",
        "\u0445": "h",
        "\u0446": "ts",
        "\u0447": "ch",
        "\u0448": "sh",
        "\u0449": "sch",
        "\u044a": "",
        "\u044b": "y",
        "\u044c": "",
        "\u044d": "e",
        "\u044e": "yu",
        "\u044f": "ya",
    }
    normalized = _norm_text(text)
    result = []
    for ch in normalized:
        if ch.isalnum() and ch.isascii():
            result.append(ch)
        elif ch in mapping:
            result.append(mapping[ch])
        else:
            result.append("_")
    slug = re.sub(r"_+", "_", "".join(result)).strip("_")
    return slug or "user"


def _read_reference_tables(path: Path) -> Tuple[List[Dict[str, str]], List[str], Dict[str, Any]]:
    wb = load_workbook(path, data_only=True)
    logger.info("Reference workbook sheets: %s", wb.sheetnames)
    records: List[Dict[str, str]] = []
    all_people: List[str] = []
    debug: Dict[str, Any] = {"sheets": wb.sheetnames, "matched_sheet": None, "headers": None}

    for name in wb.sheetnames:
        ws = wb[name]
        headers = [ws.cell(2, col).value for col in range(1, ws.max_column + 1)]
        logger.info("Sheet %s headers: %s", name, headers)
        header_text = [str(h or "") for h in headers]
        unz_idx = _find_header_index(header_text, HEADER_UNZ_KEYWORDS)
        system_idx = _find_header_index(header_text, HEADER_SYSTEM_KEYWORDS)
        people_idx = _find_header_index(header_text, HEADER_PEOPLE_KEYWORDS)
        if unz_idx is None or system_idx is None:
            continue
        debug["matched_sheet"] = name
        debug["headers"] = headers
        debug["unz_col"] = unz_idx + 1
        debug["system_col"] = system_idx + 1
        debug["people_col"] = people_idx + 1 if people_idx is not None else None

        for row in range(3, ws.max_row + 1):
            unz = _normalize_name(ws.cell(row, unz_idx + 1).value)
            name_val = _normalize_name(ws.cell(row, system_idx + 1).value)
            if not unz and not name_val:
                continue
            records.append({"unz": unz, "name": name_val})
            if people_idx is not None:
                raw_people = ws.cell(row, people_idx + 1).value
                all_people.extend(_split_people(raw_people))
        break

    wb.close()
    return records, all_people, debug


def sync_reference_data(db: ExcelDB, source_path: Path) -> Dict[str, Any]:
    records, people_raw, debug = _read_reference_tables(source_path)
    people = [_normalize_name(p) for p in people_raw if _normalize_name(p)]

    systems_added = 0
    systems_updated = 0
    users_added = 0
    users_updated = 0
    now = datetime.utcnow().isoformat()

    def _write(tables: Dict[str, Any]) -> None:
        nonlocal systems_added, systems_updated, users_added, users_updated
        systems = tables.get("Systems", [])
        users = tables.get("Users", [])

        systems_by_unz = {str(s.get("unz") or "").strip().lower(): s for s in systems if s.get("unz")}
        for record in records:
            unz = (record.get("unz") or "").strip()
            name_val = (record.get("name") or "").strip()
            unz, name_val = _split_unz_name(unz, name_val)
            if not unz:
                continue
            key = unz.lower()
            existing = systems_by_unz.get(key)
            if existing:
                if name_val and existing.get("name") != name_val:
                    existing["name"] = name_val
                    existing["is_active"] = True
                    systems_updated += 1
            else:
                systems.append(
                    {
                        "system_id": uuid.uuid4().hex,
                        "unz": unz,
                        "name": name_val,
                        "is_active": True,
                        "created_at": now,
                    }
                )
                systems_added += 1

        users_by_name = {str(u.get("full_name") or "").strip().lower(): u for u in users if u.get("full_name")}
        usernames = {str(u.get("username") or "").strip().lower() for u in users if u.get("username")}
        for person in people:
            key = person.lower()
            existing = users_by_name.get(key)
            if existing:
                if not existing.get("role"):
                    existing["role"] = DEFAULT_ROLE
                existing["updated_at"] = now
                users_updated += 1
                continue

            if not ALLOW_USER_AUTOCREATE:
                continue

            username = _slugify_name(person)
            base = username
            suffix = 1
            while username.lower() in usernames:
                suffix += 1
                username = f"{base}{suffix}"
            usernames.add(username.lower())

            users.append(
                {
                    "user_id": uuid.uuid4().hex,
                    "full_name": person,
                    "username": username,
                    "role": DEFAULT_ROLE,
                    "password_hash": "",
                    "is_active": False,
                    "must_change_password": True,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            users_added += 1

    db.with_write("sync_reference_data", "admin", {"file": str(source_path)}, _write)
    return {
        "systems_added": systems_added,
        "systems_updated": systems_updated,
        "users_added": users_added,
        "users_updated": users_updated,
        "executors_present": [
            "\u0420\u044b\u0431\u0430\u043b\u043a\u043e \u041f\u043e\u043b\u0438\u043d\u0430",
            "\u0413\u0430\u043b\u043e\u0447\u043a\u0438\u043d\u0430 \u041c\u0430\u0440\u0438\u044f",
            "\u0420\u043e\u0433\u0430\u0442\u0435\u043d\u044c \u0412\u0430\u0434\u0438\u043c",
        ],
        "debug": debug,
    }
