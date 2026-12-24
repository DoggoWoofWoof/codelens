"""The shared IR: one small tree that every language is lowered into.

This is the heart of CodeLens. A *frontend* (frontends/python.py, frontends/javascript.py, ...)
turns source text into these nodes. Everything after that - name resolution, the call graph,
flowcharts, the Python view, the model builder, the screen renderer - only ever looks at the IR.
So a new language gets every lens for free, and a new lens works for every language.

Every node carries a `span`: (first_line, first_col, last_line, last_col). Lines are 1-based and
columns are 0-based characters. The span is what links a picture back to the code.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Iterator, Optional

Span = tuple  # (l0, c0, l1, c1)
NOSPAN: Span = (0, 0, 0, 0)


@dataclass(slots=True)
class Node:
    span: Span


# ---------------------------------------------------------------- expressions

@dataclass(slots=True)
class Name(Node):
    id: str


@dataclass(slots=True)
class Const(Node):
    value: Any
    type: str  # str int float bool null regex ellipsis char type (go, rust: a type used as a value)


@dataclass(slots=True)
class Attr(Node):
    obj: Node
    name: str
    optional: bool = False       # a?.b
    name_span: Span = NOSPAN


@dataclass(slots=True)
class Index(Node):
    obj: Node
    index: Node
    optional: bool = False


@dataclass(slots=True)
class Slice(Node):
    lo: Optional[Node]
    hi: Optional[Node]
    step: Optional[Node]


@dataclass(slots=True)
class Call(Node):
    fn: Node
    args: list                   # positional; may hold Spread
    kwargs: list                 # [(name, expr)]; name None means **spread
    is_new: bool = False
    optional: bool = False


@dataclass(slots=True)
class Binary(Node):
    op: str                      # normalised: == != < + and or ?? in "not in" is "is not" instanceof ...
    left: Node
    right: Node
    whole: bool = False          # go, rust: a division of whole numbers drops the rest


@dataclass(slots=True)
class Unary(Node):
    op: str                      # - + ~ not typeof void delete & * &mut <- (go: receive) ? (rust: give the error back)
    x: Node


@dataclass(slots=True)
class Ternary(Node):
    test: Node
    a: Node
    b: Node


@dataclass(slots=True)
class ListLit(Node):
    items: list


@dataclass(slots=True)
class TupleLit(Node):
    items: list


@dataclass(slots=True)
class SetLit(Node):
    items: list


@dataclass(slots=True)
class DictLit(Node):
    items: list                  # [(key expr | None for a spread, value)]


@dataclass(slots=True)
class Template(Node):
    parts: list                  # str | Node      f"..." and `...`


@dataclass(slots=True)
class Lambda(Node):
    fn: "Function"


@dataclass(slots=True)
class Await(Node):
    x: Node


@dataclass(slots=True)
class Yield(Node):
    x: Optional[Node]
    delegate: bool = False


@dataclass(slots=True)
class Spread(Node):
    x: Node


@dataclass(slots=True)
class Comp(Node):
    kind: str                    # list set dict gen
    elt: Node
    key: Optional[Node]          # dict comprehensions only
    gens: list                   # [(target, iter, [conditions])]


@dataclass(slots=True)
class JSX(Node):
    tag: str                     # "" for a fragment
    tag_expr: Optional[Node]     # Name / Attr when the tag is a component
    attrs: list                  # [(name | None for spread, expr | None, span)]
    children: list               # Node (text arrives as Const str)


@dataclass(slots=True)
class Cast(Node):
    x: Node
    type: str


@dataclass(slots=True)
class AssignExpr(Node):
    """An assignment used as a value: walrus, i++, a = b = c."""
    target: Node
    op: str                      # "=" "+=" ... "++" "--"
    value: Optional[Node]
    prefix: bool = False


@dataclass(slots=True)
class Match(Node):
    """Does a value have this shape? If so, its parts get names: rust's `if let Some(x) = find()`."""
    pattern: Node                # written as an expression: Some(x)
    x: Node
    binds: list = field(default_factory=list)        # the Names in the pattern that are new variables


@dataclass(slots=True)
class Raw(Node):
    """Something a frontend does not model. Keeps the text, plus any sub-expressions it found."""
    text: str
    parts: list = field(default_factory=list)


# ------------------------------------------------- patterns (assignment targets)

