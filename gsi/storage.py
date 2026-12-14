"""Small transactional local store. Raw Steam profiles are never saved."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from contextlib import closing
from pathlib import Path

from . import ROOT, diagnostics
from .nlp import PIPELINE

# Enriched samples need a fresh read from Valve. Keep the original forecast ledger.
CACHE_KEY = PIPELINE + ":" + diagnostics.SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    pipeline TEXT, appid INTEGER, cap INTEGER, start TEXT, body TEXT NOT NULL,
    PRIMARY KEY (pipeline,appid,cap,start)
);
CREATE TABLE IF NOT EXISTS reports (
    appid INTEGER PRIMARY KEY, name TEXT, analyzed_at TEXT, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    pipeline TEXT, appid INTEGER, cap INTEGER, weeks INTEGER, target TEXT,
    issued TEXT, estimate REAL, actual REAL, baseline REAL, text REAL,
    PRIMARY KEY(pipeline,appid,cap,weeks,target)
);
"""


def data_dir():
    return Path(os.getenv("GSI_DATA", ROOT / "data")).expanduser().resolve()


@contextmanager
def connect():
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(folder / "game-sentiment.sqlite3", timeout=15)
    try:
        con.executescript(SCHEMA)
        with con:
            yield con
    finally:
        con.close()


def list_reports():
    path = data_dir() / "game-sentiment.sqlite3"
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        return [{"appid": a, "name": n, "analyzed_at": t} for a, n, t in
                db.execute("SELECT appid,name,analyzed_at FROM reports ORDER BY analyzed_at DESC")]


def get_report(appid: int):
    path = data_dir() / "game-sentiment.sqlite3"
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        found = db.execute("SELECT body FROM reports WHERE appid=?", (appid,)).fetchone()
        return json.loads(found[0]) if found else None


def _save(db, report):
    db.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?,?)",
               (report["appid"], report["name"], report["analyzed_at"],
                json.dumps(report, allow_nan=False)))


def save_report(report: dict):
    with connect() as db:
        _save(db, report)


def samples(appid, cap, first, last):
    with connect() as db:
        rows = db.execute("""SELECT start,body FROM samples WHERE pipeline=? AND appid=?
                     AND cap=? AND start BETWEEN ? AND ?""", (CACHE_KEY, appid, cap, first, last))
        return {start: json.loads(body) for start, body in rows}


def commit(report, fresh):
    """Keep the first issued forecast for each setting, even if an analysis is rerun."""
    appid, cap, size = report["appid"], report["per_week"], report["weeks_requested"]
    key = (PIPELINE, appid, cap)
    f = report["forecast"]
    with connect() as db:
        for day, aggregate in fresh.items():
            db.execute("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?)",
                       (CACHE_KEY, appid, cap, day, json.dumps(aggregate, allow_nan=False)))
        for week in report["weekly"]:
            if week["n"] >= 10:
                db.execute("""UPDATE predictions SET actual=? WHERE pipeline=? AND appid=?
                      AND cap=? AND target=? AND actual IS NULL""",
                           (week["rate"], *key, week["start"]))
        if f["prediction"] is not None:
            db.execute("""INSERT OR IGNORE INTO predictions
                          (pipeline,appid,cap,weeks,target,issued,estimate,baseline,text)
                          VALUES (?,?,?,?,?,?,?,?,?)""",
                       (*key, size, f["target_start"], report["analyzed_at"],
                        f["prediction"], f.get("baseline"), f.get("text")))
        records = db.execute("""SELECT target,issued,estimate,baseline,text,actual
                              FROM predictions WHERE pipeline=? AND appid=? AND cap=?
                              AND weeks=? ORDER BY target""", (*key, size))
        fields = ("target_start", "issued", "prediction", "baseline", "text", "actual")
        report["ledger"] = [dict(zip(fields, r)) for r in records]
        _save(db, report)
