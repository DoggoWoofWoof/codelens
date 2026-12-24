"""Walk it: one function followed line by line by CodeLens's own interpreter, with stand-ins (stubs) for whatever comes
from outside.

Nothing from the repository runs. The interpreter (evaluator.Interp) walks the code itself: values the code states are
known, and everything else (a request, a database answer, a file, a setting, a parameter nobody gave) is a stub named
after where it came from, like <session.turns>. A stub can only be looked at, so nothing can be sent or written.

What it gives, for one function and the example inputs a reader typed:
  - every line of the function it went through, with the values that line made, and which way each choice went;
  - the calls it would make to the outside world (network, database, files, settings, other programs, outside
    services), sorted with the same rules as At a glance, with their arguments;
  - the shape of the data: which fields it reads from each input and from each answer it gets, and what it gives back;
  - the choices it had to guess because they hang on a stub, each of which the reader can flip.
"""
from __future__ import annotations

import ast
import json
import re
import time

from .. import ingest, ir
from ..evaluator import MISSING, Budget, Cls, Env, Ext, Fn, Interp, Module, Native, Obj, ReturnX, Sym, Thrown, js_math, singular
from .glance import C_RULES, RULES

DEBUG = False               # let the interpreter's own errors through, for finding them
STEPS = 60_000              # interpreter steps for one walk
SECONDS = 12                # and time
SHOWN = 300                 # lines of the function listed
CALLS = 300                 # calls listed
COMPOUND = (ir.If, ir.Loop, ir.Try, ir.With, ir.Switch, ir.Block)

# calls that only compute: worked out where they can be, never listed as calls
PURE = re.compile(r"^(Math|Number|String|Boolean|Array|Object|JSON|Symbol|Reflect|Intl|Date|RegExp|Map|Set|WeakMap|WeakSet|BigInt|Promise\.(resolve|reject)|"
                  r"parseInt|parseFloat|isNaN|isFinite|encodeURIComponent|decodeURIComponent|encodeURI|decodeURI|structuredClone|queueMicrotask|"
                  r"typing|typing_extensions|collections|dataclasses|functools|itertools|operator|math|cmath|re|copy|enum|abc|string|textwrap|numbers|"
                  r"decimal|fractions|builtins|types|contextlib|warnings|statistics|bisect|heapq|pprint|inspect)(\.|$)")
ERROR = re.compile(r"(Error|Exception|Warning|Exit|Interrupt)$")
PY_BUILTIN = {"int", "str", "float", "bool", "bytes", "list", "dict", "set", "frozenset", "tuple", "len", "sorted", "reversed", "enumerate", "zip", "range",
              "min", "max", "sum", "abs", "round", "repr", "hash", "id", "type", "isinstance", "issubclass", "getattr", "hasattr", "setattr", "delattr", "iter",
              "next", "map", "filter", "any", "all", "ord", "chr", "hex", "bin", "oct", "divmod", "pow", "format", "vars", "dir", "callable", "super", "object",
              "property", "staticmethod", "classmethod", "slice", "memoryview", "bytearray", "complex", "NotImplemented", "Ellipsis"}
# what isinstance(x, T) means for the abstract and typing names, by the plain value x is
KINDS = {"dict": ("Mapping", "MutableMapping", "dict", "Dict", "OrderedDict", "defaultdict", "Iterable", "Collection", "Container", "Sized"),
         "list": ("Sequence", "MutableSequence", "list", "List", "Iterable", "Collection", "Container", "Sized", "Reversible"),
         "tuple": ("Sequence", "tuple", "Tuple", "Iterable", "Collection", "Container", "Sized", "Reversible"),
         "str": ("str", "Sequence", "Iterable", "Collection", "Container", "Sized", "Text"),
         "int": ("int", "Number", "Integral", "Real", "Complex", "float"), "float": ("float", "Number", "Real", "Complex"),
         "bool": ("bool", "int", "Number", "Integral"), "set": ("set", "Set", "MutableSet", "AbstractSet", "Iterable", "Collection", "Container", "Sized"),
         "NoneType": ("None", "NoneType")}
C_LIKE = re.compile(r"\.(c|h|cc|cpp|cxx|hpp|hh)$")
C_PURE = re.compile(r"^(sizeof|alignof|offsetof|strlen|strnlen|strcmp|strncmp|strcasecmp|strcpy|strncpy|strcat|strncat|strchr|strrchr|strstr|memcpy|memmove|memset|memcmp|"
                    r"abs|labs|atoi|atol|atof|strtol|strtoul|strtoll|strtod|isdigit|isalpha|isalnum|isspace|isupper|islower|toupper|tolower|assert|min|max|MIN|MAX)$")
