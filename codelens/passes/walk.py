"""Learn a repository in order: what it is for, where it starts, then every part in the order the program uses it.

Reading a repository file by file shows parts without their purpose. This walk follows the program instead: from the
place it starts, down through what it calls (and draws, and asks over the network), so each function is met at the
moment something needs it, together with the line that needs it and what that line does with it. When the walk
enters a file for the first time, it stops to say what the file is for and why its functions live together.
"""
from __future__ import annotations

import re
from collections import Counter

from .. import ir
from .context import CALLS, Context, names_used
from .explain import DUNDER, Explainer, code, first_sentence, join_and, words
from ..guides import find as guide_for
from .learn import Learn
from .usage import Usage, trigger
from .tour import EXAMPLE, entry_points, file_roles, importance, is_test, overview, readme

LIMIT = 80          # steps in one walk: enough to see the shape of a program, few enough to finish
DEPTH = 6
KINDS = ("function", "method", "component", "hook", "module")
ROLE_SAY = {"page": "a page of the app", "route": "answers web requests", "model": "defines neural networks", "component": "draws part of the screen",
            "shapes": "describes the shapes of the data", "script": "is run directly", "config": "holds settings", "test": "tests the rest", "logic": "does the work"}


# names too plain to mean the README is naming a program when it says them: it says "main branch", "the server", "a client"
PLAIN = {"main", "__main__", "index", "app", "server", "client", "cli", "cmd", "src", "lib", "run", "init", "core", "api", "bin"}


