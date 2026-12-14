from datetime import datetime, timedelta, timezone
import json
import time

from fastapi.testclient import TestClient
import pytest

from gsi import ROOT, analysis, nlp, storage, web
from gsi.forecast import forecast


def test_aspect_detection_and_redaction():
    row = {"created": 1, "recommended": True,
           "text": "Good gameplay but terrible servers. Servers keep crashing! @foo http://bad.invalid"}
    def fake(strings, progress):
        return {s: [0.8, 0.1, 0.1] if "Good" in s else [0.02, 0.02, 0.96] for s in strings}

    result = nlp.score_reviews([row], classifier=fake)[0]
    assert result["flagged"] and result["label"] == "positive"
    assert sorted(result["topics"]) == ["Bugs & crashes", "Servers"]
    assert "foo" not in nlp.clean(row["text"]) and "bad.invalid" not in nlp.clean(row["text"])
    assert analysis._aggregate([result])["hidden"] == 1


@pytest.fixture()
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("GSI_DATA", str(tmp_path / "fixture"))
    monkeypatch.setenv("GSI_AUTO_REFRESH", "0")
    monkeypatch.setattr(analysis.steam, "resolve", lambda appid: {"appid": appid, "name": "Example"})
    monkeypatch.setattr(analysis.steam, "current_players", lambda appid: None)
    monkeypatch.setattr(nlp, "device", lambda: ("cpu", "CPU"))
    origin = datetime(2026, 5, 11, 1, tzinfo=timezone.utc)

    class Clock:
        current = origin

        @classmethod
        def now(cls, tz):
            return cls.current

        fromtimestamp = staticmethod(datetime.fromtimestamp)

    monkeypatch.setattr(analysis, "datetime", Clock)
    monkeypatch.setattr(web, "datetime", Clock)
    def sample(appid, weeks, per_week, progress, skip_starts, week_stats):
        rows = []
        for i in range(weeks, 0, -1):
            d = Clock.current - timedelta(weeks=i)
            if d.date().isoformat() not in skip_starts:
                week_stats[d.date().isoformat()] = {
                    "matching": per_week*2, "positive": per_week, "sampled": per_week,
                    "fetched": per_week*2, "eligible": per_week*2, "empty": 0, "edited": 0}
                rows.extend({"text": "good", "recommended": j % 2 == 0,
                             "playtime": 12000 if j % 2 else 0,
                             "created": int(d.timestamp())} for j in range(per_week))
        return rows, []

    original = nlp.score_reviews
    monkeypatch.setattr(analysis.steam, "fetch_reviews", sample)
    monkeypatch.setattr(nlp, "score_reviews", lambda rows, cb: original(
        rows, cb, lambda seq, progress: {t: [0.85, 0.1, 0.05] for t in seq}))
    return Clock


def test_cache_update_and_ledger(isolated):
    assert storage.list_reports() == []
    r = analysis.analyze(1, 16, 20)
    assert r["run"]["new_reviews"] == 320
    assert len(r["ledger"]) == 1
    assert r["ledger"][0]["actual"] is None
    current = analysis.analyze(1, 16, 20)
    assert current["ledger"] == r["ledger"]
    assert current["forecast"] == r["forecast"]
    assert current["bias"] == r["bias"]
    assert current["bias"]["benchmark"]["coverage"] == 0.5
    assert current["bias"]["groups"][0]["comparison"]["same_week_gap"] == 1
    assert current["run"]["cached_weeks"] == 16
    assert current["run"]["new_reviews"] == 0
    isolated.current += timedelta(days=7)
    web._refresh_due()
    new = storage.get_report(1)
    assert new["run"]["new_reviews"] == 20
    assert new["run"]["cached_weeks"] == 15
    assert new["ledger"][0]["actual"] == 0.5
    assert new["ledger"][0]["issued"] == r["ledger"][0]["issued"]
    assert new["ledger"][1]["actual"] is None
    assert new["bias"] == r["bias"]
    web._refresh_due()
    assert new == storage.get_report(1)
    assert analysis.analyze(1, 16, 40)["run"]["new_reviews"] == 640


def test_failed_refresh_preserves_report(isolated, monkeypatch):
    r = analysis.analyze(1, 16, 20)
    isolated.current += timedelta(days=7)
    def fail(*args, **kwargs):
        raise RuntimeError("interrupted")
    monkeypatch.setattr(analysis.steam, "fetch_reviews", fail)
    with pytest.raises(RuntimeError, match="interrupted"):
        analysis.analyze(1, 16, 20)
    assert r == storage.get_report(1)


def test_legacy_upgrade_does_not_replace_issued_forecast(isolated):
    r = analysis.analyze(1, 16, 20)
    r.pop("bias")
    storage.save_report(r)
    with storage.connect() as conn:
        conn.execute("UPDATE samples SET pipeline=?,body='{}' WHERE appid=1", (nlp.PIPELINE,))
    isolated.current += timedelta(hours=10)
    web._refresh_due()
    upgraded = storage.get_report(1)
    assert upgraded["run"]["cached_weeks"] == 0
    assert upgraded["bias"]["benchmark"]["matching"] == 640
    assert upgraded["ledger"] == r["ledger"]
    assert upgraded["forecast"] == r["forecast"]


def test_app(isolated):
    with TestClient(web.app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/status").json()["device"] == "CPU"
        assert client.get("/api/report/23").status_code == 404
        assert client.post("/api/analyze", json={"appid": -4}).status_code == 422
        assert client.post("/api/analyze", headers={"Origin": "https://example.org"},
                           json={"appid": 23}).status_code == 403
        response = client.post("/api/analyze", json={"appid": 23, "weeks": 12})
        assert response.status_code == 202
        for _ in range(200):
            info = client.get("/api/jobs/" + response.json()["job_id"]).json()
            if info["status"] != "running":
                break
            time.sleep(0.01)
        assert info["status"] == "done", info
        assert client.get("/api/report/23").json()["summary"]["n"] == 960


def test_replay_published_pilot():
    pilot = json.loads((ROOT / "examples/pilot.json").read_text(encoding="utf-8"))
    assert sum(w["n"] for r in pilot for w in r["weekly"]) == 3840
    scores = [forecast(r["weekly"]) for r in pilot]
    assert sum(r["evaluated"] for r in scores) == 27
    assert all(r["text_weight"] == 0 for r in scores)
    assert scores[0]["baseline_mae"] == pytest.approx(0.04097222222)
    assert scores[0]["text_mae"] == pytest.approx(0.04007700054)
