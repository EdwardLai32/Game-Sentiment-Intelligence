"""Read-only public Steam data. Plain text reviews are untrusted input.

See docs/steam.md for the sampling strategy and historical limitations.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx

_STORE = "https://store.steampowered.com/api"
_REVIEWS = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
_PLAYERS = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/"
_WEEK = 7 * 86400
_APP_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:store\.steampowered\.com|steamdb\.info)/app/([0-9]+)(?:[/?#].*)?",
    re.IGNORECASE,
)


class SteamError(RuntimeError):
    """A Steam lookup failed. Do not cache this as an empty sample."""


def _appid(value: int) -> int:
    if type(value) is not int or not 0 < value <= 4294967295:
        raise ValueError("Enter a valid positive Steam App ID.")
    return value


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(15, connect=6),
                        headers={"User-Agent": "GameSentimentIntelligence/1.0"})


def _read(client: httpx.Client, url: str, **params) -> dict:
    """Bound all retries. Do not repeatedly request a rate-limited endpoint."""
    for attempt in range(3):
        delay = 2 ** attempt
        try:
            response = client.get(url, params=params)
            if response.status_code == 429:
                retry_after = response.headers.get("retry-after", "5")
                if not retry_after.isdigit() or int(retry_after) > 10 or attempt:
                    raise SteamError("Steam rate limit reached. Wait a few minutes and retry.")
                delay = max(delay, int(retry_after))
            elif response.status_code in (408, 500, 502, 503, 504):
                if attempt == 2:
                    raise SteamError(f"Steam is temporarily unavailable (HTTP {response.status_code}).")
            elif not response.is_success:
                raise SteamError(f"Steam returned HTTP {response.status_code}. Check the game and retry.")
            else:
                result = response.headers.get("x-eresult", "1")
                if result != "1":
                    raise SteamError(f"Steam could not process this request (code {result}).")
                payload = response.json()
                if not isinstance(payload, dict):
                    raise SteamError("Steam sent an unexpected response.")
                return payload
        except (httpx.RequestError, ValueError) as exc:
            if attempt == 2:
                raise SteamError("Could not read Steam data. Check your connection and retry.") from exc
        time.sleep(delay)
    raise SteamError("Steam request failed.")


def resolve(appid: int) -> dict:
    """Resolve a numeric ID using the public English-language US storefront."""
    with _client() as client:
        data = _read(client, f"{_STORE}/appdetails", appids=_appid(appid),
                     filters="basic", cc="us", l="english")
    entry = data.get(str(appid)) or {}
    name = (entry.get("data") or {}).get("name") if entry.get("success") else None
    if not isinstance(name, str) or not name.strip():
        raise SteamError(f"Steam app {appid} is unavailable in the US store. Check the App ID.")
    return {"appid": appid, "name": name.strip()}


def search(query: str) -> list[dict]:
    """Look up a title, ID or app link. Pasted links are parsed locally, never requested."""
    term = query.strip()
    if not term:
        return []
    if len(term) > 512:
        raise ValueError("Enter a shorter Steam title or App ID.")
    match = _APP_LINK.fullmatch(term)
    if match or re.fullmatch(r"[0-9]+", term):
        return [resolve(int(match[1] if match else term))]
    if "://" in term:
        raise ValueError("Use a Steam Store or SteamDB app link, game title or App ID.")
    with _client() as client:
        data = _read(client, f"{_STORE}/storesearch/", term=term, l="english", cc="us")
    if not isinstance(data.get("items"), list):
        raise SteamError("Steam search returned an unexpected response.")
    return [
        {"appid": row["id"], "name": row["name"]}
        for row in data["items"]
        if row.get("type") == "app" and isinstance(row.get("id"), int) and row.get("name")
    ]


def current_players(appid: int) -> int | None:
    """One live snapshot for display only. Missing counts are distinct from zero."""
    try:
        with _client() as client:
            result = _read(client, _PLAYERS, appid=_appid(appid)).get("response") or {}
        count = result.get("player_count")
        if result.get("result") == 1 and type(count) is int and count >= 0:
            return count
    except SteamError:
        pass
    return None


def _page(client: httpx.Client, appid: int, start: int, end: int,
          totals: dict | None = None) -> tuple[list[dict], int]:
    # Steam's upper bound is inclusive. Our windows are half open.
    args = dict(appid=appid, filter=1, languages=["english"], purchase_type=1,
                review_type=0, filter_offtopic_activity=True, num_per_page=100,
                date_range_start=start, date_range_end=end - 1)
    data = _read(client, _REVIEWS, input_json=json.dumps(args, separators=(",", ":")))
    payload = data.get("response") or {}
    rows = payload.get("reviews", [])
    summary = payload.get("query_summary") or {}
    if not isinstance(rows, list) or summary.get("num_reviews") != len(rows):
        raise SteamError("Steam returned incomplete review data.")
    count = payload.get("total_matching", summary.get("total_reviews"))
    if type(count) is not int or (count and not rows) or count < len(rows):
        raise SteamError("Steam returned inconsistent review counts.")
    for row in rows:
        if not start <= row["timestamp_created"] < end:
            raise SteamError("Steam returned reviews outside the requested time period.")
    # Only the full-week request may set the reference population. Additional
    # time bands have their own date-scoped summaries and can overlap this page.
    if totals is not None:
        positive = summary.get("total_positive")
        negative = summary.get("total_negative")
        valid = (type(positive) is int and type(negative) is int
                 and positive >= 0 and negative >= 0
                 and positive + negative == count == summary.get("total_reviews"))
        totals.update(matching=count, positive=positive if valid else None)
    return rows, count


def _minutes(raw: dict) -> int | None:
    """Zero is valid. Never substitute today's lifetime playtime for a missing value."""
    author = raw.get("author")
    value = author.get("playtime_at_review") if isinstance(author, dict) else None
    if type(value) is float and value.is_integer():
        value = int(value)
    return value if type(value) is int and 0 <= value <= 4294967295 else None


