"""Offline Steam integration checks using synthetic responses and a fixed UTC clock."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

from gsi import steam

MONDAY = datetime(2026, 1, 12, tzinfo=timezone.utc)
END = int(MONDAY.timestamp())
START = END - 7 * 86400


def review(rid, created=START, **overrides):
    return {
        "recommendationid": str(rid),
        "timestamp_created": created,
        "timestamp_updated": created,
        "language": "english",
        "voted_up": False,
        "review": "  The servers lag.  ",
        "author": {"steamid": "private", "playtime_at_review": 245, "playtime_forever": 12345},
        **overrides,
    }


def page(rows):
    positive = sum(r["voted_up"] is True for r in rows)
    return {
        "response": {
            "query_summary": {"num_reviews": min(100, len(rows)), "total_reviews": len(rows),
                              "total_positive": positive, "total_negative": len(rows) - positive},
            "total_matching": len(rows),
            "reviews": rows[:100],
        }
    }


class SteamTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.handler = lambda req: page([])
        for target, kwargs in [
            ("gsi.steam._client", {"side_effect": self.client}),
            ("gsi.steam._cutoff", {"return_value": MONDAY}),
            ("gsi.steam.time.sleep", {}),
        ]:
            p = patch(target, **kwargs)
            p.start()
            self.addCleanup(p.stop)

    def client(self):
        def respond(request):
            self.requests.append(request)
            value = self.handler(request)
            return value if isinstance(value, httpx.Response) else httpx.Response(200, json=value)
        return httpx.Client(transport=httpx.MockTransport(respond))

    def test_utc_boundaries_and_skip_cache(self):
        audit = {"2025-12-29": {"cached": True}}
        steam.fetch_reviews(10, 3, 50, skip_starts={"2025-12-29"}, week_stats=audit)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(audit["2025-12-29"], {"cached": True})
        for day in ("2025-12-22", "2026-01-05"):
            self.assertEqual(audit[day], dict(matching=0, fetched=0, edited=0, empty=0,
                                               eligible=0, sampled=0, positive=0))
        for i, req in enumerate(self.requests):
            args = json.loads(req.url.params["input_json"])
            start = START - (2 - 2 * i) * 7 * 86400
            self.assertEqual(args["date_range_start"], start)
            self.assertEqual(args["date_range_end"], start + 7 * 86400 - 1)
            self.assertEqual(args["purchase_type"], 1)
            self.assertEqual(args["review_type"], 0)
            self.assertEqual(args["languages"], ["english"])
        self.assertEqual(steam.fetch_reviews(10, 1, 80, skip_starts={"2026-01-05"}), ([], []))
        self.assertEqual(len(self.requests), 2)

    def test_filter_edits_and_keep_only_allowed_fields(self):
        self.handler = lambda _: page([
            review(1), review(1), review(2, timestamp_updated=END),
            review(3, review=" "), review(4, language="spanish"),
            review(5, END - 1, voted_up=True),
        ])
        audit = {}
        rows, notes = steam.fetch_reviews(10, 1, 80, week_stats=audit)
        self.assertEqual(rows[0], {"id": "1", "created": START, "updated": START,
                                   "text": "The servers lag.", "recommended": False, "playtime": 245,
                                   "steam_purchase": None, "received_for_free": None,
                                   "written_during_early_access": None})
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[-1]["recommended"])
        self.assertTrue(any("edited" in n for n in notes))
        self.assertEqual(audit["2026-01-05"], dict(matching=6, fetched=5, edited=1,
                                                   empty=2, eligible=2, sampled=2, positive=1))

    def test_minutes_and_flags_distinguish_missing_from_zero(self):
        invalid = [None, -1, True, 2.2, "60", float("nan"), float("inf"), float("-inf"), 2**32]
        for value in invalid:
            with self.subTest(minutes=value):
                self.assertIsNone(steam._minutes({"author": {"playtime_at_review": value}}))
        self.handler = lambda _: page([
            review(1, author={"playtime_at_review": 0, "playtime_forever": 300},
                   steam_purchase=True, received_for_free=False, written_during_early_access=True),
            review(2, author={"playtime_forever": 500},
                   steam_purchase="false", received_for_free=1, written_during_early_access=None),
            review(3, author=None),
        ])
        audit = {}
        rows, _ = steam.fetch_reviews(10, 1, 80, week_stats=audit)
        self.assertEqual([r["playtime"] for r in rows], [0, None, None])
        self.assertIs(rows[0]["steam_purchase"], True)
        self.assertIs(rows[0]["received_for_free"], False)
        self.assertIs(rows[0]["written_during_early_access"], True)
        for name in ("steam_purchase", "received_for_free", "written_during_early_access"):
            self.assertIsNone(rows[1][name])
        self.assertEqual(audit["2026-01-05"]["positive"], 0)

    def test_optional_reference_is_never_guessed(self):
        for changes in [
            {"total_positive": None}, {"total_positive": True}, {"total_negative": -1},
            {"total_reviews": 10}, {"total_positive": 0, "total_negative": 2},
        ]:
            response = page([review(1), review(2, voted_up=True)])
            response["response"]["query_summary"].update(changes)
            self.handler = lambda _: response
            audit = {}
            rows, _ = steam.fetch_reviews(10, 1, 50, week_stats=audit)
            self.assertEqual(len(rows), 2)
            self.assertEqual(audit["2026-01-05"]["matching"], 2)
            self.assertIsNone(audit["2026-01-05"]["positive"])

    def test_recent_pages_spread_over_the_week_and_repeat(self):
        items = [review(i, START + i * 600, voted_up=i % 2 == 1) for i in reversed(range(1008))]

        def handler(req):
            args = json.loads(req.url.params["input_json"])
            return page([r for r in items
                         if args["date_range_start"] <= r["timestamp_created"] <= args["date_range_end"]])

        self.handler = handler
        audit = {}
        rows, notes = steam.fetch_reviews(10, 1, 200, week_stats=audit)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(audit["2026-01-05"], dict(matching=1008, positive=504, fetched=300,
                                                   edited=0, empty=0, eligible=300, sampled=200))
        self.assertEqual(len({r["id"] for r in rows}), 200)
        self.assertLess(rows[0]["created"], START + 3 * 86400)
        self.assertGreater(rows[-1]["created"], END - 86400)
        self.assertTrue(any("sample" in note for note in notes))
        self.assertEqual(rows, steam.fetch_reviews(10, 1, 200)[0])

    def test_failed_week_never_returns_partial_results(self):
        for bad in [{}, page([review(1, END)]), {"response": {"query_summary": {"num_reviews": 1}}}]:
            self.requests.clear()
            self.handler = lambda _: page([]) if len(self.requests) == 1 else bad
            audit = {}
            with self.assertRaisesRegex(steam.SteamError, "2026-01-05"):
                steam.fetch_reviews(10, 2, 25, week_stats=audit)
            self.assertFalse(audit)

    def test_bounded_retry_and_live_zero(self):
        self.handler = lambda _: httpx.Response(503)
        self.assertIsNone(steam.current_players(10))
        self.assertEqual(len(self.requests), 3)
        self.handler = lambda _: {"response": {"player_count": 0, "result": 1}}
        self.assertEqual(steam.current_players(10), 0)
        self.handler = lambda _: httpx.Response(429, headers={"Retry-After": "120"})
        with self.assertRaisesRegex(steam.SteamError, "rate limit"):
            steam.fetch_reviews(10, 1, 20)
        self.assertEqual(len(self.requests), 5)

    def test_search_ids_and_store_links(self):
        game = {"appid": 10, "name": "Example"}
        self.handler = lambda _: {"10": {"success": True, "data": {"name": "Example"}}}
        for q in ["10", "https://store.steampowered.com/app/10/example", "https://steamdb.info/app/10/"]:
            self.assertEqual(steam.search(q), [game])
            self.assertEqual(self.requests[-1].url.host, "store.steampowered.com")
        self.handler = lambda _: {"items": [{"type": "app", "id": 10, "name": "Example"}]}
        self.assertEqual(steam.search("Example"), [game])
        with self.assertRaises(ValueError):
            steam.search("https://example.net/app/10/")
        with self.assertRaises(ValueError):
            steam.fetch_reviews(10, 105, 90)
        with self.assertRaises(ValueError):
            steam.fetch_reviews(10, 10, 201)
