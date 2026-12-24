"""Every question the pages can ask about an open repository, answered as JSON.

The local server (server.py) and the website (inbrowser.py, where all of this runs inside the browser tab) both go through
`answer`, so a view never needs to know which of the two it is talking to.
"""
from __future__ import annotations

import json
import secrets
import threading
from collections import OrderedDict

from . import ingest
from .lenses import models as model_lens
from .lenses import screens as screen_lens
from .lenses.python_view import to_python
from .lenses.tokens import file_view, tokens
from .passes.change import check
from .passes.glance import glance
from .passes.course import course
from .passes.features import features
from .passes.tutor import tutor
from .passes.focus import focus, focus_brief
from .passes.ask import ask, ask_brief
from .passes.explainback import check_chain, memory, teach, verdict
from .passes.walkit import walk as walk_it
from .passes import graph
from .passes.control import Chart
from .passes.gist import gist
from .passes.context import context
from .passes.walk import made_guide, walk
from .passes.layers import layers
from .passes.journey import journey
from .passes.practice import practice
from .passes.entities import entities
from .passes.explain import Explainer
from .passes.flow import Tracer
from .passes.tour import overview, reading_list, tour
from .project import get_project

ASSETS = "/asset/"                                           # what a picture's address starts with; the website has no server to ask, so it uses its own mark


class Stop(Exception):
    """An answer that is not one: the status says what kind, the text is shown to the reader."""

    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status, self.text = status, text


def answer(pid: str, what: str, q: dict, body: dict | None = None) -> str:
    """`what` is the last part of the address (overview, file, symbol, ...), `q` its parameters, `body` is there for questions that change something."""
    name, _, rest = what.partition("/")
    ask = (READ if body is None else DO).get(name)
    if ask is None:
        raise Stop(404, "There is no such address.")
    p = project(pid)
    return to_json(ask(p, q) if body is None else ask(p, body, rest))


def to_json(x) -> str:
    try:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=str)
    except ValueError:                                       # infinity or NaN somewhere: JSON has no word for them
        return json.dumps(json.loads(json.dumps(x, default=str), parse_constant=lambda c: None), ensure_ascii=False)


def project(pid: str):
    p = get_project(pid)
    if p is None:
        raise Stop(404, "That repository is not open any more. Open it again from the start page.")
    if not p.ready:
        raise Stop(409, p.error or "Still reading this repository.")
    return p


def known(p, path: str) -> str:
    if path not in p.facts:
        raise Stop(404, f"{path} is not a source file CodeLens has read.")
    return path


def symbol(p, sid: str):
    s = p.symbol(sid)
    if s is None:
        raise Stop(404, "There is no such function in this repository.")
    return s


def number(q, name, default=0, low=None, high=None) -> int:
    try:
        n = int(q.get(name, default))
    except (TypeError, ValueError):
        raise Stop(422, f"{name} should be a whole number.") from None
    return max(low, min(high, n)) if low is not None else n


# -------------------------------------------------------------------------- reading

def get_overview(p, q):
    def make():
        roles = graph.roles_of(p)
        return {"overview": overview(p), "tour": tour(p), "reading": reading_list(p),
                "files": [[f, size, roles.get(f, ""), p.facts[f].loc if f in p.facts else 0, ingest.language(f)] for f, size in p.files], "more": p.more}
    return p.once("overview_json", make)


def get_symbol(p, q):
    sid = symbol(p, q.get("sid", "")).id
    out = graph.about_symbol(p, sid)
    out["model"] = any(m["sid"] == sid for m in get_models(p, q))
    out["screen"] = out["kind"] == "component"
    return out


def get_python(p, q):
    """The same code written the way Python would say it, with the lines each part came from."""
    sid, path = q.get("sid", ""), q.get("path", "")
    if sid:
        s = symbol(p, sid)
        d, fn = p.function(sid)
        path = s.path
        rows = to_python(fn, d.file.lang, d.functions.get(s.cls) if s.cls else None) if fn is not None else []
    else:
        d = p.detail(known(p, path))
        rows = to_python(d.file.body, d.file.lang)
    toks = tokens("\n".join(r[0] for r in rows), ".py")
    return {"path": path, "lang": d.file.lang, "lines": [[t, r[1], r[2]] for t, r in zip(toks, rows)]}