ENDS = re.compile(r"^(exit|_exit|_Exit|abort|quick_exit|quit|panic|die|sys\.exit|os\._exit|os\.abort|process\.exit|process\.abort|System\.exit|Runtime\.getRuntime\(\)\.exit|log\.Fatal\w*)$")
REPEAT = 3                  # a line listed this many times, then counted: a loop going round
C_LOGS = re.compile(r"^(printf|puts|putchar|perror|vprintf)$")
# how the calls are grouped on the page: At a glance's own titles, then three of Walk it's
GROUPS = [(k, t) for k, t, _, _ in RULES] + [
    ("handed", "Asked of what it was given or got back"),
    ("logs", "What it prints or logs"),
    ("ends", "Where it ends the whole program"),
    ("lib", "Other libraries it uses"),
]
LOGS = re.compile(r"^(console|logging|log|loguru|winston|pino|print$|sys\.std(out|err)\.write|fmt\.Print|System\.(out|err)\.print|println!?$|eprintln!?$)")
# methods on a stub that only reshape it: not a call to anything
SHAPING = {"map", "flatMap", "forEach", "filter", "find", "findIndex", "findLast", "some", "every", "reduce", "sort", "toSorted", "slice", "reverse", "concat", "flat",
           "includes", "indexOf", "join", "at", "push", "pop", "shift", "unshift", "keys", "values", "entries", "items", "length", "size", "has",
           "trim", "toString", "toUpperCase", "toLowerCase", "toFixed", "split", "replace", "replaceAll", "startsWith", "endsWith", "padStart", "padEnd",
           "substring", "substr", "charAt", "match", "matchAll", "test", "strip", "lstrip", "rstrip", "lower", "upper", "title", "capitalize", "format",
           "copy", "append", "extend", "insert", "remove", "update", "setdefault", "count", "index", "then", "catch", "finally", "toISOString", "getTime", "valueOf"}
LISTY = {"map", "flatMap", "forEach", "filter", "find", "findIndex", "findLast", "some", "every", "reduce", "sort", "toSorted", "reverse", "flat", "push", "pop",
         "shift", "unshift", "join", "append", "extend", "insert", "for", "[]"}
TABLEY = {"keys", "values", "entries", "items", "hasOwnProperty", "setdefault", "update"}
TEXTY = {"trim", "toUpperCase", "toLowerCase", "split", "replace", "replaceAll", "startsWith", "endsWith", "padStart", "padEnd", "substring", "substr", "charAt",
         "match", "matchAll", "strip", "lstrip", "rstrip", "lower", "upper", "title", "capitalize"}
NUMBERY = {"toFixed", "toPrecision"}
WAITY = {"then", "catch", "finally", "await"}
OPEN, CLOSE = "⟨", "⟩"     # how a stub is marked in a shown value: <...>
WORD = re.compile(r"^[A-Za-z_$][\w$]*$")
POSITION = re.compile(r"length|size|len\(|count|index|idx|^[ijk]$|\b[ijk] [-+]", re.I)


def short(name):
    """next/server.NextResponse.json is NextResponse.json: the module a name came from is not part of how the code says it."""
    parts = name.split(".")
    while len(parts) > 1 and not WORD.match(parts[0]):
        parts.pop(0)
    return ".".join(parts)


def call_name(n):
    return n.id if isinstance(n, ir.Name) else f"{call_name(n.obj)}.{n.name}" if isinstance(n, ir.Attr) else ""


def gives_up(s, returns=True):
    """A guard clause: an if with no else, a short body, and the function ends inside it (raise, exit, or a return).
    Walking on past it shows more of the function, so that is the side guessed when the test hangs on a stand-in.
    Deeper down only raise and exit count: a guard that returns may be where a recursion stops."""
    if s.orelse or not s.body or len(s.body) > 3:
        return False
    last = s.body[-1]
    return isinstance(last, ir.Raise) or returns and isinstance(last, ir.Return) or         isinstance(last, ir.ExprStmt) and isinstance(last.x, ir.Call) and bool(ENDS.match(call_name(last.x.fn)))


def hoping(test, pol, out):
    """For each part of an if's test, the value that makes the whole test false: `not` turns it round, and/or pass it on."""
    if isinstance(test, ir.Unary) and test.op == "not":
        hoping(test.x, not pol, out)
    elif isinstance(test, ir.Binary) and test.op in ("and", "or"):
        hoping(test.left, pol, out)
        hoping(test.right, pol, out)
    elif test is not None and test.span:
        out[(test.span[0], test.span[1])] = not pol
    return out


class Shape:
    """What the code read from one stub: its fields (the items of a list under "[]", an entry looked up by an unknown key
    under "[that key]"), and the methods it used on it. `top` is the stub it all came from."""
    __slots__ = ("kids", "uses", "reads", "top")

    def __init__(self, top=None):
        self.kids, self.uses, self.reads, self.top = {}, set(), 0, top

    def child(self, key):
        k = self.kids.get(key)
        if k is None:
            k = self.kids[key] = Shape(self.top)
        return k


