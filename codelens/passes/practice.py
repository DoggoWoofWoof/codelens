"""Practice: questions about a repository, made from its code, to answer before the answer is shown.

Reading an explanation feels like learning; having to recall or predict is what makes it stay. Every question here is
made from facts CodeLens has read in the code (who calls what, where a thing is written, which part uses which, what a
docstring says), and every wrong choice is checked to be wrong, so a question is never a trick. Each answer comes with
the line that proves it, to open in the code.
"""
from __future__ import annotations

import posixpath
import random
import re
import zlib
from collections import defaultdict

from .. import ingest
from .context import CALLS
from .explain import first_sentence
from .graph import roles_of
from .journey import shown, wrappers
from .layers import layers
from .tour import entry_points, is_test

ROUND = 10
KINDS = ("calls", "caller", "where", "doc", "layer", "method", "route", "door", "outside")
OUTSIDE_ASK = {
    "net": "talks over the network", "db": "reads or writes a database", "files": "reads or writes files on disk",
    "env": "reads settings from the environment", "proc": "starts another program", "hw": "reads hardware devices",
    "storage": "reads or writes browser storage", "mail": "sends email or messages",
}
OUTSIDE_TEXT = re.compile(r"\b(fetch|axios|request|urlopen|open|read_text|read_bytes|write_text|write_bytes|getenv|environ|execute|query|SELECT|INSERT|UPDATE|DELETE|subprocess|Popen|spawn|localStorage|sessionStorage|sendmail)\b")
NAME = re.compile(r"^[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*){0,2}$")
FN = ("function", "method", "component", "hook")
CALLED = re.compile(r"([A-Za-z_$][\w$]*)\s*\(")
SKIP = {"__init__", "constructor", "main", "__main__", "default", "render", "setUp", "tearDown"}
MAIN = re.compile(r"__name__\s*==\s*['\"]__main__['\"]|\bfunc\s+main\s*\(|\bfn\s+main\s*\(|\bint\s+main\s*\(|\bstatic\s+void\s+main\s*\(")   # a file that also runs on its own


