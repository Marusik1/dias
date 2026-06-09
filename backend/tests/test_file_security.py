from pathlib import Path

import pytest
from fastapi import HTTPException

from app.core.file_security import (
    ensure_allowed_suffix,
    ensure_existing_safe_file,
    ensure_safe_child_path,
    validate_upload_size,
)


def test_validate_upload_size_rejects_large_payload():
    with pytest.raises(HTTPException) as exc:
        validate_upload_size(b"x" * 11, max_bytes=10)

    assert exc.value.status_code == 413


def test_validate_upload_size_allows_boundary_size():
    validate_upload_size(b"x" * 10, max_bytes=10)


def test_ensure_allowed_suffix_rejects_unknown_suffix():
    with pytest.raises(HTTPException) as exc:
        ensure_allowed_suffix("payload.exe", {".pdf"})

    assert exc.value.status_code == 400


def test_ensure_safe_child_path_blocks_path_escape(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"

    with pytest.raises(HTTPException) as exc:
        ensure_safe_child_path(root, outside)

    assert exc.value.status_code == 404


def test_ensure_safe_child_path_allows_child(tmp_path: Path):
    root = tmp_path / "root"
    child = root / "nested" / "file.txt"
    child.parent.mkdir(parents=True)
    child.write_text("ok")

    assert ensure_safe_child_path(root, child) == child.resolve()


def test_ensure_existing_safe_file_requires_existing_child(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    missing = root / "missing.txt"

    with pytest.raises(HTTPException) as exc:
        ensure_existing_safe_file(root, missing)

    assert exc.value.status_code == 404