class Walk(Interp):
    MAX_STEPS = STEPS

    def __init__(self, project, sid):
        super().__init__(project)
        self.sid = sid
        self.sym = project.symbol(sid)
        self.js = self.is_js(self.sym.path)
        self.node = project.function(sid)[1]
        self.walking = False        # inside the walked function's own call
        self.setup = False          # making the object a walked method belongs to
        self.level = 0              # its depth while walking
        self.stack = []             # the repository functions we are in, for "via"
        self.steps_out, self.more = [], 0
        self.calls, self.seen_calls = [], {}
        self.inside = {}
        self.roots = []
        self.made = {}              # id(stub) -> (call name, args, kwargs), for stubs that are answers to calls
        self.keep = []              # those stubs, kept alive so their ids stay theirs
        self.deadline = time.time() + SECONDS
        self.lines = {}
        self.here = (self.sym.path, 0)  # the statement being run, at any depth
        self.last_guess = None
        self.hope = None            # while deciding a guard clause's test: the value each part should take to walk on
        self.times = {}             # line -> how often it was run, and the step it was last listed as

    # ----------------------------------------------------------------- showing

    def src(self, path, line):
        lines = self.lines.get(path)
        if lines is None:
            try:
                lines = ingest.read_source(self.p.root, path).split("\n")
            except (OSError, ValueError):
                lines = []
            self.lines[path] = lines
        return lines[line - 1].strip() if 0 < line <= len(lines) else ""

    def show(self, v, depth=0, room=None):
        room = room if room is not None else [400]
        if room[0] <= 0:
            return "…"
        out = self._show(v, depth, room)
        room[0] -= len(out)
        return out

    def _show(self, v, depth, room):
        js = self.js
        if v is None:
            return "null" if js else "None"
        if v is True or v is False:
            return ("true" if v else "false") if js else str(v)
        if isinstance(v, (int, float)):
            return repr(round(v, 6) if isinstance(v, float) else v)
        if isinstance(v, str):
            return json.dumps(v[:80] + ("…" if len(v) > 80 else ""), ensure_ascii=False)
        if isinstance(v, Sym):
            m = self.made.get(id(v))
            if m is not None and m[3]:                  # a setting read: process.env.X
                return f"{OPEN}{m[0]}{CLOSE}"
            if m is not None and depth == 0:            # what a call gave back: the call, its arguments by name only
                name, args, kw, _ = m
                inner = ", ".join([self.show(a, depth + 1, room) for a in args[:4]] + [f"{k}={self.show(x, depth + 1, room)}" for k, x in list(kw.items())[:4]])
                return f"{OPEN}{name}({inner}){CLOSE}"
            return f"{OPEN}{v.label if len(v.label) <= 70 else v.label[:69] + '…'}{CLOSE}"
        if depth >= 3:
            return "[…]" if isinstance(v, (list, tuple, set)) else "{…}" if isinstance(v, (dict, Obj)) else "…"
        if isinstance(v, (list, tuple, set)):
            xs = list(v)
            body = ", ".join(self.show(x, depth + 1, room) for x in xs[:4])
            more = f", …{len(xs) - 4} more" if len(xs) > 4 else ""
            return f"({body}{more})" if isinstance(v, tuple) and not js else f"[{body}{more}]"
        if isinstance(v, dict):
            parts = []
            for k, x in list(v.items())[:8]:
                if k == "…" and isinstance(x, Sym):
                    parts.append(f"...{self.show(x, depth + 1, room)}")
                else:
                    key = k if isinstance(k, str) and js else json.dumps(k) if isinstance(k, str) else repr(k)
                    parts.append(f"{key}: {self.show(x, depth + 1, room)}")
            return "{" + ", ".join(parts) + (", …" if len(v) > 8 else "") + "}"
        if isinstance(v, Obj):
            s = self.p.symbol(v.cls) if v.cls else None
            name = s.name if s else "object"
            fs = [(k, x) for k, x in v.fields.items() if not str(k).startswith("*") and not isinstance(x, Fn)]
            return f"{name} {{" + ", ".join(f"{k}: {self.show(x, depth + 1, room)}" for k, x in fs[:6]) + (", …" if len(fs) > 6 else "") + "}"
        if isinstance(v, Fn):
            s = self.p.linker.symbols.get(v.sid) if v.sid else None
            return f"function {s.qual if s else '(no name)'}"
        if isinstance(v, Ext):
            return v.name
        if isinstance(v, Cls):
            s = self.p.symbol(v.sid)
            return f"class {s.name if s else ''}"
        if isinstance(v, Module):
            return f"module {v.path}"
        if isinstance(v, Native):
            return f"function {v.name}" if v.name else "function"
        return type(v).__name__

    # ----------------------------------------------------------------- stubs that remember what was read from them

    def root(self, label, kind, call="", path="", line=0, group=""):
        r = {"label": label, "kind": kind, "call": call, "path": path, "line": line, "group": group}
        r["shape"] = sh = Shape(r)
        self.roots.append(r)
        return sh

    def missing_param(self, fn, p):
        name = p.name if p.name != "{...}" else "props"
        kind = "input" if self.walking or fn.node is self.node else "made"
        return Sym(name, "", self.root(name, kind, path=fn.path, line=p.span[0] if p.span else 0))

    def attr_hook(self, o, name, node, env):
        if isinstance(o, Sym) and isinstance(o.data, Shape) and o.tag not in ("bool", "count"):
            if name in ("length", "size"):
                o.data.uses.add(name)
                return Sym(f"{o.label}.{name}", "count")
            k = o.data.child(name)
            k.reads += 1
            return Sym(f"{o.label}.{name}", "", k)
        return MISSING

    def index_hook(self, o, i, node, env):
        if isinstance(o, Ext) and re.match(r"^(os\.environ|process\.env|import\.meta\.env)$", o.name):
            key = i if isinstance(i, str) else self.label(i)
            s = self.answer(f"setting {key}", f"{o.name}[{key!r}]" if isinstance(i, str) else f"{o.name}[{key}]",
                            [] if isinstance(i, str) else [i], {}, node, env, "env", read=isinstance(i, str))
            self.note(f"{o.name}.{i}" if isinstance(i, str) and WORD.match(i) else o.name,
                      [] if isinstance(i, str) else [i], {}, s, node, env, "env")
            return s
        if isinstance(o, Sym) and isinstance(o.data, Shape) and o.tag not in ("bool", "count"):
            if isinstance(i, slice):
                return Sym(f"{o.label}[…]", o.tag, o.data)
            if isinstance(i, str):
                k = o.data.child(i)
                k.reads += 1
                return Sym(f"{o.label}.{i}", "", k)
            if isinstance(i, Sym) and i.tag not in ("count", "item") and not POSITION.search(i.label):  # a key from somewhere: an entry
                key = f"[{i.label[:30]}]"
                return Sym(f"{o.label}{key}", "", o.data.child(key))
            return Sym(singular(o.label) if isinstance(i, Sym) else f"{o.label}[{i!r}]", "", o.data.child("[]"))
        return MISSING

    def items(self, v, keys=False):
        if isinstance(v, Sym) and isinstance(v.data, Shape):
            v.data.uses.add("for")
            return [Sym(singular(v.label), "item", v.data.child("[]"))]
        return super().items(v, keys)

    def answer(self, label, name, args, kw, node, env, group, read=False):
        """A stub for what a call gives back, remembered so its fields can be read and the call shown."""
        line = node.span[0] if node is not None and node.span else self.here[1]
        name = short(name)
        call = name if read else f"{name}({', '.join(self.show(a, 1) for a in args[:3])})"
        s = Sym(label, "", self.root(label, "answer", call, env.path if env else self.here[0], line, group))
        self.made[id(s)] = (name, list(args), dict(kw), read)
        self.keep.append(s)
        return s

    # ----------------------------------------------------------------- calls

    def group_of(self, name):
        if C_LIKE.search(self.here[0]):
            if C_LOGS.match(name):
                return "logs"
            for key, rx in C_RULES.items():
                if rx.search(name):
                    return key
        if LOGS.search(name):
            return "logs"
        for key, _, _, rx in RULES:
            if rx.search(name):
                return key
        if re.match(r"^(process\.env|import\.meta\.env|os\.environ|os\.getenv|os\.Getenv|os\.LookupEnv|(?:std\.)?env\.var(?:_os)?|System\.getenv)", name):
            return "env"
        return "lib"

    def note(self, name, args, kw, got, node, env, group):
        line = node.span[0] if node is not None and node.span else self.here[1]
        path = env.path if env else self.here[0]
        name = short(name)
        key = ("env", name) if group == "env" else (path, line, name)        # a setting is listed once, however often it is read
        i = self.seen_calls.get(key)
        if i is not None:
            self.calls[i]["n"] += 1
            return
        if len(self.calls) >= CALLS:
            return
        via = self.p.linker.symbols.get(self.stack[-1]) if self.stack else None
        self.seen_calls[key] = len(self.calls)
        self.calls.append({"name": name, "read": group == "env" and not args, "args": [self.show(a) for a in args[:5]], "kw": {k: self.show(v) for k, v in list(kw.items())[:5]}, "got": self.show(got),
                           "group": group, "path": path, "line": line, "n": 1, "step": len(self.steps_out) - 1 if self.walking else None, "setup": self.setup,
                           "via": via.qual if via is not None and via.id != self.sid else ""})

    def stack_path(self):
        s = self.p.linker.symbols.get(self.stack[-1]) if self.stack else None
        return s.path if s is not None else self.sym.path

    def get_ext(self, name):
        m = re.match(r"^(process\.env|import\.meta\.env)\.([A-Za-z_]\w*)$", name)
        if m:
            s = self.answer(f"setting {m[2]}", name, [], {}, None, None, "env", read=True)
            self.note(name, [], {}, s, None, None, "env")
            return s
        return super().get_ext(name)

    def builtin(self, name, args, kw, node, env):
        if name == "print" and not self.js:
            self.note("print", args, kw, None, node, env, "logs")
            return None
        if name in ("isinstance", "issubclass") and len(args) == 2 and not isinstance(args[0], (Sym, Obj)):
            want = {getattr(x, "name", "").split(".")[-1] for x in (args[1] if isinstance(args[1], tuple) else (args[1],)) if isinstance(x, Ext)}
            if want:
                return bool(want & set(KINDS.get(type(args[0]).__name__, ())))
        return super().builtin(name, args, kw, node, env)

    def call_ext(self, name, args, kwargs, node, env):
        leaf = name.split(".")[-1]
        if name in ("typing.cast", "cast") and len(args) == 2:
            return args[1]
        if ENDS.match(short(name)):                     # exit(1): the whole program ends here, and so does the walk
            self.note(name, args, kwargs, None, node, env, "ends")
            raise Thrown(Sym(f"{short(name)}({', '.join(self.show(a, 1) for a in args[:2])}): the program ends"))
        if not self.js and name in PY_BUILTIN:
            return super().call_ext(name, args, kwargs, node, env)
        if name.startswith("Math.") and leaf != "random":
            return js_math(leaf, args)
        if name in ("Number.isFinite", "Number.isInteger", "Number.isNaN") and args and not isinstance(args[0], Sym):
            a = args[0]
            ok = isinstance(a, (int, float)) and not isinstance(a, bool)
            return ok and (name != "Number.isInteger" or float(a).is_integer()) if name != "Number.isNaN" else False
        if name in ("Object.keys", "Object.values", "Object.entries") and args and isinstance(args[0], dict):
            d = {k: v for k, v in args[0].items() if k != "…"}
            return list(d) if leaf == "keys" else list(d.values()) if leaf == "values" else [[k, v] for k, v in d.items()]
        if name == "Array.isArray" and args and not isinstance(args[0], Sym):
            return isinstance(args[0], (list, tuple))
        if name == "JSON.stringify" and args and not isinstance(args[0], Sym):
            return self.show(args[0]).replace(OPEN, "").replace(CLOSE, "")
        if name == "JSON.parse" and args and isinstance(args[0], str):
            try:
                return json.loads(args[0])
            except ValueError:
                pass
        if PURE.search(name) or ERROR.search(leaf) or C_LIKE.search(self.here[0]) and C_PURE.match(name):
            return super().call_ext(name, args, kwargs, node, env)
        group = self.group_of(name)
        if group == "env" and args and isinstance(args[0], str):
            got = self.answer(f"setting {args[0]}", name, args, kwargs, node, env, "env")
        elif group == "logs":
            got = None
        else:
            got = self.answer(".".join(short(name).split(".")[-2:]) + "()", name, args, kwargs, node, env, group)
        self.note(name, args, kwargs, got, node, env, group)
        return got

    def sym_method(self, o, name, args, kw, node, env):
        d = o.data if isinstance(o.data, Shape) else None
        if d is not None:
            k = d.kids.get(name)
            if k is not None:                       # read as a field just before: it was a method
                k.reads -= 1
                if k.reads <= 0 and not k.kids and not k.uses:
                    del d.kids[name]
            d.uses.add(name)
        if name in SHAPING:
            if name in ("map", "flatMap", "forEach") and args and isinstance(args[0], Fn):
                self.repeated(node, env, o)
                r = self.call_fn(args[0], [Sym(singular(o.label), "item", d.child("[]") if d is not None else None), 0, o], {}, node, env)
                return [r] if name != "flatMap" else self.items(r)
            if d is not None and args and isinstance(args[0], Fn) and name in ("filter", "find", "findIndex", "findLast", "some", "every", "sort", "toSorted"):
                item = Sym(singular(o.label), "item", d.child("[]"))
                try:
                    self.call_fn(args[0], [item, item] if name in ("sort", "toSorted") else [item, 0, o], {}, node, env)
                except (Thrown, ReturnX):
                    pass
            r = super().sym_method(o, name, args, kw, node, env)
            if name in ("split", "match", "matchAll", "keys", "values", "entries", "items"):
                return Sym(f"{o.label}.{name}()", "", Shape())
            if name == "join":
                return Sym(f"{o.label}.join()", "text")
            if isinstance(r, Sym) and d is not None:
                if name in ("find", "findLast", "at", "pop", "shift"):
                    return Sym(r.label, r.tag, d.child("[]"))
                if r.tag not in ("bool", "count") and r.label == o.label:
                    return Sym(r.label, r.tag, d)
            return r
        label = short(f"{o.label}.{name}")
        top = d.top if d is not None else None
        group = top["group"] if top is not None and top["kind"] == "answer" and top["group"] not in ("lib", "handed", "logs", "") else "handed"
        got = self.answer(f"{label}()" if not (name == "get" and args and isinstance(args[0], str)) else args[0], label, args, kw, node, env, group)
        if self.walking or self.stack:
            self.note(label, args, kw, got, node, env, group)
        for a in args:                              # a callback handed to an unknown method: walk it once
            if isinstance(a, Fn) and len(self.stack) < 30:
                try:
                    self.call_fn(a, [], {}, node, env)
                except (Thrown, ReturnX):
                    pass
        return got

    def jsx(self, node, env):
        if node.tag_expr is not None:
            self.eval(node.tag_expr, env)
        for _, expr, _ in node.attrs:
            if expr is not None:
                self.eval(expr, env)
        for ch in node.children:
            self.eval(ch, env)
        return Sym(f"<{node.tag}>" if node.tag else "<>", "jsx")

    def call_obj(self, obj, args, kwargs, node, env):
        m = self.method(obj.cls, "__call__") if obj.cls else None
        if m:                                       # an object that can be called: its __call__
            s = self.p.symbol(m)
            fn = self.p.function(m)[1]
            if fn is not None:
                return self.call_fn(Fn(fn, Env(None, s.path), s.path, obj, m, s.cls), args, kwargs, node, env)
        return super().call_obj(obj, args, kwargs, node, env)

    def call(self, fn, args, kw, node, env):
        if isinstance(fn, Sym) and fn.label.split(".")[-1] in ("__init__", "constructor", "super"):
            return None
        if isinstance(fn, Sym) and fn.tag != "run":
            f = node.fn if isinstance(node, ir.Call) else None          # called by the name the code uses: self.c_attn(x) is c_attn(x)
            name = f.id if isinstance(f, ir.Name) else fn.label
            if isinstance(f, ir.Attr):                                  # store.get(x) keeps "store"; self.c_attn(x) is c_attn(x)
                b = f.obj.id if isinstance(f.obj, ir.Name) else f.obj.name if isinstance(f.obj, ir.Attr) else ""
                name = f"{b}.{f.name}" if b and b not in ("self", "this", "cls") else f.name
            got = self.answer(f"{name}()", name, args, kw, node, env, "handed")
            self.note(name, args, kw, got, node, env, "handed")
            for a in args:                          # a callback handed to something unknown: walk it once
                if isinstance(a, Fn) and len(self.stack) < 30:
                    try:
                        self.call_fn(a, [], {}, node, env)
                    except (Thrown, ReturnX):
                        pass
            return got
        return super().call(fn, args, kw, node, env)

    def call_fn(self, fn, args, kw, node, env):
        focus = fn.node is self.node and not self.setup and not self.walking and not self.steps_out
        if fn.sid and fn.sid != self.sid and self.walking:
            s = self.p.linker.symbols.get(fn.sid)
            if s is not None and not s.anonymous:
                x = self.inside.setdefault(fn.sid, {"sid": fn.sid, "qual": s.qual, "path": s.path, "line": s.span[0] if s.span else 0, "n": 0})
                x["n"] += 1
        self.stack.append(fn.sid or (self.stack[-1] if self.stack else self.sid))
        if focus:
            self.walking, self.level = True, self.depth + 1
        try:
            return super().call_fn(fn, args, kw, node, env)
        finally:
            self.stack.pop()
            if focus:
                self.walking = False

    # ----------------------------------------------------------------- lines and choices

    def tick(self):
        super().tick()
        if self.steps % 2000 == 0 and time.time() > self.deadline:
            raise Budget()

    def exec(self, s, env):
        if s.span:
            self.here = (env.path, s.span[0])
        if not (self.walking and self.depth == self.level and env.path == self.sym.path):
            return super().exec(s, env)
        if isinstance(s, (ir.Function, ir.Scope, ir.Export)):
            return super().exec(s, env)
        if len(self.steps_out) >= SHOWN:
            self.more += 1
            return super().exec(s, env)
        line = s.span[0] if s.span else 0
        n, listed = self.times.get(line, (0, None))
        self.times[line] = (n + 1, listed)
        if n >= REPEAT and listed is not None:          # round again: counted, and listed only if it ends the function here
            listed["again"] = listed.get("again", 0) + 1
            try:
                return super().exec(s, env)
            except (ReturnX, Thrown) as x:
                if not isinstance(s, COMPOUND) and len(self.steps_out) < SHOWN:
                    end = {"line": line, "text": self.src(env.path, line)[:160], "kind": type(s).__name__.lower()}
                    end["returns" if isinstance(x, ReturnX) else "throws"] = self.show(x.value)
                    self.steps_out.append(end)
                raise
        last = self.steps_out[-1] if self.steps_out else None
        if last is not None and last["line"] == line and last["kind"] == "if" and not isinstance(s, COMPOUND):
            step = last                             # if (x) return y; on one line: one step
        else:
            step = {"line": line, "text": self.src(env.path, line)[:160], "kind": type(s).__name__.lower()}
            self.steps_out.append(step)
        self.times[line] = (n + 1, step)
        before = dict(env.vars)
        try:
            return super().exec(s, env)
        except ReturnX as r:
            step["returns"] = self.show(r.value)
            raise
        except Thrown as t:
            step["throws"] = self.show(t.value)
            raise
        finally:
            if not isinstance(s, COMPOUND):
                made = [[k, self.show(v)] for k, v in env.vars.items() if not k.startswith("*") and not isinstance(v, (Fn, Cls, Module)) and (k not in before or before[k] is not v)]
                if made:
                    step["made"] = made[:6]

    def assume(self, node, env, label, guess):
        if self.hope and node is not None and node.span:
            guess = self.hope.get((node.span[0], node.span[1]), guess)
        value = super().assume(node, env, label, guess)
        if node is not None and env is not None:
            self.last_guess = (f"{env.path}:{node.span[0]}:{node.span[1]}", value)
        return value

    def cond(self, test, env, node=None):
        before = self.decided
        mine = self.walking and self.depth == self.level
        self.hope = hoping(test, True, {}) if isinstance(node, ir.If) and gives_up(node, mine) else None
        try:
            r = super().cond(test, env, node)
        finally:
            self.hope = None
        if self.walking and self.depth == self.level and self.steps_out and "took" not in self.steps_out[-1]:
            st = self.steps_out[-1]
            st["took"] = bool(r)
            if self.decided != before and self.last_guess:      # it hung on a stand-in: the guess, as the key to flip it by
                st["guess"], st["guessed"] = self.last_guess
        return r

    def took_loop(self, s, took, decided, env):
        if self.walking and self.depth == self.level and self.steps_out and "took" not in self.steps_out[-1]:
            st = self.steps_out[-1]
            st["took"] = bool(took)
            if self.decided != decided and self.last_guess:
                st["guess"], st["guessed"] = self.last_guess

    def truthy(self, v, node=None, env=None, js=True):
        if isinstance(v, Sym) and v.tag == "bool" and " is a" in v.label:     # isinstance(stub, T): guess yes, unless recursing on the same function
            cur = self.stack[-1] if self.stack else ""
            if cur and self.stack.count(cur) >= 3:
                return False
            return self.assume(node, env, v.label, self.stack.count(cur) < 2 if cur else True)
        return super().truthy(v, node, env, js)


