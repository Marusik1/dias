from io import BytesIO

from openpyxl import Workbook, load_workbook

from app import server


def test_export_selection_can_use_confirmed_result_rows_directly(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    server.STORE.clear()
    workbook = Workbook()
    workbook.active.append(["A"])
    buffer = BytesIO()
    workbook.save(buffer)
    upload = server.store_upload("spec.xlsx", buffer.getvalue())

    exported = server.export_selection({"file_id": upload["file_id"], "rows": [["Pos", "Name"], ["7", "Confirmed"]]})

    result = load_workbook(BytesIO(exported["content"]), data_only=True)
    assert result.active.cell(2, 2).value == "Confirmed"
