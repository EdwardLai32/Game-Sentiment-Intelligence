"""Audit-specific regression checks. No live HTTP or model is required."""
from datetime import datetime, timezone
import json

import pytest

from gsi import ROOT, analysis, diagnostics, nlp


def test_pilot_counts_are_replayable_without_review_text():
    data = json.loads((ROOT / "examples/pilot.json").read_text(encoding="utf-8"))
    checks = {game["appid"]: diagnostics.report(game["weekly"]) for game in data}
    cs = checks[730]
    assert cs["benchmark"]["matching"] == 65014
    assert cs["benchmark"]["gap"] == pytest.approx(-0.01757794475)
    assert cs["groups"][0]["comparison"]["gap"] == pytest.approx(122/137 - 623/850)
    assert cs["groups"][0]["comparison"]["same_weeks"] == 16
    assert checks[413150]["groups"][0]["comparison"]["gap"] == pytest.approx(187/199 - 683/688)
    assert checks[570]["groups"][0]["comparison"]["status"] == "inconclusive"
    for game in data:
        for w in game["weekly"]:
            for buckets in w["cohorts"].values():
                for field in ("n", "recommended", "hidden"):
                    assert sum(c[field] for c in buckets.values()) == w[field]
            assert "examples" not in w and "text" not in w


def weekly(n, yes, total, positive):
    return {"n": n, "recommended": yes,
            "selection": {"matching": total, "positive": positive, "sampled": n}}


def test_rate_decomposition_is_exact():
    # The samples are equally sized even though one week had 9x the volume.
    sample = [weekly(10, 7, 900, 720), weekly(10, 3, 100, 30)]
    b = diagnostics.benchmark(sample)
    assert b["matching"] == 1000 and b["coverage"] == 0.02
    assert b["rate"] == 0.75 and b["weekly_rate"] == pytest.approx(0.55)
    assert b["gap"] == -0.25
    assert b["sampling_gap"] == pytest.approx(-0.05)
    assert b["mix_gap"] == pytest.approx(-0.20)
    assert b["sampling_gap"] + b["mix_gap"] == pytest.approx(b["gap"])


def test_incomplete_benchmark_cannot_masquerade_as_complete():
    for missing in (None, 1, True, 12):
        # A sample containing 3 positives and 2 negatives cannot come from
        # a set of 10 reviews with just 1 positive, even if the total looks valid.
        x = diagnostics.benchmark([weekly(5, 3, 10, missing), weekly(1, 0, 20, 5)])
        assert x["weeks"] == 1
        assert x["coverage"] == pytest.approx(0.2)
        assert x["rate"] is x["gap"] is x["mix_gap"] is x["sampling_gap"] is None
    x = diagnostics.benchmark([weekly(5, 3, 4, 3)])
    assert x["coverage"] is None and x["matching"] is None
    x = diagnostics.benchmark([weekly(0, 0, 0, None), weekly(0, 0, 5, 0), weekly(5, 5, 5, 5)])
    assert x["coverage"] == 0.5
    assert x["gap"] == 0.5 and x["sampling_gap"] == 0
    assert diagnostics.benchmark([])["rate"] is None


def test_duplicates_are_anchored_to_their_utc_week_and_same_full_text():
    # Midnight Jan 1, 2025 is the same ISO week as Dec 30, 2024.
    def row(date, text):
        return {"created": int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()),
                "text": text, "recommended": True, "playtime": 999999, "steamid": "private"}

    first = "This game was absolutely something special!"
    inputs = [
        row("2025-01-01", "THIS game... was absolutely something special."),
        row("2024-12-30", first), row("2025-01-06", first),
        row("2025-01-06", "I like it"), row("2025-01-06", "I like it"),
        row("2025-01-06", first + " Extra content"),
    ]
    scored = nlp.score_reviews(inputs, classifier=lambda texts, _: {t: [0.8, 0.1, 0.1] for t in texts})
    assert [r["repeated"] for r in scored] == [False, True, False, False, False, False]
    assert [r["brief"] for r in scored] == [False, False, False, True, True, False]
    persisted = json.dumps(analysis._aggregate(scored))
    assert "999999" not in persisted and "private" not in persisted and first not in persisted


def test_within_week_comparison_detects_composition_reversal():
    def build(a, yes_a, b, yes_b):
        reviews = [{"playtime": hours * 60, "recommended": i < yes, "flagged": False,
                    "label": "neutral", "negative": 0.25, "topics": [], "example": None}
                   for hours, n, yes in ((1, a, yes_a), (300, b, yes_b))
                   for i in range(n)]
        return analysis._aggregate(reviews)
    # New reviewers recommend less often in each week, yet they concentrate
    # in the high-rating weeks. A pooled result points in the opposite direction.
    w = [build(90, 72, 10, 9), build(10, 1, 90, 18), build(90, 72, 10, 9)]
    c = diagnostics.report(w)["groups"][0]["comparison"]
    assert c["gap"] > 0 and c["same_week_gap"] == pytest.approx(-0.10)
    assert c["reversal"] and c["overlap_count"] == 30
    x = diagnostics.report(w[:2])["groups"][0]["comparison"]
    assert x["same_week_gap"] is None and not x["reversal"]
    x = diagnostics.report([build(80, 30, 0, 0), build(0, 0, 80, 70)])["groups"][0]["comparison"]
    assert x["gap"] is not None and x["same_week_gap"] is None


def test_forecast_and_sample_inputs_do_not_include_diagnostics():
    row = {"created": 0, "text": "Great", "recommended": True,
           "playtime": 23, "received_for_free": True}
    scored = nlp.score_reviews([row], classifier=lambda ts, p: {t: [1, 0, 0] for t in ts})
    cached = analysis._aggregate(scored, {"matching": 300, "positive": 12})
    assert "cohorts" in cached
    features = analysis._rollup([cached])
    assert not {"cohorts", "selection", "bias", "received_for_free", "playtime"}.intersection(features)