# --------------------------------------------------------------------- the walk


def value_of(text):
    """What a reader typed as an example: JSON, or a Python literal, else the words themselves."""
    t = text.strip()
    if t == "":
        return MISSING
    try:
        return json.loads(t)
    except ValueError:
        pass
    try:
        return ast.literal_eval(t)
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return t


def shape_kind(sh):
    return ("a list" if sh.uses & LISTY or "[]" in sh.kids
            else "a table" if any(x.startswith("[") and x != "[]" for x in sh.kids) or sh.uses & TABLEY
            else "text" if sh.uses & TEXTY
            else "a number" if sh.uses & NUMBERY
            else "waited for" if sh.uses & WAITY else "")


def fields(sh, at, out, depth=0):
    for key, k in sh.kids.items():
        here = f"{at}{key}" if key.startswith("[") else f"{at}.{key}" if at else key
        kinds = shape_kind(k)
        if key != "[]" or k.uses or not k.kids:
            out.append({"at": here, "is": kinds, "uses": sorted(u for u in k.uses if u not in ("for", "[]"))[:6]})
        if depth < 6 and len(out) < 80:
            fields(k, here, out, depth + 1)
    return out


def source(w, path, span):
    if not span:
        return ""
    a, b = span[0], span[2]
    w.src(path, a)                                  # loads the file's lines
    lines = w.lines.get(path) or []
    if a == b and 0 < a <= len(lines):
        return lines[a - 1][span[1]:span[3]].strip()[:60]
    return w.src(path, a)[:60] + " …"