def get_trace(p, q):
    r = Tracer(p, not number(q, "back"), number(q, "depth", 3, 1, 5)).run(known(p, q.get("path", "")), number(q, "line"), number(q, "col"))
    if r is None:
        raise Stop(404, "That is not a variable CodeLens can follow.")
    return r


def get_map(p, q):
    at = q.get("at", "")
    if at in p.facts:
        return graph.zoom_file(p, at)
    m = graph.zoom(p, at, bool(number(q, "tests")), bool(number(q, "first")))
    inside = [n for n in m["nodes"] if n["kind"] != "outside"]
    if len(inside) == 1 and inside[0]["kind"] == "file":       # all the code is one file: one box says nothing, its functions do
        f = graph.zoom_file(p, inside[0]["id"])
        if f["nodes"]:
            return f
    return m


# --------------------------------------------------------------------------- lenses

def get_routes(p, q):
    def make():
        w = p.web

        def sym(sid):
            s = p.symbol(sid)
            return graph.short(p, s) if s is not None else None
        rows = []
        for i, r in enumerate(w.routes):
            s = p.symbol(r.handler)
            d, fn = p.function(r.handler) if s is not None else (None, None)
            try:
                say = Explainer(p, d).function(s, fn) if fn is not None else ""
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                say = ""
            rows.append({"id": i, "method": r.method, "path": r.path, "file": r.file, "span": r.span, "framework": r.framework, "middle": [str(m) for m in r.middle or []], "handler": sym(r.handler), "say": say,
                         "callers": [{**(sym(c["sid"]) or {}), "use": {"path": c["path"], "span": c["span"]}, "url": c["url"], "conf": c["conf"]} for c in r.callers]})
        return {"routes": rows, "loose": [{"method": c["method"], "url": c["url"], "path": c["path"], "span": c["span"], "from": sym(c["sid"])} for c in w.calls if c["route"] is None][:300]}
    return p.once("routes_json", make)


def get_models(p, q):
    return p.once("models", lambda: model_lens.list_models(p))


def build_model(p, body, rest):
    symbol(p, str(body.get("sid")))
    hyper = {str(k): v for k, v in (body.get("hyper") or {}).items() if isinstance(v, (str, int, float, bool)) or v is None}
    inputs = {str(k): str(v)[:100] for k, v in (body.get("inputs") or {}).items()}
    return model_lens.build(p, body["sid"], hyper, inputs)


sessions: OrderedDict[str, tuple] = OrderedDict()             # key -> (session, lock, project id)


def keep(s, pid, key=None) -> str:
    key = key or secrets.token_hex(6)
    sessions[key] = (s, threading.Lock(), pid)
    sessions.move_to_end(key)
    while len(sessions) > 4:
        sessions.popitem(last=False)
    return key


def get_screens(p, q):
    parts = [graph.short(p, s) for s in p.linker.symbols.values() if s.kind == "component" and not s.parent and graph.roles_of(p).get(s.path) not in ("test", "config")]
    return {"pages": screen_lens.pages(p), "parts": sorted(parts, key=lambda s: s["name"].lower())[:600]}


def screen(p, body, key):
    return drive_screen(p, body, key) if key else open_screen(p, body)


def open_screen(p, body):
    """Open a page (by its number) or one component on its own (by its id)."""
    if body.get("sid"):
        s = symbol(p, str(body["sid"]))
        page = {"id": -1, "kind": "part", "path": "/", "file": s.path, "span": s.name_span, "sid": s.id, "name": s.name, "layouts": [], "entry": None, "app": screen_lens.app_dir(p, s.path)}
    else:
        all_pages = screen_lens.pages(p)
        i = body.get("page")
        if not isinstance(i, int) or not 0 <= i < len(all_pages):
            raise Stop(404, "There is no such page.")
        page = all_pages[i]
    s = screen_lens.Session(p, page, f"{ASSETS}{p.id}/")
    key = keep(s, p.id)
    with sessions[key][1]:
        return {"session": key, "page": page, **s.open()}


