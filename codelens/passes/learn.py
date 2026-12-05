"""A guide for any repository, worked out from its code: the order to learn it in, from the bottom up.

The hand-written guides (guides.py) teach the way good tutorials do: first the piece everything else is made of, then what is
made from it, then the programs that put it all to work, then the tests. This finds the same order in any repository. It
splits the code into units (a class with its methods, or a file's own functions), links each unit to the units it uses, and
lists them with what they rely on first, starting from each way into the program in the order a person would use them.
Only the sentences differ: here they come from the code, its docstrings and its comments, not from a person."""
from __future__ import annotations

import heapq
import re
from collections import Counter

from .context import CALLS
from .explain import Explainer, code, first_sentence, join_and
from .notes import clean
from .tour import is_test

DOORS, OTHERS, PARTS = 6, 12, 6     # chapters for ways in, chapters for the rest, parts named in one chapter
FN = ("function", "method", "component", "hook")
DOOR_TITLE = {"page": "The page", "route": "Answering requests", "server": "Answering requests", "notebook": "Trying it out", "script": "Running it"}
OPS = {"__add__": "`+`", "__radd__": "`+`", "__sub__": "`-`", "__rsub__": "`-`", "__mul__": "`*`", "__rmul__": "`*`", "__truediv__": "`/`",
       "__rtruediv__": "`/`", "__pow__": "`**`", "__neg__": "`-x`", "__matmul__": "`@`", "__eq__": "`==`", "__lt__": "`<`", "__gt__": "`>`",
       "__getitem__": "`x[i]`", "__setitem__": "`x[i] = …`", "__len__": "`len(x)`", "__iter__": "`for … in x`", "__call__": "`x(…)`",
       "__contains__": "`in`", "__enter__": "`with`"}
MAIN = ("forward", "__call__", "render")                    # the method that does what the class is for, by the convention of its kind
PLAIN = ("run", "call", "apply", "step", "handle", "execute", "process")   # the same, when the class has few other methods
HOW = {"base": "is a kind of", "parts": "is made of", "makes": "makes", "uses": "uses"}
RANK = {"base": 3, "parts": 2, "makes": 1, "uses": 0}


SETUP_LINE = re.compile(r"(?i)^(brew|pip3?|npm|yarn|pnpm|apt(-get)?|conda|cargo|go|gem|choco|winget)\s+(install|add|get)\b")


def last_sentences(text: str, limit: int = 240) -> str:
    """The sentences just before a command, enough to stand alone: \"Then simply:\" says nothing without the one before it."""
    bits = [b for b in re.split(r"(?<=[.!?:])\s+", (text or "").strip()) if b]
    out = ""
    for b in reversed(bits[-2:]):
        if b.endswith("…"):                                  # cut short where it was read: not a sentence any more
            continue
        if len(out) >= 40 or len(b) + len(out) > limit:
            break
        out = (b + " " + out).strip()
    out = re.sub(r":$", ".", out)
    return out if len(out) >= 20 else ""


