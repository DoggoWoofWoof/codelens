"""How Go and Rust programs say which function answers which web address (part of routes.py).

    http.HandleFunc("GET /items", list)      v1 := r.Group("/v1"); v1.GET("/items", list)      r.Route("/items", func(r chi.Router) {...})
    Router::new().route("/items", get(list).post(add)).nest("/admin", admin())                  #[get("/items")] async fn list()

Each router object gets a key. `mounts` says that one router hangs below another, under which address. routes.connect puts
the full addresses together, across functions and files.
"""
from __future__ import annotations

import re

from .. import ir

VERBS = {"get", "post", "put", "delete", "patch", "head", "options"}
GO_WEB = [("github.com/gin-gonic/gin", "Gin"), ("github.com/labstack/echo", "Echo"), ("github.com/gofiber/fiber", "Fiber"), ("github.com/go-chi/chi", "chi"),
          ("github.com/gorilla/mux", "Gorilla"), ("github.com/julienschmidt/httprouter", "httprouter"), ("net/http", "net/http")]
RUST_WEB = [("axum", "axum"), ("actix_web", "Actix"), ("rocket", "Rocket")]
ROUTER_NAME = re.compile(r"^(r|e|g|s|rg|api|app|v\d|mux|engine|srv|server|group|base|root|public|private|auth\w*|admin|protected|\w*([rR]outer|[rR]outes|[gG]roup|[mM]ux|[eE]ngine|[aA]pp))$")
MAKES = {"NewRouter", "NewServeMux", "New", "Default", "NewMux"}


class Wiring:
    def __init__(self, x):
        self.x = x                                   # the Extractor: names, text(), ref(), node_key(), out
        self.params: dict = {}                       # binding of a parameter -> its key
        self.done: set = set()                       # calls that were read as part of a bigger one
        self.out = x.out
        names = [i.module for i in ir.walk(x.file.body) if isinstance(i, ir.Import)]
        self.web = next((label for mod, label in self.known if any(n.replace("::", "/").startswith(mod) for n in names)), "")

    def function(self, fn):
        for i, p in enumerate(q for q in fn.params if q.kind != "self"):
            b = self.x.bid(p.target) if isinstance(p.target, ir.Name) else None
            if b is not None and fn.sid:
                self.params[b] = ("param", fn.sid, i)

    def key_at(self, e):
        return ("var", self.x.file.path, f"at {e.span[0]}:{e.span[1]}")

    def mount(self, parent, child, prefix=""):
        if parent is not None and child is not None and parent != child:
            self.out["mounts"].append((parent, child, prefix))

    def given(self, fn, key):
        if key is not None and fn.sid:
            self.out.setdefault("gives", {})[fn.sid] = key