def drive_screen(p, body, key):
    hit = sessions.get(key)
    if hit is None or hit[2] != p.id:
        raise Stop(410, "This page was closed to save memory. Open it again.")
    sessions.move_to_end(key)
    s, lock, _ = hit
    do = body.get("do")
    with lock:
        if do == "event":
            return s.event(body.get("i"), body.get("kind", "click"), body.get("data"))
        if do == "visit":
            return s.visit(str(body.get("url") or "/")[:500])
        if do == "time":
            return s.pass_time()
        if do == "poke":
            return s.poke(body.get("comp"), body.get("at"), body.get("value"))
        if do == "flip":
            if str(body.get("key")).count(":") < 2:
                raise Stop(400, "That is not a choice on this page.")
            r = s.flip(str(body.get("key")), bool(body.get("value")))
            if r is not None:
                return r
        if do in ("flip", "restart"):
            new = s.restart()
            if do == "restart":
                new.flips = {}
                new.url = new.first_url
            keep(new, p.id, key)
            return new.open()
    raise Stop(400, "Unknown action.")


def picture(p, path: str) -> bool:
    """May this file be shown as a picture or used as a font in a preview?"""
    return path in p.names() and bool(screen_lens.PICTURE.search(path))


READ = {
    "overview": get_overview,
    "glance": lambda p, q: glance(p),
    "course": lambda p, q: course(p),
    "features": lambda p, q: features(p),
    "tutor": lambda p, q: tutor(p),
    "focus": lambda p, q: focus(p, str(q.get("q") or "")),
    "focus_brief": lambda p, q: {"markdown": focus_brief(p, str(q.get("q") or ""))},
    "ask": lambda p, q: ask(p, str(q.get("q") or "")),
    "memory": lambda p, q: memory(),
    "ask_brief": lambda p, q: {"markdown": ask_brief(p, str(q.get("q") or ""))},
    "file": lambda p, q: file_view(p, q.get("path", "")),
    "symbol": get_symbol,
    "calls": lambda p, q: graph.neighbours(p, symbol(p, q.get("sid", "")).id, number(q, "up", 2, 0, 4), number(q, "down", 2, 0, 4)),
    "flow": lambda p, q: p.flow(symbol(p, q.get("sid", "")).id).to_json(),
    "chart": lambda p, q: Chart(p, symbol(p, q.get("sid", "")).id).to_json(),
    "gist": lambda p, q: gist(p, symbol(p, q.get("sid", "")).id),
    "context": lambda p, q: context(p, symbol(p, q.get("sid", "")).id),
    "walk": lambda p, q: walk(p, q.get("from") or None, q.get("guide") != "later"),
    "guide": lambda p, q: made_guide(p),
    "layers": lambda p, q: layers(p),
    "journey": lambda p, q: journey(p, q.get("from") or None),
    "practice": lambda p, q: practice(p, number(q, "seed"), [x for x in str(q.get("again") or "").split(",") if x][:10],
                                      [x.strip("/") for x in str(q.get("scope") or "").split(",") if x.strip("/")][:12], 6 if q.get("scope") else 10),
    "python": get_python,
    "trace": get_trace,
    "map": get_map,
    "search": lambda p, q: graph.search(p, q.get("q", "")[:200]),
    "grep": lambda p, q: graph.grep(p, q.get("q", "")[:200]),
    "routes": get_routes,
    "entities": lambda p, q: entities(p),
    "models": get_models,
    "screens": get_screens,
}
def walk_one(p, body, rest):
    """Walk it: one function followed by CodeLens's own interpreter, with the example inputs typed and the guesses flipped."""
    sid = str(body.get("sid") or "")
    symbol(p, sid)
    raw_in, raw_flips = body.get("inputs") or {}, body.get("flips") or {}
    if not isinstance(raw_in, dict) or not isinstance(raw_flips, dict):
        raise Stop(422, "inputs and flips must be objects.")
    inputs = {str(k): str(v)[:4000] for k, v in raw_in.items()}
    flips = {str(k): bool(v) for k, v in raw_flips.items()}
    return walk_it(p, sid, inputs, flips)


DO = {"model": build_model, "screen": screen, "change": check, "walk": walk_one,
      "explain": lambda p, b, rest: check_chain(p, b), "verdict": lambda p, b, rest: verdict(b), "teach": lambda p, b, rest: teach(b)}
