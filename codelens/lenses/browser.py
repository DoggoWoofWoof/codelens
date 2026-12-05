"""The JavaScript world around the repository's code: Math, Date, fetch, localStorage, the DOM...

`Browser` gives the interpreter those names. Nothing here talks to the outside: a request returns a labelled unknown,
localStorage is a dict, and a timer waits until the person lets time pass.
"""
from __future__ import annotations

import datetime
import json
import re

from ..evaluator import MISSING, Cls, Env, Ext, Fn, Interp, Native, Obj, Sym, js_math
from .dom import N, matches, parse_html, select

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CONST = {"window.innerWidth": 1280, "window.innerHeight": 800, "innerWidth": 1280, "innerHeight": 800, "window.scrollY": 0, "window.scrollX": 0, "window.devicePixelRatio": 1, "navigator.onLine": True, "navigator.language": "en-US", "navigator.userAgent": "CodeLens",
         "Math.PI": 3.141592653589793, "Math.E": 2.718281828459045, "Infinity": 1e308, "NaN": None, "process.env.NODE_ENV": "development", "import.meta.env.DEV": True, "import.meta.env.PROD": False, "import.meta.env.MODE": "development", "screen.width": 1280, "screen.height": 800,
         "Number.MAX_SAFE_INTEGER": 2 ** 53 - 1, "Number.MAX_VALUE": 1e308, "Number.MIN_SAFE_INTEGER": 1 - 2 ** 53, "Number.EPSILON": 2.2e-16}
VERBS = {"get", "post", "put", "patch", "delete", "request", "head"}
CLIENT = re.compile(r"^(axios|ky|got|superagent|\$|jQuery)\b")


def resource(url: str) -> str:
    """A good name for what a request gives back: /api/v1/users/{id}?x=1 -> user"""
    parts = [p for p in re.split(r"[?#]", url)[0].split("/") if p and p != "api" and not re.fullmatch(r"v\d+|https?:|localhost(:\d+)?|[\w-]+(\.[\w-]+)+(:\d+)?", p)]
    fixed = [p for p in parts if not re.search(r"[{}$:]", p) and not p.isdigit()]
    if not fixed:
        return "response"
    words = re.split(r"[-_.]", fixed[-1])
    name = words[0] + "".join(w[:1].upper() + w[1:] for w in words[1:])
    if parts[-1] != fixed[-1] and name.endswith("s") and not name.endswith("ss"):
        name = name[:-3] + "y" if name.endswith("ies") else name[:-1]
    return re.sub(r"\W", "", name) or "response"