def walk(project, sid, inputs=None, flips=None):
    w = Walk(project, sid)
    s, node = w.sym, w.node
    if not isinstance(node, ir.Function):
        return {"error": "Only a function or a method can be walked."}
    for k, v in (flips or {}).items():
        m = re.match(r"^(.*):(\d+):(\d+)$", str(k))
        if m:
            w.flips[(m[1], int(m[2]), int(m[3]))] = bool(v)
    params = [p for p in node.params if p.kind != "self"]
    if s.cls and params and params[0].name in ("self", "cls"):
        params = params[1:]
    given = {str(k): str(v) for k, v in (inputs or {}).items()}
    args, kw, rows, pos_open = [], {}, [], True
    for p in params:
        v = value_of(given.get(p.name, "")) if p.kind in ("", "kwonly") else MISSING
        rows.append({"name": p.name, "type": p.type[:80], "kind": p.kind, "given": v is not MISSING,
                     "default": source(w, s.path, p.default.span) if p.default is not None and p.default.span else ""})
        if p.kind in ("star", "starstar"):
            pos_open = False
            continue
        if p.kind == "kwonly" or not pos_open:
            if v is not MISSING:
                kw[p.name] = v
        else:
            args.append(v)
    while args and args[-1] is MISSING:
        args.pop()
    at = ir.Call(s.span, ir.Name(s.span, s.name), [], [])
    env = Env(None, s.path)
    me, result, throws, stopped = None, MISSING, None, None
    t0 = time.time()
    try:
        if s.cls and s.kind == "method":
            if s.role == "constructor":
                me = Obj(s.cls)
                fn = Fn(node, Env(None, s.path), s.path, me, s.id, s.cls)
            elif "classmethod" in s.decorators:
                fn = Fn(node, Env(None, s.path), s.path, Cls(s.cls), s.id, s.cls)
            elif s.role == "static":
                fn = Fn(node, Env(None, s.path), s.path, None, s.id, s.cls)
            else:
                w.setup = True
                try:
                    me = w.instantiate(Cls(s.cls), [], {}, at, env)
                except (Thrown, Budget, RecursionError, ReturnX):
                    me = Obj(s.cls)
                w.setup = False
                fn = Fn(node, Env(None, s.path), s.path, me, s.id, s.cls)
        else:
            fn = Fn(node, Env(None, s.path), s.path, sid=s.id)
        result = w.call_fn(fn, args, kw, at, env)
    except Budget as e:
        if e.reason == "depth":
            stopped = "It stopped: the calls went too deep to follow. What it found so far is below."
        elif e.reason == "list":
            stopped = "It stopped: a list grew larger than one walk follows. What it found so far is below."
        else:
            stopped = f"It stopped after {w.steps:,} steps, the most one walk takes{' (or 12 seconds)' if time.time() - t0 > SECONDS - 1 else ''}. What it found so far is below."
    except Thrown as e:
        throws = w.show(e.value)
    except RecursionError:
        stopped = "It stopped: the calls went too deep to follow. What it found so far is below."
    except Exception as e:                      # a corner of the language the interpreter does not know yet
        if DEBUG:
            raise
        stopped = f"It stopped at something CodeLens cannot follow yet ({type(e).__name__}). What it found so far is below."
    shapes, same = [], {}
    for r in w.roots:
        sh = r["shape"]
        fs = fields(sh, "", [])
        top_kind = shape_kind(sh)
        top_uses = sorted(u for u in sh.uses if u not in ("for", "[]"))[:6]
        if not fs and not top_kind and not top_uses:
            continue
        if not fs or top_uses or (top_kind and all(f["at"].startswith("[") for f in fs)):
            fs.insert(0, {"at": r["label"] or "value", "is": top_kind, "uses": top_uses})
        key = (r["kind"], r["label"], r["call"])
        if key in same:                             # the same call made again: one shape, every field read from either
            got = same[key]["fields"]
            got += [x for x in fs if x["at"] not in {g["at"] for g in got}]
            continue
        same[key] = {"kind": r["kind"], "label": r["label"], "call": r["call"], "path": r["path"], "line": r["line"], "group": r["group"], "fields": fs}
        shapes.append(same[key])
    for x in shapes:
        x["fields"] = x["fields"][:60]
    branches = [{"key": f"{v['path']}:{k[1]}:{k[2]}", "path": v["path"], "line": k[1], "label": v["label"][:120], "value": bool(v["value"]),
                 "flipped": k in w.flips, "here": v["path"] == s.path and s.span[0] <= k[1] <= s.span[2]}
                for k, v in w.assumptions.items()]
    return {
        "groups": GROUPS,
        "sid": sid, "name": s.name, "qual": s.qual, "path": s.path, "span": s.span, "js": w.js,
        "params": rows, "self": w.show(me) if me is not None else None,
        "steps": w.steps_out, "more": w.more, "empty": isinstance(node.body, list) and not node.body,
        "calls": w.calls,
        "inside": sorted(w.inside.values(), key=lambda x: -x["n"])[:40],
        "shapes": shapes[:30],
        "branches": branches[:60],
        "returns": w.show(result) if result is not MISSING and throws is None and stopped is None else None,
        "throws": throws, "stopped": stopped, "count": w.steps,
    }
