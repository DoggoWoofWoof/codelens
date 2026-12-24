"""Follow one action through the code, end to end: a click, a request, a command, from where it enters to where it ends.

Reading files one at a time shows parts; following one real action shows how they work together. A journey starts at a
way into the program (a page, a web address, a script, a command) and goes through every function it sets to work, in
the order the code does it, one line each: what runs, where it is written, which line called it, and which layer of the
program it is in (layers.py). A function handed to something that runs it later (a button, a listener, a timer) is not
followed at once: it is its own action, which happens when that thing fires, and the journey says so and links to it.
Each step also carries two functions that are not the next step, so a reader can guess before it is shown.
"""
from __future__ import annotations

import posixpath
import random
import re
import zlib

from .. import ingest
from .context import CALLS
from .explain import first_sentence
from .layers import layers
from .tour import is_test
from .walk import REACT, Walk, drawing

STEPS = 70          # steps in one journey: one action, short enough to keep in mind
DEPTH = 10
CALLED = re.compile(r"([A-Za-z_$][\w$]*)\s*\(")
PLAIN_NAME = re.compile(r"^[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*){0,2}$")     # a name a reader could guess, not `grip.g.addEventListener('pointerdown').move`
LANG = {"python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java", "c": "C", "go": "Go", "rust": "Rust", "html": "HTML"}


def doors(p) -> list:
    return p.once("doors", lambda: Walk(p).doors)


class MOUNT:                       # how React reaches a class component's own functions: it runs them itself, from no line of the program
    kind, span = "mount", None


RUNS_AT_ONCE = re.compile(r"^\}?\s*\)?\s*\(")


def wrappers(p) -> dict:
    """file -> the one nameless function its whole code is written in, `(() => { ... })()`, run the moment the file loads.
    The same rule as the Map: a file with no named code at its top and exactly one such function."""
    def make():
        lk, tops, named = p.linker, {}, set()
        for s in lk.symbols.values():
            if s.kind == "module" or s.parent or s.cls:
                continue
            if s.anonymous and s.kind == "function":
                tops.setdefault(s.path, []).append(s.id)
            elif s.kind != "variable":
                named.add(s.path)
        out = {}
        for f, ids in tops.items():
            if len(ids) != 1 or f in named:
                continue
            s = lk.symbols[ids[0]]
            try:
                lines = ingest.read_source(p.root, f).split("\n")
            except (OSError, ValueError):
                continue
            if not s.span or s.span[2] > len(lines):
                continue
            after = "\n".join([lines[s.span[2] - 1][s.span[3]:]] + lines[s.span[2]:s.span[2] + 2])
            if RUNS_AT_ONCE.match(after):                    # `})();` runs it now; `});` after addEventListener("load", ...) does not
                out[f] = s.id
        return out
    return p.once("wrappers", make)


def shown(lk, s) -> str:
    """`callback.byId` reads `byId`: a nameless function it is written in is not part of its name."""
    q = s.qual or s.name
    a = lk.symbols.get(s.parent) if s.parent else None
    while a is not None:
        aq = a.qual or a.name
        if a.anonymous and q.startswith(aq + "."):
            return q[len(aq) + 1:]
        a = lk.symbols.get(a.parent) if a.parent else None
    return q


