"""Replay one game's completed review samples in predict-then-update order."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean

import numpy as np


WEEK = timedelta(days=7)
MIN_REVIEWS = 10
WINDOW = 4
WARMUP = 3
MIN_CHECKS = 6
GATE_WINDOW = 8
MIN_GAIN = 0.0025  # absolute reduction in MAE, i.e. 0.25 percentage points
RIDGE = 6.0
DECAY = 0.95
MAX_CORRECTION = 0.10


def _monday(value: str) -> date:
    day = date.fromisoformat(value)
    if day.weekday() != 0:
        raise ValueError("Each week must start on a UTC Monday.")
    return day


def _fraction(value: float) -> float:
    x = float(value)
    if not 0 <= x <= 1:
        raise ValueError("Expected a finite fraction between 0 and 1.")
    return x


@dataclass(frozen=True)
class _Week:
    n: int
    rate: float
    negative: float
    mixed: float
    topics_per_review: float

    @classmethod
    def read(cls, row: dict) -> _Week:
        n = int(row["n"])
        rate = _fraction(row["rate"])
        negative = _fraction(row["negative"])
        mixed = _fraction(row["mixed"]) if round(n * rate) >= 5 else 0.0
        counts = tuple(int(count) for count in row.get("aspects", {}).values())
        if any(count < 0 or count > n for count in counts):
            raise ValueError("Each topic may occur at most once per review.")
        return cls(n, rate, negative, mixed, sum(counts) / n)


def _baseline(context: deque[_Week]) -> float:
    return sum(w.n * w.rate for w in context) / sum(w.n for w in context)


def _features(context: deque[_Week]) -> np.ndarray:
    """Current level minus the previous three-week mean, in units of 0.1."""
    *past, now = context
    signals = [
        now.negative - fmean(w.negative for w in past),
        now.mixed - fmean(w.mixed for w in past),
        now.topics_per_review - fmean(w.topics_per_review for w in past),
    ]
    if any(round(w.n * w.rate) < 5 for w in context):
        signals[1] = 0.0  # unstable or undefined denominator
    return np.clip(np.array(signals) * 10, -2.0, 2.0)


def _mae(rows, key: str) -> float | None:
    return fmean(abs(r[key] - r["actual"]) for r in rows) if rows else None


def _text_wins(recent: deque[dict]) -> int:
    return sum(
        abs(r["text"] - r["actual"]) < abs(r["baseline"] - r["actual"])
        for r in recent
    )


def _text_weight(recent: deque[dict]) -> float:
    """Choose the blend using only forecasts resolved before this prediction."""
    if len(recent) < MIN_CHECKS:
        return 0.0
    base = _mae(recent, "baseline")
    text = _mae(recent, "text")
    if base - text < MIN_GAIN or 2 * _text_wins(recent) <= len(recent):
        return 0.0
    # Inverse-MAE weighting, retaining at least a quarter of the baseline.
    return min(0.75, base / (base + text))


class _Learner:
    """The state for one uninterrupted run of sufficiently sampled weeks."""

    def __init__(self):
        self.context = deque(maxlen=WINDOW)
        self.recent = deque(maxlen=GATE_WINDOW)
        self.gram = np.zeros((3, 3))
        self.rhs = np.zeros(3)
        self.updates = 0

    def predict(self) -> dict:
        base = _baseline(self.context)
        text = None
        if self.updates >= WARMUP:
            coefficients = np.linalg.solve(self.gram + RIDGE * np.eye(3), self.rhs)
            delta = _features(self.context) @ coefficients
            delta = np.clip(delta, -MAX_CORRECTION, MAX_CORRECTION)
            text = float(np.clip(base + delta, 0.0, 1.0))
        weight = _text_weight(self.recent)
        adaptive = base if not weight else base + weight * (text - base)
        return {"baseline": base, "text": text, "adaptive": adaptive, "text_weight": weight}

    def observe(self, start: str, week: _Week) -> dict | None:
        resolved = None
        if len(self.context) == WINDOW:
            before = self.predict()
            if before["text"] is not None:
                resolved = {"start": start, "actual": week.rate, **before}
                self.recent.append(resolved)

            # Sufficient statistics of a discounted regression on baseline errors.
            # No feature here sees the new week's text or recommendation volume.
            x = _features(self.context)
            self.gram = DECAY * self.gram + np.outer(x, x)
            self.rhs = DECAY * self.rhs + x * (week.rate - before["baseline"])
            self.updates += 1
        self.context.append(week)
        return resolved


def forecast(weeks: list[dict], *, last_complete: str | None = None) -> dict:
    """Predict the week after last_complete (default: last input Monday).

    Pass the expected final *completed* Monday if trailing empty weeks are omitted.
    All rates, errors and weights are fractions. Dates use the UTC calendar.
    """
    learner = _Learner()
    history = []
    previous = None
    end = _monday(last_complete) if last_complete else None
    for row in sorted(weeks, key=lambda w: w["start"]):
        day = _monday(row["start"])
        if end is not None and day > end:
            continue
        if day == previous:
            raise ValueError("Pass one aggregate per week.")
        if previous is not None and day != previous + WEEK:
            learner = _Learner()
        previous = day
        if int(row["n"]) < MIN_REVIEWS:
            learner = _Learner()
            continue
        result = learner.observe(day.isoformat(), _Week.read(row))
        if result:
            history.append(result)

    end = end or previous
    report = {
        "target_start": (end + WEEK).isoformat() if end else None,
        "baseline_mae": _mae(history, "baseline"),
        "text_mae": _mae(history, "text"),
        "adaptive_mae": _mae(history, "adaptive"),
        "evaluated": len(history),
        "history": history,
        "prediction": None,
        "baseline": None,
        "adaptive": None,
        "text": None,
        "text_weight": 0.0,
        "mode": "Insufficient data",
        "note": f"The last complete week needs at least {MIN_REVIEWS} reviews.",
    }
    if not learner.context or previous != end:
        return report

    current = learner.predict()
    report.update(current)
    report["prediction"] = current["adaptive"]
    report["mode"] = "Ratings only"
    recent = learner.recent
    if len(learner.context) < WINDOW:
        report["note"] = "Short history. Using only the latest consecutive review samples."
    elif len(recent) < MIN_CHECKS:
        report["note"] = (f"{len(recent)} of {MIN_CHECKS} weekly comparisons completed "
                          "before text can influence the forecast.")
    else:
        wins = _text_wins(recent)
        report["note"] = f"Text won {wins} of the last {len(recent)} weekly comparisons. "
        if current["text_weight"]:
            report["mode"] = "Ratings + text"
            report["note"] += "It also reduced average error by at least 0.25 percentage points."
        elif 2 * wins <= len(recent):
            report["note"] += "A majority is required."
        else:
            report["note"] += "The error reduction fell short of 0.25 percentage points."
    return report
