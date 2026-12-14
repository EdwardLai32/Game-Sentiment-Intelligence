"""Checks for subgroup denominators, sparse samples and uncertainty."""

import json
import unittest

from gsi.bias import aggregate, summarize


def review(up=True, flagged=False, **fields):
    return {"recommended": up, "flagged": flagged, **fields}


def group(rows, key="playtime"):
    groups = summarize([aggregate(rows)])["groups"]
    return next(g for g in groups if g["key"] == key)


def playtime_contrast(x, na, y, nb):
    rows = [review(i < x, playtime=0) for i in range(na)]
    rows.extend(review(i < y, playtime=3000) for i in range(nb))
    return group(rows)["comparison"]


class SubgroupTest(unittest.TestCase):
    def test_empty_and_private(self):
        empty = summarize([aggregate([])])
        self.assertEqual(empty, summarize([]))
        self.assertEqual(len(empty["groups"]), 6)
        self.assertAlmostEqual(empty["confidence"], 1 - 0.05 / 6)
        for g in empty["groups"]:
            self.assertEqual(g["comparison"]["status"], "sparse")
            self.assertTrue(all(r["rate"] is None and r["mixed"] is None for r in g["rows"]))
        data = aggregate([review(text="SECRET", author="SECRET", steamid="SECRET", id="SECRET")])
        self.assertNotIn("SECRET", json.dumps(data, allow_nan=False))
        self.assertNotIn("SECRET", json.dumps(summarize([data]), allow_nan=False))

    def test_playtime_boundaries(self):
        minutes = [0, 119, 120, 599, 600, 2999, 3000, 11999, 12000, 50000, None, -1, True]
        result = group([review(playtime=m) for m in minutes])
        self.assertEqual([r["n"] for r in result["rows"]], [2, 2, 2, 2, 2, 3])
        self.assertEqual(result["known"], 10)
        self.assertEqual(result["unknown"], 3)
        self.assertEqual(result["comparison"]["n_a"], 4)
        self.assertEqual(result["comparison"]["n_b"], 4)
        # A known zero is in the <2h bin. The mid-range belongs in neither arm.
        singleton = group([review(playtime=0), review(False, playtime=600)])
        self.assertEqual(singleton["comparison"]["rate_a"], 1.0)
        self.assertIsNone(singleton["comparison"]["rate_b"])

    def test_flags_unknowns_and_recommended_denominator(self):
        for key in ("steam_purchase", "received_for_free", "written_during_early_access",
                    "brief", "repeated"):
            rows = [
                review(True, True, **{key: True}),
                review(True, False, **{key: True}),
                review(False, True, **{key: True}),
                review(False, True, **{key: False}),
                review(**{key: None}), review(),
            ]
            outcome = group(rows, key)
            self.assertEqual((outcome["known"], outcome["unknown"]), (4, 2))
            yes, no, unknown = outcome["rows"]
            self.assertEqual(yes["rate"], 2 / 3)
            self.assertEqual(yes["hidden"], 1)
            self.assertEqual(yes["mixed"], 0.5)
            self.assertEqual(no["rate"], 0)
            self.assertIsNone(no["mixed"])
            self.assertTrue(unknown["unknown"])
            self.assertEqual(outcome["comparison"]["rate_b"], 0)

    def test_counts_accumulate_before_comparing(self):
        first = [review(playtime=10)] * 10 + [review(False, playtime=3000)] * 20
        second = [review(False, playtime=10)] * 30 + [review(playtime=3000)] * 10
        merged = summarize([aggregate(first), aggregate(second)])
        self.assertEqual(merged, summarize([aggregate(first + second)]))
        c = merged["groups"][0]["comparison"]
        self.assertAlmostEqual(c["gap"], 0.25 - 1 / 3)
        self.assertEqual(c["status"], "inconclusive")

    def test_small_samples_suppress_gap_only(self):
        c = playtime_contrast(29, 29, 0, 200)
        self.assertEqual(c["status"], "sparse")
        self.assertEqual((c["rate_a"], c["rate_b"]), (1, 0))
        self.assertTrue(all(c[k] is None for k in ("gap", "low", "high")))
        self.assertEqual(playtime_contrast(30, 30, 0, 30)["status"], "signal")

    def test_newcombe_against_statsmodels_reference(self):
        # confint_proportions_2indep(65,123,30,89,alpha=.05/6,method="newcomb")
        positive = playtime_contrast(65, 123, 30, 89)
        self.assertAlmostEqual(positive["low"], 0.009134131796841444)
        self.assertAlmostEqual(positive["high"], 0.3540548811164864)
        negative = playtime_contrast(30, 89, 65, 123)
        self.assertAlmostEqual(negative["low"], -positive["high"])
        self.assertAlmostEqual(negative["high"], -positive["low"])
        self.assertEqual(negative["status"], "signal")

    def test_practical_threshold_and_uncertainty_both_required(self):
        tiny = playtime_contrast(2100, 5000, 1900, 5000)
        self.assertGreater(tiny["low"], 0)
        self.assertEqual(tiny["status"], "inconclusive")
        self.assertEqual(playtime_contrast(2250, 5000, 2000, 5000)["status"], "signal")
        uncertain = playtime_contrast(19, 30, 15, 30)
        self.assertGreater(uncertain["gap"], 0.05)
        self.assertLess(uncertain["low"], 0)
        self.assertEqual(uncertain["status"], "inconclusive")

    def test_extremes_are_bounded(self):
        for a, b in [(30, 30), (0, 0), (30, 0), (0, 30)]:
            c = playtime_contrast(a, 30, b, 30)
            self.assertTrue(-1 <= c["low"] <= c["gap"] <= c["high"] <= 1)
            json.dumps(c, allow_nan=False)
