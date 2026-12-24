"""Per-file pass: who is each name?

Walks one FileIR with a chain of scopes and produces
  * symbols   - functions, classes, components, constants ... things you can click on
  * bindings  - every variable, with the places it is written and read
  * sites     - every call / render / mention, described by a `Ref`

A Ref is a small tuple saying what an expression points at, *without* looking at other files:

    ("sym", sid)               something defined in this file
    ("imp", level, mod, name)  something imported ("" = the module itself)
    ("star", mods, name)       maybe from one of these `import *` modules
    ("ext", name)              a name nobody here defines: builtins, globals
    ("attr", ref | None, x)    .x of that thing
    ("inst", ref)              an instance of that class
    ("many", ref)              a list, map or channel of those             (go, rust)
    ("multi", refs)            several values at once: a go result list     (go, rust)
    ("item", ref)              one out of many                              (go, rust)
    ("nth", ref, i)            one of several values                        (go, rust)
    ("ret", ref)               whatever calling that returns
    ("super", sid)             the parent of that class

passes/link.py later turns refs into real targets across files - like a linker does with object files.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

from .. import ir


@dataclass(slots=True)
class Symbol:
    id: str
    name: str
    qual: str
    kind: str                    # function method component hook class interface type enum struct variable module
    path: str
    span: tuple
    name_span: tuple
    parent: str = ""             # enclosing symbol id, "" at module level
    cls: str = ""                # owning class id for methods
    doc: str = ""
    params: list = field(default_factory=list)      # [(name, type, default text?, kind)]
    returns: str = ""
    is_async: bool = False
    role: str = ""
    lang: str = ""
    ref: Optional[tuple] = None          # variables: what the value is.  functions: what they return
    ret_type: Optional[tuple] = None
    decorators: list = field(default_factory=list)
    hash: str = ""
    anonymous: bool = False


@dataclass(slots=True)
class Binding:
    id: int
    name: str
    kind: str                    # param local import function class global external
    owner: str                   # symbol whose scope it lives in
    defs: list = field(default_factory=list)
    uses: list = field(default_factory=list)
    ref: Optional[tuple] = None


@dataclass(slots=True)
class Site:
    owner: str
    kind: str                    # call new render ref
    ref: tuple
    span: tuple
    name: str


@dataclass(slots=True)
class ClassInfo:
    bases: list = field(default_factory=list)        # refs
    base_names: list = field(default_factory=list)   # text
    members: dict = field(default_factory=dict)      # name -> symbol id
    fields: dict = field(default_factory=dict)       # name -> ref | None


@dataclass(slots=True)
class FileFacts:
    path: str
    lang: str
    symbols: list = field(default_factory=list)
    classes: dict = field(default_factory=dict)
    sites: list = field(default_factory=list)
    imports: list = field(default_factory=list)      # [(level, module, [names], line)]
    exports: dict = field(default_factory=dict)
    star_exports: list = field(default_factory=list)
    top: dict = field(default_factory=dict)          # module-level name -> ref
    package: str = ""
    loc: int = 0
    errors: int = 0
    raws: dict = field(default_factory=dict)
    has_main: bool = False
    jsx: bool = False
    web: dict = field(default_factory=dict)          # filled by passes/routes.py
    loose: list = field(default_factory=list)        # go, rust: [(method id, its type)] when the type is in another file
    impls: list = field(default_factory=list)        # rust: [(type, trait ref, trait name)], `impl Trait for Type`
    dispatch_tables: dict = field(default_factory=dict)  # var sid -> [target ref, ...]
    events: list = field(default_factory=list)       # ("on"|"emit", owner sid, event name, target ref | None, span)


class Env:
    __slots__ = ("parent", "kind", "owner", "names", "cls", "fn", "outer", "globals")

    def __init__(self, parent, kind, owner, cls="", fn=None):
        self.parent, self.kind, self.owner, self.names = parent, kind, owner, {}
        self.cls = cls or (parent.cls if parent else "")
        self.fn = self if kind in ("function", "module") else fn or (parent.fn if parent else self)
        self.globals = set()

    def lookup(self, name):
        e = self
        while e is not None:
            b = e.names.get(name)
            if b is not None:
                return b
            e = e.parent
        return None


ANON = {"lambda", "=>", "->"}
_TYPE_WRAP = re.compile(r"^(?:Optional|Promise|Awaitable|Annotated|Final|ClassVar|Readonly|Partial|React\.FC|FC)\s*[\[<](.+)[\]>]$")


class NamePass:
    def __init__(self, file: ir.FileIR, source_lines: Optional[list] = None):
        self.file = file
        self.lines = source_lines or []
        self.py = file.lang == "python"
        self.seq = file.lang in ("go", "rust")       # a name exists from its declaration on, not in the whole block
        self.facts = FileFacts(path=file.path, lang=file.lang, exports=file.exports, star_exports=file.star_exports,
                               package=file.package, errors=file.errors, raws=file.raws, loc=len(self.lines))
        self.bindings: list = []
        self.at: dict = {}               # (line, col) of a name -> binding id
        self.module_sid = f"{file.path}::"
        self._ids: dict = {}
        self._stars: list = []
        self._refs_seen: set = set()
        self._inner: dict = {}
        self._by_sid: dict = {}
        self._later: Optional[list] = None   # function bodies waiting for the code around them to be read
        self._then_import: dict = {}         # id(function) -> the module `import("x").then(...)` hands it

    # -------------------------------------------------------------- utilities

    def later(self, work):
        """A function body runs when it is called, after the code around it has defined every name, so it is read then:
        a call to a function written further down the file still finds it."""
        if self._later is None:
            work()
        else:
            self._later.append(work)

    def settle(self, saved):
        """Read the bodies the scope just finished put off, then go back to the scope around it."""
        while self._later:
            self._later.pop(0)()
        self._later = saved

    def bind(self, env, name, kind, span=None, ref=None):
        b = env.names.get(name)
        if b is None:
            b = Binding(len(self.bindings), name, kind, env.owner)
            self.bindings.append(b)
            env.names[name] = b
        if b.ref is None and ref is not None:
            b.ref = ref
        if span is not None:
            self._mark(b, span, True)
        return b

    def _mark(self, b, span, write):
        (b.defs if write else b.uses).append(span)
        self.at[(span[0], span[1])] = b.id

    def use(self, env, name, span):
        b = env.lookup(name)
        if b is None:
            root = env
            while root.parent is not None:
                root = root.parent
            b = Binding(len(self.bindings), name, "external", "")
            self.bindings.append(b)
            root.names[name] = b
            if self.file.lang == "java" and env.cls and name[:1].islower():
                b.ref = ("attr", ("inst", ("sym", env.cls)), name)
            elif self.file.lang == "rust" and name in HERE:
                b.ref = ("imp", 0, name, "")
            elif self._stars:
                b.ref = ("star", tuple(self._stars), name)
            else:
                b.ref = ("ext", name)
        self._mark(b, span, False)
        return b

    def new_symbol(self, node, name, kind, env, cls="", **kw) -> Symbol:
        parent = self._by_sid.get(env.owner)
        base = self._by_sid.get(cls) if cls else parent
        loose = getattr(node, "owner", "") if not cls and isinstance(node, ir.Function) else ""
        qual = f"{base.qual}.{name}" if base is not None and base.qual else f"{loose}.{name}" if loose else name
        sid = f"{self.file.path}::{qual}"
        n = self._ids.get(sid, 0)
        self._ids[sid] = n + 1
        if n:
            sid += f"#{n + 1}"
        s = Symbol(id=sid, name=name, qual=qual, kind=kind, path=self.file.path, span=node.span,
                   name_span=getattr(node, "name_span", node.span) or node.span, parent=env.owner if parent and parent.qual else "",
                   cls=cls, lang=self.file.lang, hash=self._hash(node.span), **kw)
        self.facts.symbols.append(s)
        self._by_sid[sid] = s
        return s

    def _hash(self, span):
        if not self.lines:
            return ""
        text = "\n".join(ln.strip() for ln in self.lines[span[0] - 1:span[2]])
        return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=6).hexdigest()

    def hint_sites(self, text, env, span):
        """Python `x: Table`, `-> list[Row]`, `"Batch"`: each class or alias a type hint names is used where the hint is."""
        if not text or text.startswith("wraps:"):
            return
        for m in _HINT_NAME.finditer(text):
            head, *rest = m.group(0).split(".")
            b = env.lookup(head)
            if head in PRIMITIVES or b is None or b.ref is None or b.kind in ("param", "external"):
                continue
            self.site(env, "ref", b.ref, span, head)            # `Role.ADMIN`: Role is used, and so is ADMIN
            ref = b.ref
            for x in rest:
                ref = ("attr", ref, x)
            if rest:
                self.site(env, "ref", ref, span, rest[-1])

    def hoisted(self, b, env, kind, span, name):
        """`printHelp()` at the top of a script, above `function printHelp()`: the name is declared already but its
        symbol is made only when the declaration is read, so the link is made once the scope has been read."""
        if b is not None and b.ref is None and b.kind in ("function", "class") and not self.py and self._later is not None:
            self._later.append(lambda: self.site(env, kind, b.ref, span, name))

    def site(self, env, kind, ref, span, name):
        if ref is None:
            return
        if kind == "ref":
            key = (env.owner, ref)
            if key in self._refs_seen:
                return
            self._refs_seen.add(key)
        self.facts.sites.append(Site(env.owner, kind, ref, span, name))

    # ------------------------------------------------------------------- refs

    def type_ref(self, text, env):
        t = (text or "").strip().strip("'\"")
        if self.seq:
            return self.static_type(t, env)
        for _ in range(4):
            m = _TYPE_WRAP.match(t)
            if not m:
                break
            t = m.group(1).strip()
        t = re.sub(r"\s*\|\s*(None|null|undefined)\b", "", t)
        t = re.sub(r"[<\[].*$", "", t).rstrip("*&? ").replace("const ", "").replace("struct ", "").strip()
        if not t or not re.fullmatch(r"[A-Za-z_][\w.]*", t) or t in PRIMITIVES:
            return None
        head, *rest = t.split(".")
        b = env.lookup(head)
        r = b.ref if b is not None and b.ref else ("ext", head)
        for a in rest:
            r = ("attr", r, a)
        return ("inst", r)

    def static_type(self, t, env, depth=0):
        """Go and Rust say the type of nearly everything, so read more out of it: what is in the list, what is in the box."""
        t = re.sub(r"^(?:[&*]|'\w+\s|mut\s|dyn\s|impl\s|const\s|\.\.\.|for<[^>]*>\s*)+", "", t.strip()).strip()
        if not t or depth > 5:
            return None
        if t[0] == "(" and t[-1] == ")":
            return ("multi", tuple(self.static_type(x, env, depth + 1) for x in commas(t[1:-1])))
        if self.file.lang == "go":
            m = re.match(r"(?:\[[^\]]*\]|map\[(?:[^\[\]]|\[[^\]]*\])*\]|(?:<-)?chan(?:<-)?\s)\s*(.+)$", t, re.S)
            if m:
                return ("many", self.static_type(m[1], env, depth + 1))
            t = re.sub(r"\[.*$", "", t, flags=re.S)
        else:
            if t[0] == "[" and t[-1] == "]":
                return ("many", self.static_type(t[1:-1].split(";")[0], env, depth + 1))
            m = re.match(r"([\w:]+)\s*<(.*)>", t, re.S)
            t = t.split(" + ")[0]
            if m:
                leaf, args = m[1].split("::")[-1], [a for a in commas(m[2]) if not a.startswith("'")]
                if leaf in BOXES and args:
                    return self.static_type(args[0], env, depth + 1)
                if leaf in MANY and args:
                    return ("many", self.static_type(re.sub(r"^Item\s*=\s*", "", args[-1]), env, depth + 1))
                t = m[1]
            t = t.replace("::", ".")
        if not re.fullmatch(r"[A-Za-z_][\w.]*", t) or t in PRIMITIVES or t in STATIC_PRIMITIVES:
            return None
        head, *rest = t.split(".")
        if head == "Self" and env.cls:
            return ("inst", ("sym", env.cls))
        b = env.lookup(head)
        r = b.ref if b is not None and b.ref else ("imp", 0, head, "") if self.file.lang == "rust" and head in HERE else \
            ("star", tuple(self._stars), head) if self._stars else ("ext", head)
        for a in rest:
            r = ("attr", r, a)
        return ("inst", r)

    def not_function(self, e, env) -> bool:
        """rust: in a::b, `a` is a crate, a module or a type. Never a function, even when one has that name."""
        if self.file.lang != "rust" or not isinstance(e.obj, ir.Name) or not 0 < e.obj.span[2] <= len(self.lines):
            return False
        if not self.lines[e.obj.span[2] - 1][e.obj.span[3]:].startswith("::"):
            return False
        b = env.lookup(e.obj.id)
        if b is None:
            return False
        if b.kind == "function":
            return True
        return bool(b.ref) and b.ref[0] == "sym" and any(s.id == b.ref[1] and s.kind == "function" for s in self.facts.symbols)

    def static_ref(self, e, env):
        if self.file.lang == "rust" and isinstance(e, ir.Name):
            if e.id in HERE:
                return ("imp", 0, e.id, "")
            if e.id == "Self" and env.cls:
                return ("sym", env.cls)
        if isinstance(e, ir.Unary) and e.op in ("&", "*", "?", "&mut"):
            return self.ref(e.x, env)
        if isinstance(e, ir.Unary) and e.op == "<-":
            return ("item", self.ref(e.x, env))
        if isinstance(e, ir.Index):
            r = self.ref(e.obj, env)
            return r if isinstance(e.index, ir.Slice) or r is None else ("item", r)
        if isinstance(e, ir.Cast):
            return self.type_ref(e.type, env) if e.type else self.ref(e.x, env)
        if isinstance(e, ir.ListLit) and e.items:
            r = self.ref(e.items[0], env)
            return ("many", r) if r else None
        if isinstance(e, ir.Binary) and e.op == "*" and isinstance(e.left, ir.ListLit):
            return self.ref(e.left, env)
        if isinstance(e, ir.Call) and isinstance(e.fn, ir.Attr) and not e.is_new and self.file.lang == "rust":
            if e.fn.name in SAME:                          # x.unwrap(), x.clone(), xs.iter(): still the same thing to us
                return self.ref(e.fn.obj, env)
            if e.fn.name in ONE_OF:
                r = self.ref(e.fn.obj, env)
                return ("item", r) if r else None
        return False

    def ref(self, e, env):
        if self.seq:
            r = self.static_ref(e, env)
            if r is not False:
                return r
        if isinstance(e, ir.Name):
            if e.id in ("self", "cls", "this") and env.cls:
                b = env.lookup(e.id)
                if b is None or b.kind == "param" or b.kind == "external":
                    return ("inst", ("sym", env.cls))
            if e.id == "super" and env.cls:
                return ("super", env.cls)
            b = env.lookup(e.id)
            if b is None:
                if self.file.lang == "java" and env.cls and e.id[:1].islower():
                    return ("attr", ("inst", ("sym", env.cls)), e.id)
                return ("star", tuple(self._stars), e.id) if self._stars else ("ext", e.id)
            return b.ref
        if isinstance(e, ir.Attr):
            if self.not_function(e, env):                  # rocket::build() inside `fn rocket()`: the crate, not the function
                return ("attr", ("imp", 0, e.obj.id, ""), e.name)
            return ("attr", self.ref(e.obj, env), e.name)
        if isinstance(e, ir.Call):
            if isinstance(e.fn, ir.Name) and e.fn.id == "super" and env.cls:
                return ("super", env.cls)
            mod = _required(e)
            if mod:
                return ("imp", 0, mod, "*cjs")
            lazy = _lazy_import(e)
            if lazy:
                return ("imp", 0, lazy, "default")
            r = self.ref(e.fn, env)
            if r is None:
                return None
            if e.is_new:
                return ("inst", r)
            wrapped = _wrapped(e) if not self.seq else None
            if wrapped is not None and isinstance(wrapped, ir.Name):       # memo(Thing), connect(...)(Thing)
                return self.ref(wrapped, env)
            return ("ret", r)
        if isinstance(e, (ir.Await, ir.Cast)):
            return self.ref(e.x, env)
        if isinstance(e, ir.Ternary):
            return self.ref(e.a, env) or self.ref(e.b, env)
        if isinstance(e, ir.Binary) and e.op in ("or", "??", "and"):
            return self.ref(e.left, env) or self.ref(e.right, env)
        return None

    # ------------------------------------------------------------ declarations

    def declare(self, stmts, env):
        """Names that exist in this scope before any statement runs."""
        if self.py:
            skip = set()
            found = []
            for n in (x for s in stmts for x in ir.walk(s, into_functions=False)):
                if isinstance(n, ir.Scope):
                    skip.update(n.names)
                elif isinstance(n, (ir.Function, ir.Class)):
                    if n.name not in ANON:
                        found.append((n.name, "function" if isinstance(n, ir.Function) else "class"))
                elif isinstance(n, ir.Assign):
                    found += [(x.id, "local") for t in n.targets for x in ir.target_names(t)]
                elif isinstance(n, ir.AssignExpr):
                    found += [(x.id, "local") for x in ir.target_names(n.target)]
                elif isinstance(n, ir.Loop) and n.target is not None:
                    found += [(x.id, "local") for x in ir.target_names(n.target)]
                elif isinstance(n, ir.With):
                    found += [(x.id, "local") for _, t in n.items for x in ir.target_names(t)]
                elif isinstance(n, ir.Handler) and n.name is not None:
                    found += [(x.id, "local") for x in ir.target_names(n.name)]
            env.globals |= skip
            for name, kind in found:
                if name not in skip:
                    self.bind(env, name, kind)
            return
        for s in stmts:
            if isinstance(s, ir.Function) and s.name not in ANON:
                self.bind(env, s.name, "function")
            elif isinstance(s, ir.Class):
                self.bind(env, s.name, "class")
            elif isinstance(s, ir.Assign) and s.decl and (not self.seq or env.kind == "module"):
                tgt = env.fn if s.decl == "var" else env
                for t in s.targets:
                    for x in ir.target_names(t):
                        self.bind(tgt, x.id, "local")

    # --------------------------------------------------------------- statements

    def run(self) -> FileFacts:
        env = Env(None, "module", self.module_sid)
        mod = Symbol(id=self.module_sid, name=self.file.path.rsplit("/", 1)[-1], qual="", kind="module", path=self.file.path,
                     span=(1, 0, max(1, len(self.lines)), 0), name_span=(1, 0, 1, 0), lang=self.file.lang, doc=self.file.doc)
        first = self.file.body[0] if self.file.body else None
        if self.py and isinstance(first, ir.ExprStmt) and isinstance(first.x, ir.Const) and isinstance(first.x.value, str):
            mod.doc = first.x.value.strip()
        self._by_sid[self.module_sid] = mod
        self.facts.symbols.append(mod)
        for s in self.file.body:
            if isinstance(s, ir.Import):
                self._import(s, env)
        self.declare(self.file.body, env)
        saved, self._later = self._later, []
        for s in sorted(self.file.body, key=lambda s: not isinstance(s, ir.Class)) if self.seq else self.file.body:
            self.stmt(s, env)
        self.settle(saved)
        for name, b in env.names.items():
            if b.kind != "external":
                self.facts.top[name] = b.ref
        for name, r in self._inner.items():                  # rust: mod x { ... } in the same file
            self.facts.top.setdefault(name, r)
        for owner, trait in self.file.impls:
            r, name = self.ref(trait, env), ir.dotted(trait)
            b = env.lookup(owner)
            info = self.facts.classes.get(b.ref[1]) if b is not None and b.ref and b.ref[0] == "sym" else None
            if info is None:
                self.facts.impls.append((owner, r, name))
            elif name not in info.base_names:
                info.bases.append(r)
                info.base_names.append(name)
        if self.file.type_uses:
            self.type_sites(env)
        self.facts.symbols.sort(key=lambda s: (s.kind != "module", s.span[0], s.span[1]))
        return self.facts

    def type_sites(self, env):
        """A type named in the code is a use of it: `body: Body` in a function's parameters means the function uses
        `Body`. Each use goes under the innermost definition around it, found in one sweep down the file."""
        syms = sorted((s for s in self.facts.symbols if s.kind != "module"), key=lambda s: (s.span[0], s.span[1], -s.span[2], -s.span[3]))
        open_, i = [], 0
        loose = self.file.lang in ("c", "java")             # names from other files arrive by include or package
        for parts, sp in sorted(self.file.type_uses, key=lambda u: u[1]):
            tag = self.file.lang == "c" and parts[0].startswith("struct ")           # c `struct x`: only a struct, union or enum is called x there
            head = parts[0][7:] if tag else parts[0]
            b = env.names.get(head)
            if b is None and loose:
                b = self.use(env, head, sp)                      # from an included header
            if b is None or b.ref is None or b.kind == "external" and not loose or tag and b.kind not in ("class", "external"):
                continue
            here = (sp[0], sp[1])
            while i < len(syms) and (syms[i].span[0], syms[i].span[1]) <= here:
                while open_ and (open_[-1].span[2], open_[-1].span[3]) < (syms[i].span[0], syms[i].span[1]):
                    open_.pop()
                open_.append(syms[i])
                i += 1
            while open_ and (open_[-1].span[2], open_[-1].span[3]) < here:
                open_.pop()
            ref = b.ref
            for p in parts[1:]:
                ref = ("attr", ref, p)
            self.site(Env(None, "module", open_[-1].id if open_ else self.module_sid), "ref", ref, sp, parts[-1] if len(parts) > 1 else head)

    def _import(self, s, env):
        names = [n for n, _, _ in s.names]
        self.facts.imports.append((s.level, s.module, names, s.span[0]))
        if s.whole:
            b = self.bind(env, s.whole, "import", ref=("imp", s.level, s.module if s.whole != s.module.split(".")[0] or not self.py
                                                       else s.whole, ""))
            b.defs.append(s.span)
        for name, local, span in s.names:
            if name == "*":
                self._stars.append((s.level, s.module))
                continue
            self.bind(env, local, "import", span=span, ref=("imp", s.level, s.module, name))

    def block(self, stmts, env):
        if not stmts:
            return
        if self.py:
            for s in stmts:
                self.stmt(s, env)
            return
        inner = Env(env, "block", env.owner)
        self.declare(stmts, inner)
        for s in stmts:
            self.stmt(s, inner)
        if env.owner == self.module_sid and self.file.lang == "rust":
            for name, b in inner.names.items():
                if b.kind != "external" and b.ref and b.ref[0] == "sym":
                    self._inner.setdefault(name, b.ref)

    def stmt(self, s, env):
        if isinstance(s, ir.Function):
            self.function(s, env)
        elif isinstance(s, ir.Class):
            self.klass(s, env)
        elif isinstance(s, ir.Import):
            if env.kind != "module":
                self._import(s, env.fn if self.py else env)
            elif (s.level, s.module, [n for n, _, _ in s.names], s.span[0]) not in self.facts.imports:
                self._import(s, env)             # an import inside `if` / `try` at module level
        elif isinstance(s, ir.Assign):
            self.assign(s, env)
        elif isinstance(s, ir.ExprStmt):
            self.expr(s.x, env)
        elif isinstance(s, ir.If):
            if env.kind == "module" and isinstance(s.test, ir.Binary) and ir.dotted(s.test.left) == "__name__":
                self.facts.has_main = True
            inner = env
            if self.seq and not isinstance(s.test, ir.Unary) and any(isinstance(x, ir.Match) for x in ir.walk(s.test, into_functions=False)):
                inner = Env(env, "block", env.owner)              # if let Some(x) = ...: x is there for the body alone
            self.expr(s.test, inner)
            self.block(s.body, inner)
            self.block(s.orelse, env)
        elif isinstance(s, ir.Loop):
            scope = env if self.py else Env(env, "block", env.owner)
            if s.iter is not None:
                self.expr(s.iter, scope)
            if s.target is not None:
                self.target(s.target, scope, declare=not self.py and s.fresh, ref=self.looped(s, env) if self.seq else None)
            self.declare(s.init, scope) if not self.py else None
            for x in s.init:
                self.stmt(x, scope)
            if s.test is not None:
                self.expr(s.test, scope)
            self.block(s.body, scope)
            for x in s.update:
                self.stmt(x, scope)
            self.block(s.orelse, scope)
        elif isinstance(s, (ir.Return, ir.Raise)):
            if s.x is not None:
                self.expr(s.x, env)
                if isinstance(s, ir.Return):
                    owner = self._by_sid.get(env.owner)
                    if owner is not None and owner.ret_type is None:
                        r = self.ref(s.x, env)
                        if r and r[0] in ("inst", "ret", "imp"):
                            owner.ret_type = r
        elif isinstance(s, ir.Try):
            self.block(s.body, env)
            for h in s.handlers:
                scope = env if self.py else Env(env, "block", env.owner)
                if h.type is not None:
                    self.expr(h.type, scope)
                if h.name is not None:
                    self.target(h.name, scope, declare=not self.py)
                self.block(h.body, scope)
            self.block(s.orelse, env)
            self.block(s.final, env)
        elif isinstance(s, ir.With):
            scope = env if self.py else Env(env, "block", env.owner)
            for e, t in s.items:
                self.expr(e, scope)
                if t is not None:
                    self.target(t, scope, declare=not self.py, ref=self.ref(e, scope))
            self.block(s.body, scope)
        elif isinstance(s, ir.Later):
            fn = s.x.fn if isinstance(s.x, ir.Call) else None
            if isinstance(fn, ir.Lambda):                         # go func() { ... }()
                self.lambda_(fn, env, None, None, label="goroutine" if s.kind == "go" else "deferred")
                for a in s.x.args:
                    self.expr(a, env)
            else:
                self.expr(s.x, env)
        elif isinstance(s, ir.Switch) and self.seq:
            self.expr(s.subject, env)
            what = self.ref(s.subject, env) if s.subject is not None else None
            for c in s.cases:
                scope = Env(env, "block", env.owner)
                for t in c.tests:
                    if c.binds or self.file.lang == "rust":
                        self.pattern(t, {id(x) for x in c.binds}, scope, what)
                    else:
                        self.expr(t, scope)
                self.expr(c.guard, scope)
                self.block(c.body, scope)
        elif isinstance(s, ir.Switch):
            self.expr(s.subject, env)
            scope = env if self.py else Env(env, "block", env.owner)
            for c in s.cases:
                for t in c.tests:
                    self.expr(t, scope)
                if c.guard is not None:
                    self.expr(c.guard, scope)
            if not self.py:
                self.declare([x for c in s.cases for x in c.body], scope)
            for c in s.cases:
                for x in c.body:
                    self.stmt(x, scope)
        elif isinstance(s, ir.Assert):
            self.expr(s.test, env)
            if s.msg is not None:
                self.expr(s.msg, env)
        elif isinstance(s, ir.Scope):
            pass
        elif isinstance(s, ir.Export):
            if not s.module:
                for local, _ in s.names:
                    b = env.lookup(local)
                    if b is not None:
                        b.uses.append(s.span)
        elif isinstance(s, ir.Block):
            self.block(s.body, env)
        elif not isinstance(s, ir.Jump):
            self.expr(s, env)

    def looped(self, s, env):
        """What one round of `for ... in xs` gets."""
        r = self.ref(s.iter, env)
        one = ("item", r) if r and s.over in ("", "values", "numbered", "pairs", "channel") else None
        return ("multi", (None, one)) if s.over in ("numbered", "pairs") and one else one

    def pattern(self, p, new, env, ref=None):
        """Some(x), Point { x, y }, Shape::Circle(r): names that exist are looked up, the new ones (`new`, by identity) come to be."""
        if isinstance(p, ir.Name):
            if id(p) in new:
                if p.id != "_":
                    env.names.pop(p.id, None)
                    self.bind(env, p.id, "local", span=p.span, ref=ref)
            elif p.id != "_":
                self.expr(p, env)
        elif isinstance(p, ir.Call):
            r, name = self.ref(p.fn, env), p.fn.name if isinstance(p.fn, ir.Attr) else p.fn.id if isinstance(p.fn, ir.Name) else ""
            if name not in ("Some", "Ok", "Err"):
                self.expr(p.fn, env)
            inner = ref if name in ("Some", "Ok") and len(p.args) == 1 else None
            for a in p.args:
                self.pattern(a, new, env, inner)
            for k, v in p.kwargs:
                self.pattern(v, new, env, ("attr", ("inst", r), k) if r else None)
        elif isinstance(p, (ir.TupleLit, ir.ListLit)):
            for i, x in enumerate(p.items):
                self.pattern(x, new, env, ("nth", ref, i) if ref and isinstance(p, ir.TupleLit) else ("item", ref) if ref else None)
        elif isinstance(p, (ir.Unary, ir.Spread, ir.Cast)):
            self.pattern(p.x, new, env, ref)
        elif isinstance(p, ir.Binary) and p.op in ("as", "or"):
            self.pattern(p.left, new, env, ref)
            self.pattern(p.right, new, env, ref)
        elif p is not None:
            self.expr(p, env)

    def assign(self, s, env):
        if s.decl == "field" and env.kind != "class":
            s.decl = "let"
        value = s.value
        name = s.targets[0].id if len(s.targets) == 1 and isinstance(s.targets[0], ir.Name) else ""
        module_level = env.kind == "module"
        sym = None
        inner = _wrapped(value) if isinstance(value, ir.Call) and not self.seq else None
        if name and isinstance(inner, ir.Lambda) and s.decl != "field":
            # const save = useCallback(() => {...}, [])   ->   a function called save
            inner.fn.name = name
            inner.fn.name_span = s.targets[0].span
            self.bind(env, name, "function", span=s.targets[0].span)
            self.expr(value, env, named=(inner, name))
            b = env.lookup(name)
            if inner.fn.sid:
                b.ref = ("sym", inner.fn.sid)
            return
        ref = self.ref(value, env) if value is not None else None
        if s.type.startswith("wraps:"):
            b = env.lookup(s.type[6:])
            ref = b.ref if b is not None else None
        elif s.type and (ref is None or ref[0] == "ret"):
            ref = self.type_ref(s.type, env) or ref
        here = self.seq and bool(s.decl) and env.kind not in ("module", "class")
        if self.py and s.type:
            self.hint_sites(s.type, env, s.targets[0].span if s.targets else s.span)
        if module_level and name and (s.decl or self.py) and s.op == "=" and name not in ("default",) \
                and not (ref and ref[0] == "imp"):
            if env.lookup(name) is None or env.lookup(name).ref is None:
                sym = self.new_symbol(s, name, "variable", env, ref=ref)
                sym.name_span = s.targets[0].span
                ref = ("sym", sym.id)
        if isinstance(value, ir.DictLit) and name:
            fns = [(k.value, v.fn) for k, v in value.items if isinstance(k, ir.Const) and isinstance(v, ir.Lambda)]
            if fns and not self.seq:
                holder = sym or self.new_symbol(s, name, "variable", env)
                holder.name_span = s.targets[0].span
                info = self.facts.classes.setdefault(holder.id, ClassInfo())
                for k, v in value.items:
                    if isinstance(v, ir.Lambda) and isinstance(k, ir.Const):
                        self.function(v.fn, env, name=str(k.value), owner_cls=holder.id)
                        info.members[str(k.value)] = v.fn.sid
                    else:
                        if k is None:
                            pass
                        elif not isinstance(k, ir.Const):
                            self.expr(k, env)
                        self.expr(v, env)
                trefs = [("sym", v.fn.sid) if isinstance(v, ir.Lambda) and v.fn.sid else self.ref(v, env)
                         for k, v in value.items if isinstance(k, ir.Const) and (isinstance(v, ir.Lambda) or isinstance(v, (ir.Name, ir.Attr)))]
                trefs = [r for r in trefs if r is not None]
                if len(trefs) >= 2:
                    self.facts.dispatch_tables[holder.id] = trefs
                ref = ("sym", holder.id)
                self.target(s.targets[0], env, declare=False, ref=ref)
                return
        if value is not None:
            self.expr(value, env)
            if isinstance(value, ir.DictLit) and sym is not None:
                trefs = [self.ref(v, env) for k, v in value.items if isinstance(k, ir.Const) and isinstance(v, (ir.Name, ir.Attr))]
                trefs = [r for r in trefs if r is not None]
                if len(trefs) >= 2:
                    self.facts.dispatch_tables[sym.id] = trefs
        for t in s.targets:
            if s.op != "=":
                self.expr(t, env)
            if isinstance(t, ir.DictPat) and value is not None:
                mod = _required(value)
                self._pattern_refs(t, env, ("imp", 0, mod, "") if mod else ref, cjs=bool(mod))
            elif isinstance(t, ir.TupleLit) and value is not None:
                for x, mod in zip(t.items, _required_all(value)):
                    if isinstance(x, ir.DictPat) and mod:
                        self._pattern_refs(x, env, ("imp", 0, mod, ""), cjs=True)
            if here and self.file.lang == "rust":            # `let x = x.trim()`: a new x, not the old one changed
                for x in ir.target_names(t):
                    env.names.pop(x.id, None)
            if self.seq and isinstance(t, ir.TupleLit) and isinstance(value, (ir.TupleLit, ir.ListLit)) and len(value.items) == len(t.items):
                ref = ("multi", tuple(self.ref(v, env) for v in value.items))
            self.target(t, env, declare=here, ref=ref)

    def _pattern_refs(self, t, env, ref, cjs):
        if ref is None:
            return
        for key, x in t.items:
            if isinstance(x, ir.Name):
                b = env.lookup(x.id)
                if b is not None and b.ref is None:
                    b.ref = ("imp", 0, ref[2], key) if cjs else ("attr", ref, key)

    def target(self, t, env, declare, ref=None):
        """Record a write. `declare` creates the name here (block-scoped loop variables)."""
        if isinstance(t, ir.Name):
            if self.seq and t.id == "_":
                return
            if declare:
                self.bind(env, t.id, "local", span=t.span, ref=ref)
                return
            b = env.lookup(t.id)
            if b is None or (self.py and t.id in env.fn.globals):
                root = env
                while root.parent is not None:
                    root = root.parent
                b = root.names.get(t.id) or self.bind(root, t.id, "global")
            if b.kind == "external":
                b.kind = "global"
            if ref is not None and (b.ref is None or b.ref[0] == "ext"):
                b.ref = ref
            self._mark(b, t.span, True)
        elif isinstance(t, (ir.TupleLit, ir.ListLit)):
            for i, x in enumerate(t.items):
                r = None if not self.seq or ref is None else ref[1][i] if ref[0] == "multi" and i < len(ref[1]) else ("nth", ref, i)
                self.target(x, env, declare, r)
        elif isinstance(t, ir.Spread):
            self.target(t.x, env, declare)
        elif isinstance(t, ir.DefaultPat):
            self.expr(t.default, env)
            self.target(t.target, env, declare)
        elif isinstance(t, ir.DictPat):
            for _, x in t.items:
                self.target(x, env, declare)
            if t.rest is not None:
                self.target(t.rest, env, declare)
        elif isinstance(t, ir.Attr):
            self.expr(t, env)
            if isinstance(t.obj, ir.Name) and t.obj.id in ("self", "this") and env.cls:
                info = self.facts.classes.get(env.cls)
                if info is not None and info.fields.get(t.name) is None:
                    info.fields[t.name] = ref
        elif t is not None:
            self.expr(t, env)

    # ---------------------------------------------------------- functions, classes

    def function(self, fn, env, name="", owner_cls="", anonymous=False):
        name = name or fn.name
        cls = owner_cls or (env.cls if env.kind == "class" else "")
        if fn.owner and not cls:
            b = env.lookup(fn.owner)
            cls = b.ref[1] if b is not None and b.ref and b.ref[0] == "sym" and b.ref[1] in self.facts.classes else ""
        kind = "method" if cls or fn.owner else "function"
        if not self.py and self.file.lang in ("javascript", "typescript"):
            if not cls and re.match(r"use[A-Z]", name):
                kind = "hook"
            elif name[:1].isupper() and _returns_jsx(fn):
                kind = "component"
                self.facts.jsx = True
        sym = self.new_symbol(fn, name, kind, env, cls=cls, doc=fn.doc, returns=fn.returns, is_async=fn.is_async, role=fn.role,
                              anonymous=anonymous)
        if fn.owner and not cls:
            self.facts.loose.append((sym.id, fn.owner))
        sym.params = [(p.name, p.type, p.default.span if p.default is not None else None, p.kind) for p in fn.params]   # where the default is written
        sym.decorators = [ir.dotted(d.fn if isinstance(d, ir.Call) else d) for d in fn.decorators]
        fn.sid = sym.id
        if fn.returns:
            sym.ret_type = self.type_ref(fn.returns, env)
        if cls:
            info = self.facts.classes.get(cls)
            if info is not None:
                info.members[name] = sym.id
        elif not anonymous and not fn.owner:
            self.bind(env, name, "function", span=fn.name_span, ref=("sym", sym.id))
            b = env.lookup(name)
            if b.ref is None or b.ref[0] != "sym":
                b.ref = ("sym", sym.id)
        for d in fn.decorators:
            self.expr(d, env)
        outer = env.parent if env.kind == "class" and self.py else env
        fenv = Env(outer, "function", sym.id, cls=cls if cls in self.facts.classes else env.cls)
        self.later(lambda: self.body(fn, fenv, env))
        return sym

    def body(self, fn, fenv, outer):
        def_env = Env(outer, "block", fenv.owner, cls=fenv.cls)
        for i, p in enumerate(fn.params):
            if p.default is not None:
                self.expr(p.default, def_env)
            tref = self.type_ref(p.type, outer) if p.type else None
            if i == 0 and fenv.cls and self.py and p.name in ("self", "cls"):
                tref = ("inst", ("sym", fenv.cls))
            for x in ir.target_names(p.target):
                if self.seq and x.id == "_":
                    continue
                self.bind(fenv, x.id, "param", span=x.span, ref=tref if isinstance(p.target, ir.Name) else None)
            for x in ir.walk(p.target):
                if isinstance(x, ir.DefaultPat):
                    self.expr(x.default, def_env)
        if self.py:
            for p in fn.params:
                self.hint_sites(p.type, fenv, p.span)
            self.hint_sites(fn.returns, fenv, fn.name_span)
        mod = self._then_import.pop(id(fn), "")
        if mod and fn.params and isinstance(fn.params[0].target, ir.DictPat):       # import("./x").then(({ fn }) => ...)
            for key, x in fn.params[0].target.items:
                b = fenv.names.get(x.id) if isinstance(x, ir.Name) else None
                if b is not None:
                    b.kind, b.ref = "local", ("imp", 0, mod, key)
        self.declare(fn.body, fenv)
        saved, self._later = self._later, []
        for s in fn.body:
            self.stmt(s, fenv)
        self.settle(saved)

    def klass(self, c, env):
        sym = self.new_symbol(c, c.name, c.kind, env, doc=c.doc)
        sym.decorators = [ir.dotted(d.fn if isinstance(d, ir.Call) else d) for d in c.decorators]
        c.sid = sym.id
        info = ClassInfo()
        self.facts.classes[sym.id] = info
        self.bind(env, c.name, "class", span=c.name_span, ref=("sym", sym.id))
        env.lookup(c.name).ref = ("sym", sym.id)
        if self.file.lang == "c" and env.kind == "module":   # `struct x` by its tag; enum constants stand for their enum
            for x in ([c.aka] if c.aka else []) + [x.id for s in c.body if c.kind == "enum" and isinstance(s, ir.Assign)
                                                   for t in s.targets for x in ir.target_names(t)]:
                self.bind(env, x, "class", ref=("sym", sym.id))
        for b in c.bases:
            info.bases.append(self.ref(b, env))
            info.base_names.append(ir.dotted(b) or (ir.dotted(b.fn) if isinstance(b, ir.Call) else "") or "?")
            if not isinstance(b, ir.Name) or b.id.isidentifier():
                self.expr(b, env)
        for d in c.decorators:
            self.expr(d, env)
        cenv = Env(env, "class", sym.id, cls=sym.id)
        fields = [s for s in c.body if isinstance(s, ir.Assign)]
        for s in fields:
            for t in s.targets:
                for x in ir.target_names(t):
                    self.bind(cenv, x.id, "field")
                    info.fields[x.id] = self.type_ref(s.type, env) if s.type else self.ref(s.value, env) if s.value is not None else None
        for s in c.body:
            if isinstance(s, ir.Function):
                info.members.setdefault(s.name, "")
        # the constructor first, so the types of self.x are known when the other methods are read
        order = sorted(c.body, key=lambda s: 0 if isinstance(s, ir.Function) and s.role == "constructor" else 1)
        for s in order:
            self.stmt(s, cenv)

    # --------------------------------------------------------------- expressions

    def expr(self, e, env, named=None):
        if e is None or isinstance(e, (str, ir.Const)):
            return
        if isinstance(e, ir.Name):
            b = self.use(env, e.id, e.span)
            self.hoisted(b, env, "ref", e.span, e.id)
            if b.ref and (b.kind in ("function", "import", "class") or self.seq and b.kind == "external"
                          or b.kind == "local" and b.ref[0] == "imp" and b.ref[3] not in ("", "*cjs")
                          or b.kind == "external" and self.file.lang == "c"
                          or b.kind in ("local", "global") and b.ref[0] == "sym" and b.owner == self.module_sid):
                self.site(env, "ref", b.ref, e.span, e.id)
            return
        if isinstance(e, ir.Attr):
            if not self.not_function(e, env):
                self.expr(e.obj, env)
            r = self.ref(e, env)
            if r and r[1] is not None and r[1][0] in (("inst", "imp", "sym", "ret", "attr", "item", "nth", "at", "many") if self.seq else ("inst", "imp", "sym", "attr", "ret")):
                self.site(env, "ref", r, e.name_span, e.name)
            return
        if isinstance(e, ir.Call):
            if isinstance(e.fn, ir.Attr) and e.fn.name == "then" and e.args and isinstance(e.args[0], ir.Lambda) and _required(e.fn.obj):
                self._then_import[id(e.args[0].fn)] = _required(e.fn.obj)
            r = self.ref(e.fn, env)
            name = e.fn.name if isinstance(e.fn, ir.Attr) else e.fn.id if isinstance(e.fn, ir.Name) else ""
            if isinstance(e.fn, ir.Name) and e.fn.id == "super" and self.py:
                self.use(env, "super", e.fn.span)
            else:
                nspan = e.fn.name_span if isinstance(e.fn, ir.Attr) else e.fn.span
                if r is not None:
                    self.site(env, "new" if e.is_new else "call", r, nspan, name)
                elif isinstance(e.fn, ir.Name):
                    self.hoisted(env.lookup(e.fn.id), env, "new" if e.is_new else "call", nspan, name)
                tag = e.args[0] if e.args and self.file.lang in ("javascript", "typescript") and (
                    isinstance(e.fn, ir.Attr) and name == "createElement" and isinstance(e.fn.obj, ir.Name) and e.fn.obj.id == "React"
                    or isinstance(e.fn, ir.Name) and name in ("createElement", "jsx", "jsxs", "jsxDEV", "_jsx", "_jsxs")) else None
                if isinstance(tag, (ir.Name, ir.Attr)):          # `React.createElement(Shell, props)` is what `<Shell />` is made into: it draws `Shell`
                    self.site(env, "render", self.ref(tag, env), tag.name_span if isinstance(tag, ir.Attr) else tag.span, tag.name if isinstance(tag, ir.Attr) else tag.id)
                if isinstance(e.fn, ir.Attr):
                    self.expr(e.fn.obj, env)
                elif isinstance(e.fn, ir.Name):
                    self.use(env, e.fn.id, e.fn.span)
                else:
                    self.expr(e.fn, env)
            for a in e.args:
                if isinstance(a, ir.Lambda):
                    self.lambda_(a, env, e, named)
                else:
                    self.expr(a, env)
            for k, v in e.kwargs:
                if self.seq and isinstance(v, ir.Lambda):
                    self.lambda_(v, env, None, None, label=k)
                else:
                    self.expr(v, env)
            if e.args and name in ("on", "once", "addEventListener", "subscribe", "listen", "emit", "dispatchEvent", "trigger", "publish"):
                a0 = e.args[0]
                if isinstance(a0, ir.Call) and isinstance(a0.fn, ir.Name) and a0.fn.id == "CustomEvent" and a0.args:
                    a0 = a0.args[0]
                ev = a0.value.strip() if isinstance(a0, ir.Const) and a0.type in ("str", "char") and isinstance(a0.value, str) else ""
                if 1 <= len(ev) <= 64 and "\n" not in ev:
                    if name in ("on", "once", "addEventListener", "subscribe", "listen") and len(e.args) >= 2:
                        cb = e.args[1]
                        cref = ("sym", cb.fn.sid) if isinstance(cb, ir.Lambda) and cb.fn.sid else self.ref(cb, env) if isinstance(cb, (ir.Name, ir.Attr)) else None
                        if cref is not None:
                            self.facts.events.append(("on", env.owner, ev, cref, e.span))
                    elif name in ("emit", "dispatchEvent", "trigger", "publish"):
                        self.facts.events.append(("emit", env.owner, ev, None, e.span))
            return
        if isinstance(e, ir.Match):
            self.expr(e.x, env)
            self.pattern(e.pattern, {id(x) for x in e.binds}, env, self.ref(e.x, env))
            return
        if isinstance(e, ir.Lambda):
            self.lambda_(e, env, None, named)
            return
        if isinstance(e, ir.JSX):
            if e.tag_expr is not None:
                r = self.ref(e.tag_expr, env)
                sp = e.tag_expr.name_span if isinstance(e.tag_expr, ir.Attr) else e.tag_expr.span
                self.site(env, "render", r, sp, e.tag)
                root = ir.root_name(e.tag_expr)
                if root is not None:
                    self.use(env, root.id, root.span)
            for name, v, _ in e.attrs:
                if isinstance(v, ir.Lambda):
                    self.lambda_(v, env, None, None, label=f"{name} handler")
                else:
                    self.expr(v, env)
            for c in e.children:
                self.expr(c, env)
            return
        if isinstance(e, ir.Comp):
            inner = Env(env, "block", env.owner)
            for t, it, conds in e.gens:
                self.expr(it, inner)
                self.target(t, inner, declare=True)
                for c in conds:
                    self.expr(c, inner)
            if e.key is not None:
                self.expr(e.key, inner)
            self.expr(e.elt, inner)
            return
        if isinstance(e, ir.AssignExpr):
            if e.value is not None:
                self.expr(e.value, env)
            if e.op != "=":
                self.expr(e.target, env)
            self.target(e.target, env, declare=False)
            return
        if isinstance(e, ir.DictLit):
            for k, v in e.items:
                if k is not None:
                    self.expr(k, env)
                if isinstance(v, ir.Lambda) and isinstance(k, ir.Const):
                    self.lambda_(v, env, None, None, label=str(k.value))
                else:
                    self.expr(v, env)
            return
        if isinstance(e, (ir.Function, ir.Class, ir.Assign, ir.Switch, ir.Import)) or self.seq and isinstance(e, STATEMENTS):
            self.stmt(e, env)
            return
        for c in ir.children(e):
            self.expr(c, env)

    def lambda_(self, e, env, call, named, label=""):
        fn = e.fn
        if named is not None and named[0] is e:
            self.function(fn, env, name=named[1], anonymous=True)
            return
        if not fn.is_expr and fn.span[2] - fn.span[0] >= 2:
            # a multi-line callback deserves to be something you can click on
            if not label and call is not None:
                callee = ir.dotted(call.fn) or (call.fn.name if isinstance(call.fn, ir.Attr) else "")
                first = call.args[0] if call.args else None
                if isinstance(first, ir.Const) and first.type == "str" and len(str(first.value)) < 40:
                    label = f"{callee}('{first.value}')"
                else:
                    label = f"{callee} callback" if callee else "callback"
            self.function(fn, env, name=label or "callback", anonymous=True)
            return
        fenv = Env(env, "function", env.owner, cls=env.cls)
        self.body(fn, fenv, env)


PRIMITIVES = {"int", "str", "float", "bool", "bytes", "None", "Any", "object", "dict", "list", "tuple", "set", "string",
              "number", "boolean", "any", "unknown", "void", "never", "null", "undefined", "char", "long", "double", "short",
              "unsigned", "signed", "size_t", "byte", "var", "String", "Integer", "Object", "Promise"}

STATEMENTS = (ir.If, ir.Loop, ir.Return, ir.Block, ir.Later, ir.ExprStmt, ir.Raise, ir.Jump)       # rust: a block can be a value

HERE = {"crate", "super"}                        # rust: where a path begins when it is about this repository

STATIC_PRIMITIVES = {"error", "any", "bool", "rune", "uint", "uintptr", "int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64",
                     "float32", "float64", "complex64", "complex128", "func", "interface", "struct", "i8", "i16", "i32", "i64", "i128", "isize",
                     "u8", "u16", "u32", "u64", "u128", "usize", "f32", "f64", "fn", "Fn", "FnMut", "FnOnce"}
# rust types that hold one other thing, and types that hold many
BOXES = {"Box", "Rc", "Arc", "RefCell", "Cell", "Mutex", "RwLock", "Option", "Result", "Pin", "Ref", "RefMut", "MutexGuard", "RwLockReadGuard",
         "RwLockWriteGuard", "OnceCell", "OnceLock", "LazyLock", "Lazy", "Weak", "ManuallyDrop", "NonNull", "Reverse", "State", "Json", "Extension",
         "Data", "Cow", "Poll", "Wrapping"}
MANY = {"Vec", "VecDeque", "HashMap", "HashSet", "BTreeMap", "BTreeSet", "LinkedList", "BinaryHeap", "Iterator", "IntoIterator", "Receiver", "Sender",
        "SmallVec", "IndexMap", "Stream", "Iter", "IntoIter", "Peekable", "UnboundedReceiver", "UnboundedSender"}
SAME = {"unwrap", "expect", "clone", "as_ref", "as_mut", "as_deref", "as_deref_mut", "borrow", "borrow_mut", "lock", "read", "write", "to_owned",
        "unwrap_or_default", "unwrap_or_else", "unwrap_or", "into", "iter", "iter_mut", "into_iter", "values", "values_mut", "ok", "ok_or", "ok_or_else",
        "map_err", "context", "with_context", "filter", "rev", "skip", "take", "peekable", "enumerate", "cloned", "copied", "into_inner", "get_mut_ref",
        "by_ref", "drain", "to_vec", "as_slice", "as_mut_slice", "chain", "lock_unpoisoned", "upgrade", "downgrade", "inspect", "or_else", "await"}
ONE_OF = {"get", "get_mut", "first", "last", "first_mut", "last_mut", "pop", "next", "remove", "pop_front", "pop_back", "find", "nth", "peek", "entry",
          "or_insert_with", "or_insert", "recv", "max_by_key", "min_by_key"}


def commas(t: str) -> list:
    """Split `A, B<C, D>` at the commas that are not inside something."""
    out, depth, at = [], 0, 0
    for i, c in enumerate(t):
        if c in "<([{":
            depth += 1
        elif c in ")]}" or c == ">" and t[i - 1:i] not in ("-", "="):
            depth -= 1
        elif c == "," and not depth:
            out.append(t[at:i].strip())
            at = i + 1
    out.append(t[at:].strip())
    return [x for x in out if x]


# wrappers that return (roughly) the function you hand them
WRAPPERS = {"useCallback", "memo", "forwardRef", "React.memo", "React.forwardRef", "React.useCallback", "debounce", "throttle",
            "asyncHandler", "catchAsync", "observer", "cache", "withAuth", "React.cache"}


def _wrapped(call):
    """memo(X) -> X, useCallback(fn, deps) -> fn, connect(..)(X) -> X"""
    if not isinstance(call, ir.Call) or not call.args:
        return None
    a = call.args[0]
    d = ir.dotted(call.fn)
    if d in WRAPPERS or re.match(r"(with[A-Z]|.*[hH]andler$)", d or ""):
        return _wrapped(a) if isinstance(a, ir.Call) else a if isinstance(a, (ir.Lambda, ir.Name)) else None
    if isinstance(call.fn, ir.Call) and ir.dotted(call.fn.fn) == "connect":
        return a if isinstance(a, ir.Name) else None
    return None


def _required(e):
    if isinstance(e, ir.Await):
        e = e.x
    if isinstance(e, ir.Call) and isinstance(e.fn, ir.Name) and e.fn.id in ("require", "import") and e.args \
            and isinstance(e.args[0], ir.Const) and isinstance(e.args[0].value, str):
        return e.args[0].value
    return ""


_HINT_NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


def _required_all(e) -> list:
    """`await Promise.all([import("./x"), import("./y")])`: the module each place in the answer comes from."""
    if isinstance(e, ir.Await):
        e = e.x
    if isinstance(e, ir.Call) and ir.dotted(e.fn) == "Promise.all" and e.args and isinstance(e.args[0], (ir.ListLit, ir.TupleLit)):
        return [_required(x) for x in e.args[0].items]
    return []


def _lazy_import(e):
    """lazy(() => import("./Page")) and next/dynamic"""
    if ir.dotted(e.fn) in ("lazy", "React.lazy", "dynamic", "loadable") and e.args and isinstance(e.args[0], ir.Lambda):
        for x in ir.walk(e.args[0].fn):
            if isinstance(x, ir.Call):
                m = _required(x)
                if m:
                    return m
    return ""


def _returns_jsx(fn) -> bool:
    for s in fn.body:
        for x in ir.walk(s, into_functions=False):
            if isinstance(x, ir.JSX):
                return True
    return False
