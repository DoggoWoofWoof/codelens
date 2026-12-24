"""A tiny interpreter for the IR that works with *partly known* values.

Nothing from the repository is ever executed by Python or Node. CodeLens walks the IR itself, with known
values where the code states them (`hidden = 64`, `["Home", "About"]`) and labelled unknowns (`Sym`) where
it cannot know (a server answer, a file). Lenses subclass `Interp` and give meaning to outside names:
lenses/models.py knows what `nn.Conv2d` does to a shape, lenses/screens.py knows what `useState` is.
"""
from __future__ import annotations

import datetime
import math
import re
import sys

from . import ir

sys.setrecursionlimit(max(sys.getrecursionlimit(), 12_000))      # interpreting nested calls nests Python calls


class Sym:
    """A value we only know by name. Attributes and calls on it give new, longer names."""
    __slots__ = ("label", "tag", "data")

    def __init__(self, label, tag="", data=None):
        self.label, self.tag, self.data = label, tag, data

    def __repr__(self):
        return f"<{self.label}>"


class Ext:
    """Something from outside the repository, by canonical name: torch.nn.Linear, react.useState"""
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"Ext({self.name})"


class Fn:
    __slots__ = ("node", "env", "path", "this", "sid", "cls", "bound")

    def __init__(self, node, env, path, this=None, sid="", cls=""):
        self.node, self.env, self.path, self.this, self.sid, self.cls = node, env, path, this, sid, cls
        self.bound = None


class Cls:
    __slots__ = ("sid",)

    def __init__(self, sid):
        self.sid = sid


class Obj:
    __slots__ = ("cls", "fields", "tag")

    def __init__(self, cls, fields=None, tag=None):
        self.cls, self.fields, self.tag = cls, fields if fields is not None else {}, tag


class Module:
    __slots__ = ("path",)

    def __init__(self, path):
        self.path = path


class Native:
    """A function implemented by a lens."""
    __slots__ = ("fn", "name")

    def __init__(self, fn, name=""):
        self.fn, self.name = fn, name


class Env:
    __slots__ = ("vars", "up", "path")

    def __init__(self, up, path, vars=None):
        self.up, self.path, self.vars = up, path, vars if vars is not None else {}

    def find(self, name):
        e = self
        while e is not None:
            if name in e.vars:
                return e
            e = e.up
        return None


class ReturnX(Exception):
    def __init__(self, value):
        self.value = value


class BreakX(Exception):
    pass


class ContinueX(Exception):
    pass


class Thrown(Exception):
    """The interpreted code raised an error."""
    def __init__(self, value):
        self.value = value


class Budget(Exception):
    """Too many steps: give up instead of hanging."""

    def __init__(self, reason="steps"):
        super().__init__(reason)
        self.reason = reason


MISSING = object()
MAX_TEXT, MAX_LIST, MAX_BITS = 60_000, 20_000, 2048       # a repo is untrusted: no value may grow without end


def flat(xs, depth=1) -> list:
    """JavaScript's `xs.flat(depth)`: lists inside are opened `depth` levels deep (Infinity: all of them)."""
    out = []
    for x in xs:
        if isinstance(x, list) and depth >= 1 and len(out) < MAX_LIST:
            out += flat(x, depth - 1)
        else:
            out.append(x)
    return out


NUMBER_NAME = re.compile(r"(?i)(^|_)(count|total|size|length|width|height|age|price|amount|score|index|year|lines|files|bytes|when|time)$|[a-z](Count|Total|Size|Index)$")


def type_of(v: Sym):
    """`typeof x` for a value known only by name: what it most likely is, so `typeof row.name === "string"` keeps the name
    on the screen. A value that could be anything stays unknown."""
    t = {"count": "number", "bool": "boolean", "text": "string"}.get(v.tag)
    if t:
        return t
    if v.tag in ("item", "data", "resp", "props", "entries", "tensor"):
        return "object"
    leaf = v.label.rsplit(".", 1)[-1] if "." in v.label and not v.tag else ""
    if not leaf.isidentifier():
        return Sym(f"typeof {v.label}")
    if re.match(r"(is|has|can|should)[A-Z_]", leaf):
        return "boolean"
    if re.match(r"on[A-Z]", leaf):
        return "function"
    return "number" if NUMBER_NAME.search(leaf) else "string"


def too_big(op, a, b) -> bool:
    """Would this produce something huge? Checked *before* computing it."""
    if op == "+" and isinstance(a, (str, list, tuple)) and isinstance(b, (str, list, tuple)):
        return len(a) + len(b) > (MAX_TEXT if isinstance(a, str) else MAX_LIST)
    if op == "*":
        for x, n in ((a, b), (b, a)):
            if isinstance(x, (str, list, tuple)) and isinstance(n, int):
                return len(x) * n > (MAX_TEXT if isinstance(x, str) else MAX_LIST)
    if op == "%" and isinstance(a, str):
        return True
    if isinstance(a, int) and isinstance(b, int):
        if op == "**":
            return b > 0 and a.bit_length() * b > MAX_BITS
        if op == "<<":
            return b > 512 or a.bit_length() + b > MAX_BITS
        return a.bit_length() + b.bit_length() > MAX_BITS * 2
    return False


