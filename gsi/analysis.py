"""One analysis pipeline shared by the UI, CLI and MCP tools."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from time import perf_counter

from filelock import FileLock, Timeout

from . import nlp, steam, storage, bias, diagnostics
from .forecast import forecast


def monday(when: datetime):
    return when.date() - timedelta(days=when.weekday())


def _examples(pool, limit):
    seen, result = set(), []
    for item in sorted(pool, key=lambda x: (x["topic"] == "Overall", -x["confidence"])):
        if item["topic"] in seen or len(item["text"]) < 12:
            continue
        seen.add(item["topic"])
        result.append(item)
        if len(result) == limit:
            break
    return result


def _aggregate(rows, selection=None):
    aspects = Counter(topic for r in rows for topic in r["topics"])
    classes = Counter(r["label"] for r in rows)
    return {
        "n": len(rows),
        "cohorts": bias.aggregate(rows),
        "selection": selection or {},
        "recommended": sum(r["recommended"] for r in rows),
        "hidden": sum(r["recommended"] and r["flagged"] for r in rows),
        "negative_total": sum(r["negative"] for r in rows),
        "aspects": dict(aspects),
        **{k + "_count": classes[k] for k in ("positive", "neutral", "negative")},
        "examples": _examples((r["example"] for r in rows if r["example"]), 5),
    }


def _rollup(data):
    sums = {k: sum(d[k] for d in data) for k in (
        "n", "recommended", "hidden", "positive_count", "negative_count", "neutral_count")}
    topics = Counter()
    for d in data:
        topics.update(d["aspects"])
    return {
        **sums,
        "aspects": dict(topics.most_common()),
        "rate": sums["recommended"] / sums["n"],
        "mixed": sums["hidden"] / max(1, sums["recommended"]),
        "negative": sum(d["negative_total"] for d in data) / sums["n"],
    }


def analyze(appid: int, weeks: int = 16, per_week: int = 80, progress=None):
    if type(appid) is not int or not 0 < appid <= 4294967295:
        raise ValueError("Enter a valid Steam App ID.")
    if not (type(weeks) is int and 4 <= weeks <= 52 and
            type(per_week) is int and 20 <= per_week <= 200):
        raise ValueError("Choose 4–52 weeks and a weekly cap of 20–200 reviews.")
    notify = progress or (lambda message: None)
    base = storage.data_dir()
    base.mkdir(parents=True, exist_ok=True)
    notify("Waiting for the local analysis engine")
    try:
        with FileLock(str(base / "analysis.lock"), timeout=180):
            return _run(appid, weeks, per_week, notify)
    except Timeout as exc:
        raise RuntimeError("Another analysis is taking longer than expected. Please retry.") from exc


def _run(appid, weeks, per_week, notify):
    tick = perf_counter()
    now = datetime.now(timezone.utc)
    cutoff = monday(now)
    dates = [(cutoff - timedelta(weeks=w)).isoformat() for w in range(weeks, 0, -1)]
    notify("Finding game on Steam")
    game = steam.resolve(appid)
    cache = storage.samples(appid, per_week, dates[0], dates[-1])
    selections = {}
    raw, notes = steam.fetch_reviews(appid, weeks, per_week, progress=notify,
                                     skip_starts=set(cache), week_stats=selections)
    _, hardware = nlp.device()
    scored = nlp.score_reviews(raw, notify)
    if monday(datetime.now(timezone.utc)) != cutoff:
        raise RuntimeError("A new UTC week began during analysis. Please run again.")
    by_date = defaultdict(list)
    for row in scored:
        key = monday(datetime.fromtimestamp(row["created"], timezone.utc)).isoformat()
        by_date[key].append(row)
    fresh = {day: _aggregate(by_date[day], selections.get(day))
             for day in dates if day not in cache}
    all_weeks = {**cache, **fresh}
    selected = [(day, all_weeks[day]) for day in dates if all_weeks[day]["n"]]
    if not selected:
        raise ValueError("No usable English reviews in this period. Try more weeks or another game.")
    weekly = [{"start": day, **_rollup([agg])} for day, agg in selected]
    summary = _rollup([agg for _, agg in selected])
    notify("Checking playtime, review groups and sampling differences")
    checks = diagnostics.report([all_weeks[d] for d in dates])
    reference = checks["benchmark"]
    if reference["rate"] is None:
        notes.append("Steam totals were incomplete. The full-period comparison is unavailable.")
    if reference["unscored"]:
        notes.append(f"{reference['unscored']} sampled reviews were blank after cleaning.")
    if len(weekly) < weeks:
        notes.append(f"{weeks-len(weekly)} weeks had no eligible reviews. Empty weeks are gaps.")
    if cache and not any("capped" in msg.lower() for msg in notes):
        notes.append("Completed weeks use saved English samples. The store score can differ.")
    notify("Scoring previous forecasts and updating the model")
    result = forecast(weekly, last_complete=dates[-1])
    notify("Checking current players on Steam")
    players = steam.current_players(appid)
    report = {
        **game, "players": players, "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "weeks_requested": weeks, "per_week": per_week, "weekly": weekly,
        "model": nlp.MODEL, "model_id": nlp.MODEL_ID, "pipeline": nlp.PIPELINE,
        "device": hardware, "summary": summary, "forecast": result, "warnings": notes,
        "bias": checks,
        "examples": _examples((x for _, agg in selected for x in agg["examples"]), 6),
        "run": {"new_reviews": len(scored), "cached_weeks": len(cache),
                "elapsed_seconds": round(perf_counter() - tick, 2)},
    }
    storage.commit(report, fresh)
    return report
