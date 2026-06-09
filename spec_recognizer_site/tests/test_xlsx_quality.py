from io import BytesIO

from openpyxl import Workbook

from app.recognition import read_xlsx_preview


def test_read_xlsx_preview_chooses_sheet_with_more_table_data():
    workbook = Workbook()
    empty = workbook.active
    empty.title = "Cover"
    empty.append(["Project title"])
    spec = workbook.create_sheet("Spec")
    spec.append(["Pos", "Name", "Qty"])
    spec.append(["1", "Pump", 2])
    spec.append(["2", "Valve", 4])
    buffer = BytesIO()
    workbook.save(buffer)

    preview = read_xlsx_preview(buffer.getvalue())

    assert preview.sheet_name == "Spec"
    assert preview.rows[1] == ["1", "Pump", 2]


def test_read_xlsx_preview_fills_merged_cell_values():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Section", "Name", "Qty"])
    sheet.append(["Equipment", "Pump", 2])
    sheet.append([None, "Valve", 4])
    sheet.merge_cells("A2:A3")
    buffer = BytesIO()
    workbook.save(buffer)

    preview = read_xlsx_preview(buffer.getvalue())

    assert preview.rows[1][0] == "Equipment"
    assert preview.rows[2][0] == "Equipment"