class Go(Wiring):
    known = GO_WEB

    def text(self, e, depth=0):
        if ir.dotted(e.fn) == "fmt.Sprintf" and e.args and isinstance(e.args[0], ir.Const) and isinstance(e.args[0].value, str):
            rest = iter(e.args[1:])
            return re.sub(r"%[-+#0-9.]*[a-zA-Z]", lambda m: self.filled(next(rest, None), depth), e.args[0].value)
        return None

    def filled(self, e, depth):
        return self.x.text(e, depth + 1) or "{%s}" % (ir.dotted(e).split(".")[-1] if isinstance(e, (ir.Name, ir.Attr)) else "…")

    def function(self, fn):
        super().function(fn)
        if self.web:
            for s in ir.walk(fn.body, into_functions=False):
                if isinstance(s, ir.Return) and s.x is not None:
                    e = s.x.items[0] if isinstance(s.x, ir.TupleLit) and s.x.items else s.x
                    v = self.x.values.get(self.x.bid(e)) if isinstance(e, ir.Name) else e if isinstance(e, ir.Call) else None
                    if isinstance(v, ir.Call) and isinstance(v.fn, ir.Attr) and v.fn.name in MAKES:
                        self.given(fn, self.router(e))

    def router(self, e):
        """The key of the router an expression stands for; a chain like r.Group("/v1") or r.With(auth) makes a new one below it."""
        if isinstance(e, (ir.Name, ir.Attr)):
            return self.x.node_key(e)
        if isinstance(e, ir.Unary) and e.op == "&":
            return self.router(e.x)
        if not isinstance(e, ir.Call) or not isinstance(e.fn, ir.Attr):
            return None
        leaf, me = e.fn.name, self.key_at(e)
        if leaf in ("Group", "PathPrefix") and e.args and not isinstance(e.args[-1], ir.Lambda) and self.x.text(e.args[0]) is not None:
            if id(e) not in self.done:
                self.done.add(id(e))
                self.mount(self.router(e.fn.obj), me, self.x.text(e.args[0]))
            return me
        if leaf in ("Subrouter", "With", "Use", "Group", "StrictSlash", "Name"):
            return self.router(e.fn.obj)
        return me if leaf in MAKES else None

    def assign(self, s):
        v, to = s.value, s.targets[0] if s.targets else None
        if self.web and isinstance(v, ir.Call) and isinstance(v.fn, ir.Attr) and v.fn.name in ("Group", "Subrouter", "With", "PathPrefix") and isinstance(to, (ir.Name, ir.Attr)):
            self.mount(self.router(v), self.x.node_key(to))

    def call(self, c, owner):
        f, a, x = c.fn, c.args, self.x
        if not self.web or id(c) in self.done:
            return
        leaf = f.name if isinstance(f, ir.Attr) else f.id if isinstance(f, ir.Name) else ""
        obj = ir.dotted(f.obj) if isinstance(f, ir.Attr) else ""
        if leaf in ("Methods", "Name", "Queries", "Headers") and isinstance(f, ir.Attr):              # gorilla: r.HandleFunc("/x", h).Methods("GET")
            base, verbs = c, []
            while isinstance(base, ir.Call) and isinstance(base.fn, ir.Attr) and base.fn.name in ("Methods", "Name", "Queries", "Headers"):
                verbs += [v for v in map(self.verb, base.args) if v] if base.fn.name == "Methods" else []
                self.done.add(id(base))
                base = base.fn.obj
            if isinstance(base, ir.Call) and isinstance(base.fn, ir.Attr) and base.fn.name in ("HandleFunc", "Handle") and len(base.args) == 2:
                self.done.add(id(base))
                self.handle(base, verbs)
            return
        if isinstance(f, ir.Attr) and leaf in ("HandleFunc", "Handle") and len(a) == 2:
            return self.handle(c, [])
        if isinstance(f, ir.Attr) and leaf in ("Handle", "Handler", "HandlerFunc", "Method", "MethodFunc", "HandleFunc", "Add") and len(a) >= 3 and self.verb(a[0]):            # r.Method("GET", "/x", h)
            p = x.text(a[1])
            if p is not None and p.startswith("/"):
                x.route(self.verb(a[0]), p, f.obj, x.ref(a[-1]), c.span, self.web)
            return
        if not isinstance(f, ir.Attr):
            pass
        elif leaf in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "Any", "ANY") or leaf.lower() in VERBS and len(a) >= 2 or leaf in ("All", "Connect"):
            p = x.text(a[0]) if len(a) >= 2 else None
            if p is not None and (p.startswith("/") or p == "" and leaf.isupper()) and isinstance(a[-1], (ir.Lambda, ir.Name, ir.Attr, ir.Call)) and not (obj == "http" or obj.lower().endswith("client")):
                h = a[1] if self.web == "Echo" else a[-1]                   # echo has the extras after the handler, the others before it
                self.route(leaf.upper().replace("ALL", "ANY"), p, f.obj, h, c.span, [m for m in a[1:] if m is not h])
                return
        if isinstance(f, ir.Attr) and leaf in ("Route", "Group") and a and isinstance(a[-1], ir.Lambda) and a[-1].fn.params:      # chi: r.Route("/x", func(r chi.Router) {...})
            self.mount(self.router(f.obj), ("param", a[-1].fn.sid, 0), x.text(a[0]) or "" if len(a) > 1 else "")
            return
        if isinstance(f, ir.Attr) and leaf == "Mount" and len(a) == 2:
            p = x.text(a[0])
            self.mount(self.router(f.obj), self.child(a[1]), p or "")
            return
        if isinstance(f, (ir.Name, ir.Attr)) and a and leaf not in MAKES:                             # registerUsers(r.Group("/users"))
            for i, v in enumerate(a[:6]):
                v = v.x if isinstance(v, ir.Unary) and v.op == "&" else v
                if isinstance(v, (ir.Name, ir.Attr)) and ROUTER_NAME.match(ir.dotted(v).split(".")[-1]) or isinstance(v, ir.Call) and isinstance(v.fn, ir.Attr) and v.fn.name == "Group":
                    self.mount(self.router(v), ("arg", x.ref(f), i))
        self.client(c, leaf, obj, owner)

    def child(self, e):
        while isinstance(e, ir.Call) and ir.dotted(e.fn) in ("http.StripPrefix", "http.HandlerFunc", "http.Handler") and e.args:
            e = e.args[-1]
        if isinstance(e, ir.Call):
            return self.router(e) or ("made", self.x.ref(e.fn))
        return self.x.node_key(e)

    def is_router(self, e):
        v = self.x.values.get(self.x.bid(e)) if isinstance(e, ir.Name) else None
        return isinstance(v, ir.Call) and isinstance(v.fn, ir.Attr) and v.fn.name in MAKES and v.fn.name != "New"

    def handle(self, c, verbs):
        p = self.x.text(c.args[0])
        if p is None:
            return
        m = re.match(r"([A-Z]+)\s+(.*)", p)                                 # since Go 1.22: "GET /items/{id}"
        if m:
            verbs, p = [m[1]], m[2]
        p = p if p.startswith("/") else "/" + p.partition("/")[2]
        on, h = c.fn.obj if isinstance(c.fn, ir.Attr) and ir.dotted(c.fn.obj) != "http" else None, c.args[1]
        inner = h
        while isinstance(inner, ir.Call) and ir.dotted(inner.fn) == "http.StripPrefix" and len(inner.args) == 2:
            inner = inner.args[1]
        if self.is_router(inner):
            self.mount(self.router(on) if on is not None else ("var", self.x.file.path, "http"), self.x.node_key(inner), p.rstrip("/") if inner is not h else "")
            return
        for v in verbs or ["ANY"]:
            self.route(v, p.replace("{$}", "") + ("*" if p.endswith("/") and len(p) > 1 and "net/http" == self.web else ""), on, h, c.span, [])

    def route(self, verb, path, on, handler, span, middle):
        key = self.router(on) if on is not None else None
        self.out["routes"].append((verb, path, key, self.x.ref(handler), span, self.web, [ir.dotted(m.fn if isinstance(m, ir.Call) else m) for m in middle if isinstance(m, (ir.Call, ir.Name, ir.Attr))]))

    def verb(self, e):
        t = e.value if isinstance(e, ir.Const) else re.sub(r"^http\.Method", "", ir.dotted(e))
        return t.upper() if isinstance(t, str) and t.lower() in VERBS else None

    def client(self, c, leaf, obj, owner):
        a, x = c.args, self.x
        method = url = None
        if leaf in ("NewRequest", "NewRequestWithContext") and len(a) >= 3:
            k = 1 if leaf.endswith("Context") else 0
            method, url = self.verb(a[k]) or "GET", x.text(a[k + 1])
        elif leaf in ("Get", "Post", "PostForm", "Head") and a and (obj == "http" or obj.lower().endswith("client")):
            method, url = leaf.replace("Form", "").upper(), x.text(a[0])
        if url and re.match(r"(https?://|/|\{)", url) and len(url) > 1:
            self.out["calls"].append((owner, method, url, c.span, ""))


