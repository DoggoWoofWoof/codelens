"""IR -> readable Python. A compiler back end whose only goal is that *you* understand the result.

It prefers the line you would write yourself in Python (a comprehension for .filter().map(), range() for
a counting loop) over a literal transcription. Every output line remembers which source lines it came
from, so hovering one side highlights the other.
"""
from __future__ import annotations

import keyword
import re

from .. import ir

P_TERNARY, P_OR, P_AND, P_NOT, P_CMP, P_BOR, P_XOR, P_BAND, P_SHIFT, P_ADD, P_MUL, P_UNARY, P_POW, P_AWAIT, P_POST = range(1, 16)
PREC = {"or": P_OR, "and": P_AND, "==": P_CMP, "!=": P_CMP, "<": P_CMP, ">": P_CMP, "<=": P_CMP, ">=": P_CMP, "in": P_CMP,
        "not in": P_CMP, "is": P_CMP, "is not": P_CMP, "|": P_BOR, "^": P_XOR, "&": P_BAND, "<<": P_SHIFT, ">>": P_SHIFT,
        ">>>": P_SHIFT, "+": P_ADD, "-": P_ADD, "*": P_MUL, "/": P_MUL, "//": P_MUL, "%": P_MUL, "@": P_MUL, "**": P_POW}
WIDTH = 100
INTS = {"int", "long", "short", "size_t", "unsigned", "byte", "char", "unsigned int", "long long", "uint32_t", "int32_t", "uint8_t", "int64_t", "Integer", "Long"}

RENAME_METHOD = {"toUpperCase": "upper", "toLowerCase": "lower", "trim": "strip", "trimStart": "lstrip", "trimEnd": "rstrip",
                 "startsWith": "startswith", "endsWith": "endswith", "replaceAll": "replace", "addAll": "extend", "toLocaleUpperCase": "upper"}
MATH = {"floor": "math.floor", "ceil": "math.ceil", "sqrt": "math.sqrt", "log": "math.log", "sin": "math.sin", "cos": "math.cos",
        "exp": "math.exp", "max": "max", "min": "min", "abs": "abs", "round": "round", "random": "random.random", "trunc": "int"}
TYPES = {"string": "str", "number": "float", "boolean": "bool", "any": "Any", "unknown": "Any", "void": "None", "null": "None",
         "undefined": "None", "String": "str", "Integer": "int", "Boolean": "bool", "Double": "float", "double": "float", "long": "int",
         "char": "str", "char*": "str", "object": "dict", "Object": "Any", "float": "float", "int": "int", "short": "int", "never": "Never",
         "Long": "int", "Date": "datetime", "size_t": "int", "unsigned int": "int", "JSX.Element": "Element"}
EXC = {"Error": "Exception", "TypeError": "TypeError", "RangeError": "ValueError", "SyntaxError": "SyntaxError",
       "IllegalArgumentException": "ValueError", "RuntimeException": "RuntimeError", "NullPointerException": "TypeError",
       "IllegalStateException": "RuntimeError", "IOException": "OSError"}


def to_python(node, lang: str, owner: ir.Class | None = None) -> list:
    """[(text, first source line, last source line)] for a function, class or list of statements."""
    p = printer(lang)
    if owner is not None:
        p.enter_class(owner)
    p.stmts(node if isinstance(node, list) else [node], method=owner is not None or bool(getattr(node, "owner", "")))
    p.flush()
    return [(t.replace(chr(0), " "), a, b) for t, a, b in p.lines]


def printer(lang: str) -> Printer:
    if lang == "go":
        from .python_go import GoPrinter
        return GoPrinter(lang)
    if lang == "rust":
        from .python_rust import RustPrinter
        return RustPrinter(lang)
    return Printer(lang)


def type_name(t: str) -> str:
    t = t.strip().lstrip(":").strip()
    if "=>" in t and not t.startswith("{"):
        return "Callable"
    if not t or len(t) > 60 or "{" in t:
        return ""
    if t == "char[]":
        return "str"
    t = re.sub(r"\b(readonly|final|const|struct)\s+", "", t)
    if t in TYPES:
        return TYPES[t]
    parts = [x.strip() for x in t.split("|") if x.strip()]
    if len(parts) > 1 and "<" not in t:
        out = []
        for x in parts:
            x = type_name(x) if not re.fullmatch(r"""["'].*["']""", x) else f"Literal[{x}]"
            if not x:
                return ""
            if x not in out:
                out.append(x)
        return " | ".join(sorted(out, key=lambda x: x == "None"))
    if t.endswith("[]"):
        inner = type_name(t[:-2])
        return f"list[{inner}]" if inner else "list"
    m = re.fullmatch(r"([\w.]+)<(.*)>", t)
    if m:
        head = {"Array": "list", "List": "list", "ArrayList": "list", "Record": "dict", "Map": "dict", "HashMap": "dict", "Set": "set",
                "Promise": "Awaitable", "Optional": "Optional", "Collection": "list"}.get(m[1], m[1])
        depth, cur, args = 0, "", []
        for c in m[2]:
            depth += (c in "<([") - (c in ">)]")
            if c == "," and depth == 0:
                args.append(cur)
                cur = ""
            else:
                cur += c
        args = [type_name(a) for a in [*args, cur] if a.strip()]
        return f"{head}[{', '.join(args)}]" if args and all(args) else head
    t = t.rstrip("*& ")
    return TYPES.get(t, t) if re.fullmatch(r"[\w.]+", t) else ""


def ident(name: str) -> str:
    if name == "(anonymous)":
        return "Anonymous"
    name = name.replace("$", "S_").replace("#", "_")
    return name + "_" if keyword.iskeyword(name) and name not in ("None", "True", "False") else name.replace("!", "")


