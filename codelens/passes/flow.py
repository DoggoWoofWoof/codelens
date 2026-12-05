"""Where do values come from and where do they go?

`Flow` is a classic reaching-definitions analysis done directly on the IR: walk the function once
(loops twice), keep "which step last wrote each variable", and draw an edge every time one is read.
It knows the fields of an object apart, one level deep: user.skills = x says nothing about user.email, but a
later save(user) reads both.

`Tracer` then hops between functions: an argument becomes a parameter, a return value comes back to the
caller, a variable is used by a function written inside its own, a constant is imported by another file.
That is what the Variable view draws.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .. import ir

MUTATORS = set("""append extend insert add update push unshift splice pop shift remove discard clear sort reverse set delete setdefault
write writelines appendleft put putAll addAll fill enqueue dequeue add_ mul_ copy_ zero_ fill_ scatter_ strcpy strcat""".split())
C_WRITES = {"strcpy", "strcat", "strncpy", "sprintf", "snprintf", "scanf", "memcpy", "memset", "fgets", "fscanf", "sscanf", "read", "recv"}


@dataclass(slots=True)
class Step:
    id: int
    kind: str            # param outer assign update condition loop return raise call function
    span: tuple
    text: str
    reads: set = field(default_factory=set)
    writes: set = field(default_factory=set)
    weak: set = field(default_factory=set)      # changed in place: earlier values still matter
    calls: list = field(default_factory=list)   # [(ir.Call | ir.JSX, target sid, confidence)]
    depth: int = 0
    parts: dict = field(default_factory=dict)   # variable -> the fields it reads; None among them is all of it
    marks: dict = field(default_factory=dict)   # variable -> {(field, replaced)} it changes in place


class Flow:
    def __init__(self, project, sid):
        self.p, self.sid = project, sid
        self.sym = project.symbol(sid)
        self.d = project.detail(self.sym.path)
        self.at, self.bindings = self.d.names.at, self.d.names.bindings
        self.links = project.links(self.sym.path)
        self.steps: list[Step] = []
        self.edges: dict = {}                    # (src, dst) -> {variable names}
        self.by_node: dict = {}
        self.outer: dict = {}
        self.setters: dict = {}                  # React: binding of setX -> binding of x
        self.depth = 0
        self._parts, self._marks = defaultdict(set), defaultdict(set)
        self._fields: dict = defaultdict(set)    # variable -> the fields that were written one by one
        self._loops: list = []                   # [(label, is it a loop, does `break` leave it, the states at each jump out)]
        fn = self.d.functions.get(sid)
        state: dict = {}
        if isinstance(fn, ir.Function):
            for p in fn.params:
                names = [n for n in ir.target_names(p.target) if n.id not in ("self", "cls", "this")]
                if names:
                    self.step(p, "param", p.span, self.src(p.span), state, writes={self.key(n) for n in names})
            self.block(fn.body, state)
        elif fn is None:                         # module level
            self.block(self.d.file.body, state)

    # ---------------------------------------------------------------- helpers

    def src(self, span, limit=110):
        ls = self.d.lines[span[0] - 1:span[2]]
        if not ls:
            return ""
        if span[0] == span[2]:
            t = ls[0][span[1]:span[3]]
        else:
            t = " ".join([ls[0][span[1]:].strip(), *(x.strip() for x in ls[1:4])])
        t = " ".join(t.split())
        return t if len(t) <= limit else t[:limit - 1] + "…"

    def key(self, n: ir.Name):
        return self.at.get((n.span[0], n.span[1]))

    def name(self, key):
        return key if isinstance(key, str) else self.bindings[key].name

    def tracked(self, key):
        if key is None:
            return False
        b = self.bindings[key]
        if b.kind in ("import", "class", "external") or b.name in ("self", "cls", "this", "super"):
            return False
        if b.kind == "function":
            return b.owner == self.sid and not b.owner.endswith("::")
        if b.kind == "field":
            return False
        s = self.p.symbol(b.ref[1]) if b.ref and b.ref[0] == "sym" and b.owner.endswith("::") else None
        return s is None or s.kind == "variable"

    def scan(self, node):
        """(reads, weakly written, calls) of everything inside an expression, lambdas included."""
        reads, weak, calls, inner = set(), set(), [], set()
        skip, methods, part = set(), set(), {}
        for n in ir.walk(node):
            t = type(n)
            if t is ir.Name:
                if id(n) not in skip:
                    k = self.key(n)
                    if self.tracked(k):
                        reads.add(k)
                        self._parts[k].add(part.get(id(n)))
            elif t is ir.Index:
                if isinstance(n.obj, ir.Name):
                    part[id(n.obj)] = self.field_name(n)
            elif t is ir.Attr:
                if isinstance(n.obj, ir.Name) and id(n) not in methods:
                    part[id(n.obj)] = n.name
                if isinstance(n.obj, ir.Name) and n.obj.id in ("self", "this"):
                    skip.add(id(n.obj))
                    link = self.links.get((n.name_span[0], n.name_span[1]))
                    if link is None or self.p.symbol(link[0]).kind not in ("method", "function"):
                        reads.add("self." + n.name)
            elif t is ir.Call:
                methods.add(id(n.fn))                # user.save() uses all of user, not a field called save
                sp = n.fn.name_span if isinstance(n.fn, ir.Attr) else n.fn.span
                link = self.links.get((sp[0], sp[1]))
                if link is not None:
                    calls.append((n, link[0], link[1]))
                if isinstance(n.fn, ir.Attr) and n.fn.name in MUTATORS:
                    self.change(n.fn.obj, weak)
                elif isinstance(n.fn, ir.Name):
                    s = self.setters.get(self.key(n.fn))
                    if s is not None:
                        weak.add(s)
                    if self.sym.lang == "c" and n.fn.id in C_WRITES and n.args and not isinstance(n.args[0], ir.Unary):
                        self.change(n.args[0], weak)
                for a in n.args if self.sym.lang in ("c", "go", "rust") else ():
                    if isinstance(a, ir.Unary) and a.op == ("&mut" if self.sym.lang == "rust" else "&"):
                        self.change(a.x, weak)                 # whoever gets the address can write to it
            elif t is ir.JSX and n.tag_expr is not None:
                sp = n.tag_expr.name_span if isinstance(n.tag_expr, ir.Attr) else n.tag_expr.span
                link = self.links.get((sp[0], sp[1]))
                if link is not None:
                    calls.append((n, link[0], link[1]))
            elif t is ir.Function:
                for p in n.params:
                    inner |= {self.key(x) for x in ir.target_names(p.target)}
            elif t is ir.Match or t is ir.Case:
                skip.update(map(id, n.binds))
                inner |= {self.key(x) for x in n.binds}
            elif t is ir.Comp:
                for tg, _, _ in n.gens:
                    inner |= {self.key(x) for x in ir.target_names(tg)}
            elif t is ir.Assign:
                for tg in n.targets:
                    self._writes_inside(tg, n.decl, inner, weak)
            elif t is ir.AssignExpr:
                self._writes_inside(n.target, "", inner, weak)
            elif t is ir.Loop and n.target is not None:
                inner |= {self.key(x) for x in ir.target_names(n.target)}
            elif t is ir.Handler and n.name is not None:
                inner |= {self.key(x) for x in ir.target_names(n.name)}
        return reads - inner, weak - inner, calls

    def _writes_inside(self, tg, decl, inner, weak):
        names = ir.target_names(tg)
        if decl and not isinstance(tg, (ir.Attr, ir.Index)):
            inner |= {self.key(x) for x in names}
        elif names:
            weak |= {k for k in map(self.key, names) if self.tracked(k)}
        else:
            self.change(tg, weak)

    @staticmethod
    def field_name(n):
        """The field an expression like user.name or row["name"] is about; None when only running it would tell."""
        if isinstance(n, ir.Attr):
            return n.name
        return n.index.value if isinstance(n, ir.Index) and isinstance(n.index, ir.Const) and n.index.type == "str" else None

    def change(self, e, weak, replaced=False):
        """Something changes in place: note the variable and, when it is plain which, the field."""
        k = self.root(e)
        if k is None:
            return
        weak.add(k)
        x, f = e, None
        while isinstance(x, (ir.Attr, ir.Index, ir.Call)):
            f = None if isinstance(x, ir.Call) else self.field_name(x)
            x = x.fn if isinstance(x, ir.Call) else x.obj
        f = None if isinstance(k, str) else f
        self._marks[k].add((f, replaced and f is not None and not isinstance(e.obj, (ir.Attr, ir.Index, ir.Call))))

    def root(self, e):
        """The variable that changes when you write to this expression."""
        x = e
        while isinstance(x, (ir.Attr, ir.Index, ir.Call)):
            if isinstance(x, ir.Attr) and isinstance(x.obj, ir.Name) and x.obj.id in ("self", "this"):
                return "self." + x.name
            x = x.fn if isinstance(x, ir.Call) else x.obj
        if isinstance(x, ir.Unary) and x.op in ("*", "&", "&mut"):
            return self.root(x.x)
        if isinstance(x, ir.Name):
            k = self.key(x)
            return k if self.tracked(k) else None
        return None

    def step(self, node, kind, span, text, state, reads=(), writes=(), weak=(), calls=()):
        s = self.by_node.get(id(node))
        if s is None:
            s = Step(len(self.steps), kind, span, text, set(reads), set(writes), set(weak), list(calls), self.depth, dict(self._parts), dict(self._marks))
            self.steps.append(s)
            self.by_node[id(node)] = s
        for k in sorted(s.reads | s.weak, key=str):              # in the same order every time, or the picture would look different on every visit
            src = self.writers(state, k, s)
            if not src:
                o = self.outer.get(k)
                if o is None:
                    b = None if isinstance(k, str) else self.bindings[k]
                    sp = b.defs[0] if b is not None and b.defs else s.span
                    o = Step(len(self.steps), "outer", sp, self.name(k), writes={k})
                    self.steps.append(o)
                    self.outer[k] = o
                src = (o.id,)
                state[k] = frozenset(src)
            for d in src:
                if d != s.id:
                    self.edges.setdefault((d, s.id), set()).add(self.name(k))
        for k in s.writes:
            state[k] = frozenset((s.id,))
            for f in self._fields.get(k, ()):
                state.pop((k, f), None)
        for k in s.weak:
            for f, replaced in s.marks.get(k) or {(None, False)}:
                at = k if f is None else (k, f)
                state[at] = frozenset((s.id,)) if replaced else frozenset(state.get(at, ())) | {s.id}
                if f is not None:
                    self._fields[k].add(f)
        return s

    def writers(self, state, k, s):
        """The steps whose work step `s` sees when it looks at variable `k`."""
        src, fields = set(state.get(k, ())), self._fields.get(k)
        if fields and src:
            seen = (s.parts.get(k) or {None}) if k in s.reads else set()
            seen = seen | {f for f, replaced in s.marks.get(k, ()) if f is not None and not replaced}
            for f in fields if None in seen else seen & fields:
                src |= state.get((k, f), frozenset())
        return sorted(src)

    @staticmethod
    def merge(a, b):
        if a is None:
            return b
        if b is None:
            return a
        out = dict(a)
        for k, v in b.items():
            out[k] = frozenset(out.get(k, ())) | v
        return out

    # -------------------------------------------------------------- statements

    def block(self, stmts, state):
        """Returns the state after the block, or None when control never gets there."""
        for s in stmts:
            if state is None:
                return None
            state = self.stmt(s, state)
        return state

    def inner(self, stmts, state):
        self.depth += 1
        r = self.block(stmts, dict(state))
        self.depth -= 1
        return r

    def stmt(self, s, st):
        self._parts, self._marks = defaultdict(set), defaultdict(set)
        t = type(s)
        if t is ir.Assign:
            reads, weak, calls = self.scan(s.value) if s.value is not None else (set(), set(), [])
            writes = set()
            for tg in s.targets:
                names = ir.target_names(tg)
                if names:
                    ks = {k for k in map(self.key, names) if self.tracked(k) or (k is not None and self.bindings[k].kind == "global")}
                    if s.op == "=":
                        writes |= ks
                    else:
                        reads |= ks
                        writes |= ks
                elif isinstance(tg, ir.Attr) and isinstance(tg.obj, ir.Name) and tg.obj.id in ("self", "this"):
                    writes.add("self." + tg.name)
                    if s.op != "=":
                        reads.add("self." + tg.name)
                else:
                    held = {k: set(v) for k, v in self._parts.items()}
                    r2, _, c2 = self.scan(tg)
                    k, calls = self.root(tg), calls + c2
                    if s.op == "=" and k is not None and not isinstance(k, str) and k not in reads:
                        r2 = r2 - {k}                    # user.skills = x changes user, it does not look inside it
                        self._parts.pop(k, None)
                    elif s.op == "=" and k in held:
                        self._parts[k] = held[k]
                    reads = reads | r2
                    self.change(tg, weak, s.op == "=")
            self._react_state(s)
            kind = "update" if s.op != "=" or (weak and not writes) else "assign"
            self.step(s, kind, s.span, self.src(s.span), st, reads, writes, weak, calls)
            return st
        if t in (ir.ExprStmt, ir.Later):
            if isinstance(s.x, ir.Const):
                return st
            reads, weak, calls = self.scan(s.x)
            self.step(s, "update" if weak else "call", s.span, self.src(s.span), st, reads, (), weak, calls)
            return st
        if t is ir.If:
            self._cond(s, s.test, st)
            return self.merge(self.inner(s.body, st), self.inner(s.orelse, st) if s.orelse else dict(st))
        if t is ir.Loop:
            return self._loop(s, st)
        if t in (ir.Return, ir.Raise):
            if s.x is not None:
                reads, weak, calls = self.scan(s.x)
                self.step(s, "return" if t is ir.Return else "raise", s.span, self.src(s.span), st, reads, (), weak, calls)
            return None
        if t is ir.Jump:
            if s.kind in ("break", "continue"):
                to = next((x for x in reversed(self._loops) if (x[0] == s.label if s.label else x[1 if s.kind == "continue" else 2])), None)
                if to is not None:
                    to[3].append(dict(st))
            return None if s.kind in ("break", "continue") else st
        if t is ir.Try:
            after = self.inner(s.body, st)
            mid = self.merge(dict(st), after)
            outs = [self.inner(s.orelse, after) if after is not None else None]
            for h in s.handlers:
                hs = dict(mid)
                if h.name is not None:
                    ks = {self.key(n) for n in ir.target_names(h.name)}
                    self.step(h, "assign", (*h.span[:2], h.span[0], h.span[1] + 60), self.src((*h.span[:2], h.span[0], 999)), hs, writes=ks)
                outs.append(self.inner(h.body, hs))
            out = None
            for o in outs:
                out = self.merge(out, o)
            if s.final:
                out2 = self.inner(s.final, out if out is not None else mid)
                return out2 if out is not None else None
            return out
        if t is ir.With:
            for e, tg in s.items:
                reads, weak, calls = self.scan(e)
                ks = {self.key(n) for n in ir.target_names(tg)}
                self.step(e, "assign" if ks else "call", s.span[:2] + (s.span[0], 999), self.src((*s.span[:2], s.span[0], 999)), st, reads, ks, weak, calls)
            return self.inner(s.body, st)
        if t is ir.Switch:
            if s.subject is not None:
                self._cond(s, s.subject, st)
            out, has_default = None, s.subject is None
            self._loops.append((s.label, False, s.falls, []))
            for c in s.cases:
                has_default = has_default or not c.tests
                cs = dict(st)
                if c.binds or c.guard is not None or s.subject is None and c.tests:
                    self._case(s, c, cs)
                out = self.merge(out, self.inner(c.body, cs))
            for b in self._loops.pop()[3]:
                out = self.merge(out, b)
            return out if has_default else self.merge(out, dict(st))
        if t is ir.Function:
            reads, weak, calls = self.scan(s)
            k = next((b.id for b in self.bindings if b.kind == "function" and b.name == s.name and b.owner == self.sid), None)
            if not self.sid.endswith("::"):
                head = self.src((*s.span[:2], s.span[0], 999), 80)
                self.step(s, "function", s.span, head, st, reads - {k}, {k} if k is not None else (), weak, calls)
            return st
        if t is ir.Block:
            return self.inner(s.body, st)
        if t is ir.Assert:
            self._cond(s, s.test, st)
            return st
        return st

    def _react_state(self, s):
        """const [x, setX] = useState(...): calling setX later means writing x."""
        v = s.value
        if isinstance(v, ir.Call) and len(s.targets) == 1 and isinstance(s.targets[0], ir.TupleLit) and len(s.targets[0].items) == 2:
            if ir.dotted(v.fn).split(".")[-1] in ("useState", "useReducer", "useOptimistic", "useSignal", "useRecoilState", "useAtom"):
                a, b = s.targets[0].items
                if isinstance(a, ir.Name) and isinstance(b, ir.Name):
                    self.setters[self.key(b)] = self.key(a)

    def _cond(self, s, test, st):
        reads, weak, calls = self.scan(test)
        end = test.span if test.span[0] else s.span
        self.step(s, "condition", (s.span[0], s.span[1], end[2], end[3]), self.src(test.span), st, reads, self.bound(test), weak, calls)

    def bound(self, test) -> set:
        """The variables a pattern in a condition makes: if let Some(x) = find()."""
        return {k for m in ir.walk(test, into_functions=False) if isinstance(m, ir.Match) for k in map(self.key, m.binds) if k is not None}

    def _case(self, s, c, st):
        """One arm of a match that takes the value apart, or of a select that receives one."""
        reads, weak, calls = self.scan([x for x in (s.subject, *c.tests, c.guard) if x is not None])
        ks = {k for k in map(self.key, c.binds) if k is not None}
        for t in c.tests:
            ks |= self.bound(t)
        last = c.guard or c.tests[-1]
        self.step(c, "assign" if ks else "condition", (*c.span[:2], *last.span[2:]), self.src((*c.span[:2], *last.span[2:])), st, reads - ks, ks, weak, calls)

    def _loop(self, s, st):
        for x in s.init:
            st = self.stmt(x, st) or st
        if s.kind == "each":
            reads, weak, calls = self.scan(s.iter)
            ks = {k for k in map(self.key, ir.target_names(s.target)) if k is not None}
            entry = dict(st)
            for _ in range(2):
                cur = dict(entry)
                end = s.iter.span
                self.step(s, "loop", (*s.span[:2], end[2], end[3]), self.src((*s.span[:2], end[2], end[3])), cur, reads, ks, weak, calls)
                self._loops.append((s.label, True, True, []))
                out = self.inner(s.body, cur)
                for b in self._loops.pop()[3]:
                    out = self.merge(out, b)
                entry = self.merge(entry, out)
            out = entry
        else:
            entry = dict(st)
            for _ in range(2):
                cur = dict(entry)
                if s.test is not None:
                    self._cond(s, s.test, cur)
                self._loops.append((s.label, True, True, []))
                out = self.inner(s.body, cur)
                for b in self._loops.pop()[3]:
                    out = self.merge(out, b)
                for x in s.update:
                    if out is not None:
                        out = self.stmt(x, out)
                entry = self.merge(entry, out)
            out = entry
        return self.inner(s.orelse, out) if s.orelse else out

    # ------------------------------------------------------------------ output

    def to_json(self):
        used = {i for e in self.edges for i in e}
        keep = [s for s in self.steps if s.id in used or s.kind in ("param", "return")]
        return {
            "nodes": [{"id": s.id, "kind": s.kind, "span": s.span, "text": s.text, "writes": sorted(self.name(k) for k in s.writes | s.weak if k is not None),
                       "calls": [{"sid": c[1], "conf": c[2]} for c in s.calls][:6]} for s in keep],
            "edges": [{"from": a, "to": b, "vars": sorted(v)} for (a, b), v in self.edges.items()],
        }


# --------------------------------------------------------------------- tracing

class Tracer:
    """Follow one variable forwards ("where does it go?") or backwards ("where does it come from?")."""
    MAX_STATIONS = 24

    def __init__(self, project, forward=True, depth=3):
        self.p, self.forward, self.depth = project, forward, depth
        self.stations: list = []
        self.hops: list = []
        self.seen: dict = {}
        self.cut = False                         # there was more than fits
        self.todo: list = []                     # boxes whose neighbours are still to be found, nearest first

    def run(self, path, line, col):
        d = self.p.detail(path)
        bid = d.names.at.get((line, col))
        if bid is None:
            return None
        b = d.names.bindings[bid]
        sid = owner = b.owner or f"{path}::"
        # the click may be inside a nested function that closes over the variable: start where it lives
        f = self.p.flow(sid)
        starts = {s.id for s in f.steps if bid in s.writes or bid in s.weak} if self.forward else \
                 {s.id for s in f.steps if bid in s.writes or bid in s.weak}
        if not starts:
            starts = {s.id for s in f.steps if bid in s.reads}
        self.visit(owner, starts, {bid}, b.name, 0)
        while self.todo:
            self.expand(*self.todo.pop(0))
        return {"variable": b.name, "forward": self.forward, "stations": self.stations, "hops": self.hops, "cut": self.cut}

    def visit(self, sid, starts, keys, label, depth, entered=False, only=None):
        """`entered` = we came in through a call. The value then leaves through that same call, which the
        caller's own steps already show, so there is no need to wander off to every other caller."""
        mark = (sid, frozenset(starts), entered, frozenset(only[0]) if only else None)
        if mark in self.seen:
            return self.seen[mark]
        if len(self.stations) >= self.MAX_STATIONS:
            self.cut = True
            return None
        idx = self.seen[mark] = len(self.stations)
        sym = self.p.symbol(sid)
        st = {"id": idx, "sid": sid, "name": sym.qual or sym.name, "path": sym.path, "var": label, "steps": [], "depth": depth}
        self.stations.append(st)
        f = self.p.flow(sid)
        nxt, prev = defaultdict(list), defaultdict(list)
        for (a, b), vs in f.edges.items():
            nxt[a].append((b, vs))
            prev[b].append((a, vs))
        names0 = {f.name(k) for k in keys}
        reached, queue = {}, []
        for s in starts:
            reached[s] = 0
            queue.append(s)
        while queue:
            s = queue.pop(0)
            if not self.forward and f.steps[s].kind == "function":
                continue                             # a helper that changes it: what else the helper uses is shown in its own box
            for o, vs in (nxt if self.forward else prev)[s]:
                if self.forward and s in starts and reached[s] == 0 and names0 and not (vs & names0) and f.steps[s].kind == "param":
                    continue                         # f({a, b}): only follow the one that was asked about
                if only and s in starts and not (vs & only[0]):
                    continue                         # g(x, y): only the argument that was asked about
                if o not in reached:
                    reached[o] = reached[s] + 1
                    queue.append(o)
        order = sorted(reached, key=lambda i: (f.steps[i].span[0], i))
        tainted = {k for i in reached for k in (f.steps[i].writes if f.steps[i].kind != "param" else set()) | f.steps[i].weak} | set(keys)
        for i in [i for i in order if not self._setter(f, f.steps[i])][:40]:
            s = f.steps[i]
            st["steps"].append({"kind": s.kind, "span": s.span, "text": s.text, "start": i in starts,
                                "writes": sorted(f.name(k) for k in (s.writes | s.weak) if k is not None)})
        if depth < self.depth:
            self.todo.append((idx, f, sid, keys, starts, order, tainted, depth, entered, only))
        return idx

    def expand(self, idx, f, sid, keys, starts, order, tainted, depth, entered, only):
        if len(self.stations) >= self.MAX_STATIONS:
            self.cut = True
        else:
            for i in order:
                s = f.steps[i]
                if self.forward:
                    self._into_calls(f, s, tainted, idx, depth)
                    if s.kind == "return" and not entered:
                        self._back_to_callers(sid, idx, depth, s)
                else:
                    self._from_outside(f, sid, s, idx, depth)
                    self._from_returns(f, s, idx, depth, only[1] if only and i in starts else None)
                    if s.kind == "param" and not entered:
                        self._from_callers(f, sid, s, keys if i in starts else s.writes, idx, depth)
            if self.forward:                             # the variable itself, and those that were made from it
                made = {k for i in order if i not in starts and f.steps[i].kind in ("assign", "loop") for k in f.steps[i].writes}
                mine = sorted(k for k in made | set(keys) if isinstance(k, int) and f.bindings[k].owner == sid)
                self._inside(f, sid, {k: f.bindings[k].uses for k in mine}, idx, depth, "used inside")
                for k in mine if sid.endswith("::") else ():
                    self._imported(f, sid, k, idx, depth)
            else:                                        # functions written inside this one may change it too
                mine = sorted(k for k in keys if isinstance(k, int) and f.bindings[k].owner == sid)
                self._inside(f, sid, {k: f.bindings[k].defs + [u for s, x in f.setters.items() if x == k for u in f.bindings[s].uses] for k in mine}, idx, depth, "changed inside")

    def _setter(self, f, step):
        """The setX of a React state, seen from a function inside the component: plumbing, not a value."""
        k = next(iter(step.writes), None)
        return step.kind == "outer" and isinstance(k, int) and bool(f.bindings[k].owner) and f.bindings[k].owner != f.sid and k in self.p.flow(f.bindings[k].owner).setters

    def hop(self, a, b, kind, label, span, path):
        if b is not None and not any(h["from"] == a and h["to"] == b or label == "set outside it" and h["from"] == b and h["to"] == a for h in self.hops):
            self.hops.append({"from": a, "to": b, "kind": kind, "label": label, "span": span, "path": path})

    def _inside(self, f, sid, places, idx, depth, label):
        """Functions written inside this one that touch its variables."""
        found = defaultdict(dict)
        for k, spans in places.items():
            for inner, at in self._by_function(f.sym.path, spans).items():
                if inner != sid:
                    found[inner][k] = at
        for inner, by in sorted(found.items(), key=lambda x: min(x[1].values())):
            at = sorted(sp for v in by.values() for sp in v)
            starts = steps_at(self.p.flow(inner), at)
            if starts:
                j = self.visit(inner, starts, set(by), ", ".join(f.bindings[k].name for k in by), depth + 1)
                self.hop(idx, j, "inside", label, at[0], f.sym.path)

    def _imported(self, f, sid, k, idx, depth):
        """Other files that bring this variable in."""
        b, path = f.bindings[k], f.sym.path
        var = b.ref[1] if b.ref and b.ref[0] == "sym" and sid.endswith("::") else ""
        for e in self.p.linker.inc.get(var, ()) if var.startswith(sid) else ():
            other = self.p.symbol(e.src).path
            if other == path:
                continue
            names = self.p.detail(other).names
            there = names.at.get((e.span[0], e.span[1]))
            for fn, at in self._by_function(other, names.bindings[there].uses if there is not None else [e.span]).items():
                g = self.p.flow(fn)
                starts = steps_at(g, at)
                if starts:
                    j = self.visit(fn, starts, {there} if there is not None else set(), names.bindings[there].name if there is not None else b.name, depth + 1)
                    self.hop(idx, j, "import", "imported by", at[0], other)

    def _by_function(self, path, spans) -> dict:
        """The innermost function around each place -> those places."""
        fns, out = [s for s in self.p.facts[path].symbols if s.kind in ("function", "method", "component", "hook")], {}
        for sp in sorted(spans):
            around = [s for s in fns if tuple(s.span[:2]) <= tuple(sp[:2]) < tuple(s.span[2:]) and tuple(sp[:2]) != tuple(s.name_span[:2])]
            out.setdefault(max(around, key=lambda s: s.span[:2]).id if around else f"{path}::", []).append(sp)
        return out

    def _from_outside(self, f, sid, step, idx, depth):
        """Going back: a variable of the function around this one, or a constant of another file."""
        if step.kind == "outer":
            for k in () if self._setter(f, step) else step.writes:
                owner = None if isinstance(k, str) else f.bindings[k].owner
                if owner and owner != sid:
                    starts = {s.id for s in self.p.flow(owner).steps if k in s.writes or k in s.weak}
                    if starts:
                        j = self.visit(owner, starts, {k}, f.bindings[k].name, depth + 1)
                        self.hop(idx, j, "outside", "set outside it", step.span, f.sym.path)
            return
        for (line, col), (var, _, kind) in self._constants(f.sym.path):
            if tuple(step.span[:2]) <= (line, col) < tuple(step.span[2:]) and step.id in steps_at(f, [(line, col)]):
                v = self.p.symbol(var)
                g = self.p.flow(f"{v.path}::")
                k = self.p.detail(v.path).names.at.get(tuple(v.name_span[:2]))
                starts = {s.id for s in g.steps if k is not None and (k in s.writes or k in s.weak)}
                if starts:
                    j = self.visit(f"{v.path}::", starts, {k}, v.name, depth + 1)
                    self.hop(idx, j, "import", "imported from there", step.span, f.sym.path)

    def _constants(self, path) -> list:
        """Every place in a file that mentions a variable of another file."""
        return self.p.once(("constants", path), lambda: [
            (at, x) for at, x in self.p.links(path).items() if self.p.symbol(x[0]).kind == "variable" and self.p.symbol(x[0]).path != path])

    def _into_calls(self, f, step, tainted, idx, depth):
        for node, target, conf in step.calls:
            fn_sym = self.p.symbol(target)
            if fn_sym is None or fn_sym.kind in ("variable", "class", "interface", "type"):
                continue
            pairs = bind_arguments(self.p, node, target)
            for expr, param_names, label in pairs:
                reads, _, _ = f.scan(expr)
                if reads & tainted:
                    g = self.p.flow(target)
                    keys = {k for s in g.steps if s.kind == "param" for k in s.writes if g.name(k) in param_names}
                    starts = {s.id for s in g.steps if s.kind == "param" and s.writes & keys}
                    if starts:
                        j = self.visit(target, starts, keys, label, depth + 1, True)
                        self.hop(idx, j, "argument", f"passed in as {label}", step.span, f.sym.path)

    def _back_to_callers(self, sid, idx, depth, step):
        for e in [e for e in self.p.linker.inc.get(sid, ()) if e.kind in ("call", "new")][:4]:
            g = self.p.flow(e.src)
            for s in g.steps:
                if any(t == sid and n.span[0] <= e.span[0] <= n.span[2] for n, t, _ in s.calls):
                    j = self.visit(e.src, {s.id}, s.writes, ", ".join(sorted(g.name(k) for k in s.writes if k is not None)) or "the result", depth + 1)
                    self.hop(idx, j, "return", "returned to", step.span, self.p.symbol(sid).path)
                    break

    def _from_returns(self, f, step, idx, depth, within=None):
        for node, target, conf in step.calls:
            if within is not None and not any(n is node for e in within for n in ir.walk(e)):
                continue
            sym = self.p.symbol(target)
            if sym is None or sym.kind in ("variable", "class", "component") or step.kind in ("condition",):
                continue
            g = self.p.flow(target)
            rets = {s.id for s in g.steps if s.kind == "return"}
            if rets:
                j = self.visit(target, rets, set(), "its return value", depth + 1, True)
                self.hop(idx, j, "return", f"comes out of {sym.name}()", step.span, f.sym.path)

    def _from_callers(self, f, sid, step, keys, idx, depth):
        want = {f.name(k) for k in keys if k is not None}
        for e in [e for e in self.p.linker.inc.get(sid, ()) if e.kind in ("call", "new", "render")][:4]:
            g = self.p.flow(e.src)
            for s in g.steps:
                hit = next((n for n, t, _ in s.calls if t == sid and n.span[0] <= e.span[0] <= n.span[2]), None)
                if hit is None:
                    continue
                exprs = [x for x, names, _ in bind_arguments(self.p, hit, sid) if want & set(names)]
                reads = {k for x in exprs for k in g.scan(x)[0]}
                label = g.src(exprs[0].span, 40) if len(exprs) == 1 else " / ".join(sorted(want))
                j = self.visit(e.src, {s.id}, reads, label, depth + 1, only=({g.name(k) for k in reads}, exprs))
                self.hop(idx, j, "argument", f"handed over by {g.sym.name}", step.span, f.sym.path)
                break


