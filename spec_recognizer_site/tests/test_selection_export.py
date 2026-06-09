from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.recognition import build_selected_workbook, select_rows


def test_build_selected_workbook_preserves_raw_shape_and_blank_cells():
    rows = [
        ["Поз.", "Наименование", "Кол-во", "Примечание"],
        ["1", "Шкаф управления", 2, ""],
        ["2", "", None, "резерв"],
    ]

    workbook = build_selected_workbook(rows)
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    loaded = load_workbook(buffer, data_only=True)
    sheet = loaded.active

    assert sheet.max_row == 3
    assert sheet.max_column == 4
    assert sheet.cell(1, 1).value == "Поз."
    assert sheet.cell(2, 2).value == "Шкаф управления"
    assert sheet.cell(2, 3).value == 2
    assert sheet.cell(3, 2).value is None
    assert sheet.cell(3, 4).value == "резерв"


def test_select_rows_exports_only_user_selected_indices():
    rows = [
        ["header", "ignored"],
        ["1", "selected"],
        ["2", "not selected"],
        ["3", "selected too"],
    ]

    assert select_rows(rows, [1, 3]) == [["1", "selected"], ["3", "selected too"]]


def test_select_rows_ignores_out_of_range_indices():
    rows = [["a"], ["b"]]

    assert select_rows(rows, [-1, 0, 5]) == [["a"]]
