from __future__ import annotations

from pathlib import Path
from typing import Iterable

from fastapi import HTTPException


def validate_upload_size(content: bytes, max_bytes: int) -> None:
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="File is too large")


def ensure_allowed_suffix(filename: str, allowed_suffixes: Iterable[str]) -> str:
    suffix = Path(filename or "").suffix.lower()
    allowed = {item.lower() for item in allowed_suffixes}
    if suffix not in allowed:
        allowed_list = ", ".join(sorted(allowed))
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {allowed_list}")
    return suffix


def ensure_safe_child_path(root: Path, candidate: Path) -> Path:
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    if candidate_resolved == root_resolved:
        return candidate_resolved
    if root_resolved not in candidate_resolved.parents:
        raise HTTPException(status_code=404, detail="File not found")
    return candidate_resolved


def ensure_existing_safe_file(root: Path, candidate: Path) -> Path:
    safe = ensure_safe_child_path(root, candidate)
    if not safe.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return safe