class Journey:
    def __init__(self, p, sid):
        self.p, self.lk = p, p.linker
        self.sid = sid
        self.w = Walk(p, sid)
        L = layers(p)
        self.by_symbol = L["by"] == "symbol"
        self.parts = sorted((x["id"] for x in L["parts"]), key=len, reverse=True)
        self.rnd = random.Random(zlib.crc32(sid.encode()))
        self.fns = None
        self._kids, self._text = {}, {}

    def said(self, sid) -> set:
        """Every name the code of `sid` calls in its text, linked or not: `x.backward()` on a value of a class nothing names
        is a call too, so it is never offered as a wrong guess."""
        s = self.lk.symbols[sid]
        if s.kind == "module" or not s.span:
            return set()
        lines = self._text.get(s.path)
        if lines is None:
            try:
                lines = self._text[s.path] = ingest.read_source(self.p.root, s.path).split("\n")
            except (OSError, ValueError):
                lines = self._text[s.path] = []
        return set(CALLED.findall("\n".join(lines[s.span[0] - 1:s.span[2]])))

    def part(self, s) -> str:
        if self.by_symbol:
            while (s.parent or s.cls) and (s.parent or s.cls) in self.lk.symbols:
                s = self.lk.symbols[s.parent or s.cls]
            return s.id if s.id in self.parts else ""
        return next((u for u in self.parts if s.path == u or s.path.startswith(u + "/")), "")

    def name(self, s) -> str:
        return posixpath.basename(s.path) if s.kind == "module" else shown(self.lk, s)

    def lang(self, s) -> str:
        f = self.p.facts.get(s.path)
        return f.lang if f is not None else ""

    def say(self, sid) -> str:
        s = self.lk.symbols[sid]
        if s.kind == "module":
            return "Its top-level lines run from top to bottom as soon as it is loaded."
        if wrappers(self.p).get(s.path) == sid:
            return "Its code is all inside one nameless function, `(() => { ... })()`, which runs the moment the file is loaded."
        if s.doc:
            return first_sentence(s.doc, 180)
        return first_sentence(self.w.say(sid), 180)

    def decoys(self, parent, sid) -> list:
        """Two functions the step before does not set to work: wrong answers to "what runs next?", from nearby code so they look likely."""
        if not parent:
            return []
        called = {e.dst for e in self.lk.out.get(parent, ()) if e.kind in CALLS or e.kind == "ref"}
        words = self.said(parent)
        me = self.lk.symbols[sid]
        if self.fns is None:
            self.fns = {}
            for s in self.lk.symbols.values():
                if s.kind in ("function", "method", "component") and not s.anonymous and s.name not in ("__init__", "constructor") and PLAIN_NAME.match(s.qual or s.name):
                    self.fns.setdefault(s.path, []).append(s)
        ok = lambda s: s.id not in called and s.id not in (parent, sid) and s.name != me.name and s.name not in words
        pool = [s for s in self.fns.get(me.path, ()) if ok(s)]
        if len(pool) < 2:
            pool += [s for s in self.fns.get(self.lk.symbols[parent].path, ()) if ok(s) and s not in pool]
        if len(pool) < 2:
            pool += [s for s in self.rnd.sample(list(self.lk.symbols.values()), min(200, len(self.lk.symbols)))
                     if s.kind in ("function", "method", "component") and not s.anonymous and PLAIN_NAME.match(s.qual or s.name) and ok(s) and s not in pool]
        names, uniq = {self.name(me)}, []
        for s in pool:                                      # `@overload` writes one method several times: one choice each
            if self.name(s) not in names:
                names.add(self.name(s))
                uniq.append(s)
        pick = self.rnd.sample(uniq, 2) if len(uniq) >= 2 else uniq
        return [{"sid": s.id, "name": self.name(s), "path": s.path} for s in pick]

    def kids(self, run):
        got = self._kids.get(run)
        if got is None:
            got = self._kids[run] = self.mount(run) if self.drawn(run) else self.w.kids(run)
        return got

    def drawn(self, cls) -> bool:
        """A class component: a JavaScript or TypeScript class with a `render`, which React runs to draw it."""
        return cls in self.lk.classes and self.lang(self.lk.symbols[cls]) in ("javascript", "typescript") and any(m.name == "render" for m in self.w.members(cls))

    def mount(self, cls) -> list:
        """A class component React draws: React runs its constructor, then `render`, and `componentDidMount` once it is on
        the screen, which is an action of its own."""
        ms = {m.name: m for m in self.w.members(cls)}
        out = []
        for n in REACT:
            if n in ms:
                if n == "componentDidMount":
                    self.w.when[(cls, ms[n].id)] = "once it is first on the screen"
                out.append(("fn", ms[n].id, MOUNT))
        return out

    def grow(self, most_depth, cap):
        """The steps, first call first, down to `most_depth` calls deep: at most `cap` of them."""
        lk, w = self.lk, self.w
        steps, seen = [], set()
        stack = [("fn", self.sid, None, None, 0)]
        while stack and len(steps) < cap:
            kind, sid, parent, edge, depth = stack.pop()
            s = lk.symbols[sid]
            run = sid
            if kind == "class" and edge is not None and edge.kind == "render" and self.drawn(sid):
                run = sid                                       # drawn by React: its steps are what React runs, in order
            elif kind == "class":
                init = next((m for m in w.members(sid) if m.name in ("__init__", "constructor") or m.role == "constructor"), None)
                run = init.id if init is not None else None
            elif s.kind == "module" and not w.kids(sid) and wrappers(self.p).get(s.path):
                run = wrappers(self.p)[s.path]                 # the file's code is one function that runs at once: go on into it
            ps = lk.symbols.get(parent) if parent else None
            here = lk.symbols[run] if run else s
            step = {"sid": sid, "run": run or "", "name": self.name(s), "kind": "class" if kind == "class" else s.kind, "path": here.path, "span": here.span,
                    "depth": depth, "from": self.name(ps) if ps is not None else "", "parent": parent or "", "how": edge.kind if edge is not None else ("script" if parent else ""),
                    "line": {"path": ps.path, "span": edge.span} if edge is not None and edge.span and ps is not None else None,
                    "lang": LANG.get(self.lang(here), self.lang(here)), "part": self.part(here), "later": "", "again": False, "deeper": 0}
            if ps is not None and self.lang(ps) != self.lang(here) and self.lang(ps) and self.lang(here):
                step["cross"] = (f"from {LANG.get(self.lang(ps), self.lang(ps))} to {step['lang']}" + (", over the network" if step["how"] == "http" else ""))
            when = w.when.get((parent, sid), "") if parent else ""
            steps.append(step)
            if when and (parent, sid) not in w.mixed:
                step["later"] = when                        # handed over to run later: its own action, not part of this one
                continue
            if run is None:
                continue
            if run in seen:
                step["again"] = True
                continue
            seen.add(run)
            kids = self.kids(run)
            if depth >= most_depth:
                step["deeper"] = len(kids)
                continue
            for k, i, e in reversed(kids):                  # first call first: a stack takes the last one put on
                stack.append((k, i, run, e, depth + 1))
        return steps, len(stack)

    def run(self) -> dict:
        """As many calls deep as fit: the whole action at its top levels first, so one deep branch cannot hide the rest."""
        best = None
        for d in range(1, DEPTH + 1):
            steps, left = self.grow(d, STEPS + 1)
            if len(steps) > STEPS:
                best = best or self.grow(d, STEPS)
                break
            best = (steps, left)
            if not any(st["deeper"] for st in steps):
                break
        steps, left = best
        for st in steps:
            st["tools"] = [self.lk.symbols[x].name for x in self.w.tools.get(st["run"], ())[:6]] if st["run"] else []
            cands = []
            if st["run"] and st["run"] in self.lk.symbols:
                seen_c = set()
                for e in self.lk.out.get(st["run"], ()):
                    if e.kind in CALLS or e.dst in self.lk.table_targets:
                        for m in self.lk.dispatch_targets(e.dst):
                            if m not in seen_c:
                                seen_c.add(m)
                                ms = self.lk.symbols[m]
                                cands.append({"sid": m, "name": self.name(ms), "path": ms.path, "span": ms.span})
            if cands:
                st["candidates"] = cands[:8]
            if st["later"]:
                st["say"] = self.say(st["run"]) if st["run"] else ""
            elif self.drawn(st["run"]):
                c = self.lk.symbols[st["run"]]
                st["say"] = first_sentence(c.doc, 180) or drawing(c, self.w.members(c.id))
            elif st["kind"] == "module" and st["run"] != st["sid"]:
                st["say"] = self.say(st["sid"]) + " " + self.say(st["run"])
            elif not st["run"]:
                st["say"] = f"Makes a new `{st['name']}`; it has no constructor of its own, so nothing more runs yet."
            else:
                st["say"] = self.say(st["run"])
            st["decoys"] = self.decoys(st["parent"], st["run"]) if st["run"] and st["parent"] and not st["later"] and not st["parent"].endswith(("html::", "htm::")) else []
        through = []
        for st in steps:
            if st["part"] and not st["later"] and st["part"] not in through:
                through.append(st["part"])
        start = self.lk.symbols[self.sid]
        return {"sid": self.sid, "name": self.name(start), "path": start.path, "steps": steps, "left": left, "through": through,
                "langs": sorted({st["lang"] for st in steps if st["lang"]}), "later": sum(1 for st in steps if st["later"]),
                "deep": max((st["depth"] for st in steps), default=0)}


