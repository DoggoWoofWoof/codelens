"""IR -> flowchart. Plain steps in a row share one box; every line in a box still knows its own span."""
from __future__ import annotations

from .. import ir
from .explain import Explainer

MAX_LINES = 5


class Chart:
    def __init__(self, project, sid):
        self.p = project
        self.sym = project.symbol(sid)
        self.d = project.detail(self.sym.path)
        self.x = Explainer(project, self.d)
        self.links = self.x.links
        self.nodes, self.edges = [], []
        self.loops: list = []                        # [(label, node to continue at or None, does `break` leave it, [exits by break])]
        fn = self.d.functions.get(sid)
        body = self.d.file.body if sid.endswith("::") else fn.body if fn is not None else []
        if sid.endswith("::"):
            body = [s for s in body if not isinstance(s, (ir.Import, ir.Function, ir.Class, ir.Export))]
        elif isinstance(fn, ir.Class):
            body = [s for s in body if not isinstance(s, ir.Function)]
        start = self.node("start", self.sym.name_span, [], title=self.sym.name if not sid.endswith("::") else "run this file")
        ends = self.block(body, [(start, "")])
        if ends:
            self.join(ends, self.node("end", (self.sym.span[2], 0, self.sym.span[2], 999), [], title="done"))

    # ---------------------------------------------------------------- building

    def node(self, kind, span, lines, title=""):
        self.nodes.append({"id": len(self.nodes), "kind": kind, "span": span, "lines": lines, "title": title})
        return len(self.nodes) - 1

    def join(self, ends, n):
        for a, label in ends:
            if not any(e["from"] == a and e["to"] == n and e["label"] == label for e in self.edges):
                self.edges.append({"from": a, "to": n, "label": label})

    def line(self, s, span=None, text=None):
        span = span or s.span
        one = self.x.src(span, 110)
        calls = []
        for n in ir.walk(s, into_functions=False) if not isinstance(s, (ir.If, ir.Loop, ir.With, ir.Switch, ir.Try)) else ():
            if isinstance(n, (ir.Call, ir.JSX)):
                t = self.x.target(n.fn if isinstance(n, ir.Call) else n.tag_expr) if not isinstance(n, ir.JSX) or n.tag_expr is not None else None
                if t is not None and t.kind != "variable" and t.id not in [c["sid"] for c in calls]:
                    calls.append({"sid": t.id, "name": t.name})
        return {"span": span, "code": one, "text": text or self.x.statement(s), "calls": calls[:4]}

    def calls_in(self, e):
        out = []
        for n in ir.walk(e, into_functions=False):
            if isinstance(n, ir.Call) and isinstance(n.fn, (ir.Name, ir.Attr)):
                t = self.x.target(n.fn)
                if t is not None and t.kind != "variable":
                    out.append({"sid": t.id, "name": t.name})
        return out[:4]

    def head(self, s, e, kind, text):
        """The box of an if / loop / switch: just its first line, not the whole body."""
        span = (s.span[0], s.span[1], *(e.span[2:] if e is not None and e.span[0] else (s.span[0], 999)))
        one = self.x.src(e.span if kind == "decision" and e is not None else span, 110)
        return self.node(kind, span, [{"span": span, "code": one, "text": text, "calls": self.calls_in(e) if e is not None else []}])

    def block(self, stmts, ends):
        box = None                                   # the box that still accepts plain steps
        for s in stmts:
            if not ends:
                break                                # unreachable code
            t = type(s)
            if t in (ir.Jump, ir.Scope) and s.kind not in ("break", "continue", "goto") or t is ir.Assign and s.decl == "result":
                continue
            if t is ir.ExprStmt and isinstance(s.x, ir.Const):
                continue
            if t is ir.If:
                ends, box = self.branch(s, ends), None
            elif t is ir.Loop:
                ends, box = self.loop(s, ends), None
            elif t is ir.Switch:
                ends, box = self.switch(s, ends), None
            elif t is ir.Try:
                ends, box = self.attempt(s, ends), None
            elif t is ir.With:
                n = self.head(s, s.items[-1][1] or s.items[-1][0], "step", self.x.statement(s))
                self.join(ends, n)
                ends, box = self.block(s.body, [(n, "")]), None
            elif t is ir.Block:
                ends, box = self.block(s.body, ends), None
            elif t in (ir.Return, ir.Raise):
                n = self.node("return" if t is ir.Return else "raise", s.span, [self.line(s)])
                self.join(ends, n)
                ends = []
            elif t is ir.Jump:
                if s.kind == "goto":
                    n = self.node("step", s.span, [self.line(s)])
                    self.join(ends, n)
                    ends, box = [(n, "")], None
                elif self.loops:
                    again = s.kind == "continue"
                    to = next((x for x in reversed(self.loops) if (x[0] == s.label if s.label else x[1] is not None if again else x[2])), None)
                    if to is not None and again and to[1] is not None:
                        self.join([(a, lb or "skip") for a, lb in ends], to[1])
                    elif to is not None:
                        to[3].extend((a, lb or "break") for a, lb in ends)
                    ends = []
            else:
                if t is ir.Function:
                    span = (*s.span[:2], s.span[0], 999)
                    ln = {"span": s.span, "code": self.x.src(span, 90), "text": self.x.statement(s), "calls": [{"sid": s.sid, "name": s.name}] if s.sid else []}
                else:
                    ln = self.line(s)
                multi = s.span[2] - s.span[0] > 6
                if box is None or len(self.nodes[box]["lines"]) >= MAX_LINES or multi:
                    box = self.node("step", s.span, [ln])
                    self.join(ends, box)
                    ends = [(box, "")]
                    if multi:
                        box = None
                else:
                    b = self.nodes[box]
                    b["lines"].append(ln)
                    b["span"] = (*b["span"][:2], *s.span[2:])
        return ends

    def branch(self, s, ends):
        n = self.head(s, s.test, "decision", self.x.statement(s))
        self.join(ends, n)
        yes = self.block(s.body, [(n, "yes")])
        no = self.block(s.orelse, [(n, "no")]) if s.orelse else [(n, "no")]
        return yes + no

    def loop(self, s, ends):
        if s.init:
            ends = self.block(s.init, ends)
        at = s.iter if s.kind == "each" else s.test
        n = self.head(s, at, "loop", self.x.statement(s))
        self.join(ends, n)
        self.loops.append((s.label, n, True, []))
        body = self.block([*s.body, *s.update], [(n, "each" if s.kind == "each" else "yes")])
        self.join([(a, lb or "again") for a, lb in body], n)
        *_, broke = self.loops.pop()
        forever = s.kind != "each" and (s.test is None or isinstance(s.test, ir.Const) and s.test.value)
        done = [] if forever else [(n, "done")]
        if s.orelse:
            done = self.block(s.orelse, done)
        return done + broke

    def switch(self, s, ends):
        n = self.head(s, s.subject, "decision", self.x.statement(s))
        self.join(ends, n)
        self.loops.append((s.label, None, s.falls, []))
        out, fall, default = [], [], False
        for c in s.cases:
            label = " or ".join(self.x.src(t.span, 24) for t in c.tests[:3]) if c.tests else "otherwise"
            default = default or not c.tests
            fall = self.block(c.body, [(n, label), *fall])
            if not s.falls or (c.body and not c.tests):
                out, fall = out + fall, []
        *_, broke = self.loops.pop()
        return out + fall + broke + ([] if default or s.subject is None else [(n, "none of these")])

    def attempt(self, s, ends):
        n = self.node("try", (*s.span[:2], s.span[0], 999), [{"span": (*s.span[:2], s.span[0], 999), "code": "try", "text": "Try this, and be ready for it to fail", "calls": []}])
        self.join(ends, n)
        out = self.block(s.body, [(n, "")])
        if s.orelse:
            out = self.block(s.orelse, out)
        for h in s.handlers:
            kind = self.x.src(h.type.span, 30) if h.type is not None else "any error"
            out = out + self.block(h.body, [(n, f"if it fails: {kind}" if kind != "any error" else "if it fails")])
        if s.final:
            out = self.block(s.final, out or [(n, "always")])
        return out

    def to_json(self):
        return {"nodes": self.nodes, "edges": self.edges}
