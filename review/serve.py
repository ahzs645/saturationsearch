"""Single-process private review service. Serve behind TLS or use a local SSH tunnel."""

import argparse
import hmac
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

import prepare
import providers
import runner
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Append(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0)
    events: list[dict[str, str]] = Field(min_length=1, max_length=10000)

    @field_validator("events")
    @classmethod
    def valid(cls, values):
        for event in values:
            decision = event.get("decision")
            if decision not in ("exclude", "include", "full text", "reopen"):
                raise ValueError("Invalid decision")
            if not all(event.get(k, "").strip() for k in ["reviewer", "date", "stage"]):
                raise ValueError("Reviewer, date and stage required")
            if decision == "exclude" and not event.get("reason", "").strip():
                raise ValueError("Reason required")
            if not list(providers.identifiers(event)):
                if (
                    len(prepare.fold(event.get("title", ""))) < 24
                    or not event.get("authors", "").strip()
                    or not re.fullmatch(r"\d{4}", event.get("year", ""))
                ):
                    raise ValueError(
                        "Stable identifier or complete bibliography required"
                    )
        return values


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    end: date
    sources: list[str] = Field(min_length=1, max_length=4)


def validate_run(folder, expected=None):
    """Reject damaged snapshots before switching the active queue. Zero hits is valid."""
    if not (folder / "complete").is_file() or not (folder / "snapshot.json").is_file():
        raise ValueError("A completed batch and snapshot are required.")
    data = json.loads((folder / "snapshot.json").read_text())
    if not isinstance(data, dict) or not all(
        isinstance(data.get(k), list) for k in ("rows", "known", "portal", "vocabulary")
    ):
        raise ValueError("Missing batch data")
    summary = data.get("summary")
    if (
        not isinstance(summary, dict)
        or not summary.get("start")
        or summary.get("incomplete")
    ):
        raise ValueError("Missing or incomplete search summary")
    count = len(data["rows"])
    if summary.get("total", count) != count or (
        expected is not None and expected != count
    ):
        raise ValueError("Batch size differs from the completed search.")
    if any(
        not isinstance(row, dict)
        or not (row.get("title") or list(providers.identifiers(row)))
        for row in data["rows"]
    ):
        raise ValueError("Unreadable search record")


def create_app(state, password, initial=None, search=runner.run):
    if not password or len(password) < 16 or not password.isascii():
        raise ValueError(
            "Set NECHAKO_REVIEW_PASSWORD to a strong ASCII password of at least 16 characters"
        )
    state = Path(state).resolve()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = state / "review.sqlite3"
    pointer = state / "active.txt"
    if initial is not None:
        initial = Path(initial).resolve()
        if not pointer.exists():
            validate_run(initial)
    with closing(sqlite3.connect(db)) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS decisions(
            version INTEGER PRIMARY KEY AUTOINCREMENT, recorded_at TEXT NOT NULL, payload TEXT NOT NULL)""")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    basic = HTTPBasic(auto_error=False)
    lock = threading.Lock()
    job = {"status": "idle", "message": ""}

    def current():
        if pointer.exists():
            return Path(pointer.read_text().strip())
        return initial

    @app.middleware("http")
    async def protect(req: Request, call_next):
        try:
            auth = await basic(req)
        except HTTPException:
            auth = None
        if (
            not auth
            or auth.username != "review"
            or not hmac.compare_digest(auth.password, password)
        ):
            return HTMLResponse(
                "Sign in to review.",
                401,
                headers={"WWW-Authenticate": 'Basic realm="Nechako review"'},
            )
        if req.method not in ("GET", "HEAD"):
            if (
                req.headers.get("x-nechako-review") != "1"
                or req.headers.get("content-type", "").split(";")[0]
                != "application/json"
                or req.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            ):
                return HTMLResponse("Same-origin review request required", 403)
            if int(req.headers.get("content-length", "0")) > 20_000_000:
                return HTMLResponse("Split the file into smaller imports", 413)
        response = await call_next(req)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            }
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def index():
        path = current()
        data = (
            json.loads((path / "snapshot.json").read_text())
            if path
            else prepare.empty_data()
        )
        with closing(sqlite3.connect(db)) as con:
            history = con.execute(
                "SELECT version,payload FROM decisions ORDER BY version"
            ).fetchall()
        data["server"] = {
            "version": history[-1][0] if history else 0,
            "events": [json.loads(v) for _, v in history],
            "sources": runner.configured(),
            "today": datetime.now(timezone.utc).date().isoformat(),
            "snapshot": path.name if path else "",
        }
        return prepare.render(data, server=True)

    @app.post("/api/decisions")
    def save(batch: Append):
        with closing(sqlite3.connect(db, timeout=10)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            version = con.execute(
                "SELECT COALESCE(MAX(version),0) FROM decisions"
            ).fetchone()[0]
            if version != batch.version:
                raise HTTPException(
                    409,
                    "Another session saved decisions. Reload before merging histories.",
                )
            now = datetime.now(timezone.utc).isoformat()
            con.executemany(
                "INSERT INTO decisions(recorded_at,payload) VALUES(?,?)",
                [(now, json.dumps(item)) for item in batch.events],
            )
        return {"version": version + len(batch.events)}

    def refresh(req):
        target = state / "runs" / uuid.uuid4().hex
        try:
            previous = current()
            reference = previous / "reference.json" if previous else None
            report = search(target, req.start, req.end, req.sources, reference)
            if report["incomplete"]:
                raise RuntimeError("Search incomplete")
            validate_run(target, report.get("retained"))
            tmp = state / "next.txt"
            tmp.write_text(str(target))
            tmp.replace(pointer)
            outcome = {
                "status": "ready",
                "message": "Search complete. Reload to review the new run.",
            }
        except Exception:
            failures = []
            if (target / "run.json").is_file():
                try:
                    log = json.loads((target / "run.json").read_text())
                    failures = [
                        s
                        for s, v in log["sources"].items()
                        if v["status"] == "incomplete"
                    ]
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    pass
            label = ", ".join(failures) if failures else "Search"
            outcome = {
                "status": "failed",
                "message": label
                + " incomplete. The previous queue is unchanged. Check the server run log.",
            }
        with lock:
            job.update(outcome, run=target.name)

    @app.get("/api/status")
    def status():
        with lock:
            return dict(job)

    @app.post("/api/run", status_code=202)
    def start(req: RunRequest):
        if (
            req.start > req.end
            or req.end > datetime.now(timezone.utc).date()
            or req.start.year < 1900
            or not set(req.sources) <= set(runner.configured())
            or len(set(req.sources)) != len(req.sources)
        ):
            raise HTTPException(422, "Invalid date range or unavailable source")
        with lock:
            if job["status"] == "running":
                raise HTTPException(409, "Search already running")
            job.update(
                status="running",
                message="Searching. The last complete queue remains available.",
            )
            threading.Thread(target=refresh, args=(req,), daemon=True).start()
        return {"started": True}

    return app


if __name__ == "__main__":
    os.umask(0o077)
    providers.load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--state", type=Path, default=prepare.ROOT / "results" / "server"
    )
    parser.add_argument(
        "--run",
        type=Path,
        help="Initial completed runner directory. A later active server run takes precedence.",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    app = create_app(args.state, os.getenv("NECHAKO_REVIEW_PASSWORD"), args.run)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
