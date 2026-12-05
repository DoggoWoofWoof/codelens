"""Where one function fits in the whole program, read off the code and the links between files:

- how the program gets to it, from a place where it starts (a main, a web address, a page);
- what depends on it: everything that would feel it if it broke;
- for every input: where callers get the value from, and what this function does with it (does it decide a branch?
  go into the answer? get handed on? what parts of it are used, which says what the value must look like);
- where its answer goes in each caller;
- which other functions it is tied to through data they share (an object's fields, a module's variables).

Functions are connected by calls, and just as much by the data they pass and share. Nothing here is guessed by a model.
"""
from __future__ import annotations

from collections import deque

from .. import ir
from .explain import DUNDER, Explainer, code, first_sentence, join_and
from .gist import Gist, short_say
from .notes import notes_of
from .tour import entry_points, is_test

CALLS = ("call", "new", "render", "http")
SELF = ("self", "this", "cls")


def callable_(s) -> bool:
    return s is not None and s.kind in ("function", "method", "component", "hook", "module")


class Context:
    def __init__(self, project, sid):
        self.p, self.sid = project, sid
        self.lk = project.linker
        self.sym = self.lk.symbols[sid]
        self.d, self.fn = project.function(sid)
        self.x = Explainer(project, self.d)

    # ----------------------------------------------------------------- the road in

    def starts(self) -> dict:
        """Places where the program starts: sid -> why. Mains, run-directly files, the handlers of web addresses."""
        def make():
            out = {}
            for e in self.p.once("entries", lambda: entry_points(self.p)):
                out.setdefault(e["sid"], e["why"])
            for r in self.p.web.routes:
                if r.handler:
                    out.setdefault(r.handler, f"answers {r.method} {r.path}")
            return out
        return self.p.once("starts", make)

    def callers(self, sid):
        return [e for e in self.lk.inc.get(sid, ()) if e.src != sid and e.src in self.lk.symbols and not is_test(self.lk.symbols[e.src].path)]

    def road(self) -> list:
        """The shortest chain of calls from a starting place down to this function: [(sid, edge that leads on)]."""
        starts = self.starts()
        if self.sid in starts:
            return [(self.sid, None)]
        back = {self.sid: None}
        q = deque([self.sid])
        found = None
        while q and len(back) < 6000:
            cur = q.popleft()
            # calls first, so a chain of real calls wins over a mere mention
            for e in sorted(self.callers(cur), key=lambda e: (e.kind not in CALLS, e.conf * -1)):
                if e.src in back:
                    continue
                back[e.src] = (cur, e)
                if e.src in starts or e.src.endswith("::") and e.src.split("::")[0] + "::" in starts:
                    found = e.src
                    break
                q.append(e.src)
            if found:
                break
        if found is None:                                  # no start reaches it: walk up to the top-most caller instead
            found = max(back, key=lambda s: self.depth_of(back, s)) if len(back) > 1 else None
        if found is None:
            return [(self.sid, None)]
        chain, cur = [], found
        while cur is not None:
            nxt = back[cur]
            chain.append((cur, nxt[1] if nxt else None))
            cur = nxt[0] if nxt else None
        return chain

    @staticmethod
    def depth_of(back, s):
        n = 0
        while back.get(s):
            s = back[s][0]
            n += 1
        return n

    def everyone_above(self) -> set:
        """Every function that, through some chain of calls, leads here."""
        seen, q = set(), deque([self.sid])
        while q and len(seen) < 20000:
            for e in self.callers(q.popleft()):
                if e.src not in seen and e.src != self.sid:
                    seen.add(e.src)
                    q.append(e.src)
        return seen

    def everything_below(self) -> set:
        seen, q = set(), deque([self.sid])
        while q and len(seen) < 20000:
            for e in self.lk.out.get(q.popleft(), ()):
                if e.kind in CALLS and e.dst not in seen and e.dst != self.sid and e.dst in self.lk.symbols:
                    seen.add(e.dst)
                    q.append(e.dst)
        return seen

    def card(self, sid, edge=None) -> dict:
        s = self.lk.symbols[sid]
        name = s.path.rsplit("/", 1)[-1] if s.kind == "module" else s.qual or s.name
        out = {"sid": sid if s.kind != "module" else "", "name": name, "kind": s.kind, "path": s.path, "span": s.span, "say": short_say(s) if s.kind != "module" else ""}
        if edge is not None:
            out["use"] = {"path": s.path, "span": edge.span}
        return out

    # ------------------------------------------------------------- calls, found in the code

    def call_sites(self, limit=8) -> list:
        """[(caller sid, caller detail, the ir.Call, the statement it is in)] for calls to this function."""
        out, done = [], set()
        for e in sorted(self.lk.inc.get(self.sid, ()), key=lambda e: (is_test(self.lk.symbols[e.src].path) if e.src in self.lk.symbols else True, e.kind not in CALLS)):
            if e.kind not in CALLS or e.src not in self.lk.symbols or (e.src, e.span) in done:
                continue
            done.add((e.src, e.span))
            src = self.lk.symbols[e.src]
            d = self.p.detail(src.path)
            body = d.file.body if e.src.endswith("::") else getattr(d.functions.get(e.src), "body", None)
            if not body:
                continue
            hit = self.find_call(body, e.span)
            if hit:
                out.append((e.src, d, *hit))
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def find_call(body, span):
        """The call whose name sits at `span`, the statement around it, and the if / loop / with blocks around that (outermost first)."""
        def at(n):
            f = n.fn
            sp = f.name_span if isinstance(f, ir.Attr) else f.span
            return sp[0] == span[0] and sp[1] == span[1]

        def look(stmts, parents):
            for s in stmts:
                if isinstance(s, (ir.Function, ir.Class)):
                    continue
                compound = isinstance(s, (ir.If, ir.Loop, ir.With, ir.Switch, ir.Try, ir.Block))
                for n in own_parts(s) if compound else ir.walk(s, into_functions=False):
                    if isinstance(n, ir.Call) and at(n):
                        return n, s, parents
                inner = [getattr(s, k, None) for k in ("body", "orelse", "final")] + [h.body for h in getattr(s, "handlers", None) or ()] + \
                    [c.body for c in getattr(s, "cases", None) or ()]
                for v in inner:
                    if isinstance(v, list):
                        r = look(v, parents + [s])
                        if r:
                            return r
            return None
        hit = look(body, [])
        if hit:
            return hit
        for s in body:                                     # inside a function handed to a call: items.map(x => f(x))
            for n in ir.walk(s, into_functions=True):
                if isinstance(n, ir.Call) and at(n):
                    return n, s, []
        return None

    # --------------------------------------------------------------------- inputs

    def params(self):
        """[(name, type, ir.Param or None)] without self / this / the receiver."""
        ps = [p for p in self.fn.params] if isinstance(self.fn, ir.Function) else []
        out = []
        for i, p in enumerate(self.sym.params):
            name = p[0]
            if name in SELF or len(p) > 3 and p[3] == "self":
                continue
            node = next((q for q in ps if getattr(q.target, "id", None) == name), None)
            out.append((name, p[1] if len(p) > 1 else "", node, p[3] if len(p) > 3 else ""))
        return out

    def argument(self, call, i, name, kind):
        """The expression a caller passes for input number i (or by name)."""
        for k, v in call.kwargs:
            if k == name:
                return v
        if kind in ("kwonly", "starstar", "star"):
            return None
        args = [a for a in call.args]
        if any(isinstance(a, ir.Spread) for a in args[:i + 1]):
            return None
        return args[i] if i < len(args) else None

    def origin(self, e, caller_d, caller_sid, before_line) -> str:
        """Where a caller's value came from, in a few words: a fixed value, the caller's own input, what was last put in that name
        (looking out into the function around the caller too, for a helper that uses its parent's names)."""
        if isinstance(e, ir.Const):
            return "a fixed value"
        root = e if isinstance(e, ir.Name) else ir.root_name(e) if isinstance(e, (ir.Attr, ir.Index)) else None
        if root is None or root.id in ("self", "this"):
            return "this object's own data" if root is not None else ""
        part = "" if root is e else f"part of {code(root.id)}, "
        sid, line, x = caller_sid, before_line, Explainer(self.p, caller_d)
        while sid:
            s = self.lk.symbols.get(sid)
            if s is None:
                break
            if any(p[0] == root.id for p in s.params):
                return part + f"an input of {code(s.name)}, so it comes from whoever calls {code(s.name)}"
            fn = caller_d.functions.get(sid)
            body = fn.body if fn is not None and hasattr(fn, "body") else caller_d.file.body
            found = self.set_where(root.id, body, line, x)
            if found:
                return part + found + ("" if sid == caller_sid else f" (in {code(s.name)}, around this helper)")
            sid, line = s.parent, 10 ** 9
        return ""

    def set_where(self, name, body, before, x) -> str:
        best = None
        for n in (k for s in body for k in ir.walk(s, into_functions=False)):
            if n.span[0] > before:
                continue
            if isinstance(n, ir.Assign) and n.value is not None and any(t.id == name for g in n.targets for t in ir.target_names(g)):
                best = n if best is None or n.span[0] >= best.span[0] else best
            elif isinstance(n, ir.Loop) and n.target is not None and any(t.id == name for t in ir.target_names(n.target)) and n.span[2] >= before:
                best = n if best is None or n.span[0] >= best.span[0] else best
            elif isinstance(n, ir.Comp) and n.span[2] >= before:
                for tg, it, _ in n.gens:
                    if any(t.id == name for t in ir.target_names(tg)):
                        return f"each one of {x.phrase(it, 1)}, in turn"
        if best is None:
            return ""
        if isinstance(best, ir.Loop):
            return f"one item at a time from {x.phrase(best.iter, 1)}" if best.iter is not None else "the loop's counter"
        return f"set from {x.phrase(best.value, 1)}"

    def origin_old(self, e, caller_d, caller_sid, before_line) -> str:
        """Where a caller's value came from, in a few words: a fixed value, its own input, the last thing put in that name."""
        if isinstance(e, ir.Const):
            return "a fixed value"
        if not isinstance(e, ir.Name):
            return ""
        caller = self.lk.symbols.get(caller_sid)
        if caller is not None and any(p[0] == e.id for p in caller.params):
            return f"an input of {code(caller.name)} itself, so it comes from further up"
        fn = caller_d.functions.get(caller_sid)
        body = fn.body if fn is not None and hasattr(fn, "body") else caller_d.file.body
        x = Explainer(self.p, caller_d)
        best = None
        for n in ir.walk(ir.Block(NOSPAN, body), into_functions=False):
            if n.span[0] > before_line:
                continue
            if isinstance(n, ir.Assign) and n.value is not None and any(t.id == e.id for g in n.targets for t in ir.target_names(g)):
                best = ("set", n) if best is None or n.span[0] >= best[1].span[0] else best
            elif isinstance(n, ir.Loop) and n.target is not None and any(t.id == e.id for t in ir.target_names(n.target)) and n.span[2] >= before_line:
                best = ("loop", n) if best is None or n.span[0] >= best[1].span[0] else best
        if best is None:
            return ""
        how, n = best
        if how == "loop":
            return f"one item at a time from {x.phrase(n.iter, 1)}" if n.iter is not None else "the loop's counter"
        return f"set from {x.phrase(n.value, 1)}"

    def uses_of(self, name) -> list:
        """What the function does with one of its inputs: each kind of use once, with where."""
        body = self.fn.body if isinstance(self.fn, ir.Function) else []
        out, seen, parts = [], set(), []

        def put(kind, text, span):
            if kind not in seen:
                seen.add(kind)
                out.append({"kind": kind, "text": text, "span": span})

        def mentions(e):
            return e is not None and any(isinstance(n, ir.Name) and n.id == name for n in ir.walk(e, into_functions=False))
        for n in walk_all(body):
            if isinstance(n, (ir.If,)) and mentions(n.test) or isinstance(n, ir.Loop) and mentions(n.test) or isinstance(n, ir.Ternary) and mentions(n.test) \
                    or isinstance(n, ir.Switch) and mentions(n.subject):
                put("decides", "decides which way it goes", n.span if not isinstance(n, ir.If) else (n.span[0], n.span[1], n.span[0], 999))
            elif isinstance(n, ir.Loop) and n.kind == "each" and mentions(n.iter):
                put("loops", "it goes through it item by item", (n.span[0], n.span[1], n.span[0], 999))
            elif isinstance(n, ir.Return) and mentions(n.x):
                put("answer", "it goes into the answer", n.span)
            elif isinstance(n, ir.Assign) and mentions(n.value) and any(isinstance(t, ir.Attr) and isinstance(t.obj, ir.Name) and t.obj.id in SELF for t in n.targets):
                t = next(t for t in n.targets if isinstance(t, ir.Attr))
                put("kept:" + t.name, f"it is kept as this object's {code(t.name)}, for other methods to use", n.span)
            elif isinstance(n, ir.Call):
                if any(mentions(a) for a in [*n.args, *(v for _, v in n.kwargs)]) and not (isinstance(n.fn, ir.Attr) and isinstance(n.fn.obj, ir.Name) and n.fn.obj.id == name):
                    t = self.x.callee(n.fn) if isinstance(n.fn, (ir.Name, ir.Attr)) else None
                    who = t.name if t is not None and t.kind != "variable" else ir.dotted(n.fn).split(".")[-1] or "another function"
                    put("handed:" + who, f"it is handed on to {code(who)}", n.span)
            if isinstance(n, ir.Attr) and isinstance(n.obj, ir.Name) and n.obj.id == name and n.name not in parts:
                parts.append(n.name)
            elif isinstance(n, ir.Index) and isinstance(n.obj, ir.Name) and n.obj.id == name and isinstance(n.index, ir.Const) and isinstance(n.index.value, str) and n.index.value not in parts:
                parts.append(n.index.value)
        if parts:
            out.append({"kind": "shape", "text": f"so it must have {join_and([code(x) for x in parts[:6]])}" + (f" and {len(parts) - 6} more" if len(parts) > 6 else ""), "span": None})
        if not out and not any(isinstance(n, ir.Name) and n.id == name for n in walk_all(body)):
            out.append({"kind": "unused", "text": "it is not used here: maybe it is kept so every function of this kind takes the same inputs", "span": None})
        return out[:7]

    def inputs(self, sites) -> list:
        out = []
        for i, (name, type_, node, kind) in enumerate(self.params()):
            came = []
            for caller_sid, d, call, st, _ in sites:
                a = self.argument(call, i, name, kind)
                if a is None:
                    continue
                x = Explainer(self.p, d)
                came.append({"caller": self.lk.symbols[caller_sid].name if not caller_sid.endswith("::") else d.path.rsplit("/", 1)[-1], "path": d.path, "span": a.span,
                             "text": x.src(a.span, 70), "origin": self.origin(a, d, caller_sid, call.span[0])})
            default = self.x.src(node.default.span, 40) if node is not None and node.default is not None else ""
            out.append({"name": name, "type": type_, "default": default, "used": self.uses_of(name), "from": came[:5]})
        return out

    # --------------------------------------------------------------------- output

    def used(self, sites) -> list:
        """Why the function is needed: at every place that calls it, what that caller is doing with it, in words, with the caller's own comments."""
        out = []
        for caller_sid, d, call, st, parents in sites:
            x = Explainer(self.p, d)
            csym = self.lk.symbols[caller_sid]
            cfn = d.functions.get(caller_sid)
            g = Gist(self.p, d, csym, cfn, x) if isinstance(cfn, ir.Function) else None

            def summ(body, n=3):
                return g.summary(body, n) if g is not None else (x.statement(body[0])[:1].lower() + x.statement(body[0])[1:] if body else "nothing")
            text = self.use_text(x, summ, call, st, d, caller_sid)
            g_if = self.guard_of(parents, st)
            if g_if is not None:
                text = f"If {x.condition(g_if.test)}, {text[:1].lower() + text[1:]}"
            loop = next((q for q in reversed(parents) if isinstance(q, ir.Loop)), None)
            if loop is not None and loop is not st:
                head = x.statement(loop).rstrip("?")
                path = parents + [st]
                child = path[next(i for i, q in enumerate(path) if q is loop) + 1]
                at = next((i for i, q in enumerate(loop.body) if q is child), 0)
                if at:
                    head += f"; each time it first {summ(loop.body[:at], 2)}"
                text = f"Again and again ({head[:1].lower() + head[1:]}): {text[:1].lower() + text[1:]}"
            nv = notes_of(self.p, d).view()
            said = nv.peek(st.span[0], st.span[0] if isinstance(st, (ir.If, ir.Loop, ir.With, ir.Try, ir.Switch)) else st.span[2])
            for q in reversed(parents):
                said += nv.peek(q.span[0], q.span[0])
            if caller_sid.endswith("::"):
                who = d.path.rsplit("/", 1)[-1]
                where = f"the top level of {code(who)}, which runs when the file is loaded"
            else:
                who = csym.name
                parent = self.lk.symbols.get(csym.parent) if csym.parent else None
                where = f"{code(who)}, a helper inside {code(parent.name)}" if parent is not None and parent.kind in ("function", "method", "component", "hook") else code(csym.qual or who)
            out.append({"caller": who, "sid": caller_sid if not caller_sid.endswith("::") else "", "where": where, "path": d.path, "span": call.span,
                        "text": text, "notes": said[:3], "say": short_say(csym) if not caller_sid.endswith("::") else ""})
        return out

    def use_text(self, x, summ, call, st, d, caller_sid) -> str:
        def has(e):
            return e is not None and any(n is call for n in ir.walk(e, into_functions=True))
        if isinstance(st, ir.If) and has(st.test):
            t = f"If {x.condition(st.test)}, it {summ(st.body)}"
            if st.orelse:
                t += f"; otherwise it {summ(st.orelse, 2)}"
            return t
        if isinstance(st, ir.Loop) and has(st.test):
            return f"It keeps going while {x.condition(st.test)}: each time it {summ(st.body)}"
        if isinstance(st, ir.Loop) and has(st.iter):
            return f"It goes through {x.phrase(st.iter)}, and each time it {summ(st.body)}"
        if isinstance(st, ir.Switch) and has(st.subject):
            return f"It picks one of {len(st.cases)} ways to go by {x.phrase(st.subject)}"
        if isinstance(st, ir.Return):
            v = st.x.x if isinstance(st.x, ir.Await) else st.x
            return f"It stops and gives back {x.phrase(call)}" if v is call else f"It gives back {x.phrase(st.x)}"
        if isinstance(st, ir.Assign) and st.value is not None and has(st.value):
            names = [t.id for g in st.targets for t in ir.target_names(g)]
            return x.statement(st) + self.then(d, caller_sid, names, st.span[2])
        return x.statement(st)

    @staticmethod
    def guard_of(parents, st):
        """The if-block a call sits in (not its test), if any: the call only happens when that holds."""
        path = parents + [st]
        for i in range(len(path) - 2, -1, -1):
            q = path[i]
            if isinstance(q, ir.If) and any(c is path[i + 1] for c in q.body):
                return q
            if isinstance(q, (ir.Loop, ir.Function)):
                return None
        return None

    def then(self, d, caller_sid, names, after) -> str:
        """What the caller does next with the value it kept."""
        fn = d.functions.get(caller_sid)
        body = fn.body if fn is not None and hasattr(fn, "body") else d.file.body
        x = Explainer(self.p, d)
        for n in (k for s in body for k in ir.walk(s, into_functions=False)):
            if n.span[0] <= after:
                continue
            m = lambda e: e is not None and any(isinstance(k, ir.Name) and k.id in names for k in ir.walk(e, into_functions=False))
            if isinstance(n, ir.Return) and m(n.x):
                return ", then given back"
            if isinstance(n, ir.If) and m(n.test):
                return f", then checked: {x.condition(n.test)}"
            if isinstance(n, ir.Loop) and n.kind == "each" and m(n.iter):
                return ", then gone through item by item"
            if isinstance(n, ir.Call) and any(m(a) for a in n.args):
                t = x.callee(n.fn) if isinstance(n.fn, (ir.Name, ir.Attr)) else None
                if t is not None and (t.name in ("__init__", "constructor") or t.role == "constructor" or t.kind == "class"):
                    return f", then used to make a new {code(t.qual.split('.')[-2] if t.kind != 'class' and '.' in t.qual else t.name)}"
                return f", then handed to {code(t.name if t is not None and t.kind != 'variable' else ir.dotted(n.fn).split('.')[-1] or 'a function')}"
        return ""

    # ---------------------------------------------------------------- shared data

    def shared(self) -> list:
        """Fields of the object (or variables of the module) this function sets or reads, and who else does."""
        out = []
        me = fields_used(self.fn)
        if self.sym.cls and self.sym.cls in self.lk.classes and me:
            info = self.lk.classes[self.sym.cls]
            others = {}
            for name, msid in info.members.items():
                if not msid or msid == self.sid or msid not in self.lk.symbols:
                    continue
                _, mfn = self.p.function(msid)
                for f, how in fields_used(mfn).items():
                    others.setdefault(f, []).append((self.lk.symbols[msid], how))
            for f, how in me.items():
                ws = [s for s, h in others.get(f, ()) if h in ("sets", "both")]
                rs = [s for s, h in others.get(f, ()) if h in ("reads", "both")]
                if not ws and not rs:
                    continue
                out.append({"what": f"this object's {code(f)}", "name": f, "here": {"sets": "sets it", "reads": "reads it", "both": "reads and sets it"}[how],
                            "writers": [self.card(s.id) for s in ws[:8]], "readers": [self.card(s.id) for s in rs[:8]], "more": max(0, len(ws) - 8) + max(0, len(rs) - 8)})
        # a module's own variables, used by several functions of the file
        f = self.p.facts.get(self.sym.path)
        if f is not None and isinstance(self.fn, ir.Function):
            tops = {s.name for s in f.symbols if s.kind == "variable" and not s.parent}
            mine = names_used(self.fn, tops)
            if mine:
                others = {}
                for s in f.symbols:
                    if s.id == self.sid or s.kind not in ("function", "method", "component", "hook"):
                        continue
                    g = self.d.functions.get(s.id)
                    for n, how in names_used(g, tops).items():
                        others.setdefault(n, []).append((s, how))
                for n, how in mine.items():
                    ws = [s for s, h in others.get(n, ()) if h in ("sets", "both")]
                    rs = [s for s, h in others.get(n, ()) if h in ("reads", "both")]
                    if ws or rs and how != "reads":
                        out.append({"what": f"the file's variable {code(n)}", "name": n, "here": {"sets": "sets it", "reads": "reads it", "both": "reads and sets it"}[how],
                                    "writers": [self.card(s.id) for s in ws[:8]], "readers": [self.card(s.id) for s in rs[:8]], "more": max(0, len(ws) - 8) + max(0, len(rs) - 8)})
        return out[:10]

    # ------------------------------------------------------------------- the whole

    def to_json(self) -> dict:
        if not isinstance(self.fn, ir.Function):
            return {}
        road = self.road()
        above, below = self.everyone_above(), self.everything_below()
        starts = self.starts()
        reached_from = [{"name": self.card(s)["name"], "sid": s if not s.endswith("::") else "", "path": self.lk.symbols[s].path, "why": starts[s]} for s in above if s in starts][:8]
        tests = sorted({self.lk.symbols[e.src].name for e in self.lk.inc.get(self.sid, ()) if e.src in self.lk.symbols and is_test(self.lk.symbols[e.src].path)})
        sites = self.call_sites()
        out = {
            "road": [self.card(s, e) for s, e in road],
            "start": starts.get(road[0][0], "") if road else "",
            "above": len(above), "below": len(below), "starts": reached_from, "tests": tests[:8],
            "inputs": self.inputs(sites),
            "used": self.used(sites),
            "shared": self.shared(),
        }
        out["kept"] = self.kept()
        out["why"] = self.significance(out)
        return out

    def kept(self) -> dict:
        """A function made inside another one and not called there, but put away to be run later: `out._backward = _backward`.
        -> where it is kept, and which functions run it later."""
        parent = self.lk.symbols.get(self.sym.parent) if self.sym.parent else None
        if parent is None:
            return {}
        pd, pfn = self.p.function(parent.id)
        if not isinstance(pfn, ir.Function):
            return {}
        x = Explainer(self.p, pd)
        for n in (k for st in pfn.body for k in ir.walk(st, into_functions=False)):
            if isinstance(n, ir.Assign) and isinstance(n.value, ir.Name) and n.value.id == self.sym.name:
                t = n.targets[0]
                out = {"as": x.phrase(t), "span": n.span, "path": pd.path, "runs": []}
                field = t.name if isinstance(t, ir.Attr) else None
                if field:                                  # who calls something.field() in this class or file
                    for s in self.p.facts[self.sym.path].symbols:
                        if s.kind not in ("function", "method") or s.id == self.sid:
                            continue
                        f = pd.functions.get(s.id)
                        if isinstance(f, ir.Function) and any(isinstance(k, ir.Call) and isinstance(k.fn, ir.Attr) and k.fn.name == field for st in f.body for k in ir.walk(st, into_functions=False)):
                            out["runs"].append(self.card(s.id))
                return out
        return {}

    def significance(self, c) -> str:
        """Why this function matters, in a sentence or two, from the counts above."""
        n, b = c["above"], c["below"]
        road = c["road"]
        cls = self.sym.qual.split(".")[-2] if "." in self.sym.qual else ""
        if c.get("kept"):
            k = c["kept"]
            runs = join_and([code(r["name"]) for r in k["runs"][:3]])
            return f"It is not run where it is made: it is kept as {k['as']}" + (f", and {runs} runs it later" if runs else ", to be run later") + \
                ". That is why nothing calls it by name."
        if self.sym.name in DUNDER and cls and len(road) == 1:
            return f"No line calls it by name: Python runs it by itself whenever code writes {DUNDER[self.sym.name]}, with `a` a {code(cls)}."
        if len(road) == 1 and c["start"]:
            lead = f"This is where things start: it {c['start']}."
        elif len(road) == 1:
            lead = "Nothing else in this repository calls it. It may be started by a framework, by a test or by a person, or it may be left over."
        else:
            lead = f"The program gets here in {len(road) - 1} step{'s' if len(road) > 2 else ''}, starting from {code(road[0]['name'])}."
        if n >= 25:
            weight = f" It sits under {n} other functions: a change here is felt widely, so read it carefully."
        elif n >= 6:
            weight = f" {n} other functions lead here, so several parts of the program rely on it."
        elif n:
            weight = f" Only {n} other function{'s lead' if n > 1 else ' leads'} here."
        else:
            weight = ""
        if b >= 15:
            weight += f" It sets {b} other functions to work, so it is more of a conductor than a worker."
        elif b == 0 and n:
            weight += " It calls none of this repository's other functions: a leaf, the place where actual work gets done."
        return lead + weight


