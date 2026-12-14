"""Diagnostics are calculated beside the forecaster, never used to train it."""
from __future__ import annotations

from datetime import datetime, timezone
from math import fsum
import re
import unicodedata

from . import bias

SCHEMA = "review-cohorts-1"


def indicators(raw: dict, seen: set) -> dict:
    """Call in creation order. Duplicate keys never leave the in-memory batch."""
    # Compare the untruncated review, without replacing links with the same placeholder.
    text = unicodedata.normalize("NFKC", raw["text"]).casefold()
    tokens = re.findall(r"[^\W_]+", text)
    repeated = False
    if len(tokens) >= 6:
        week = datetime.fromtimestamp(raw["created"], timezone.utc).isocalendar()[:2]
        key = (week, " ".join(tokens))
        repeated = key in seen
        seen.add(key)
    return {**{k: raw.get(k) for k in (
                "playtime", "steam_purchase", "received_for_free", "written_during_early_access")},
            "brief": len(tokens) <= 3, "repeated": repeated}


def _count(value):
    return type(value) is int and value >= 0


def benchmark(weeks: list[dict]) -> dict:
    """Compare identical time windows, including weeks with zero usable text."""
    n = sum(w["n"] for w in weeks)
    results = dict(matching=None, sampled=n, coverage=None, rate=None, gap=None,
                   weeks=0, total_weeks=len(weeks), weekly_rate=None, sampling_gap=None,
                   mix_gap=None, edited=0, empty=0, fetched=0, eligible=0, unscored=0)
    matched = positive = sampled_up = 0
    counts_ok = True
    weighted = []
    for w in weeks:
        refs = w.get("selection") or {}
        for name in ("edited", "empty", "fetched", "eligible"):
            v = refs.get(name)
            if _count(v):
                results[name] += v
        if _count(refs.get("sampled")):
            results["unscored"] += max(0, refs["sampled"] - w["n"])
        total = refs.get("matching")
        up = refs.get("positive")
        if not _count(total) or total < w["n"]:
            counts_ok = False
            continue
        matched += total
        if total == 0:
            up = 0
        if (not _count(up) or up < w["recommended"] or
                total - up < w["n"] - w["recommended"]):
            continue
        results["weeks"] += 1
        sampled_up += w["recommended"]
        positive += up
        if total:
            weighted.append(w["n"] * up / total)

    if counts_ok:
        results.update(matching=matched, coverage=n / matched if matched else None)
    # Never compare a sample spanning 16 weeks against only 15 weeks of Steam data.
    if n and results["weeks"] == len(weeks):
        observed = sampled_up / n
        population = positive / matched
        standardized = fsum(weighted) / n
        results.update(rate=population, gap=observed-population, weekly_rate=standardized,
                       sampling_gap=observed-standardized, mix_gap=standardized-population)
    return results


def _overlap(contrast: dict, by_week: list[dict], minimum: int):
    """Equalize both cohorts' week weights to check for time-composition effects."""
    pairs = [(min(c["n_a"], c["n_b"]), c["rate_a"] - c["rate_b"])
             for c in by_week if min(c["n_a"], c["n_b"]) >= 3]
    size = sum(n for n, _ in pairs)
    delta = None
    reversal = False
    if len(pairs) >= 3 and size >= minimum and contrast["gap"] is not None:
        delta = fsum(n * d for n, d in pairs) / size
        if abs(delta) < 1e-12:
            delta = 0.0
        reversal = delta * contrast["gap"] < 0
    contrast.update(same_weeks=len(pairs), same_week_gap=delta,
                    overlap_count=size, reversal=reversal)


def report(weeks: list[dict]) -> dict:
    items = [w["cohorts"] for w in weeks]
    result = bias.summarize(items)
    weekly = [{g["key"]: g["comparison"] for g in bias.summarize([item])["groups"]}
              for item in items]
    for g in result["groups"]:
        _overlap(g["comparison"], [w[g["key"]] for w in weekly], result["min_group"])
    result.update(benchmark=benchmark(weeks), schema=SCHEMA)
    return result
