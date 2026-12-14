"""Descriptive subgroup checks on sampled reviews. No reviewer-level data retained."""

from bisect import bisect_right
from math import hypot, sqrt
from statistics import NormalDist


_FIELDS = {
    "playtime": "Playtime at review",
    "steam_purchase": "Steam purchase",
    "received_for_free": "Marked as received free",
    "written_during_early_access": "Early access",
    "brief": "Short text",
    "repeated": "Repeated text",
}
_BREAKS = (120, 600, 3000, 12000)  # minutes, left-inclusive bins
_HOURS = ("<2h", "2–10h", "10–50h", "50–200h", "200h+", "Unknown")
_FLAGS = ("Yes", "No", "Unknown")
_MIN_GROUP = 30
_MIN_GAP = 0.05
_CONFIDENCE = 1 - 0.05 / len(_FIELDS)  # Six planned two-sided comparisons.
_Z = NormalDist().inv_cdf((1 + _CONFIDENCE) / 2)


def _empty() -> dict:
    return {
        key: {label: {"n": 0, "recommended": 0, "hidden": 0}
              for label in (_HOURS if key == "playtime" else _FLAGS)}
        for key in _FIELDS
    }


def _bucket(key: str, value) -> str:
    if key == "playtime":
        if type(value) is int and value >= 0:
            return _HOURS[bisect_right(_BREAKS, value)]
        return "Unknown"
    if type(value) is bool:
        return "Yes" if value else "No"
    return "Unknown"


def aggregate(rows) -> dict:
    """Store only three integer counts per category for each completed week."""
    totals = _empty()
    for row in rows:
        recommended = bool(row["recommended"])
        hidden = recommended and bool(row["flagged"])
        for key, buckets in totals.items():
            counts = buckets[_bucket(key, row.get(key))]
            counts["n"] += 1
            counts["recommended"] += recommended
            counts["hidden"] += hidden
    return totals


def _row(label: str, *counts: dict) -> dict:
    n = sum(c["n"] for c in counts)
    up = sum(c["recommended"] for c in counts)
    hidden = sum(c["hidden"] for c in counts)
    return {
        "label": label, "n": n, "recommended": up, "hidden": hidden,
        "rate": up / n if n else None,
        "mixed": hidden / up if up else None,
        "unknown": label == "Unknown",
    }


def _wilson(p: float, n: int) -> tuple[float, float]:
    z2 = _Z * _Z
    center = (n * p + z2 / 2) / (n + z2)
    half = _Z * sqrt(n * p * (1 - p) + z2 / 4) / (n + z2)
    return max(0.0, center - half), min(1.0, center + half)


def _compare(a: dict, b: dict) -> dict:
    na, nb = a["n"], b["n"]
    pa, pb = a["rate"], b["rate"]
    result = {
        "a": a["label"], "b": b["label"], "n_a": na, "n_b": nb,
        "rate_a": pa, "rate_b": pb, "gap": None, "low": None, "high": None,
        "status": "sparse",
    }
    if min(na, nb) < _MIN_GROUP:
        return result

    # Newcombe's hybrid score interval for a difference of independent proportions.
    # Use integer cross-products to preserve the exact five-point boundary.
    gap = (a["recommended"] * nb - b["recommended"] * na) / (na * nb)
    la, ua = _wilson(pa, na)
    lb, ub = _wilson(pb, nb)
    low = max(-1.0, gap - hypot(pa - la, ub - pb))
    high = min(1.0, gap + hypot(ua - pa, pb - lb))
    signal = abs(gap) >= _MIN_GAP and (low > 0 or high < 0)
    result.update(gap=gap, low=low, high=high,
                  status="signal" if signal else "inconclusive")
    return result


def summarize(aggregates: list[dict]) -> dict:
    """Pool weekly counts before computing rates. Each review has equal weight."""
    totals = _empty()
    for week in aggregates:
        for key, buckets in totals.items():
            for label, counts in buckets.items():
                for field in counts:
                    counts[field] += week[key][label][field]

    groups = []
    for key, buckets in totals.items():
        rows = [_row(label, counts) for label, counts in buckets.items()]
        if key == "playtime":
            a = _row("Under 10 hours", rows[0], rows[1])
            b = _row("50+ hours", rows[3], rows[4])
        else:
            a, b = rows[:2]
        groups.append({
            "key": key, "label": _FIELDS[key], "rows": rows,
            "known": sum(r["n"] for r in rows if not r["unknown"]),
            "unknown": buckets["Unknown"]["n"], "comparison": _compare(a, b),
        })
    return {
        "groups": groups, "min_group": _MIN_GROUP, "min_gap": _MIN_GAP,
        "confidence": _CONFIDENCE,
    }