class Walk:
    def __init__(self, project, start=None):
        self.p, self.lk = project, project.linker
        self.entries = project.once("entries", lambda: entry_points(project))
        self.u = Usage(project)
        self.cmds = self.u.commands()
        self.picked = start in self.lk.symbols
        self.doors = [self.door(start, "the place you picked")] if self.picked else self.find_doors()
        self.start = self.doors[0]["sid"] if self.doors else None
        self.steps, self.seen, self.files, self.left = [], set(), set(), Counter()
        self.opened, self._common, self.tools = set(), {}, {}
        self.when, self._x, self.mixed = {}, {}, set()                         # (caller, callee) -> what sets the callee going there                                # classes whose methods are already on the walk

    def door(self, sid, why, kind="", name=""):
        s = self.lk.symbols[sid]
        name = name or (s.path.rsplit("/", 1)[-1] if sid.endswith("::") or s.name == "main" else s.qual or s.name)
        return {"sid": sid, "path": s.path, "name": name, "why": why, "kind": kind}

    def reach(self, sid, cap=400) -> int:
        """How much of the program a start leads to: functions it calls, what they call, and the classes they make."""
        seen, todo = {sid}, [sid]
        while todo and len(seen) < cap:
            now = todo.pop()
            if now.endswith(("html::", "htm::")):
                for q in self.lk.file_imports.get(now[:-2], ()):
                    if f"{q}::" in self.lk.symbols and f"{q}::" not in seen:
                        seen.add(f"{q}::")
                        todo.append(f"{q}::")
            for e in self.lk.out.get(now, ()):
                if e.kind in CALLS and e.conf > 0 and e.dst not in seen and e.dst in self.lk.symbols:
                    seen.add(e.dst)
                    todo.append(e.dst)
                    cls = self.owner(self.lk.symbols[e.dst])
                    for m in self.members(cls) if cls else ():
                        if m.id not in seen:
                            seen.add(m.id)
                            todo.append(m.id)
        return len(seen)

    def find_doors(self) -> list:
        """Every way into the program, in the order a person would use them: the README's order when it names them, else the biggest first.
        A script is a door when it is run on its own: it does work at the top level and no other file brings it in."""
        out, have = [], set()
        for e in self.entries:
            if e["sid"] in self.lk.symbols and e["sid"] not in have:
                have.add(e["sid"])
                out.append(self.door(e["sid"], e["why"], e.get("kind", "")))
        for path in sorted(p for p in self.p.facts if p.endswith((".html", ".htm")) and not is_test(p) and not EXAMPLE.search(p)):
            scripts = [q for q in self.lk.file_imports.get(path, ()) if f"{q}::" in self.lk.symbols]
            if scripts and f"{path}::" in self.lk.symbols and path.count("/") <= 1:
                have.add(f"{path}::")
                out.append(self.door(f"{path}::", f"the web page: the browser opens it, and it loads {join_and([code(q) for q in scripts[:3]])}", "page"))
        routes = []
        for r in self.p.web.routes:
            if r.handler in self.lk.symbols and r.handler not in have and not is_test(r.file) and not EXAMPLE.search(r.file):
                have.add(r.handler)
                routes.append(self.door(r.handler, f"answers the web address {code(r.method + ' ' + r.path)}", "route", f"{r.method} {r.path}"))
        brought_in = {q for i in self.lk.file_imports.values() for q in i}
        pages = 0
        for g in sorted(self.p.web.pages, key=lambda g: (g.path.count("/"), g.path)):   # Next and Expo draw a page by its file's name: nothing imports it
            if pages < 8 and g.kind in ("next", "expo") and g.component in self.lk.symbols and g.component not in have and g.file not in brought_in and not is_test(g.file):
                pages += 1
                have.add(g.component)
                out.append(self.door(g.component, f"the page at the address {code(g.path)}, which the framework draws when that address is opened", "page", g.path))
        for c in self.cmds:
            mod = f"{c['path']}::" if c.get("path") else ""
            if c["kind"] == "run" and mod in self.lk.symbols and mod not in have and c["sid"] in (mod, "") and not is_test(c["path"]):
                have.add(mod)
                out.append(self.door(mod, "a script: it is run on its own, from the command line", "script"))
        for path, f in self.p.facts.items():
            mod = f"{path}::"
            if mod in have or mod not in self.lk.symbols or is_test(path) or path in brought_in or f.lang not in ("python", "ruby", "shell", "r", "javascript"):
                continue
            calls = sum(1 for e in self.lk.out.get(mod, ()) if e.kind in CALLS)
            if path.endswith(".ipynb") and calls or calls >= 3:
                have.add(mod)
                out.append(self.door(mod, "a notebook: a person runs its cells to try the code out" if path.endswith(".ipynb") else "a script: it is run on its own, from the command line",
                                     "notebook" if path.endswith(".ipynb") else "script"))
        if not out and not routes:
            score = importance(self.p)
            if score:
                best = max(score, key=score.get)
                return [self.door(best, "the most used part of the code")]
            return []
        rd, _ = readme(self.p)
        text = ""
        if rd:
            try:
                text = (self.p.root / rd).read_text("utf-8", "replace").lower()[:20000]
            except OSError:
                pass
        reach = {d["sid"]: self.reach(d["sid"]) for d in out + routes}

        def said_at(d):
            stem = d["path"].rsplit("/", 1)[-1].lower()
            bare = stem.rsplit(".", 1)[0] if "." in stem else stem
            keys = [d["path"].lower()] + ([stem, bare] if bare not in PLAIN else [])
            if bare in ("main", "__main__") and "/" in d["path"]:         # cmd/dockerd/main.go is the program `dockerd`
                folder = d["path"].rsplit("/", 2)[-2].lower()
                keys += [folder] if folder not in PLAIN else []
            for k in keys:
                m = re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", text) if len(k) > 2 and k in text else None     # the plain test first: a repository can have a thousand notebooks
                if m:
                    return m.start()
            return None
        ran = {}
        for i, c in enumerate(self.cmds):
            if c["kind"] == "run" and c.get("path"):
                ran.setdefault(c["path"], i)
        for d in out:
            d["reach"] = reach[d["sid"]]
            d["said"] = said_at(d)
            d["ran"] = ran.get(d["path"])
        # what a person meets first comes first: the web page, then the order the README runs things in, then the order it names them, then the biggest
        out.sort(key=lambda d: (d["kind"] != "page", d["ran"] is None, d["ran"] or 0, d["said"] is None, d["said"] or 0, -d["reach"], d["path"]))
        # the addresses a server answers come right after the server, biggest first
        routes.sort(key=lambda d: -reach[d["sid"]])
        at = next((i + 1 for i, d in enumerate(out) if d["kind"] == "server"), len(out))
        out[at:at] = routes[:max(4, 14 - len(out))]          # a side server's many addresses must not push the programs out
        return out[:14]

    # ------------------------------------------------------------------ the route

    def owner(self, s):
        """The class a call makes, if it makes one: `Value(1.0)` or `new Value(1.0)` or a call to the constructor itself."""
        if s is None:
            return None
        if s.kind in ("class", "struct") and s.id in self.lk.classes:
            return s.id
        if s.role == "constructor" or s.name in ("__init__", "constructor") and s.cls:
            return s.cls if s.cls in self.lk.classes else None
        return None

    def members(self, cls):
        """A class's functions: the constructor first, then the rest in the order they are written."""
        info = self.lk.classes.get(cls)
        if info is None:
            return []
        ms = [self.lk.symbols[m] for m in info.members.values() if m in self.lk.symbols and self.lk.symbols[m].kind in ("method", "function")]
        ms.sort(key=lambda s: (s.name not in ("__init__", "constructor") and s.role != "constructor", s.span[0]))
        return ms

    def common(self, sid) -> bool:
        """A small helper half the program uses (`h`, `fill`, `error`): named along the way, not walked into, or it would crowd out the story."""
        got = self._common.get(sid)
        if got is None:
            callers = {e.src for e in self.lk.inc.get(sid, ()) if e.kind in CALLS and e.conf > 0 and e.src in self.lk.symbols and not is_test(self.lk.symbols[e.src].path)}
            got = self._common[sid] = len(callers) >= 8 and len({self.lk.symbols[c].path for c in callers}) >= 2
        return got

    def trig(self, sid, span, kind="call"):
        """What sets the code at `span` (inside `sid`) going, when it is not simply run in order: a click, an event, a timer, a thread."""
        got = self._x.get(sid)
        if got is None:
            s = self.lk.symbols[sid]
            d = self.p.detail(s.path)
            body = d.file.body if sid.endswith("::") else getattr(d.functions.get(sid), "body", None)
            got = self._x[sid] = (Explainer(self.p, d), body)
        x, body = got
        if not body:
            return None
        try:
            r = trigger(x, body, span, kind)
        except Exception:
            return None
        return r[0] if r else None

    def kids(self, sid):
        """What a function sets to work, in the order its code does it, each once: ('fn', function) or ('class', class it makes).
        A function handed to something that runs it later (`addEventListener("hashchange", route)`) counts too, with what sets it going."""
        out, done, direct = [], set(), set()
        if sid.endswith(("html::", "htm::")):
            for q in self.lk.file_imports.get(sid[:-2], ()):
                if f"{q}::" in self.lk.symbols and not q.endswith("theme.js"):
                    out.append(("fn", f"{q}::", None))
            return out
        for e in sorted(self.lk.out.get(sid, ()), key=lambda e: (e.span[0], e.span[1])):
            s = self.lk.symbols.get(e.dst)
            if e.kind == "ref" and s is not None and e.conf > 0 and s.kind in ("function", "method") and e.dst != sid and not is_test(s.path):
                w = self.trig(sid, e.span, "ref")
                if w and e.dst not in done:
                    done.add(e.dst)
                    self.when[(sid, e.dst)] = w
                    out.append(("fn", e.dst, e))
                continue
            if e.kind not in CALLS or s is None or is_test(s.path) or e.conf == 0:
                continue
            w = self.trig(sid, e.span) if e.kind in ("call", "new") else None
            cls = self.owner(s) if e.kind in ("call", "new") else None
            key = cls or e.dst
            if w is None:
                direct.add(key)
            elif (sid, key) not in self.when:
                self.when[(sid, key)] = w
            elif w not in self.when[(sid, key)] and self.when[(sid, key)].count(", or ") < 2 and (sid, key) not in self.mixed:
                self.when[(sid, key)] += f", or {w}"
            if cls:
                if cls not in done and cls not in self.opened:
                    done.add(cls)
                    out.append(("class", cls, e))
                continue
            if s.kind not in KINDS or e.dst in done or e.dst == sid or s.kind == "module" and e.kind != "http":
                continue
            if self.common(e.dst):
                self.tools.setdefault(sid, []).append(e.dst) if e.dst not in self.tools.get(sid, ()) else None
                continue
            done.add(e.dst)
            out.append(("fn", e.dst, e))
        for _, i, _ in out:                                 # called directly and also handed over: say both
            w = self.when.get((sid, i))
            if w and i in direct and (sid, i) not in self.mixed:
                self.mixed.add((sid, i))
                me = self.lk.symbols[sid]
                self.when[(sid, i)] = (f"as soon as {code(me.path.rsplit('/', 1)[-1])} is loaded, and again {w}" if me.kind == "module"
                                       else f"{w}; {code(me.qual or me.name)} also calls it directly")
        return out

    def run(self):
        # each way in gets a share of the steps as big as the part of the program it leads to, so one big door cannot hide the rest
        reach = {d["sid"]: d.get("reach") or self.reach(d["sid"]) for d in self.doors}
        total = sum(reach.values()) or 1
        for n, d in enumerate(self.doors):
            if len(self.steps) >= LIMIT:
                self.left[d["sid"]] += 1
                continue
            if d["sid"] in self.seen:
                continue
            self.steps.append(self.door_card(d, n))
            share = LIMIT if len(self.doors) == 1 else max(6, round(LIMIT * reach[d["sid"]] / total))
            self.run_from(d["sid"], min(LIMIT, len(self.steps) + share), self.handed_out(d) if d.get("kind") == "library" else ())

    def handed_out(self, d) -> list:
        """What a library's front file hands out, as places to walk to: its classes first (the one named after the
        package, `TinyDB` in `tinydb`, before the rest), the most used first."""
        out = [f"{q}::{x}" for q, v in self.lk.file_imports.get(d["path"], {}).items() if isinstance(v, (list, tuple, set))
               for x in v if not x.startswith("_") and f"{q}::{x}" in self.lk.symbols]
        used = lambda sid: len({e.src for e in self.lk.inc.get(sid, ()) if e.kind in CALLS})
        pkg = d["path"].rsplit("/", 2)[-2].lower() if "/" in d["path"] else ""
        out.sort(key=lambda sid: (sid not in self.lk.classes, self.lk.symbols[sid].name.lower() != pkg, -used(sid)))
        return [("class" if sid in self.lk.classes else "fn", sid, d["sid"], None, 1) for sid in out]

    def run_from(self, start, stop, then=()):
        stack = list(reversed(then)) + [("fn", start, None, None, 0)]
        while stack and len(self.steps) < stop:
            kind, sid, parent, edge, depth = stack.pop()
            if sid in self.seen or sid in self.opened:
                continue
            s = self.lk.symbols[sid]
            if s.path not in self.files:
                self.files.add(s.path)
                self.steps.append(self.file_card(s.path, parent))
            if kind == "class":
                self.opened.add(sid)
                ms = self.members(sid)
                self.seen.update(m.id for m in ms)
                self.steps.append(self.class_card(sid, ms, parent, edge, depth))
                kids, got = [], set()
                for m in ms:
                    for k, i, e in self.kids(m.id):
                        if i not in self.seen and i not in self.opened and i not in got:
                            got.add(i)
                            kids.append((k, i, e, m.id))
            else:
                self.seen.add(sid)
                kids = [(k, i, e, sid) for k, i, e in self.kids(sid) if i not in self.seen and i not in self.opened]
                self.steps.append(self.step_card(sid, parent, edge, depth))
            if depth >= DEPTH:
                for _, i, _, _ in kids:
                    self.left[i] += 1
                continue
            for k, i, e, src in reversed(kids):              # first call first: a stack takes the last one put on
                stack.append((k, i, src, e, depth + 1))
        for _, sid, _, _, _ in stack:
            if sid not in self.seen and sid not in self.opened:
                self.left[sid] += 1

    # ------------------------------------------------------------------ the cards

    def guide(self, what=""):
        """The hand-written guide when there is one, else one worked out from the code (learn.py)."""
        try:
            g = guide_for(self.p)
        except Exception:                                  # a guide is extra: the walk stands without it
            g = None
        if g:
            return g
        try:
            return Learn(self, self.find_doors() if self.picked else self.doors).to_json(what)
        except Exception:
            return None

    def door_card(self, d, n) -> dict:
        kind = d["kind"]
        run = [c for c in self.cmds if c["kind"] in ("run", "test") and c["path"] == d["path"]][:6]
        users = sorted({q for q, i in self.lk.file_imports.items() if d["path"] in i and q != d["path"] and not is_test(q)})
        when = {"page": "when the browser opens the page" if d["path"].endswith((".html", ".htm")) else f"when the app opens the address {code(d['name'])}", "route": f"when a request for {d['name']} arrives: the browser (or another program) asks for that address",
                "server": "when you run it: it sets up the server, which then waits for requests", "notebook": "when you run its cells, one at a time"}.get(kind, "when you run it")
        try:
            opts = self.u.options(d["sid"]) if kind not in ("route", "page") else {}
        except Exception:
            opts = {}
        try:
            outline = self.u.outline(d["sid"])
        except Exception:
            outline = []
        if kind == "server" and users and not run:
            when = f"when {join_and([code(u) for u in users[:3]])} sets it going: it sets up the server, which then waits for requests"
        return {"kind": "door", "n": n + 1, "of": len(self.doors), **{k: d[k] for k in ("sid", "path", "name", "why")}, "type": kind, "when": when,
                "run": run, "default": "" if run or kind in ("route", "page") or kind == "server" and users else self.u.default(d["sid"]), "options": {k: v for k, v in opts.items() if v}, "outline": outline}

    def say(self, sid) -> str:
        s = self.lk.symbols[sid]
        if s.kind == "module":
            return "Its top-level lines run from top to bottom when the file is run. What they use comes next, in the order they use it."
        d, fn = self.p.function(sid)
        if d is None or fn is None:
            return first_sentence(s.doc, 200)
        try:
            return Explainer(self.p, d).function(s, fn)
        except Exception:                                  # one odd function must not stop the walk
            return first_sentence(s.doc, 200)

    def why_here(self, sid, parent, edge) -> dict:
        """What the function that leads here does with it: the line that needs it, said in words."""
        if parent is not None and parent.endswith(("html::", "htm::")):
            return {"text": "The page loads it with a `<script>` tag, so the browser runs it as soon as the page opens.", "notes": [], "path": self.lk.symbols[parent].path, "span": None}
        if parent is not None and edge is None and parent.endswith("__init__.py::"):
            s, pkg = self.lk.symbols[sid], parent[:-len("/__init__.py::")].rsplit("/", 1)[-1]
            name = (s.qual or s.name).split(".")[0]
            return {"text": f"The library hands it out: other programs bring it in with {code(f'from {pkg} import {name}')}.", "notes": [],
                    "path": self.lk.symbols[parent].path, "span": None}
        if parent is None or edge is None:
            return {}
        if edge.kind == "http":
            return {"text": "It is asked for over the network: the browser (or another program) sends a request, and this is the code that answers it.", "notes": [],
                    "path": self.lk.symbols[parent].path, "span": edge.span}
        if edge.kind == "render":
            return {"text": f"It is drawn as part of {code(self.lk.symbols[parent].name)}.", "notes": [], "path": self.lk.symbols[parent].path, "span": edge.span}
        try:
            c = Context(self.p, sid)
            ps = self.lk.symbols[parent]
            d = self.p.detail(ps.path)
            body = d.file.body if parent.endswith("::") else getattr(d.functions.get(parent), "body", None)
            hit = c.find_call(body, edge.span) if body else None
            if not hit:
                return {"text": "", "notes": [], "path": ps.path, "span": edge.span}
            u = c.used([(parent, d, *hit)])[0]
            return {"text": u["text"], "notes": u["notes"], "path": u["path"], "span": u["span"]}
        except Exception:
            return {}

    def step_card(self, sid, parent, edge, depth) -> dict:
        s = self.lk.symbols[sid]
        name = s.path.rsplit("/", 1)[-1] if s.kind == "module" else s.qual or s.name
        callers = {e.src for e in self.lk.inc.get(sid, ()) if e.kind in CALLS and e.src != sid}
        when = self.when.get((parent, sid), "")
        here = self.why_here(sid, parent, edge)
        if when and parent and edge is not None and (parent, sid) not in self.mixed:
            # the line around it only hands it over (to a button, a listener, a thread); what matters is what sets it going
            ps = self.lk.symbols[parent]
            here = {"text": f"{code(ps.qual or ps.name)} hands it over here, to be run {when}.", "notes": here.get("notes", []), "path": ps.path, "span": edge.span}
        return {"kind": "step", "sid": sid if s.kind != "module" else "", "name": name, "what": s.kind, "path": s.path, "span": s.span, "depth": depth,
                "from": (self.lk.symbols[parent].qual or self.lk.symbols[parent].name) if parent else "", "say": self.say(sid),
                "here": here, "also": max(0, len(callers) - 1), "when": when,
                "tools": [{"sid": x, "name": self.lk.symbols[x].name, "path": self.lk.symbols[x].path, "say": self.say(x)} for x in self.tools.get(sid, ())[:8]]}

    def class_card(self, cls, ms, parent, edge, depth) -> dict:
        """A class, met where the program first makes one: what it holds, and each of its functions in a sentence."""
        c = self.lk.symbols[cls]
        init = next((m for m in ms if m.name in ("__init__", "constructor") or m.role == "constructor"), None)
        here = self.why_here(init.id if init else cls, parent, edge) if parent else {}
        say = first_sentence(c.doc, 220) or (self.say(init.id) if init else "") or f"A kind of object called {code(c.name)}."
        rows = []
        for m in ms:
            if m is init:
                continue
            rows.append({"sid": m.id, "name": m.name, "span": m.span, "say": self.say(m.id)})
        auto = sum(1 for m in ms if m.name in DUNDER)
        return {"kind": "class", "sid": cls, "name": c.name, "path": c.path, "span": c.span, "depth": depth, "init": init.id if init else "",
                "from": (self.lk.symbols[parent].qual or self.lk.symbols[parent].name) if parent else "", "say": say, "here": here, "members": rows,
                "when": self.when.get((parent, cls), ""),
                "auto": auto, "fields": sorted(self.lk.classes[cls].fields)[:12] if hasattr(self.lk.classes[cls], "fields") else []}

    def file_card(self, path, parent) -> dict:
        f = self.p.facts[path]
        roles = self.p.once("roles", lambda: file_roles(self.p))
        mod = next((s for s in f.symbols if s.kind == "module"), None)
        about = first_sentence(mod.doc, 260) if mod is not None else ""
        fns = [s for s in f.symbols if s.kind in ("function", "method", "component", "hook")]
        types = [s for s in f.symbols if s.kind in ("class", "struct", "interface", "enum") and not s.parent]
        return {"kind": "file", "path": path, "role": ROLE_SAY.get(roles.get(path, ""), ""), "about": about,
                "count": len(fns), "types": [t.name for t in types[:6]], "together": self.together(path, fns, types),
                "users": sorted({q for q, i in self.lk.file_imports.items() if path in i and q != path and not is_test(q)})[:8]}

    def together(self, path, fns, types) -> list:
        """Why these functions share a file, from what the code shows: a class they serve, data they share, who uses them, how they lean on each other."""
        out = []
        if not fns:
            return ["It holds no functions: only definitions or settings that other files read."]
        if path.endswith(".ipynb"):
            return ["It is a notebook: a person runs its cells one at a time to try the code out, so it shows how the rest is meant to be used."]
        methods = [s for s in fns if s.cls]
        if types and len(methods) >= len(fns) / 2:
            big = Counter(self.lk.symbols[s.cls].name for s in methods if s.cls in self.lk.symbols).most_common(2)
            out.append(f"Most of it is the class{'es' if len(big) > 1 else ''} {join_and([code(n) for n, _ in big])}: the methods of a class sit together because they work on the same object's data.")
        mine = {t.id for t in types}
        parts = []
        for c in types:
            made = []
            for m in self.members(c.id):
                for e in sorted(self.lk.out.get(m.id, ()), key=lambda e: e.span):
                    o = self.owner(self.lk.symbols.get(e.dst)) if e.kind in ("call", "new") else None
                    if o in mine and o != c.id and self.lk.symbols[o].name not in made:
                        made.append(self.lk.symbols[o].name)
            if made:
                parts.append(f"a {code(c.name)} is made of {join_and([code(n) for n in made[:4]])}")
        if parts:
            out.append("Its classes are built from one another: " + "; ".join(parts[:3]) + ". Keeping them in one file keeps the whole thing readable top to bottom.")
        base = Counter(a for t in types for a in self.lk.ancestors(t.id) if a in mine)
        if base and base.most_common(1)[0][1] >= 2:
            b, n = base.most_common(1)[0]
            out.append(f"{n} of its classes build on {code(self.lk.symbols[b].name)}, defined here too: they share what it gives them.")
        d = self.p.detail(path)
        tops = {s.name for s in self.p.facts[path].symbols if s.kind == "variable" and not s.parent}
        if tops:
            share = Counter()
            for s in fns:
                for n in names_used(d.functions.get(s.id), tops):
                    share[n] += 1
            common = [n for n, k in share.most_common(4) if k >= 2]
            if common:
                out.append(f"Several functions use the file's own {join_and([code(n) for n in common])}, so they are kept next to it.")
        inside = outside = 0
        for s in fns:
            callers = {self.lk.symbols[e.src].path for e in self.lk.inc.get(s.id, ()) if e.kind in CALLS and e.src in self.lk.symbols}
            if callers and callers <= {path}:
                inside += 1
            elif callers - {path}:
                outside += 1
        if inside >= 2 and inside >= outside:
            front = [s.name for s in fns if {self.lk.symbols[e.src].path for e in self.lk.inc.get(s.id, ()) if e.kind in CALLS and e.src in self.lk.symbols} - {path}][:3]
            out.append(f"{inside} of its {len(fns)} functions are only used inside the file: smaller steps of the few that other files call"
                       + (f" ({join_and([code(n) for n in front])})" if front else "") + ". Keeping them here hides the details from the rest of the program.")
        users = {q for q, i in self.lk.file_imports.items() if path in i and q != path and not is_test(q)}
        if len(users) >= 4:
            out.append(f"{len(users)} other files use it: it is a shared toolbox, so it lives in one place instead of being copied.")
        elif len(users) == 1:
            out.append(f"Only {code(next(iter(users)))} uses it: it is a part of that file, split off to keep each file about one thing.")
        theme = Counter(w for s in fns for w in set(words(s.name).split()) if len(w) > 3 and w not in ("self", "init", "with", "from", "that", "this"))
        top = theme.most_common(1)
        if top and top[0][1] >= max(3, len(fns) // 2):
            out.append(f"Most of their names share the word {code(top[0][0])}: they are about one subject.")
        return out[:3] or ["Its functions are only loosely related: the file groups them by where they sit in the program rather than by one shared piece of data."]

    # -------------------------------------------------------------------- the whole

    def to_json(self) -> dict:
        self.run()
        o = overview(self.p)
        starts = [{k: d[k] for k in ("sid", "path", "name", "why")} for d in self.doors]
        for r in self.p.web.routes[:6]:                    # a web address is a door into the program too
            if r.handler in self.lk.symbols and not is_test(r.file) and r.handler not in {d["sid"] for d in self.doors}:
                starts.append({"sid": r.handler, "name": f"{r.method} {r.path}", "path": r.file, "why": f"answers {r.method} {r.path}"})
        left = [{"sid": s, "name": self.lk.symbols[s].qual or self.lk.symbols[s].name, "path": self.lk.symbols[s].path} for s, _ in self.left.most_common(12) if s in self.lk.symbols]
        reached = sum(1 for s in self.seen if s in self.lk.symbols and self.lk.symbols[s].kind in ("function", "method", "component", "hook"))
        total = sum(1 for s in self.lk.symbols.values() if s.kind in ("function", "method", "component", "hook") and not is_test(s.path))
        return {"purpose": o["summary"], "about": o["about"], "start": self.start, "starts": starts, "steps": self.steps, "commands": self.cmds, "guide": self.guide(o["summary"]),
                "left": left, "reached": reached, "total": total, "files": len(self.files)}


def walk(project, start=None) -> dict:
    return Walk(project, start or None).to_json()
