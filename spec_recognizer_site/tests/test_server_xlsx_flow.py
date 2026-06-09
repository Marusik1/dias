from io import BytesIO

from openpyxl import Workbook, load_workbook

from app import server
from app.server import export


def _xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_xlsx_upload_recognize_and_export_selected_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    server.STORE.clear()

    content = _xlsx_bytes(
        [
            ["Поз.", "Наименование", "Кол-во"],
            ["1", "Насос", 2],
            ["2", "Клапан", 4],
        ]
    )

    upload = server.store_upload("spec.xlsx", content)

    file_id = upload["file_id"]
    assert upload["kind"] == "xlsx"

    recognized = server.recognize_selection({"file_id": file_id, "selected_rows": [0, 2]})

    assert recognized["rows"] == [["Поз.", "Наименование", "Кол-во"], ["2", "Клапан", 4]]

    exported = server.export_selection({"file_id": file_id, "selected_rows": [0, 2]})

    exported_book = load_workbook(BytesIO(exported["content"]), data_only=True)
    sheet = exported_book.active
    assert sheet.cell(1, 1).value == "Поз."
    assert sheet.cell(2, 2).value == "Клапан"
    assert sheet.max_row == 2


def test_export_endpoint_returns_downloadable_xlsx_response(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    server.STORE.clear()
    content = _xlsx_bytes([["Поз.", "Наименование"], ["1", "Насос"]])
    upload = server.store_upload("spec.xlsx", content)

    response = export({"file_id": upload["file_id"], "selected_rows": [0, 1]})

    assert response.status_code == 200
    assert response.media_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "attachment" in response.headers["Content-Disposition"]
    exported_book = load_workbook(BytesIO(response.body), data_only=True)
    assert exported_book.active.cell(2, 2).value == "Насос"


def test_export_endpoint_supports_cyrillic_source_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    server.STORE.clear()
    content = _xlsx_bytes([["Поз.", "Наименование"], ["1", "Насос"]])
    upload = server.store_upload("Спецификация.xlsx", content)

    response = export({"file_id": upload["file_id"], "selected_rows": [0, 1]})

    assert response.status_code == 200
    assert "filename*=UTF-8''" in response.headers["Content-Disposition"]
    exported_book = load_workbook(BytesIO(response.body), data_only=True)
    assert exported_book.active.cell(2, 2).value == "Насос"
