"""CodeLens on your own computer: the pages, and their questions answered as JSON. It listens on this computer only."""
from __future__ import annotations

import json
import mimetypes
import re
import secrets
import threading
import time
from collections import OrderedDict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import api, ingest
from .project import open_project, open_projects

HERE = Path(__file__).resolve().parent.parent
RECENT = ingest.HOME / "recent.json"

app = FastAPI(title="CodeLens", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=4)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def guard(request: Request, call_next):
    """Other websites must not be able to drive this server from the same browser."""
    if request.method not in ("GET", "HEAD") and not request.headers.get("content-type", "").startswith("application/json"):
        return Response("JSON only", 415)                    # a JSON body from another site needs a preflight, which we never answer
    r = await call_next(request)
    here, path = f"{request.url.scheme}://{request.url.netloc}", request.url.path
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if path == "/web/frame.html":                            # the preview: repository markup, our one script, no network
        r.headers["Content-Security-Policy"] = f"default-src 'none'; script-src {here}/web/frame.js; style-src 'unsafe-inline'; img-src {here} data:; font-src {here} data:; media-src {here}; form-action 'none'; base-uri 'none'; frame-ancestors {here}"
    elif path.startswith("/asset/"):
        r.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    else:
        r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    if not path.startswith("/asset/"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.exception_handler(api.Stop)
async def stopped(_, e: api.Stop):
    return J({"detail": e.text}, e.status)


def J(x, status=200) -> Response:
    return Response((x if isinstance(x, str) else api.to_json(x)).encode("utf-8", "replace"), status, media_type="application/json")


# ------------------------------------------------------------------------ opening

jobs: OrderedDict[str, dict] = OrderedDict()


def recent() -> list:
    try:
        return json.loads(RECENT.read_text("utf-8"))[:12]
    except (OSError, ValueError):
        return []


def remember(p):
    rows = [r for r in recent() if r["source"] != p.source]
    try:
        RECENT.parent.mkdir(parents=True, exist_ok=True)
        RECENT.write_text(json.dumps([{"source": p.source, "name": p.name, "when": int(time.time()), "lines": sum(p.languages().values()), "files": len(p.facts)}, *rows][:12], indent=1), "utf-8")
    except OSError:
        pass


@app.get("/api/home")
def home():
    return J({"recent": recent(), "open": [{"id": p.id, "name": p.name, "source": p.source} for p in open_projects() if p.ready]})


@app.post("/api/forget")
def forget(body: dict):
    try:
        RECENT.write_text(json.dumps([r for r in recent() if r["source"] != body.get("source")], indent=1), "utf-8")
    except OSError:
        pass
    return J({"recent": recent()})


@app.post("/api/open")
def open_repo(body: dict):
    source, key = str(body.get("source") or "")[:1000], secrets.token_hex(6)
    job = jobs[key] = {"project": None, "error": "", "cloning": not Path(source.strip().strip('"')).expanduser().is_dir()}
    while len(jobs) > 20:
        jobs.popitem(last=False)

    def work():
        try:
            p = open_project(source, bool(body.get("refresh")), background=False)
            job["project"] = p
            remember(p)
        except ingest.IngestError as e:
            job["error"] = str(e)
        except Exception as e:
            import traceback
            traceback.print_exc()
            job["error"] = f"CodeLens hit a problem reading this: {type(e).__name__}: {e}"
    job["before"] = {p.id for p in open_projects()}
    threading.Thread(target=work, daemon=True).start()
    return J({"job": key})


@app.get("/api/job/{key}")
def job_state(key: str):
    job = jobs.get(key)
    if job is None:
        raise HTTPException(404, "No such job.")
    p = job["project"] or next((x for x in open_projects() if x.id not in job["before"]), None)
    if job["error"]:
        return J({"error": job["error"]})
    if job["project"] is not None:
        return J({"ready": True, "id": job["project"].id})
    if p is None:
        return J({"stage": "Downloading from GitHub" if job["cloning"] else "Looking at the folder", "done": 0, "total": 0})
    return J({"stage": p.stage, "done": p.done, "total": p.total, "name": p.name})


# -------------------------------------------------------------- an open repository

@app.get("/api/p/{pid}/{what:path}")
def read(pid: str, what: str, request: Request):
    return J(api.answer(pid, what, dict(request.query_params)))


@app.post("/api/p/{pid}/{what:path}")
def do(pid: str, what: str, body: dict):
    return J(api.answer(pid, what, {}, body))


@app.get("/asset/{pid}/{path:path}")
def asset(pid: str, path: str):
    """Pictures and fonts of the repository, for previews."""
    p = api.project(pid)
    if not api.picture(p, path):
        raise HTTPException(404)
    h = {"Access-Control-Allow-Origin": "null"} if re.search(r"\.(woff2?|ttf|otf)$", path, re.I) else {}
    return FileResponse(p.root / path, media_type=mimetypes.guess_type(path)[0] or "application/octet-stream", headers=h)


@app.get("/")
def index():
    """The same page the website has, told that there is a server to ask."""
    return Response((HERE / "index.html").read_text("utf-8").replace("<html ", '<html data-server="1" ', 1), media_type="text/html")


app.mount("/web", StaticFiles(directory=HERE / "web"), name="web")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")


def calm():
    """Reading a big repository should never make the rest of the laptop stutter."""
    import sys
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)          # below normal


def serve(port: int = 8321):
    import sys

    import anyio.to_thread
    import uvicorn
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 6000))
    threading.stack_size(64 * 1024 * 1024)                   # deeply nested code needs a deep stack; only touched pages cost memory
    calm()

    @app.on_event("startup")
    async def few_threads():
        anyio.to_thread.current_default_thread_limiter().total_tokens = 6
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False, timeout_keep_alive=600)
