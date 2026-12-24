"""Web wiring: server routes, pages, and the client code that calls them.

`extract` runs once per file while its IR is in memory and returns plain data (cached with the facts).
`connect` runs after linking: it joins router prefixes across files, matches `fetch("/api/users/1")` with
`@app.get("/users/{id}")`, and adds an "http" edge - which is how a call graph can cross from the browser
to the server, even when the two are written in different languages.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .. import ir
from . import serve

VERBS = {"get", "post", "put", "delete", "patch", "head", "options"}
CLIENT_NAMES = re.compile(r"(^|\.)(axios\w*|requests|httpx|http|https|api\w*|client|\w*Client|\w*[aA]pi|ky|got|superagent|session|\$http|instance|\w*Instance|test_client)$")
SERVER_NAMES = re.compile(r"(app|router|server|api|route|routes|\w*Router|\w*Routes|fastify|\w*_router|bp|\w*_bp|blueprint|\w*_blueprint|fastapi_app)$")
FETCHERS = re.compile(r"^(fetch|\w*[fF]etch(er|Json|JSON|Api|API|With\w+)?|use(SWR|Fetch)|request|\w*Request|ky|got|apiCall|callApi|axios|urlopen|\w*[aA]pi(Get|Post|Put|Delete|Patch))$")
NAVIGATE = {"push", "replace", "navigate", "redirect", "permanentRedirect", "Navigate", "prefetch"}


# ------------------------------------------------------------------ per file

class Extractor:
    def __init__(self, file: ir.FileIR, names):
        self.file, self.names = file, names
        self.out = {"routes": [], "mounts": [], "prefixes": {}, "calls": [], "pages": [], "links": [], "bases": {}}
        self.values: dict = {}                       # binding -> the one expression it is set to
        self.lang = file.lang
        self.more = serve.Go(self) if file.lang == "go" else serve.Rust(self) if file.lang == "rust" else None      # they wire their servers in their own ways

    def run(self) -> dict:
        many = set()
        for n in ir.walk(self.file.body):
            if isinstance(n, ir.Assign) and n.op == "=" and len(n.targets) == 1 and isinstance(n.targets[0], ir.Name) and n.value is not None:
                b = self.bid(n.targets[0])
                many.add(b) if b in self.values else self.values.__setitem__(b, n.value)
        for b in many:
            self.values.pop(b)
        self.wrappers = self.find_wrappers()
        self.visit(self.file.body, f"{self.file.path}::", "")
        return {k: v for k, v in self.out.items() if v}

    def find_wrappers(self) -> set:
        """Functions in this file that send a request to an address made from their first parameter:
        `const req = (path, init) => fetch(`${BASE}${path}`, init)`. A call `req("/api/sessions", {method: "POST"})` is then a
        request too. Most clients have one; without this every request sent through it is missed."""
        out = set()
        self.inner = set()                                 # the fetch inside a wrapper is the wrapper's, not a request of its own
        for n in ir.walk(self.file.body):
            fn, name = None, ""
            if isinstance(n, ir.Function) and n.name and not n.name.startswith("{"):
                fn, name = n, n.name
            elif isinstance(n, ir.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ir.Name) and isinstance(n.value, ir.Lambda):
                fn, name = n.value.fn, n.targets[0].id
            if fn is None or not fn.params or FETCHERS.match(name):
                continue
            first = fn.params[0].name
            if not first or first in ("self", "this", "{...}"):
                continue
            for x in ir.walk(fn.body):
                if isinstance(x, ir.Call) and x.args and FETCHERS.match(ir.dotted(x.fn).split(".")[-1] or ""):
                    inside = list(ir.walk(x.args[0]))
                    # the parameter must be the path itself: `/api/notes/${id}` has its own path and is a request, not a wrapper
                    texts = [y.value for y in inside if isinstance(y, ir.Const) and isinstance(y.value, str)]
                    texts += [t for y in inside if isinstance(y, ir.Template) for t in y.parts if isinstance(t, str)]
                    fixed = any(re.search(r"/[A-Za-z]", t) for t in texts)
                    if not fixed and any(isinstance(y, ir.Name) and y.id == first for y in inside):
                        out.add(name)
                        self.inner.add(tuple(x.span))
        return out

    def bid(self, n):
        return self.names.at.get((n.span[0], n.span[1]))

    def ref(self, e):
        if isinstance(e, ir.Name):
            b = self.bid(e)
            return self.names.bindings[b].ref if b is not None else None
        if isinstance(e, ir.Attr):
            return ("attr", self.ref(e.obj), e.name)
        if isinstance(e, ir.Lambda):
            return ("sym", e.fn.sid) if e.fn.sid else None
        if self.more is not None and isinstance(e, ir.Call):
            return ("pick", tuple(self.ref(x) for x in (*reversed(e.args), e.fn) if not isinstance(x, ir.Const)))      # auth(h) is h, but makeHandler(db) is what makeHandler gives back
        if isinstance(e, ir.Call) and e.args:
            inner = e.args[-1]                        # asyncHandler(fn), upload(fn), lazy(...)
            return self.ref(inner)
        return None

    def text(self, e, depth=0):
        """The address an expression builds, with {name} for the parts only known when it runs."""
        if depth > 5 or e is None:
            return None
        if isinstance(e, ir.Const):
            return e.value if isinstance(e.value, str) else None
        if isinstance(e, ir.Template):
            return "".join(p if isinstance(p, str) else self.text(p, depth + 1) or "{%s}" % (ir.dotted(p).split(".")[-1] or "…") for p in e.parts)
        if isinstance(e, ir.Binary) and e.op == "+":
            a, b = self.text(e.left, depth + 1), self.text(e.right, depth + 1)
            if a is None and b is None:
                return None
            return (a if a is not None else "{%s}" % (ir.dotted(e.left).split(".")[-1] or "…")) + (b if b is not None else "{%s}" % (ir.dotted(e.right).split(".")[-1] or "…"))
        if isinstance(e, ir.Name):
            v = self.values.get(self.bid(e))
            return self.text(v, depth + 1) if v is not None else None
        if isinstance(e, ir.Binary) and e.op in ("or", "??"):
            return self.text(e.right, depth + 1) if self.text(e.left, depth + 1) is None else self.text(e.left, depth + 1)
        if isinstance(e, ir.Call) and e.is_new and ir.dotted(e.fn) in ("URL", "Request") and e.args:
            return self.text(e.args[0], depth + 1)
        if isinstance(e, ir.Cast):
            return self.text(e.x, depth + 1)
        if self.more is not None and isinstance(e, ir.Call):
            return self.more.text(e, depth)
        return None

    # ------------------------------------------------------------------ walking

    def visit(self, n, owner, prefix):
        if isinstance(n, list):
            for x in n:
                self.visit(x, owner, prefix)
            return
        if isinstance(n, ir.Function):
            self.decorated(n, prefix) if self.more is None else self.more.function(n)
            owner = n.sid or owner
        elif isinstance(n, ir.Class):
            prefix = self.java_prefix(n)
        elif isinstance(n, ir.Assign):
            self.assign(n) if self.more is None else self.more.assign(n)
        elif isinstance(n, ir.Call):
            self.call(n, owner) if self.more is None else self.more.call(n, owner)
        elif isinstance(n, ir.JSX):
            self.jsx(n, owner)
            return
        for c in ir.children(n):
            self.visit(c, owner, prefix)

    def java_prefix(self, c):
        for d in c.decorators:
            if isinstance(d, ir.Call) and ir.dotted(d.fn) == "RequestMapping":
                return (self.annotation_paths(d) or [""])[0]
        return ""

    def annotation_paths(self, d):
        vals = [*d.args, *(v for k, v in d.kwargs if k in ("value", "path"))]
        out = []
        for v in vals:
            out += [self.text(x) for x in (v.items if isinstance(v, ir.ListLit) else [v])]
        return [x for x in out if x is not None]

    def decorated(self, fn, prefix):
        for d in fn.decorators:
            call = d if isinstance(d, ir.Call) else None
            f = d.fn if call else d
            if self.lang == "java":
                m = re.fullmatch(r"(Get|Post|Put|Delete|Patch|Request)Mapping", ir.dotted(f))
                if m:
                    method = m[1].upper() if m[1] != "Request" else next((ir.dotted(v).split(".")[-1] for k, v in (call.kwargs if call else []) if k == "method"), "ANY")
                    for p in (self.annotation_paths(call) if call else []) or [""]:
                        self.route(method, prefix + p, None, ("sym", fn.sid), d.span, "Spring")
            elif call and isinstance(f, ir.Attr) and f.name in VERBS | {"route", "websocket", "api_route"}:
                p = self.text(call.args[0]) if call.args else next((self.text(v) for k, v in call.kwargs if k in ("path", "rule")), None)
                if p is None or not (p.startswith("/") or p == ""):
                    continue
                methods = [f.name.upper()] if f.name in VERBS else ["WS"] if f.name == "websocket" else None
                if methods is None:
                    ms = next((v for k, v in call.kwargs if k == "methods"), None)
                    methods = [x.value for x in ms.items if isinstance(x, ir.Const)] if isinstance(ms, (ir.ListLit, ir.TupleLit, ir.SetLit)) else ["GET"]
                for m in methods:
                    self.route(m, p, f.obj, ("sym", fn.sid), d.span, "Flask" if f.name == "route" else "FastAPI")

    def route(self, method, path, on, handler, span, framework, middle=()):
        self.out["routes"].append((method, path, self.node_key(on), handler, span, framework, list(middle)))

    def node_key(self, e):
        """Which router object is this? Identified by the variable it lives in."""
        if e is None:
            return None
        if isinstance(e, ir.Name):
            b = self.bid(e)
            bind = self.names.bindings[b] if b is not None else None
            if bind is not None and bind.kind == "import":
                return ("ref", bind.ref)
            if self.more is not None and bind is not None and not bind.owner.endswith("::"):
                return self.more.params.get(b) or ("var", self.file.path, f"{e.id}@{b}")       # one function's `r` is not the next one's
            return ("var", self.file.path, e.id)
        if isinstance(e, ir.Attr):
            r = self.ref(e)
            return ("ref", r) if r and r[1] is not None else ("var", self.file.path, ir.dotted(e))
        return None

    def assign(self, s):
        v = s.value.x if isinstance(s.value, ir.Await) else s.value
        if not isinstance(v, ir.Call) or not s.targets or not isinstance(s.targets[0], (ir.Name, ir.Attr)):
            return
        leaf = (v.fn.name if isinstance(v.fn, ir.Attr) else ir.dotted(v.fn))
        kw = dict((k, x) for k, x in v.kwargs if k)
        if leaf in ("APIRouter", "Blueprint", "Router", "Namespace"):
            p = self.text(kw.get("prefix") or kw.get("url_prefix"))
            if p:
                self.out["prefixes"][ir.dotted(s.targets[0])] = p
        if leaf == "create" and ir.dotted(v.fn).startswith("axios") and v.args and isinstance(v.args[0], ir.DictLit):
            base = next((self.text(x) for k, x in v.args[0].items if isinstance(k, ir.Const) and k.value == "baseURL"), None)
            self.out["bases"][ir.dotted(s.targets[0])] = base or ""

    def call(self, c, owner):
        f = c.fn
        leaf = f.name if isinstance(f, ir.Attr) else f.id if isinstance(f, ir.Name) else ""
        obj = ir.dotted(f.obj) if isinstance(f, ir.Attr) else ""
        kw = dict((k, v) for k, v in c.kwargs if k)
        a = c.args
        js = self.lang in ("javascript", "typescript")
        if leaf in ("include_router", "register_blueprint", "mount") and a and not js:
            p = self.text(kw.get("prefix") or kw.get("url_prefix")) or ""
            child = a[0]
            if leaf == "mount":
                p, child = self.text(a[0]) or "", a[1] if len(a) > 1 else None
            self.out["mounts"].append((self.node_key(f.obj), self.node_key(child), p))
        elif leaf in ("path", "re_path", "url") and self.lang == "python" and isinstance(f, ir.Name) and len(a) >= 2 and self.file.path.endswith("urls.py"):
            p = self.text(a[0])
            if p is not None:
                if isinstance(a[1], ir.Call) and ir.dotted(a[1].fn) == "include":
                    t = self.text(a[1].args[0]) if a[1].args else None
                    if t:
                        self.out["mounts"].append((("urls", self.file.path), ("urlmod", t), "/" + p))
                else:
                    h = a[1].fn.obj if isinstance(a[1], ir.Call) and isinstance(a[1].fn, ir.Attr) and a[1].fn.name == "as_view" else a[1]
                    self.out["routes"].append(("ANY", "/" + p.strip("^$"), ("urls", self.file.path), self.ref(h), c.span, "Django", []))
        elif js and leaf == "use" and a and SERVER_NAMES.search(obj):
            p = self.text(a[0])
            for x in a[1:] if p is not None else a:
                if isinstance(x, (ir.Name, ir.Attr)) or isinstance(x, ir.Call) and ir.dotted(x.fn) == "require":
                    key = self.node_key(x) if not isinstance(x, ir.Call) else ("ref", ("imp", 0, self.text(x.args[0]) or "", "*cjs"))
                    self.out["mounts"].append((self.node_key(f.obj), key, p or ""))
        elif js and leaf in VERBS | {"all"} and len(a) >= 2 and self.server_like(f, a):
            h = a[-1]
            self.route("ANY" if leaf == "all" else leaf.upper(), self.text(a[0]), f.obj, self.ref(h), c.span, "Express", [ir.dotted(x.fn if isinstance(x, ir.Call) else x) for x in a[1:-1] if not isinstance(x, ir.Lambda)])
        elif js and leaf in VERBS and isinstance(f.obj, ir.Call) if isinstance(f, ir.Attr) else False:
            base = f.obj                               # router.route("/x").get(list).post(create)
            while isinstance(base, ir.Call) and isinstance(base.fn, ir.Attr) and base.fn.name in VERBS:
                base = base.fn.obj
            if isinstance(base, ir.Call) and isinstance(base.fn, ir.Attr) and base.fn.name == "route" and base.args and a:
                p = self.text(base.args[0])
                if p is not None:
                    self.route(leaf.upper(), p, base.fn.obj, self.ref(a[-1]), f.name_span, "Express", [ir.dotted(x.fn if isinstance(x, ir.Call) else x) for x in a[:-1] if not isinstance(x, ir.Lambda)])
        elif leaf in ("createBrowserRouter", "createHashRouter", "useRoutes") and a and isinstance(a[0], ir.ListLit):
            self.route_objects(a[0], "")
        elif leaf in NAVIGATE and a and (isinstance(f, ir.Name) or re.search(r"(router|navigate|navigation|history|location|[rR]outer)$", obj)):
            p = self.text(a[0])
            if p and p.startswith("/") and js:
                self.out["links"].append((owner, p, c.span))
        else:
            self.client(c, f, leaf, obj, kw, owner, js)

    def server_like(self, f, a):
        p = self.text(a[0])
        if p is None or not (p.startswith("/") or p == "*") or not isinstance(f, ir.Attr):
            return False
        last = a[-1]
        if not isinstance(last, (ir.Lambda, ir.Name, ir.Attr, ir.Call)):
            return False
        if isinstance(f.obj, ir.Name):
            v = self.values.get(self.bid(f.obj))
            if isinstance(v, ir.Call):
                made = ir.dotted(v.fn).split(".")[-1]
                if made in ("express", "Router", "fastify", "Fastify", "Hono", "Koa"):
                    return True
                if made == "create":
                    return False
        return bool(SERVER_NAMES.search(ir.dotted(f.obj))) and (isinstance(last, ir.Lambda) and len(last.fn.params) >= 1 or isinstance(last, (ir.Name, ir.Attr, ir.Call)) and "axios" not in ir.dotted(f.obj))

    def client(self, c, f, leaf, obj, kw, owner, js):
        if tuple(c.span) in getattr(self, "inner", ()):
            return
        a, method, url = c.args, None, None
        opts = next((x for x in a if isinstance(x, ir.DictLit)), None)
        o = {str(k.value): v for k, v in opts.items if isinstance(k, ir.Const)} if opts is not None else {}
        if isinstance(f, ir.Attr) and leaf in VERBS and (CLIENT_NAMES.search(obj) or obj in self.out["bases"]):
            url, method = self.text(a[0] if a else kw.get("url")), leaf.upper()
        elif FETCHERS.match(leaf) and (isinstance(f, ir.Name) or obj in ("window", "globalThis", "this", "self", "request", "urllib.request", "requests", "httpx", "axios", "api")):
            first = a[0] if a else None
            if isinstance(first, ir.DictLit):
                url = self.text(o.get("url"))
            elif leaf == "request" and len(a) >= 2 and isinstance(a[0], ir.Const) and str(a[0].value).lower() in VERBS:
                method, url = str(a[0].value).upper(), self.text(a[1])
            else:
                url = self.text(first)
            method = method or self.text(o.get("method") or kw.get("method")) or next((x.value for x in a[1:] if isinstance(x, ir.Const) and str(x.value).lower() in VERBS), None) or "GET"
        elif isinstance(f, ir.Name) and leaf in self.wrappers and a:
            url = self.text(a[0])
            m = self.text(o.get("method")) if o else None
            method = m or next((x.value for x in a[1:] if isinstance(x, ir.Const) and str(x.value).lower() in VERBS), None) or "GET"
        if not url or not re.match(r"(https?://|/|\{)", url) or len(url) < 2:
            return
        self.out["calls"].append((owner, str(method).upper(), url, c.span, obj.split(".")[0] if obj else ""))

    # -------------------------------------------------------------------- pages

    def jsx(self, n, owner, base=""):
        at = {k: v for k, v, _ in n.attrs if k}
        inner = base
        if n.tag in ("Route", "PrivateRoute", "ProtectedRoute"):
            p = self.text(at.get("path"))
            index = "index" in at
            inner = join(base, p or "")
            el = at.get("element") or at.get("component") or at.get("Component") or at.get("render")
            comp = self.component(el)
            if comp is None and not p and not index:
                comp = None
            if comp is not None and (p is not None or index):
                self.out["pages"].append((inner or "/", comp[0], comp[1], n.span))
        elif n.tag in ("Link", "NavLink", "a", "Navigate", "Redirect"):
            p = self.text(at.get("to") or at.get("href"))
            if p and p.startswith("/") and not p.startswith("//"):
                self.out["links"].append((owner, p, n.span))
        for _, v, _ in n.attrs:
            if v is not None:
                self.visit(v, owner, "")
        for c in n.children:
            if isinstance(c, ir.JSX):
                self.jsx(c, owner, inner)
            else:
                self.visit(c, owner, "")

    def component(self, el):
        """The page component inside element={<Guard><Page/></Guard>}: the innermost one that is ours."""
        if el is None:
            return None
        if isinstance(el, (ir.Name, ir.Attr)):
            return self.ref(el), ir.dotted(el)
        best = None
        for x in ir.walk(el):
            if isinstance(x, ir.JSX) and x.tag_expr is not None and x.tag not in ("Navigate", "Suspense", "React.Suspense", "Redirect"):
                r = self.ref(x.tag_expr)
                if r is not None:
                    best = (r, x.tag)
                    if not re.search(r"(Route|Guard|Provider|Layout|Auth|Protected|Boundary|Private)", x.tag):
                        return best
        return best

    def route_objects(self, lst, base):
        for it in lst.items:
            if not isinstance(it, ir.DictLit):
                continue
            o = {str(k.value): v for k, v in it.items if isinstance(k, ir.Const)}
            p = join(base, self.text(o.get("path")) or "")
            comp = self.component(o.get("element") or o.get("Component"))
            if comp is not None and ("path" in o or "index" in o):
                self.out["pages"].append((p or "/", comp[0], comp[1], it.span))
            if isinstance(o.get("children"), ir.ListLit):
                self.route_objects(o["children"], p)


def extract(file, names) -> dict:
    return Extractor(file, names).run()


def join(a, b):
    if b.startswith("/") and a in ("", "/"):
        return b
    return "/" + "/".join(x for x in (a.strip("/"), b.strip("/")) if x) if (a or b) else ""


# ------------------------------------------------------------- whole repository

@dataclass
class Route:
    method: str
    path: str
    handler: str             # symbol id, "" if unknown
    file: str
    span: tuple
    framework: str
    middle: list = field(default_factory=list)
    callers: list = field(default_factory=list)      # {sid, path, span, url, conf}


@dataclass
class Page:
    path: str
    component: str           # symbol id
    file: str
    span: tuple
    kind: str                # next router html
    layouts: list = field(default_factory=list)


class Web:
    def __init__(self):
        self.routes: list[Route] = []
        self.pages: list[Page] = []
        self.calls: list = []            # {sid, path, span, method, url, route: index | None}
        self.links: list = []            # {sid, path, span, url}


def connect(project):
    web = project.web = Web()
    lk = project.linker
    facts = {p: f for p, f in project.facts.items() if f.web}

    def target(ref, path):
        if ref and ref[0] == "pick":
            return next((t for t in (target(r, path) for r in ref[1]) if t and lk.symbols[t].kind in ("function", "method")), "")
        t = lk.resolve(ref, path) if ref else None
        return t[1] if t and t[0] in ("fn", "class", "inst") else ""

    def router_id(key, path, depth=0):
        """One identity for a router, whichever file mentions it."""
        if key is None:
            return None
        if key[0] == "var":
            return (key[1], key[2])
        if key[0] == "ref":
            t = follow_var(lk, key[1], path)
            return t
        if key[0] == "made" and depth < 5:                       # r.Mount("/admin", adminRouter()): the router that function gives back
            s = target(key[1], path)
            at = lk.symbols[s].path if s else ""
            made = lk.facts[at].web.get("gives", {}).get(s) if at else None
            return router_id(made, at, depth + 1)
        if key[0] == "arg":                                      # register(r): what `r` is called in there
            s = target(key[1], path)
            return ("param", s, key[2]) if s else None
        if key[0] == "hand":
            s = target(key[1], path)
            return ("handler", s) if s else None
        if key[0] == "urlmod":
            m = lk.module(0, key[1], path, "python")
            return ("urls", m[1]) if m[0] == "module" else None
        return key

    parents = defaultdict(list)
    prefix = {}
    for p, f in facts.items():
        for name, pre in f.web.get("prefixes", {}).items():
            prefix[(p, name)] = pre
        for parent, child, pre in f.web.get("mounts", ()):
            c = router_id(child, p)
            if c is not None:
                parents[c].append((router_id(parent, p), pre))

    def full(rid, seen=()):
        own = prefix.get(rid, "")
        ups = [u for u in parents.get(rid, ()) if u[0] not in seen and u[0] != rid]
        if not ups:
            return [own]
        return [join(join(a, pre), own) if (a or pre or own) else "" for up, pre in ups[:3] for a in full(up, (*seen, rid))]

    for p, f in facts.items():
        for method, path, on, handler, span, fw, middle in f.web.get("routes", ()):
            for pre in full(router_id(on, p)) if on else [""]:
                web.routes.append(Route(method, join(pre, path) or "/", target(handler, p) or (handler[1] if handler and handler[0] == "sym" else ""), p, span, fw, middle))
    _next_files(project, web)
    _expo_files(project, web)
    for p, f in facts.items():
        for path, ref, name, span in f.web.get("pages", ()):
            c = target(ref, p)
            if c:
                web.pages.append(Page(re.sub(r"\*$", "*", path), c, p, span, "router"))
        for owner, url, span in f.web.get("links", ()):
            web.links.append({"sid": owner, "path": p, "span": span, "url": url})
    web.routes.sort(key=lambda r: (r.path, r.method))
    web.pages.sort(key=lambda r: r.path)

    table = [(segments(r.path), r) for r in web.routes]
    for p, f in facts.items():
        for owner, method, url, span, via in f.web.get("calls", ()):
            base = base_of(lk, project, p, via)
            segs, known = client_segments(url)
            best, score = None, 0
            for i, (rs, r) in enumerate(table):
                s = match(segs, rs, known, base)
                if s and r.method in (method, "ANY"):
                    s += kin(p, r.file) if s >= 20 else 0          # only lifts a match that is already plausible
                    if s > score:
                        best, score = i, s
            external = re.match(r"https?://(?!localhost|127\.|0\.0\.0\.0|\{)", url)
            if external and best is not None and score < 100:
                best = None
            web.calls.append({"sid": owner, "path": p, "span": span, "method": method, "url": url, "route": best})
            if best is not None:
                r = web.routes[best]
                conf = 1 if score >= 50 else 0
                r.callers.append({"sid": owner, "path": p, "span": span, "url": url, "conf": conf})
                if r.handler and r.handler != owner:
                    lk.add_edge(_edge(owner, r.handler, conf, span, f"{method} {r.path}"))


def _edge(src, dst, conf, span, name):
    from .link import Edge
    return Edge(src, dst, "http", conf, span, name)


def follow_var(lk, ref, path, depth=0):
    """("imp", ...) -> (file, variable) where the router object was created."""
    if ref is None or depth > 6 or ref[0] not in ("imp", "attr"):
        return (ref[1].split("::")[0], ref[1].split("::")[1]) if ref and ref[0] == "sym" else None
    if ref[0] == "attr":
        base = lk.resolve(ref[1], path) if ref[1] else None
        if base and base[0] == "module":
            return (base[1], ref[2])
        if base and base[0] == "inst":                           # s.router: the same one in every method
            return (base[1], ref[2])
        return None
    _, level, module, name = ref
    m = lk.module(level, module, path, lk.facts[path].lang)
    if m[0] == "dir":
        return None
    if m[0] != "module":
        return None
    f = lk.facts[m[1]]
    if f.lang == "python":
        inner = f.top.get(name)
        if inner and inner[0] == "imp":
            return follow_var(lk, inner, m[1], depth + 1)
        return (m[1], name)
    if name in ("default", "*cjs"):
        e = f.exports.get("default")
        if isinstance(e, str):
            inner = f.top.get(e)
            return follow_var(lk, inner, m[1], depth + 1) or (m[1], e) if inner and inner[0] == "imp" else (m[1], e)
        return None
    e = f.exports.get(name)
    if isinstance(e, tuple):
        return follow_var(lk, ("imp", 0, e[0], e[1]), m[1], depth + 1)
    return (m[1], e or name)


def _next_files(project, web):
    """Next.js: the folder structure *is* the routing table."""
    files = set(project.facts)
    for p, f in project.facts.items():
        m = re.match(r"(?:(.*)/)?app/(.*/)?(route|page)\.(tsx|jsx|ts|js)$", p)
        if m and f.lang in ("javascript", "typescript"):
            segs = [s for s in (m[2] or "").split("/") if s and not (s.startswith("(") and s.endswith(")")) and not s.startswith("@")]
            url = "/" + "/".join(segs)
            if m[3] == "route":
                for verb in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    local = f.exports.get(verb)
                    if local:
                        t = project.linker.member_of_module(("module", p), verb, 0)
                        sid = t[1] if t and t[0] == "fn" else f"{p}::"
                        s = project.linker.symbols.get(sid)
                        web.routes.append(Route(verb, url, sid, p, s.name_span if s else (1, 0, 1, 0), "Next.js"))
            else:
                t = project.linker.member_of_module(("module", p), "default", 0)
                if t and t[0] == "fn":
                    folder, layouts = p.rsplit("/", 1)[0] if "/" in p else "", []
                    while True:
                        for e in ("tsx", "jsx", "js", "ts"):
                            lp = (folder + "/" if folder else "") + "layout." + e
                            if lp in files:
                                lt = project.linker.member_of_module(("module", lp), "default", 0)
                                if lt and lt[0] == "fn":
                                    layouts.insert(0, lt[1])
                        if folder.split("/")[-1] == "app" or not folder:
                            break
                        folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
                    web.pages.append(Page(url, t[1], p, project.linker.symbols[t[1]].name_span, "next", layouts))
            continue
        m = re.match(r"(?:(.*)/)?(?:src/)?pages/(.*)\.(tsx|jsx|ts|js)$", p)
        if m and any(x.endswith(("next.config.js", "next.config.ts", "next.config.mjs")) for x, _ in project.files):
            name = re.sub(r"(^|/)index$", "", m[2])
            t = project.linker.member_of_module(("module", p), "default", 0)
            if not t or t[0] != "fn" or name.startswith("_"):
                continue
            if name.startswith("api"):
                web.routes.append(Route("ANY", "/" + name, t[1], p, (1, 0, 1, 0), "Next.js"))
            else:
                web.pages.append(Page("/" + name, t[1], p, (1, 0, 1, 0), "next"))


def _expo_files(project, web):
    """Expo Router: the same idea for phone screens. app/(tabs)/home.tsx is the screen /home."""
    roots = []
    for folder, m in project.manifests.items():
        if "expo-router" in (m.get("dependencies") or {}):
            base = folder + "/" if folder else ""
            roots += [base + a for a in ("app/", "src/app/") if any(p.startswith(base + a) for p in project.facts)][:1]
    for root in roots:
        for p, f in project.facts.items():
            m = re.match(r"(.*)\.(tsx|jsx|ts|js)$", p[len(root):]) if p.startswith(root) else None
            if not m or m[1].split("/")[-1].startswith(("_", "+")) or ".test" in m[1]:
                continue
            t = project.linker.member_of_module(("module", p), "default", 0)
            if not t or t[0] != "fn":
                continue
            layouts, parts = [], m[1].split("/")[:-1]
            for i in range(len(parts) + 1):
                for e in ("tsx", "jsx", "js", "ts"):
                    lp = root + "".join(x + "/" for x in parts[:i]) + "_layout." + e
                    lt = project.linker.member_of_module(("module", lp), "default", 0) if lp in project.facts else None
                    if lt and lt[0] == "fn":
                        layouts.append(lt[1])
            url = "/" + "/".join(s for s in m[1].split("/") if not re.fullmatch(r"\(.*\)", s) and s != "index")
            web.pages.append(Page(url, t[1], p, project.linker.symbols[t[1]].name_span, "expo", layouts))


def base_of(lk, project, path, via):
    """The baseURL of an axios instance used here."""
    f = project.facts[path]
    if not via or via not in f.top and via not in f.web.get("bases", {}):
        return None
    if via in f.web.get("bases", {}):
        return f.web["bases"][via]
    t = follow_var(lk, f.top.get(via), path)
    other = project.facts.get(t[0]) if t else None
    return other.web.get("bases", {}).get(t[1]) if other else None


def segments(path):
    out = []
    for s in path.split("?")[0].strip("/").split("/"):
        if s:
            rest = s.startswith(("[...", "[[...")) or s in ("*",) or ":path}" in s
            out.append("**" if rest else "*" if re.match(r"(:|\{|\[|<)", s) else s)
    return out


def client_segments(url):
    """-> (segments, does it start at the server's root?)"""
    u = url.split("?")[0].split("#")[0]
    known = u.startswith("/")
    m = re.match(r"https?://[^/]+", u)
    if m:
        u, known = u[m.end():], True
    elif u.startswith("{"):                              # ${API_BASE}/users
        u = u.split("}", 1)[1]
        known = False
    return ["*" if "{" in s else s for s in u.strip("/").split("/") if s], known


NAMELESS = {"src", "app", "apps", "lib", "libs", "api", "server", "client", "frontend", "backend", "web", "components", "pages",
            "routers", "routes", "services", "packages", "core", "common", "shared", "utils", "tests", "test", "main"}


def kin(caller: str, server_file: str) -> int:
    """A caller in frontend/src/lib/ultra/ most likely asks the server in ultra/: a client often adds a prefix the code
    cannot see (`${ULTRA_URL}/api/sessions`), which leaves the bare path matching another server exactly. A distinctive
    folder name shared by both files outweighs that."""
    a = {x.lower() for x in caller.split("/")[:-1]} - NAMELESS
    b = {x.lower() for x in server_file.split("/")[:-1]} - NAMELESS
    return 90 if a & b else 0


def match(client, server, known, base):
    """0 = no. Higher = better: exact paths beat shared endings, fixed words beat placeholders."""
    if base:
        b, _ = client_segments(base if base.startswith(("http", "/")) else "/" + base)
        r = aligned(b + client, server)
        if r:
            return 100 + r
    r = aligned(client, server)
    if r:
        return (100 if known else 60) + r
    if not client or not any(s != "*" for s in client):
        return 0
    if len(server) > len(client):                        # the base address probably holds the prefix
        r = aligned(client, server[len(server) - len(client):])
        if r and r >= 2 and not known:
            return 50 + r
        if r and r >= 2:
            return 20 + r
    if len(client) > len(server) and server and server[0] != "*":     # a proxy probably strips the prefix
        r = aligned(client[len(client) - len(server):], server)
        if r and r >= 2:
            return 10 + r
    return 0


def aligned(a, b):
    if b and b[-1] == "**" and len(a) >= len(b):
        a, b = a[:len(b) - 1], b[:-1]
    if len(a) != len(b):
        return 0
    score = 1
    for x, y in zip(a, b):
        if x == y and x != "*":
            score += 2
        elif y == "*" or x == "*":
            score += 0.5 if x == "*" else 0
        else:
            return 0
    return score
