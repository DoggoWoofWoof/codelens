"""Go as Python. The grammar of both is close; what differs is what this file is about: errors that are returned
instead of raised, `defer`, channels and goroutines, zero values, and methods written outside their type.

Where Python has no such thing the code calls a small helper whose name says what it does (until_closed, first_ready).
"""
from __future__ import annotations

import re
from dataclasses import replace

from .. import ir
from .python_view import P_ADD, P_CMP, P_MUL, P_POST, P_POW, P_TERNARY, Printer, ident, quote

NUMBERS = {"int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "uintptr", "byte", "rune"}
BASIC = {**dict.fromkeys(NUMBERS, "int"), "float64": "float", "float32": "float", "string": "str", "bool": "bool", "error": "Exception", "any": "Any", "complex128": "complex", "interface{}": "Any", "struct{}": "None",
         "time.Duration": "timedelta", "time.Time": "datetime", "sync.Mutex": "Lock", "sync.RWMutex": "Lock", "strings.Builder": "StringIO", "bytes.Buffer": "BytesIO", "[]byte": "bytes", "comparable": "Hashable"}
UNITS = {"time.Second": "seconds", "time.Millisecond": "milliseconds", "time.Microsecond": "microseconds", "time.Minute": "minutes", "time.Hour": "hours"}
NO_IMPORT = {"fmt", "errors", "strings", "strconv", "sort", "slices", "maps", "unsafe", "bytes", "C"}
IMPORTS = {"encoding/json": "import json", "sync": "from threading import Lock, Thread", "time": "import time", "math": "import math", "os": "import os, sys", "math/rand": "import random", "math/rand/v2": "import random",
           "path/filepath": "import os.path", "regexp": "import re", "log": "import logging as log", "context": "import context"}
# {0} {1}: arguments as they are; {0.} in a place where a dot or bracket follows; {0*} {0+} {0=}: inside *, + or a comparison
CALLS = {
    "strings.Split": "{0.}.split({1})", "strings.Join": "{1.}.join({0})", "strings.Contains": "={1=} in {0=}", "strings.HasPrefix": "{0.}.startswith({1})", "strings.HasSuffix": "{0.}.endswith({1})",
    "strings.TrimSpace": "{0.}.strip()", "strings.Trim": "{0.}.strip({1})", "strings.TrimLeft": "{0.}.lstrip({1})", "strings.TrimRight": "{0.}.rstrip({1})", "strings.TrimPrefix": "{0.}.removeprefix({1})", "strings.TrimSuffix": "{0.}.removesuffix({1})",
    "strings.ToLower": "{0.}.lower()", "strings.ToUpper": "{0.}.upper()", "strings.ReplaceAll": "{0.}.replace({1}, {2})", "strings.Fields": "{0.}.split()", "strings.Index": "{0.}.find({1})", "strings.IndexByte": "{0.}.find({1})", "strings.LastIndex": "{0.}.rfind({1})",
    "strings.Repeat": "*{0*} * {1*}", "strings.EqualFold": "={0.}.lower() == {1.}.lower()", "strings.Count": "{0.}.count({1})", "strings.SplitN": "{0.}.split({1}, {2} - 1)", "strings.ContainsRune": "={1=} in {0=}", "strings.NewReader": "StringIO({0})",
    "bytes.NewReader": "BytesIO({0})", "bytes.NewBuffer": "BytesIO({0})", "bytes.NewBufferString": "BytesIO({0.}.encode())",
    "slices.Contains": "={1=} in {0=}", "slices.Sort": "{0.}.sort()", "slices.Reverse": "{0.}.reverse()", "slices.Index": "{0.}.index({1})", "sort.Strings": "{0.}.sort()", "sort.Ints": "{0.}.sort()", "sort.Float64s": "{0.}.sort()", "sort.Sort": "{0.}.sort()",
    "strconv.Itoa": "str({0})", "strconv.Quote": "repr({0})", "strconv.FormatInt": "str({0})", "fmt.Sprint": "str({0})", "errors.New": "Exception({0})", "os.Getenv": 'os.getenv({0}, "")', "filepath.Join": "os.path.join({*})", "path.Join": "os.path.join({*})",
    "filepath.Base": "os.path.basename({0})", "filepath.Dir": "os.path.dirname({0})", "filepath.Ext": "os.path.splitext({0})[1]", "time.Now": "datetime.now()", "time.Since": "+datetime.now() - {0+}", "time.Until": "+{0+} - datetime.now()",
    "math.Sqrt": "math.sqrt({0})", "math.Abs": "abs({0})", "math.Max": "max({0}, {1})", "math.Min": "min({0}, {1})", "math.Floor": "math.floor({0})", "math.Ceil": "math.ceil({0})", "math.Round": "round({0})", "math.Pow": "**{0.} ** {1.}", "math.Log": "math.log({0})", "math.Inf": "math.inf",
    "math.Sin": "math.sin({0})", "math.Cos": "math.cos({0})", "math.Exp": "math.exp({0})", "math.Hypot": "math.hypot({0}, {1})", "math.Mod": "math.fmod({0}, {1})", "math.Trunc": "math.trunc({0})", "rand.Intn": "random.randrange({0})", "rand.IntN": "random.randrange({0})", "rand.Float64": "random.random()", "rand.Seed": "random.seed({0})",
    "cap": "len({0})", "delete": "{0.}.pop({1}, None)", "close": "{0.}.shutdown()", "clear": "{0.}.clear()", "regexp.MustCompile": "re.compile({0})",
}
NAMES = {"os.Args": "sys.argv", "os.Stdout": "sys.stdout", "os.Stderr": "sys.stderr", "os.Stdin": "sys.stdin", "math.Pi": "math.pi", "math.MaxInt": "sys.maxsize", "math.MaxInt64": "sys.maxsize", "io.EOF": "EOFError"}


class GoPrinter(Printer):
    wait = ""                                            # rust has to say `await` in front of first_ready

    def __init__(self, lang):
        super().__init__(lang)
        self.me: set = set()                             # what the methods around here call their object
        self.extra: dict = {}                            # type -> its methods, which are written somewhere below it
        self.around: list = []                           # labels of the loops we are in

    # ------------------------------------------------------------------- types

    def t(self, text):
        t = (text or "").strip()
        if t in BASIC:
            return BASIC[t]
        if not t or len(t) > 90:
            return ""
        if t[0] == "*":
            return self.t(t[1:])
        if t[0] == "(":
            parts = [self.t(re.sub(r"^\w+ (?=[\w*\[])", "", p)) or "Any" for p in split(t[1:-1])]
            parts = [p + " | None" if p == "Exception" else p for p in parts]
            return f"tuple[{', '.join(parts)}]" if len(parts) > 1 else parts[0] if parts else ""
        m = re.match(r"\[[^\]]*\]", t)
        if m:
            inner = self.t(t[m.end():])
            return f"list[{inner}]" if inner else "list"
        if t.startswith("map["):
            k, v = cut(t[3:])
            return f"dict[{self.t(k) or 'Any'}, {self.t(v) or 'Any'}]"
        if re.match(r"(<-)?\s*chan\b", t):
            inner = self.t(re.sub(r"^(<-)?\s*chan(<-)?\s*", "", t))
            return f"Queue[{inner}]" if inner and inner != "None" else "Queue"
        if t.startswith("func"):
            return "Callable"
        if t.startswith(("struct", "interface")):
            return "Any"
        m = re.fullmatch(r"([\w.]+)\[(.*)\]", t)
        if m:
            return f"{m[1]}[{', '.join(self.t(x) or 'Any' for x in split(m[2]))}]"
        return t if re.fullmatch(r"[\w.]+", t) else ""

    def returns(self, fn):
        t = self.t(fn.returns)
        return "Exception | None" if t == "Exception" else t

    def zero(self, text, field=False):
        """What a Go variable holds before anyone gives it a value."""
        t = (text or "").strip()
        p = self.t(t)
        if t[:1] == "*" or t in ("error", "any", "interface{}", "") or t.startswith(("func", "interface", "chan", "<-")):
            return "None"
        simple = {"int": "0", "float": "0.0", "str": '""', "bool": "False", "timedelta": "timedelta(0)", "bytes": 'b""', "datetime": "datetime.min"}.get(p)
        if simple:
            return simple
        n = re.match(r"\[(\w+)\](.*)", t)
        if n:
            return f"[{self.zero(n[2])}] * {n[1]}" if not field else f"field(default_factory=lambda: [{self.zero(n[2])}] * {n[1]})"
        if field and "." in p and not p.startswith(("list", "dict")):
            return "None"                                   # a type from another package: it may be an interface
        made = "list" if p.startswith("list") else "dict" if p.startswith("dict") else re.sub(r"\[.*", "", p) or "SimpleNamespace"
        return f"field(default_factory={made})" if field else "[]" if made == "list" else "{}" if made == "dict" else f"{made}()"

    # -------------------------------------------------------------- statements

    def stmts(self, stmts, method=False):
        if self.indent == 0 and len(stmts) > 1:
            types = {s.name for s in stmts if isinstance(s, ir.Class)}
            for s in stmts:
                if isinstance(s, ir.Function) and s.owner:
                    self.extra.setdefault(s.owner, []).append(s)
            stmts = [s for s in stmts if not (isinstance(s, ir.Function) and s.owner in types)]
            far = {}
            for s in stmts:
                if isinstance(s, ir.Function) and s.owner:
                    far.setdefault(s.owner, []).append(s)
            seen: set = set()
            stmts = [x for s in stmts for x in ([s] if not (isinstance(s, ir.Function) and s.owner) else [] if s.owner in seen or seen.add(s.owner) else far[s.owner])]
        last = ""
        for i, s in enumerate(stmts):
            if isinstance(s, ir.Later) and s.kind == "defer":
                return self.deferred(s, stmts[i + 1:])
            nxt = stmts[i + 1] if i + 1 < len(stmts) else None
            lock = self.locked(s, nxt)
            if lock:                                         # mu.Lock(); defer mu.Unlock()  is what `with` is for
                self.head(f"with {lock}:", s.span)
                return self.block(stmts[i + 2:], s.span)
            if i and isinstance(s, (ir.Function, ir.Class)) and self.lines and self.lines[-1][0]:
                self.lines.append(("", s.span[0], s.span[0]))
            if isinstance(s, ir.Function) and s.owner and self.indent == 0 and len(stmts) > 1:
                if s.owner != last:
                    self.head(f"class {ident(s.owner)}:  # this type starts in another file", s.span)
                self.indent += 1
                self.function(s, True)
                self.indent -= 1
                last = s.owner
            elif isinstance(s, ir.Function):
                self.function(s, method or bool(s.owner))
            else:
                self.stmt(s)

    def locked(self, s, nxt):
        a = s.x if isinstance(s, ir.ExprStmt) and isinstance(s.x, ir.Call) else None
        b = nxt.x if isinstance(nxt, ir.Later) and nxt.kind == "defer" and isinstance(nxt.x, ir.Call) else None
        if a is None or b is None or not isinstance(a.fn, ir.Attr) or not isinstance(b.fn, ir.Attr) or (a.fn.name, b.fn.name) not in (("Lock", "Unlock"), ("RLock", "RUnlock")):
            return ""
        return self.e(a.fn.obj) if ir.dotted(a.fn.obj) and ir.dotted(a.fn.obj) == ir.dotted(b.fn.obj) else ""

    def deferred(self, s, rest):
        """defer f(); ...  ->  try: ... finally: f()"""
        x = s.x
        steps = x.fn.fn.body if isinstance(x, ir.Call) and isinstance(x.fn, ir.Lambda) and not x.args else [ir.ExprStmt(s.span, x)]
        if not rest:
            return self.stmts(steps)
        self.head("try:", s.span)
        self.block(rest)
        caught = self.recovered(steps)
        if caught:
            name, body, sp = caught
            self.head(f"except Exception as {ident(name)}:", sp)
            return self.block(body, s.span)
        self.head("finally:", s.span)
        self.block(steps, s.span)

    @staticmethod
    def recovered(steps):
        """defer func() { if r := recover(); r != nil { ... } }()"""
        b = steps[0].body if len(steps) == 1 and isinstance(steps[0], ir.Block) else steps
        if len(b) == 2 and isinstance(b[0], ir.Assign) and isinstance(b[0].value, ir.Call) and ir.dotted(b[0].value.fn) == "recover" and isinstance(b[1], ir.If) and isinstance(b[0].targets[0], ir.Name):
            return b[0].targets[0].id, b[1].body, b[0].span
        return None

    def s_Later(self, s):
        x = s.x
        if s.kind == "defer" or not isinstance(x, ir.Call):
            return self.emit(self.e(x), s.span)
        fn = self.x_Lambda(x.fn, "in_background")[0] if isinstance(x.fn, ir.Lambda) else self.e(x.fn)
        args = [self.e(a) for a in x.args]
        self.emit(f"Thread(target={fn}" + (f", args=({', '.join(args)}{',' if len(args) == 1 else ''})" if args else "") + ").start()", s.span)

    def s_Class(self, c):
        methods = self.extra.get(c.name, [])
        if c.kind == "type" and not methods:
            t = self.t(c.bases[0].id) if c.bases and isinstance(c.bases[0], ir.Name) else self.e(c.bases[0]) if c.bases else ""
            return self.emit(f"{ident(c.name)} = {t or 'Any'}", c.span)
        bases = [self.e(b) if isinstance(b, ir.Attr) else self.t(b.id) or ident(b.id) for b in c.bases if isinstance(b, (ir.Name, ir.Attr))]
        own = {b.name if isinstance(b, ir.Attr) else getattr(b, "id", "") for b in c.bases}
        if c.kind == "interface":
            bases.append("Protocol")
        elif c.kind == "struct":
            self.head("@dataclass", c.span)
        self.head(f"class {ident(c.name)}{'(' + ', '.join(bases) + ')' if bases else ''}:", c.span)
        self.indent += 1
        n = len(self.lines)
        if c.doc:
            self.docstring(c.doc, c.span)
        for m in c.body:
            if isinstance(m, ir.Function):                     # what an interface asks for
                blank = [p for p in m.params if p.name == "_"]
                m = replace(m, params=[replace(p, target=ir.Name(p.target.span, f"_{blank.index(p) + 1}")) if p in blank and len(blank) > 1 else p for p in m.params])
                ps = ", ".join(["self", *self.params(m)])
                ret = self.returns(m)
                self.emit(f"def {ident(m.name)}({ps}){' -> ' + ret if ret else ''}: ...", m.span)
            elif isinstance(m, ir.Assign) and not (len(m.targets) == 1 and getattr(m.targets[0], "id", "") in own):
                typ = self.t(m.type) or "Any"
                z = self.zero(m.type, field=True)
                for t in m.targets:
                    self.emit(f"{self.e(t)}: {typ}{' | None' if z == 'None' and typ != 'Any' else ''} = {z}", m.span)
        for f in methods:
            if len(self.lines) > n:
                self.lines.append(("", f.span[0], f.span[0]))
            self.function(f, True)
        if len(self.lines) == n:
            self.emit("pass", c.span)
        self.indent -= 1

    def function(self, fn, method=False, name=""):
        saved, around, self.around = self.me, self.around, []
        me = {p.name for p in fn.params if p.kind == "self"}
        self.me = (self.me | me) - {p.name for p in fn.params if p.kind != "self"}
        blanks = [p for p in fn.params if p.name == "_" and p.kind != "self"]
        ps = [replace(p, target=ir.Name(p.target.span, f"_{blanks.index(p) + 1}")) if p in blanks and len(blanks) > 1 else p for p in fn.params if p.kind != "self"]
        super().function(replace(fn, params=ps, role="" if fn.role == "method" else fn.role), method or bool(me), name)
        self.me, self.around = saved, around

    def s_Assign(self, s):
        t, v = s.targets[0], s.value
        if isinstance(t, ir.Name) and t.id in ("None", "True", "False"):
            t = ir.Name(t.span, t.id + "_")
            s = replace(s, targets=[t])
        if v is None:
            z, typ = self.zero(s.type), self.t(s.type)
            names = " = ".join(self.e(x) for x in s.targets)
            return self.emit(f"{names}: {typ} = {z}" if typ and len(s.targets) == 1 and z in ("[]", "{}", "None") and s.decl != "result" else f"{names} = {z}", s.span)
        if isinstance(v, ir.Call) and ir.dotted(v.fn) == "append" and v.args and s.op == "=" and self.e(v.args[0]) == self.e(t):
            o, more = self.e(t, P_POST), v.args[1:]
            if len(more) == 1:
                return self.emit(f"{o}.extend({self.e(more[0].x)})" if isinstance(more[0], ir.Spread) else f"{o}.append({self.e(more[0])})", s.span)
            if more:
                return self.emit(f"{o} += [{', '.join(self.e(a) for a in more)}]", s.span)
        if isinstance(t, ir.TupleLit) and len(t.items) == 2 and s.op == "=":
            a, b = (self.e(x) for x in t.items)
            if isinstance(v, ir.Index):                          # v, ok := m[k]
                o, k = self.e(v.obj, P_POST), self.e(v.index)
                has = f"{self.e(v.index, P_CMP + 1)} in {self.e(v.obj, P_CMP + 1)}"
                return self.emit(f"{b} = {has}" if a == "_" else f"{a}, {b} = {o}.get({k}), {has}", s.span)
            if isinstance(v, ir.Cast):                           # n, ok := x.(int)
                o, is_ = self.e(v.x), f"isinstance({self.e(v.x)}, {self.t(v.type) or 'object'})"
                return self.emit(f"{b} = {is_}" if a == "_" else f"{a}, {b} = {o}, {is_}", s.span)
            if isinstance(v, ir.Unary) and v.op == "<-":
                return self.emit(f"{a}, {b} = receive({self.e(v.x)})  # {b} is False once the channel is closed", s.span)
        if isinstance(t, ir.Unary) and t.op == "*":
            to = t.x
            while isinstance(to, ir.Cast):
                to = to.x
            return self.emit(f"{self.e(to)} {s.op} {self.e(v)}  # written to what {self.e(to)} points at, so the caller sees it too", s.span)
        if isinstance(t, ir.TupleLit) and not isinstance(v, ir.TupleLit) or isinstance(v, ir.TupleLit):
            left = ", ".join(self.e(x) for x in t.items) if isinstance(t, ir.TupleLit) else self.e(t)
            right = ", ".join(self.e(x, P_TERNARY) for x in v.items) if isinstance(v, ir.TupleLit) else self.e(v)
            return self.emit(f"{left} {s.op} {right}", s.span)
        if s.op in ("<<=", ">>=") or s.op == "/=" and isinstance(v, ir.Const) and v.type == "int":
            return self.emit(f"{self.e(t)} {'//=' if s.op == '/=' else s.op} {self.e(v)}", s.span)
        super().s_Assign(s)

    def s_ExprStmt(self, s):
        x = s.x
        if isinstance(x, ir.Binary) and x.op == "<-":
            return self.emit(f"{self.e(x.left, P_POST)}.put({self.e(x.right)})", s.span)
        if isinstance(x, ir.Call):
            d, a = ir.dotted(x.fn), x.args
            if d == "copy" and len(a) == 2:
                return self.emit(f"{self.e(a[0], P_POST)}[:] = {self.e(a[1])}", s.span)
            if d in ("sort.Slice", "sort.SliceStable") and len(a) == 2:
                return self.emit(self.sorted_by(a[0], a[1]), s.span)
            m = re.fullmatch(r"(assert|require)\.(\w+?)f?", d)
            how = CHECKS.get(m[2]) if m and m[1] not in self.locals else None
            if how and len(a) > 1 and f"{{{len(a)}" not in how and not any(f"{{{i}" in how for i in range(len(a), 9)):
                return self.emit("assert " + self.filled("=" + how, a)[0], s.span)       # testify
        self.emit(self.e(x), s.span)

    def sorted_by(self, xs, less):
        """sort.Slice(xs, func(i, j int) bool { return xs[i].n < xs[j].n })  ->  xs.sort(key=lambda x: x.n)"""
        o, fn = self.e(xs, P_POST), less.fn if isinstance(less, ir.Lambda) else None
        b = fn.body[0].x if fn is not None and len(fn.body) == 1 and isinstance(fn.body[0], ir.Return) else None
        if isinstance(b, ir.Binary) and b.op in ("<", ">") and len(fn.params) == 2:
            i, j = (ident(p.name) for p in fn.params)
            l, r = self.e(b.left).replace(f"{o}[{i}]", "x"), self.e(b.right).replace(f"{o}[{j}]", "x")
            if l == r and not re.search(rf"\b{i}\b", l):
                opts = ([] if l == "x" else [f"key=lambda x: {l}"]) + (["reverse=True"] if b.op == ">" else [])
                return f"{o}.sort({', '.join(opts)})"
        return f"sort_by({o}, less={self.e(less)})"

    def s_Raise(self, s):
        x, d = s.x, ir.dotted(s.x.fn) if isinstance(s.x, ir.Call) else ""
        a = x.args if d else []
        if d == "os.Exit":
            return self.emit(f"sys.exit({self.e(a[0]) if a else ''})", s.span)
        said = self.said(a) if d.endswith("f") else ", ".join(self.e(i) for i in a)
        if d.startswith("log."):
            return self.emit(f"sys.exit({said})", s.span)
        if d[:2] in ("t.", "b."):
            return self.emit(f"pytest.{'skip' if 'Skip' in d else 'fail'}({said})", s.span)
        self.emit(f"raise Exception({said})" if d == "panic" and a else f"raise {self.e(x)}", s.span)

    def s_Return(self, s):
        if isinstance(s.x, ir.TupleLit):
            return self.emit(f"return {', '.join(self.e(i, P_TERNARY) for i in s.x.items)}", s.span)
        super().s_Return(s)

    def s_Jump(self, s):
        if s.kind in ("break", "continue") and s.label:
            near = bool(self.around) and self.around[-1] == s.label
            return self.emit(s.kind if near else f"{s.kind}  # of the loop `{s.label}`, further out: Python needs a flag or a function for this", s.span)
        if s.kind == "fallthrough":
            return self.emit("pass  # and on into the next case", s.span)
        super().s_Jump(s)

    def s_Loop(self, s):
        self.around.append(s.label)
        if s.kind != "each":
            super().s_Loop(s)
        else:
            two = isinstance(s.target, ir.TupleLit)
            names = ", ".join(self.e(x, P_TERNARY) for x in s.target.items) if two else self.e(s.target)
            it, post = self.e(s.iter), self.e(s.iter, P_POST)
            over = {"numbered": f"enumerate({it})", "pairs": f"{post}.items()", "values": f"{post}.values()", "places": f"range(len({it}))", "times": f"range({it})", "channel": f"until_closed({it})"}.get(s.over, it)
            self.head(f"for {names} in {over}:", s.span)
            self.block(s.body, s.span)
        self.around.pop()

    def s_Switch(self, s):
        if s.subject is not None:
            return super().s_Switch(replace(s, cases=[replace(c, body=without_break(c.body)) for c in s.cases]))
        chans, rows, rest = [], [], None                             # select
        for c in s.cases:
            body = without_break(c.body)
            if not c.tests:
                rest = (body, c.span)
                continue
            t, names = c.tests[0], ""
            if isinstance(t, ir.Match):
                names = ", ".join(self.e(x) for x in t.pattern.items) if isinstance(t.pattern, ir.TupleLit) else self.e(t.pattern)
                t = t.x
            ch = self.e(t.x) if isinstance(t, ir.Unary) and t.op == "<-" else f"{self.e(t.left)}" if isinstance(t, ir.Binary) and t.op == "<-" else self.e(t)
            sent = self.e(t.right) if isinstance(t, ir.Binary) and t.op == "<-" else ""
            chans.append(f"sending({ch}, {sent})" if sent else ch)
            rows.append((names, body, c.span))
        self.head(f"which, value = {self.wait}first_ready({', '.join(chans)}{', wait=False' if rest is not None else ''})", s.span)
        for i, (names, body, sp) in enumerate(rows):
            self.head(f"{'elif' if i else 'if'} which == {i}:", sp)
            self.indent += 1
            if names:
                self.head(f"{names} = value", sp)
            n = len(self.lines)
            self.stmts(body)
            self.flush()
            if len(self.lines) == n and not names:
                self.emit("pass", sp)
            self.indent -= 1
        if rest is not None and (rest[0] or not rows):
            self.head("else:", rest[1])
            self.block(rest[0], rest[1])

    def s_Import(self, s):
        path = s.module
        if path in NO_IMPORT:
            return None
        if path in IMPORTS:
            return self.emit(IMPORTS[path], s.span)
        last = path.split("/")[-1]
        name = s.whole or last
        if any(n == "*" for n, _, _ in s.names):
            return self.emit(f"from {ident(last)} import *  # {path}", s.span)
        self.emit(f"import {ident(re.sub(r'\W', '_', name))}" + (f"  # {path}" if path != name else ""), s.span)

    # ------------------------------------------------------------- expressions

    def x_Name(self, x):
        if x.id in self.me:
            return "self", P_POST
        if x.id in ("None", "True", "False"):
            return x.id + "_", P_POST
        if x.id not in self.locals:
            if x.id == "struct":
                return "SimpleNamespace", P_POST
            if x.id in BASIC:
                return BASIC[x.id], P_POST
        return super().x_Name(x)

    def x_Const(self, x):
        return (self.t(x.value) or "object", P_POST) if x.type == "type" else super().x_Const(x)

    def x_Attr(self, x):
        d = ir.dotted(x)
        if d in NAMES:
            return NAMES[d], P_POST
        if d in UNITS:
            return f"timedelta({UNITS[d]}=1)", P_POST
        return f"{self.e(x.obj, P_POST)}.{ident(x.name)}{'_' if x.name in ('None', 'True', 'False') else ''}", P_POST

    def x_Unary(self, x):
        if x.op == "<-":
            return f"{self.e(x.x, P_POST)}.get()", P_POST
        if x.op in ("&", "*"):                                # every Python name already is a pointer
            return getattr(self, "x_" + type(x.x).__name__, lambda n: (self.e(n), P_POST))(x.x)
        return super().x_Unary(x)

    def x_Binary(self, x):
        if x.op == "*":
            for p, q in ((x.left, x.right), (x.right, x.left)):
                if ir.dotted(q) in UNITS:                     # 5 * time.Second
                    n = p.x if isinstance(p, ir.Cast) else p
                    return f"timedelta({UNITS[ir.dotted(q)]}={self.e(n)})", P_POST
        if x.op == "/" and x.whole:
            return f"{self.e(x.left, P_MUL)} // {self.e(x.right, P_MUL + 1)}", P_MUL
        return super().x_Binary(x)

    def x_Cast(self, x):
        inner = getattr(self, "x_" + type(x.x).__name__, lambda n: (self.e(n), P_POST))
        if x.x.span[:2] == x.span[:2]:                        # x.(T) only claims something, T(x) changes it
            return inner(x.x)
        v, t = self.e(x.x), self.t(x.type)
        if x.type == "[]byte":
            return f"{self.e(x.x, P_POST)}.encode()", P_POST
        if x.type == "[]rune":
            return f"list({v})", P_POST
        return f"{re.sub(r'\[.*', '', t) or 'convert'}({v})", P_POST

    def x_Lambda(self, x, name=""):
        fn = x.fn
        if len(fn.body) == 1 and isinstance(fn.body[0], ir.Return) and fn.body[0].x is not None and not isinstance(fn.body[0].x, ir.TupleLit) and not fn.is_expr:
            saved = self.me
            self.me = self.me - {p.name for p in fn.params}
            t, p = super().x_Lambda(replace(x, fn=replace(fn, is_expr=True)), name)
            self.me = saved
            return t, p
        return super().x_Lambda(x, name)

    def said(self, args):
        """A format and what goes into it, as an f-string."""
        fmt = whole_text(args[0]) if args else None
        if fmt is None:
            return self.e(args[0]) if len(args) == 1 else f"{self.e(args[0], P_MUL)} % " + (f"tuple({self.e(args[1].x)})" if len(args) == 2 and isinstance(args[1], ir.Spread) else f"({', '.join(self.e(a) for a in args[1:])}{',' * (len(args) == 2)})") if args else ""
        fmt, left, given, parts, i = fmt.rstrip("\n"), list(args[1:]), list(args[1:]), [], 0
        for m in re.finditer(r"%([-+# 0]*)(\*|\d+)?(?:\.(\d+))?(?:\[(\d+)\])?([a-zA-Z%])", fmt):
            parts.append(fmt[i:m.start()])
            i = m.end()
            verb = m[5]
            if m[4]:                                             # %[2]s: the second value
                left = given[int(m[4]) - 1:]
            if verb == "%":
                parts.append("%")
            elif left:
                v = left.pop(0)
                width = ("<" if "-" in m[1] else "0" if "0" in m[1] else ">" if m[2] and verb in "svq" else "") + m[2] if m[2] and m[2] != "*" else ""
                spec = width + (f".{m[3]}f" if m[3] and verb in "fg" else verb if verb in "xXobe" else "")
                how = ("!r" if verb == "q" else "") + (":" + spec if spec else "")
                if verb == "T":
                    v = ir.Call(v.span, ir.Name(v.span, "type"), [v], [])
                parts.append(ir.Cast(v.span, v, "format" + how) if how else v)
        from ..frontends.python import merge_text
        parts = merge_text([*parts, fmt[i:]])
        return quote("".join(parts)) if all(isinstance(p, str) for p in parts) else self.x_Template(ir.Template(ir.NOSPAN, parts))[0]

    def idiom(self, x):
        e, a, n, d = self.e, x.args, len(x.args), ir.dotted(x.fn)
        if x.is_new:
            if d == "struct" and not a and not x.kwargs:
                return "None"
            return None
        if isinstance(x.fn, ir.Attr) and isinstance(x.fn.obj, ir.Call) and n == 1:            # json.NewEncoder(w).Encode(v)
            o = x.fn.obj
            if ir.dotted(o.fn) == "json.NewEncoder" and x.fn.name == "Encode" and o.args:
                return f"{e(o.args[0], P_POST)}.write(json.dumps({e(a[0])}))"
        if d.split(".")[0] in self.locals:
            d = ""
        if d == "make":
            room = e(a[1]) if n > 1 else "1"
            return f"Queue({room})"
        if d in ("fmt.Println", "fmt.Print", "print", "println", "log.Println", "log.Print"):
            return self.call_text("print", [e(i) for i in a])
        if d in ("fmt.Printf", "log.Printf"):
            end = "" if d[0] == "l" or a and isinstance(a[0], ir.Const) and str(a[0].value).endswith("\n") else ', end=""'
            return f"print({self.said(a)}{end})"
        if d == "fmt.Sprintf":
            return self.said(a)
        if d == "fmt.Errorf":
            return f"Exception({self.said(a)})"
        if d in ("fmt.Fprintf", "fmt.Fprintln", "fmt.Fprint") and n > 1:
            what = self.said(a[1:]) if d.endswith("f") else ", ".join(e(i) for i in a[1:])
            return f"print({what}, file={e(a[0])})"
        if d == "append" and n:
            parts = [f"*{e(a[0], P_POST)}", *(e(i) for i in a[1:])]
            return f"[{', '.join(parts)}]"
        if d == "len" and n == 1:
            return f"len({e(a[0])})"
        if d == "strings.Replace" and n == 4:
            return f"{e(a[0], P_POST)}.replace({e(a[1])}, {e(a[2])}{'' if e(a[3]) == '-1' else ', ' + e(a[3])})"
        if d == "time.Sleep" and n == 1:
            t = e(a[0])
            m = re.fullmatch(r"timedelta\((\w+)=([^=()]+)\)", t)
            return f"time.sleep({m[2]}{' / 1000' if m[1] == 'milliseconds' else ''})" if m and m[1] in ("seconds", "milliseconds") else f"time.sleep(({t}).total_seconds())"
        if d in CALLS:
            return self.filled(CALLS[d], a)
        if isinstance(x.fn, ir.Attr) and d not in CALLS:
            o, name = x.fn.obj, x.fn.name
            if name == "Error" and not a:
                return f"str({e(o)})"
            if name in ("Lock", "RLock") and not a:
                return f"{e(o, P_POST)}.acquire()"
            if name in ("Unlock", "RUnlock") and not a:
                return f"{e(o, P_POST)}.release()"
        return None

    def filled(self, how, a):
        prec = {"=": P_CMP, "*": P_MUL, "+": P_ADD}.get(how[0], P_POST)
        if how.startswith("**"):
            how, prec = how[2:], P_POW
        elif prec != P_POST:
            how = how[1:]
        need = [int(x) for x in re.findall(r"\{(\d)", how)]
        if need and max(need) >= len(a):
            return None
        near = {".": P_POST, "=": P_CMP + 1, "*": P_MUL + 1, "+": P_ADD + 1, "": 0}
        t = re.sub(r"\{(\d)([.=*+]?)\}", lambda m: self.e(a[int(m[1])], near[m[2]]), how)
        return (t.replace("{*}", ", ".join(self.e(i) for i in a)) if "{*}" in t else t), prec


CHECKS = {"Equal": "{2=} == {1=}", "EqualValues": "{2=} == {1=}", "NotEqual": "{2=} != {1=}", "NoError": "{1=} is None", "Error": "{1=} is not None", "True": "{1}", "False": "not {1=}", "Nil": "{1=} is None",
          "NotNil": "{1=} is not None", "Len": "len({1}) == {2=}", "Contains": "{2=} in {1=}", "NotContains": "{2=} not in {1=}", "Empty": "not {1=}", "NotEmpty": "{1}", "Greater": "{1=} > {2=}", "Less": "{1=} < {2=}"}


def without_break(body: list) -> list:
    """Python leaves a `match` or a chain of ifs by itself. `if done { break }; rest` becomes `if done: pass, else: rest`."""
    out = []
    for i, s in enumerate(body):
        if isinstance(s, ir.Jump) and s.kind == "break" and not s.label:
            break
        if isinstance(s, ir.If) and any(leaves(b) for b in (s.body, s.orelse)):
            rest = body[i + 1:]
            a = without_break(s.body if leaves(s.body) else [*s.body, *rest])
            b = without_break(s.orelse if leaves(s.orelse) else [*s.orelse, *rest])
            out.append(replace(s, body=a, orelse=b) if a or not b else replace(s, test=ir.Unary(s.test.span, "not", s.test), body=b, orelse=[]))
            break
        if isinstance(s, ir.Block):
            s = replace(s, body=without_break(s.body))
        out.append(s)
    return out


def leaves(body: list) -> bool:
    """Is there a `break` at the end of this, or in an if inside it?"""
    return any(isinstance(s, ir.Jump) and s.kind == "break" and not s.label or isinstance(s, ir.If) and (leaves(s.body) or leaves(s.orelse)) for s in body)


def split(t: str) -> list:
    """At the commas that are not inside brackets."""
    out, depth, cur = [], 0, ""
    for c in t:
        depth += (c in "([{") - (c in ")]}")
        if c == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += c
    return [x for x in [*out, cur.strip()] if x]


def cut(t: str) -> tuple:
    """[K]V -> K, V"""
    depth = 0
    for i, c in enumerate(t):
        depth += (c == "[") - (c == "]")
        if depth == 0:
            return t[1:i], t[i + 1:]
    return t, ""



def whole_text(e) -> str | None:
    """A text written in one piece or in several with + between them."""
    if isinstance(e, ir.Const) and isinstance(e.value, str):
        return e.value
    if isinstance(e, ir.Binary) and e.op == "+":
        a, b = whole_text(e.left), whole_text(e.right)
        return a + b if a is not None and b is not None else None
    return None
