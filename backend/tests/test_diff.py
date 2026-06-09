from app.diff import diff_items


def test_diff_matching_priority_article():
    items_a = [
        {"name": "Item", "article": "A1", "unit": "??", "qty": 1, "normalized_key": "item"}
    ]
    items_b = [
        {"name": "Item", "article": "A1", "unit": "??", "qty": 2, "normalized_key": "item"}
    ]
    diff = diff_items(items_a, items_b)
    assert len(diff["changed"]) == 1
    assert diff["changed"][0]["changes"]["qty"]["before"] == 1
    assert diff["changed"][0]["changes"]["qty"]["after"] == 2


def test_diff_matching_priority_code():
    items_a = [
        {"name": "Valve", "code": "C-1", "unit": "??", "qty": 1, "normalized_key": "valve"}
    ]
    items_b = [
        {"name": "Valve", "code": "C-1", "unit": "??", "qty": 1, "normalized_key": "valve"}
    ]
    diff = diff_items(items_a, items_b)
    assert diff["added"] == []
    assert diff["removed"] == []
    assert diff["changed"] == []


def test_diff_matching_fallback_normalized():
    items_a = [{"name": "Pipe", "unit": "?", "qty": 10, "normalized_key": "pipe"}]
    items_b = [{"name": "Pipe", "unit": "?", "qty": 12, "normalized_key": "pipe"}]
    diff = diff_items(items_a, items_b)
    assert len(diff["changed"]) == 1
