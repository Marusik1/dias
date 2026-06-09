from io import BytesIO

from fastapi import UploadFile
from openpyxl import Workbook

from app.main import _import_specs_for_project


def _make_content(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


def test_import_provenance_manufacturer_article():
    rows = [
        ["Позиция", "Наименование", "Производитель", "Артикул", "Ед. изм.", "Кол-во"],
        ["1", "Насос", "Grundfos", "A-123", "шт", "1"],
    ]
    content = _make_content(rows)
    upload = UploadFile(filename="spec.xlsx", file=BytesIO(content))
    specs, items, provenance, stats = _import_specs_for_project("project-1", [upload])
    assert stats["items"] == 1
    assert items[0]["manufacturer"] == "Grundfos"
    assert items[0]["article"] == "A-123"
    fields = {p["field_name"]: p for p in provenance}
    assert fields["manufacturer"]["source_col_header"] == "Производитель"
    assert fields["article"]["source_col_header"] == "Артикул"
