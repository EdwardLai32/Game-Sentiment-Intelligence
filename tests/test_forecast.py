"""Synthetic fixtures test the learning rules, never the quality of a game."""

import json
import unittest
from datetime import date, timedelta
from statistics import fmean

from gsi.forecast import forecast


def monday(i):
    return (date(2026, 1, 5) + timedelta(weeks=i)).isoformat()


def sample(k):
    """Alternating sentiment predicts next week's deviation from the mean."""
    return [
        {
            "start": monday(i),
            "n": 100,
            "rate": 0.8 if i % 2 == 0 else 0.6,
            "negative": 0.55 if i % 2 == 0 else 0.15,
            "mixed": 0.10,
            "aspects": {"performance": 4},
        }
        for i in range(k)
    ]


class ForecastTest(unittest.TestCase):
    def test_empty_sparse_and_stale(self):
        empty = forecast([])
        self.assertIsNone(empty["target_start"])
        self.assertIsNone(empty["prediction"])
        self.assertIsNone(empty["baseline_mae"])
        for result in [
            forecast([{"start": monday(0), "n": 0}]),
            forecast([{"start": monday(0), "n": 9}]),
            forecast(sample(16), last_complete=monday(16)),
        ]:
            self.assertIsNone(result["prediction"])
            self.assertEqual(result["mode"], "Insufficient data")
        self.assertEqual(forecast([], last_complete=monday(0))["target_start"], monday(1))

    def test_volume_weighting_and_short_history(self):
        rows = sample(2)
        rows[1]["n"] = 50
        result = forecast(rows)
        self.assertAlmostEqual(result["prediction"], (80 + 30) / 150)
        self.assertEqual(result["text_weight"], 0.0)
        self.assertIsNone(result["text_mae"])
        self.assertEqual(result["target_start"], monday(2))
        self.assertEqual(result["evaluated"], 0)
        self.assertEqual(forecast(list(reversed(rows))), result)

    def test_replay_scores_match_each_historical_forecast(self):
        rows = sample(22)
        final = forecast(rows)
        self.assertEqual(final["evaluated"], 15)
        for i, record in enumerate(final["history"], start=7):
            prediction = forecast(rows[:i])
            self.assertEqual(record["actual"], rows[i]["rate"])
            self.assertEqual(record["start"], prediction["target_start"])
            self.assertEqual(record["text_weight"], prediction["text_weight"])
            self.assertEqual(record["baseline"], prediction["baseline"])
            self.assertEqual(record["text"], prediction["text"])
            self.assertEqual(record["adaptive"], prediction["prediction"])
            self.assertEqual(prediction, forecast(rows, last_complete=monday(i - 1)))
        for key in ("baseline", "text", "adaptive"):
            errors = [abs(r[key] - r["actual"]) for r in final["history"]]
            self.assertAlmostEqual(fmean(errors), final[key + "_mae"])
        json.dumps(final, allow_nan=False)

    def test_promotion_then_reversal(self):
        rows = sample(28)
        self.assertEqual(forecast(rows[:12])["text_weight"], 0)
        promoted = forecast(rows[:13])
        self.assertGreater(promoted["text_weight"], 0)
        self.assertLessEqual(promoted["text_weight"], 0.75)
        self.assertAlmostEqual(promoted["adaptive_mae"], promoted["baseline_mae"])
        before = forecast(rows[:24])
        self.assertLess(before["adaptive_mae"], before["baseline_mae"])
        for row in rows[24:]:
            row["rate"] = 0.6 if row["rate"] == 0.8 else 0.8
        after = forecast(rows)
        self.assertEqual(after["text_weight"], 0)
        self.assertEqual(after["prediction"], after["baseline"])

    def test_no_signal_never_wins_a_tie(self):
        rows = sample(24)
        for row in rows:
            row.update(negative=0.5, mixed=0, aspects={})
        result = forecast(rows)
        self.assertEqual(result["text_weight"], 0)
        self.assertEqual(result["adaptive_mae"], result["baseline_mae"])
        self.assertEqual(result["text_mae"], result["baseline_mae"])

    def test_omitted_and_thin_weeks_reset_state(self):
        rows = sample(19)
        del rows[15]
        after = forecast(rows)
        self.assertEqual(after["prediction"], forecast(rows[-3:])["prediction"])
        self.assertEqual(after["evaluated"], 8)
        self.assertEqual(after["text_weight"], 0)
        rows.insert(15, {"start": monday(15), "n": 9})
        self.assertEqual(forecast(rows), after)

    def test_zero_recommendations_and_extreme_signals(self):
        rows = sample(22)
        for i, row in enumerate(rows):
            if i % 2 == 0:
                row.update(rate=0, mixed=None)
            else:
                row.update(rate=1, aspects={"lag": 100, "bugs": 100})
        result = forecast(rows)
        for row in result["history"]:
            self.assertLessEqual(abs(row["text"] - row["baseline"]), 0.100001)
            self.assertTrue(0 <= row["adaptive"] <= 1)
        json.dumps(result, allow_nan=False)

    def test_bad_input_rejected(self):
        rows = sample(2)
        invalid = [
            rows + [rows[1]],
            [dict(rows[0], start="2026-01-06")],
            [dict(rows[0], rate=float("nan"))],
            [dict(rows[0], aspects={"lag": 105})],
        ]
        for bad in invalid:
            with self.assertRaises(ValueError):
                forecast(bad)