class Practice:
    def __init__(self, p):
        self.p, self.lk = p, p.linker
        roles = roles_of(p)
        code = lambda path: roles.get(path) not in ("test", "config") and not is_test(path)
        self.files = sorted(f for f in p.facts if code(f) and p.facts[f].loc > 0)
        syms = self.lk.symbols
        self.named = {}                                     # any symbol -> the named function or class it is written in

        def named(s):
            seen = 0
            while s is not None and s.anonymous and s.parent and seen < 20:
                s, seen = syms.get(s.parent), seen + 1
            return s if s is not None and not s.anonymous else None
        for sid, s in syms.items():
            n = named(s)
            if n is not None:
                self.named[sid] = n.id
        wraps = set(wrappers(p).values())                   # a file wrapped whole in `(() => { ... })()`: its functions are the file's own
        nested = lambda s: bool(s.parent) and s.parent in syms and syms[s.parent].kind in FN and s.parent not in wraps     # a helper inside a function: too small to ask about
        ok = lambda s: (s.kind in FN or s.kind == "class") and not s.anonymous and not nested(s) and code(s.path) and NAME.match(shown(self.lk, s)) and s.name not in SKIP and len(s.name) > 2 and not s.name.startswith("__")
        self.fns = [s for s in syms.values() if ok(s)]
        self.ok = {s.id for s in self.fns}
        self.callers, self.callees, self.at = defaultdict(set), defaultdict(set), {}
        for src, es in self.lk.out.items():
            a = self.named.get(src)
            if a is None or a not in self.ok:
                continue
            for e in es:
                b = e.dst
                if e.kind in CALLS and e.conf > 0 and b in self.ok and b != a and e.kind != "http":
                    self.callees[a].add(b)
                    self.callers[b].add(a)
                    self.at.setdefault((a, b), (syms[src].path, e.span))
        self._src, self._called, self._runs = {}, {}, {}
        self.by_name = defaultdict(list)
        for s in syms.values():
            self.by_name[s.name].append(s)

    # ------------------------------------------------------------------ helpers

    def q(self, s) -> str:
        return shown(self.lk, s)

    def text(self, s) -> str:
        lines = self._src.get(s.path)
        if lines is None:
            try:
                lines = self._src[s.path] = ingest.read_source(self.p.root, s.path).split("\n")
            except OSError:
                lines = self._src[s.path] = []
        return "\n".join(lines[s.span[0] - 1:s.span[2]])

    def called(self, s) -> set:
        """Every name the code of `s` calls, linked or not: `x.relu()` on a value whose class nothing says counts too,
        so a wrong choice can never be something the code does call after all."""
        got = self._called.get(s.id)
        if got is None:
            got = self._called[s.id] = set(CALLED.findall(self.text(s))) | {self.sym(b).name for b in self.callees[s.id]}
        return got

    def sym(self, sid):
        return self.lk.symbols[sid]

    def choice(self, s) -> dict:
        return {"text": f"`{self.q(s)}`", "sid": s.id, "path": s.path, "note": posixpath.basename(s.path)}

    def near(self, rnd, around, bad, n=3, names=(), fine=lambda s: True) -> list:
        """n functions that are not in `bad`, the ones written near `around` first, so a wrong choice still looks likely."""
        names = {self.sym(b).name for b in bad if b in self.lk.symbols} | set(names)
        good = lambda s: s.id not in bad and s.name not in names and s.kind != "class" and fine(s)
        same = [s for s in self.fns if s.path == around.path and good(s)]
        rnd.shuffle(same)
        out = same[:n]
        if len(out) < n:
            folder = posixpath.dirname(around.path)
            more = [s for s in self.fns if s.path != around.path and posixpath.dirname(s.path) == folder and good(s)]
            rnd.shuffle(more)
            out += more[:n - len(out)]
        if len(out) < n:
            rest = [s for s in rnd.sample(self.fns, min(300, len(self.fns))) if good(s) and s not in out]
            out += rest[:n - len(out)]
        seen, uniq = set(), []
        for s in out:
            if self.q(s) not in seen:
                seen.add(self.q(s))
                uniq.append(s)
        return uniq if len(uniq) == n else []

    def make(self, rnd, kind, ask, right, wrong, why, show, sid=None, subject="") -> dict | None:
        seen, keep = {right["text"]}, []
        for w in wrong:                        # copied files repeat a comment or a name: two choices that read the same are no choice
            if w["text"] not in seen:
                seen.add(w["text"])
                keep.append(w)
        if len(keep) < 3:
            return None
        opts = [right] + keep[:3]
        rnd.shuffle(opts)
        return {"id": f"{kind}:{subject}", "kind": kind, "ask": ask, "choices": opts, "answer": opts.index(right), "why": why, "show": show, "sid": sid}

    # ---------------------------------------------------------------- the questions

    def subjects(self, kind) -> list:
        if kind == "calls":
            return [s.id for s in self.fns if s.kind in FN and len(self.callees[s.id]) >= 1]
        if kind == "caller":
            return [s.id for s in self.fns if 1 <= len(self.callers[s.id]) <= 6]
        if kind == "where":
            return [s.id for s in self.fns if len(self.callers[s.id]) >= 2 and len(self.by_name[s.name]) == 1 and len(self.files) >= 4]
        if kind == "doc":
            return [s.id for s in self.fns if len(first_sentence(s.doc, 200)) >= 25]
        if kind == "method":
            return [s.id for s in self.fns if s.kind == "method" and s.cls in self.lk.symbols and sum(1 for x in self.by_name[s.name] if x.cls) == 1]
        if kind == "route":
            return [str(i) for i, r in enumerate(self.p.web.routes) if r.handler in self.lk.symbols and not is_test(r.file)]
        if kind == "layer":
            L = layers(self.p)
            return [x["id"] for x in L["parts"] if x["uses"] and len(L["parts"]) >= 5]
        if kind == "door":
            from .journey import doors
            return [d["path"] for d in doors(self.p) if d.get("kind") != "route"] if len(self.files) >= 5 else []
        if kind == "outside":
            return sorted(self._outside()[0])
        return []

    def ask(self, kind, subject, rnd):
        return getattr(self, "ask_" + kind)(subject, rnd)

    def ask_calls(self, sid, rnd):
        a = self.sym(sid)
        picks = sorted(self.callees[sid])
        c = self.sym(rnd.choice(picks))
        path, span = self.at[(sid, c.id)]
        wrong = self.near(rnd, c, self.callees[sid] | {sid}, names=self.called(a))
        return self.make(rnd, "calls", f"`{self.q(a)}` calls one of these. Which one?", self.choice(c), [self.choice(s) for s in wrong],
                         f"Line {span[0]} of `{path}` calls `{self.q(c)}`." + (f" `{self.q(a)}` calls {len(picks)} functions here in all." if len(picks) > 1 else ""),
                         {"path": path, "span": span}, sid, sid)

    def ask_caller(self, sid, rnd):
        x = self.sym(sid)
        ks = sorted(self.callers[sid])
        k = self.sym(rnd.choice(ks))
        path, span = self.at[(k.id, sid)]
        bad = set(self.callers[sid]) | {sid}
        wrong = self.near(rnd, k, bad, fine=lambda s: x.name not in self.called(s))
        return self.make(rnd, "caller", f"Which of these calls `{self.q(x)}`?", self.choice(k), [self.choice(s) for s in wrong],
                         f"`{self.q(k)}` calls it at line {span[0]} of `{path}`." + (f" It is called from {len(ks)} functions in all." if len(ks) > 1 else " Nothing else calls it."),
                         {"path": path, "span": span}, sid, sid)

    def ask_where(self, sid, rnd):
        x = self.sym(sid)
        has = {s.path for s in self.by_name[x.name]}
        others = [f for f in self.files if f not in has and f != x.path]
        same = [f for f in others if posixpath.splitext(f)[1] == posixpath.splitext(x.path)[1]]
        pool = same if len(same) >= 3 else others
        wrong = rnd.sample(pool, 3) if len(pool) >= 3 else []
        file = lambda f: {"text": f"`{f}`", "path": f}
        return self.make(rnd, "where", f"Which file is `{self.q(x)}` written in?", file(x.path), [file(f) for f in wrong],
                         f"`{self.q(x)}` is written at line {x.span[0]} of `{x.path}`, and {len(self.callers[sid])} functions use it.", {"path": x.path, "span": x.name_span}, sid, sid)

    def ask_doc(self, sid, rnd):
        x = self.sym(sid)
        said = first_sentence(x.doc, 200)
        pool = [s for s in self.fns if s.id != sid and len(first_sentence(s.doc, 200)) >= 25 and first_sentence(s.doc, 200) != said]
        same = [s for s in pool if s.path == x.path]
        rnd.shuffle(same)
        rest = [s for s in pool if s.path != x.path]
        rnd.shuffle(rest)
        wrong = (same + rest)[:12]
        hide = lambda t, s: re.sub(r"\b" + re.escape(s.name) + r"\b", "…", t) if len(s.name) > 2 else t
        line = lambda s: {"text": hide(first_sentence(s.doc, 200), s), "sid": s.id, "path": s.path, "note": f"{self.q(s)}, in {posixpath.basename(s.path)}"}
        return self.make(rnd, "doc", f"Which sentence describes what `{self.q(x)}` does?", line(x), [line(s) for s in wrong],
                         f"It is the first sentence of the comment the author wrote for `{self.q(x)}`, at line {x.span[0]} of `{x.path}`.", {"path": x.path, "span": x.span}, sid, sid)

    def ask_method(self, sid, rnd):
        m = self.sym(sid)
        c = self.sym(m.cls)
        has = {x.cls for x in self.by_name.get(m.name, ()) if x.cls}
        classes = [s for s in self.lk.symbols.values() if s.kind == "class" and s.id != c.id and not s.anonymous and NAME.match(s.name)
                   and s.id not in has and s.name != c.name and not has & set(self.lk.ancestors(s.id))]     # a class that inherits it has it too
        same = [s for s in classes if s.path == c.path]
        rnd.shuffle(same)
        rest = [s for s in classes if s.path != c.path]
        rnd.shuffle(rest)
        wrong = (same + rest)[:3]
        return self.make(rnd, "method", f"Which class is the method `{m.name}` written in?", self.choice(c), [self.choice(s) for s in wrong],
                         f"`{c.name}` defines `{m.name}` at line {m.span[0]} of `{m.path}`.", {"path": m.path, "span": m.name_span}, sid, sid)

    def ask_route(self, i, rnd):
        r = self.p.web.routes[int(i)]
        h = self.sym(r.handler)
        same = {x.handler for x in self.p.web.routes if (x.method, x.path) == (r.method, r.path)}      # copies of one server answer the same request
        others = [self.sym(x.handler) for x in self.p.web.routes if x.handler not in same and x.handler in self.lk.symbols]
        seen, wrong = {h.qual or h.name}, []
        for s in rnd.sample(others, len(others)):
            if self.q(s) not in seen:
                seen.add(self.q(s))
                wrong.append(s)
        if len(wrong) < 3:
            wrong += self.near(rnd, h, {h.id} | same | {s.id for s in wrong}, 3 - len(wrong))
        return self.make(rnd, "route", f"A request for `{r.method} {r.path}` arrives. Which function answers it?", self.choice(h), [self.choice(s) for s in wrong[:3]],
                         f"Line {r.span[0]} of `{r.file}` sets `{self.q(h)}` to answer `{r.method} {r.path}`.", {"path": r.file, "span": r.span}, h.id, i)

    def ask_layer(self, u, rnd):
        L = layers(self.p)
        parts = {x["id"]: x for x in L["parts"]}
        uses = {e["to"]: e for e in L["edges"] if e["from"] == u}
        v = rnd.choice(sorted(uses))
        wrong = [x for x in sorted(parts) if x != u and x not in uses and not self.reaches(L, u, x)]
        rnd.shuffle(wrong)
        name = lambda x: parts[x]["name"]
        part = lambda x: {"text": f"`{name(x)}`", "path": parts[x]["path"] or (x if x in self.p.facts else "")}
        names = ", ".join(f"`{n}`" for n in uses[v]["names"][:4])
        return self.make(rnd, "layer", f"`{name(u)}` uses code from one of these parts. Which?", part(v), [part(x) for x in wrong[:3]],
                         f"`{name(u)}` uses {names or 'code'} from `{name(v)}`" + (f", and {len(uses) - 1} other part{'s' if len(uses) > 2 else ''} too." if len(uses) > 1 else ", and no other part."),
                         None, None, u)

    def reaches(self, L, u, x) -> bool:
        """Does part `u` bring in part `x` (an import) or name it in a call, linked or not?"""
        if L["by"] == "symbol":
            return u in self.lk.symbols and x in self.lk.symbols and self.sym(x).name in self.called(self.sym(u))
        inside = lambda f, part: f == part or f.startswith(part + "/")
        mine = [f for f in self.p.facts if inside(f, u)]
        return any(inside(q, x) for f in mine for q in self.lk.file_imports.get(f, ()))

    def ask_door(self, path, rnd):
        from .journey import doors
        ds = doors(self.p)
        d = next(x for x in ds if x["path"] == path)
        gone = {x["path"] for x in ds} | {e["path"] for e in self.p.once("entries", lambda: entry_points(self.p))}
        for g in self.p.web.pages:                          # a page the framework draws for an address is an action of its own
            gone.add(g.file)
            if g.component in self.lk.symbols:
                gone.add(self.lk.symbols[g.component].path)
        used = {q for i in self.lk.file_imports.values() for q in i}
        pool = [f for f in self.files if f not in gone and f in used and not f.endswith((".html", ".htm")) and not self.runs(f)]     # brought in by others, never started alone
        wrong = rnd.sample(pool, 3) if len(pool) >= 3 else []
        file = lambda f: {"text": f"`{f}`", "path": f}
        if d.get("kind") == "library":                     # a library does not start: a program that uses it comes in at its front
            ask, rest = ("Which of these files is the front of the library: the one a program that uses it brings in?",
                         "The other three are brought in by the library's own files: a program reaches them through the front.")
        else:
            ask, rest = ("Which of these files is a way into the program: a place where it starts?",
                         "The other three are brought in by other files, so they run only when something else uses them.")
        return self.make(rnd, "door", ask, file(path), [file(f) for f in wrong], f"`{path}` {d['why']}. {rest}", {"path": path, "span": None}, d["sid"], path)

    def _outside(self):
        if not hasattr(self, "_out"):
            from .glance import Glance, glance
            glance(self.p)
            g = self.p.once("glance_obj", lambda: Glance(self.p))
            outside_sids = set(g.outside_all)
            picks = {}
            for sid in self.ok:
                if self.sym(sid).kind not in FN:
                    continue
                hits = [(k, title, why) for k, title, why in g.outside_all.get(sid, ()) if k in OUTSIDE_ASK]
                if hits:
                    picks[sid] = hits
            self._out = (picks, outside_sids)
        return self._out

    def ask_outside(self, sid, rnd):
        picks, outside_sids = self._outside()
        s = self.sym(sid)
        key, _, why = rnd.choice(sorted(picks[sid]))
        wrong = self.near(rnd, s, outside_sids | {sid},
                          fine=lambda x: x.id not in outside_sids and not (self.callees[x.id] & outside_sids) and not OUTSIDE_TEXT.search(self.text(x)))
        return self.make(rnd, "outside", f"Which of these reaches outside the program ({OUTSIDE_ASK[key]})?",
                         self.choice(s), [self.choice(w) for w in wrong],
                         f"`{self.q(s)}` {why}. The other three stay inside the program's own code.",
                         {"path": s.path, "span": s.span}, sid, sid)

    def runs(self, f) -> bool:
        got = self._runs.get(f)
        if got is None:
            try:
                got = MAIN.search(ingest.read_source(self.p.root, f)) is not None
            except (OSError, ValueError):
                got = True                                  # unread: not offered as a file that never starts
            self._runs[f] = got
        return got

    # -------------------------------------------------------------------- a round

    def where_of(self, kind, subject) -> str:
        """The file a question is about, to keep a round inside one part of the repository."""
        if kind == "route":
            return self.p.web.routes[int(subject)].file
        if kind == "door":
            return subject
        s = self.lk.symbols.get(subject)
        return s.path if s else ""

    def round(self, seed=0, again=(), n=ROUND, scope=()) -> dict:
        rnd = random.Random(seed)
        inside = (lambda k, s: any(self.where_of(k, s) == x or self.where_of(k, s).startswith(x + "/") for x in scope)) if scope else None
        out, used = [], set()
        for qid in again:                                   # the ones missed last time come first
            kind, _, subject = qid.partition(":")
            if kind in KINDS and subject and qid not in used:
                try:
                    q = self.ask(kind, subject, random.Random(zlib.crc32(f"{seed}:{qid}".encode())))
                except (KeyError, IndexError, ValueError, StopIteration, AttributeError):
                    q = None
                if q is not None:
                    q["again"] = True
                    out.append(q)
                    used.add(qid)
            if len(out) >= n // 2:
                break
        pools = {}
        for k in KINDS:
            try:
                pools[k] = self.subjects(k)
            except Exception:                               # one kind of question going wrong must not stop the others
                pools[k] = []
            if inside:
                pools[k] = [s for s in pools[k] if k not in ("layer", "outside") and inside(k, s)]
            rnd.shuffle(pools[k])
        have = {k: len(v) for k, v in pools.items()}
        kinds = [k for k in KINDS if pools[k]]
        rnd.shuffle(kinds)                                  # a different mix each round: a fixed order never reaches the last kinds
        tries = 0
        while len(out) < n and kinds and tries < n * 12:
            k = kinds[tries % len(kinds)]
            tries += 1
            if not pools[k]:
                kinds.remove(k)
                continue
            subject = pools[k].pop()
            if f"{k}:{subject}" in used:
                continue
            try:
                q = self.ask(k, subject, rnd)
            except (KeyError, IndexError, ValueError, StopIteration, AttributeError):
                q = None
            if q is not None:
                used.add(q["id"])
                out.append(q)
        return {"seed": seed, "questions": out, "kinds": {k: v for k, v in have.items() if v}}


def practice(p, seed=0, again=(), scope=(), n=ROUND) -> dict:
    pr = p.once("practice", lambda: Practice(p))
    return pr.round(seed, again, n, tuple(scope))
