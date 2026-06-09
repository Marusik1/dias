from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from openpyxl import Workbook

from app import main


def _upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


def _xlsx_content() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Позиция", "Наименование", "Ед. изм.", "Кол-во"])
    ws.append(["1", "Насос", "шт", "2"])
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


def test_converter_preview_rejects_unknown_suffix_before_storing(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "uploads_dir", tmp_path)
    (tmp_path / "converter").mkdir()
    main.converter_cache.clear()

    with pytest.raises(HTTPException) as exc:
        main.converter_preview(_upload("payload.exe", b"not a workbook"))

    assert exc.value.status_code == 400
    assert main.converter_cache == {}
    assert list((tmp_path / "converter").iterdir()) == []


def test_converter_preview_rejects_large_file_before_storing(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "uploads_dir", tmp_path)
    monkeypatch.setattr(main.settings, "max_upload_bytes", 3)
    (tmp_path / "converter").mkdir()
    main.converter_cache.clear()

    with pytest.raises(HTTPException) as exc:
        main.converter_preview(_upload("spec.xlsx", b"1234"))

    assert exc.value.status_code == 413
    assert main.converter_cache == {}
    assert list((tmp_path / "converter").iterdir()) == []


def test_converter_preview_accepts_xlsx(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "uploads_dir", tmp_path)
    (tmp_path / "converter").mkdir()
    main.converter_cache.clear()

    result = main.converter_preview(_upload("spec.xlsx", _xlsx_content()))

    assert result["file_id"] in main.converter_cache
    assert "raw" in result
    assert len(list((tmp_path / "converter").iterdir())) == 1