@dataclass(slots=True)
class DictPat(Node):
    items: list                  # [(key str, target)]
    rest: Optional[Node] = None


@dataclass(slots=True)
class DefaultPat(Node):
    target: Node
    default: Node


# ----------------------------------------------------------------- statements

@dataclass(slots=True)
class Assign(Node):
    targets: list                # more than one for a = b = value
    value: Optional[Node]
    op: str = "="
    decl: str = ""               # const let var field result (go: a result with a name) ... or "" when it is not a declaration
    type: str = ""


@dataclass(slots=True)
class ExprStmt(Node):
    x: Node


@dataclass(slots=True)
class If(Node):
    test: Node
    body: list
    orelse: list


@dataclass(slots=True)
class Loop(Node):
    kind: str                    # each while dowhile count
    target: Optional[Node]
    iter: Optional[Node]
    test: Optional[Node]
    init: list
    update: list
    body: list
    orelse: list
    over: str = ""               # what an `each` goes over: "" the items, keys, values, pairs (key and value), numbered
                                 # (place and item), places, times (0 up to a number), channel (until it is closed)
    fresh: bool = True           # the target is a new variable
    is_async: bool = False
    label: str = ""              # what `break outer` calls it


@dataclass(slots=True)
class Return(Node):
    x: Optional[Node]


@dataclass(slots=True)
class Raise(Node):
    x: Optional[Node]


@dataclass(slots=True)
class Jump(Node):
    kind: str                    # break continue goto pass fallthrough
    label: str = ""


@dataclass(slots=True)
class Handler(Node):
    type: Optional[Node]
    name: Optional[Node]
    body: list


@dataclass(slots=True)
class Try(Node):
    body: list
    handlers: list
    orelse: list
    final: list


@dataclass(slots=True)
class With(Node):
    items: list                  # [(expr, target | None)]
    body: list
    is_async: bool = False


@dataclass(slots=True)
class Case(Node):
    tests: list                  # empty list = default
    body: list
    guard: Optional[Node] = None
    binds: list = field(default_factory=list)        # rust: the Names in the tests that are new variables


@dataclass(slots=True)
class Switch(Node):
    subject: Optional[Node]      # None: go's `select`, where each case waits for a channel
    cases: list
    label: str = ""
    falls: bool = True           # a case runs on into the next one unless it says `break`


@dataclass(slots=True)
class Later(Node):
    """go: `defer f()` runs when the function is left, `go f()` runs beside it."""
    kind: str                    # defer go
    x: Node


@dataclass(slots=True)
class Assert(Node):
    test: Node
    msg: Optional[Node]


@dataclass(slots=True)
class Scope(Node):
    """global / nonlocal"""
    kind: str
    names: list


@dataclass(slots=True)
class Block(Node):
    body: list


@dataclass(slots=True)
class Param(Node):
    target: Node                 # Name, or a pattern when destructured
    default: Optional[Node] = None
    type: str = ""
    kind: str = ""               # "" star starstar kwonly self (go, rust: the object a method is called on)

    @property
    def name(self) -> str:
        return self.target.id if isinstance(self.target, Name) else "{...}"


@dataclass(slots=True)
class Function(Node):
    name: str
    params: list
    body: list
    name_span: Span = NOSPAN
    is_async: bool = False
    is_generator: bool = False
    is_expr: bool = False        # arrow function / lambda with a bare expression body
    is_arrow: bool = False
    decorators: list = field(default_factory=list)
    returns: str = ""
    doc: str = ""
    role: str = ""               # method static getter setter constructor
    sid: str = ""                # symbol id, filled in by passes/names.py
    owner: str = ""              # go, rust: the type this is a method of, which is written somewhere else


@dataclass(slots=True)
class Class(Node):
    name: str
    bases: list
    body: list                   # Function and Assign(decl="field") and others
    name_span: Span = NOSPAN
    decorators: list = field(default_factory=list)
    doc: str = ""
    kind: str = "class"          # class interface struct enum type
    kwargs: list = field(default_factory=list)
    sid: str = ""
    aka: str = ""                # c: the struct's own tag when a typedef gives it another name


@dataclass(slots=True)
class Import(Node):
    module: str                  # as written: "..utils", "./api", "react"
    names: list                  # [(name, alias, span)]; name "*" = everything, "default" = default export
    whole: str = ""              # local name when the module itself is bound (import x as y)
    level: int = 0               # python relative import dots