USES, EACH = 8, 3          # actions offered for a library, and at most this many from one class


def uses(p, d) -> list:
    """A library's front file is entered by the programs that use it, through what it hands out. Its functions and each class's
    busiest public methods (the constructor when it does work) are actions of their own, the most used first. One that calls
    nothing here has no road to follow, so it is left out."""
    lk = p.linker
    got = []
    for q, v in lk.file_imports.get(d["path"], {}).items():
        if not isinstance(v, (list, tuple, set)):
            continue
        for x in v:
            sid = f"{q}::{x}"
            if x.startswith("_") or sid not in lk.symbols:
                continue
            if sid in lk.classes:
                for m in lk.classes[sid].members.values():
                    s = lk.symbols.get(m)
                    if s and s.kind in ("method", "function") and (not s.name.startswith("_") or s.name in ("__init__", "constructor")):
                        got.append((sid, m))
            elif lk.symbols[sid].kind in ("function", "method"):
                got.append((sid, sid))
    work = lambda sid: sum(1 for e in lk.out.get(sid, ()) if e.kind in CALLS)
    used = lambda sid: len({e.src for e in lk.inc.get(sid, ()) if e.kind in CALLS})
    pkg = d["path"].rsplit("/", 2)[-2].lower() if "/" in d["path"] else ""          # `TinyDB` in `tinydb` first: the class a program makes
    got = sorted({g for g in got if work(g[1])}, key=lambda g: (lk.symbols[g[0]].name.lower() != pkg, -(used(g[1]) + work(g[1])), lk.symbols[g[1]].path, lk.symbols[g[1]].span[0]))
    out, per = [], {}
    for owner, sid in got:
        if per.get(owner, 0) >= EACH:
            continue
        per[owner] = per.get(owner, 0) + 1
        s = lk.symbols[sid]
        out.append({"sid": sid, "name": s.qual or s.name, "kind": "use", "path": s.path,
                    "why": f"handed out by `{d['path']}`: a program that uses the library calls it"})
        if len(out) >= USES:
            break
    return out


