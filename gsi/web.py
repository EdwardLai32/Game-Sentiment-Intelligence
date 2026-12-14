"""Local dashboard, serial GPU jobs, and catch-up for saved games."""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import webbrowser
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from uuid import uuid4

import uvicorn
from filelock import FileLock, Timeout
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ROOT, __version__, nlp, steam, storage, diagnostics
from .analysis import analyze, monday

STATIC = ROOT / "static"
LOG = logging.getLogger("uvicorn.error")
PORT = int(os.getenv("GSI_PORT", "8765"))
JOBS = {}
LOCK = threading.Lock()


class Settings(BaseModel):
    appid: int = Field(strict=True, gt=0, le=4294967295)
    weeks: int = Field(default=16, strict=True, ge=4, le=52)
    per_week: int = Field(default=80, strict=True, ge=20, le=200)


class Review(BaseModel):
    text: str = Field(min_length=1, max_length=2400, strict=True)


def _run_job(key, spec):
    def update(message, status="running"):
        with LOCK:
            JOBS[key].update(status=status, message=message)

    try:
        analyze(**spec.model_dump(), progress=update)
        update("Analysis complete", "done")
    except Exception as exc:
        LOG.exception("Analysis failed for game %d", spec.appid)
        update(str(exc) if isinstance(exc, (RuntimeError, ValueError)) else
               "Analysis failed. Check the local server log and retry.", "error")


def _refresh_due():
    today = monday(datetime.now(timezone.utc)).isoformat()
    for item in reversed(storage.list_reports()):
        r = storage.get_report(item["appid"])
        if not r or (r.get("forecast", {}).get("target_start", "") == today
                     and r.get("bias", {}).get("schema") == diagnostics.SCHEMA):
            continue
        try:
            analyze(r["appid"], r["weeks_requested"], r["per_week"])
        except Exception:
            LOG.exception("Weekly refresh failed for %s. Will retry later.", item["appid"])


async def _refresh_loop():
    while True:
        try:
            await asyncio.to_thread(_refresh_due)
        except Exception:
            LOG.exception("Could not refresh saved games.")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_app):
    task = None
    if os.getenv("GSI_AUTO_REFRESH", "1") == "1":
        task = asyncio.create_task(_refresh_loop())
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Game Sentiment Intelligence", lifespan=lifespan, version=__version__)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.headers['host']}":
            return JSONResponse({"detail": "Use the local dashboard."}, status_code=403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Expected JSON."}, status_code=415)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    return {"model": nlp.MODEL, "device": nlp.device()[1], "available": True,
            "auto_refresh": os.getenv("GSI_AUTO_REFRESH", "1") == "1"}


@app.get("/api/search")
def search(q: str = Query(max_length=512)):
    try:
        return steam.search(q)
    except (ValueError, steam.SteamError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports")
def reports():
    return storage.list_reports()


@app.post("/api/inspect")
def inspect_review(review: Review):
    """One local prediction. Share the GPU lock with scheduled and manual analyses."""
    base = storage.data_dir()
    base.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(base / "analysis.lock"), timeout=0):
            return nlp.explain(review.text)
    except Timeout as exc:
        raise HTTPException(409, "The model is busy. Retry after the current analysis finishes.") from exc
    except ValueError as exc:
        raise HTTPException(400, "Enter a review with readable text.") from exc
    except Exception as exc:
        raise HTTPException(503, "Scoring failed. Check the local model and device, then retry.") from exc


@app.get("/api/report/{appid}")
def report(appid: int):
    r = storage.get_report(appid)
    if not r:
        raise HTTPException(status_code=404, detail="No saved analysis for this game.")
    return r


@app.post("/api/analyze", status_code=202)
def submit(spec: Settings):
    with LOCK:
        if any(j["status"] == "running" for j in JOBS.values()):
            raise HTTPException(status_code=409, detail="An analysis is in progress. Please try again shortly.")
        if len(JOBS) >= 100:
            JOBS.pop(next(iter(JOBS)))
        key = uuid4().hex
        JOBS[key] = {"status": "running", "message": "Starting analysis", "appid": spec.appid}
    threading.Thread(target=_run_job, args=(key, spec), daemon=True).start()
    return {"job_id": key}


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    with LOCK:
        if job_id not in JOBS:
            raise HTTPException(status_code=404, detail="Job not found. Check saved reports.")
        return JOBS[job_id].copy()


def main():
    # The local stop launcher only affects this copy. No remote shutdown endpoint.
    signal = storage.data_dir() / "stop.request"
    signal.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(
        app, host=os.getenv("GSI_HOST", "127.0.0.1"), port=PORT, access_log=False))

    def watch():
        while not server.should_exit:
            if signal.exists():
                signal.unlink(missing_ok=True)
                server.should_exit = True
                return
            threading.Event().wait(1)

    threading.Thread(target=watch, daemon=True).start()
    if os.getenv("GSI_NO_BROWSER") != "1":
        threading.Timer(1.3, webbrowser.open, args=[f"http://127.0.0.1:{PORT}/"]).start()
    server.run()


if __name__ == "__main__":
    main()