def steps_at(flow, spans) -> set:
    """The smallest step around each place."""
    out = set()
    for sp in spans:
        around = [s for s in flow.steps if s.kind != "outer" and tuple(s.span[:2]) <= tuple(sp[:2]) < tuple(s.span[2:])]
        if around:
            out.add(max(around, key=lambda s: (tuple(s.span[:2]), [-x for x in s.span[2:]])).id)
    return out


def bind_arguments(project, call, target) -> list:
    """Match the arguments of a call (or the attributes of a JSX element) to the parameters of the callee.
    -> [(argument expression, {parameter variable names}, label)]"""
    sym = project.symbol(target)
    _, fn = project.function(target)
    if not isinstance(fn, ir.Function):
        return []
    params = list(fn.params)
    if sym.lang == "python" and params and params[0].name in ("self", "cls") and sym.cls and fn.role != "static":
        params = params[1:]
    elif params and params[0].kind == "self" and (sym.lang == "go" or len(call.args) < len(params)):       # rust also allows Type::method(x, ...)
        params = params[1:]
    by_name = {p.name: p for p in params}
    out = []

    def add(expr, p):
        out.append((expr, {n.id for n in ir.target_names(p.target)}, p.name if isinstance(p.target, ir.Name) else "props"))

    def add_keys(items, pat):
        for k, v in items:
            t = next((x for key, x in pat.items if key == k), None)
            if t is not None and v is not None:
                out.append((v, {n.id for n in ir.target_names(t)}, k))
            elif pat.rest is not None and v is not None:
                out.append((v, {n.id for n in ir.target_names(pat.rest)}, k))

    if isinstance(call, ir.JSX):
        if params:
            if isinstance(params[0].target, ir.DictPat):
                add_keys([(n, v) for n, v, _ in call.attrs if n], params[0].target)
            else:
                for n, v, _ in call.attrs:
                    if v is not None:
                        add(v, params[0])
        return out
    for i, a in enumerate(call.args):
        p = params[i] if i < len(params) else params[-1] if params and params[-1].kind == "star" else None
        if p is None:
            break
        if isinstance(p.target, ir.DictPat) and isinstance(a, ir.DictLit):
            add_keys([(str(k.value), v) for k, v in a.items if isinstance(k, ir.Const)], p.target)
        else:
            add(a, p)
    for k, v in call.kwargs:
        if k in by_name:
            add(v, by_name[k])
    return out
