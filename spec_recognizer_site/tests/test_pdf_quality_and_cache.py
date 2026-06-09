from io import BytesIO

from openpyxl import load_workbook

from app import server
from app.recognition import (
    bbox_norm_to_pdf,
    choose_best_table,
    clean_recognized_rows,
    clean_pdf_table_rows,
    choose_pdf_extraction_rows,
)


class FakePage:
    width = 1000
    height = 2000


def test_bbox_norm_to_pdf_adds_small_padding_inside_page_bounds():
    bbox = bbox_norm_to_pdf(FakePage(), [0.1, 0.2, 0.9, 0.8])

    assert bbox == (90.0, 380.0, 910.0, 1620.0)


def test_clean_recognized_rows_removes_empty_columns_and_repeated_headers():
    rows = [
        ["", "Pos", "Name", ""],
        ["", "Pos", "Name", ""],
        ["", "1", "Pump", ""],
        ["", "", "", ""],
        ["", "2", "Valve", ""],
    ]

    assert clean_recognized_rows(rows) == [["Pos", "Name"], ["1", "Pump"], ["2", "Valve"]]


def test_choose_best_table_prefers_richer_recognized_table():
    weak = [["Pos Name Qty"], ["1 Pump 2"]]
    rich = [["Pos", "Name", "Qty"], ["1", "Pump", "2"], ["2", "Valve", "4"]]

    best = choose_best_table([("words", weak), ("lines", rich)])

    assert best["strategy"] == "lines"
    assert best["rows"] == rich
    assert best["score"] > 0


def test_pdf_extraction_keeps_old_fallback_order_before_noisy_words():
    lines = [["Pos", "Name", "Qty"], ["1", "Pump", "2"]]
    noisy_words = [[f"noise {idx}", "fragment"] for idx in range(20)]

    best = choose_pdf_extraction_rows(
        [
            ("lines", lines),
            ("text", []),
            ("single", []),
            ("words", noisy_words),
        ]
    )

    assert best["strategy"] == "lines"
    assert best["rows"] == lines


def test_clean_pdf_table_rows_preserves_selected_column_shape():
    rows = [
        ["", "Pos", "", "Name", ""],
        ["", "1", "", "Pump", ""],
        ["", "", "", "", ""],
        ["", "2", "", "Valve", ""],
    ]

    assert clean_pdf_table_rows(rows) == [
        ["", "Pos", "", "Name", ""],
        ["", "1", "", "Pump", ""],
        ["", "2", "", "Valve", ""],
    ]


def test_pdf_export_reuses_cached_recognition_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path)
    server.STORE.clear()
    pdf_path = tmp_path / "spec.pdf"
    pdf_path.write_bytes(b"%PDF fake")
    file_id = "pdf-1"
    server.STORE[file_id] = {
        "file_id": file_id,
        "filename": "spec.pdf",
        "suffix": ".pdf",
        "path": str(pdf_path),
        "kind": "pdf",
    }
    calls = {"count": 0}

    def fake_extract(content, areas):
        calls["count"] += 1
        return [["Pos", "Name"], ["1", "Pump"]]

    monkeypatch.setattr(server, "extract_pdf_selected_tables", fake_extract)
    payload = {"file_id": file_id, "areas": [{"page_index": 0, "bbox_norm": [0.1, 0.1, 0.9, 0.9]}]}

    recognized = server.recognize_selection(payload)
    exported = server.export_selection(payload)

    assert recognized["rows"] == [["Pos", "Name"], ["1", "Pump"]]
    assert calls["count"] == 1
    workbook = load_workbook(BytesIO(exported["content"]), data_only=True)
    assert workbook.active.cell(2, 2).value == "Pump"