def js_regex(text):
    """/pattern/flags -> compiled, but only patterns that cannot run away: the repository is not trusted."""
    m = re.fullmatch(r"/(.*)/([a-z]*)", text, re.S)
    if not m or len(m[1]) > 120 or re.search(r"\)[*+{]", m[1]):
        return None, False
    try:
        return re.compile(re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", m[1]).replace("[^]", r"[\s\S]"), (re.I if "i" in m[2] else 0) | (re.M if "m" in m[2] else 0) | (re.S if "s" in m[2] else 0)), "g" in m[2]
    except re.error:
        return None, False


class Browser(Interp):
    """Interp + what a browser provides. Subclasses say what rendering means."""

    def __init__(self, project):
        super().__init__(project)
        self.mode = ""                         # render | effect | event
        self.log: list = []                    # what just happened, in order
        self.store: dict = {}                  # localStorage
        self.timers: list = []
        self.root = N("root")
        self.html, self.body = N("html"), N("body")
        self.url = "/"
        self.title = ""
        self.listeners: dict = {}              # on window / document
        self.counter = 0

    # ------------------------------------------------------------- remembering

    def note(self, kind, text, node=None, env=None, **more):
        if len(self.log) < 200:
            path = env.path if env is not None else ""
            self.log.append({"kind": kind, "text": text, "path": path, "span": node.span if node is not None else None, **more})

    def request(self, method, url, node, env):
        u = self.text(url) if not isinstance(url, (Obj, dict)) else self.text(url.fields.get("href", "") if isinstance(url, Obj) else url.get("url", ""))
        calls = [c for c in self.p.web.calls if c["path"] == env.path and c["span"][0] == node.span[0]]
        self.note("request", f"{method} {u[:120]}", node, env, route=calls[0]["route"] if calls else None)
        return Sym(resource(u), "resp")

    def navigate(self, url, node, env, replace=False):
        url = self.text(url)
        self.note("goto", url, node, env)
        self.go(url)

    def go(self, url):
        self.url = url

    def run_fn(self, fn, args, env, node=None):
        return self.call(fn, args, {}, node, env) if fn is not None else None

    # --------------------------------------------------------------- constants

    def get_ext(self, name):
        for p in ("window.", "globalThis.", "self."):
            if name.startswith(p) and name not in CONST:
                name = name[len(p):]
        if name in CONST:
            return CONST[name]
        if name.startswith(("process.env.", "import.meta.env.")):
            return Sym(name.split(".")[-1], "prop")
        if name.startswith(("location.", "document.location.")):
            k = name.split(".")[-1]
            path, _, q = self.url.partition("?")
            v = {"pathname": path, "search": "?" + q if q else "", "href": "http://localhost" + self.url, "origin": "http://localhost", "hash": "", "host": "localhost", "hostname": "localhost", "protocol": "http:"}.get(k)
            if v is not None:
                return v
        if name in ("document.body", "document.documentElement", "document.head"):
            return self.body if name.endswith("body") else self.html
        if name == "document.title":
            return self.title
        if name == "document.activeElement":
            return None
        return Ext(name)

    def setattr(self, o, name, v):
        if isinstance(o, N):
            return self.dom_set(o, name, v)
        if isinstance(o, Obj) and o.tag == "style":
            n = o.fields["*node"]
            n.style[name] = self.plain(v)
            return
        if isinstance(o, Obj) and o.tag == "dataset":
            o.fields["*node"].attrs["data-" + re.sub(r"([A-Z])", lambda m: "-" + m[1].lower(), name)] = self.text(v)
            return
        if isinstance(o, Ext):
            if o.name == "location" and name == "href":
                return self.go(self.text(v))
            if o.name == "document" and name == "title":
                self.title = self.text(v)
            if name.startswith("on") and o.name in ("window", "document") and isinstance(v, Fn):
                self.listeners.setdefault(name[2:], []).append(v)
            return
        super().setattr(o, name, v)

    def plain(self, v):
        return v if isinstance(v, (str, int, float, bool)) or v is None else self.text(v)

    # ------------------------------------------------------------- global calls

    def builtin(self, name, args, kw, node, env):
        if not self.is_js(env.path):
            return super().builtin(name, args, kw, node, env)
        a = args[0] if args else None
        if name == "Date":
            return self.date(args) if getattr(node, "is_new", False) else self.date_text(self.date(args), "toString", [])
        if name in ("Map", "Set", "WeakMap", "WeakSet"):
            if name.endswith("Set"):
                return Obj("", {"*items": self.unique(self.items(a) if a is not None else [])}, "set")
            m = {}
            for x in self.items(a) if a is not None else []:
                if isinstance(x, (list, tuple)) and len(x) == 2:
                    m[self.hashable(x[0])] = (x[0], x[1])
            return Obj("", {"*map": m}, "map")
        r = super().builtin(name, args, kw, node, env)
        return r

    def unique(self, xs):
        out = []
        for x in xs:
            if not any(self.same(x, y) for y in out):
                out.append(x)
        return out

    def hashable(self, k):
        return k if isinstance(k, (str, int, float, bool)) or k is None else "id:" + str(id(k)) if not isinstance(k, Sym) else "sym:" + k.label

    @staticmethod
    def same(a, b):
        if isinstance(a, Sym) and isinstance(b, Sym):
            return a.label == b.label and a.data == b.data
        if isinstance(a, (list, dict, tuple, Obj, Fn, N, Native)) or isinstance(b, (list, dict, tuple, Obj, Fn, N, Native)):
            return a is b
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            return a == b
        return type(a) is type(b) and a == b

    def items(self, v, keys=False):
        if isinstance(v, Obj):
            if v.tag == "map":
                return [[k, x] for k, x in v.fields["*map"].values()]
            if v.tag == "params":
                return [[k, x] for k, x in v.fields["*q"]]
        if isinstance(v, N):
            return v.kids
        return super().items(v, keys)

    def global_call(self, name, args, kw, node, env):
        """Anything that is not imported: fetch(), Math.max(), document.querySelector()"""
        a = args[0] if args else None
        b = args[1] if len(args) > 1 else None
        head, _, leaf = name.partition(".")
        if head == "Math":
            return js_math(leaf, args)
        if head == "console":
            if self.mode == "event" and leaf in ("log", "info", "warn", "error"):
                self.note("log", " ".join(self.show(x) for x in args)[:200], node, env)
            return None
        if head == "JSON":
            if leaf == "stringify":
                return self.to_json(a) if not isinstance(a, Sym) else a
            if isinstance(a, str) and leaf == "parse":
                try:
                    return json.loads(a) if len(a) < 100_000 else Sym("data")
                except (ValueError, RecursionError):
                    return Sym("data")
            return a
        if head == "Object":
            return self.object_call(leaf, args, node, env)
        if head == "Array":
            if leaf == "isArray":
                return isinstance(a, list) or isinstance(a, Sym) and Sym(f"{a.label} is a list", "bool", a.tag in ("", "data", "resp") or a.label.endswith("s"))
            if leaf == "from":
                if isinstance(a, dict) and "length" in a:
                    xs = [None] * min(a["length"], 500) if isinstance(a["length"], int) and a["length"] >= 0 else [None] * 3
                else:
                    xs = list(self.items(a)) if not isinstance(a, Sym) else a
                if isinstance(xs, Sym):
                    return self.sym_method(xs, "map", [b], {}, node, env) if b is not None else xs
                return [self.call(b, [x, i], {}, node, env) for i, x in enumerate(xs)] if b is not None else xs
            if leaf == "of":
                return list(args)
        if head == "Number":
            if leaf in ("parseFloat", "parseInt"):
                return self.builtin(leaf, args, kw, node, env)
            if isinstance(a, Sym):
                return Sym(f"{a.label} is a number", "bool", leaf != "isNaN")
            return {"isFinite": isinstance(a, (int, float)), "isInteger": isinstance(a, int) or isinstance(a, float) and a.is_integer(), "isNaN": not isinstance(a, (int, float)), "isSafeInteger": isinstance(a, int)}.get(leaf, False)
        if head == "String" and leaf == "fromCharCode":
            return "".join(chr(x) for x in args if isinstance(x, int) and 0 < x < 0x10000)
        if head == "Date":
            if leaf == "now":
                return int(datetime.datetime.now().timestamp() * 1000)
            if leaf in ("parse", "UTC"):
                d = self.date(args)
                return int(d.fields["t"].timestamp() * 1000) if d.fields.get("t") else Sym("time")
        if head == "Promise":
            return self.promise(leaf, args, node, env)
        if name in ("fetch",):
            o = b if isinstance(b, dict) else {}
            return self.request(str(o.get("method") if isinstance(o.get("method"), str) else "GET").upper(), a, node, env)
        if head in ("localStorage", "sessionStorage"):
            k = self.text(a)
            if leaf == "getItem":
                return self.store[k] if k in self.store else Sym(k, "stored")
            if leaf == "setItem":
                self.store[k] = self.text(b) if not isinstance(b, Sym) else b
                self.note("store", f"{k} = {self.show(b)}", node, env)
            elif leaf == "removeItem":
                self.store[k] = None
                self.note("store", f"{k} removed", node, env)
            elif leaf == "clear":
                self.store.clear()
            return None
        if name in ("setTimeout", "setInterval", "requestAnimationFrame", "queueMicrotask", "setImmediate", "requestIdleCallback"):
            return self.timer(name, a, b, node, env)
        if name in ("clearTimeout", "clearInterval", "cancelAnimationFrame"):
            self.timers = [t for t in self.timers if t["id"] != a]
            return None
        if name in ("alert", "confirm", "prompt"):
            self.note("alert", self.text(a), node, env)
            return {"alert": None, "confirm": True, "prompt": Sym("typed text", "")}[name]
        if head == "location" or name.startswith("document.location"):
            if leaf.endswith(("assign", "replace")):
                self.navigate(a, node, env)
            return None
        if name in ("history.pushState", "history.replaceState"):
            if len(args) > 2:
                self.go(self.text(args[2]))
            return None
        if head == "history":
            self.note("goto", "back", node, env)
            return None
        if name == "open":
            self.note("goto", f"opens {self.text(a)} in a new tab", node, env)
            return None
        if name in ("addEventListener", "document.addEventListener"):
            if isinstance(a, str) and b is not None:
                if a in ("DOMContentLoaded", "load", "readystatechange"):
                    self.ready(b, node, env)
                else:
                    self.listeners.setdefault(a, []).append(b)
            return None
        if name in ("removeEventListener", "document.removeEventListener"):
            self.listeners[a] = [f for f in self.listeners.get(a, []) if f is not b and getattr(f, "node", 0) is not getattr(b, "node", 1)]
            return None
        if name in ("dispatchEvent", "scrollTo", "scrollBy", "scroll", "postMessage", "focus", "print", "close", "document.execCommand"):
            return None
        if name == "matchMedia":
            q = self.text(a)
            return Obj("", {"matches": bool(re.search(r"min-width", q)) and not re.search(r"dark|reduced", q), "addEventListener": Native(lambda a, k: None), "removeEventListener": Native(lambda a, k: None), "addListener": Native(lambda a, k: None), "removeListener": Native(lambda a, k: None)}, "js")
        if name == "getComputedStyle":
            return Sym("style")
        if head == "document":
            return self.document(leaf, args, node, env)
        if name == "navigator.clipboard.writeText":
            self.note("copy", self.text(a)[:200], node, env)
            return None
        if name in ("crypto.randomUUID", "nanoid", "uuid", "crypto.randomBytes"):
            self.counter += 1
            return f"id-{self.counter}"
        if name in ("URL", "URLSearchParams", "FormData", "Headers"):
            return self.web_object(name, args, node, env)
        if name in ("URL.createObjectURL",):
            return "blob:preview"
        if name in ("atob", "btoa", "escape", "unescape", "encodeURI", "decodeURI"):
            return a
        if name in ("Error", "TypeError", "RangeError", "SyntaxError"):
            return Obj("", {"message": a if a is not None else "", "name": name, "stack": ""}, "error")
        if name == "Symbol" or name.startswith("Symbol."):
            return self.text(a) if args else name
        if name in ("Promise",) and isinstance(a, Fn):
            return self.promise("new", args, node, env)
        if name in ("TextDecoder", "TextEncoder"):
            same = Native(lambda a, k: a[0] if a and a[0] is not None else "", "decode")
            return {"decode": same, "encode": same, "encoding": "utf-8"}
        if name in ("AbortController", "IntersectionObserver", "ResizeObserver", "MutationObserver", "WebSocket", "EventSource", "Audio", "FileReader", "Worker", "BroadcastChannel", "Image", "Blob", "File", "TextDecoder", "TextEncoder", "Event", "CustomEvent", "Notification", "SpeechSynthesisUtterance"):
            return Obj("", {"*quiet": name, "signal": Sym("signal"), "current": None}, "quiet")
        if head == "Intl":
            return Obj("", {"kind": leaf, "opts": b if isinstance(b, dict) else {}}, "intl")
        if name == "RegExp":
            return Sym(f"/{self.text(a)}/{self.text(b) if b else ''}", "regex") if not isinstance(a, Sym) else a
        if name in ("$", "jQuery") or head in ("$", "jQuery"):
            return self.jquery(leaf, args, node, env)
        if name in ("import", "require"):
            return self.dynamic_import(a, env)
        return Sym(f"{name.split('.')[-1]}()")

    def dynamic_import(self, spec, env):
        if isinstance(spec, str):
            m = self.p.linker.module(0, spec, env.path, self.p.facts[env.path].lang)
            if m[0] == "module":
                d = self.p.linker.resolve(("imp", 0, spec, "default"), env.path)
                o = {"*module": m[1]}
                if d is not None:
                    o["default"] = self.target(d)
                return o
            return Ext(spec)
        return Sym("module")

    def object_call(self, leaf, args, node, env):
        a = args[0] if args else None
        if isinstance(a, Obj) and a.tag == "map":
            a = {str(k): v for k, v in a.fields["*map"].values()}
        if isinstance(a, Obj) and a.tag in ("params", "form"):
            a = dict(a.fields["*q"])
        if leaf == "fromEntries":
            return {self.plain_key(x[0]): x[1] for x in self.items(a) if isinstance(x, (list, tuple)) and len(x) == 2} if not isinstance(a, Sym) else a
        if leaf == "assign":
            out = a if isinstance(a, dict) else {}
            for x in args[1:]:
                if isinstance(x, dict):
                    out.update(x)
            return out
        if leaf in ("freeze", "seal", "create"):
            return a if a is not None else {}
        if isinstance(a, Sym):
            return Sym(a.label, a.tag, a.data) if leaf != "entries" else Sym(a.label, "entries", a.data)
        if isinstance(a, Obj):
            a = {k: v for k, v in a.fields.items() if not k.startswith("*")}
        if isinstance(a, (list, tuple, str)):
            a = {str(i): x for i, x in enumerate(a)}
        if not isinstance(a, dict):
            return []
        a = {k: v for k, v in a.items() if k != "…"}
        return {"keys": lambda: [str(k) for k in a], "values": lambda: list(a.values()), "entries": lambda: [[str(k), v] for k, v in a.items()], "getOwnPropertyNames": lambda: list(a)}.get(leaf, lambda: Sym(leaf))()

    def plain_key(self, k):
        return k if isinstance(k, (str, int, float)) else self.text(k)

    def promise(self, leaf, args, node, env):
        a = args[0] if args else None
        if leaf == "new":
            box = []
            keep, self.timers = self.timers, []
            self.call(a, [Native(lambda x, k: box.append(x[0] if x else None)), Native(lambda x, k: None)], {}, node, env)
            waiting, self.timers = self.timers, keep           # `await new Promise(r => setTimeout(r, 500))` is just a pause
            for t in waiting:
                if not box:
                    self.run_fn(t["fn"], [], env, node)
            return box[0] if box else Sym("result")
        if leaf == "allSettled":
            return [{"status": "fulfilled", "value": x} for x in self.items(a)] if isinstance(a, list) else a
        if leaf in ("race", "any"):
            return self.items(a)[0] if isinstance(a, list) and a else Sym("result")
        if leaf == "reject":
            return Sym("error")
        return a

    def timer(self, name, fn, ms, node, env):
        if name in ("queueMicrotask", "requestAnimationFrame", "setImmediate", "requestIdleCallback") or name == "setTimeout" and (not isinstance(ms, (int, float)) or ms <= 50):
            if self.depth < 20:
                self.run_fn(fn, [0], env, node)
            return 0
        self.counter += 1
        if len(self.timers) < 12:
            self.timers.append({"id": self.counter, "fn": fn, "ms": ms if isinstance(ms, (int, float)) else 0, "every": name == "setInterval", "path": env.path, "span": node.span, "env": env})
        return self.counter

    # -------------------------------------------------------------------- dates

    def date(self, args):
        a = args[0] if args else None
        t = None
        if not args:
            t = datetime.datetime.now()
        elif isinstance(a, Obj) and a.tag == "date":
            t = a.fields.get("t")
        elif isinstance(a, str):
            try:
                t = datetime.datetime.fromisoformat(a.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                t = None
        elif len(args) > 1 and all(isinstance(x, int) for x in args):
            try:
                t = datetime.datetime(args[0], 1, 1) + datetime.timedelta(days=0)
                y, mo = args[0] + args[1] // 12, args[1] % 12 + 1
                t = datetime.datetime(y, mo, 1) + datetime.timedelta(days=(args[2] if len(args) > 2 else 1) - 1, hours=args[3] if len(args) > 3 else 0, minutes=args[4] if len(args) > 4 else 0)
            except (ValueError, OverflowError):
                t = None
        elif isinstance(a, (int, float)):
            try:
                t = datetime.datetime.fromtimestamp(a / 1000)
            except (ValueError, OverflowError, OSError):
                t = None
        return Obj("", {"t": t, "from": a if isinstance(a, Sym) else None}, "date")

    def date_text(self, o, name, args):
        t = o.fields.get("t")
        if t is None:
            return o.fields.get("from") or "Invalid Date"
        if name == "toISOString" or name == "toJSON":
            return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        opts = args[1] if len(args) > 1 and isinstance(args[1], dict) else {}
        clock = f"{(t.hour % 12) or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"
        if name == "toLocaleTimeString":
            return clock if opts else f"{(t.hour % 12) or 12}:{t.minute:02d}:{t.second:02d} {'AM' if t.hour < 12 else 'PM'}"
        if name in ("toDateString", "toString"):
            return f"{DAYS[t.weekday()][:3]} {MONTHS[t.month - 1][:3]} {t.day:02d} {t.year}" + (f" {t:%H:%M:%S}" if name == "toString" else "")
        if not any(k in opts for k in ("month", "day", "year", "weekday", "dateStyle")):
            return f"{t.month}/{t.day}/{t.year}" + (f", {clock}" if name == "toLocaleString" or "hour" in opts else "")
        mo = opts.get("month", "short" if "dateStyle" in opts else None)
        bits = []
        if opts.get("weekday"):
            bits.append(DAYS[t.weekday()][:None if opts["weekday"] == "long" else 3])
        md = " ".join(str(x) for x in ((MONTHS[t.month - 1] if mo == "long" else MONTHS[t.month - 1][:3] if mo == "short" else t.month) if mo else None, t.day if opts.get("day") or "dateStyle" in opts else None) if x is not None)
        if md:
            bits.append(md)
        if opts.get("year") or "dateStyle" in opts:
            bits.append(str(t.year))
        return ", ".join(bits) + (f", {clock}" if "hour" in opts else "")

    # ------------------------------------------------------------- small objects

    def web_object(self, name, args, node, env):
        a = args[0] if args else None
        if name == "URL":
            u = self.text(a)
            path, _, q = re.sub(r"^https?://[^/]+", "", u).partition("?")
            return Obj("", {"href": u, "pathname": path or "/", "search": "?" + q if q else "", "searchParams": self.web_object("URLSearchParams", [q], node, env), "origin": "http://localhost", "host": "localhost", "hash": ""}, "url")
        q = []
        if isinstance(a, N):
            q = [(n.attrs["name"], self.value_of(n)) for n in a.walk() if n.tag in ("input", "select", "textarea") and n.attrs.get("name")
                 and (n.attrs.get("type") not in ("checkbox", "radio") or self.dom_get(n, "checked", node, env))]
        elif isinstance(a, str):
            q = [tuple((x + "=").split("=")[:2]) for x in a.lstrip("?").split("&") if x]
        elif isinstance(a, dict):
            q = [(str(k), v) for k, v in a.items()]
        elif isinstance(a, list):
            q = [tuple(x) for x in a if isinstance(x, (list, tuple)) and len(x) == 2]
        return Obj("", {"*q": [list(x) for x in q]}, "params")

    def value_of(self, n):
        if n.attrs.get("type") in ("checkbox", "radio"):
            return n.attrs.get("value", "on")
        if n.live is not None:
            return n.live
        if n.tag == "select":
            opts = [o for o in n.walk() if o.tag == "option"]
            o = next((o for o in opts if o.attrs.get("selected")), opts[0] if opts else None)
            return n.attrs.get("value") or (o.attrs.get("value", o.content()) if o is not None else "")
        if n.tag == "textarea":
            return n.attrs.get("value") if n.attrs.get("value") is not None else n.content()
        v = n.attrs.get("value")
        return v if v is not None else ""

    @staticmethod
    def reader(o):
        left = [1]

        def read(a, k):
            left[0] -= 1
            return {"done": False, "value": Sym(o.label, "data")} if left[0] >= 0 else {"done": True, "value": None}
        return Native(read, "read")

    def call_obj(self, o, args, kw, node, env):
        if o.tag == "jq":
            return o
        if o.tag == "func":
            return o.fields["*call"](args, kw, node, env)
        return Sym("result") if o.tag != "quiet" else None

    DOM_TYPE = re.compile(r"^(Node|Element|HTML\w*Element|SVG\w*Element|Text|CharacterData|DocumentFragment|EventTarget)$")

    def binary_hook(self, op, a, b, node, env):
        """`x instanceof Node` and its kin: known whenever x is known, so `k instanceof Node ? k : String(k)` keeps an element."""
        if op != "instanceof" or isinstance(a, Sym):
            return MISSING
        t = self.label(b)
        if self.DOM_TYPE.match(t):
            return isinstance(a, N) and (a.tag == "#") == (t in ("Text", "CharacterData")) or isinstance(a, N) and t in ("Node", "EventTarget")
        if t == "Array":
            return isinstance(a, list)
        if t in ("String", "Number", "Boolean"):
            return False                                     # a plain value is not a wrapper object
        return MISSING

    def attr_hook(self, o, name, node, env):
        if isinstance(o, N):
            return self.dom_get(o, name, node, env)
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            if name in ("toFixed", "toLocaleString", "toString", "valueOf", "toPrecision"):
                return Native(lambda a, k: self.number(o, name, a))
            return None
        if isinstance(o, str) and name in ("match", "replace", "replaceAll", "split", "search", "matchAll"):
            return MISSING
        if isinstance(o, Sym):
            if name == "getReader":                              # a streamed answer: one piece arrives, then it ends
                return Native(lambda a, k: {"left": 1, "read": self.reader(o), "cancel": Native(lambda a, k: None), "releaseLock": Native(lambda a, k: None), "closed": True})
            if o.tag == "resp":
                if name in ("ok",):
                    return True
                if name == "status":
                    return 200
                if name in ("json", "text", "blob", "arrayBuffer", "formData", "clone"):
                    return Native(lambda a, k: Sym(o.label, "data") if name != "clone" else o)
                if name in ("data", "body"):
                    return Sym(o.label, "data")
                if name in ("error", "errors"):
                    return None
                if name in ("then", "catch", "finally"):
                    return MISSING
            if o.tag == "regex":
                return Native(lambda a, k: self.regex_call(o, name, a))
            return MISSING
        if not isinstance(o, Obj):
            return MISSING
        f, t = o.fields, o.tag
        if t == "date":
            if name.startswith("toLocale") or name in ("toISOString", "toString", "toDateString", "toJSON"):
                return Native(lambda a, k: self.date_text(o, name, a))
            return Native(lambda a, k: self.date_part(o, name, a))
        if t == "set":
            xs = f["*items"]
            if name == "size":
                return len(xs)
            return Native(lambda a, k: self.set_call(o, name, a, node, env))
        if t == "map":
            if name == "size":
                return len(f["*map"])
            return Native(lambda a, k: self.map_call(o, name, a, node, env))
        if t == "params":
            return Native(lambda a, k: self.params_call(o, name, a, node, env))
        if t == "classlist":
            return Native(lambda a, k: self.classlist(f["*node"], name, a))
        if t == "style":
            n = f["*node"]
            if name in ("setProperty", "removeProperty"):
                return Native(lambda a, k: n.style.__setitem__(a[0], self.plain(a[1]) if len(a) > 1 else ""))
            return n.style.get(name, "")
        if t == "dataset":
            v = f["*node"].attrs.get("data-" + re.sub(r"([A-Z])", lambda m: "-" + m[1].lower(), name))
            return v
        if t == "intl":
            return Native(lambda a, k: self.intl(o, a[0] if a else None)) if name in ("format",) else Native(lambda a, k: Sym(name))
        if t == "quiet":
            return f.get(name, Native(lambda a, k: None))
        if t == "jq":
            return self.jq_attr(o, name, node, env)
        return MISSING

    def number(self, x, name, a):
        o = a[1] if len(a) > 1 and isinstance(a[1], dict) else {}
        if name == "toFixed":
            return f"{x:.{min(a[0], 20) if a and isinstance(a[0], int) and a[0] >= 0 else 0}f}"
        if name == "toLocaleString":
            return self.intl(Obj("", {"kind": "NumberFormat", "opts": o}, "intl"), x)
        return self.text(x)

    def intl(self, o, x):
        opts = o.fields["opts"]
        if o.fields["kind"] == "DateTimeFormat":
            return self.date_text(x if isinstance(x, Obj) and x.tag == "date" else self.date([x] if x is not None else []), "toLocaleDateString", [None, opts])
        if isinstance(x, Sym) or not isinstance(x, (int, float)):
            return x if isinstance(x, Sym) else self.text(x)
        style = opts.get("style")
        if style == "percent":
            return f"{x * 100:,.{opts.get('maximumFractionDigits', 0)}f}%"
        if opts.get("notation") == "compact":
            for div, s in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
                if abs(x) >= div:
                    return f"{x / div:.1f}".rstrip("0").rstrip(".") + s
        lo, hi = opts.get("minimumFractionDigits"), opts.get("maximumFractionDigits")
        if style == "currency" and lo is None and hi is None:
            lo = hi = 2
        hi = hi if isinstance(hi, int) and hi <= 20 else max(3, lo if isinstance(lo, int) else 0)
        s = f"{x:,.{hi}f}"
        if "." in s and (not isinstance(lo, int) or lo < hi):
            head, tail = s.split(".")
            tail = tail.rstrip("0").ljust(lo if isinstance(lo, int) else 0, "0")
            s = head + ("." + tail if tail else "")
        sign = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥"}.get(opts.get("currency"), "") if style == "currency" else ""
        return ("-" if s.startswith("-") else "") + sign + s.lstrip("-")

    def date_part(self, o, name, a):
        t = o.fields.get("t")
        if t is None:
            return Sym(f"{o.fields['from'].label if o.fields.get('from') else 'date'}", "count")
        if name.startswith("set"):
            try:
                n = a[0] if a and isinstance(a[0], int) else 0
                if name == "setDate":
                    o.fields["t"] = t.replace(day=1) + datetime.timedelta(days=n - 1)
                elif name == "setMonth":
                    o.fields["t"] = t.replace(year=t.year + n // 12, month=n % 12 + 1, day=min(t.day, 28))
                elif name == "setFullYear":
                    o.fields["t"] = t.replace(year=n)
                elif name == "setHours":
                    o.fields["t"] = t.replace(hour=0, minute=0, second=0) + datetime.timedelta(hours=n, minutes=a[1] if len(a) > 1 and isinstance(a[1], int) else 0)
                elif name == "setTime":
                    o.fields["t"] = datetime.datetime.fromtimestamp(n / 1000)
            except (ValueError, OverflowError, OSError):
                pass
            return None
        name = name.replace("UTC", "")
        return {"getTime": int(t.timestamp() * 1000), "valueOf": int(t.timestamp() * 1000), "getFullYear": t.year, "getMonth": t.month - 1, "getDate": t.day, "getDay": (t.weekday() + 1) % 7, "getHours": t.hour, "getMinutes": t.minute, "getSeconds": t.second,
                "getMilliseconds": 0, "getTimezoneOffset": 0}.get(name, Sym(name))

    def set_call(self, o, name, a, node, env):
        xs, x = o.fields["*items"], a[0] if a else None
        if name == "has":
            return any(self.same(x, y) for y in xs)
        if name == "add":
            if not any(self.same(x, y) for y in xs) and len(xs) < 5000:
                xs.append(x)
            return o
        if name == "delete":
            n = len(xs)
            xs[:] = [y for y in xs if not self.same(x, y)]
            return len(xs) < n
        if name == "clear":
            xs.clear()
            return None
        if name == "forEach":
            for y in list(xs):
                self.call(x, [y, y], {}, node, env)
            return None
        return list(xs)

    def map_call(self, o, name, a, node, env):
        m, x = o.fields["*map"], a[0] if a else None
        if name == "get":
            return m.get(self.hashable(x), (None, None))[1]
        if name == "has":
            return self.hashable(x) in m
        if name == "set":
            if len(m) < 5000:
                m[self.hashable(x)] = (x, a[1] if len(a) > 1 else None)
            return o
        if name == "delete":
            return m.pop(self.hashable(x), None) is not None
        if name == "clear":
            m.clear()
            return None
        if name == "forEach":
            for k, v in list(m.values()):
                self.call(x, [v, k], {}, node, env)
            return None
        return [k for k, _ in m.values()] if name == "keys" else [v for _, v in m.values()] if name == "values" else [[k, v] for k, v in m.values()]

    def params_call(self, o, name, a, node, env):
        q, k = o.fields["*q"], self.text(a[0]) if a and not isinstance(a[0], (Fn, Native)) else ""
        if name == "get":
            return next((v for x, v in q if x == k), None)
        if name == "getAll":
            return [v for x, v in q if x == k]
        if name == "has":
            return any(x == k for x, _ in q)
        if name in ("set", "append"):
            if name == "set":
                q[:] = [p for p in q if p[0] != k]
            q.append([k, a[1] if len(a) > 1 else None])
            return None
        if name == "delete":
            q[:] = [p for p in q if p[0] != k]
            return None
        if name == "toString":
            return "&".join(f"{x}={self.text(v)}" for x, v in q)
        if name == "forEach":
            for x, v in list(q):
                self.call(a[0], [v, x], {}, node, env)
            return None
        return [x for x, _ in q] if name == "keys" else [v for _, v in q] if name == "values" else [list(x) for x in q]

    def regex_call(self, o, name, a):
        rx, _ = js_regex(o.label)
        s = a[0] if a else ""
        if rx is None or not isinstance(s, str) or len(s) > 400:
            return Sym("matches", "bool", True) if name == "test" else Sym("match")
        m = rx.search(s)
        return m is not None if name == "test" else [m[0], *m.groups()] if m else None

    def builtin_method(self, o, name, args, kw, node, env):
        if isinstance(o, str) and args and isinstance(args[0], Sym) and args[0].tag == "regex":
            rx, many = js_regex(args[0].label)
            if rx is None or len(o) > 2000 or rx.pattern.count("*") + rx.pattern.count("+") > 3 and len(o) > 120:
                return o if name.startswith("replace") else [o]
            if name in ("replace", "replaceAll"):
                r = args[1] if len(args) > 1 else ""
                if isinstance(r, (Fn, Native)):
                    return rx.sub(lambda m: self.text(self.call(r, [m[0], *m.groups()], {}, node, env)), o, 0 if many else 1)
                rep = self.text(r).replace("\\", "\\\\")
                return rx.sub(re.sub(r"\$(\d)", r"\\\1", rep).replace("$&", r"\g<0>"), o, 0 if many else 1)[:60_000] if rx.groups or "$" not in rep else o
            if name == "split":
                return [x for x in rx.split(o) if x is not None]
            if name == "match":
                return (rx.findall(o) or None) if many else ((lambda m: [m[0], *m.groups()] if m else None)(rx.search(o)))
            if name == "search":
                m = rx.search(o)
                return m.start() if m else -1
        if isinstance(o, dict) and self.is_js(env.path) and name not in ("hasOwnProperty",):
            return MISSING                                 # a JS object only has the methods it was given
        if isinstance(o, str) and name == "charCodeAt":
            i = args[0] if args else 0
            return ord(o[i]) if isinstance(i, int) and 0 <= i < len(o) else None
        return super().builtin_method(o, name, args, kw, node, env)

    # ------------------------------------------------------------------ describing

    def to_json(self, v, depth=0):
        def plain(x, d=0):
            if d > 6:
                return "…"
            if isinstance(x, (str, int, float, bool)) or x is None:
                return x
            if isinstance(x, (list, tuple)):
                return [plain(y, d + 1) for y in x[:100]]
            if isinstance(x, dict):
                return {str(k): plain(y, d + 1) for k, y in list(x.items())[:100]}
            return self.text(x)
        return json.dumps(plain(v), ensure_ascii=False)

    def show(self, v, limit=60) -> str:
        """A value the way a person would write it down."""
        if isinstance(v, str):
            s = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, bool):
            s = "true" if v else "false"
        elif v is None:
            s = "nothing"
        elif isinstance(v, Sym):
            s = re.sub(r"\(\)", "", v.label)
            s = s if v.tag != "data" else f"{s} (from the server)"
        elif isinstance(v, (list, tuple)):
            s = "[" + ", ".join(self.show(x, 24) for x in v[:4]) + (", …" if len(v) > 4 else "") + "]" if len(v) < 5 and limit > 24 else f"list of {len(v)}"
        elif isinstance(v, dict):
            s = "{" + ", ".join(f"{k}: {self.show(x, 20)}" for k, x in list(v.items())[:4]) + (", …" if len(v) > 4 else "") + "}" if limit > 20 else "{…}"
        elif isinstance(v, Obj) and v.tag == "set":
            s = f"set of {len(v.fields['*items'])}"
        elif isinstance(v, Obj) and v.tag == "map":
            s = f"map of {len(v.fields['*map'])}"
        elif isinstance(v, (Fn, Native)):
            s = "a function"
        elif isinstance(v, N):
            s = f"<{v.tag}>"
        else:
            s = self.text(v)
        return s if len(s) <= limit else s[:limit - 1] + "…"

    def text(self, v):
        if isinstance(v, Obj):
            if v.tag == "date":
                t = self.date_text(v, "toLocaleString", [])
                return super().text(t) if isinstance(t, Sym) else t
            if v.tag == "error":
                return f"{v.fields['name']}: {self.text(v.fields['message'])}"
            if v.tag == "params":
                return self.params_call(v, "toString", [], None, None)
            if v.tag == "url":
                return v.fields["href"]
            if v.tag == "asset":
                return v.fields["src"]
        if isinstance(v, dict):
            return "[object Object]"
        return super().text(v)

    # -------------------------------------------------------------------------- DOM

    def ready(self, fn, node, env):
        self.run_fn(fn, [Sym("event")], env, node)

    def document(self, leaf, args, node, env):
        a = args[0] if args else None
        if leaf == "getElementById":
            return next((n for n in self.root.walk() if n.attrs.get("id") == a), None) if isinstance(a, str) else Sym("element")
        if leaf == "querySelector":
            return next(iter(select(self.root, a)), None)
        if leaf == "querySelectorAll":
            return select(self.root, a)
        if leaf == "getElementsByClassName":
            return select(self.root, "." + self.text(a).replace(" ", "."))
        if leaf in ("getElementsByTagName", "getElementsByName"):
            return select(self.root, self.text(a) if leaf.endswith("TagName") else f"[name={self.text(a)}]")
        if leaf in ("createElement", "createElementNS"):
            return N(self.text(args[-1] if leaf.endswith("NS") else a), span=node.span, path=env.path)
        if leaf == "createTextNode":
            return N("#", text=self.text(a), span=node.span, path=env.path)
        if leaf == "createDocumentFragment":
            return N("", span=node.span, path=env.path)
        if leaf in ("body.appendChild", "body.append", "head.appendChild"):
            return self.dom_call(self.body, leaf.split(".")[1], args, node, env)
        return Sym(leaf)

    def wrap(self, v, node, env):
        """Whatever was handed to append(): a node, or text."""
        if isinstance(v, N):
            return v
        if isinstance(v, Sym):
            return N("?", text=v.label, span=node.span, path=env.path)
        return N("#", text=self.text(v), span=node.span, path=env.path)

    def set_html(self, n, v, node, env):
        for k in list(n.kids):
            k.remove()
        for k in self.html_nodes(v, node, env):
            n.add(k)

    def html_nodes(self, v, node, env):
        s = v if isinstance(v, str) else re.sub(r"\{([^{}]*)\}", "\x02\\1\x03", v.label) if isinstance(v, Sym) and v.tag == "text" else "\x02" + v.label + "\x03" if isinstance(v, Sym) else self.text(v)
        kids = list(parse_html(s).root.kids)
        for k in kids:
            k.up = None
            for x in k.walk():
                x.path, x.span = env.path, node.span               # made here, not in a file of its own
        return kids

    def dom_get(self, n, name, node, env):
        if name in ("textContent", "innerText", "data", "nodeValue"):
            return n.content() if n.tag not in "#?" else n.text
        if name == "innerHTML":
            return n.content()
        if name == "value":
            return self.value_of(n)
        if name == "checked":
            return n.live if isinstance(n.live, bool) else bool(n.attrs.get("checked")) or "checked" in n.attrs and n.attrs["checked"] == ""
        if name == "files":
            return Sym("files")
        if name == "style":
            return Obj("", {"*node": n}, "style")
        if name == "classList":
            return Obj("", {"*node": n}, "classlist")
        if name == "dataset":
            return Obj("", {"*node": n}, "dataset")
        if name == "className":
            return n.attrs.get("class", "")
        if name in ("children", "childNodes", "elements", "options", "rows", "cells"):
            return [k for k in n.kids if k.tag not in "#?"] if name in ("children", "childNodes") else [k for k in n.walk() if k.tag in {"elements": ("input", "select", "textarea", "button"), "options": ("option",), "rows": ("tr",), "cells": ("td", "th")}[name]]
        if name in ("parentElement", "parentNode", "offsetParent"):
            return n.up
        if name in ("firstChild", "firstElementChild", "lastChild", "lastElementChild"):
            ks = [k for k in n.kids if k.tag not in "#?" or "Element" not in name]
            return (ks[0] if name.startswith("first") else ks[-1]) if ks else None
        if name in ("nextElementSibling", "previousElementSibling", "nextSibling", "previousSibling"):
            ks = [k for k in n.up.kids if k.tag not in "#?" or k is n] if n.up else []
            i = ks.index(n) + (1 if name.startswith("next") else -1) if n in ks else -1
            return ks[i] if 0 <= i < len(ks) else None
        if name in ("tagName", "nodeName"):
            return n.tag.upper()
        if name in ("offsetWidth", "clientWidth", "scrollWidth", "width"):
            return n.attrs.get("width", 640)
        if name in ("offsetHeight", "clientHeight", "scrollHeight", "height"):
            return n.attrs.get("height", 400)
        if name in ("offsetTop", "offsetLeft", "scrollTop", "scrollLeft", "selectedIndex", "selectionStart"):
            return 0
        if name in DOM_CALLS:
            return Native(lambda a, k: self.dom_call(n, name, a, node, env))
        if name.startswith("on") and name[2:] in n.on:
            return n.on[name[2:]][0]
        v = n.attrs.get(name, n.attrs.get(name.lower()))
        if v is not None:
            return v
        if n.tag == "form":
            hit = next((x for x in n.walk() if x.attrs.get("name") == name or x.attrs.get("id") == name), None)
            if hit is not None:
                return hit
        return {"hidden": False, "disabled": False, "id": "", "href": "", "src": "", "name": "", "type": "", "placeholder": "", "title": ""}.get(name)

    def dom_set(self, n, name, v):
        at = getattr(self, "here", None) or (None, None)
        node, env = at
        if name in ("textContent", "innerText"):
            for k in list(n.kids):
                k.remove()
            if v is not None and v != "":
                for k in self.pieces(v, node, env):
                    n.add(k)
        elif name == "innerHTML":
            self.set_html(n, v, node, env)
        elif name == "className":
            n.attrs["class"] = self.text(v)
        elif name == "value":
            n.live = n.attrs["value"] = self.text(v)
        elif name in ("checked", "disabled", "hidden", "selected", "required", "readOnly"):
            n.attrs[name] = bool(self.truthy(v)) if not isinstance(v, Sym) else False
            if name == "checked":
                n.live = n.attrs[name]
        elif name.startswith("on"):
            n.on.pop(name[2:], None)
            if v is not None:
                n.on[name[2:]] = [v]
        elif name == "style":
            n.attrs["style"] = self.text(v)
        else:
            n.attrs[name] = self.plain(v)

    def pieces(self, v, node, env):
        """Text that may hold unknowns: "Hi {user.name}" -> text, placeholder"""
        path, span = (env.path, node.span) if env is not None and node is not None else ("", None)
        if isinstance(v, Sym):
            if v.tag != "text":
                return [N("?", text=v.label, span=span, path=path)]
            return [N("?" if i % 2 else "#", text=t, span=span, path=path) for i, t in enumerate(re.split(r"\{([^{}]*)\}", v.label)) if t]
        return [N("#", text=self.text(v), span=span, path=path)]

    def classlist(self, n, name, a):
        cs = n.classes()
        names = [self.text(x) for x in a if not isinstance(x, bool)]
        if name == "contains":
            return bool(names) and names[0] in cs
        if name == "toggle" and names:
            on = a[1] if len(a) > 1 and isinstance(a[1], bool) else names[0] not in cs
            name = "add" if on else "remove"
            names = names[:1]
        if name == "replace" and len(names) == 2:
            cs = [names[1] if c == names[0] else c for c in cs]
        elif name == "add":
            cs += [c for c in names if c not in cs]
        elif name == "remove":
            cs = [c for c in cs if c not in names]
        n.attrs["class"] = " ".join(cs)
        return None

    def dom_call(self, n, name, a, node, env):
        x = a[0] if a else None
        if name in ("appendChild", "append", "prepend", "replaceChildren"):
            if name == "replaceChildren":
                for k in list(n.kids):
                    k.remove()
            for i, v in enumerate(a):
                w = self.wrap(v, node, env)
                if w.tag == "" and w.up is None:
                    for k in list(w.kids):
                        n.add(k)
                elif w is not n:
                    n.add(w, i if name == "prepend" else None)
            return x
        if name == "insertBefore":
            ref = a[1] if len(a) > 1 else None
            return n.add(x, n.kids.index(ref) if ref in n.kids else None) if isinstance(x, N) else x
        if name in ("insertAdjacentHTML", "insertAdjacentElement"):
            kids = self.html_nodes(a[1] if len(a) > 1 else "", node, env) if name.endswith("HTML") else [a[1]]
            for i, k in enumerate(kids):
                if x in ("beforeend", "afterbegin"):
                    n.add(k, None if x == "beforeend" else i)
                elif n.up is not None:
                    n.up.add(k, n.up.kids.index(n) + (1 + i if x == "afterend" else 0))
            return None
        if name == "remove":
            n.remove()
            return None
        if name == "removeChild":
            if isinstance(x, N):
                x.remove()
            return x
        if name == "replaceWith" and n.up is not None:
            n.up.add(self.wrap(x, node, env), n.up.kids.index(n))
            n.remove()
            return None
        if name == "setAttribute" and isinstance(x, str):
            v = a[1] if len(a) > 1 else ""
            if x.startswith("on"):
                n.on[x[2:]] = [v]
            else:
                n.attrs[x] = self.plain(v)
            return None
        if name == "getAttribute":
            return n.attrs.get(x) if isinstance(x, str) else None
        if name == "hasAttribute":
            return x in n.attrs
        if name == "removeAttribute":
            n.attrs.pop(x, None)
            return None
        if name == "toggleAttribute" and isinstance(x, str):
            n.attrs.pop(x) if x in n.attrs else n.attrs.__setitem__(x, True)
            return None
        if name == "addEventListener":
            if isinstance(x, str) and len(a) > 1:
                n.on.setdefault(x, []).append(a[1])
            return None
        if name == "removeEventListener":
            n.on.pop(x, None)
            return None
        if name == "querySelector":
            return next(iter(select(n, x)), None)
        if name in ("querySelectorAll", "getElementsByClassName", "getElementsByTagName"):
            return select(n, "." + self.text(x) if name.endswith("ClassName") else x)
        if name == "closest":
            u = n
            while u is not None and not (isinstance(x, str) and matches(u, x)):
                u = u.up
            return u
        if name == "matches":
            return isinstance(x, str) and matches(n, x)
        if name == "contains":
            return isinstance(x, N) and any(k is x for k in n.walk())
        if name in ("click", "submit", "reset"):
            if name == "reset":
                for k in n.walk():
                    if k.tag in ("input", "textarea", "select"):
                        k.live = None
                        k.attrs.pop("value", None)
            else:
                self.fire(n, name, {})
            return None
        if name == "getBoundingClientRect":
            return {"width": 640, "height": 400, "top": 0, "left": 0, "right": 640, "bottom": 400, "x": 0, "y": 0}
        if name == "getContext":
            return Obj("", {"*quiet": "canvas", "canvas": n}, "quiet")
        if name == "cloneNode":
            def copy(m):
                c = N(m.tag, dict(m.attrs), [copy(k) for k in m.kids] if x else [], m.span, m.path, m.text)
                c.style = dict(m.style)
                return c
            return copy(n)
        if name == "checkValidity" or name == "reportValidity":
            return True
        return None

    def fire(self, n, kind, data):
        pass

    # --------------------------------------------------------------- a little jQuery

    def jquery(self, leaf, args, node, env):
        a = args[0] if args else None
        if leaf in ("", "$", "jQuery"):
            if isinstance(a, (Fn, Native)):
                self.ready(a, node, env)
                return Sym("jQuery")
            if isinstance(a, str) and a.lstrip().startswith("<"):
                return Obj("", {"*items": self.html_nodes(a, node, env)}, "jq")
            if isinstance(a, str):
                return Obj("", {"*items": select(self.root, a)}, "jq")
            return Obj("", {"*items": [a] if isinstance(a, N) else [self.root]}, "jq")
        if leaf in ("ajax", "get", "post", "getJSON"):
            o = a if isinstance(a, dict) else {}
            r = self.request(str(o.get("type") or o.get("method") or ("POST" if leaf == "post" else "GET")).upper(), o.get("url", a), node, env)
            fn = o.get("success") or next((x for x in args[1:] if isinstance(x, Fn)), None)
            if fn is not None:
                self.call(fn, [Sym(r.label, "data"), "success", r], {}, node, env)
            return Obj("", {"*items": [], "r": r}, "jq")
        if leaf == "each":
            for i, x in enumerate(self.items(a)):
                self.call(args[1], [i, x], {}, node, env)
            return a
        return Sym(leaf)

    def jq_attr(self, o, name, node, env):
        xs = o.fields["*items"]
        if name == "length":
            return len(xs)

        def run(a, k):
            x = a[0] if a else None
            if name == "ready":
                self.ready(x, node, env)
            elif name in ("done", "then", "success", "always") and "r" in o.fields:
                self.call(x, [Sym(o.fields["r"].label, "data")], {}, node, env)
            elif name in ("on", "click", "submit", "change", "keyup", "keydown", "input", "hover", "blur", "focus"):
                kind, fn = (x, a[-1]) if name == "on" else (name, x)
                if fn is None or fn == x and name == "on":
                    for n in xs:
                        self.fire(n, kind, {})
                    return o
                for n in xs:
                    for t in str(kind).split():
                        n.on.setdefault(t.split(".")[0], []).append(fn)
            elif name in ("html", "text", "val"):
                prop = {"html": "innerHTML", "text": "textContent", "val": "value"}[name]
                if not a:
                    return self.dom_get(xs[0], prop, node, env) if xs else ""
                self.here = (node, env)
                for n in xs:
                    self.dom_set(n, prop, x)
            elif name in ("addClass", "removeClass", "toggleClass", "hasClass"):
                r = [self.classlist(n, {"addClass": "add", "removeClass": "remove", "toggleClass": "toggle", "hasClass": "contains"}[name], self.text(x).split() if name != "toggleClass" else [x]) for n in xs]
                return bool(r and r[0]) if name == "hasClass" else o
            elif name in ("hide", "fadeOut", "slideUp", "show", "fadeIn", "slideDown", "toggle", "slideToggle", "fadeToggle"):
                for n in xs:
                    hide = name in ("hide", "fadeOut", "slideUp") or "oggle" in name and n.style.get("display") != "none"
                    n.style["display"] = "none" if hide else ("block" if n.style.get("display") == "none" or "none" in str(n.attrs.get("style", "")) else "")
            elif name in ("append", "prepend", "appendTo", "before", "after"):
                if name == "appendTo":
                    for t in x.fields["*items"] if isinstance(x, Obj) and x.tag == "jq" else select(self.root, x):
                        for n in list(xs):
                            t.add(n)
                    return o
                for n in xs:
                    kids = list(x.fields["*items"]) if isinstance(x, Obj) and x.tag == "jq" else [x] if isinstance(x, N) else self.html_nodes(x, node, env)
                    for i, c in enumerate(kids):
                        n.add(c, i if name == "prepend" else None)
            elif name in ("empty", "remove"):
                for n in list(xs):
                    if name == "remove":
                        n.remove()
                    else:
                        for c in list(n.kids):
                            c.remove()
            elif name == "css":
                for n in xs:
                    for p, v in (x.items() if isinstance(x, dict) else [(x, a[1])] if len(a) > 1 else []):
                        n.style[p] = self.plain(v)
            elif name in ("attr", "prop", "data"):
                if len(a) < 2 and not isinstance(x, dict):
                    return xs[0].attrs.get(x if name != "data" else f"data-{x}") if xs else None
                for n in xs:
                    n.attrs[x if name != "data" else f"data-{x}"] = self.plain(a[1]) if len(a) > 1 else None
            elif name == "each":
                for i, n in enumerate(xs):
                    self.call(x, [i, n], {}, node, env)
            elif name == "serialize":
                return "form"
            elif name in ("find", "children", "closest", "parent", "next", "prev", "first", "last", "eq", "filter", "siblings"):
                out = [y for n in xs for y in select(n, x)] if name == "find" else [y for n in xs for y in n.kids if y.tag not in "#?" and (x is None or matches(y, x))] if name == "children" else \
                    [n.up for n in xs if n.up] if name == "parent" else xs[:1] if name == "first" else xs[-1:] if name == "last" else xs[x:x + 1] if name == "eq" and isinstance(x, int) else [y for n in xs for y in [self.dom_call(n, "closest", a, node, env)] if y] if name == "closest" else xs
                return Obj("", {"*items": out}, "jq")
            return o
        return Native(run)


DOM_CALLS = {"appendChild", "append", "prepend", "replaceChildren", "insertBefore", "insertAdjacentHTML", "insertAdjacentElement", "remove", "removeChild", "replaceWith", "setAttribute", "getAttribute", "hasAttribute", "removeAttribute", "toggleAttribute",
             "addEventListener", "removeEventListener", "querySelector", "querySelectorAll", "getElementsByClassName", "getElementsByTagName", "closest", "matches", "contains", "click", "submit", "reset", "focus", "blur", "select", "scrollIntoView", "scrollTo", "getBoundingClientRect",
             "getContext", "cloneNode", "play", "pause", "load", "checkValidity", "reportValidity", "setCustomValidity", "animate", "showModal", "show", "close", "requestFullscreen", "hasChildNodes", "normalize", "setSelectionRange", "dispatchEvent"}