# ------------------------------------------------------------------------- helpers

NOSPAN = (0, 0, 0, 0)


def statements(s):
    """A statement and every statement nested in it."""
    yield s
    for k in ("body", "orelse", "final"):
        for x in getattr(s, k, ()) or ():
            if isinstance(x, ir.Node) and not isinstance(x, ir.Function):
                yield from statements(x)
    for h in getattr(s, "handlers", ()) or ():
        for x in h.body:
            yield from statements(x)
    for c in getattr(s, "cases", ()) or ():
        for x in c.body:
            yield from statements(x)


def own_parts(s):
    """The expressions that belong to a compound statement itself (its test, what it loops over), not its body."""
    for e in (getattr(s, "test", None), getattr(s, "iter", None), getattr(s, "subject", None)):
        if e is not None:
            yield from ir.walk(e, into_functions=False)
    for e, t in getattr(s, "items", ()) or ():
        yield from ir.walk(e, into_functions=False)


def walk_all(body):
    for s in body:
        yield from ir.walk(s, into_functions=True)


def fields_used(fn) -> dict:
    """field -> sets / reads / both, for self.x and this.x in a function."""
    out = {}
    if not isinstance(fn, ir.Function):
        return out
    sets = set()
    for n in ir.walk(fn, into_functions=True):
        if isinstance(n, ir.Assign):
            for t in n.targets:
                b = t.obj if isinstance(t, ir.Index) else t
                if isinstance(b, ir.Attr) and isinstance(b.obj, ir.Name) and b.obj.id in SELF:
                    sets.add(id(b))
                    out[b.name] = "both" if out.get(b.name) in ("reads", "both") else "sets"
        elif isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and isinstance(n.fn.obj, ir.Attr) and isinstance(n.fn.obj.obj, ir.Name) and n.fn.obj.obj.id in SELF \
                and n.fn.name in ("append", "push", "add", "update", "extend", "setdefault", "pop", "clear", "remove", "insert", "set", "delete", "discard"):
            f = n.fn.obj.name
            sets.add(id(n.fn.obj))
            out[f] = "both" if out.get(f) in ("reads", "both") else "sets"
    calls = {id(n.fn) for n in ir.walk(fn, into_functions=True) if isinstance(n, ir.Call)}
    for n in ir.walk(fn, into_functions=True):
        if isinstance(n, ir.Attr) and isinstance(n.obj, ir.Name) and n.obj.id in SELF and id(n) not in sets and id(n) not in calls:
            out[n.name] = "both" if out.get(n.name) in ("sets", "both") else "reads"
    return out


def names_used(fn, names) -> dict:
    """For module-level variables: which of them a function sets or reads."""
    out = {}
    if not isinstance(fn, ir.Function) or not names:
        return out
    local = {p.target.id for p in fn.params if isinstance(p.target, ir.Name)}
    for n in ir.walk(fn, into_functions=True):
        if isinstance(n, ir.Assign) and n.decl:
            local.update(t.id for g in n.targets for t in ir.target_names(g))
    for n in ir.walk(fn, into_functions=True):
        if isinstance(n, (ir.Assign, ir.AssignExpr)):
            for t in (n.targets if isinstance(n, ir.Assign) else [n.target]):
                if isinstance(t, ir.Name) and t.id in names and t.id not in local and not (isinstance(n, ir.Assign) and n.decl):
                    out[t.id] = "both" if out.get(t.id) in ("reads", "both") else "sets"
        elif isinstance(n, ir.Name) and n.id in names and n.id not in local and n.id not in out:
            out[n.id] = "reads"
    return out


def context(project, sid) -> dict:
    s = project.symbol(sid)
    if s is None or s.kind not in ("function", "method", "component", "hook"):
        return {}
    return Context(project, sid).to_json()