class Printer:
    def __init__(self, lang):
        self.lang, self.js = lang, lang in ("javascript", "typescript")
        self.lines: list = []
        self.indent = 0
        self.hoisted: list = []          # block-bodied lambdas, printed as defs before the statement that uses them
        self.after: list = []            # i++ used as a value: the increment happens afterwards
        self.members: set = set()        # java: names that need self.
        self.locals: set = set()
        self.ints: set = set()
        self.fnames: dict = {}
        self.in_method = False

    def t(self, text):
        return type_name(text)

    def returns(self, fn):
        return self.t(fn.returns)

    # ------------------------------------------------------------------ output

    def flush(self):
        h, self.hoisted = self.hoisted, []
        for text, a, b in h:
            self.lines.append((text, a, b))

    def emit(self, text, span):
        self.flush()
        pad = "    " * self.indent
        for ln in text.split("\n"):
            self.lines.append((pad + ln if ln else "", span[0], span[2]))
        a, self.after = self.after, []
        for t in a:
            self.lines.append((pad + t, span[0], span[2]))

    def head(self, text, span):
        """First line of a compound statement: only its own line is the source."""
        self.emit(text, (span[0], 0, span[0], 0))

    def block(self, stmts, span=None):
        self.indent += 1
        n = len(self.lines)
        self.stmts(stmts)
        self.flush()
        if len(self.lines) == n:
            self.emit("pass", span or (stmts[0].span if stmts else (0, 0, 0, 0)))
        self.indent -= 1

    def stmts(self, stmts, method=False):
        for i, s in enumerate(stmts):
            if i and isinstance(s, (ir.Function, ir.Class)) and self.lines and self.lines[-1][0]:
                self.lines.append(("", s.span[0], s.span[0]))
            if isinstance(s, ir.Function):
                self.function(s, method or bool(s.role and s.role != "static"))
            else:
                self.stmt(s)

    # -------------------------------------------------------------- statements

    def stmt(self, s):
        m = getattr(self, "s_" + type(s).__name__, None)
        if m:
            m(s)
        else:
            self.emit(self.e(s), s.span)

    def enter_class(self, c):
        self.members = set()
        if self.lang == "java":
            for x in c.body:
                if isinstance(x, ir.Function):
                    self.members.add(x.name)
                elif isinstance(x, ir.Assign):
                    self.members |= {n.id for t in x.targets for n in ir.target_names(t)}

    def s_Class(self, c):
        for d in c.decorators:
            self.head("@" + self.e(d), d.span)
        bases = [self.e(b) for b in c.bases]
        if c.kind in ("interface", "type"):
            bases = ["TypedDict"] if self.js else ["Protocol"]
        elif c.kind == "enum":
            bases = ["Enum"]
        elif c.kind == "struct":
            self.head("@dataclass", c.span)
        self.head(f"class {ident(c.name)}{'(' + ', '.join(bases) + ')' if bases else ''}:", c.span)
        saved = self.members
        self.enter_class(c)
        self.indent += 1
        if c.doc:
            self.docstring(c.doc, c.span)
        for i, s in enumerate(c.body):
            if isinstance(s, ir.Assign) and c.kind == "enum" and s.value is None:
                self.emit(f"{ident(s.targets[0].id)} = auto()", s.span)
            elif isinstance(s, ir.Function):
                if i:
                    self.lines.append(("", s.span[0], s.span[0]))
                self.function(s, s.role != "static")
            else:
                self.members, m = set(), self.members
                self.stmt(s)
                self.members = m
        if not c.body:
            self.emit("pass", c.span)
        self.indent -= 1
        self.members = saved

    def docstring(self, doc, span):
        doc = doc.replace("\\", "\\\\").replace('"""', "'''")
        doc += " " * doc.endswith('"')
        lines = doc.split("\n")
        self.head('"""' + (lines[0] if len(lines) == 1 else "\n".join(lines) + "\n") + '"""', (span[0], 0, span[0], 0))

    def params(self, fn, typed=True):
        for p in fn.params:
            self.locals |= {n.id for n in ir.target_names(p.target)}
        out, star, defaulted = [], False, False
        for p in fn.params:
            if isinstance(p.target, ir.DictPat):
                # f({a, b = 1}) is how JavaScript spells keyword arguments
                if not star and len(p.target.items) + bool(p.target.rest) > 0:
                    out.append("*")
                    star = True
                for key, t in p.target.items:
                    d = None
                    if isinstance(t, ir.DefaultPat):
                        t, d = t.target, t.default
                    nm = ident(t.id) if isinstance(t, ir.Name) else ident(key)
                    out.append(nm + (f"={self.e(d)}" if d is not None else ""))
                if p.target.rest is not None:
                    out.append("**" + self.e(p.target.rest))
                continue
            name = self.e(p.target) if not isinstance(p.target, (ir.TupleLit, ir.ListLit)) else "pair"
            if isinstance(p.target, ir.Name):
                self.locals.add(p.target.id)
                if p.type.rstrip("*[]") in INTS:
                    self.ints.add(p.target.id)
            typ = self.t(p.type) if typed else ""
            if p.kind == "kwonly" and not star:
                out.append("*")
            star = star or p.kind in ("kwonly", "star")
            t = ("*" if p.kind == "star" else "**" if p.kind == "starstar" else "") + name + (f": {typ}" if typ else "")
            if p.default is not None:
                t += (" = " if typ else "=") + self.e(p.default)
                defaulted = True
            elif defaulted and not p.kind:
                t += " = None"
            out.append(t)
        return [t for t in out if not t.startswith("**")] + [t for t in out if t.startswith("**")]

    def function(self, fn, method=False, name=""):
        saved = self.locals, self.ints
        self.locals, self.ints = set(self.locals), set(self.ints)
        for d in fn.decorators:
            self.head("@" + self.e(d), d.span)
        if fn.role == "static":
            self.head("@staticmethod", fn.span)
        elif fn.role == "getter":
            self.head("@property", fn.span)
        elif fn.role == "setter":
            self.head(f"@{ident(fn.name)}.setter", fn.span)
        for x in ir.walk(fn.body, into_functions=False):
            if isinstance(x, ir.Assign) and x.decl:
                for t in x.targets:
                    for n in ir.target_names(t):
                        self.locals.add(n.id)
                        if x.type in INTS:
                            self.ints.add(n.id)
        ps = self.params(fn)
        if method:
            ps.insert(0, "self")
            self.in_method = True
        nm = "__init__" if fn.role == "constructor" else ident(name or (fn.name if fn.name not in ("=>", "->", "lambda") else "callback"))
        ret = self.returns(fn) if fn.role != "constructor" else ""
        sig = f"{'async ' if fn.is_async else ''}def {nm}({', '.join(ps)}){' -> ' + ret if ret else ''}:"
        if len(sig) > WIDTH:
            inner = ",\n        ".join(ps)
            sig = f"{'async ' if fn.is_async else ''}def {nm}(\n        {inner},\n){' -> ' + ret if ret else ''}:"
        self.head(sig, fn.span)
        self.indent += 1
        if fn.doc and not name:
            self.docstring(fn.doc, fn.span)
        for p in fn.params:
            if isinstance(p.target, (ir.TupleLit, ir.ListLit)):
                self.emit(f"{self.e(p.target)} = pair", p.span)
        n = len(self.lines)
        self.stmts(fn.body)
        self.flush()
        if len(self.lines) == n:
            self.emit("pass", fn.span)
        self.indent -= 1
        self.locals, self.ints = saved

    def s_Function(self, fn):
        self.function(fn)

    def s_Assign(self, s):
        if s.value is None:
            typ = type_name(s.type)
            self.emit(f"{', '.join(self.e(t) for t in s.targets)}{': ' + typ if typ else ''}" + ("" if typ and (s.decl == "field" or not self.js) else " = None"), s.span)
            return
        t = s.targets[0]
        if isinstance(t, ir.DictPat):
            return self.unpack(t, s)
        op = {"&&=": "and", "||=": "or"}.get(s.op)
        if op:
            return self.emit(f"{self.e(t)} = {self.e(t)} {op} {self.e(s.value)}", s.span)
        if s.op == "??=":
            self.head(f"if {self.e(t)} is None:", s.span)
            self.indent += 1
            self.emit(f"{self.e(t)} = {self.e(s.value)}", s.span)
            self.indent -= 1
            return
        if isinstance(s.value, ir.Lambda) and isinstance(t, ir.Name):
            return self.function(s.value.fn, name=t.id)
        v = s.value
        if isinstance(v, ir.Call) and v.args and isinstance(v.args[0], ir.Lambda) and not v.args[0].fn.is_expr and isinstance(t, ir.Name) \
                and not isinstance(v.fn, ir.Attr) and not v.is_new:
            # const save = useCallback(() => {...}, [deps])  is a decorated function
            rest = ", ".join(self.e(a) for a in v.args[1:])
            self.head(f"@{self.e(v.fn)}" + (f"({rest})" if rest else ""), s.span)
            return self.function(v.args[0].fn, name=t.id)
        if self.lang == "c" and isinstance(s.value, ir.Call) and ir.dotted(s.value.fn) == "malloc":
            pass
        if self.js and isinstance(t, ir.Attr) and t.name == "length":       # xs.length = 0 empties the list
            return self.emit(f"del {self.e(t.obj, P_POST)}[{'' if self.e(s.value) == '0' else self.e(s.value)}:]", s.span)
        val = self.e(s.value)
        if isinstance(s.value, ir.Const) and s.value.value is None and s.type and type_name(s.type):
            return self.emit(f"{self.e(t)}: {type_name(s.type)} = None", s.span)
        self.emit(f"{' = '.join(self.e(x) for x in s.targets)} {s.op if s.op != '=' else '='} {val}", s.span)

    def unpack(self, t, s):
        simple = isinstance(s.value, (ir.Name, ir.Attr))
        src = self.e(s.value)
        one = len(t.items) == 1 and t.rest is None
        bound = {n.id for n in ir.target_names(t)}
        if not simple and not one or src in bound:
            tmp = next(n for n in ("result", "data", "obj", "source_obj", "source_obj_") if n not in bound)
            self.emit(f"{tmp} = {src}", s.span)
            src = tmp
        elif not simple and isinstance(s.value, (ir.Await, ir.Binary, ir.Ternary)):
            src = f"({src})"
        for key, x in t.items:
            got = f"{src}.{ident(key)}" if re.fullmatch(r"[\w$]+", key) else f"{src}[{key!r}]"
            if isinstance(x, ir.DefaultPat):
                got = f"{got} or {self.e(x.default, P_OR)}"
                x = x.target
            if isinstance(x, ir.DictPat):
                self.unpack(x, ir.Assign(s.span, [x], ir.Raw(s.span, got)))
            else:
                self.emit(f"{self.e(x)} = {got}", s.span)
        if t.rest is not None:
            self.emit(f"{self.e(t.rest)} = everything_else_in({src})", s.span)

    def s_ExprStmt(self, s):
        e = s.x
        x = e.x if isinstance(e, ir.Await) else e
        if isinstance(x, ir.Unary) and x.op == "delete":
            return self.emit(f"del {self.chain(x.x)[1]}", s.span)
        if isinstance(x, ir.Unary) and x.op == "void":
            return self.emit(self.e(x.x), s.span)
        if isinstance(x, ir.Binary) and x.op in ("and", "or") and isinstance(x.right, (ir.Call, ir.AssignExpr, ir.Await)):
            test = self.e(x.left) if x.op == "and" else f"not {self.e(x.left, P_NOT)}"
            self.head(f"if {test}:", s.span)
            return self.block([ir.ExprStmt(s.span, x.right)])
        if isinstance(x, ir.Ternary):
            return self.s_If(ir.If(s.span, x.test, [ir.ExprStmt(s.span, x.a)], [ir.ExprStmt(s.span, x.b)]))
        if isinstance(x, ir.AssignExpr):
            from ..frontends.base import CFamily
            for st in CFamily.as_assign(x, s.span):
                self.stmt(st)
            return
        if isinstance(x, ir.Call):
            name = x.fn.name if isinstance(x.fn, ir.Attr) else ""
            if name == "forEach" and x.args and isinstance(x.args[0], ir.Lambda) and isinstance(x.fn, ir.Attr):
                fn = x.args[0].fn
                self.head(f"for {self.loop_vars(fn, self.e(x.fn.obj))}:", s.span)
                return self.block(return_means_continue(fn.body), fn.span)
            if name == "sort" and isinstance(x.fn, ir.Attr) and not x.fn.optional:
                return self.emit(self.sort(x, in_place=True), s.span)
            if name in ("put", "set") and len(x.args) == 2 and self.lang == "java":
                return self.emit(f"{self.e(x.fn.obj, P_POST)}[{self.e(x.args[0])}] = {self.e(x.args[1])}", s.span)
            d = ir.dotted(x.fn)
            if self.lang == "c":
                if d in ("strcpy", "strncpy") and len(x.args) >= 2:
                    return self.emit(f"{self.e(x.args[0])} = {self.e(x.args[1])}", s.span)
                if d in ("strcat",) and len(x.args) == 2:
                    return self.emit(f"{self.e(x.args[0])} += {self.e(x.args[1])}", s.span)
                if d == "scanf" and len(x.args) >= 2:
                    ts = ", ".join(self.e(a.x if isinstance(a, ir.Unary) and a.op == "&" else a) for a in x.args[1:])
                    conv = "int" if "%d" in str(getattr(x.args[0], "value", "")) else "float" if "%f" in str(getattr(x.args[0], "value", "")) else "str"
                    return self.emit(f"{ts} = {conv}(input())" if len(x.args) == 2 else f"{ts} = map({conv}, input().split())", s.span)
                if d == "free":
                    return self.emit(f"del {self.e(x.args[0])}  # free(): Python does this by itself", s.span)
        self.emit(self.e(e), s.span)

    def s_If(self, s, kw="if"):
        self.head(f"{kw} {self.e(s.test)}:", s.span)
        self.block(s.body, s.span)
        if len(s.orelse) == 1 and isinstance(s.orelse[0], ir.If):
            n = len(self.hoisted)
            self.s_If(s.orelse[0], "elif")
            del self.hoisted[n:]
        elif s.orelse:
            self.head("else:", s.orelse[0].span)
            self.block(s.orelse)

    def s_Loop(self, s):
        a = "async " if s.is_async else ""
        if s.kind == "each":
            it = self.e(s.iter)
            if isinstance(s.target, ir.DictPat):             # for (const {a, b} of xs)
                self.head(f"{a}for item in {it}:", s.span)
                first = ir.Assign((s.span[0], 0, s.span[0], 0), [s.target], ir.Name(s.span, "item"), decl="const")
                self.block([first, *s.body], s.span)
            else:
                self.head(f"{a}for {self.e(s.target)} in {it}:", s.span)
                self.block(s.body, s.span)
        elif s.kind == "while":
            self.head(f"while {self.e(s.test)}:", s.span)
            self.block(s.body, s.span)
        elif s.kind == "dowhile":
            self.head("while True:", s.span)
            self.block(s.body, s.span)
            self.indent += 1
            self.emit(f"if not {self.e(s.test, P_NOT)}:", (s.span[2], 0, s.span[2], 0))
            self.emit("    break", (s.span[2], 0, s.span[2], 0))
            self.indent -= 1
        else:
            r = self.as_range(s)
            if r:
                self.head(f"for {r}:", s.span)
                self.block(s.body, s.span)
            else:
                for x in s.init:
                    self.stmt(x)
                self.head(f"while {self.e(s.test) if s.test is not None else 'True'}:", s.span)
                self.block([*s.body, *s.update], s.span)
        if s.orelse:
            self.head("else:", s.orelse[0].span)
            self.block(s.orelse)

    def as_range(self, s):
        """for (i = a; i < b; i += c) where the body never touches i  ->  i in range(a, b, c)"""
        if len(s.init) != 1 or len(s.update) != 1 or not isinstance(s.init[0], ir.Assign) or not isinstance(s.update[0], ir.Assign):
            return ""
        i0, up, t = s.init[0], s.update[0], s.test
        if not (isinstance(i0.targets[0], ir.Name) and isinstance(t, ir.Binary) and isinstance(t.left, ir.Name) and i0.value is not None):
            return ""
        v = i0.targets[0].id
        if t.left.id != v or ir.dotted(up.targets[0]) != v or up.op not in ("+=", "-=") or t.op not in ("<", "<=", ">", ">=", "!="):
            return ""
        for x in ir.walk(s.body):
            if isinstance(x, (ir.Assign, ir.AssignExpr)):
                for tg in (x.targets if isinstance(x, ir.Assign) else [x.target]):
                    if any(n.id == v for n in ir.target_names(tg)):
                        return ""
        self.ints.add(v)
        self.locals.add(v)
        lo, hi, step = self.e(i0.value), self.e(t.right), self.e(up.value)
        if up.op == "-=":
            hi = {">=": self._shift(t.right, -1), ">": hi}.get(t.op, hi)
            return f"{ident(v)} in range({lo}, {hi}, -{step})"
        if t.op == "<=":
            hi = self._shift(t.right, 1)
        args = [hi] if lo == "0" and step == "1" else [lo, hi] if step == "1" else [lo, hi, step]
        return f"{ident(v)} in range({', '.join(args)})"

    def _shift(self, e, by):
        if isinstance(e, ir.Const) and isinstance(e.value, int):
            return str(e.value + by)
        return f"{self.e(e, P_ADD)} {'+' if by > 0 else '-'} 1"

    def s_Return(self, s):
        self.emit("return" + (f" {self.e(s.x)}" if s.x is not None else ""), s.span)

    def s_Raise(self, s):
        x = s.x
        if x is None:
            return self.emit("raise", s.span)
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Name) and x.fn.id in EXC:
            return self.emit(f"raise {EXC[x.fn.id]}({', '.join(self.e(a) for a in x.args)})", s.span)
        self.emit(f"raise {self.e(x)}", s.span)

    def s_Jump(self, s):
        self.emit(s.kind if s.kind != "goto" else f"goto({s.label!r})  # jumps to the label", s.span)

    def s_Try(self, s):
        self.head("try:", s.span)
        self.block(s.body, s.span)
        for h in s.handlers:
            typ = "Exception"
            if isinstance(h.type, ir.TupleLit):
                typ = "(" + ", ".join(EXC.get(self.e(x), self.e(x)) for x in h.type.items) + ")"
            elif h.type is not None:
                typ = EXC.get(self.e(h.type), self.e(h.type))
            self.head(f"except {typ}{' as ' + self.e(h.name) if h.name is not None else ''}:", h.span)
            self.block(h.body, h.span)
        if s.orelse:
            self.head("else:", s.orelse[0].span)
            self.block(s.orelse)
        if s.final:
            self.head("finally:", s.final[0].span)
            self.block(s.final)

    def s_With(self, s):
        items = ", ".join(self.e(e) + (f" as {self.e(t)}" if t is not None else "") for e, t in s.items)
        self.head(f"{'async ' if s.is_async else ''}with {items}:", s.span)
        self.block(s.body, s.span)

    def s_Switch(self, s):
        groups, tests, default = [], [], False
        for c in s.cases:
            tests += c.tests
            default = default or not c.tests
            if not c.body:
                continue                                    # falls through to the next label
            body = [b for b in c.body]
            if len(body) == 1 and isinstance(body[0], ir.Block):
                body = body[0].body
            while body and isinstance(body[-1], ir.Jump) and body[-1].kind == "break":
                body = body[:-1]
            groups.append((tests, default, body, c.span))
            tests, default = [], False
        literal = all(isinstance(t, (ir.Const, ir.Attr)) for g in groups for t in g[0])
        subject = self.e(s.subject)
        if literal and not (isinstance(s.subject, ir.Const)):
            self.head(f"match {subject}:", s.span)
            self.indent += 1
            for ts, dflt, body, sp in groups:
                self.head("case _:" if dflt else f"case {' | '.join(self.e(t) for t in ts)}:", sp)
                self.block(body, sp)
            self.indent -= 1
            return
        always = isinstance(s.subject, ir.Const) and s.subject.value is True     # switch (true) { case x > 1: ... }
        first = True
        for ts, dflt, body, sp in groups:
            if dflt and not first:
                self.head("else:", sp)
            else:
                cond = " or ".join(self.e(t) if always else f"{subject} == {self.e(t, P_CMP)}" for t in ts) or "True"
                self.head(f"{'if' if first else 'elif'} {cond}:", sp)
            self.block(body, sp)
            first = False

    def s_Assert(self, s):
        self.emit(f"assert {self.e(s.test)}{', ' + self.e(s.msg) if s.msg is not None else ''}", s.span)

    def s_Scope(self, s):
        self.emit(f"{s.kind} {', '.join(s.names)}", s.span)

    def s_Block(self, s):
        self.stmts(s.body)

    def s_Export(self, s):
        pass

    def s_Import(self, s):
        mod = s.module
        if self.js:
            if mod.startswith("."):
                ups = mod.count("../")
                mod = "." * (ups + 1) + re.sub(r"^[./]+", "", mod).replace("/", ".")
            else:
                mod = mod.replace("@/", "").replace("@", "").replace("/", ".").replace("-", "_")
            mod = re.sub(r"\.(js|jsx|ts|tsx|css)$", "", mod)
        elif self.lang == "c":
            mod = mod.removesuffix(".h").replace("/", ".")
        elif self.lang == "python":
            mod = "." * s.level + mod
        names = [("*" if n == "*" else (a if n in ("default", a) else f"{n} as {a}")) for n, a, _ in s.names]
        if s.whole:
            self.emit(f"import {mod}{' as ' + s.whole if s.whole != mod else ''}", s.span)
        if names:
            self.emit(f"from {mod} import {', '.join(names)}", s.span)
        elif not s.whole:
            self.emit(f"import {mod}", s.span)

    # ------------------------------------------------------------- expressions

    def e(self, x, prec=0) -> str:
        if x is None:
            return "None"
        m = getattr(self, "x_" + type(x).__name__, None)
        text, p = m(x) if m else (" ".join(getattr(x, "text", "...").split()), 0)
        return f"({text})" if p < prec else text

    def x_Name(self, x):
        n = {"this": "self", "undefined": "None", "NULL": "None", "NaN": "math.nan", "Infinity": "math.inf"}.get(x.id, x.id)
        if n in self.members and n not in self.locals:
            n = "self." + n
        return n if n.startswith("self.") else ident(n), P_POST

    def x_Const(self, x):
        v = x.value
        if x.type == "regex":
            m = re.match(r"/(.*)/(\w*)$", v, re.S)
            q = next((q for q in ('"', "'", '"""') if m and q not in m[1]), "'")
            return (f"r{q}{m[1]}{q}" if m else repr(v)), P_POST
        if x.type == "ellipsis":
            return "...", P_POST
        if x.type in ("str", "char"):
            return quote(str(v)), P_POST
        return repr(v), P_POST if not (isinstance(v, (int, float)) and v < 0) else P_UNARY

    # a?.b.c stops at the first missing link: read it as `a and a.b.c`

    def optional(self, x):
        while isinstance(x, (ir.Attr, ir.Index, ir.Call)):
            if x.optional:
                return True
            x = x.fn if isinstance(x, ir.Call) else x.obj
        return False

    def chain(self, x):
        """([things that must exist], value)"""
        if not self.optional(x):
            return [], self.e(x, P_POST)
        g, v = self.chain(x.fn if isinstance(x, ir.Call) else x.obj)
        if isinstance(x, ir.Call):
            if x.optional and v.endswith(")") is False:
                g = [*g, v] if "." not in v else g            # onDone?.()  ->  onDone and onDone()
            return g, self.call_text(v, self.args(x))
        if x.optional:
            g = [*g, v]
        if isinstance(x, ir.Index):
            return g, f"{v}[{self.e(x.index)}]"
        return g, f"len({v})" if x.name == "length" else f"{v}.{RENAME_METHOD.get(x.name, ident(x.name))}"

    def guarded(self, x):
        g, v = self.chain(x)
        return (" and ".join([*g, v]), P_AND) if g else (v, P_POST)

    def x_Attr(self, x):
        if self.optional(x):
            return self.guarded(x)
        if x.name == "length" and self.lang != "c" and not (isinstance(x.obj, ir.Name) and x.obj.id in ("this", "props")):
            return f"len({self.e(x.obj)})", P_POST
        if isinstance(x.obj, ir.Name) and x.obj.id == "Math":
            return {"PI": "math.pi", "E": "math.e"}.get(x.name, MATH.get(x.name, f"math.{x.name}")), P_POST
        return f"{self.e(x.obj, P_POST)}.{ident(x.name)}", P_POST

    def x_Index(self, x):
        if self.optional(x):
            return self.guarded(x)
        if isinstance(x.index, ir.Slice):
            idx = self.x_Slice(x.index)[0]
        elif isinstance(x.index, ir.TupleLit) and x.index.items:
            idx = ", ".join(self.x_Slice(i)[0] if isinstance(i, ir.Slice) else self.e(i) for i in x.index.items)
        else:
            idx = self.e(x.index)
        o = self.e(x.obj, P_POST)
        m = re.fullmatch(r"len\((.+)\) - (\d+)", idx)
        if m and m[1] == o:                         # a[a.length - 1]
            idx = "-" + m[2]
        return f"{o}[{idx}]", P_POST

    def x_Slice(self, x):
        t = f"{self.e(x.lo) if x.lo is not None else ''}:{self.e(x.hi) if x.hi is not None else ''}"
        return (t + (f":{self.e(x.step)}" if x.step is not None else "")), P_POST

    def is_int(self, e):
        return (isinstance(e, ir.Const) and e.type == "int") or (isinstance(e, ir.Name) and e.id in self.ints) \
            or (isinstance(e, ir.Binary) and e.op in "+-*/%" and self.is_int(e.left) and self.is_int(e.right))

    def x_Binary(self, x):
        op, a, b = x.op, x.left, x.right
        if op == "*" and self.lang != "python" and isinstance(a, ir.ListLit) and len(a.items) == 1 and not isinstance(a.items[0], ir.Const):
            return f"[{self.e(a.items[0])} for _ in range({self.e(b)})]", P_POST       # [[0] * 3] * 2 would be the same row twice
        if op in ("==", "!="):
            for p, q in ((a, b), (b, a)):
                if isinstance(q, ir.Const) and q.value is None:
                    return f"{self.e(p, P_CMP + 1)} {'is' if op == '==' else 'is not'} None", P_CMP
                if isinstance(p, ir.Unary) and p.op == "typeof" and isinstance(q, ir.Const):
                    v = self.e(p.x)
                    t = {"string": f"isinstance({v}, str)", "number": f"isinstance({v}, (int, float))", "boolean": f"isinstance({v}, bool)",
                         "function": f"callable({v})", "undefined": f"{v} is None", "object": f"isinstance({v}, dict)"}.get(q.value)
                    if t:
                        return (t, P_CMP) if op == "==" else (f"not {t}" if " is " not in t else t.replace(" is ", " is not "), P_NOT)
                if self.lang == "c" and isinstance(p, ir.Call) and ir.dotted(p.fn) in ("strcmp", "strncmp") and isinstance(q, ir.Const) and q.value == 0:
                    return f"{self.e(p.args[0])} {op} {self.e(p.args[1])}", P_CMP
        if op == "instanceof":
            return f"isinstance({self.e(a)}, {self.e(b)})", P_POST
        if op == "in" and self.js:
            return f"{self.e(a, P_CMP + 1)} in {self.e(b, P_CMP + 1)}", P_CMP
        if op == "??":
            if isinstance(a, (ir.Name, ir.Attr)) and not any(isinstance(n, ir.Attr) and n.optional for n in ir.walk(a)):
                t = self.e(a)
                return f"{t} if {t} is not None else {self.e(b, P_TERNARY)}", P_TERNARY
            return f"first_not_none({self.e(a)}, {self.e(b)})", P_POST
        if op == "/" and self.lang in ("c", "java") and self.is_int(a) and self.is_int(b):
            op = "//"
        if op == ">>>":
            op = ">>"
        p = PREC.get(op)
        if p is None:
            return f"{self.e(a, P_POST)} {op} {self.e(b, P_POST)}", P_CMP
        right = p + 1 if op != "**" and op not in ("and", "or", "+", "*") else p
        l, r = self.e(a, p), self.e(b, right)
        if op == "+" and (isinstance(a, ir.Const) and a.type == "str" or isinstance(b, ir.Const) and b.type == "str") and self.lang != "python":
            return self.string_sum(x), P_POST
        return f"{l} {op} {r}", p

    def string_sum(self, x):
        """ "a" + b + "c"  ->  f"a{b}c" (Python will not glue a number onto a string by itself) """
        parts = []

        def go(n):
            if isinstance(n, ir.Binary) and n.op == "+":
                go(n.left)
                go(n.right)
            elif isinstance(n, ir.Const) and n.type in ("str", "char"):
                parts.append(str(n.value))
            elif isinstance(n, ir.Template):
                parts.extend(n.parts)
            else:
                parts.append(n)
        go(x)
        return self.x_Template(ir.Template(x.span, parts))[0]

    def x_Unary(self, x):
        if x.op == "not":
            if isinstance(x.x, ir.Unary) and x.x.op == "not":
                return f"bool({self.e(x.x.x)})", P_POST
            if isinstance(x.x, ir.Call) and isinstance(x.x.fn, ir.Attr) and x.x.fn.name == "isEmpty":
                return self.e(x.x.fn.obj), P_OR
            inner = self.e(x.x, P_NOT)
            m = re.fullmatch(r"([^()]+) in ([^()]+)", inner)
            return (f"{m[1]} not in {m[2]}", P_CMP) if m and " and " not in inner and " or " not in inner else (f"not {inner}", P_NOT)
        if x.op == "typeof":
            return f"type({self.e(x.x)})", P_POST
        if x.op == "void":
            return "None", P_POST
        if x.op == "*" and self.lang == "c":
            return f"{self.e(x.x, P_POST)}[0]", P_POST
        if x.op == "&" and self.lang == "c":
            return f"ref({self.e(x.x)})", P_POST
        if x.op == "+" and self.js:
            return f"float({self.e(x.x)})", P_POST
        return f"{x.op}{self.e(x.x, P_UNARY)}", P_UNARY

    def x_Ternary(self, x):
        return f"{self.e(x.a, P_OR)} if {self.e(x.test, P_OR)} else {self.e(x.b, P_TERNARY)}", P_TERNARY

    def seq(self, items, o, c):
        parts = [self.e(i) for i in items]
        one = f"{o}{', '.join(parts)}{',' if o == '(' and len(parts) == 1 else ''}{c}"
        if len(one) <= WIDTH and "\n" not in one or not parts:
            return one
        return o + "\n" + ind(",\n".join(parts)) + ",\n" + c

    def x_ListLit(self, x):
        return self.seq(x.items, "[", "]"), P_POST

    def x_TupleLit(self, x):
        if not x.items:
            return "()", P_POST
        if all(isinstance(i, (ir.Name, ir.Spread, ir.Attr, ir.Index, ir.TupleLit)) for i in x.items) and len(x.items) > 1:
            return ", ".join(self.e(i, P_TERNARY) for i in x.items), 0
        return self.seq(x.items, "(", ")"), P_POST

    def x_DictPat(self, x):
        names = [self.e(n) for n in ir.target_names(x)]
        return "(" + ", ".join(names) + ("," if len(names) == 1 else "") + ")", P_POST

    def x_DefaultPat(self, x):
        return self.e(x.target), P_POST

    def x_SetLit(self, x):
        return self.seq(x.items, "{", "}"), P_POST

    def x_DictLit(self, x):
        parts = [f"**{self.e(v, P_POST)}" if k is None else f"{self.e(k, P_TERNARY)}: {self.e(v, P_TERNARY if isinstance(v, ir.TupleLit) else 0)}" for k, v in x.items]
        one = "{" + ", ".join(parts) + "}"
        if (len(one) <= WIDTH - 20 and "\n" not in one) or not parts:
            return one, P_POST
        return "{\n" + ind(",\n".join(parts)) + ",\n}", P_POST

    def x_Template(self, x):
        out = []
        for p in x.parts:
            if isinstance(p, str):
                if self.lang in ("go", "rust"):
                    p = re.sub(r"[\x00-\x08\x0b-\x1f]", lambda m: "\\r" if m[0] == "\r" else f"\\x{ord(m[0]):02x}", p.replace("\\", "\\\\"))
                out.append(p.replace("{", "{{").replace("}", "}}"))
            elif isinstance(p, ir.Cast) and p.type.startswith("format"):
                out.append("{" + self.e(p.x) + p.type[6:] + "}")
            elif isinstance(p, ir.Const) and p.type in ("str", "char"):
                out.append(str(p.value))
            else:
                t = self.e(p).replace("\n", " ")
                m = re.fullmatch(r'f"(\{[^"{}]*\})"', t)            # an f-string inside an f-string: flatten it
                out.append(m[1] if m else "{" + (" " if t.startswith("{") else "") + t + "}")
        s = "".join(out)
        if "\n" in s.strip("\n") and '"""' not in s and not s.endswith('"'):
            return 'f"""' + s + '"""', P_POST
        s = s.replace("\n", "\\n")
        literal = "".join(p for p in x.parts if isinstance(p, str))
        q = next((q for q in ('"', "'") if q not in literal), '"""')
        if q == '"""' and s.endswith('"'):
            q = "'''"
        return f"f{q}{s}{q}", P_POST

    def x_Await(self, x):
        return f"await {self.e(x.x, P_AWAIT)}", P_AWAIT

    def x_Yield(self, x):
        return ("yield" + (" from" if x.delegate else "") + (f" {self.e(x.x)}" if x.x is not None else "")), 0

    def x_Spread(self, x):
        return f"*{self.e(x.x, P_POST)}", P_POST

    def x_Cast(self, x):
        if self.lang in ("java", "c") and x.type in INTS | {"float", "double", "char"}:
            return f"{TYPES.get(x.type, 'int')}({self.e(x.x)})", P_POST
        m = getattr(self, "x_" + type(x.x).__name__, None)
        return m(x.x) if m else (self.e(x.x), P_POST)

    def x_AssignExpr(self, x):
        t = self.e(x.target)
        if x.op in ("++", "--"):
            step = f"{t} {'+' if x.op == '++' else '-'}= 1"
            if x.prefix:
                self.hoisted.append(("    " * self.indent + step, x.span[0], x.span[2]))
            else:
                self.after.append(step)
            return t, P_POST
        v = self.e(x.value)
        if x.op != "=":
            op = {"&&": "and", "||": "or"}.get(x.op[:-1], x.op[:-1])
            v = self.e(ir.Binary(x.span, op, x.target, x.value))
        if isinstance(x.target, ir.Name):
            return f"({t} := {v})", P_POST
        self.hoisted.append(("    " * self.indent + f"{t} = {v}", x.span[0], x.span[2]))
        return t, P_POST

    def x_Comp(self, x):
        gens = "".join(f" for {self.e(t)} in {self.e(i, P_OR)}" + "".join(f" if {self.e(c, P_OR)}" for c in cs) for t, i, cs in x.gens)
        body = f"{self.e(x.key, P_TERNARY)}: {self.e(x.elt, P_TERNARY)}" if x.key is not None else self.e(x.elt, P_TERNARY)
        o, c = {"list": "[]", "set": "{}", "dict": "{}", "gen": "()"}[x.kind]
        return f"{o}{body}{gens}{c}", P_POST

    def x_Raw(self, x):
        if len(x.parts) == 1 and isinstance(x.parts[0], ir.Switch):
            sw = x.parts[0]
            rows = []
            for c in sw.cases:
                r = next((b.x for b in c.body if isinstance(b, (ir.ExprStmt, ir.Return))), None)
                key = " | ".join(self.e(t) for t in c.tests) or '"default"'
                rows.append(f"{key}: {self.e(r)}")
            return "{" + ", ".join(rows) + f"}}[{self.e(sw.subject)}]", P_POST
        return " ".join(x.text.split()), 0

    # lambdas and calls

    def x_Lambda(self, x, name=""):
        fn = x.fn
        simple = fn.is_expr and not fn.is_async and not any(isinstance(p.target, (ir.DictPat, ir.TupleLit)) for p in fn.params)
        if simple:
            ps = ", ".join(self.params(fn, typed=False))
            body = self.e(fn.body[0].x, P_TERNARY if isinstance(fn.body[0].x, ir.TupleLit) else 0)
            if "\n" not in body:
                return f"lambda{' ' + ps if ps else ''}: {body}", 0
        base = name or (fn.name if fn.name not in ("=>", "lambda", "->", "default") else "") or "callback"
        base = re.sub(r"\W+", "_", base).strip("_") or "callback"
        k = self.fnames[base] = self.fnames.get(base, 0) + 1
        nm = base if k == 1 else f"{base}_{k}"
        # print the def into a side buffer, then splice it in before the current statement
        saved, hoisted, after = self.lines, self.hoisted, self.after
        self.lines, self.hoisted, self.after = [], [], []
        self.function(fn, name=nm)
        self.flush()
        body, self.lines, self.after = self.lines, saved, after
        self.hoisted = hoisted + body
        return nm, P_POST

    def loop_vars(self, fn, seq):
        """(x) => over xs   ->  'x in xs';   (x, i) => ->  'i, x in enumerate(xs)'"""
        ps = [self.e(p.target) if not isinstance(p.target, ir.DictPat) else "item" for p in fn.params]
        if not ps:
            return f"_ in {seq}"
        first = f"({ps[0]})" if "," in ps[0] and len(ps) > 1 else ps[0]
        return f"{first} in {seq}" if len(ps) == 1 else f"{ps[1]}, {first} in enumerate({seq})"

    def apply(self, a, var="x", prec=0):
        """(loop target, body text) for a callback handed to map/filter/..."""
        if isinstance(a, ir.Lambda) and a.fn.is_expr and a.fn.params and not any(isinstance(p.target, ir.DictPat) for p in a.fn.params):
            return a.fn, self.e(a.fn.body[0].x, prec)
        if isinstance(a, ir.Lambda):
            self.locals |= {var, "i"}
            n = self.x_Lambda(a, "each_item")[0]
            if n.startswith("lambda"):
                n = f"({n})"
            many = len(a.fn.params) > 1
            f = ir.Function(a.span, "", [ir.Param(a.span, ir.Name(a.span, var))] + ([ir.Param(a.span, ir.Name(a.span, "i"))] if many else []), [])
            if a.fn.params and isinstance(a.fn.params[0].target, ir.DictPat):
                return f, f"{n}(**{var})"
            return f, f"{n}({var}, i)" if many else f"{n}({var})"
        self.locals.add(var)
        f = ir.Function(a.span, "", [ir.Param(a.span, ir.Name(a.span, var))], [])
        t = self.e(a, P_POST)
        t = {"String.valueOf": "str", "String": "str", "Number": "float", "parseInt": "int", "Integer.parseInt": "int"}.get(t, t)
        return f, var if t == "Boolean" else f"{t}({var})"

    def args(self, x):
        out = [self.e(a) for a in x.args]
        for k, v in x.kwargs:
            out.append(f"**{self.e(v, P_POST)}" if k is None else f"{ident(k)}={self.e(v, P_TERNARY if isinstance(v, ir.TupleLit) else 0)}")
        return out

    def call_text(self, fn, args):
        one = f"{fn}({', '.join(args)})"
        if (len(one) <= WIDTH and "\n" not in one) or not args:
            return one
        if len(args) == 1:
            return f"{fn}({args[0]})"
        return f"{fn}(\n" + ind(",\n".join(args)) + ",\n)"

    def x_Call(self, x):
        if self.optional(x):
            return self.guarded(x)
        r = self.idiom(x)
        if r is not None:
            return r if isinstance(r, tuple) else (r, P_POST)
        if isinstance(x.fn, ir.Attr) and x.fn.name in RENAME_METHOD:
            f = f"{self.e(x.fn.obj, P_POST)}.{RENAME_METHOD[x.fn.name]}"
        elif isinstance(x.fn, ir.Name) and x.fn.id == "super":
            f = "super().__init__"
        else:
            f = self.e(x.fn, P_POST)
        return self.call_text(f, self.args(x)), P_POST

    def idiom(self, x):
        d, a, n = ir.dotted(x.fn), x.args, len(x.args)
        e = self.e
        if self.lang == "python":
            return None
        if x.is_new:
            if d in ("Map", "HashMap", "TreeMap", "LinkedHashMap", "Object"):
                return f"dict({e(a[0])})" if a and not isinstance(a[0], ir.Const) else "{}"
            if d in ("Set", "HashSet", "TreeSet", "WeakSet"):
                return f"set({e(a[0])})" if a else "set()"
            if d in ("ArrayList", "LinkedList", "Array"):
                return f"list({e(a[0])})" if a and not isinstance(a[0], ir.Const) else (f"[None] * {e(a[0])}" if a else "[]")
            if d == "Date":
                return f"datetime.fromisoformat({e(a[0])})" if a else "datetime.now()"
            if d in EXC:
                return f"{EXC[d]}({', '.join(self.args(x))})"
            return None
        if self.lang == "c":
            return self.c_idiom(d, x)
        fixed = {"console.log": "print", "System.out.println": "print", "JSON.stringify": "json.dumps", "JSON.parse": "json.loads",
                 "parseInt": "int", "parseFloat": "float", "Number": "float", "String": "str", "Boolean": "bool", "isNaN": "math.isnan",
                 "Number.isNaN": "math.isnan", "String.valueOf": "str", "Integer.parseInt": "int", "Integer.valueOf": "int",
                 "Double.parseDouble": "float", "Object.fromEntries": "dict", "Array.from": "list", "Set.of": "set", "require": "import_module",
                 "Arrays.asList": "list", "Date.now": "time.time", "structuredClone": "deepcopy", "Object.freeze": ""}.get(d)
        if d == "JSON.stringify" and n > 1:
            return f"json.dumps({e(a[0])}" + (f", indent={e(a[2])})" if n > 2 else ")")
        if d == "Array.from" and n == 2 and isinstance(a[0], ir.DictLit) and len(a[0].items) == 1:
            fn, body = self.apply(a[1])
            i = e(fn.params[1].target) if len(fn.params) > 1 else "_"
            return f"[{body} for {i} in range({e(a[0].items[0][1])})]"
        if d in ("parseInt",) and n == 2:
            return f"int({e(a[0])})" if e(a[1]) == "10" else f"int({e(a[0])}, {e(a[1])})"
        if d in ("List.of", "Array.of"):
            return self.seq(a, "[", "]")
        if d == "Object.freeze" and n == 1:
            return e(a[0])
        if fixed and n <= (9 if fixed == "print" else 1):
            return self.call_text(fixed, self.args(x))
        if d in ("console.error", "console.warn", "System.err.println"):
            return self.call_text("print", [*self.args(x), "file=sys.stderr"])
        if d in ("Object.keys", "Object.values", "Object.entries") and n == 1:
            return f"{e(a[0], P_POST)}.{ {'keys': 'keys', 'values': 'values', 'entries': 'items'}[d[7:]]}()"
        if d == "Object.assign" and n:
            return "{" + ", ".join(f"**merged({e(i.x)})" if isinstance(i, ir.Spread) else f"**{e(i, P_POST)}"
                                   for i in a if not (isinstance(i, ir.DictLit) and not i.items)) + "}"
        if d == "Array.isArray":
            return f"isinstance({e(a[0])}, list)"
        if d in ("Promise.all", "Promise.allSettled") and n == 1:
            return f"asyncio.gather({', '.join(e(i) for i in a[0].items)})" if isinstance(a[0], ir.ListLit) else f"asyncio.gather(*{e(a[0], P_POST)})"
        if d == "Math.pow" and n == 2:
            return f"{e(a[0], P_POW + 1)} ** {e(a[1], P_POW)}", P_POW
        if not isinstance(x.fn, ir.Attr):
            return None
        return self.method_idiom(x, x.fn.name, x.fn.obj, a, n)

    def method_idiom(self, x, name, obj, a, n):
        e = self.e
        if x.fn.optional:
            return None
        if name in ("map", "filter", "some", "every", "find", "findIndex", "flatMap", "anyMatch", "allMatch") and n >= 1:
            src, cond = obj, ""
            while self.lang == "java" and isinstance(src, ir.Call) and isinstance(src.fn, ir.Attr) and src.fn.name in ("stream", "parallelStream") and not src.args:
                src = src.fn.obj
            fn, body = self.apply(a[0], prec=P_OR if name in ("filter", "find", "findIndex", "flatMap") else 0)
            # xs.filter(x => ok(x)).map(x => f(x)) reads best as a single comprehension
            if name == "map" and isinstance(src, ir.Call) and isinstance(src.fn, ir.Attr) and src.fn.name == "filter" and src.args \
                    and isinstance(src.args[0], ir.Lambda) and src.args[0].fn.is_expr and len(fn.params) == 1 \
                    and [self.e(p.target) for p in src.args[0].fn.params] == [self.e(p.target) for p in fn.params]:
                cond = f" if {e(src.args[0].fn.body[0].x, P_OR)}"
                src = src.fn.obj
                if isinstance(src, ir.Call) and isinstance(src.fn, ir.Attr) and src.fn.name == "stream":
                    src = src.fn.obj
            loop = self.loop_vars(fn, e(src, P_OR))
            v = e(fn.params[0].target, P_TERNARY) if fn.params else "_"
            if name == "map":
                t = f"[{body} for {loop}{cond}]"
                return t if len(t) <= WIDTH and "\n" not in t else f"[\n{ind(body)}\n    for {loop}{cond}\n]"
            if name == "filter":
                return f"[{v} for {loop} if {body}]"
            if name in ("some", "anyMatch"):
                return f"any({body} for {loop})"
            if name in ("every", "allMatch"):
                return f"all({body} for {loop})"
            if name == "flatMap":
                return f"[y for {loop} for y in {body}]"
            if name == "find":
                return f"next(({v} for {loop} if {body}), None)"
            return f"next((i for i, {v} in enumerate({e(obj)}) if {body}), -1)"
        if name in ("toList", "stream") and n == 0 and self.lang == "java":
            return e(obj)
        if name == "collect" and self.lang == "java" and n == 1 and "toList" in e(a[0]):
            return e(obj)
        if name == "reduce" and n == 2 and isinstance(a[0], ir.Lambda) and a[0].fn.is_expr and len(a[0].fn.params) >= 2:
            acc, item = (e(p.target) for p in a[0].fn.params[:2])
            b = a[0].fn.body[0].x
            if isinstance(b, ir.Binary) and b.op == "+" and e(b.left) == acc and isinstance(a[1], ir.Const) and a[1].value == 0:
                t = e(b.right)
                return f"sum({e(obj)})" if t == item else f"sum({t} for {item} in {e(obj, P_OR)})"
        if name == "reduce" and n:
            fn = self.x_Lambda(a[0], "combine")[0] if isinstance(a[0], ir.Lambda) else e(a[0])
            return self.call_text("functools.reduce", [fn, e(obj)] + [e(i) for i in a[1:]])
        o = e(obj, P_POST)
        if name == "push" and n:
            if isinstance(a[0], ir.Spread) and n == 1:
                return f"{o}.extend({e(a[0].x)})"
            return f"{o}.append({e(a[0])})" if n == 1 else f"{o}.extend([{', '.join(e(i) for i in a)}])"
        if name in ("includes", "contains", "containsKey") and n == 1:
            return f"{e(a[0], P_CMP + 1)} in {e(obj, P_CMP + 1)}", P_CMP
        if name == "join" and n <= 1 and self.js:
            return f"{e(a[0], P_POST) if a else chr(34) + ',' + chr(34)}.join({e(obj)})"
        if name == "split" and n == 1 and isinstance(a[0], ir.Const) and a[0].value == "":
            return f"list({e(obj)})"
        if name in ("slice", "substring", "substr", "subList") and n <= 2:
            if not n:
                return f"{o}[:]"
            lo = e(a[0])
            return f"{o}[{'' if lo == '0' else lo}:{e(a[1]) if n == 2 else ''}]"
        if name == "concat" and n:
            return " + ".join([o, *(e(i, P_ADD) for i in a)]), P_ADD
        if name == "shift" and not n:
            return f"{o}.pop(0)"
        if name == "unshift" and n == 1:
            return f"{o}.insert(0, {e(a[0])})"
        if name in ("charAt", "at") and n == 1:
            return f"{o}[{e(a[0])}]"
        if name == "charCodeAt":
            return f"ord({o}[{e(a[0]) if a else 0}])"
        if name == "repeat" and n == 1:
            return f"{e(obj, P_MUL)} * {e(a[0], P_MUL)}", P_MUL
        if name == "toFixed":
            return f'f"{{{e(obj)}:.{e(a[0]) if a else 0}f}}"'
        if name == "toString" and not n:
            return f"str({e(obj)})"
        if name == "toLocaleString" and not n:
            return f'f"{{{e(obj)}:,}}"'
        if name == "padStart" and n == 2:
            return f"str({e(obj)}).rjust({e(a[0])}, {e(a[1])})"
        if name == "equals" and n == 1:
            return f"{e(obj, P_CMP + 1)} == {e(a[0], P_CMP + 1)}", P_CMP
        if name in ("size", "length") and not n and self.lang == "java":
            return f"len({e(obj)})"
        if name == "isEmpty" and not n:
            return f"not {e(obj, P_NOT)}", P_NOT
        if name == "add" and n == 1 and self.lang == "java":
            return f"{o}.append({e(a[0])})"
        if name in ("sort", "toSorted") and n <= 1 and self.js:
            return self.sort(x, in_place=False)
        if name == "then" and n:
            f = self.x_Lambda(a[0], "on_done")[0] if isinstance(a[0], ir.Lambda) else e(a[0])
            return self.call_text(f"{o}.then", [f] + [e(i) for i in a[1:]])
        return None

    def sort(self, x, in_place):
        """xs.sort((a, b) => a.n - b.n)  ->  xs.sort(key=lambda a: a.n), or sorted(...) when the result is used"""
        e, a, opts = self.e, x.args, []
        if a and isinstance(a[0], ir.Lambda) and a[0].fn.is_expr and len(a[0].fn.params) == 2:
            p, q = (e(i.target) for i in a[0].fn.params)
            b = a[0].fn.body[0].x
            l = r = None
            if isinstance(b, ir.Binary) and b.op == "-":
                l, r = e(b.left), e(b.right)
            elif isinstance(b, ir.Call) and isinstance(b.fn, ir.Attr) and b.fn.name == "localeCompare" and b.args:
                l, r = e(b.fn.obj), e(b.args[0])
            if l and re.sub(rf"\b{p}\b", q, l) == r:
                opts = [] if l == p else [f"key=lambda {p}: {l}"]
            elif l and re.sub(rf"\b{q}\b", p, l) == r:
                opts = ([] if l == q else [f"key=lambda {q}: {l}"]) + ["reverse=True"]
            else:
                opts = [f"key=cmp_to_key({e(a[0])})"]
        elif a:
            f = self.x_Lambda(a[0], "compare")[0] if isinstance(a[0], ir.Lambda) else e(a[0])
            opts = [f"key=cmp_to_key({f})"]
        obj = x.fn.obj
        if in_place:
            return f"{e(obj, P_POST)}.sort({', '.join(opts)})"
        if isinstance(obj, ir.ListLit) and len(obj.items) == 1 and isinstance(obj.items[0], ir.Spread):
            obj = obj.items[0].x                       # [...xs].sort() copies first, exactly like sorted(xs)
        return f"sorted({', '.join([e(obj), *opts])})"

    def c_idiom(self, d, x):
        e, a, n = self.e, x.args, len(x.args)
        if d in ("printf", "fprintf") and a:
            file = ""
            if d == "fprintf":
                file, a = f", file={e(a[0])}", a[1:]
            if a and isinstance(a[0], ir.Const):
                return "print(" + self.printf(str(a[0].value), a[1:]) + file + ")"
        if d in ("sprintf", "snprintf"):
            k = 1 if d == "sprintf" else 2
            if n > k and isinstance(a[k], ir.Const):
                return f"{e(a[0])} = {self.printf(str(a[k].value), a[k + 1:], end=False)}"
        if d in ("malloc", "calloc"):
            size = next((c for c in ir.walk(x) if isinstance(c, ir.Call) and ir.dotted(c.fn) == "sizeof"), None)
            t = size.args[0].text if size else ""
            t = t.replace("struct ", "")
            count = a[0] if d == "calloc" else a[0].left if isinstance(a[0], ir.Binary) and a[0].right is size else \
                a[0].right if isinstance(a[0], ir.Binary) and a[0].left is size else None
            zero = "0" if t in INTS else "0.0" if t in ("float", "double") else f"{t}()"
            if t and count is None:
                return zero if t not in INTS else "[0]"
            if t:
                return f"[{zero}] * {e(count, P_MUL)}" if zero[0] == "0" else f"[{zero} for _ in range({e(count)})]"
        one = {"strlen": "len", "atoi": "int", "atof": "float", "puts": "print", "abs": "abs", "fabs": "abs", "toupper": "str.upper", "tolower": "str.lower"}.get(d)
        if one and n == 1:
            return f"{one}({e(a[0])})"
        if d in ("sqrt", "pow", "sin", "cos", "log", "exp", "floor", "ceil"):
            return f"math.{d}({', '.join(e(i) for i in a)})"
        if d == "exit":
            return f"sys.exit({e(a[0]) if a else ''})"
        return None

    def printf(self, fmt, args, end=True):
        newline = fmt.endswith("\n")
        if end and newline:
            fmt = fmt[:-1]
        parts, i, args = [], 0, list(args)
        for m in re.finditer(r"%([-+0 #]*)(\*|\d+)?(?:\.(\d+))?(?:hh|h|ll|l|z|L)?([diufFeEgGxXoscp%])", fmt):
            parts.append(fmt[i:m.start()])
            i = m.end()
            if m[4] == "%":
                parts.append("%")
            elif args:
                spec = ("<" if "-" in m[1] else "") + ("0" if "0" in m[1] else "") + (m[2] if m[2] and m[2] != "*" else "") + \
                       (f".{m[3]}f" if m[3] and m[4] in "fF" else m[4] if m[4] in "xXoeE" else "")
                v = args.pop(0)
                parts.append(ir.Cast(v.span, v, "format:" + spec) if spec else v)
        parts.append(fmt[i:])
        from ..frontends.python import merge_text
        parts = merge_text(parts)
        t = quote("".join(parts)) if all(isinstance(p, str) for p in parts) else self.x_Template(ir.Template(ir.NOSPAN, parts))[0]
        return t + ("" if newline or not end else ', end=""')

    # JSX reads as nested calls: <div className="a">{x}</div>  ->  div(className="a")[x]

    def x_JSX(self, x):
        tag = self.e(x.tag_expr) if x.tag_expr is not None else x.tag.replace("-", "_")
        attrs = []
        for name, v, _ in x.attrs:
            if name is None:
                attrs.append(f"**{self.e(v, P_POST)}")
                continue
            key = ident(re.sub(r"\W", "_", name))
            if isinstance(v, ir.Lambda) and not v.fn.is_expr:
                attrs.append(f"{key}={self.x_Lambda(v, name)[0]}")
            else:
                attrs.append(f"{key}={'True' if v is None else self.e(v)}")
        kids = [self.child(c) for c in x.children if not (isinstance(c, ir.Const) and c.value is None)]
        kids = [k for k in kids if k]
        head = tag if tag else ""
        if attrs:
            one = f"{tag}({', '.join(attrs)})"
            head = one if len(one) <= 88 and "\n" not in one else f"{tag}(\n" + ind(",\n".join(attrs)) + ",\n)"
        elif tag and not kids:
            head = f"{tag}()"
        if not kids:
            return head or "[]", P_POST
        one = f"{head}[{', '.join(kids)}]"
        if len(one) <= 88 and "\n" not in one:
            return one, P_POST
        return f"{head}[\n" + ind(",\n".join(kids)) + ",\n]", P_POST

    def child(self, c):
        if isinstance(c, ir.Const) and c.type == "str":
            return quote(c.value) if c.value.strip() else ""
        if isinstance(c, ir.Binary) and c.op == "and":         # {cond && <X/>}
            right = self.e(c.right)
            test = self.e(c.left)
            return f"{right} if {test} else None" if "\n" not in right else f"{test} and {right}"
        if isinstance(c, ir.Ternary):
            a, b, t = self.e(c.a, P_OR), self.e(c.b, P_TERNARY), self.e(c.test, P_OR)
            if "\n" in a or "\n" in b:
                return f"({a}\n if {t} else\n {b})"
        return self.e(c)