class Interp:
    MAX_STEPS = 400_000
    MAX_DEPTH = 60

    def __init__(self, project):
        self.p = project
        self.steps = 0
        self.depth = 0
        self.globals: dict = {}             # (path, name) -> value
        self.assumptions: dict = {}         # (path, line, col) -> {text, value}
        self.decided = 0                    # how many unknown conditions were decided so far (not `asked`: a lens has that)
        self.flips: dict = {}               # the same keys, as chosen by the user

    # ------------------------------------------------------------------- hooks

    def call_ext(self, name, args, kwargs, node, env):
        return Sym(f"{name.split('.')[-1]}()")

    def get_ext(self, name):
        return Ext(name)

    def jsx(self, node, env):
        return None

    def new_obj(self, cls, args, kwargs, node, env):
        return None                         # None = default behaviour

    def call_obj(self, obj, args, kwargs, node, env):
        return Sym("result")

    def attr_hook(self, o, name, node, env):
        return MISSING

    def index_hook(self, o, i, node, env):
        return MISSING

    def binary_hook(self, op, a, b, node, env):
        return MISSING

    # ----------------------------------------------------------------- unknowns

    BAD = re.compile(r"(err(or)?s?|fail(ed|ure)?|loading|pending|submitting|disabled|invalid|empty|closed|missing|denied|is_?null|busy|saving|fetching)(\(\))?$", re.I)

    ALLOW = re.compile(r"permission|roles?\b|scopes?\b|privilege|entitle|feature|allowed|authori[sz]|grants?\b|is_?admin", re.I)     # assume the person may see the page
    BOSS = re.compile(r"^['\"]?(super_?)?(admin|owner|administrator)", re.I)

    def truthy(self, v, node=None, env=None, js=True):
        if isinstance(v, Sym):
            return self.assume(node, env, v.label, not self.BAD.search(v.label) if v.tag != "bool" else v.data)
        if isinstance(v, (list, dict, tuple, set)) and js and env is not None and self.is_js(env.path):
            return True
        if isinstance(v, (int, float, str, bool, list, dict, tuple, set)) or v is None:
            return bool(v)
        return True

    def assume(self, node, env, label, guess):
        if node is None or env is None:
            return bool(guess)
        key = (env.path, node.span[0], node.span[1])
        self.decided += 1
        if key in self.flips:
            value = self.flips[key]
        else:
            value = bool(guess)
        self.assumptions.setdefault(key, {"label": label, "value": value, "span": node.span, "path": env.path})
        return value

    def is_js(self, path):
        f = self.p.facts.get(path)
        return f is not None and f.lang in ("javascript", "typescript", "html")

    @staticmethod
    def label(v) -> str:
        if isinstance(v, Sym):
            return v.label
        if isinstance(v, Ext):
            return v.name.split(".")[-1]
        if isinstance(v, (str, int, float, bool)) or v is None:
            return repr(v) if isinstance(v, str) else str(v)
        return type(v).__name__.lower()

    # -------------------------------------------------------------------- names

    def lookup(self, node, env):
        e = env.find(node.id)
        if e is not None:
            return e.vars[node.id]
        return self.global_name(env.path, node.id, node)

    def global_name(self, path, name, node=None):
        key = (path, name)
        if key in self.globals:
            return self.globals[key]
        self.globals[key] = Sym(name)       # in case it refers to itself
        v = self.load_global(path, name, node)
        self.globals[key] = v
        return v

    def load_global(self, path, name, node):
        f = self.p.facts.get(path)
        if f is None:
            return Sym(name)
        ref = f.top.get(name)
        if name in f.top:
            t = self.p.linker.resolve(ref, path) if ref else None
            here = ref is None or ref[0] == "sym" or t is None or t[0] in ("inst", "var") and ref[0] not in ("imp", "attr")
            if t is not None and t[0] in ("fn", "class", "module") and (ref[0] != "sym" or self.p.symbol(ref[1]).kind != "variable"):
                return self.target(t)
            if t is not None and t[0] == "ext" and ref[0] == "imp":
                return self.get_ext(t[1])
            if ref and ref[0] == "imp":
                asset = self.asset_import(path, ref)
                if asset is not None:
                    return asset
                d = self.follow_import(ref, path)
                if d is not None:
                    return self.global_name(*d)
                return Sym(name)
            if here:
                v = self.module_value(path, name)
                if v is not MISSING:
                    return v
            return self.target(t) if t else Sym(name)
        if node is not None:
            d = self.p.detail(path)
            b = d.names.at.get((node.span[0], node.span[1]))
            r = d.names.bindings[b].ref if b is not None else None
            t = self.p.linker.resolve(r, path) if r else None
            if t is not None:
                return self.target(t)
        return self.get_ext(name)

    def asset_import(self, path, ref):
        return None

    def follow_import(self, ref, path):
        from .passes.routes import follow_var
        return follow_var(self.p.linker, ref, path)

    def target(self, t):
        kind, ident = t[0], t[1]
        if kind == "fn":
            s = self.p.symbol(ident)
            d, node = self.p.function(ident)
            if node is None:
                return Sym(s.name)
            return Fn(node, Env(None, s.path), s.path, sid=ident, cls=s.cls)
        if kind == "class":
            return Cls(ident)
        if kind == "module":
            return Module(ident)
        if kind == "var":
            s = self.p.symbol(ident)
            return self.global_name(s.path, s.name)
        if kind == "ext":
            return self.get_ext(t[1])
        if kind == "inst":
            s = self.p.symbol(ident)
            if s is not None and s.kind == "variable":
                return self.global_name(s.path, s.name)
            return Sym(s.name if s else "object")
        return Sym(str(ident))

    def module_value(self, path, name):
        """Evaluate `name = ...` at the top of a file, without running the rest of that file."""
        d = self.p.detail(path)
        env = Env(None, path)
        for s in self.top_statements(d.file.body):
            if isinstance(s, ir.Assign) and s.value is not None and s.op == "=":
                for t in s.targets:
                    if any(n.id == name for n in ir.target_names(t)):
                        v = self.eval(s.value, env)
                        if isinstance(t, ir.Name):
                            return v
                        box = Env(None, path)
                        self.bind(t, v, box)
                        return box.vars.get(name, Sym(name))
        return MISSING

    def top_statements(self, body):
        for s in body:
            yield s
            if isinstance(s, (ir.If, ir.Try, ir.With)):
                yield from self.top_statements(s.body)

    # --------------------------------------------------------------- statements

    def tick(self):
        self.steps += 1
        if self.steps > self.MAX_STEPS:
            raise Budget("steps")

    def run(self, stmts, env):
        for s in stmts:
            if isinstance(s, ir.Function) and s.name not in ("=>", "lambda", "->"):
                env.vars[s.name] = Fn(s, env, env.path, sid=s.sid)
        for s in stmts:
            self.exec(s, env)

    def exec(self, s, env):
        self.tick()
        t = type(s)
        if t is ir.Assign:
            if s.value is None:
                for x in s.targets:
                    for n in ir.target_names(x):
                        env.vars.setdefault(n.id, None)
                return
            if s.op != "=":
                cur = self.eval(s.targets[0], env)
                if s.op in ("??=", "||=", "&&="):
                    keep = cur is not None if s.op == "??=" else self.truthy(cur, s, env) == (s.op == "||=")
                    v = cur if keep else self.eval(s.value, env)
                else:
                    v = self.binary(s.op[:-1], cur, self.eval(s.value, env), s, env)
                self.bind(s.targets[0], v, env, declare=False)
                return
            v = self.eval(s.value, env)
            for x in s.targets:
                self.bind(x, v, env, declare=bool(s.decl))
        elif t is ir.ExprStmt:
            self.eval(s.x, env)
        elif t is ir.If:
            c = self.cond(s.test, env, s)
            self.run(s.body if c else s.orelse, env)
        elif t is ir.Return:
            raise ReturnX(self.eval(s.x, env) if s.x is not None else None)
        elif t is ir.Raise:
            raise Thrown(self.eval(s.x, env) if s.x is not None else Sym("error"))
        elif t is ir.Loop:
            self.loop(s, env)
        elif t is ir.Jump:
            if s.kind == "break":
                raise BreakX()
            if s.kind == "continue":
                raise ContinueX()
        elif t is ir.Try:
            self.attempt(s, env)
        elif t is ir.With:
            for e, tg in s.items:
                v = self.eval(e, env)
                if tg is not None:
                    self.bind(tg, v, env)
            self.run(s.body, env)
        elif t is ir.Switch:
            self.switch(s, env)
        elif t is ir.Block:
            self.run(s.body, env)
        elif t is ir.Class:
            env.vars[s.name] = Cls(s.sid) if s.sid else Sym(s.name)
        elif t is ir.Import:
            for n, alias, _ in s.names:
                m = self.p.linker.resolve(("imp", s.level, s.module, n), env.path)
                env.vars[alias] = self.target(m) if m else Sym(alias)
            if s.whole:
                m = self.p.linker.resolve(("imp", s.level, s.module, ""), env.path)
                env.vars[s.whole] = self.target(m) if m else Sym(s.whole)
        elif t in (ir.Function, ir.Scope, ir.Export, ir.Assert):
            pass

    def cond(self, test, env, node=None):
        return self.truthy(self.eval(test, env), test, env)

    def attempt(self, s, env):
        try:
            try:
                self.run(s.body, env)
            except Thrown as e:
                if not s.handlers:
                    raise
                h = s.handlers[0]
                if h.name is not None:
                    self.bind(h.name, e.value, env)
                self.run(h.body, env)
            else:
                self.run(s.orelse, env)
        finally:
            if s.final:
                self.run(s.final, env)

    def loop(self, s, env):
        if s.kind == "each":
            it = self.eval(s.iter, env)
            items = self.items(it, s.over == "keys")
            self.took_loop(s, bool(items), self.decided, env)
            for x in items:
                self.bind(s.target, x, env, declare=True)
                try:
                    self.iteration(s, env)
                except BreakX:
                    return
                except ContinueX:
                    pass
            self.run(s.orelse, env)
            return
        self.run(s.init, env)
        const_loop = s.test is None or isinstance(s.test, ir.Const)
        body_guessed = False
        for n in range(100_000):
            if not (s.kind == "dowhile" and n == 0) and s.test is not None:
                decided = self.decided
                v = self.eval(s.test, env)
                stop = n >= 1 and (isinstance(v, Sym) or self.decided != decided or (const_loop and body_guessed))
                took = False if stop else self.truthy(v, s.test, env)
                if n == 0:
                    self.took_loop(s, took, decided, env)
                if not took:
                    break                               # an unknown condition: go round once
            elif n == 0:
                self.took_loop(s, True, self.decided, env)
            elif const_loop and body_guessed:
                break
            iter_decided = self.decided
            try:
                self.iteration(s, env)
            except BreakX:
                break
            except ContinueX:
                pass
            if self.decided != iter_decided:
                body_guessed = True
            for u in s.update:
                self.exec(u, env)

    def iteration(self, s, env):
        """One trip round a loop. A lens can override this to mark where each trip starts and ends."""
        self.run(s.body, env)

    def took_loop(self, s, took, decided, env):
        """Called once per loop on entry so a lens can mark whether it went round or skipped."""
        pass

    def items(self, v, keys=False):
        if isinstance(v, dict):
            return list(v)
        if isinstance(v, (list, tuple, set, str, range)):
            return list(v[:2000]) if not isinstance(v, set) else list(v)[:2000]
        if isinstance(v, Sym):
            return [Sym(singular(v.label), "item")]
        if isinstance(v, Obj) and isinstance(v.fields.get("*items"), list):
            return v.fields["*items"]
        return []

    def switch(self, s, env):
        v = self.eval(s.subject, env)
        hit = False
        try:
            for c in s.cases:
                if not hit:
                    if not c.tests:
                        hit = True
                    else:
                        for t in c.tests:
                            w = self.eval(t, env)
                            if isinstance(v, Sym) or isinstance(w, Sym):
                                if isinstance(v, Sym):
                                    hit = self.assume(t, env, f"{v.label} is {self.label(w)}", c is s.cases[0])
                            elif v == w:
                                hit = True
                if hit:
                    self.run(c.body, env)
                    if self.p.facts[env.path].lang == "python":
                        return
        except BreakX:
            pass

    def bind(self, t, v, env, declare=True):
        k = type(t)
        if k is ir.Name:
            if not declare or self.p.facts.get(env.path) is not None and self.p.facts[env.path].lang != "python":
                e = env if declare else env.find(t.id) or env
                e.vars[t.id] = v
            else:
                env.vars[t.id] = v
        elif k in (ir.TupleLit, ir.ListLit):
            vals = self.unpack(v, len(t.items), any(isinstance(x, ir.Spread) for x in t.items))
            star = next((i for i, x in enumerate(t.items) if isinstance(x, ir.Spread)), None)
            for i, x in enumerate(t.items):
                if star is not None and i == star:
                    self.bind(x.x, vals[i:len(vals) - (len(t.items) - i - 1)], env, declare)
                else:
                    j = i if star is None or i < star else len(vals) - (len(t.items) - i)
                    self.bind(x, vals[j] if 0 <= j < len(vals) else None, env, declare)
        elif k is ir.DictPat:
            for key, x in t.items:
                self.bind(x, self.getattr(v, key, t, env), env, declare)
            if t.rest is not None:
                used = {key for key, _ in t.items}
                self.bind(t.rest, {a: b for a, b in v.items() if a not in used} if isinstance(v, dict) else Sym(self.label(v)), env, declare)
        elif k is ir.DefaultPat:
            if v is None:
                v = self.eval(t.default, env)
            elif isinstance(v, Sym) and v.tag == "prop":
                d = self.eval(t.default, env)
                v = d if d is not None and not isinstance(d, Sym) else v
            self.bind(t.target, v, env, declare)
        elif k is ir.Spread:
            self.bind(t.x, v, env, declare)
        elif k is ir.Attr:
            self.setattr(self.eval(t.obj, env), t.name, v)
        elif k is ir.Index:
            o, i = self.eval(t.obj, env), self.eval(t.index, env)
            try:
                if isinstance(o, dict):
                    o[i] = v
                elif isinstance(o, list) and isinstance(i, int):
                    if self.is_js(env.path):
                        while len(o) <= i < 10_000:
                            o.append(None)
                    o[i] = v
            except (IndexError, TypeError):
                pass
        elif k is ir.Cast:
            self.bind(t.x, v, env, declare)

    def unpack(self, v, n, star=False):
        if isinstance(v, (list, tuple, str, range)):
            return list(v)
        if isinstance(v, (dict, set)):
            return list(v)
        if isinstance(v, Sym):
            return [Sym(f"{v.label}[{i}]", v.tag) for i in range(n)]
        return [v] + [Sym("value")] * (n - 1)

    def setattr(self, o, name, v):
        if isinstance(o, Obj):
            o.fields[name] = v
        elif isinstance(o, dict):
            o[name] = v

    # -------------------------------------------------------------- expressions

    def eval(self, e, env):
        self.tick()
        return getattr(self, "e_" + type(e).__name__, self.e_other)(e, env)

    def e_other(self, e, env):
        return Sym("…")

    def e_Const(self, e, env):
        return e.value if e.type != "regex" else Sym(str(e.value), "regex")

    def e_Name(self, e, env):
        if e.id == "undefined":
            return None
        return self.lookup(e, env)

    def e_Attr(self, e, env):
        o = self.eval(e.obj, env)
        if o is None and e.optional:
            return None
        return self.getattr(o, e.name, e, env)

    @staticmethod
    def unseen(o):
        """What was spread into this object without us knowing its fields, as in {...saved, name}. Props spread on
        an element do not count: there a missing one means "use the default"."""
        x = o.get("…") if type(o) is dict else None
        return x if isinstance(x, Sym) and x.tag != "props" else None

    def getattr(self, o, name, node, env):
        h = self.attr_hook(o, name, node, env)
        if h is not MISSING:
            return h
        if isinstance(o, Sym):
            if name in ("length", "size") and o.tag != "tensor":
                return Sym(f"{o.label}.{name}", "count")
            return Sym(f"{o.label}.{name}", "", o.data)
        if isinstance(o, Ext):
            return self.get_ext(f"{o.name}.{name}")
        if isinstance(o, Module):
            t = self.p.linker.member_of_module(("module", o.path), name, 0)
            return self.target(t) if t else self.global_name(o.path, name)
        if isinstance(o, dict):
            if name in o:
                return o[name]
            x = self.unseen(o)
            if x is not None and name not in JS_OBJECT:
                return self.getattr(x, name, node, env)
            if self.is_js(env.path):
                return None if name not in JS_OBJECT else Native(lambda a, k: Sym(name), name)
        if isinstance(o, (list, tuple, str, set, range)) and name == "length":
            return len(o)
        if isinstance(o, Obj):
            if name in o.fields:
                return o.fields[name]
            m = self.method(o.cls, name)
            if m is not None:
                s = self.p.symbol(m)
                d, fn = self.p.function(m)
                if fn is not None:
                    f = Fn(fn, Env(None, s.path), s.path, o if s.role != "static" else None, m, s.cls)
                    if "property" in s.decorators or s.role == "getter":
                        return self.call(f, [], {}, node, env)
                    return f
            c = self.class_field(o.cls, name)
            return c if c is not MISSING else Sym(name)
        if isinstance(o, Cls):
            m = self.method(o.sid, name)
            if m is not None:
                s = self.p.symbol(m)
                d, fn = self.p.function(m)
                return Fn(fn, Env(None, s.path), s.path, o if "classmethod" in s.decorators else None, m, s.cls)
            c = self.class_field(o.sid, name)
            return c if c is not MISSING else Sym(f"{self.p.symbol(o.sid).name}.{name}")
        if o is None:
            return Sym(name) if not self.is_js(env.path) else None
        return Sym(f"{self.label(o)}.{name}")

    def method(self, cls, name):
        t = self.p.linker.class_member(cls, name, 2, 0) if cls else None
        return t[1] if t and t[0] == "fn" else None

    def class_field(self, cls, name):
        for c in [cls, *[a for a in self.p.linker.ancestors(cls) if a in self.p.linker.classes]] if cls else ():
            s = self.p.symbol(c)
            d, node = self.p.function(c)
            for x in getattr(node, "body", ()):
                if isinstance(x, ir.Assign) and x.value is not None and any(n.id == name for t in x.targets for n in ir.target_names(t)):
                    return self.eval(x.value, Env(None, s.path))
        return MISSING

    def e_Index(self, e, env):
        o = self.eval(e.obj, env)
        if o is None:
            return None
        if isinstance(e.index, ir.Slice):
            lo, hi, st = (self.eval(x, env) if x is not None else None for x in (e.index.lo, e.index.hi, e.index.step))
            h = self.index_hook(o, slice(lo, hi, st), e, env)
            if h is not MISSING:
                return h
            try:
                return o[slice(lo, hi, st)]
            except (TypeError, ValueError, KeyError):
                return Sym(f"{self.label(o)}[…]", getattr(o, "tag", ""))
        i = self.eval(e.index, env)
        h = self.index_hook(o, i, e, env)
        if h is not MISSING:
            return h
        if isinstance(o, dict):
            try:
                if i in o:
                    return o[i]
            except TypeError:
                pass
            x = self.unseen(o)
            if x is not None and isinstance(i, (str, int)):
                return Sym(f"{x.label}.{i}" if isinstance(i, str) else f"{x.label}[{i}]", "", x.data)
            return None if not isinstance(i, Sym) else next(iter(o.values()), None)
        if isinstance(o, (list, tuple, str)):
            if isinstance(i, int) and -len(o) <= i < len(o):
                return o[i]
            return o[0] if isinstance(i, Sym) and o else None
        if isinstance(o, Obj) and isinstance(o.fields.get("*items"), list) and isinstance(i, int):
            xs = o.fields["*items"]
            return xs[i] if -len(xs) <= i < len(xs) else None
        if isinstance(o, Sym):
            return Sym(f"{singular(o.label)}" if isinstance(i, Sym) else f"{o.label}[{i!r}]" if not isinstance(i, str) else f"{o.label}.{i}", o.tag)
        return Sym("item")

    def e_ListLit(self, e, env):
        return self.spread(e.items, env)

    def e_TupleLit(self, e, env):
        return tuple(self.spread(e.items, env))

    def e_SetLit(self, e, env):
        return self.spread(e.items, env)

    def spread(self, items, env):
        out = []
        for x in items:
            if isinstance(x, ir.Spread):
                v = self.eval(x.x, env)
                out += self.items(v)
            else:
                out.append(self.eval(x, env))
            if len(out) > MAX_LIST:
                raise Budget("list")
        return out

    def e_DictLit(self, e, env):
        out = {}
        for k, v in e.items:
            if k is None:
                x = self.eval(v.x if isinstance(v, ir.Spread) else v, env)
                if isinstance(x, dict):
                    out.update(x)
                elif isinstance(x, Sym):
                    out.setdefault("…", x)
            else:
                key = self.eval(k, env)
                out[key if isinstance(key, (str, int, float, bool, tuple)) or key is None else self.label(key)] = self.eval(v, env)
        return out

    def e_Template(self, e, env):
        out, unknown = [], False
        for p in e.parts:
            v = p if isinstance(p, str) else self.eval(p, env)
            unknown = unknown or isinstance(v, Sym)
            out.append(self.text(v))
        s = "".join(out)
        return Sym(s, "text") if unknown else s

    def text(self, v):
        if v is None:
            return ""
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        if isinstance(v, Sym):
            return v.label if v.tag == "text" else "{" + re.sub(r"[{}]", "", v.label) + "}"
        if isinstance(v, (list, tuple)):
            return ",".join(self.text(x) for x in v[:200])[:MAX_TEXT]
        return str(v) if isinstance(v, (str, int, float)) else self.label(v)

    def e_Lambda(self, e, env):
        return Fn(e.fn, env, env.path, sid=e.fn.sid)

    def e_Function(self, e, env):
        return Fn(e, env, env.path, sid=e.sid)

    def e_Await(self, e, env):
        return self.eval(e.x, env)

    def e_Yield(self, e, env):
        if e.x is not None:
            self.eval(e.x, env)
        return None

    def e_Spread(self, e, env):
        return self.eval(e.x, env)

    def e_Cast(self, e, env):
        return self.eval(e.x, env)

    def e_JSX(self, e, env):
        return self.jsx(e, env)

    def e_AssignExpr(self, e, env):
        if e.op in ("++", "--"):
            cur = self.eval(e.target, env)
            new = cur + (1 if e.op == "++" else -1) if isinstance(cur, (int, float)) else cur
            self.bind(e.target, new, env, declare=False)
            return new if e.prefix else cur
        v = self.eval(e.value, env)
        if e.op != "=":
            v = self.binary(e.op[:-1], self.eval(e.target, env), v, e, env)
        self.bind(e.target, v, env, declare=False)
        return v

    def e_Ternary(self, e, env):
        return self.eval(e.a if self.cond(e.test, env) else e.b, env)

    def e_Comp(self, e, env):
        out = []
        inner = Env(env, env.path)

        def go(i):
            if i == len(e.gens):
                v = self.eval(e.elt, inner)
                out.append((self.eval(e.key, inner), v) if e.key is not None else v)
                return
            t, it, conds = e.gens[i]
            for x in self.items(self.eval(it, inner)):
                self.bind(t, x, inner)
                if all(self.cond(c, inner) for c in conds):
                    go(i + 1)
        go(0)
        if e.kind == "dict":
            return {k if isinstance(k, (str, int, float)) else self.label(k): v for k, v in out}
        return out

    def e_Unary(self, e, env):
        v = self.eval(e.x, env)
        if e.op == "not":
            return not self.truthy(v, e.x, env)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return -v if e.op == "-" else +v if e.op == "+" else ~v if e.op == "~" and isinstance(v, int) else v
        if e.op == "typeof":
            return "undefined" if v is None else "string" if isinstance(v, str) else "boolean" if isinstance(v, bool) else "number" if isinstance(v, (int, float)) else \
                "function" if isinstance(v, (Fn, Native)) else type_of(v) if isinstance(v, Sym) else "object"
        h = self.binary_hook("neg", v, None, e, env) if e.op == "-" else MISSING
        if h is not MISSING:
            return h
        return v if isinstance(v, Sym) else (None if e.op == "void" else v)

    def e_Binary(self, e, env):
        a = self.eval(e.left, env)
        if e.op == "and":
            return self.eval(e.right, env) if self.truthy(a, e.left, env) else a if not isinstance(a, Sym) else False
        if e.op == "or":
            if isinstance(a, Sym):
                b = self.eval(e.right, env)                     # user.name || "Guest": the fallback makes a better sample
                return b if a.tag in ("prop", "") and not isinstance(b, Sym) and isinstance(b, (str, int, float)) and not isinstance(b, bool) and b != "" else a
            return a if self.truthy(a, e.left, env) else self.eval(e.right, env)
        if e.op == "??":
            return self.eval(e.right, env) if a is None else a
        return self.binary(e.op, a, self.eval(e.right, env), e, env)

    def binary(self, op, a, b, node, env):
        h = self.binary_hook(op, a, b, node, env)
        if h is not MISSING:
            return h
        if op == "??":                                  # x ??= y comes here too
            return b if a is None else a
        js = self.is_js(env.path)
        if isinstance(a, Sym) or isinstance(b, Sym):
            return self.unknown_binary(op, a, b, js)
        if too_big(op, a, b):
            return Sym(f"{self.label(a)[:20]} {op} {self.label(b)[:20]}")
        try:
            if op == "+":
                if js and (isinstance(a, str) or isinstance(b, str)):
                    return self.text(a) + self.text(b)
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                r = a / b
                return int(r) if js and r == int(r) else r if js or self.p.facts[env.path].lang == "python" else a // b
            if op == "//":
                return a // b
            if op == "%":
                return math.fmod(a, b) if js and not isinstance(a, int) else a % b
            if op == "**":
                return a ** b
            if op in ("==", "is"):
                return self.same(a, b)
            if op in ("!=", "is not"):
                return not self.same(a, b)
            if op in ("<", ">", "<=", ">="):
                return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
            if op == "in":
                return (str(a) if js else a) in b
            if op == "not in":
                return a not in b
            if js and op in ("&", "|", "^", "<<", ">>", ">>>"):       # 32-bit, like JavaScript
                x, y = int(a or 0) & 0xFFFFFFFF, int(b or 0) & 0xFFFFFFFF
                if op == ">>>":
                    return x >> (y & 31)
                x = x - 2**32 if x >> 31 and op == ">>" else x
                v = {"&": lambda: x & y, "|": lambda: x | y, "^": lambda: x ^ y, "<<": lambda: x << (y & 31), ">>": lambda: x >> (y & 31)}[op]() & 0xFFFFFFFF
                return v - 2**32 if v >> 31 else v
            if op in ("&", "|", "^", "<<", ">>"):
                return {"&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b, "<<": lambda: a << b, ">>": lambda: a >> b}[op]()
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            pass
        return Sym(f"{self.label(a)} {op} {self.label(b)}")

    @staticmethod
    def same(a, b):
        if isinstance(a, (list, dict, Obj, Fn)) and isinstance(b, (list, dict, Obj, Fn)):
            return a is b
        return a == b and isinstance(a, bool) == isinstance(b, bool)

    def unknown_binary(self, op, a, b, js):
        x, y = self.label(a), self.label(b)
        l = f"{x} {op} {y}"
        if len(l) > 70:                                          # arithmetic on arithmetic: nobody reads that
            l = f"{x[:32]}{'…' * (len(x) > 32)} {op} {y[:32]}{'…' * (len(y) > 32)}"
        boss = self.ALLOW.search(x) and self.BOSS.match(y) or self.ALLOW.search(y) and (op == "in" or self.BOSS.match(x))
        if op in ("==", "is", "in", "instanceof"):
            return Sym(l, "bool", bool(boss))
        if op in ("!=", "is not", "not in"):
            return Sym(l, "bool", not boss)
        if op in ("<", ">", "<=", ">="):
            return Sym(l, "bool", op.startswith(">"))
        if op == "+" and js and (isinstance(a, str) or isinstance(b, str) or getattr(a, "tag", "") == "text"):
            return Sym(self.text(a) + self.text(b), "text")
        return Sym(l)

    # -------------------------------------------------------------------- calls

    def args(self, e, env):
        args = []
        for a in e.args:
            if isinstance(a, ir.Spread):
                args += self.items(self.eval(a.x, env))
            else:
                args.append(self.eval(a, env))
        kw = {}
        for k, v in e.kwargs:
            x = self.eval(v, env)
            if k is None:
                kw.update({a: b for a, b in x.items() if isinstance(a, str)} if isinstance(x, dict) else {})
            else:
                kw[k] = x
        return args, kw

    def e_Call(self, e, env):
        f = e.fn
        if isinstance(f, ir.Attr):
            o = self.eval(f.obj, env)
            if o is None and (e.optional or f.optional):
                return None
            args, kw = self.args(e, env)
            if isinstance(o, (list, tuple, str, dict, set, range)) and not (isinstance(o, dict) and f.name in o):
                r = self.builtin_method(o, f.name, args, kw, e, env)
                if r is not MISSING:
                    return r
            fn = self.getattr(o, f.name, f, env)
            if isinstance(fn, Sym) and isinstance(o, Sym):
                return self.sym_method(o, f.name, args, kw, e, env)
            return self.call(fn, args, kw, e, env)
        if isinstance(f, ir.Name) and f.id == "super":
            return self.super_of(env)
        fn = self.eval(f, env)
        if fn is None and e.optional:
            return None
        args, kw = self.args(e, env)
        if isinstance(fn, Ext) and "." not in fn.name:
            r = self.builtin(fn.name, args, kw, e, env)
            if r is not MISSING:
                return r
        return self.call(fn, args, kw, e, env)

    def super_of(self, env):
        holder = env.find("*class")
        cls = holder.vars["*class"] if holder else ""
        this = env.find("self") or env.find("this")
        obj = this.vars.get("self", this.vars.get("this")) if this else None
        for b in self.p.linker.classes[cls].bases if cls in self.p.linker.classes else ():
            t = self.p.linker.resolve(b, self.p.symbol(cls).path)
            if t and t[0] == "class" and isinstance(obj, Obj):
                return Obj(t[1], obj.fields, ("super", obj))
        return Obj("", {}, ("super", obj))

    def call(self, fn, args, kw, node, env):
        if isinstance(fn, Fn):
            return self.call_fn(fn, args, kw, node, env)
        if isinstance(fn, Native):
            return fn.fn(args, kw)
        if isinstance(fn, Ext):
            return self.call_ext(fn.name, args, kw, node, env)
        if isinstance(fn, Cls):
            return self.instantiate(fn, args, kw, node, env)
        if isinstance(fn, Obj):
            return self.call_obj(fn, args, kw, node, env)
        if isinstance(fn, Sym):
            for a in args:
                if isinstance(a, Fn) and a.node.is_expr is False and fn.tag == "run":
                    self.call_fn(a, [], {}, node, env)
            return Sym(f"{fn.label}()", fn.tag if fn.tag != "bool" else "", fn.data)
        return Sym("result")

    def call_fn(self, fn, args, kw, node, env):
        if self.depth >= self.MAX_DEPTH:
            raise Budget("depth")
        if fn.node is None or isinstance(fn.node, ir.Class):
            return Sym("result")
        e = Env(fn.env, fn.path)
        self.bind_params(fn, args, kw, e)
        if fn.cls:
            e.vars["*class"] = fn.cls
        self.depth += 1
        try:
            self.run(fn.node.body, e)
        except ReturnX as r:
            return r.value
        finally:
            self.depth -= 1
        return self.fell_off(fn, e)

    def fell_off(self, fn, env):
        return None

    def bind_params(self, fn, args, kw, e):
        params = list(fn.node.params)
        if fn.this is not None:
            if params and (params[0].kind == "self" or params[0].name in ("self", "cls")):
                e.vars[params[0].name] = fn.this
                params = params[1:]
            else:
                e.vars["this"] = fn.this
        kw, args = dict(kw), list(args)
        for p in params:
            if p.kind == "star":
                self.bind(p.target, args if self.is_js(fn.path) else tuple(args), e)
                args = []
                continue
            if p.kind == "starstar":
                self.bind(p.target, kw, e)
                kw = {}
                continue
            if args and p.kind != "kwonly":
                v = args.pop(0)
            elif p.name in kw:
                v = kw.pop(p.name)
            else:
                v = MISSING
            if v is MISSING or v is None and self.is_js(fn.path) and p.default is not None:
                v = self.eval(p.default, e) if p.default is not None else self.missing_param(fn, p)
            self.bind(p.target, v, e)

    def missing_param(self, fn, p):
        return None if self.is_js(fn.path) else Sym(p.name)

    def instantiate(self, cls, args, kw, node, env):
        r = self.new_obj(cls, args, kw, node, env)
        if r is not None:
            return r
        o = Obj(cls.sid)
        self.construct(o, cls.sid, args, kw, node, env)
        return o

    def construct(self, o, cls, args, kw, node, env):
        ctor = self.method(cls, "__init__") or self.method(cls, "constructor")
        if ctor is None:
            s = self.p.symbol(cls)
            d, c = self.p.function(cls)
            fields = [x.targets[0].id for x in getattr(c, "body", ()) if isinstance(x, ir.Assign) and x.targets and isinstance(x.targets[0], ir.Name)]
            o.fields.update({**dict(zip(fields, args)), **kw})          # dataclass-like
            return
        s = self.p.symbol(ctor)
        d, fn = self.p.function(ctor)
        self.call_fn(Fn(fn, Env(None, s.path), s.path, o, ctor, s.cls), args, kw, node, env)

    def sym_method(self, o, name, args, kw, node, env):
        """xs.map(f) when xs is unknown: one sample item, so the inside of the loop is still visible."""
        if name in ("map", "flatMap", "forEach") and args and isinstance(args[0], Fn):
            self.repeated(node, env, o)
            r = self.call_fn(args[0], [Sym(singular(o.label), "item", o.data), 0, o], {}, node, env)
            return [r] if name != "flatMap" else self.items(r)
        if name in ("filter", "sort", "slice", "reverse", "concat", "toSorted", "reversed", "flat", "values", "trim", "toString", "toUpperCase", "toLowerCase", "toFixed", "toLocaleString",
                    "strip", "lower", "upper", "copy", "replace", "replaceAll", "split", "padStart", "substring", "substr", "json", "text", "items", "title", "capitalize"):
            return Sym(o.label, o.tag, o.data)
        if name in ("find", "at", "pop", "shift"):
            return Sym(singular(o.label), "", o.data)
        if name in ("includes", "has", "startsWith", "endsWith", "some", "test"):
            return Sym(f"{o.label}.{name}({self.label(args[0])[:30] if args and not isinstance(args[0], Fn) else ''})", "bool", bool(self.ALLOW.search(o.label)))
        if name == "every":
            return Sym(f"{o.label}.every()", "bool", True)
        if name in ("then", "finally") and args and isinstance(args[0], Fn):
            r = self.call_fn(args[0], [o] if name == "then" else [], {}, node, env)
            return r if isinstance(r, Sym) and name == "then" else Sym(o.label, o.tag, o.data)
        if name == "catch":
            return o
        if name == "reduce" and len(args) > 1:
            return args[1] if not isinstance(args[1], (int, float)) else Sym(f"total {o.label}", "count")
        return Sym(f"{o.label}.{name}()" if name not in ("get",) or not args or not isinstance(args[0], str) else f"{args[0]}", o.tag if o.tag != "bool" else "", o.data)

    def repeated(self, node, env, what):
        pass

    # ----------------------------------------------------------------- builtins

    def builtin(self, name, args, kw, node, env):
        js = self.is_js(env.path)
        a = args[0] if args else None
        try:
            if js:
                if name in ("String", "Number", "Boolean", "parseInt", "parseFloat", "isNaN", "encodeURIComponent", "decodeURIComponent", "structuredClone"):
                    if isinstance(a, Sym):
                        return a
                    if name == "String" or name.endswith("URIComponent"):
                        return self.text(a)
                    if name == "Boolean":
                        return self.truthy(a, node, env)
                    if name == "structuredClone":
                        return a
                    if name == "isNaN":
                        return not isinstance(a, (int, float))
                    m = re.match(r"\s*-?\d+(\.\d+)?", str(a))
                    v = float(m[0]) if m else 0
                    return int(v) if v == int(v) or name == "parseInt" else v
                if name in ("Set", "Map") and node.is_new:
                    if name == "Set":
                        out = []
                        for x in self.items(a) if a is not None else []:
                            if x not in out:
                                out.append(x)
                        return Obj("", {"*items": out, "size": len(out)}, "set")
                    return Obj("", {"*map": {self.label(k) if not isinstance(k, (str, int)) else k: v for k, v in (x for x in self.items(a) if isinstance(x, (list, tuple)) and len(x) == 2)} if a is not None else {}}, "map")
                if name == "Date":
                    return Obj("", {}, "date")
                if name == "Array":
                    return [None] * a if isinstance(a, int) and len(args) == 1 and 0 <= a < 2000 else list(args)
                if name in ("require", "import"):
                    return Sym(str(a))
                return MISSING
            if name == "range":
                return list(range(*args)[:2000]) if all(isinstance(x, int) for x in args) else Sym("range")
            if name in ("int", "float", "str", "bool", "abs", "round"):
                return a if isinstance(a, Sym) else {"int": int, "float": float, "str": str, "bool": bool, "abs": abs, "round": round}[name](*args)
            if name == "len":
                if isinstance(a, Obj) and isinstance(a.fields.get("*items"), list):
                    return len(a.fields["*items"])
                return len(a) if isinstance(a, (list, tuple, dict, str, set)) else Sym(f"len({self.label(a)})")
            if name in ("list", "tuple", "set", "sorted", "reversed", "iter"):
                if a is None:
                    return [] if name != "tuple" else ()
                if isinstance(a, Sym):
                    return a
                xs = self.items(a)
                if name == "reversed":
                    xs = xs[::-1]
                if name == "sorted" and all(isinstance(x, (int, float)) for x in xs):
                    xs = sorted(xs, reverse=bool(kw.get("reverse")))
                return tuple(xs) if name == "tuple" else xs
            if name == "dict":
                return {**(a if isinstance(a, dict) else dict(x for x in self.items(a)) if isinstance(a, list) else {}), **kw}
            if name == "enumerate":
                return [(i + (args[1] if len(args) > 1 and isinstance(args[1], int) else 0), x) for i, x in enumerate(self.items(a))]
            if name == "zip":
                return [tuple(t) for t in zip(*[self.items(x) for x in args])]
            if name in ("max", "min", "sum"):
                xs = self.items(a) if len(args) == 1 else args
                return {"max": max, "min": min, "sum": sum}[name](xs) if xs and all(isinstance(x, (int, float)) for x in xs) else Sym(f"{name}()")
            if name in ("isinstance", "issubclass"):
                b = args[1]
                names = {self.p.symbol(x.sid).name if isinstance(x, Cls) and x.sid in self.p.linker.symbols else getattr(x, "name", "")
                         for x in (b if isinstance(b, tuple) else (b,))}
                if isinstance(a, Sym):
                    return Sym(f"{a.label} is a {'/'.join(sorted(n for n in names if n))}", "bool", False)
                have = {"int"} if isinstance(a, int) and not isinstance(a, bool) else {type(a).__name__}
                if isinstance(a, Obj):
                    mine = {a.cls, *self.p.linker.ancestors(a.cls)} if a.cls else set()
                    return any(isinstance(x, Cls) and x.sid in mine or isinstance(x, Ext) and x.name in mine for x in (b if isinstance(b, tuple) else (b,)))
                return bool(have & names)
            if name == "getattr":
                if isinstance(args[1], str):
                    if len(args) > 2 and isinstance(a, Obj) and args[1] not in a.fields and not self.method(a.cls, args[1]):
                        return args[2]
                    return self.getattr(a, args[1], node, env)
                return Sym("attribute")
            if name == "setattr" and isinstance(args[1], str):
                self.setattr(a, args[1], args[2])
                return None
            if name == "hasattr":
                return isinstance(a, Obj) and (args[1] in a.fields or bool(self.method(a.cls, args[1]))) if isinstance(args[1], str) else False
            if name in ("print", "input"):
                return None
            if name == "any":
                return any(self.truthy(x, node, env) for x in self.items(a))
            if name == "all":
                return all(self.truthy(x, node, env) for x in self.items(a))
            if name in ("map", "filter") and len(args) == 2:
                xs = [(x, self.call(args[0], [x], {}, node, env)) for x in self.items(args[1])]
                return [r for _, r in xs] if name == "map" else [x for x, r in xs if self.truthy(r, node, env)]
            if name == "type":
                return Cls(a.cls) if isinstance(a, Obj) else Sym("type")
        except (TypeError, ValueError, IndexError, OverflowError):
            return Sym(f"{name}()")
        return MISSING

    def builtin_method(self, o, name, args, kw, node, env):
        a = args[0] if args else None
        js = self.is_js(env.path)

        def f(*xs):
            return self.call(a, list(xs), {}, node, env)

        def ok(v):
            return self.truthy(v, node, env)
        try:
            if isinstance(o, str):
                if any(isinstance(x, Sym) for x in args):
                    return Sym(o if name in ("replace", "concat") else f"{o}", "text") if name not in ("includes", "startsWith", "endsWith", "startswith", "endswith") else Sym(f"{name}", "bool", False)
                r = {"trim": o.strip, "toUpperCase": o.upper, "toLowerCase": o.lower, "strip": o.strip, "upper": o.upper, "lower": o.lower, "toString": lambda *_: o, "title": o.title, "capitalize": o.capitalize,
                     "includes": lambda x, *_: x in o, "startsWith": o.startswith, "endsWith": o.endswith, "startswith": o.startswith, "endswith": o.endswith, "charAt": lambda i=0: o[i:i + 1],
                     "split": lambda x=None, *_: list(o) if x == "" else o.split(x), "join": lambda xs: self.join(xs, o), "replace": lambda x, y, *_: o.replace(x, y, 1 if js else -1)[:MAX_TEXT], "replaceAll": lambda x, y: o.replace(x, y)[:MAX_TEXT],
                     "padStart": lambda n, c=" ": o.rjust(min(n, 200), c), "padEnd": lambda n, c=" ": o.ljust(min(n, 200), c), "repeat": lambda n: (o * min(n, 500))[:MAX_TEXT], "indexOf": o.find, "concat": lambda *x: (o + "".join(map(str, x)))[:MAX_TEXT],
                     "slice": lambda i=0, j=None: o[i:j], "substring": lambda i=0, j=None: o[max(0, i):j], "substr": lambda i=0, n=None: o[i:i + n if n is not None else None],
                     "localeCompare": lambda x, *_: (o > x) - (o < x), "at": lambda i: o[i]}.get(name)
                return r(*args, **kw) if r else Sym(f"{name}()")
            if isinstance(o, dict):
                if name in ("get",):
                    return o.get(a, args[1] if len(args) > 1 else None) if isinstance(a, (str, int, float, tuple)) else Sym(self.label(a))
                r = {"keys": lambda: list(o), "values": lambda: list(o.values()), "items": lambda: [tuple(t) for t in o.items()], "copy": lambda: dict(o), "update": lambda *x: o.update(*[y for y in x if isinstance(y, dict)], **kw),
                     "setdefault": lambda k, d=None: o.setdefault(k, d), "pop": lambda k, d=None: o.pop(k, d), "hasOwnProperty": lambda k: k in o}.get(name)
                return r(*args) if r else MISSING
            xs = list(o)
            if name == "map":
                return [f(x, i, o) for i, x in enumerate(xs)]
            if name == "filter":
                return [x for i, x in enumerate(xs) if (ok(f(x, i)) if not isinstance(a, Ext) else x)]
            if name in ("find", "findLast"):
                return next((x for i, x in enumerate(xs) if ok(f(x, i))), None)
            if name == "findIndex":
                return next((i for i, x in enumerate(xs) if ok(f(x, i))), -1)
            if name == "some":
                return any(ok(f(x, i)) for i, x in enumerate(xs))
            if name == "every":
                return all(ok(f(x, i)) for i, x in enumerate(xs))
            if name == "forEach":
                for i, x in enumerate(xs):
                    f(x, i)
                return None
            if name == "flatMap":
                return [y for i, x in enumerate(xs) for r in [f(x, i)] for y in (r if isinstance(r, list) else [r])]
            if name == "reduce":
                acc, rest = (args[1], xs) if len(args) > 1 else (xs[0], xs[1:])
                for i, x in enumerate(rest):
                    acc = f(acc, x, i)
                return acc
            if name in ("sort", "toSorted"):
                if a is None:
                    xs.sort(key=str) if js else xs.sort(reverse=bool(kw.get("reverse")))
                elif js:
                    from functools import cmp_to_key
                    xs.sort(key=cmp_to_key(lambda x, y: r if isinstance(r := f(x, y), (int, float)) else 0))
                if isinstance(o, list) and name == "sort":
                    o[:] = xs
                return xs
            if name in ("append", "push"):
                if len(o) < 5000:
                    o.extend(args)
                return len(o) if js else None
            if len(o) > MAX_LIST:
                raise Budget("list")
            if name in ("extend",):
                o.extend(self.items(a))
                if len(o) > MAX_LIST:
                    raise Budget("list")
                return None
            if name == "insert":
                o.insert(a, args[1])
                return None
            if name == "unshift":
                o[:0] = args
                return len(o)
            if name == "pop":
                return (o.pop(a) if a is not None else o.pop()) if o else None
            if name == "shift":
                return o.pop(0) if o else None
            if name == "splice":
                n = args[1] if len(args) > 1 else len(o)
                cut = o[a:a + n]
                o[a:a + n] = args[2:]
                return cut
            if name == "remove":
                o.remove(a)
                return None
            r = {"slice": lambda i=0, j=None: xs[i:j], "concat": lambda *ys: xs + [z for y in ys for z in (y if isinstance(y, list) else [y])], "join": lambda s=",": self.join(xs, s), "reverse": lambda: o.reverse() or o if isinstance(o, list) else xs[::-1],
                 "toReversed": lambda: xs[::-1], "includes": lambda x: x in xs, "indexOf": lambda x: xs.index(x) if x in xs else -1, "index": lambda x: xs.index(x), "count": lambda x: xs.count(x), "copy": lambda: xs,
                 "at": lambda i: xs[i] if -len(xs) <= i < len(xs) else None, "keys": lambda: list(range(len(xs))), "entries": lambda: [[i, x] for i, x in enumerate(xs)], "values": lambda: xs, "fill": lambda v=None, *_: [v] * len(xs),
                 "flat": lambda d=1, *_: flat(xs, d if isinstance(d, (int, float)) and not isinstance(d, bool) else 1),"toString": lambda: self.text(xs), "add": lambda x: None if x in o else o.append(x)}.get(name)
            return r(*args) if r else MISSING
        except (TypeError, ValueError, IndexError, KeyError, AttributeError):
            return Sym(f"{name}()")

    def join(self, xs, s):
        t = str(s)[:200].join(self.text(x) for x in xs[:500])[:MAX_TEXT]
        return Sym(t, "text") if any(isinstance(x, Sym) for x in xs) else t


JS_OBJECT = {"hasOwnProperty", "toString", "valueOf"}


def singular(label) -> str:
    base = re.sub(r"\(\)$|\[[^\]]*\]$|[{}]", "", label).split(".")[-1]
    if re.search(r"ies$", base):
        return base[:-3] + "y"
    if re.search(r"(ss|s[ht]|x|ch)es$", base):
        return base[:-2]
    if re.search(r"[^s]s$", base):
        return base[:-1]
    return base if base.endswith(("item", "entry")) else base + "Item" if base else "item"


def js_math(name, args):
    xs = [a for a in args if isinstance(a, (int, float))]
    if len(xs) != len(args):
        return Sym(f"{name}()", "count")
    try:
        r = {"floor": lambda x: math.floor(x), "ceil": lambda x: math.ceil(x), "round": lambda x: math.floor(x + .5), "abs": abs, "max": lambda *a: max(a), "min": lambda *a: min(a), "sqrt": math.sqrt, "pow": lambda a, b: a ** b,
             "random": lambda: 0.42, "sin": math.sin, "cos": math.cos, "tan": math.tan, "atan2": math.atan2, "exp": math.exp, "hypot": math.hypot, "imul": lambda a, b: (int(a) * int(b) + 2**31) % 2**32 - 2**31, "log": math.log, "log2": math.log2, "log10": math.log10, "trunc": math.trunc, "sign": lambda x: (x > 0) - (x < 0)}[name](*xs)
        return r
    except (KeyError, ValueError, TypeError, OverflowError):
        return Sym(f"{name}()", "count")


def now():
    return datetime.datetime.now()