def _clean(raw: dict, end: int, excluded: Counter) -> dict | None:
    if raw["timestamp_updated"] >= end:
        excluded["edited"] += 1
        return None
    text = raw["review"].strip()
    if not text or raw.get("language") != "english":
        excluded["empty"] += 1
        return None
    if type(raw["voted_up"]) is not bool:
        raise SteamError("Steam omitted a review recommendation.")
    row = dict(id=str(raw["recommendationid"]), text=text, recommended=raw["voted_up"],
               created=int(raw["timestamp_created"]), updated=int(raw["timestamp_updated"]),
               playtime=_minutes(raw))
    for field in ("steam_purchase", "received_for_free", "written_during_early_access"):
        row[field] = raw.get(field) if type(raw.get(field)) is bool else None
    return row


def _sample(client: httpx.Client, appid: int, start: int, limit: int, stats: Counter,
            totals: dict | None = None) -> list[dict]:
    """Sample at most three recent pages, spanning early, middle and late week."""
    end = start + _WEEK
    pages, count = _page(client, appid, start, end, totals)
    # Vary the first two cutoffs between weeks without changing a re-run's sample.
    seed = hashlib.sha256(f"{appid}/{start}".encode()).digest()
    early = start + (32 + seed[0] % 37) * 3600
    middle = start + (88 + seed[1] % 37) * 3600
    if count > len(pages):
        for a, b in [(start, early), (early, middle)]:
            time.sleep(0.12)
            extra, _ = _page(client, appid, a, b)
            pages.extend(extra)
    unique = {r["recommendationid"]: r for r in pages}
    stats["capped"] += count > limit or count > len(unique)
    excluded = Counter()
    groups = [[], [], []]
    for raw in unique.values():
        row = _clean(raw, end, excluded)
        if row:
            band = int(row["created"] >= early) + int(row["created"] >= middle)
            groups[band].append(row)

    # Interleave bands, redistributing spare places when one runs out of reviews.
    # Deterministic hashing avoids favouring the most recent item on each page.
    for band in groups:
        band.sort(key=lambda r: hashlib.sha256(r["id"].encode()).digest())
    result = []
    while len(result) < limit and any(groups):
        for band in groups:
            if band and len(result) < limit:
                result.append(band.pop())
    stats.update(excluded)
    if totals is not None:
        totals.update(fetched=len(unique), edited=excluded["edited"], empty=excluded["empty"],
                      eligible=len(unique) - excluded.total(), sampled=len(result))
        positive = totals["positive"]
        if positive is not None:
            # Reject a reference that cannot contain the retrieved votes.
            yes = sum(r.get("voted_up") is True for r in unique.values())
            no = sum(r.get("voted_up") is False for r in unique.values())
            if not yes <= positive <= count - no or len(unique) > count:
                totals["positive"] = None
    return result


def _cutoff() -> datetime:
    now = datetime.now(timezone.utc)
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def fetch_reviews(
    appid: int, weeks: int, per_week: int, progress: Callable[[str], None] | None = None,
    skip_starts: set[str] | None = None, week_stats: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """Fetch complete UTC weeks. Update week_stats for uncached Mondays on success."""
    _appid(appid)
    if type(weeks) is not int or not 1 <= weeks <= 104:
        raise ValueError("Choose 1 to 104 complete weeks.")
    if type(per_week) is not int or not 1 <= per_week <= 200:
        raise ValueError("Choose 1 to 200 reviews per week.")
    cutoff = _cutoff()
    starts = [cutoff - timedelta(weeks=w) for w in range(weeks, 0, -1)]
    starts = [s for s in starts if s.date().isoformat() not in (skip_starts or set())]
    if not starts:
        return [], []
    stats = Counter()
    audit = {}
    seen = set()
    rows = []
    with _client() as client:
        for index, start in enumerate(starts, 1):
            day = start.date().isoformat()
            if progress:
                progress(f"Reading Steam reviews for {day} · week {index} of {len(starts)}")
            if index > 1:
                time.sleep(0.12)
            try:
                audit[day] = {}
                sample = _sample(client, appid, int(start.timestamp()), per_week, stats, audit[day])
            except SteamError as exc:
                raise SteamError(f"Week of {day}. {exc}") from exc
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                raise SteamError(f"Steam returned incomplete data for the week of {day}.") from exc
            previous = len(rows)
            for row in sample:
                if row["id"] not in seen:
                    seen.add(row["id"])
                    rows.append(row)
            audit[day]["sampled"] = len(rows) - previous
    if week_stats is not None:
        week_stats.update(audit)
    notes = []
    if stats["capped"]:
        notes.append("Busy weeks use capped samples across three time bands. Results may differ from the store score.")
    if stats["edited"]:
        notes.append(f"Excluded {stats['edited']} reviews edited after their creation week.")
    if stats["empty"]:
        notes.append(f"Skipped {stats['empty']} empty or non-English reviews.")
    return sorted(rows, key=lambda r: (r["created"], r["id"])), notes