def return_means_continue(stmts):
    """Inside .forEach(x => {...}) a `return` only ends that one round."""
    out = []
    for s in stmts:
        if isinstance(s, ir.Return):
            if s.x is not None and not isinstance(s.x, ir.Const):
                out.append(ir.ExprStmt(s.span, s.x))
            if s is not stmts[-1]:
                out.append(ir.Jump(s.span, "continue"))
        elif isinstance(s, ir.If):
            body = return_means_continue(s.body)
            if s.body and isinstance(s.body[-1], ir.Return):
                body.append(ir.Jump(s.body[-1].span, "continue"))
            out.append(ir.If(s.span, s.test, body, return_means_continue(s.orelse)))
        else:
            out.append(s)
    return out


def quote(s: str) -> str:
    s = re.sub(r"[\x00-\x08\x0b-\x1f]", lambda m: "\\r" if m[0] == "\r" else f"\\x{ord(m[0]):02x}", s.replace("\\", "\\\\"))
    if "\n" in s.strip("\n") and len(s) > 40:
        return '"""' + s.replace('"""', '\\"\\"\\"') + ('"""' if s[-1:] != '"' else ' """')
    q = "'" if '"' in s and "'" not in s else '"'
    s = s.replace("\n", "\\n").replace("\t", "\\t")
    return q + (s.replace('"', '\\"') if q == '"' else s) + q


def ind(t: str) -> str:
    return "\n".join("    " + ln if ln else ln for ln in t.split("\n"))
