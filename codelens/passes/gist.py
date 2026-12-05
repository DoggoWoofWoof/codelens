"""The gist of one function, read off its code: its main moves in order, what it needs, what it changes,
what it gives back, how it can fail, what it touches outside the program, and which of the project's own
functions it leans on. Every line points at the code it came from. Nothing here is guessed by a model."""
from __future__ import annotations

import re

from .. import ir
from .explain import ACTION_METHODS, Explainer, code, first_sentence, join_and, third, words, VERBS

MOVES = 9                                            # more than this and the outline stops being an outline
GROW = {"append", "push", "extend", "insert", "unshift", "add", "update", "setdefault", "put", "set", "appendleft", "push_back", "emplace_back", "concat"}
SHRINK = {"pop", "shift", "remove", "discard", "clear", "delete", "popleft", "splice"}
QUIET = re.compile(r"^(time\.(perf_counter|monotonic|time)|performance\.now|Date\.now|gc\.(collect|enable|disable)|console\.(debug|time|timeEnd)|log\.(debug|trace))$")

# what a library call says about the world outside the program, by the start of its name
OUTSIDE = [
    ("reads or writes files", r"^(open|os\.(remove|rename|replace|makedirs|mkdir|listdir|scandir|walk|unlink|stat)|os\.path\.(exists|isfile|isdir|getsize)|shutil\.|Path\b|pathlib\.|[\w.]*\.(read_text|write_text|read_bytes|write_bytes|iterdir|glob|rglob|mkdir|unlink)$|fs\.|readFile|writeFile|ioutil\.|os\.(Open|Create|ReadFile|WriteFile|ReadDir)|File(Reader|Writer|InputStream|OutputStream)?\b|std::fs|fopen|fclose)"),
    ("talks over the network", r"^(requests\.|httpx\.|urllib\.|aiohttp\.|socket\.|http\.|fetch$|axios|XMLHttpRequest|WebSocket|net\.|reqwest|hyper::|TcpStream|TcpListener|grpc|smtplib)"),
    ("prints or logs", r"^(print$|console\.(log|error|warn|info)|logging\.|logger\.|log\.|sys\.(stdout|stderr)|fmt\.Print|println!?|eprintln!?|System\.(out|err)|printf$|puts$)"),
    ("reads the clock or waits", r"^(time\.sleep|asyncio\.sleep|setTimeout|setInterval|datetime\.(datetime\.)?now|datetime\.(date\.)?today|time\.Now|time\.Sleep|tokio::time|thread::sleep|requestAnimationFrame)"),
    ("uses chance", r"^(random\.|Math\.random|uuid|crypto\.randomUUID|secrets\.|rand::|np\.random\.|torch\.rand)"),
    ("starts other programs or threads", r"^(subprocess\.|os\.system|os\.popen|threading\.|multiprocessing\.|concurrent\.|asyncio\.(create_task|gather|run)|child_process|exec\.Command|std::process|std::thread|tokio::spawn|new Worker|Worker$)"),
    ("keeps data in the browser", r"^(localStorage|sessionStorage|indexedDB|document\.cookie|caches\.)"),
    ("changes the page", r"^(document\.|window\.(location|history|scroll)|history\.|[\w.]*\.(addEventListener|appendChild|replaceChildren|insertBefore|setAttribute|classList|focus|scrollIntoView)$)"),
    ("reads settings from the environment", r"^(os\.environ|os\.getenv|process\.env|sys\.argv|os\.Getenv|std::env|dotenv)"),
    ("talks to a database", r"^(sqlite3\.|[\w.]*\.(execute|executemany|commit|rollback|cursor)$|psycopg|pymongo|redis\.|sqlalchemy\.|session\.(add|query|commit)|db\.|prisma\.|mongoose\.)"),
]
OUTSIDE = [(say, re.compile(rx)) for say, rx in OUTSIDE]


def is_self(e) -> bool:
    return isinstance(e, ir.Name) and e.id in ("self", "this", "cls")