class Rust(Wiring):
    known = RUST_WEB

    def text(self, e, depth=0):
        if ir.dotted(e.fn) == "format!" and e.args:
            return self.x.text(e.args[0], depth + 1)
        return self.x.text(e.fn.obj, depth + 1) if isinstance(e.fn, ir.Attr) and e.fn.name in ("to_string", "to_owned", "into") and not e.args else None

    def function(self, fn):
        super().function(fn)
        for d in fn.decorators if self.web else ():                         # #[get("/items/{id}")]
            leaf = ir.dotted(d.fn).split(".")[-1] if isinstance(d, ir.Call) else ""
            if leaf in VERBS | {"route"} and d.args:
                p = self.x.text(d.args[0])
                verbs = [leaf.upper()] if leaf in VERBS else [str(v.value) for k, v in d.kwargs if k == "method" and isinstance(v, ir.Const)] or ["ANY"]
                for v in verbs if p is not None else ():
                    self.out["routes"].append((v, p, ("hand", ("sym", fn.sid)), ("sym", fn.sid), d.span, self.web, []))
        last = fn.body[-1] if fn.body and self.web else None
        if isinstance(last, ir.Return) and isinstance(last.x, (ir.Call, ir.Name)):
            self.given(fn, self.router(last.x))

    def root(self, e):
        """Router::new().route(...).layer(...) -> where the chain begins"""
        while isinstance(e, ir.Call) and isinstance(e.fn, ir.Attr) and (isinstance(e.fn.obj, ir.Call) or e.fn.name in ("route", "nest", "merge", "layer", "with_state", "fallback", "service", "mount")):
            e = e.fn.obj
        return e

    def router(self, e):
        b = self.root(e)
        if isinstance(b, ir.Name):
            return self.x.node_key(b)
        if isinstance(b, ir.Call) and ir.dotted(b.fn).split(".")[-1] in ("new", "scope", "build", "default"):
            if ir.dotted(b.fn).split(".")[-1] == "scope" and b.args and id(b) not in self.done:
                self.done.add(id(b))
                self.mount(("var", self.x.file.path, f"above {b.span[0]}:{b.span[1]}"), self.key_at(b), self.x.text(b.args[0]) or "")
                return ("var", self.x.file.path, f"above {b.span[0]}:{b.span[1]}") if b is e else self.key_at(b)
            return self.key_at(b)
        return ("made", self.x.ref(b.fn)) if isinstance(b, ir.Call) else None

    def assign(self, s):
        if self.web and isinstance(s.value, ir.Call) and s.targets and isinstance(s.targets[0], ir.Name) and isinstance(s.value.fn, ir.Attr):
            key = self.router(s.value)
            if key is not None and key[0] != "made":
                self.mount(self.x.node_key(s.targets[0]), key)

    def call(self, c, owner):
        f, a, x = c.fn, c.args, self.x
        leaf = f.name if isinstance(f, ir.Attr) else ir.dotted(f)
        obj = ir.dotted(f.obj) if isinstance(f, ir.Attr) else ""
        if leaf in ("get", "post", "put", "delete", "patch", "head") and a and (obj == "reqwest" or obj.lower().endswith("client") or obj.endswith("http")):
            url = x.text(a[0])
            if url and re.match(r"(https?://|/|\{)", url) and len(url) > 1:
                self.out["calls"].append((owner, leaf.upper(), url, c.span, ""))
            return
        if not self.web or not isinstance(f, ir.Attr):
            return
        if leaf == "route" and len(a) == 2:
            p = x.text(a[0])
            h = a[1]
            if p is None:
                return
            if isinstance(h, ir.Call) and isinstance(h.fn, ir.Attr) and h.fn.name == "to" and h.args:                   # actix: web::get().to(list)
                verb = ir.dotted(h.fn.obj.fn).split(".")[-1] if isinstance(h.fn.obj, ir.Call) else ""
                self.add(verb, p, f, h.args[0], c.span)
            while isinstance(h, ir.Call):                                                                               # axum: get(list).post(add)
                verb = h.fn.name if isinstance(h.fn, ir.Attr) else ir.dotted(h.fn)
                if verb in VERBS | {"any"} and h.args:
                    self.add(verb, p, f, h.args[0], (*(h.fn.name_span if isinstance(h.fn, ir.Attr) and h.fn.name_span[0] else h.span)[:2], *h.span[2:]))
                h = h.fn.obj if isinstance(h.fn, ir.Attr) else None
        elif leaf in ("nest", "merge", "nest_service", "scope") and a:
            p = x.text(a[0]) if len(a) > 1 else ""
            self.mount(self.router(f.obj), self.router(a[-1]), p or "")
        elif leaf == "service" and a:                                                                                   # actix: .service(list) or .service(web::scope("/x")...)
            e = a[0]
            if isinstance(e, (ir.Name, ir.Attr)):
                self.mount(self.router(f.obj), ("hand", x.ref(e)))
            elif isinstance(e, ir.Call):
                base = self.root(e)
                if isinstance(base, ir.Call) and ir.dotted(base.fn).split(".")[-1] == "resource" and base.args:
                    self.resource(e, x.text(base.args[0]) or "", f)
                else:
                    self.mount(self.router(f.obj), self.router(base))
        elif leaf == "configure" and a:                                                                                 # actix: .configure(routes)
            self.mount(self.router(f.obj), ("arg", x.ref(a[0]), 0))
        elif leaf == "mount" and len(a) == 2 and isinstance(a[1], ir.Call) and ir.dotted(a[1].fn) == "routes!":         # rocket
            for e in a[1].args:
                self.mount(self.router(f.obj), ("hand", x.ref(e)), x.text(a[0]) or "")

    def add(self, verb, path, f, handler, span):
        if verb in VERBS | {"any"}:
            self.out["routes"].append((verb.upper(), path, self.router(f.obj), self.x.ref(handler), span, self.web, []))

    def resource(self, e, path, f):
        while isinstance(e, ir.Call) and isinstance(e.fn, ir.Attr):
            h = e.args[0] if e.fn.name == "route" and e.args else None
            if isinstance(h, ir.Call) and isinstance(h.fn, ir.Attr) and h.fn.name == "to" and h.args and isinstance(h.fn.obj, ir.Call):
                self.add(ir.dotted(h.fn.obj.fn).split(".")[-1], path, f, h.args[0], h.span)
            e = e.fn.obj
