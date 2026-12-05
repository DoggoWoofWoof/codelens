"""Screens: the pages of a web project, drawn from its code and clickable, with every element tied to its source.

    pages(project)                 what can be opened
    Session(project, page, base)   one open page: .open() .event() .flip() .pass_time() .visit() -> a snapshot

A snapshot is plain data: html + css for the sandboxed preview, and for every element the lines that made it, the
components on screen, their state, and a log of what just happened (handler -> request -> state -> redraw).
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
from urllib.parse import quote

from .. import ir
from ..evaluator import Budget, Cls, Env, Ext, Fn, Native, Obj, Sym, Thrown
from ..passes.tour import is_test
from .dom import N, load_page, stylesheet, to_html
from .react import Elem
from .tailwind import KEYFRAMES, RESET, Tailwind
from .weblibs import Libraries

STYLE = re.compile(r"\.(css|scss|sass|less)$")
PICTURE = re.compile(r"\.(png|jpe?g|gif|svg|webp|avif|ico|bmp|woff2?|ttf|otf|mp4|webm|mp3|wav)$", re.I)
MAX_CSS = 1_500_000

BOOTSTRAP = """*,::before,::after{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;line-height:1.5;color:#212529}h1,h2,h3,h4,h5,h6{margin:0 0 .5rem;font-weight:500;line-height:1.2}p{margin:0 0 1rem}a{color:#0d6efd}img{max-width:100%}
.container,.container-fluid,.container-lg,.container-md{width:100%;padding:0 .75rem;margin:0 auto}.container,.container-lg,.container-md{max-width:1140px}.row{display:flex;flex-wrap:wrap;margin:0 -.75rem}.row>*{padding:0 .75rem;width:100%;max-width:100%}.col,[class*=" col-"],[class^=col-]{flex:1 0 0}
.btn{display:inline-block;padding:.375rem .75rem;border:1px solid transparent;border-radius:.375rem;font-size:1rem;line-height:1.5;text-align:center;text-decoration:none;cursor:pointer;background:none;color:inherit}.btn-primary{background:#0d6efd;color:#fff}.btn-secondary{background:#6c757d;color:#fff}.btn-success{background:#198754;color:#fff}.btn-danger{background:#dc3545;color:#fff}.btn-warning{background:#ffc107}.btn-info{background:#0dcaf0}.btn-dark{background:#212529;color:#fff}.btn-light{background:#f8f9fa}.btn-outline-primary{border-color:#0d6efd;color:#0d6efd}.btn-outline-secondary{border-color:#6c757d;color:#6c757d}.btn-outline-danger{border-color:#dc3545;color:#dc3545}.btn-lg{padding:.5rem 1rem;font-size:1.25rem}.btn-sm{padding:.25rem .5rem;font-size:.875rem}.btn-block,.w-100{width:100%}
.form-control,.form-select{display:block;width:100%;padding:.375rem .75rem;font-size:1rem;border:1px solid #ced4da;border-radius:.375rem;background:#fff}.form-label{margin-bottom:.5rem;display:inline-block}.form-group{margin-bottom:1rem}.form-check{padding-left:1.5em}.input-group{display:flex}.card{display:flex;flex-direction:column;border:1px solid #dfdfdf;border-radius:.375rem;background:#fff}.card-body{padding:1rem;flex:1}.card-header,.card-footer{padding:.5rem 1rem;background:#f7f7f7}.card-title{margin-bottom:.5rem}
.navbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;padding:.5rem 1rem}.navbar-brand{font-size:1.25rem;margin-right:1rem;text-decoration:none;color:inherit}.navbar-nav{display:flex;gap:1rem;list-style:none;padding:0;margin:0}.navbar-collapse{display:flex;flex:1}.navbar-toggler{display:none}.nav{display:flex;flex-wrap:wrap;list-style:none;padding:0;margin:0}.nav-link{display:block;padding:.5rem;text-decoration:none;color:inherit}.navbar-dark,.bg-dark,.text-bg-dark{background:#212529;color:#fff}
.table{width:100%;border-collapse:collapse;margin-bottom:1rem}.table th,.table td{padding:.5rem;border-bottom:1px solid #dee2e6;text-align:left}.alert{padding:1rem;border-radius:.375rem;margin-bottom:1rem;background:#e7f1ff}.alert-danger{background:#f8d7da}.alert-success{background:#d1e7dd}.alert-warning{background:#fff3cd}.badge{padding:.35em .65em;font-size:.75em;border-radius:.375rem;color:#fff;background:#6c757d}.list-group{list-style:none;padding:0}.list-group-item{padding:.5rem 1rem;border:1px solid #dfdfdf}.modal,.collapse:not(.show),.dropdown-menu:not(.show),.d-none{display:none}.modal.show{display:block}.jumbotron{padding:2rem 1rem;background:#e9ecef}
.d-flex{display:flex}.d-block{display:block}.d-inline-block{display:inline-block}.d-grid{display:grid}.flex-column{flex-direction:column}.flex-wrap{flex-wrap:wrap}.justify-content-center{justify-content:center}.justify-content-between{justify-content:space-between}.justify-content-end{justify-content:flex-end}.align-items-center{align-items:center}.text-center{text-align:center}.text-end,.text-right{text-align:right}.text-white{color:#fff}.text-muted{color:#6c757d}.text-danger{color:#dc3545}.text-success{color:#198754}.text-primary{color:#0d6efd}.fw-bold{font-weight:700}.lead{font-size:1.25rem}.bg-light{background:#f8f9fa}.bg-primary{background:#0d6efd}.bg-white{background:#fff}.rounded{border-radius:.375rem}.shadow{box-shadow:0 .5rem 1rem #0002}.shadow-sm{box-shadow:0 .125rem .25rem #0001}.img-fluid{max-width:100%;height:auto}.vh-100,.min-vh-100{min-height:100vh}.h-100{height:100%}.mx-auto{margin-left:auto;margin-right:auto}.ms-auto,.ml-auto{margin-left:auto}.me-auto,.mr-auto{margin-right:auto}
""" + "".join(f".{p}{s}-{n}{{{';'.join(f'{w}{d}:{v}' for d in ds)}}}" for p, w in (("m", "margin"), ("p", "padding")) for s, ds in (("", [""]), ("t", ["-top"]), ("b", ["-bottom"]), ("x", ["-left", "-right"]), ("y", ["-top", "-bottom"]), ("s", ["-left"]), ("e", ["-right"])) for n, v in enumerate(("0", ".25rem", ".5rem", "1rem", "1.5rem", "3rem"))) \
    + "@media(min-width:768px){" + "".join(f".col-md-{n},.col-lg-{n},.col-sm-{n},.col-{n}{{flex:0 0 auto;width:{n / 12 * 100:.4f}%}}" for n in range(1, 13)) + "}"


# ----------------------------------------------------------------- what can be opened

def app_dir(project, path) -> str:
    """The folder of the package.json a file belongs to."""
    d = posixpath.dirname(path)
    while d and d not in project.manifests:
        d = posixpath.dirname(d)
    return d


def entries(project) -> list:
    """Where React starts: createRoot(...).render(<App />) -> [(file, element expression, span)]"""
    def make():
        out = []
        for p, f in project.facts.items():
            if f.lang not in ("javascript", "typescript") or is_test(p) or not (any(m[1] in ("react-dom", "react-dom/client", "preact", "expo", "react-native") for m in f.imports) or f.jsx and p.endswith((".html", ".htm"))):
                continue
            for n in ir.walk(project.detail(p).file.body):
                if not isinstance(n, ir.Call):
                    continue
                leaf = n.fn.name if isinstance(n.fn, ir.Attr) else n.fn.id if isinstance(n.fn, ir.Name) else ""
                if leaf in ("render", "hydrate", "hydrateRoot"):
                    el = next((a for a in n.args if isinstance(a, ir.JSX) or isinstance(a, ir.Call) and isinstance(a.fn, ir.Attr) and a.fn.name == "createElement"), None)
                    if el is not None:
                        out.append((p, el, n.span))
                elif leaf in ("registerRootComponent",) and n.args:
                    out.append((p, ir.JSX(n.span, "App", n.args[0], [], []), n.span))
        return out
    return project.once("react_roots", make)


def shell(project, path) -> bool:
    """index.html of a React app: an empty page that only loads the bundle."""
    doc = load_page(lambda p: read(project, p), path)
    body = [n for n in doc.root.walk() if n.tag not in ("root", "html", "head", "body", "meta", "#", "?", "noscript")]
    return len(body) < 4 and any(p.startswith(posixpath.dirname(posixpath.dirname(path)) if path.startswith("public/") or "/public/" in path else posixpath.dirname(path)) for p, _, _ in entries(project)) and any(n.attrs.get("id") in ("root", "app", "__next", "main") for n in body)


def read(project, path):
    from .. import ingest
    names = project.names()
    if path not in names or ingest.SECRET.search(path):
        return None
    try:
        return ingest.read_source(project.root, path)
    except OSError:
        return None


def pages(project) -> list:
    def make():
        out, web = [], project.web
        starts = entries(project)
        roots = {app_dir(project, p): i for i, (p, _, _) in reversed(list(enumerate(starts)))}
        seen = set()

        def add(kind, path, file, span, sid="", layouts=(), entry=None):
            k = (kind, path, app_dir(project, file))
            if k in seen:
                return
            seen.add(k)
            s = project.symbol(sid)
            out.append({"id": len(out), "kind": kind, "path": path, "file": file, "span": list(span) if span else None, "sid": sid, "name": s.name if s else posixpath.basename(file), "layouts": list(layouts), "entry": entry, "app": app_dir(project, file)})
        for d, i in roots.items():
            p, el, span = starts[i]
            add("app", "/", p, span, entry=i)
        for pg in web.pages:
            if pg.kind == "next":
                add("next", pg.path, pg.file, pg.span, pg.component, pg.layouts)
            elif pg.kind == "router" and pg.path.rstrip("/*") not in ("",):
                add("app" if app_dir(project, pg.file) in roots else "alone", re.sub(r"/\*$", "", pg.path) or "/", pg.file, pg.span, pg.component, entry=roots.get(app_dir(project, pg.file)))
            elif pg.kind == "expo":
                add("expo", pg.path, pg.file, pg.span, pg.component, pg.layouts)
        n = 0
        front = lambda p: not re.fullmatch(r"(index|home|main|welcome)\.html?", posixpath.basename(p))
        for p, size in sorted(project.files, key=lambda f: (front(f[0]), f[0].count("/")) if f[0].endswith((".html", ".htm")) else (True, 99)):
            if p.endswith((".html", ".htm")) and size < 1_500_000 and n < 80 and not is_test(p) and not re.search(r"(^|/)(coverage|docs?/_?build|site-packages|email)", p):
                try:
                    if not shell(project, p):
                        n += 1
                        add("html", "/" + p, p, (1, 0, 1, 0))
                except (RecursionError, ValueError):
                    pass
        for i, x in enumerate(out):
            x["id"] = i
        return out
    return project.once("screens", make)


# ------------------------------------------------------------------------ one open page

class Session(Libraries):
    def __init__(self, project, page: dict, base: str = "/asset/"):
        super().__init__(project)
        self.page_info, self.base, self.kind = page, base, page["kind"]
        self.loose = self.kind in ("alone", "part")
        self.url = re.sub(r"\[\[?\.{0,3}([^\]]+)\]\]?|:([\w]+)\??(\([^)]*\))?|\{[^}]*\}", "1", page["path"]) or "/"
        self.first_url = self.url
        self.nodes: list = []
        self.app = page.get("app", "")
        self.shared: dict = {}
        self.ready_fns: list | None = None
        self.tw_config = None
        self.doc = None
        self.sent = ""
        self.sheets: list = []
        self.kids: dict = {}

    def page_at(self):
        """Which entry of the list of pages the current address belongs to: the one with the fewest open parts."""
        if self.loose:
            return None
        at, best = [x for x in self.url.split("?")[0].split("#")[0].split("/") if x], None
        for pg in pages(self.p):
            if pg["app"] != self.app or pg["kind"] != self.kind:
                continue
            want, i, open_ = [x for x in pg["path"].split("/") if x and not (x[0] == "(" and x[-1] == ")")], 0, 0
            for x in want:
                if x.startswith(("[...", "[[...", "*")):
                    i, open_ = len(at), open_ + 10
                    break
                if i >= len(at):
                    if x.endswith("?"):
                        continue
                    i = -1
                    break
                if x[0] in ":[{":
                    open_ += 1
                elif x.lower() != at[i].lower():
                    i = -1
                    break
                i += 1
            if i == len(at) and (best is None or open_ < best[0]):
                best = open_, pg["id"]
        return best[1] if best else None

    # ------------------------------------------------------------------------ drawing

    def page(self):
        self.matched = []
        here = self.url.split("?")[0]
        if self.kind == "app":
            p, el, _ = entries(self.p)[self.page_info["entry"]]
            return self.eval(el, Env(None, p))
        if self.kind in ("next", "expo"):
            hit = self.next_page(here)
            if hit is None:
                return Elem("p", {"children": f"No page file matches {here}"})
            pg, params = hit
            self.start = {"*params": params}
            query = dict(self.web_object("URLSearchParams", [self.url.partition("?")[2]], None, None).fields["*q"])
            el = Elem(self.component_of(pg["sid"]), {"params": params, "searchParams": query, **self.server_props(pg, params, query)}, None, pg["span"], pg["file"], pg["name"])
            self.matched.append({"route": pg["path"], "path": pg["file"], "span": pg["span"]})
            for l in reversed(pg["layouts"]):
                s = self.p.symbol(l)
                if self.kind == "expo":
                    inner = el
                    el = Elem("cl-ctx", {"child": inner, "layout": Elem(self.component_of(l), {}, None, s.name_span, s.path, s.name)})
                else:
                    el = Elem(self.component_of(l), {"children": el, "params": params}, None, s.name_span, s.path, s.name)
            shell_app = self.special_page("_app") if self.kind == "next" and not pg["layouts"] else None
            if shell_app:
                s = self.p.symbol(shell_app)
                el = Elem(self.component_of(shell_app), {"Component": el.type, "pageProps": {k: v for k, v in el.props.items() if k not in ("params", "searchParams")}, "router": Sym("router")}, None, s.name_span, s.path, s.name)
            return el
        sid = self.page_info["sid"]
        s = self.p.symbol(sid)
        if s is None:
            return Elem("p", {"children": "This page has no component CodeLens can find."})
        return Elem(self.component_of(sid), self.sample_props(sid), None, s.name_span, s.path, s.name)

    def element(self, e, up, key, ctx):
        if e.type == "cl-ctx":                                     # Expo Router: <Slot/>, <Stack/> draw what is inside the layout
            return self.element(e.props["layout"], up, key, {**ctx, "*child": e.props["child"]})
        super().element(e, up, key, ctx)

    def component_of(self, sid):
        s = self.p.symbol(sid)
        key = ("component", sid)
        if key not in self.globals:
            self.globals[key] = self.target(("class" if s is not None and s.kind == "class" else "var" if s is not None and s.kind in ("variable", "constant") else "fn", sid))
        return self.globals[key]

    def next_page(self, here):
        best = None
        have = [x for x in here.split("/") if x]
        for pg in pages(self.p):
            if pg["kind"] != self.kind or pg["app"] != self.app:
                continue
            want, params, score, i, ok = [x for x in pg["path"].split("/") if x], {}, 0, 0, True
            for w in want:
                m = re.match(r"\[(\[)?(\.\.\.)?(\w[\w-]*)\]", w)
                if m and m[2]:
                    if i >= len(have) and not m[1]:
                        ok = False
                    params[m[3]] = have[i:]
                    i = len(have)
                elif i >= len(have):
                    ok = False
                elif m:
                    params[m[3]] = have[i]
                    score += 1
                    i += 1
                elif w == have[i]:
                    score += 10
                    i += 1
                else:
                    ok = False
                if not ok:
                    break
            if ok and i == len(have) and (best is None or score > best[0]):
                best = (score, pg, params)
        return best[1:] if best else None

    def special_page(self, name):
        def make():
            for p in self.p.facts:
                if app_dir(self.p, p) == self.app and re.search(rf"(^|/)pages/{name}\.(t|j)sx?$", p):
                    t = self.p.linker.member_of_module(("module", p), "default", 0)
                    return t[1] if t and t[0] in ("fn", "class") else None
        return self.p.once(("special", self.app, name), make)

    def server_props(self, pg, params, query):
        """Next.js pages router: getServerSideProps / getStaticProps."""
        f = self.p.facts[pg["file"]]
        for n in ("getServerSideProps", "getStaticProps"):
            if n in f.exports:
                k = ("props", pg["file"], self.url)
                if k not in self.globals:
                    t = self.p.linker.member_of_module(("module", pg["file"]), n, 0)
                    v = self.call(self.target(t), [{"params": params, "query": {**query, **params}, "req": Sym("req"), "res": Sym("res"), "locale": "en"}], {}, self.site(Elem(None, {})), Env(None, pg["file"])) if t else {}
                    self.globals[k] = v.get("props") if isinstance(v, dict) and isinstance(v.get("props"), dict) else {}
                return self.globals[k]
        return {}

    def sample_props(self, sid):
        """A component on its own: every prop it uses gets a named placeholder."""
        _, fn = self.p.function(sid)
        names: list = []
        if isinstance(fn, ir.Function) and fn.params:
            t = fn.params[0].target
            if isinstance(t, ir.DictPat):
                names = [k for k, x in t.items if not isinstance(x, ir.DefaultPat)]
            elif isinstance(t, ir.Name):
                names = [n.name for n in ir.walk(fn.body) if isinstance(n, ir.Attr) and isinstance(n.obj, ir.Name) and n.obj.id == t.id]
        elif isinstance(fn, ir.Class):
            names = [n.name for n in ir.walk(fn.body) if isinstance(n, ir.Attr) and isinstance(n.obj, ir.Attr) and n.obj.name == "props"]
        out = {}
        for n in names:
            if re.match(r"(on|handle|set|toggle|open|close)[A-Z]|on(Close|Click)$", n) or n in ("onClose", "close", "toggle"):
                out[n] = Native(lambda a, k, n=n: self.note("prop", f"calls the {n} it was given" + (f" with {', '.join(self.show(x, 30) for x in a)}" if a else ""), *self.here), n)
            elif n == "children":
                out[n] = Elem("cl-box", {"data-name": "children"}, None, None, "", "children")
            elif n not in ("className", "style", "key", "ref"):
                out[n] = Sym(n, "prop")
        return out

    def refresh(self):
        if self.kind != "html":
            return super().refresh()

    def assume(self, node, env, label, guess):
        """Someone who opens the sign-in page is not signed in yet."""
        if self.mode != "event" and guess and re.search(r"/(log-?in|sign-?in|sign-?up|register|auth|forgot|welcome)\b", self.url, re.I) and re.search(r"token|user|auth|session|logged|signed|^me\b|account", label, re.I) and not re.search(r" (==|!=|is|is not|in|>|<) |loading|sign(Out|ed ?out)", label):
            guess = False
        return super().assume(node, env, label, guess)

    def assume(self, node, env, label, guess):
        """Someone who opens the sign-in page is not signed in yet."""
        if self.mode != "event" and guess and re.search(r"/(log-?in|sign-?in|sign-?up|register|auth|forgot|welcome)\b", self.url, re.I) and re.search(r"token|user|auth|session|logged|signed|^me\b|account", label, re.I) and not re.search(r" (==|!=|is|is not|in|>|<) |loading|sign(Out|ed ?out)", label):
            guess = False
        return super().assume(node, env, label, guess)

    # ------------------------------------------------------------------------ doing things

    def begin(self):
        self.log, self.toasts, self.redirects = [], [], 0
        self.steps, self.limit, self.depth = 0, self.MAX_STEPS, 0

    def open(self):
        self.begin()
        if self.kind == "html":
            self.load_html(self.page_info["file"])
        self.refresh()
        return self.snapshot()

    def restart(self):
        """The same page from the beginning, keeping what was assumed."""
        s = Session(self.p, self.page_info, self.base)
        s.flips, s.url = self.flips, self.url if self.kind != "html" else s.url
        return s

    def visit(self, url):
        self.begin()
        if self.kind == "html":
            self.leave(url)
        else:
            self.go(url)
        self.refresh()
        return self.snapshot()

    def flip(self, key, value):
        """The person chose the other answer for something CodeLens had to assume."""
        path, line, col = key.rsplit(":", 2)
        k = (path, int(line), int(col))
        self.flips[k] = bool(value)
        if self.assumptions.get(k, {}).get("mode") != "render" or self.kind == "html":
            return None                                        # asked while loading: start the page again
        self.begin()
        self.refresh()
        return self.snapshot()

    def poke(self, comp, hook, value):
        """The person changed a piece of state by hand, to see what the page does with it."""
        self.begin()
        i = next((i for i in self.order if i.order == comp), None)
        h = i.hooks[hook] if i is not None and isinstance(hook, int) and 0 <= hook < len(i.hooks) else None
        if h is not None and h["kind"] in ("state", "reducer"):
            if value == {"some": True}:
                value = Sym(h["name"] or "value", "data")
            self.mode = "event"
            h["value"] = value
            self.note("state", f"{h['name'] or 'state'} = {self.show(value, 80)}  (you set this)", h.get("node"), Env(None, h.get("path", "")))
            self.mode = ""
            self.dirty = True
            self.refresh()
        return self.snapshot()

    def pass_time(self):
        self.begin()
        self.mode = "event"
        due, self.timers = self.timers, []
        for t in due:
            self.note("timer", f"{'every' if t['every'] else 'after'} {t['ms']} ms", ir.Name(t["span"], ""), t["env"])
            self.safely(t["fn"], [], ir.Name(t["span"], ""), t["env"])
            if t["every"] and len(self.timers) < 12:
                self.timers.append(t)
        self.mode = ""
        self.refresh()
        return self.snapshot()

    def safely(self, fn, args, node, env):
        try:
            return self.call(fn, args, {}, node, env)
        except Thrown as x:
            self.note("error", self.text(x.value), node, env)
        except (Budget, RecursionError):
            self.depth = 0
            self.note("warn", "This does more work than CodeLens allows itself, so it was stopped.", node, env)

    def event(self, i, kind, data):
        self.begin()
        data = data if isinstance(data, dict) else {}
        n = self.nodes[i] if isinstance(i, int) and 0 <= i < len(self.nodes) else None
        for j, v in data.get("form") or []:
            if isinstance(j, int) and 0 <= j < len(self.nodes):
                self.put_value(self.nodes[j], v)
        if n is not None and "value" in data and n.tag in ("input", "select", "textarea"):
            self.put_value(n, data["value"])
        self.mode = "event"
        self.fire(n, str(kind)[:20], data)
        self.mode = ""
        self.refresh()
        return self.snapshot()

    def put_value(self, n, v):
        box = n.attrs.get("type") in ("checkbox", "radio")
        if not isinstance(v, (str, bool, int, float)):
            return
        n.live = bool(v) if box else str(v)[:20_000]
        if n.attrs.get("type") == "file":
            n.live = None
        if n.key:
            self.typed[n.key] = n.live
        if self.kind == "html":
            n.attrs["checked" if box else "value"] = n.live
            if n.attrs.get("type") == "radio" and v:
                for o in self.root.walk():
                    if o is not n and o.attrs.get("type") == "radio" and o.attrs.get("name") == n.attrs.get("name"):
                        o.live = o.attrs["checked"] = False

    def fire(self, n, kind, data):
        flags = {"stop": False, "prevent": False}

        def flag(k):
            return Native(lambda a, kw: flags.__setitem__(k, True))
        form = n
        while form is not None and form.tag != "form":
            form = form.up
        ev = {"type": kind, "target": n if n is not None else self.body, "currentTarget": n, "key": data.get("key", ""), "code": data.get("key", ""), "keyCode": {"Enter": 13, "Escape": 27, " ": 32}.get(data.get("key"), 0), "which": 1, "button": 0, "detail": 1, "ctrlKey": bool(data.get("ctrl")), "metaKey": bool(data.get("ctrl")), "shiftKey": bool(data.get("shift")), "altKey": False,
              "clientX": 300, "clientY": 200, "pageX": 300, "pageY": 200, "deltaY": 0, "preventDefault": flag("prevent"), "stopPropagation": flag("stop"), "stopImmediatePropagation": flag("stop"), "persist": Native(lambda a, k: None), "defaultPrevented": False, "form": form, "isComposing": False,
              "dataTransfer": Obj("", {"*quiet": "dataTransfer", "files": Sym("files")}, "quiet")}
        ev["nativeEvent"] = ev
        kinds = ["input", "change"] if kind == "input" and self.kind != "html" else [kind]
        ran = 0
        for k in kinds:
            u = n
            while u is not None and not flags["stop"]:
                for h in list(u.on.get(k, ())):
                    ev["currentTarget"] = u
                    self.handler(h, k, u)
                    self.safely(self.with_this(h, u), [ev], ir.Name(u.span or (1, 0, 1, 0), k), Env(None, u.path))
                    ran += 1
                if k in ("mouseenter", "mouseleave"):
                    break
                u = u.up
            for h in list(self.listeners.get(k, ())) if not flags["stop"] else ():
                self.handler(h, k, None)
                self.safely(h, [ev], h.node if isinstance(h, Fn) else None, Env(None, getattr(h, "path", "")))
                ran += 1
        if not flags["prevent"] and n is not None:
            self.default(n, kind, data, form)
        return ran

    def with_this(self, h, u):
        if isinstance(h, Fn) and h.this is None and not h.node.is_arrow:
            return Fn(h.node, h.env, h.path, u, h.sid, h.cls)
        return h

    def handler(self, h, kind, u):
        if isinstance(h, Fn):
            s = self.p.symbol(h.sid)
            name = s.name if s is not None and s.name not in ("=>", "lambda") and re.match(r"[\w$.]+$", s.name) else ""
            self.log.append({"kind": "handler", "text": f"{kind} runs {name or 'this function'}", "path": h.path, "span": h.node.name_span if name and h.node.name_span[0] else h.node.span, "sid": h.sid, "from": {"path": u.path, "span": u.span} if u is not None else None})
        elif isinstance(h, Native):
            self.log.append({"kind": "handler", "text": f"{kind}: {h.name or 'built in'}", "path": u.path if u is not None else "", "span": u.span if u is not None else None, "sid": ""})

    def default(self, n, kind, data, form):
        """What the browser does by itself."""
        if kind == "click":
            a = n
            while a is not None and a.tag not in ("a", "button", "input", "label"):
                a = a.up
            if a is None:
                return
            href = a.attrs.get("href")
            if a.tag == "a" and href is not None and not str(href).startswith(("#", "javascript:", "mailto:", "tel:")):
                self.log.append({"kind": "goto", "text": str(href)[:200], "path": a.path, "span": a.span})
                self.leave(str(href)) if self.kind == "html" else self.go(str(href))
            elif form is not None and (a.tag == "button" and a.attrs.get("type", "submit") == "submit" or a.tag == "input" and a.attrs.get("type") in ("submit", "image")):
                self.fire(form, "submit", data)
        elif kind == "keydown" and data.get("key") == "Enter" and n.tag == "input" and form is not None and n.attrs.get("type") not in ("checkbox", "radio", "button"):
            self.fire(form, "submit", data)
        elif kind == "submit" and self.kind == "html" or kind == "submit" and isinstance(n.attrs.get("action"), str):
            method, action = str(n.attrs.get("method") or "GET").upper(), str(n.attrs.get("action") or self.url)
            fields = self.text(self.web_object("FormData", [n], None, None)).replace("&", ", ")
            r = self.route(method, action)
            self.log.append({"kind": "request", "text": f"{method} {action}" + (f"  ({fields[:160]})" if fields else ""), "path": n.path, "span": n.span, "route": r})
            if self.kind == "html":
                self.leave(action, method)

    # ---------------------------------------------------------------------- plain HTML pages

    def route(self, method, url):
        """The server route that answers this address, as an index into project.web.routes."""
        if url.startswith("/@"):                                # url_for('login')
            name = url[2:].split(".")[-1]
            return next((i for i, r in enumerate(self.p.web.routes) if r.handler.split("::")[-1].split(".")[-1] == name), None)
        url = re.sub(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?|^\{[^}]*\}(?=/)", "", url)
        if re.match(r"[a-z]+:|//", url):
            return None
        have, best = [x for x in url.split("?")[0].split("/") if x], (0, None)
        for i, r in enumerate(self.p.web.routes):
            want = [x for x in r.path.split("/") if x]
            if r.method not in (method, "ANY", "ALL") or len(want) != len(have):
                continue
            score = 1
            for w, h in zip(want, have):
                if w == h:
                    score += 10
                elif not re.match(r"[:{<\[]", w):
                    score = 0
                    break
            if score > best[0]:
                best = (score, i)
        return best[1]

    def request(self, method, url, node, env):
        n = len(self.log)
        out = super().request(method, url, node, env)
        for l in self.log[n:]:
            if l.get("route") is None:
                l["route"] = self.route(*l["text"].split(" ", 1))
        return out

    def leave(self, url, method="GET"):
        """Go to another page of the same site: a file, or the template a server route renders."""
        if re.match(r"[a-z]+:|//", url):
            return
        target = None
        if not url.startswith("/@"):
            target = next((c for c in (posixpath.normpath(posixpath.join(posixpath.dirname(self.url.lstrip("/")), url)), url.lstrip("/")) if c in self.p.names() and c.endswith((".html", ".htm"))), None)
        if target is None:
            i = self.route(method, url)
            if i is not None:
                r = self.p.web.routes[i]
                self.log.append({"kind": "server", "text": f"{r.method} {r.path} is answered by {r.handler.split('::')[-1]}", "path": r.file, "span": r.span, "route": i})
                d, fn = self.p.function(r.handler)
                if fn is not None:
                    body = "\n".join(d.lines[fn.span[0] - 1:fn.span[2]])
                    for m in re.findall(r"(?:render_template|render|TemplateResponse|sendFile)\([^'\"]*['\"]([\w./-]+\.html?)['\"]", body):
                        target = target or next((p for p in sorted(self.p.names(), key=len) if p.endswith("/" + m) or p == m), None)
        if target is not None:
            keep = self.log, self.toasts
            self.load_html(target)
            self.log = keep[0] + self.log[len(keep[0]):] if self.log is not keep[0] else self.log
        else:
            self.note("goto", f"{url}: only the server knows what comes next")

    def load_html(self, path):
        self.url = "/" + path
        self.page_info = {**self.page_info, "file": path}
        self.doc = doc = load_page(lambda p: read(self.p, p), path)
        self.root, self.title = doc.root, doc.title.strip()
        self.html = next((n for n in self.root.walk() if n.tag == "html"), self.root)
        self.body = next((n for n in self.root.walk() if n.tag == "body"), self.html)
        self.shared, self.globals, self.listeners, self.timers, self.ready_fns, self.assumptions = {}, {}, {}, [], [], {}
        for n in self.root.walk():
            self.wire(n)
        self.mode = "load"
        for s in doc.scripts:
            src = s.attrs.get("src")
            if src:
                hit = self.p.find_asset(src, s.path or path)
                if hit in self.p.facts:
                    self.run_top(self.p.detail(hit).file.body, hit)
            elif s.path in self.p.facts:
                a, b = s.span[0], s.span[2] + s.text.count("\n")
                self.run_top([x for x in self.p.detail(s.path).file.body if a <= x.span[0] <= b], s.path)
        fns, self.ready_fns = self.ready_fns, None
        for fn, node, env in fns:
            self.safely(fn, [{"type": "load", "target": self.root}], node, env)
        for fn in self.listeners.pop("load", []):
            self.safely(fn, [{"type": "load"}], getattr(fn, "node", None), Env(None, path))
        self.mode = ""

    def run_top(self, body, path):
        env = Env(None, path, self.shared)
        for s in body:
            if isinstance(s, ir.Function) and s.name not in ("=>", "->"):
                self.shared[s.name] = Fn(s, env, path, sid=s.sid)
        for s in body:
            self.limit = min(self.steps + self.PER_COMPONENT, self.MAX_STEPS)
            try:
                self.exec(s, env)
            except Thrown as x:
                self.note("error", self.text(x.value), s, env)
                return
            except (Budget, RecursionError):
                self.depth = 0
                self.note("warn", "This script does more work than CodeLens allows itself.", s, env)
            except Exception as x:                              # break / return outside a function
                if type(x).__name__ not in ("ReturnX", "BreakX", "ContinueX"):
                    raise
        self.limit = self.MAX_STEPS

    def wire(self, n):
        """onclick="toggle()" in the HTML itself."""
        for k in [k for k in n.attrs if re.fullmatch(r"on[a-z]+", k) and isinstance(n.attrs[k], str)]:
            code = n.attrs.pop(k)
            n.on.setdefault(k[2:], []).append(Native(lambda a, kw, code=code: self.snippet(code, n, a[0] if a else None), code[:60]))

    def snippet(self, code, n, ev):
        from ..frontends import parse
        path = n.path if n.path in self.p.facts else next((p for p in self.p.facts if p.endswith(".js")), n.path)
        if path not in self.p.facts:
            return None
        body = parse(re.sub(r"\breturn\b", "", code).encode(), "inline.js", ".js").body
        for x in ir.walk(body):
            if hasattr(x, "span"):
                x.span = n.span
        return self.run(body, Env(Env(None, path, self.shared), path, {"this": n, "event": ev}))

    def html_nodes(self, v, node, env):
        kids = super().html_nodes(v, node, env)
        for k in kids:
            for x in k.walk():
                self.wire(x)
        return kids

    def ready(self, fn, node, env):
        if self.ready_fns is not None:
            self.ready_fns.append((fn, node, env))
        else:
            self.run_fn(fn, [{"type": "load"}], env, node)

    def setattr(self, o, name, v):
        if isinstance(o, Ext):
            if o.name in ("window", "globalThis", "self") and name not in ("location", "onload") and not name.startswith("on"):
                self.shared[name] = v
                return
            if o.name == "tailwind" and name == "config":
                self.tw_config = v
                return
            if name == "onload" or o.name == "window" and name == "onload":
                return self.ready(v, *self.here)
        super().setattr(o, name, v)

    def get_ext(self, name):
        bare = re.sub(r"^(window|globalThis|self)\.", "", name)
        if bare in self.shared:
            return self.shared[bare]
        return super().get_ext(name)

    # ------------------------------------------------------------------------------ files

    def resolve_file(self, module, path):
        """The repository path behind an import of something that is not code: a stylesheet, a picture, JSON."""
        module = module.split("?")[0]
        names = self.p.names()
        here = posixpath.dirname(path)
        if module.startswith("."):
            c = posixpath.normpath(posixpath.join(here, module))
            return next((x for x in (c, c + ".css", c + ".scss", posixpath.join(posixpath.dirname(c), "_" + posixpath.basename(c) + ".scss")) if x in names), None)
        for base, prefix, targets, exact in self.p.linker.aliases:
            if (not base or here == base or here.startswith(base + "/")) and module.startswith(prefix):
                for t in targets:
                    c = posixpath.normpath(posixpath.join(base, t + ("" if exact else module[len(prefix):])))
                    if c in names:
                        return c
        return self.p.find_asset(module, path) if module.startswith("/") else None

    def asset_import(self, path, ref):
        _, _, module, name = ref
        hit = self.resolve_file(module, path)
        if hit is None:
            return Obj("", {"src": module}, "asset") if PICTURE.search(module) else None
        if STYLE.search(hit):
            return Obj("", {"prefix": self.prefix(hit)}, "cssmodule")
        if hit.endswith(".json"):
            try:
                v = json.loads(read(self.p, hit) or "null")
            except ValueError:
                return None
            return v.get(name) if isinstance(v, dict) and name not in ("default", "", "*") else v
        return Obj("", {"src": hit}, "asset") if PICTURE.search(hit) else None

    @staticmethod
    def prefix(path):
        return re.sub(r"\W", "_", posixpath.basename(path).split(".")[0]) + "_" + hashlib.blake2b(path.encode(), digest_size=2).hexdigest() + "_" if ".module." in path else ""

    def attr_hook(self, o, name, node, env):
        if isinstance(o, Obj):
            if o.tag == "cssmodule":
                return o.fields["prefix"] + name
            if o.tag == "asset":
                return {"src": "asset:" + o.fields["src"], "width": None, "height": None, "default": o}.get(name)
        return super().attr_hook(o, name, node, env)

    def index_hook(self, o, i, node, env):
        if isinstance(o, Obj) and o.tag == "cssmodule":
            return o.fields["prefix"] + i if isinstance(i, str) else ""
        if isinstance(o, Obj) and o.tag in ("store", "component") and isinstance(i, str):
            return self.getattr(o, i, node, env)
        return super().index_hook(o, i, node, env)

    def src(self, url, at):
        path = at if isinstance(at, str) else at.path
        if url.startswith("data:image/"):
            return url if len(url) < 300_000 else ""
        hit = url[6:] if url.startswith("asset:") else self.p.find_asset(url, path) if not re.match(r"[a-z]+:|//", url) else None
        return self.base + quote(hit) if hit and PICTURE.search(hit) and hit in self.p.names() else ""

    # ------------------------------------------------------------------------------ styles

    def gather(self):
        """Every stylesheet the page loads, in order, and whether it uses Tailwind or Bootstrap."""
        files, sheets, seen = [], [], set()
        flags = {"tailwind": False, "bootstrap": False}
        deps = {}
        for d in {self.app, ""}:
            m = self.p.manifests.get(d) or {}
            deps |= {**(m.get("dependencies") or {}), **(m.get("devDependencies") or {})}
        flags["tailwind"] = "tailwindcss" in deps or "nativewind" in deps

        def style(p, media=""):
            if p in seen or len(sheets) > 200:
                return
            seen.add(p)
            t = read(self.p, p) or ""
            for m in re.finditer(r"@(?:import|use)\s+(?:url\()?['\"]([^'\")]+)['\"]", t):
                q = self.resolve_file(m[1] if m[1].startswith((".", "/", "@", "~")) else "./" + m[1], p)
                if "bootstrap" in m[1]:
                    flags["bootstrap"] = True
                if q:
                    style(q)
            if re.search(r"@tailwind\b|@import\s+['\"]tailwindcss", t):
                flags["tailwind"] = True
            sheets.append((p, t[:600_000]))

        def code(p):
            todo = [(p, False)]
            while todo:
                p, done = todo.pop()
                if done:
                    for m in self.p.facts[p].imports:
                        if STYLE.search(m[1].split("?")[0]):
                            if "bootstrap" in m[1] and not m[1].startswith("."):
                                flags["bootstrap"] = True
                            q = self.resolve_file(m[1], p)
                            if q:
                                style(q)
                    continue
                if p in seen or len(seen) > 4000:
                    continue
                seen.add(p)
                todo.append((p, True))
                for m in reversed(self.p.facts[p].imports):
                    if not STYLE.search(m[1]):
                        t = self.p.linker.module(m[0], m[1], p, self.p.facts[p].lang)
                        if t[0] == "module" and t[1] in self.p.facts:
                            todo.append((t[1], False))
        if self.kind == "html":
            self.links(self.doc, style, flags, sheets)
        else:
            for p in ("index.html", "public/index.html", "src/index.html"):
                p = posixpath.join(self.app, p) if self.app else p
                if p in self.p.names():
                    d = load_page(lambda x: read(self.p, x), p)
                    self.links(d, style, flags, sheets)
                    for n in d.root.walk():
                        if n.tag in ("html", "body"):
                            mine = self.html if n.tag == "html" else self.body
                            for k in ("class", "style", "data-theme", "data-bs-theme"):
                                if n.attrs.get(k) and not mine.attrs.get(k):
                                    mine.attrs[k] = n.attrs[k]
                    self.title = self.title or d.title.strip()
            if self.kind == "app":
                code(entries(self.p)[self.page_info["entry"]][0])
            for pg in pages(self.p):
                if pg["app"] == self.app and pg["kind"] == self.kind and pg["kind"] != "html":
                    for l in pg["layouts"]:
                        code(self.p.symbol(l).path)
                    code(pg["file"])
            app = self.special_page("_app") if self.kind == "next" else None
            if app:
                code(self.p.symbol(app).path)
            if self.kind in ("alone", "part"):
                code(self.page_info["file"])
                for p, _, _ in entries(self.p):
                    if app_dir(self.p, p) == self.app:
                        code(p)
                for p, _ in self.p.files:
                    if app_dir(self.p, p) == self.app and re.search(r"(^|/)(globals?|index|main|app|styles?)\.(css|scss)$", p, re.I):
                        style(p)
        return sheets, flags

    def links(self, doc, style, flags, sheets):
        for n in doc.links:
            h = str(n.attrs.get("href") or "")
            if "stylesheet" in str(n.attrs.get("rel") or ""):
                q = self.p.find_asset(h, n.path)
                if q:
                    style(q)
                elif "bootstrap" in h and "icons" not in h:
                    flags["bootstrap"] = True
        for n in doc.styles:
            sheets.append((n.path, n.text))
        if any("tailwindcss" in str(s.attrs.get("src") or "") for s in doc.scripts):
            flags["tailwind"] = "cdn"

    def config_of(self, path):
        """module.exports = {...} / export default {...}, evaluated like any other code."""
        body = self.p.detail(path).file.body
        env = Env(None, path)
        for s in body:
            if isinstance(s, ir.Assign) and s.value is not None:
                t = s.targets[0]
                if isinstance(t, ir.Name) and t.id == "default" or isinstance(t, ir.Attr) and t.name == "exports":
                    v = self.eval(s.value, env)
                    return v if isinstance(v, dict) else {}
            elif isinstance(s, ir.Export):
                for local, name in s.names:
                    if name == "default":
                        v = self.global_name(path, local)
                        return v if isinstance(v, dict) else {}
        return {}

    def styling(self):
        """(fixed css, tailwind | None), worked out once per app."""
        key = ("css", self.kind, self.app, self.page_info["file"] if self.kind in ("html", "alone", "part") else "")

        def make():
            sheets, flags = self.gather()
            tw = None
            if flags["tailwind"]:
                theme = (self.tw_config or {}).get("theme") if isinstance(self.tw_config, dict) else None
                conf = next((p for p in sorted(self.p.facts, key=len) if re.search(r"(^|/)tailwind\.config\.\w+$", p) and app_dir(self.p, p) in (self.app, "")), None)
                if theme is None and conf:
                    try:
                        theme = self.config_of(conf).get("theme")
                    except (Thrown, Budget, RecursionError):
                        theme = None
                try:
                    tw = Tailwind(theme if isinstance(theme, dict) else None, "\n".join(t for _, t in sheets))
                except (TypeError, ValueError, AttributeError):
                    tw = Tailwind(None, "")
            out, size = [], 0
            for p, t in sheets:
                try:
                    c = stylesheet(t, p, self.src, tw, self.prefix(p), p.endswith((".scss", ".sass", ".less")))
                except (ValueError, RecursionError, IndexError, KeyError, TypeError, AttributeError):
                    continue
                size += len(c)
                if size > MAX_CSS:
                    break
                out.append(c)
            first = "@layer cl-reset,theme,base,components,utilities;" + (f"@layer cl-reset{{{RESET}}}{KEYFRAMES}" if tw else "") + (f"@layer cl-reset{{{BOOTSTRAP}}}" if flags["bootstrap"] else "")
            return first + "\n".join(out), tw, dict(self.html.attrs), dict(self.body.attrs), self.title
        css, tw, html, body, title = self.p.once(key, make)
        for mine, n in ((html, self.html), (body, self.body)):
            for k, v in mine.items():
                n.attrs.setdefault(k, v)
        self.title = self.title or title
        return css, tw

    def tailwind(self):
        return self.styling()[1] or super().tailwind()

    # ------------------------------------------------------------------------------ result

    def comp(self, n):
        return n.comp.order if n.comp is not None else None

    def snapshot(self):
        css, tw = self.styling()
        self.nodes = []
        root = self.root
        if self.kind != "html" and self.body.kids:
            root = N("root")
            root.kids = [self.root, *self.body.kids]             # what code appended to document.body
        html, els = to_html(root, self)
        doc = {"html": self.shell_attrs("html"), "body": self.shell_attrs("body")}
        classes = set()
        for n in root.walk():
            c = n.attrs.get("class")
            if isinstance(c, str):
                classes.update(c.split())
        classes.update((doc["html"]["class"] + " " + doc["body"]["class"]).split())
        more = "\n".join(self.styles.values())
        if tw is not None:
            more += "\n" + tw.css(classes)
        mark = hashlib.blake2b(css.encode(), digest_size=8).hexdigest()
        out = {"url": self.url, "title": self.title, "kind": self.kind, "html": html, "css": css if mark != self.sent else None, "more": re.sub(r"</", "<\\/", more), "doc": doc,
               "els": [{k: v for k, v in e.items() if v not in (None, [], "")} for e in els], "comps": [self.comp_info(i) for i in self.order], "state": self.state(), "log": self.log, "toasts": self.toasts, "matched": self.matched, "here": self.page_at(), "watch": sorted(k for k, v in self.listeners.items() if v),
               "timers": [{"id": t["id"], "ms": t["ms"], "every": t["every"], "path": t["path"], "span": t["span"]} for t in self.timers],
               "assumptions": [{"key": f"{p}:{l}:{c}", "label": self.pretty(a["label"]), "value": a["value"], "path": p, "span": a["span"], "flipped": (p, l, c) in self.flips} for (p, l, c), a in self.assumptions.items() if a.get("gen", 0) >= self.gen or a.get("mode") != "render"][:60]}
        self.sent = mark
        return out

    @staticmethod
    def pretty(label):
        return re.sub(r"\(\)", "", label.replace(" is not ", " is not ").replace("None", "empty")).replace(" == ", " is ").replace(" != ", " is not ")

    def shell_attrs(self, tag):
        mine = self.html if tag == "html" else self.body
        n = next((n for n in self.root.walk() if n.tag == tag), mine)
        cls = " ".join(x for x in (str(mine.attrs.get("class") or ""), str(n.attrs.get("class") or "") if n is not mine else "", "dark" if tag == "html" and self.theme["theme"] == "dark" else "") if x)
        from .dom import css_text
        style = ";".join(css_text(x) for x in (mine.attrs.get("style"), mine.style, n.attrs.get("style") if n is not mine else None) if x)
        return {"class": cls, "style": re.sub(r"url\([^)]*\)", "none", style), "theme": str(n.attrs.get("data-theme") or mine.attrs.get("data-theme") or n.attrs.get("data-bs-theme") or "")}

    def comp_info(self, i):
        props = [[k, self.show(v, 80)] for k, v in i.props.items() if k not in ("children", "…", "key", "ref") and v is not None][:12] if isinstance(i.props, dict) else []
        return {"name": i.name, "sid": i.sid, "path": i.path, "span": i.span, "depth": i.depth, "up": i.up.order if i.up else None, "props": props, **({"error": i.error} if i.error else {}), **({"lib": True} if i.lib else {})}

    def state(self):
        out = []

        def row(comp, name, v, h=None, kind="state", at=None):
            node = h.get("node") if h else None
            out.append({"comp": comp, "name": name or kind, "value": self.show(v, 300), "kind": kind, "path": h.get("path", "") if h else "", "span": node.span if node is not None else None,
                        **({"at": at, "type": "bool" if isinstance(v, bool) else "number" if isinstance(v, (int, float)) else "text" if isinstance(v, str) else "empty" if v is None else "other"} if at is not None else {})})
        for i in self.order:
            for at, h in enumerate(i.hooks):
                if h["kind"] in ("state", "reducer"):
                    row(i.order, h["name"], h["value"], h, at=at)
                elif h["kind"] == "ref" and not isinstance(h["value"].get("current"), N) and h["value"].get("current") is not None:
                    row(i.order, h["name"], h["value"]["current"], h, "ref")
                elif h["kind"] == "form":
                    for k, v in h["value"].items():
                        row(i.order, k, v, None, "form")
                elif h["kind"] == "group" and h["value"] is not None:
                    row(i.order, h["name"], h["value"], None)
                elif h["kind"] == "class" and isinstance(h["value"].fields.get("state"), dict):
                    for k, v in h["value"].fields["state"].items():
                        row(i.order, k, v)
        for s in self.stores:
            for k, v in s.fields["state"].items() if isinstance(s.fields["state"], dict) else ():
                if not isinstance(v, (Fn, Native)):
                    out.append({"comp": None, "name": f"{s.fields['name']}.{k}", "value": self.show(v, 300), "kind": "store", "path": "", "span": None})
        for k, v in self.shared.items():
            if not isinstance(v, (Fn, Native, N, Cls, Ext)) and len(out) < 80:
                out.append({"comp": None, "name": k, "value": self.show(v, 300), "kind": "global", "path": "", "span": None})
        for k, v in self.store.items():
            if v is not None:
                out.append({"comp": None, "name": k, "value": self.show(v, 200), "kind": "localStorage", "path": "", "span": None})
        return out[:200]