def short(title: str, limit: int = 60) -> str:
    """A chapter title short enough to read at a glance: its first sentence, cut at a word."""
    title = re.split(r"(?<=[a-z0-9)])\. ", title)[0]
    if len(title) <= limit:
        return title
    return title[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "…"


def article(name: str) -> str:
    """'a' or 'an' before a name, by how it is said: an `MLP`, an `Edge`, a `Value`, a `User`."""
    if re.match(r"[A-Z]{2}", name):
        return "an" if name[0] in "AEFHILMNORSX" else "a"
    return "an" if name[:1].lower() in "aeio" else "a"


class Learn:
    def __init__(self, w, doors):
        self.w, self.p, self.lk = w, w.p, w.lk
        self.doors = doors
        self.units, self.of, self.alias = {}, {}, {}                       # unit key -> unit; symbol id -> its unit's key
        classes = {c for c in self.lk.classes if c in self.lk.symbols and not is_test(self.lk.symbols[c].path)}
        # a class with no methods of its own only gives data a shape (`Call`, `GPTConfig`, a C struct): it is taught with its file
        self.shapes = {c for c in classes if not self.methods(c)}
        classes -= self.shapes
        for sid, s in self.lk.symbols.items():
            if is_test(s.path) or s.kind == "variable":
                continue
            key = self.home(sid, classes)
            u = self.units.get(key)
            if u is None:
                u = self.units[key] = {"key": key, "kind": "class" if key in classes else "file", "path": s.path,
                                       "name": self.lk.symbols[key].name if key in classes else s.path.rsplit("/", 1)[-1], "sids": []}
            u["sids"].append(sid)
            self.of[sid] = key
        self.deps = {k: self.uses(u) for k, u in self.units.items()}
        self.fan = Counter(v for d in self.deps.values() for v in d)          # how many units build on each one
        self.door_of = {}
        for d in doors:
            k = self.of.get(d["sid"])
            if k and k not in self.door_of:
                self.door_of[k] = d
        self._helper, self.met, self.group = {}, [], {}

    def methods(self, c) -> list:
        info = self.lk.classes.get(c)
        return [m for m in (info.members.values() if info else ()) if m in self.lk.symbols and self.lk.symbols[m].kind in ("method", "function")
                and not self.lk.symbols[m].name.startswith("__") and self.lk.symbols[m].name != "constructor" and self.lk.symbols[m].role != "constructor"]

    @staticmethod
    def home(sid, classes):
        """The unit a symbol belongs to: the innermost class it sits in, else its file."""
        if sid in classes:
            return sid
        head, _, qual = sid.partition("::")
        bits = qual.split(".") if qual else []
        for i in range(len(bits) - 1, 0, -1):
            k = f"{head}::{'.'.join(bits[:i])}"
            if k in classes:
                return k
        return f"{head}::"

    def uses(self, u) -> dict:
        """The units this one builds on, in the order its code first uses them, each with how: is a kind of, is made of, makes, uses."""
        got = {}

        def add(k, how):
            if k and k != u["key"] and (k not in got or RANK[how] > RANK[got[k]]):
                got[k] = how
        if u["kind"] == "class":
            for a in self.lk.ancestors(u["key"]):
                k = self.of.get(a)
                add(k, "base")
                if k and k != u["key"] and a in self.lk.symbols:
                    self.alias[(u["key"], k)] = self.lk.symbols[a].name
        span = lambda sid: (self.lk.symbols[sid].span or (0,))[0]
        for sid in sorted(u["sids"], key=span):
            if sid.endswith(("html::", "htm::")):
                for q in self.lk.file_imports.get(sid[:-2], ()):
                    add(self.of.get(f"{q}::"), "uses")
            s = self.lk.symbols[sid]
            init = s.name in ("__init__", "constructor") or s.role == "constructor"
            for e in sorted(self.lk.out.get(sid, ()), key=lambda e: e.span or (0, 0)):
                d = self.lk.symbols.get(e.dst)
                if e.kind not in CALLS or e.conf == 0 or d is None or d.kind == "module" and e.kind != "http":
                    continue
                cls = self.w.owner(d)
                made = cls is not None and e.kind in ("call", "new")
                k = self.of.get(e.dst)
                add(k, ("parts" if init and u["kind"] == "class" else "makes") if made else "uses")
                if made and k in self.units and self.units[k]["kind"] == "file":       # a data shape taught with its file: name the shape
                    self.alias.setdefault((u["key"], k), getattr(cls, "name", None) or self.lk.symbols.get(cls, d).name)
        return got

    def helper(self, k) -> bool:
        """A file of small functions half the program calls (`h`, `fill`): named once at the end, not taught as a chapter."""
        got = self._helper.get(k)
        if got is None:
            u = self.units[k]
            fns = self.fns(k)
            size = [max(1, (self.lk.symbols[s].span or (0, 0, 0))[2] - (self.lk.symbols[s].span or (0, 0, 0))[0] + 1) for s in fns]
            tiny = len(fns) >= 4 and self.fan[k] >= 6 and sum(size) / len(size) <= 12     # many small functions many files call: a toolbox
            got = self._helper[k] = (u["kind"] == "file" and k not in self.door_of and bool(fns) and not self.kinds(k)
                                     and (tiny or sum(1 for s in fns if self.w.common(s)) >= max(1, len(fns) / 2)))
            if u["kind"] == "class" and not got:
                # a tiny object many files reach for (a settings store, a message bus), that no class builds on
                span = self.lk.symbols[k].span or (0, 0, 0)
                based = any(how == "base" for d in self.deps.values() for v, how in d.items() if v == k)
                box = f"{u['path']}::"                                     # an object that lives in a file of helpers is one of them
                got = self._helper[k] = not based and (len(self.methods(k)) <= 2 and self.fan[k] >= 4 and span[2] - span[0] <= 20
                                                        or box in self.units and box != k and self.helper(box))
        return got

    def fns(self, k) -> list:
        """A unit's own functions, not the ones nested inside them."""
        u = self.units[k]
        base = len(k.partition("::")[2].split(".")) if u["kind"] == "class" else 0
        return [s for s in u["sids"] if self.lk.symbols[s].kind in FN and len(s.partition("::")[2].split(".")) == base + 1]

    def kinds(self, k) -> list:
        """The data shapes a file unit holds."""
        return [s for s in self.units[k]["sids"] if s in self.shapes]

    def real(self, k) -> bool:
        return k in self.door_of or self.units[k]["kind"] == "class" or bool(self.fns(k)) or bool(self.kinds(k))

    def weight(self, k) -> float:
        """How much of a foundation a unit is: how many units build on it, how big it is, whether it is a kind of thing (a class)."""
        return 3 * self.fan[k] + min(len(self.units[k]["sids"]), 20) / 2 + 2 * (self.units[k]["kind"] == "class") + bool(getattr(self.lk.symbols.get(k), "doc", ""))

    def order(self) -> list:
        """Way in by way in, in the order a person uses them: first everything that way in relies on, each unit after what it builds on
        and, among those ready, the biggest foundation first; the way in itself last. A loop of units leaning on each other is cut at its heaviest."""
        done, out = set(), []
        for i, d in enumerate(self.doors):
            root = self.of.get(d["sid"])
            if not root or root in done:
                continue
            left, todo = set(), [root]
            while todo:
                k = todo.pop()
                if k in left or k in done:
                    continue
                left.add(k)
                for v in self.deps.get(k, {}):
                    if self.helper(v):
                        if v not in self.met:
                            self.met.append(v)
                    elif v not in left and v not in done:
                        todo.append(v)
            need = {k: {v for v in self.deps.get(k, {}) if v in left} for k in left}
            users = {}
            for k, vs in need.items():
                for v in vs:
                    users.setdefault(v, set()).add(k)
            key = lambda k: (k == root, -self.weight(k), k)
            heap = [key(k) for k in left if not need[k]]
            heapq.heapify(heap)
            while left:
                if not heap:                                   # a loop: start it at its heaviest unit
                    heapq.heappush(heap, key(max(left, key=lambda k: (k != root, self.weight(k), k))))
                k = heapq.heappop(heap)[2]
                if k not in left:
                    continue
                left.discard(k)
                done.add(k)
                out.append(k)
                self.group[k] = i
                for u in users.get(k, ()):
                    need[u].discard(k)
                    if not need[u] and u in left:
                        heapq.heappush(heap, key(u))
        return out

    # ------------------------------------------------------------------ the words

    def part(self, sid) -> dict:
        s = self.lk.symbols[sid]
        if s.kind == "module":
            return {"sid": "", "name": s.path.rsplit("/", 1)[-1], "path": s.path, "span": None}
        return {"sid": sid, "name": s.qual or s.name, "path": s.path, "span": s.span}

    def callers(self, sid) -> int:
        return len({e.src for e in self.lk.inc.get(sid, ()) if e.kind in CALLS and e.src != sid})

    def parts(self, k) -> list:
        u = self.units[k]
        if u["kind"] == "class":
            ms = self.w.members(k)
            plain = [m.id for m in ms if not m.name.startswith("__") or m.name in ("__init__", "__call__")]
            ops = [m.id for m in ms if m.name in OPS and m.id not in plain]
            return [self.part(k)] + [self.part(m) for m in (plain + ops)[:PARTS - 1]]
        fns = self.fns(k)
        shapes = sorted(self.kinds(k), key=lambda s: -self.callers(s))[:3 if fns else PARTS]
        best = set(sorted(fns, key=lambda s: -self.callers(s))[:PARTS - len(shapes)])
        out = [self.part(s) for s in shapes] + [self.part(s) for s in fns if s in best]
        if k in self.door_of and k in self.lk.symbols:
            out.insert(0, self.part(k))
        return out

    def can(self, m) -> str:
        """One method in a few words: its docstring, or the engine's sentence when that is short and plain."""
        doc = first_sentence(getattr(m, "doc", "") or "", 100).rstrip(".")
        said = first_sentence(self.w.say(m.id) or "", 140).rstrip(".")
        plain = said and len(said) <= 80 and not any(len(x) > 24 for x in re.findall(r"`([^`]*)`", said))
        text = doc or (said if plain else "")
        return f"{code(m.name)}, {text[:1].lower() + text[1:]}" if text else code(m.name)

    def steps(self, sid) -> list:
        """The author's own-line comments inside a function, in order: the steps it takes, in their words."""
        s = self.lk.symbols[sid]
        if not s.span:
            return []
        try:
            lines = self.p.detail(s.path).text.split("\n")[s.span[0]:s.span[2]]
        except Exception:
            return []
        out, before = [], False
        for ln in lines:
            m = re.match(r"\s*(#|//)\s?(.*)$", ln)
            if not m:
                before = False
                continue
            text = m.group(2).strip()
            heading = not before                                  # the first line of a run of comment lines is its heading
            before = True
            if not heading or not text or "://" in text or re.search(r"[=;{}]\s*$|^\w+\(.*\)$|^(TODO|FIXME|XXX|HACK)\b", text):
                continue
            text = short(clean(text), 70)
            if text not in out:
                out.append(text)
        return out[:6]

    def lines(self, sid) -> list:
        """A short function said line by line, when saying it as a whole gives too little (`gives back x`)."""
        d, fn = self.p.function(sid)
        body = getattr(fn, "body", None) or []
        if d is None or not 2 <= len(body) <= 5:
            return []
        try:
            x = Explainer(self.p, d)
            out = [x.statement(st).rstrip(".") for st in body]
        except Exception:
            return []
        out = [re.sub(r" \([^()]*set up in [^()]*\)", "", s) for s in out if s]        # "(a `nn.Linear`, set up in `__init__`)": said in the chapter already
        out = [s[:1].lower() + s[1:] for s in out]
        return out if all(len(s) <= 160 for s in out) else []

    def made_from(self, init) -> str:
        """What one is made from: the constructor's inputs, with their defaults."""
        if init is None:
            return ""
        _, fn = self.p.function(init.id)
        ps = [x for x in (getattr(fn, "params", None) or []) if getattr(x, "name", "") not in ("self", "this", "cls", "{...}") and getattr(x, "kind", "") != "self"]
        if not ps:
            return ""
        say = []
        for x in ps[:5]:
            d = getattr(x, "default", None)
            dv = getattr(d, "value", None) if d is not None else None
            say.append(code(x.name) + (f" ({code(repr(dv) if isinstance(dv, str) else str(dv))} unless given)" if d is not None and dv is not None else ""))
        return f"One is made from {join_and(say)}."

    def ties(self, k, n) -> str:
        """What this unit builds on, among the chapters before it, in a sentence."""
        groups = {}
        for v, how in self.deps[k].items():
            if v in n and n[v] < n[k]:
                groups.setdefault(how, []).append(self.alias.get((k, v)) if how != "uses" and (k, v) in self.alias else self.units[v]["name"])
        bits = [HOW[how] + " " + join_and([code(x) + ("s" if how in ("parts", "makes") else "") for x in groups[how][:4]])
                for how in ("base", "parts", "makes", "uses") if groups.get(how)]
        if not bits:
            return ""
        return (f"{article(self.units[k]['name']).title()} {code(self.units[k]['name'])} " if self.units[k]["kind"] == "class" else "It ") + join_and(bits) + "."

    def later(self, k, n) -> str:
        users = [v for v in n if n[v] > n[k] and k in self.deps.get(v, {})]
        if not users:
            return ""
        names = [code(self.units[v]["name"]) for v in users[:3]] + ([f"{len(users) - 3} more"] if len(users) > 3 else [])
        return f"Later, {join_and(names)} build{'s' if len(users) == 1 else ''} on it."

    def chapter(self, k, n) -> dict:
        u = self.units[k]
        d = self.door_of.get(k)
        if d is not None:
            return self.door_chapter(k, d, n)
        bits = []
        if u["kind"] == "class":
            c = self.lk.symbols[k]
            ms = self.w.members(k)
            init = next((m for m in ms if m.name in ("__init__", "constructor") or m.role == "constructor"), None)
            doc = first_sentence(c.doc, 220)
            short = bool(doc) and len(doc) <= 70
            title = f"`{c.name}`" + (f": {doc[:1].lower() + doc[1:].rstrip('.')}" if short else "")
            if doc and not short:
                bits.append(doc)
            main = next((m for name in MAIN for m in ms if m.name == name), None)
            if main is None and len([m for m in ms if not m.name.startswith("_")]) <= 3:
                main = next((m for name in PLAIN for m in ms if m.name == name), None)
            made = self.made_from(init)
            if made:
                bits.append(made)
            fields = sorted(getattr(self.lk.classes.get(k), "fields", ()) or ())
            mine = [f for f in fields if not f.startswith("_") and not f.isupper()]      # not the hidden ones, not the class's constants
            if mine:
                bits.append(f"Each one keeps {join_and([code(f) for f in mine[:6]])}" + (f" and {len(mine) - 6} more thing{'s' if len(mine) > 7 else ''}" if len(mine) > 6 else "") + ".")
            if main is not None:
                steps = self.steps(main.id)
                said = self.w.say(main.id)
                if len(steps) >= 2:
                    bits.append(f"Using one ({code(main.name)}), in the author's own comments: " + " → ".join(steps) + ".")
                elif said:
                    lines = self.lines(main.id) if len(said) < 40 else []
                    bits.append(f"Using one ({code(main.name)}): " + (" → ".join(lines) + "." if lines else said[:1].lower() + said[1:]))
            else:
                own = sorted([m for m in ms if not m.name.startswith("_")], key=lambda m: (-self.callers(m.id), m.span[0] if m.span else 0))[:3]
                if own and not doc:
                    bits.append("What it can do: " + "; ".join(self.can(m) for m in own) + ".")
            ops = list(dict.fromkeys(OPS[m.name] for m in ms if m.name in OPS and m is not main))
            if ops:
                bits.append(f"Its special methods make {join_and(ops[:6])} work on {article(c.name)} {code(c.name)}: Python runs them by itself whenever the code uses them.")
        else:
            mod = self.lk.symbols.get(k)
            doc = first_sentence(mod.doc, 260) if mod is not None else ""
            title = f"`{u['name']}`" + (f": {doc[:1].lower() + doc[1:].rstrip('.')}" if doc and len(doc) <= 70 else "")
            bits.append(doc)
            shapes = self.kinds(k)
            if shapes:
                names = [code(self.lk.symbols[s].name) for s in sorted(shapes, key=lambda s: -self.callers(s))[:5]]
                bits.append(f"It gives data its shape{'s' if len(shapes) > 1 else ''}: {join_and(names)}" + (f", {len(shapes)} kinds in all" if len(shapes) > 5 else "") + ".")
            fns = [self.lk.symbols[s] for s in self.fns(k)]
            why = self.w.together(u["path"], fns, []) if fns else []
            if why and not why[0].startswith("Its functions are only loosely"):
                bits.append(why[0])
        bits += [self.ties(k, n), self.later(k, n)]
        return {"title": title, "say": " ".join(b for b in bits if b), "parts": self.parts(k), "kind": u["kind"]}

    def door_chapter(self, k, d, n) -> dict:
        u = self.units[k]
        kind = d.get("kind", "")
        name = u["name"] if kind in ("route", "server") else d["name"]
        if sum(1 for x in self.doors if x["name"] == name) > 1:          # two `prepare.py`s: say which
            name = d["path"]
        why = d["why"]
        bits = [why[:1].upper() + why[1:] + "."]
        cmd = next((c["cmd"] for c in self.w.cmds if c["kind"] in ("run", "test") and c["path"] == d["path"]), "")
        users = sorted({q for q, i in self.lk.file_imports.items() if d["path"] in i and q != d["path"] and not is_test(q)})
        if not cmd and kind in ("server", "route") and users:
            bits.append(f"It is set going by {join_and([code(q.rsplit('/', 1)[-1]) for q in users[:3]])}, and then waits for requests.")
        elif not cmd:
            cmd = self.w.u.default(d["sid"])
        if cmd and kind not in ("route",):
            bits.append(f"Run it with {code(cmd)}." if not cmd.startswith(("open ", "open it")) else f"To use it, {cmd}.")
        try:
            o = self.w.u.options(d["sid"]) if kind not in ("route", "page") else {}
        except Exception:
            o = {}
        if o.get("flags"):
            bits.append(f"It takes {len(o['flags'])} option{'s' if len(o['flags']) != 1 else ''} ({join_and([code(f['name']) for f in o['flags'][:4]])}).")
        if o.get("env"):
            bits.append(f"It reads {join_and([code(x) for x in o['env'][:4]])} from the environment.")
        if o.get("override"):
            bits.append(f"Its settings can be changed when it is run, through {code(o['override']['path'])}.")
        try:
            phases = [c for c in self.w.u.outline(d["sid"]) if c["title"] != "First" and not SETUP_LINE.match(c["title"]) and "://" not in c["title"]]
            busy = [c for c in phases if c["uses"] or c["defines"]]       # a part that makes or uses the code, not one that only sets numbers
            chapters = [short(c["title"]) for c in (busy if len(phases) > 8 and len(busy) >= 2 else phases)]
        except Exception:
            chapters = []
        if len(chapters) >= 2:
            bits.append("In order, it: " + " → ".join(chapters[:8]) + ".")
        bits.append(self.ties(k, n))
        return {"title": f"{DOOR_TITLE.get(kind, 'Running it')}: `{name}`", "say": " ".join(b for b in bits if b), "parts": self.parts(k), "kind": "door"}

    def tests(self) -> dict | None:
        fns = [s for s in self.lk.symbols.values() if is_test(s.path) and s.kind in FN and "." not in s.id.partition("::")[2]]
        if not fns:
            return None
        files = sorted({s.path for s in fns})
        hit = Counter(self.of[e.dst] for s in fns for e in self.lk.out.get(s.id, ()) if e.kind in CALLS and e.conf > 0 and e.dst in self.of)
        top = [code(self.units[k]["name"]) for k, _ in hit.most_common(3)]
        bits = [f"{len(fns)} test{'s' if len(fns) != 1 else ''} in {len(files)} file{'s' if len(files) != 1 else ''}. A test runs a piece of the code on an example and checks the answer, "
                "so the tests also show how each piece is meant to be used."]
        if top:
            bits.append(f"They check {join_and(top)} most.")
        cmd = next((c["cmd"] for c in self.w.cmds if c["kind"] == "test"), "")
        if cmd:
            bits.append(f"Run them with {code(cmd)}.")
        return {"title": "Checking it: the tests", "say": " ".join(bits), "parts": [self.part(s.id) for s in fns[:PARTS]], "kind": "tests"}

    def helpers(self) -> dict | None:
        fns = [s for k in self.met for s in (self.fns(k) if self.units[k]["kind"] == "file" else [k])]
        if not fns:
            return None
        best = sorted(fns, key=lambda s: -self.callers(s))[:PARTS]
        files = list(dict.fromkeys(self.units[k]["name"] for k in self.met))[:3]
        return {"title": "Helpers used everywhere", "kind": "helpers", "parts": [self.part(s) for s in best],
                "say": f"Small functions much of the code calls, from {join_and([code(f) for f in files])}. They can wait until later: each one is short, and its name says what it does."}

    def run(self) -> list:
        """The commands to begin with, in the README's order: setting up, then one per program, then the tests."""
        out, paths, setups = [], set(), 0
        for c in self.w.cmds:
            if c["kind"] == "setup" and setups < 2 or c["kind"] in ("run", "test") and (c.get("path") or c["cmd"]) not in paths:
                setups += c["kind"] == "setup"
                paths.add(c.get("path") or c["cmd"])
                after = first_sentence(c.get("after", ""), 200)
                if len(after) < 20 or after.endswith((":", "…")):      # "Dependencies:" opens a list; it says nothing alone
                    after = ""
                say = c.get("note") or " ".join(x for x in (last_sentences(c.get("before", "")), after) if x)
                out.append({"cmd": c["cmd"], "say": say})
            if len(out) >= 6:
                break
        if not out:
            for d in self.doors[:3]:
                cmd = self.w.u.default(d["sid"])
                if cmd and d.get("kind") != "route":
                    out.append({"cmd": cmd, "say": d["why"][:1].upper() + d["why"][1:] + "."})
        return out

    def to_json(self, what: str) -> dict | None:
        order = self.order()
        doors = list(dict.fromkeys(k for k in order if k in self.door_of))[:DOORS]
        rest = [k for k in order if k not in self.door_of and self.real(k)]
        dist = {}                                                          # how many steps from a way in
        todo = [(k, 0) for k in self.door_of]
        while todo:
            k, d = todo.pop(0)
            if k in dist:
                continue
            dist[k] = d
            if d < 2:
                todo += [(v, d + 1) for v in self.deps.get(k, {}) if v not in dist and not self.helper(v)]
        score = {k: 3 * min(self.fan[k], 8) + min(len(self.units[k]["sids"]), 20) / 2 + 2 * (self.units[k]["kind"] == "class")
                 + 2 * (len(getattr(self.lk.symbols.get(k), "doc", "") or "") >= 40) + {1: 8, 2: 4}.get(dist.get(k), 0) for k in rest}
        groups = {}
        for k in rest:                                                     # the units each way in brought in first
            groups.setdefault(self.group.get(k, 0), []).append(k)
        total = sum(len(v) for v in groups.values()) or 1
        keep, per = set(doors), Counter()
        cap = 2 if len(rest) > 2 * OTHERS else len(rest)
        if len(rest) <= OTHERS:                                            # a small repository: every part gets its chapter
            keep |= set(rest)
            groups = {}
        for g, ks in sorted(groups.items()):
            share, took = max(3, round(OTHERS * len(ks) / total)), 0
            for k in sorted(ks, key=lambda k: -score[k]):
                if took >= share or len(keep) - len(doors) >= OTHERS + 4:
                    break
                if per[self.units[k]["path"]] < cap:                       # in a big repository, two chapters a file at most
                    per[self.units[k]["path"]] += 1
                    keep.add(k)
                    took += 1
        chosen = [k for k in order if k in keep]
        if not chosen:
            return None
        n = {k: i + 1 for i, k in enumerate(chosen)}
        chapters = [self.chapter(k, n) for k in chosen]
        chapters += [c for c in (self.helpers(), self.tests()) if c]
        core = [k for k in sorted(rest, key=lambda k: -self.fan[k]) if k in n and self.fan[k] >= 2][:2]

        def named(k):
            doc = first_sentence(getattr(self.lk.symbols.get(k), "doc", "") or "", 90)
            return code(self.units[k]["name"]) + (f" ({doc[:1].lower() + doc[1:].rstrip('.')})" if doc else "")
        if core:
            idea = (f"Most of the code is built on {join_and([named(k) for k in core])}. So the guide starts with what everything else is made of, "
                    f"goes on to what is made from {'them' if len(core) > 1 else 'it'}, and then to the programs that put it all to work.")
        else:
            idea = "The guide takes each way into the program in the order a person would use it, and before each one the parts it relies on."
        if len([c for c in chapters if c["kind"] not in ("tests", "helpers")]) < 2:
            return None                                                    # one chapter is the walk below, said twice
        return {"repo": "", "made": True, "what": what, "idea": idea, "source": None, "run": self.run(), "chapters": chapters, "notes": {}}