class Gist:
    def __init__(self, project, detail, sym, fn, x=None):
        self.p, self.d, self.sym, self.fn = project, detail, sym, fn
        self.x = x or Explainer(project, detail)
        self.params = [p[0] for p in sym.params if p[0] not in ("self", "cls", "this") and (len(p) < 4 or p[3] != "self")]
        info = project.linker.classes.get(sym.cls) if getattr(sym, "cls", None) and sym.lang in ("java", "csharp", "cpp", "kotlin") else None
        mine = {m.id for n in ir.walk(fn) if isinstance(n, ir.Assign) and n.decl for t in n.targets for m in ir.target_names(t)} if isinstance(fn, ir.Function) else set()
        self.fields = {f for f in info.fields if f not in mine and f not in self.params} if info is not None else set()
        self.helpers: list = []
        self.loops: list = []
        self.sub = self.cases = None

    # ------------------------------------------------------------------ helpers

    def nodes(self, body):
        """Every node in these statements, not going into functions defined there. The whole body is walked once and kept."""
        whole = isinstance(self.fn, ir.Function) and body is self.fn.body
        if whole and getattr(self, "_all", None) is not None:
            return self._all
        out = [n for s in body for n in ir.walk(s, into_functions=False)]
        if whole:
            self._all = out
        return out

    def owner_word(self, e) -> str | None:
        """this object's `x`, or the input `x`, or None for a local thing nobody outside sees."""
        if isinstance(e, ir.Attr) and is_self(e.obj):
            return f"this object's {code(e.name)}"
        if isinstance(e, ir.Attr):
            r = ir.root_name(e)
            if r is not None and r.id in self.params:
                return code(self.x.src(e.span, 40))
            if r is not None and is_self(r):
                return f"this object's {code(self.x.src(e.span, 40).split('.', 1)[-1])}"
            return None
        if isinstance(e, ir.Index):
            return self.owner_word(e.obj)
        if isinstance(e, ir.Name) and e.id in self.params:
            return f"the input {code(e.id)}"
        if isinstance(e, ir.Name) and e.id in self.fields:
            return f"this object's {code(e.id)}"
        return None

    def own_call(self, n):
        """The project function a call goes to, if it is one of ours."""
        if isinstance(n, ir.Call) and isinstance(n.fn, (ir.Name, ir.Attr)):
            t = self.x.target(n.fn)
            if t is not None and t.kind not in ("variable", "module") and t.id != self.sym.id:
                return t
        return None

    # ------------------------------------------------------------------- facts

    def changes(self, body) -> list:
        """What this leaves different once it is done, apart from what it gives back."""
        out = {}

        def put(word, span, how):
            if word and word not in out:
                out[word] = {"text": f"{how} {word}", "span": span, "what": word}
        for n in self.nodes(body):
            if isinstance(n, ir.Assign) and n.value is not None and n.decl not in ("result",):
                for t in n.targets:
                    if isinstance(t, ir.Name):
                        continue                          # `x = ...` only gives the name a new value here; the caller does not see it
                    put(self.owner_word(t), n.span, "fills in" if isinstance(t, ir.Index) else "adds to" if n.op == "+=" else "sets")
            elif isinstance(n, ir.AssignExpr) and not isinstance(n.target, ir.Name):
                put(self.owner_word(n.target), n.span, "fills in" if isinstance(n.target, ir.Index) else "sets")
            elif isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and (n.fn.name in GROW or n.fn.name in SHRINK or n.fn.name in ACTION_METHODS and n.fn.name not in ("then", "catch", "write", "close", "execute")):
                if self.own_call(n) is None:
                    put(self.owner_word(n.fn.obj), n.span, "adds to" if n.fn.name in GROW else "takes from" if n.fn.name in SHRINK else "changes")
            elif isinstance(n, ir.Unary) and n.op == "delete":
                put(self.owner_word(n.x), n.span, "removes from")
        return list(out.values())

    def reads(self, body) -> list:
        """The parts of the object it looks at without changing."""
        seen, set_ = [], set()
        for n in self.nodes(body):
            if isinstance(n, ir.Assign):
                set_.update(t.name for t in n.targets if isinstance(t, ir.Attr) and is_self(t.obj))
        calls = {id(n.fn) for n in self.nodes(body) if isinstance(n, ir.Call)}
        for n in self.nodes(body):
            if isinstance(n, ir.Attr) and is_self(n.obj) and id(n) not in calls and n.name not in set_ and n.name not in seen:
                seen.append(n.name)
        return seen

    def made_from(self, name, body):
        """How a local that is given back came to be: the last plain assignment to it, or the things put into it."""
        last, grown = None, 0
        for n in self.nodes(body):
            if isinstance(n, ir.Assign) and n.value is not None and any(isinstance(t, ir.Name) and t.id == name for t in n.targets):
                last = n
            elif isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and n.fn.name in GROW and isinstance(n.fn.obj, ir.Name) and n.fn.obj.id == name:
                grown += 1
            elif isinstance(n, ir.Assign) and any(isinstance(t, ir.Index) and isinstance(t.obj, ir.Name) and t.obj.id == name for t in n.targets):
                grown += 1
        if any(isinstance(n, ir.Assign) and n.op in ("+=", "-=", "*=") and any(isinstance(t, ir.Name) and t.id == name for t in n.targets) or
               isinstance(n, ir.AssignExpr) and n.op in ("+=", "-=", "*=", "++", "--") and isinstance(n.target, ir.Name) and n.target.id == name for n in self.nodes(body)):
            return "a running total it builds up as it goes"
        if last is None:
            return ""
        v = last.value
        empty = isinstance(v, (ir.ListLit, ir.DictLit, ir.SetLit, ir.TupleLit)) and not v.items or isinstance(v, ir.Call) and ir.dotted(v.fn) in ("list", "dict", "set", "defaultdict", "Counter", "Map", "Set", "Vec::new", "HashMap::new", "make", "OrderedDict") and not v.args[1:]
        if empty and grown:
            kind = "dictionary" if isinstance(v, ir.DictLit) or "dict" in ir.dotted(getattr(v, "fn", None)).lower() or "Map" in ir.dotted(getattr(v, "fn", None)) else "list" if not isinstance(v, ir.SetLit) and "et" not in ir.dotted(getattr(v, "fn", None)) else "set"
            return f"a {kind} it fills as it goes"
        if empty:
            return ""
        return ("it starts as " if grown else "that is, ") + self.x.phrase(v, 1)

    def gives(self, body) -> list:
        out, seen = [], set()
        for n in self.nodes(body):
            if isinstance(n, ir.Return) and n.x is not None:
                t = self.x.phrase(n.x, 1)
                short = t
                if isinstance(n.x, ir.Name):
                    how = self.made_from(n.x.id, body)
                    short = how if how.startswith("a ") else t
                    t = f"{t} ({how})" if how and not how.endswith(t) else t
                if t not in seen:
                    seen.add(t)
                    out.append({"text": t, "span": n.span, "short": short})
            elif isinstance(n, ir.Yield) and n.x is not None:
                t = f"one by one: {self.x.phrase(n.x, 1)}"
                if t not in seen:
                    seen.add(t)
                    out.append({"text": t, "span": n.span, "short": t})
        return out[:4]

    def fails(self, body) -> list:
        out, seen = [], set()
        for n in self.nodes(body):
            if isinstance(n, ir.Raise):
                t = self.x.statement(n)
                if t not in seen:
                    seen.add(t)
                    out.append({"text": t, "span": n.span})
            elif isinstance(n, ir.Return) and isinstance(n.x, ir.Call) and ir.dotted(n.x.fn) == "Err":
                t = self.x.statement(n)
                if t not in seen:
                    seen.add(t)
                    out.append({"text": t, "span": n.span})
        return out[:4]

    def outside(self) -> list:
        lk = self.p.linker
        names = sorted(lk.external.get(self.sym.id, ()))
        out = []
        for say, rx in OUTSIDE:
            hit = [n for n in names if rx.search(n)]
            if hit:
                out.append({"text": say, "with": hit[:4]})
        return out

    def uses(self, body, light=False) -> list:
        """The project's own functions this one calls, in the order it first calls them, each with a line about it."""
        out, seen = [], set()
        for n in self.nodes(body):
            t = self.own_call(n)
            if t is not None and t.name in ("__init__", "constructor", "new") and "." in t.qual:
                cls = self.p.linker.symbols.get(t.cls) if getattr(t, "cls", None) else None
                key = cls.id if cls is not None else t.id
                if key not in seen:
                    seen.add(key)
                    name = cls.name if cls is not None else t.qual.split(".")[-2]
                    out.append({"sid": t.id, "name": name, "qual": t.qual, "path": t.path, "span": t.span, "say": "" if light else short_say(cls) if cls is not None and cls.doc else f"Makes a new {code(name)}.", "at": n.span, "makes": True})
            elif t is not None and t.id not in seen:
                seen.add(t.id)
                out.append({"sid": t.id, "name": t.name, "qual": t.qual, "path": t.path, "span": t.span, "say": "" if light else short_say(t), "at": n.span})
        return out[:12]

    # ----------------------------------------------------------------- outline

    def summary(self, body, limit=3) -> str:
        """A few words for a whole block: the calls and changes that matter, not every step."""
        acts, late = [], []

        def add(t, to=acts):
            if t and t not in acts and t not in late:
                to.append(t)
        for n in self.nodes(body):
            if len(acts) >= limit + 1:
                break
            t = self.own_call(n)
            if t is not None:
                add(f"makes a {code(t.qual.split('.')[-2])}" if t.name in ("__init__", "constructor") and "." in t.qual else f"runs {code(t.name)}")
            elif isinstance(n, (ir.Assign, ir.AssignExpr)) and n.op in ("+=", "-=", "*=") and isinstance(n.targets[0] if isinstance(n, ir.Assign) else n.target, ir.Name):
                add(f"adds to {code((n.targets[0] if isinstance(n, ir.Assign) else n.target).id)}")
            elif isinstance(n, ir.Assign) and n.value is not None:
                for g in n.targets:
                    w = self.owner_word(g) or (code(g.obj.id) if isinstance(g, ir.Index) and isinstance(g.obj, ir.Name) else None)
                    if w:
                        add(("fills in " if isinstance(g, ir.Index) else "sets ") + w)
            elif isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and n.fn.name in GROW and isinstance(n.fn.obj, (ir.Name, ir.Attr)):
                add(f"adds to {self.owner_word(n.fn.obj) or code(self.x.src(n.fn.obj.span, 30))}")
            elif isinstance(n, ir.Return):
                add("gives back " + self.x.phrase(n.x, 2) if n.x is not None else "stops", late)
            elif isinstance(n, ir.Raise):
                add("stops with an error", late)
            elif isinstance(n, ir.Jump) and n.kind in ("continue", "break"):
                add("skips to the next one" if n.kind == "continue" else "leaves the loop", late)
        acts += late
        if not acts:
            first = next((s for s in body if not (isinstance(s, ir.ExprStmt) and isinstance(s.x, ir.Const))), None)
            return self.x.statement(first)[:1].lower() + self.x.statement(first)[1:] if first is not None else "nothing"
        more = len(acts) > limit
        return join_and(acts[:limit]) + (", and more" if more else "")

    def guard(self, s) -> str | None:
        """`if bad: return` at the top of a function, said as one line."""
        if not isinstance(s, ir.If) or s.orelse or len(s.body) != 1:
            return None
        b = s.body[0]
        if isinstance(b, ir.Return):
            return f"If {self.x.condition(s.test)}, stop here" + (f" and give back {self.x.phrase(b.x, 1)}" if b.x is not None else "")
        if isinstance(b, ir.Raise):
            return f"If {self.x.condition(s.test)}, stop with an error"
        if isinstance(b, ir.Jump) and b.kind in ("continue", "break"):
            return f"If {self.x.condition(s.test)}, {'skip it' if b.kind == 'continue' else 'stop the loop'}"
        return None

    def chain(self, s) -> list:
        """if / elif / elif / else as [(test or None, body, span)]"""
        out = []
        while isinstance(s, ir.If):
            out.append((s.test, s.body, (s.span[0], s.span[1], s.span[0], 999)))
            if len(s.orelse) == 1 and isinstance(s.orelse[0], ir.If):
                s = s.orelse[0]
            else:
                if s.orelse:
                    out.append((None, s.orelse, s.orelse[0].span))
                break
        return out

    def move_quiet(self, s) -> bool:
        """Would this statement get a line of its own? (move() without remembering helpers twice)"""
        keep, sub = self.helpers[:], self.sub
        ok = bool(self.move(s))
        self.helpers[:], self.sub = keep, sub
        return ok

    @staticmethod
    def alias(s) -> bool:
        """`cx = this.cx`, `{ a, b } = cx.info`, `has = o.has || {}`: a shorter name for something, not a step."""
        if not isinstance(s, ir.Assign) or s.value is None or not all(isinstance(t, (ir.Name, ir.DictPat, ir.TupleLit, ir.ListLit)) for t in s.targets):
            return False
        v = s.value
        if isinstance(v, ir.Binary) and v.op in ("or", "||", "??") and (isinstance(v.right, ir.Const) or isinstance(v.right, (ir.ListLit, ir.DictLit)) and not v.right.items):
            v = v.left
        return isinstance(v, ir.Name) or isinstance(v, ir.Attr) and bool(ir.dotted(v))

    def move(self, s) -> str | None:
        x = self.x
        if isinstance(s, ir.ExprStmt) and isinstance(s.x, ir.Const):
            return None                                   # the docstring
        if isinstance(s, ir.Function):
            self.helpers.append({"name": s.name, "span": s.span, "sid": getattr(s, "sid", "")})
            return None
        if isinstance(s, (ir.Import, ir.Scope)) or isinstance(s, ir.Jump) and s.kind == "pass":
            return None
        if isinstance(s, ir.Assign) and s.decl == "result" or self.alias(s):
            return None
        if isinstance(s, ir.ExprStmt) and isinstance(s.x, ir.Call) and QUIET.search(ir.dotted(s.x.fn)):
            return None
        if isinstance(s, ir.Assign) and isinstance(s.value, ir.Call) and QUIET.search(ir.dotted(s.value.fn)):
            return None
        g = self.guard(s)
        if g:
            return g
        cases = self.chain(s)
        if len(cases) >= 3:
            self.sub = [{"text": (f"If {x.condition(c)}: " if c is not None else "Otherwise: ") + self.summary(b, 2), "span": sp} for c, b, sp in cases[:10]] +                 ([{"text": f"… and {len(cases) - 10} more cases", "span": None}] if len(cases) > 10 else [])
            self.cases = len(cases)
            return f"Picks one of {len(cases)} ways to go, by checking these in order"
        if isinstance(s, ir.If):
            t = f"If {x.condition(s.test)}: {self.summary(s.body)}"
            if s.orelse:
                t += f"; otherwise {self.summary(s.orelse)}"
            return t
        if isinstance(s, ir.Loop):
            head = x.statement(s).rstrip("?")
            return f"{head}: {self.summary(s.body)}"
        if isinstance(s, ir.Try):
            t = f"Try to do this: {self.summary(s.body)}"
            if s.handlers:
                t += f"; if it fails, {self.summary(s.handlers[0].body, 2)}"
            if s.final:
                t += f"; either way, {self.summary(s.final, 2)}"
            return t
        if isinstance(s, ir.With):
            return f"{x.statement(s)}: {self.summary(s.body)}"
        if isinstance(s, ir.Switch):
            return f"{x.statement(s).rstrip('?').capitalize()}? There are {len(s.cases)} cases"
        if isinstance(s, ir.Block):
            return self.summary(s.body).capitalize()
        return x.statement(s)

    def inner(self, s):
        """The body of a function handed to a call, when that body is where the work is: into(el, async () => { ... })"""
        e = s.x if isinstance(s, ir.ExprStmt) else s.value if isinstance(s, ir.Assign) else s.x if isinstance(s, ir.Return) else None
        e = e.x if isinstance(e, ir.Await) else e
        if not isinstance(e, ir.Call):
            return None
        return next((a.fn.body for a in e.args if isinstance(a, ir.Lambda) and isinstance(a.fn.body, list) and len(a.fn.body) >= 3), None)

    def moves(self, body, top=True) -> list:
        out, keep, self.helpers = [], self.helpers, []
        for s in body:
            self.sub = self.cases = None
            t = self.move(s)
            if t:
                out.append({"text": t[:1].upper() + t[1:], "span": s.span, **({"sub": self.sub} if self.sub else {}), **({"cases": self.cases} if self.cases else {})})
                if isinstance(s, ir.Loop) and s.kind == "each" and s.iter is not None and top:
                    self.loops.append(s)
        if top and len(out) <= 3:                         # the work happens inside a function it hands over: say those steps too
            for m, s in zip(out, [s for s in body if self.move_quiet(s)]):
                inside = self.inner(s) if "sub" not in m else None
                if inside:
                    m["sub"] = [{"text": x["text"], "span": x["span"]} for x in self.moves(inside, False)][:MOVES]
                    m["text"] += ". When that runs, it does this:"
                    break
        if len(out) > MOVES:                              # keep the first moves and the last one, which is often the answer
            cut = len(out) - MOVES + 1
            out = out[:MOVES - 1] + [{"text": f"… {cut} more steps (the Steps tab shows them all)", "span": None}] + out[-1:]
        if self.helpers:
            out.insert(0, {"text": f"Defines {'a helper' if len(self.helpers) == 1 else str(len(self.helpers)) + ' helpers'} for later: {join_and([code(h['name']) for h in self.helpers[:5]])}", "span": self.helpers[0]["span"]})
        self.helpers = keep
        return out

    # -------------------------------------------------------------------- all

    def to_json(self) -> dict:
        fn = self.fn
        if not isinstance(fn, ir.Function):
            return {}
        body = fn.body
        moves = self.moves(body)
        return {
            "moves": moves,
            "needs": [{"name": p[0], "type": p[1] if len(p) > 1 else ""} for p in self.sym.params if p[0] in self.params],
            "reads": self.reads(body)[:8],
            "changes": self.changes(body)[:8],
            "gives": self.gives(body),
            "fails": self.fails(body),
            "outside": self.outside(),
            "uses": self.uses(body),
        }

    def light(self) -> dict:
        """Only what the sentence needs, without the outline: a class card asks for a sentence about every method."""
        if not isinstance(self.fn, ir.Function):
            return {}
        body = self.fn.body
        top = [s for s in body if not (isinstance(s, ir.ExprStmt) and isinstance(s.x, ir.Const)) and not isinstance(s, (ir.Function, ir.Import, ir.Scope)) and not self.alias(s)]
        self.loops = [s for s in top if isinstance(s, ir.Loop) and s.kind == "each" and s.iter is not None]
        cases = next((len(c) for s in top for c in [self.chain(s)] if len(c) >= 3), 0)
        return {"changes": self.changes(body), "gives": self.gives(body), "uses": self.uses(body, light=True), "outside": self.outside(), "count": len(top), "cases": cases}

    def sentence(self, g=None) -> str:
        """One line for a function without a comment, built from the facts above."""
        g = g if g is not None else self.light()
        if not g:
            return ""
        verb, _, what = words(self.sym.name).partition(" ")
        changes, gives, uses, outside = g["changes"], g["gives"], g["uses"], g["outside"]
        bits = []
        if self.loops:
            bits.append(f"goes through {self.x.phrase(self.loops[0].iter, 1)}")
        if changes:
            mine = [c["what"].removeprefix("this object's ") for c in changes if c["what"].startswith("this object's ")]
            other = [c["what"] for c in changes if not c["what"].startswith("this object's ")]
            said = ([f"this object's {join_and(mine[:3])}" + (f" and {len(mine) - 3} more" if len(mine) > 3 else "")] if mine else []) + other[:2]
            bits.append("updates " + join_and(said))
        cases = g.get("cases") or next((m["cases"] for m in g.get("moves", ()) if m.get("cases")), 0)
        if cases and g.get("count", len(g.get("moves", ()))) <= 3:
            bits.insert(0, f"checks which of {cases} cases it is and acts on it")
        if len(gives) > 2:
            bits.append(f"gives back one of {len(gives)}{'+' if len(gives) == 4 else ''} different answers, depending on the case")
        elif gives:
            bits.append("gives back " + gives[0]["short"] + (" or something else, depending on the case" if len(gives) > 1 else ""))
        if not changes and not gives and uses:
            bits.append("hands the work to " + join_and([code(u["name"]) for u in uses[:3]]))
        elif len(bits) == 1 and uses:
            helps = [u for u in uses if not u.get("makes")] or uses
            bits[0] += ", with help from " + join_and([code(u["name"]) for u in helps[:3]])
        if outside:
            bits.append(join_and([o["text"] for o in outside[:2]]))
        lead = f"{third(verb).capitalize()} {what}".strip() if verb in VERBS and what else ""
        text = join_and(bits)
        if lead:
            return f"{lead}: it {text}." if text else f"{lead}."
        return (text[:1].upper() + text[1:] + ".") if text else ""


def short_say(sym) -> str:
    """A line about a function we only name in passing: its own comment, or its name in words."""
    said = first_sentence(sym.doc, 140)
    if said:
        return said
    verb, _, what = words(sym.name).partition(" ")
    if verb in VERBS and what:
        return f"{third(verb).capitalize()} {what}."
    return ""


def gist(project, sid) -> dict:
    d, fn = project.function(sid)
    sym = project.symbol(sid)
    if d is None or not isinstance(fn, ir.Function):
        return {}
    g = Gist(project, d, sym, fn)
    out = g.to_json()
    out["sentence"] = first_sentence(sym.doc, 260) or g.sentence(out)
    return out
