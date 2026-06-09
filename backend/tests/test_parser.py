from io import BytesIO

from openpyxl import Workbook

from app.parser import parse_spec


def _make_wb(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for row in rows:
        ws.append(row)
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


def test_parse_normal_items():
    rows = [
        ["", ""],
        ["Позиция", "Наименование", "Ед. изм.", "Кол-во"],
        ["1", "Труба", "шт", "2"],
        ["2", "Кран", "шт", "3"],
    ]
    content = _make_wb(rows)
    items, stats = parse_spec(content, "spec.xlsx")
    assert stats.items == 2
    assert stats.sections == 0
    assert items[0]["name"] == "Труба"


def test_parse_sections():
    rows = [
        ["Позиция", "Наименование", "Ед. изм.", "Кол-во"],
        ["", "Раздел 1", "", ""],
        ["1", "Кабель", "м", "10"],
        ["", "Раздел 2", "", ""],
        ["2", "Щит", "шт", "1"],
    ]
    content = _make_wb(rows)
    items, stats = parse_spec(content, "spec.xlsx")
    assert stats.sections == 2
    assert stats.items == 2
    assert items[0]["section"] == "Раздел 1"
    assert items[1]["section"] == "Раздел 2"


def test_parse_continuation_and_item_without_pos():
    rows = [
        ["Позиция", "Наименование", "Ед. изм.", "Кол-во", "Код"],
        ["1", "Насос", "шт", "1", "A1"],
        ["", "доп. описание", "", "", ""],
        ["", "Клапан", "шт", "2", "B2"],
    ]
    content = _make_wb(rows)
    items, stats = parse_spec(content, "spec.xlsx")
    assert stats.items == 2
    assert stats.continuations == 1
    assert stats.item_without_pos == 1
    assert "доп. описание" in (items[0]["extra_lines"] or "")


def test_parse_manufacturer_article():
    rows = [
        ["Позиция", "Наименование", "Производитель", "Артикул", "Ед. изм.", "Кол-во"],
        ["1", "Насос", "Grundfos", "A-123", "шт", "1"],
    ]
    content = _make_wb(rows)
    items, stats = parse_spec(content, "spec.xlsx")
    assert stats.items == 1
    assert items[0]["manufacturer"] == "Grundfos"
    assert items[0]["article"] == "A-123"
