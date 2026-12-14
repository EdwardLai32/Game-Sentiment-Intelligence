"""Exercise scratch inference without downloading any language model weights."""
import pytest
from fastapi.testclient import TestClient
from filelock import FileLock

from gsi import nlp, web


def fake_model(texts, progress=None):
    return {text: [.1, .05, .85] if text.startswith("servers")
            else [.85, .1, .05] for text in texts}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GSI_AUTO_REFRESH", "0")
    monkeypatch.setenv("GSI_DATA", str(tmp_path))
    monkeypatch.setattr(nlp, "device", lambda: ("cpu", "CPU"))
    monkeypatch.setattr(nlp, "classify", fake_model)
    with TestClient(web.app) as client:
        yield client


def test_scratch_matches_report_and_does_not_save(client, tmp_path):
    text = "I love this story, but servers disconnect. servers are awful. @person"
    r = client.post("/api/inspect", json={"text": text})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    data = r.json()
    row = {"text": text, "created": 0, "recommended": True}
    scored, = nlp.score_reviews([row], classifier=fake_model)
    for key in ("label", "flagged", "negative", "topics"):
        assert data[key] == scored[key]
    assert data["label"] == "positive" and data["flagged"]
    assert data["topics"] == ["Servers"]
    assert [c["flagged"] for c in data["clauses"]] == [False, True, True]
    assert data["scores"] == {"positive": .85, "neutral": .1, "negative": .05}
    assert data["threshold"] == nlp.THRESHOLD
    assert [f for f in tmp_path.iterdir() if f.name != "analysis.lock"] == []


def test_limit_clauses_and_redact(client):
    text = "story @person. " * 10 + "servers are down."
    result = client.post("/api/inspect", json={"text": text})
    data = result.json()
    assert len(data["clauses"]) == 8
    assert "@person" not in result.text
    assert data["omitted"] == 3
    assert data["topics"] == [] and not data["flagged"]


@pytest.mark.parametrize(("value", "status"), [
    ("", 422), (None, 422), (14, 422), ("a" * 2401, 422),
    ("  \t ", 400), ("[b] [/b]", 400),
])
def test_invalid_review(client, value, status):
    assert client.post("/api/inspect", json={"text": value}).status_code == status


def test_inference_lock_and_recovery(client, tmp_path):
    with FileLock(str(tmp_path / "analysis.lock")):
        r = client.post("/api/inspect", json={"text": "A great game"})
        assert r.status_code == 409
    assert client.post("/api/inspect", json={"text": "a" * 2400}).status_code == 200


def test_local_only_and_no_failure_details(client, monkeypatch):
    def fail(_):
        raise RuntimeError("internal detail")

    req = {"text": "private message"}
    r = client.post("/api/inspect", headers={"origin": "https://example.com"}, json=req)
    assert r.status_code == 403
    monkeypatch.setattr(nlp, "classify", fail)
    response = client.post("/api/inspect", json=req)
    assert response.status_code == 503
    assert "private message" not in response.text and "internal detail" not in response.text
