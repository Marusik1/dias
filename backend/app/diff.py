from __future__ import annotations

from typing import Any, Dict, List, Tuple


COMPARE_FIELDS = ["qty", "unit", "name", "type_mark", "code", "manufacturer", "article"]


def _norm_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def _norm_qty(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def match_key(item: Dict[str, Any]) -> str:
    article = _norm_str(item.get("article"))
    unit = _norm_str(item.get("unit"))
    code = _norm_str(item.get("code"))
    normalized_key = _norm_str(item.get("normalized_key"))
    if article:
        return f"article|{article}|{unit}"
    if code:
        return f"code|{code}|{unit}"
    return f"norm|{normalized_key}"


def aggregate_items(items: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    aggregated: Dict[str, Dict[str, Any]] = {}
    for item in items:
        key = match_key(item)
        if key not in aggregated:
            aggregated[key] = dict(item)
            continue
        existing = aggregated[key]
        existing_qty = _norm_qty(existing.get("qty"))
        new_qty = _norm_qty(item.get("qty"))
        if existing_qty is not None and new_qty is not None:
            existing["qty"] = existing_qty + new_qty
        else:
            existing["qty"] = existing.get("qty") or item.get("qty")
    return aggregated


def diff_items(a: List[Dict[str, Any]], b: List[Dict[str, Any]]) -> Dict[str, Any]:
    map_a = aggregate_items(a)
    map_b = aggregate_items(b)
    keys_a = set(map_a.keys())
    keys_b = set(map_b.keys())

    added = [map_b[k] for k in sorted(keys_b - keys_a)]
    removed = [map_a[k] for k in sorted(keys_a - keys_b)]
    changed = []

    for key in sorted(keys_a & keys_b):
        left = map_a[key]
        right = map_b[key]
        changes = {}
        for field in COMPARE_FIELDS:
            if field == "qty":
                left_val = _norm_qty(left.get(field))
                right_val = _norm_qty(right.get(field))
            else:
                left_val = _norm_str(left.get(field))
                right_val = _norm_str(right.get(field))
            if left_val != right_val:
                changes[field] = {"before": left.get(field), "after": right.get(field)}
        if changes:
            changed.append({"key": key, "before": left, "after": right, "changes": changes})

    return {"added": added, "removed": removed, "changed": changed}


def filter_changes(diff: Dict[str, Any], only_qty: bool = False, only_mfg_article: bool = False) -> Dict[str, Any]:
    if not only_qty and not only_mfg_article:
        return diff
    filtered = []
    for row in diff.get("changed", []):
        changes = row.get("changes", {})
        if only_qty and set(changes.keys()) <= {"qty"}:
            filtered.append(row)
        elif only_mfg_article and set(changes.keys()) <= {"manufacturer", "article"}:
            filtered.append(row)
    return {"added": diff.get("added", []), "removed": diff.get("removed", []), "changed": filtered}