PAGES = 8                  # pages offered as ways in


def inner(p, sid: str) -> str:
    """A file a framework loads (a Next layout, a component file) does nothing at its top level: its action is its one function."""
    lk = p.linker
    if not sid.endswith("::") or sid.endswith(("html::", "htm::")) or any(e.kind in CALLS for e in lk.out.get(sid, ())):
        return sid
    path = sid[:-2]
    tops = [s.id for s in lk.symbols.values() if s.path == path and not s.parent and s.id != sid and s.kind in ("function", "class", "component") and not s.anonymous]
    return tops[0] if len(tops) == 1 else sid


def pages(p, have: set) -> list:
    """The pages of a web app the framework draws for an address (Next, React Router, Expo), or desktop screen actions (@FXML): each one an action."""
    out = []
    for g in sorted(p.web.pages, key=lambda g: (g.path.count("/"), g.path)):
        if g.kind in ("next", "router", "expo") and g.component in p.linker.symbols and g.component not in have and not is_test(g.file):
            have.add(g.component)
            out.append({"sid": g.component, "name": g.path, "kind": "page", "path": g.file, "why": f"the page at the address `{g.path}`: the framework draws it"})
    if not out:
        fxml = [s for s in p.linker.symbols.values()
                if "FXML" in s.decorators and s.id not in have and not is_test(s.path) and any(e.kind in CALLS for e in p.linker.out.get(s.id, ()))]
        fxml.sort(key=lambda s: (-len(p.linker.out.get(s.id, ())), s.path, s.span[0]))
        for s in fxml[:PAGES]:
            have.add(s.id)
            out.append({"sid": s.id, "name": s.qual or s.name, "kind": "page", "path": s.path, "why": "run from its JavaFX screen when the user triggers it"})
    return out[:PAGES]


def journey(p, start: str | None) -> dict:
    ds = doors(p)
    acts = [{"sid": inner(p, d["sid"]), "name": d["name"], "why": d["why"], "kind": d.get("kind", ""), "path": d["path"]} for d in ds]
    acts += pages(p, {a["sid"] for a in acts})
    for d in ds:
        if d.get("kind") == "library":
            have = {a["sid"] for a in acts}
            acts += [a for a in uses(p, d) if a["sid"] not in have]
    first = next((a for a in acts if a["kind"] == "use"), None) if acts and acts[0]["kind"] == "library" else None     # a front file's own lines only bring things in
    sid = inner(p, start) if start in p.linker.symbols else (first or acts[0])["sid"] if acts else None     # a file picked in Layers: the same action as its chip
    return {"actions": acts, "journey": p.once(f"journey:{sid}", lambda: Journey(p, sid).run()) if sid else None}