@dataclass(slots=True)
class Export(Node):
    """JS export lists. `export const x` is a plain declaration plus an entry in FileIR.exports."""
    names: list                  # [(local, exported)]
    module: str = ""             # re-export source


@dataclass(slots=True)
class FileIR:
    path: str
    lang: str
    body: list
    exports: dict = field(default_factory=dict)      # exported name -> local name | (module, name)
    star_exports: list = field(default_factory=list)  # modules re-exported with *
    errors: int = 0                                   # syntax errors tree-sitter recovered from
    raws: dict = field(default_factory=dict)          # unmodelled node type -> count
    package: str = ""                                 # java and go package
    doc: str = ""                                     # what the file says about itself at the top
    impls: list = field(default_factory=list)         # rust: [(type name, trait expression)]
    type_uses: list = field(default_factory=list)     # typescript, c, java: [(("Scope",) or ("ns", "Scope"), span)], each type named; c tags as ("struct x",), and macros #if tests or arrays are sized by


# -------------------------------------------------------------------- walking

_FIELDS: dict = {}


def _child_fields(cls) -> tuple:
    got = _FIELDS.get(cls)
    if got is None:
        skip = {"span", "name_span", "type", "doc", "op", "kind", "id", "sid", "decl", "role", "returns", "binds", "label", "owner", "over"}
        # Handler.type and Raise.x are nodes; most other `type`s are strings
        got = tuple(f.name for f in fields(cls) if f.name not in skip or (cls is Handler and f.name == "type"))
        _FIELDS[cls] = got
    return got


def _collect(v, out: list):
    if isinstance(v, Node):
        out.append(v)
    elif type(v) is list or type(v) is tuple:
        for x in v:
            if isinstance(x, Node):
                out.append(x)
            elif type(x) is list or type(x) is tuple:
                _collect(x, out)


def children(node: Node) -> list[Node]:
    """Direct child nodes in source order (as far as the field order allows)."""
    out: list[Node] = []
    for name in _child_fields(type(node)):
        v = getattr(node, name)
        if isinstance(v, Node):
            out.append(v)
        elif type(v) is list or type(v) is tuple:
            _collect(v, out)
    return out


def walk(node, into_functions: bool = True) -> Iterator[Node]:
    """Every node below `node`, itself included. Accepts a list of nodes as well."""
    stack = list(reversed(node)) if type(node) is list else [node]
    pop = stack.pop
    extend = stack.extend
    append = stack.append
    while stack:
        n = pop()
        yield n
        if not into_functions and isinstance(n, (Function, Class)):
            continue
        kids: list[Node] = []
        for name in _child_fields(type(n)):
            v = getattr(n, name)
            if isinstance(v, Node):
                kids.append(v)
            elif type(v) is list or type(v) is tuple:
                _collect(v, kids)
        if len(kids) == 1:
            append(kids[0])
        elif kids:
            extend(reversed(kids))


def target_names(t: Optional[Node]) -> list:
    """Every Name a pattern binds: `[a, {b: c}]` -> a, c."""
    if t is None:
        return []
    if isinstance(t, Name):
        return [t]
    if isinstance(t, (TupleLit, ListLit)):
        return [n for x in t.items for n in target_names(x)]
    if isinstance(t, Spread):
        return target_names(t.x)
    if isinstance(t, DefaultPat):
        return target_names(t.target)
    if isinstance(t, DictPat):
        return [n for _, x in t.items for n in target_names(x)] + target_names(t.rest)
    if isinstance(t, Cast):
        return target_names(t.x)
    return []


def dotted(e: Optional[Node]) -> str:
    """`a.b.c` as text when the expression is a plain chain of names, else ''."""
    parts = []
    while isinstance(e, Attr):
        parts.append(e.name)
        e = e.obj
    if isinstance(e, Name):
        parts.append(e.id)
        return ".".join(reversed(parts))
    return ""


def root_name(e: Optional[Node]) -> Optional[Name]:
    """The variable at the bottom of a[0].b.c -> a."""
    while isinstance(e, (Attr, Index)):
        e = e.obj
    if isinstance(e, Unary) and e.op == "*":
        return root_name(e.x)
    return e if isinstance(e, Name) else None
