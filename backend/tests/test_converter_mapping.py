import pytest

from app.converter import transform_raw_to_ready


def test_transform_mapping_with_cols_and_decimal_comma():
    raw_rows = [
        ["1", "Насос", "серия A", "K-01", "Завод", "шт", "10,5", "0,25", "note"],
    ]
    mapping = {
        "poz": {"cols": [0]},
        "name": {"cols": [1, 2]},
        "type": {"cols": [3]},
        "code": {"cols": []},
        "manufacturer": {"cols": [4]},
        "unit": {"cols": [5]},
        "qty": {"cols": [6]},
        "mass": {"cols": [7]},
        "note": {"cols": [8]},
    }
    rows, stats, warnings = transform_raw_to_ready(raw_rows, mapping, decimal_comma=True)
    assert stats.items == 1
    assert rows[0][0] == "1"
    assert rows[0][1] == "Насос серия A"
    assert rows[0][6] == pytest.approx(10.5)
    assert rows[0][7] == pytest.approx(0.25)
    assert warnings == []


def test_auto_realign_shift_applied():
    raw_rows = [
        ["1", "Насос", "шт", "10", "0,5", ""],
    ]
    mapping = {
        "poz": {"cols": [0]},
        "name": {"cols": [1]},
        "type": None,
        "code": None,
        "manufacturer": None,
        "unit": {"cols": [1]},
        "qty": {"cols": [2]},
        "mass": {"cols": [3]},
        "note": None,
    }
    rows, _, warnings = transform_raw_to_ready(raw_rows, mapping, decimal_comma=True)
    assert rows[0][5] == "шт"
    assert rows[0][6] == pytest.approx(10.0)
    assert rows[0][7] == pytest.approx(0.5)
    assert any("auto-realign applied" in warning for warning in warnings)
