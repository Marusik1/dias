from pathlib import Path


def test_export_button_sends_confirmed_result_rows_when_available():
    script = Path("static/app.js").read_text(encoding="utf-8")
    export_function = script.split("async function exportExcel()", 1)[1].split("function formatBytes", 1)[0]

    assert "body: JSON.stringify(exportPayload())" in export_function
    assert "body: JSON.stringify(currentPayload())" not in export_function
