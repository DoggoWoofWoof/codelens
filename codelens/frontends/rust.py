"""Rust -> IR.

What needs care here:
  - Nearly everything is a value: the last line of a block, an `if`, a whole `match`. `let x = match ...` becomes an empty `x` that
    every arm fills, and the last line of a function becomes a Return.
  - Patterns look like expressions, so they are lowered as expressions, together with the names they create (`binds`).
  - Methods are written in `impl` blocks outside their type: they carry its name (`owner`), as in Go.
  - Inside a macro the grammar only sees loose tokens. `sub` hands those to the parser once more, as what they most likely are.
"""
from __future__ import annotations

import re

import tree_sitter_rust as grammar
from tree_sitter import Language

from .. import ir
from .base import CFamily, clean_comment, unescape

INT = re.compile(r"[iu](8|16|32|64|128|size)$")
MAP = re.compile(r"(\w+::)*(\w*HashMap|BTreeMap|IndexMap|DashMap|Map|HeaderMap)\b")
HOLDS = re.compile(r"(?:\w+::)*(?:Box|Rc|Arc|Option|Result|RefCell|Cell|Mutex|RwLock|MutexGuard|RefMut|Ref|RwLockReadGuard|RwLockWriteGuard|Cow|LazyLock|OnceLock|Lazy)\s*<(.*)>$", re.S)
LOOK = {"iter", "iter_mut", "into_iter", "clone", "as_ref", "as_mut", "borrow", "borrow_mut", "lock", "read", "write", "unwrap", "expect", "to_owned", "drain", "by_ref", "unwrap_or_default"}
# macros whose argument number n is a text with {} in it
SAYS = {**dict.fromkeys(("println", "print", "eprintln", "eprint", "format", "panic", "todo", "unimplemented", "unreachable", "format_args", "bail", "anyhow", "eyre", "info", "warn", "error", "debug", "trace"), 0),
        "write": 1, "writeln": 1, "ensure": 1, "log": 1, "event": 1}
ENDS = {"panic", "todo", "unimplemented", "unreachable"}
DICTS = {"hashmap", "btreemap", "indexmap", "phf_map", "collection"}
CODE = {"quote", "quote_spanned", "parse_quote", "macro_rules"}
LINTS = {"allow", "warn", "deny", "forbid", "expect", "inline", "must_use", "doc", "cfg_attr", "rustfmt", "non_exhaustive", "track_caller", "cold", "clippy", "automatically_derived", "cfg", "repr", "ignore", "macro_use", "deprecated"}
BLOCKS = {"match_expression", "if_expression", "block", "loop_expression", "unsafe_block", "const_block"}
LITERALS = {"string_literal", "raw_string_literal", "integer_literal", "float_literal", "boolean_literal", "char_literal"}
ITEMS = {"function_item", "struct_item", "enum_item", "impl_item", "trait_item", "mod_item", "use_declaration", "const_item", "static_item", "type_item", "macro_definition", "let_declaration",
         "expression_statement", "empty_statement", "attribute_item", "inner_attribute_item", "extern_crate_declaration", "foreign_mod_item", "union_item", "function_signature_item"}


class RustFrontend(CFamily):
    lang = "rust"
    grammar = Language(grammar.language())
    comment_types = {"line_comment", "block_comment"}
    op_map = {"&&": "and", "||": "or"}
    null_words: set = set()

    def __init__(self, src, path, within=None, shift=0):
        super().__init__(src, path)
        self.shift = shift
        self.attrs, self.now = [], []                    # what is written in #[...] above the next item
        if within is not None:
            for k in ("file", "scopes", "members", "gives", "owner", "mods", "loops", "quoted", "params_of_type"):
                setattr(self, k, getattr(within, k))
            return
        self.scopes, self.members, self.gives = [{}], {}, {}
        self.owner = ""                                  # the type of the impl block we are in: what `Self` means
        self.mods: list = []                             # names of the modules written right here, mod x { ... }
        self.loops: list = []                            # what `break value` does with the value
        self.quoted: dict = {}                           # id of a text constant -> (the constant, as it is written)
        self.params_of_type: set = set()
        self.look(self.tree.root_node)

    def lower(self):
        f = super().lower()
        said = []
        for c in self.tree.root_node.named_children:
            if c.type not in self.comment_types or not self.text(c).startswith(("//!", "/*!")):
                if c.type not in self.comment_types and c.type != "inner_attribute_item":
                    break
                continue
            said.append(re.sub(r"^//! ?|^/\*!|\*/$", "", self.text(c).rstrip("\n")))
        f.doc = "\n".join(said).strip()
        for name, s in self.consts:                      # constants of a type, written in its impl block
            c = next((c for c in f.body if isinstance(c, ir.Class) and c.name == name), None)
            (c.body if c is not None else f.body).append(s)
        return f

    @property
    def consts(self):
        return self.__dict__.setdefault("_consts", [])

    def look(self, n):
        """Types of fields and what functions give back, before reading any code."""
        for c in self.kids(n):
            if c.type in ("struct_item", "enum_item"):
                body = self.field(c, "body")
                for f in (self.kids(body) if body is not None and c.type == "struct_item" else []):
                    if f.type == "field_declaration":
                        self.members.setdefault(self.text(self.field(f, "name")), self.text(self.field(f, "type")))
            elif c.type == "function_item":
                self.gives.setdefault(self.text(self.field(c, "name")), self.text(self.field(c, "return_type")))
            elif c.type in ("impl_item", "mod_item", "trait_item") and self.field(c, "body") is not None:
                self.look(self.field(c, "body"))

    # ---------------------------------------------------------------- helpers

    def span(self, n):
        a, b, c, d = super().span(n)
        if d == 0 and c > a and self.src[n.end_byte - 1:n.end_byte] == b"\n":      # a comment with its line end
            c, d = c - 1, len(self._lines[c - 2].decode("utf-8", "replace"))
        return (a + self.shift, b, c + self.shift, d) if self.shift else (a, b, c, d)

    def doc_above(self, n):
        out, plain, prev, line = [], [], n.prev_sibling, n.start_point[0]
        while prev is not None and (prev.type in self.comment_types or prev.type == "attribute_item") and line - prev.end_point[0] <= 1:
            t = self.text(prev)
            if prev.type != "attribute_item":
                (out if re.match(r"///(?!/)|/\*\*", t) else plain).append(t.rstrip("\n"))
            line, prev = prev.start_point[0], prev.prev_sibling
        t = clean_comment("\n".join(reversed(out or ([] if any(p.startswith(("//!", "////")) for p in plain) else plain))))
        return re.split(r"(?m)^(?:#+ (?:Examples?|Panics|Safety|Usage)\b|```)", t)[0].strip()

    def typed(self, n) -> str:
        t = " ".join(self.text(n).split()) if n is not None else ""
        return re.sub(r"\bSelf\b(?!::)", self.owner, t) if self.owner else t

    def typeof(self, n) -> str:
        """The type of an expression as text, when it can be seen from this file. "" = don't know."""
        if n is None:
            return ""
        k = n.type
        if k in ("parenthesized_expression", "reference_expression", "try_expression", "await_expression", "unary_expression"):
            return self.typeof(self.kids(n)[-1]) if self.kids(n) else ""
        if k == "identifier":
            t = self.text(n)
            return next((s[t] for s in reversed(self.scopes) if t in s), "")
        if k == "integer_literal":
            return "i32"
        if k == "float_literal":
            return "f64"
        if k == "field_expression":
            return self.members.get(self.text(self.field(n, "field")), "")
        if k == "type_cast_expression":
            return self.text(self.field(n, "type"))
        if k == "struct_expression":
            return self.text(self.field(n, "name"))
        if k == "binary_expression":
            return self.typeof(self.field(n, "left")) or self.typeof(self.field(n, "right"))
        if k == "index_expression":
            m = re.match(r"(?:\w+::)*(?:Vec|VecDeque)\s*<(.*)>$|\[(.*?)(?:;.*)?\]$", self.bare(self.typeof(self.kids(n)[0])), re.S)
            return (m[1] or m[2] or "") if m else ""
        if k == "macro_invocation":
            return "Vec<_>" if self.text(self.field(n, "macro")) == "vec" else "String" if self.text(self.field(n, "macro")) == "format" else ""
        if k == "call_expression":
            f = self.field(n, "function")
            if f.type == "generic_function":
                f = self.field(f, "function")
            if f.type == "field_expression":
                name = self.text(self.field(f, "field"))
                return "usize" if name in ("len", "count", "capacity") else self.typeof(self.field(f, "value")) if name in LOOK else self.gives.get(name, "")
            if f.type == "scoped_identifier" and self.text(self.field(f, "name")) in ("new", "from", "with_capacity", "default", "from_iter"):
                return self.text(self.field(f, "path"))
            return self.gives.get(self.text(f), "")
        return ""

    def bare(self, t: str) -> str:
        """&mut Arc<Mutex<HashMap<K, V>>> -> HashMap<K, V>"""
        for _ in range(6):
            t = re.sub(r"^(?:&\s*|'\w+\s+|mut\s+)+", "", t.strip())
            m = HOLDS.match(t)
            if not m:
                break
            t = m[1]
        return t

    def whole(self, n) -> bool:
        return bool(INT.match(self.bare(self.typeof(n))))

    # -------------------------------------------------------- loose tokens again

    PARTS = {"args": (b"fn _(){_(\n", b"\n)}"), "array": (b"fn _(){[\n", b"\n]}"), "pattern": (b"fn _(){match x {\n", b"\n=>()}}"), "items": (b"\n", b"\n"), "block": (b"fn _(){\n", b"\n}")}

    def sub(self, kind, first, last, change=None):
        """Parse the tokens from `first` to `last` as arguments, items, ...  -> (reader, node) or None."""
        if len(self.mods) + getattr(self, "deep", 0) > 12:
            return None
        head, tail = self.PARTS[kind]
        line, col = self.span(first)[:2]
        text = self.src[first.start_byte:last.end_byte]
        r = RustFrontend(head + b" " * col + (change(text) if change else text) + tail, self.path, self, line - 2)
        r.deep = getattr(self, "deep", 0) + 1
        root = r.tree.root_node
        if root.has_error:
            return None
        if kind == "items":
            return r, root
        b = r.field(r.kids(root)[0], "body")
        if kind == "block":
            return r, b
        x = r.kids(b)[0] if r.kids(b) else None
        while x is not None and x.type == "expression_statement":
            x = r.kids(x)[0]
        if x is None:
            return None
        if kind == "pattern":
            return r, r.kids(r.field(x, "body"))[0]
        return (r, r.field(x, "arguments")) if kind == "args" else (r, x)

    @staticmethod
    def inside(tree) -> list:
        return tree.children[1:-1]

    def parts(self, toks, sep=",") -> list:
        """Loose tokens, cut at the commas. Brackets are one token each, so only `<` needs counting."""
        out, cur = [], []
        for t in toks:
            if t.type == sep:
                out.append(cur)
                cur = []
            elif t.type not in self.comment_types:
                cur.append(t)
        return [p for p in [*out, cur] if p]

    def args(self, tree) -> tuple:
        """What is between the brackets of a macro -> (arguments, named arguments)"""
        toks = [t for t in self.inside(tree) if t.type not in self.comment_types]
        if not toks:
            return [], []
        parts = self.parts(toks)
        if all(len(p) == 1 and (p[0].type in LITERALS or p[0].type == "identifier") for p in parts):
            return [self.expr(p[0]) for p in parts], []
        got = self.sub("args", toks[0], toks[-1])
        if got is not None:
            r, a = got
            return r.arguments(a)
        args, kw = [], []
        for p in parts:
            key = ""
            if len(p) > 2 and p[0].type == "identifier" and p[1].type in ("=", ":"):           # info!(user = %id, target: "x", ...)
                key, p = self.text(p[0]), p[2:]
            if p[0].type in ("%", "?") and len(p) > 1:
                p = p[1:]
            got = self.sub("args", p[0], p[-1])
            x = got[0].arguments(got[1])[0] if got is not None else []
            x = x[0] if x else self.loose(p)
            if key:
                kw.append((key, x))
            else:
                args.append(x)
        return args, kw

    def arguments(self, n) -> tuple:
        args, kw = [], []
        for c in self.kids(n):
            if c.type == "assignment_expression" and self.field(c, "left").type == "identifier":
                kw.append((self.text(self.field(c, "left")), self.expr(self.field(c, "right"))))
            elif c.type != "attribute_item":
                args.append(self.expr(c))
        return args, kw

    def loose(self, toks) -> ir.Raw:
        """Tokens that make no sense on their own: keep the names in them."""
        a, b = self.span(toks[0]), self.span(toks[-1])
        names, stack, last = [], list(reversed(toks)), None
        while stack and len(names) < 60:
            t = stack.pop()
            if t.type == "identifier" and (last is None or last.type not in ("::", ".", "'")):
                names.append(self.name_node(t))
            elif t.type == "token_tree":
                stack.extend(reversed(t.children))
            last = t
        return ir.Raw((*a[:2], *b[2:]), self.src[toks[0].start_byte:toks[-1].end_byte].decode("utf-8", "replace"), names)

    # ----------------------------------------------------------------- macros

    def macro(self, n) -> ir.Node:
        path, tree = self.field(n, "macro"), self.kids(n)[-1]
        name, sp = self.text(path).split("::")[-1], self.span(n)
        fn = ir.Name(self.span(path), name + "!")
        toks = [t for t in self.inside(tree) if t.type not in self.comment_types] if tree.type == "token_tree" else []
        if not toks:
            return ir.ListLit(sp, []) if name == "vec" else ir.Call(sp, fn, [], [])
        if name in ("vec", "smallvec", "arrayvec"):
            got = self.sub("array", toks[0], toks[-1])
            if got is not None:
                x = got[0].expr(got[1])
                x.span = sp
                return x
        if name == "json":
            return self.json(toks, sp)
        if name in CODE:
            return ir.Call(sp, fn, [ir.Raw(self.span(tree), self.text(tree))], [])
        if name in DICTS:
            rows = [self.parts(p, "=>") for p in self.parts(toks)]
            if all(len(r) == 2 for r in rows):
                return ir.DictLit(sp, [tuple(self.one(x) for x in r) for r in rows])
        if name == "matches":
            parts = self.parts(toks)
            got = self.sub("pattern", parts[1][0], toks[-1] if toks[-1].type != "," else parts[-1][-1]) if len(parts) > 1 else None
            if got is not None:
                return got[0].matched(self.one(parts[0]), got[1], sp)
        if name == "select" and tree.children[0].type == "{":
            s = self.select(toks, sp)
            if s is not None:
                return ir.Raw(sp, self.text(n), [s])
        args, kw = self.args(tree)
        at = SAYS.get(name)
        if at is not None:
            at = next((i for i, a in enumerate(args) if i >= at and isinstance(a, ir.Const) and a.type == "str"), None)
            if at is not None:
                said, kw = self.said(args[at], args[at + 1:], kw)
                args = [*args[:at], said]
        if name == "format" and len(args) == 1 and not kw:
            args[0].span = sp
            return args[0]
        return ir.Call(sp, fn, args, kw)

    def one(self, toks) -> ir.Node:
        if len(toks) == 1 and hasattr(self, "x_" + toks[0].type):
            return self.expr(toks[0])
        got = self.sub("args", toks[0], toks[-1])
        a = got[0].arguments(got[1])[0] if got is not None else []
        return a[0] if len(a) == 1 else self.loose(toks)

    def said(self, c, rest, kw) -> tuple:
        """"{} is {name:>5}" and what goes into it -> a Template"""
        raw = self.quoted.get(id(c), (None, None))[1]
        if raw is None or "{" not in raw and "}" not in raw:
            return c, kw
        left, named, parts, i, used, first = iter(rest), dict(kw), [], 0, set(), len(rest)
        for m in re.finditer(r"\{\{|\}\}|\{([^{}]*)\}", raw):
            parts.append(unescape(raw[i:m.start()]))
            i = m.end()
            if m[1] is None:
                parts.append(m[0][0])
                continue
            what, _, spec = (x.strip() for x in m[1].partition(":"))
            if not what:
                x = next(left, None)
            elif what.isdigit():
                x = rest[int(what)] if int(what) < first else None
            elif what in named:
                x = named[what]
                used.add(what)
            else:                                        # {name}: a variable from around here
                before = raw[:m.start(1)]
                line = c.span[0] + before.count("\n")
                col = len(before) - before.rfind("\n") - 1 if "\n" in before else c.span[1] + 1 + len(before)
                x = ir.Name((line, col, line, col + len(what)), what)
            if x is None:
                parts.append(m[0])
                continue
            f = re.fullmatch(r"(.?[<>^])?([+#]*)(0?\d+)?(?:\.(\d+))?([?xXobe]?)\??", spec)
            how = "!r" if spec.endswith("?") else ""
            if f and not how:
                how = "".join((f[1] or "", f[2].replace("+", "+"), f[3] or "", f".{f[4]}f" if f[4] else "", f[5] if f[5] != "?" else ""))
                how = ":" + how if how else ""
            parts.append(ir.Cast(x.span, x, "format" + how) if how else x)
        parts.append(unescape(raw[i:]))
        glued: list = []
        for p in parts:
            if isinstance(p, str) and glued and isinstance(glued[-1], str):
                glued[-1] += p
            elif p != "":
                glued.append(p)
        if all(isinstance(p, str) for p in glued):
            return ir.Const(c.span, "".join(glued), "str"), kw
        return ir.Template(c.span, glued), [(k, v) for k, v in kw if k not in used]

    def json(self, toks, sp) -> ir.Node:
        if len(toks) == 1 and toks[0].type == "token_tree":
            t, inner = toks[0], self.parts(self.inside(toks[0]))
            if t.children[0].type == "{":
                rows = []
                for p in inner:
                    at = next((i for i, x in enumerate(p) if x.type == ":"), None)
                    if at in (None, 0) or at + 1 >= len(p):
                        return self.loose(toks)
                    rows.append((self.one(p[:at]), self.json(p[at + 1:], self.span(p[at + 1]))))
                return ir.DictLit(sp, rows)
            if t.children[0].type == "[":
                return ir.ListLit(sp, [self.json(p, self.span(p[0])) for p in inner])
        if len(toks) == 1 and self.text(toks[0]) == "null":
            return ir.Const(sp, None, "null")
        return self.one(toks)

    def select(self, toks, sp):
        """tokio::select! { msg = rx.recv() => {...}  _ = sleep => ... }: whichever is ready first"""
        cases, i = [], 0
        if len(toks) > 1 and self.text(toks[0]) == "biased":
            toks = toks[2:]
        while i < len(toks):
            j = next((k for k in range(i, len(toks)) if toks[k].type == "=>"), None)
            if j is None or j + 1 >= len(toks):
                return None
            head = toks[i:j]
            end = j + 2 if toks[j + 1].type == "token_tree" and toks[j + 1].children[0].type == "{" else next((k for k in range(j + 1, len(toks)) if toks[k].type == ","), len(toks))
            body, last = toks[j + 1:end], toks[end - 1]
            i = end + 1 if end < len(toks) and toks[end].type == "," else end
            eq = next((k for k, t in enumerate(head) if t.type == "="), None)
            tests, binds = [], []
            self.scopes.append({})
            if eq:
                pat, fut = self.sub("pattern", head[0], head[eq - 1]), head[eq + 1:]
                stop = next((k for k, t in enumerate(fut) if self.text(t) == "if"), len(fut))
                x = self.one(fut[:stop])
                if pat is None:
                    return None
                p = pat[0].patterns(pat[1], binds)[0]
                tests = [ir.Match((*self.span(head[0])[:2], *x.span[2:]), p, x, binds)]
            elif self.text(head[0]) != "else":
                return None
            got = self.sub("block", body[0], body[-1])
            if got is None:
                return None
            steps = got[0].body(got[1], None)
            if len(steps) == 1 and isinstance(steps[0], ir.Block):
                steps = steps[0].body
            self.scopes.pop()
            cases.append(ir.Case((*self.span(head[0])[:2], *self.span(last)[2:]), tests, steps))
        return ir.Switch(sp, None, cases, falls=False)

    def macro_stmt(self, n, give=None) -> list:
        """A macro on a line of its own."""
        path, tree = self.field(n, "macro"), self.kids(n)[-1]
        name, sp = self.text(path).split("::")[-1], self.span(n)
        if name in ENDS:
            return [ir.Raise(sp, self.macro(n))]
        if name == "bail":
            return [ir.Return(sp, self.macro(n))]
        if re.fullmatch(r"(debug_)?assert(_eq|_ne)?", name) and tree.type == "token_tree":
            args, _ = self.args(tree)
            two = name.endswith(("_eq", "_ne"))
            if len(args) > two:
                msg = args[1 + two:]
                said = self.said(msg[0], msg[1:], [])[0] if msg else None
                return [ir.Assert(sp, ir.Binary((*args[0].span[:2], *args[1].span[2:]), "==" if name.endswith("eq") else "!=", args[0], args[1]) if two else args[0], said)]
        if name == "ensure" and tree.type == "token_tree":
            x = self.macro(n)
            if x.args:
                return [ir.If(sp, ir.Unary(x.args[0].span, "not", x.args[0]), [ir.Return(sp, ir.Call(sp, ir.Name(self.span(path), "bail!"), x.args[1:], []))], [])]
        toks = [t for t in self.inside(tree) if t.type not in self.comment_types] if tree.type == "token_tree" else []
        if toks and tree.children[0].type == "{" and name not in DICTS | CODE | SAYS.keys() | {"vec", "json", "select", "matches"} and n.parent is not None and give is None:
            at_top = n.parent.type in ("source_file", "declaration_list") or n.parent.type == "expression_statement" and n.parent.parent is not None and n.parent.parent.type in ("source_file", "declaration_list")
            if at_top or name in ("lazy_static", "thread_local"):                              # items, wrapped in something
                got = self.sub("items", toks[0], toks[-1], lambda t: re.sub(rb"\bstatic ref\b", b"static    ", t))
                if got is not None:
                    return got[0].block(got[1])
        x = self.macro(n)
        if isinstance(x, ir.Raw) and x.parts and isinstance(x.parts[0], ir.Switch):
            return [x.parts[0]]
        return give(x, sp) if give else [ir.ExprStmt(sp, x)]

    def x_macro_invocation(self, n):
        return self.macro(n)

    def s_macro_invocation(self, n):
        return self.macro_stmt(n)

    def s_macro_definition(self, n):
        name = self.field(n, "name")
        return ir.Function(self.span(n), self.text(name) + "!", [], [], name_span=self.span(name), doc=self.doc_above(n))

    # ------------------------------------------------------------------- items

    def stmts(self, n):
        if n is not None and n.type == "attribute_item":
            self.attrs.append(n)
            return []
        if n is None or n.type in self.comment_types or n.type == "inner_attribute_item":
            return []
        self.now, self.attrs = self.attrs, []
        return super().stmts(n)

    def decorators(self) -> list:
        """#[derive(Debug)], #[get("/x")], #[tokio::main]"""
        out = []
        for a in self.now:
            k = self.kids(a)
            if not k or k[0].type != "attribute":
                continue
            path, tree = self.kids(k[0])[0], self.field(k[0], "arguments")
            if self.text(path).split("::")[0] in LINTS:
                continue
            fn = self.expr(path)
            out.append(ir.Call(self.span(a), fn, *self.attribute(tree)) if tree is not None else fn)
        self.now = []
        return out

    def attribute(self, tree) -> tuple:
        args, kw = [], []
        for p in self.parts(self.inside(tree)):
            if len(p) == 3 and p[1].type == "=" and hasattr(self, "x_" + p[2].type):
                kw.append((self.text(p[0]), self.expr(p[2])))
            elif len(p) == 1 and hasattr(self, "x_" + p[0].type):
                args.append(self.expr(p[0]))
            elif len(p) == 2 and p[1].type == "token_tree" and p[0].type == "identifier":
                args.append(ir.Call((*self.span(p[0])[:2], *self.span(p[1])[2:]), self.name_node(p[0]), *self.attribute(p[1])))
            else:
                args.append(ir.Raw((*self.span(p[0])[:2], *self.span(p[-1])[2:]), self.src[p[0].start_byte:p[-1].end_byte].decode("utf-8", "replace")))
        return args, kw

    def named(self, n) -> ir.Node:
        """A type where the IR wants an expression: the trait in `impl Trait for X`, the type in `X::new()`."""
        sp = self.span(n)
        if n.type in ("generic_type", "generic_type_with_turbofish"):
            return self.named(self.field(n, "type"))
        if n.type in ("reference_type", "pointer_type", "bracketed_type", "dynamic_type", "abstract_type", "parenthesized_type", "higher_ranked_trait_bound", "removed_trait_bound"):
            k = [c for c in self.kids(n) if c.type not in ("lifetime", "mutable_specifier", "type_parameters")]
            return self.named(k[-1]) if k else ir.Const(sp, self.text(n), "type")
        if n.type == "qualified_type":
            return self.named(self.field(n, "type"))
        if n.type in ("scoped_type_identifier", "scoped_identifier"):
            return self.x_scoped_identifier(n)
        if n.type in ("type_identifier", "identifier", "self", "crate", "super", "metavariable"):
            return self.x_identifier(n)
        if n.type == "primitive_type":
            return ir.Name(sp, self.text(n))
        return ir.Const(sp, self.text(n), "type")

    def called(self, n) -> str:
        x = self.named(n)
        return x.name if isinstance(x, ir.Attr) else x.id if isinstance(x, ir.Name) else re.sub(r"\W+", "_", self.text(n)).strip("_") or "tuple"

    def s_mod_item(self, n):
        name, body, sp = self.text(self.field(n, "name")), self.field(n, "body"), self.span(n)
        where = "::".join(["self", *self.mods, name])
        if body is None:
            return ir.Import(sp, where, [], whole=name)
        self.mods.append(name)
        self.scopes.append({})
        out = self.block(body)
        self.scopes.pop()
        self.mods.pop()
        head = [ir.Import((*sp[:2], sp[0], sp[1] + 4 + len(name)), "self", [], whole=name)] if name not in ("tests", "test") else []
        return [*head, ir.Block(sp, out)]

    def s_use_declaration(self, n):
        out: dict = {}
        sp = self.span(n)

        def add(module, name, alias, at):
            if not module:
                out.setdefault(("", name, alias), ir.Import(sp, name, [], whole=alias))
            else:
                out.setdefault(module, ir.Import(sp, module, [])).names.append((name, alias, self.span(at)))

        def go(x, base):
            if x is None:
                return
            if x.type == "use_list":
                for c in self.kids(x):
                    go(c, base)
            elif x.type == "scoped_use_list":
                p = self.field(x, "path")
                go(self.field(x, "list"), [*base, *self.segments(p)] if p is not None else base)
            elif x.type == "use_wildcard":
                k = self.kids(x)
                add("::".join([*base, *(self.segments(k[0]) if k else [])]) or "crate", "*", "*", x)
            else:
                p, alias, at = x, "", x
                if x.type == "use_as_clause":
                    p, at = self.field(x, "path"), self.field(x, "alias")
                    alias = self.text(at)
                elif x.type == "scoped_identifier":
                    at = self.field(x, "name")
                full = [*base, *self.segments(p)]
                if full[-1] == "self" and len(full) > 1:                 # use std::io::{self, Read}
                    full = full[:-1]
                if alias != "_":
                    add("::".join(full[:-1]), full[-1], alias or full[-1], at)
                else:
                    out.setdefault("::".join(full[:-1]), ir.Import(sp, "::".join(full[:-1]), []))
        go(self.field(n, "argument"), [])
        for i in out.values():
            i.module = self.from_here(i.module)
        return list(out.values())

    def segments(self, n) -> list:
        return [x.strip() for x in self.text(n).split("::") if x.strip()]

    def from_here(self, module):
        """`super` inside mod x { ... } is still this file."""
        up = 0
        while module.startswith("super") and up < len(self.mods):
            module, up = module[5:].removeprefix("::"), up + 1
        return ("self" + ("::" + module if module else "")) if up and not module.startswith("super") else module

    def s_extern_crate_declaration(self, n):
        name, alias = self.text(self.field(n, "name")), self.field(n, "alias")
        return ir.Import(self.span(n), name, [], whole=self.text(alias) if alias is not None else name)

    def s_foreign_mod_item(self, n):
        return self.block(self.field(n, "body")) if self.field(n, "body") is not None else []

    def s_declaration_list(self, n):
        return self.block(n)

    def s_struct_item(self, n, kind="struct"):
        deco, name, body, members = self.decorators(), self.field(n, "name"), self.field(n, "body"), []
        kids = self.kids(body) if body is not None else []
        if body is not None and body.type == "ordered_field_declaration_list":
            for i, t in enumerate(c for c in kids if c.type not in ("visibility_modifier", "attribute_item")):
                members.append(ir.Assign(self.span(t), [ir.Name(self.span(t), str(i))], None, decl="field", type=self.typed(t)))
        else:
            for f in kids:
                if f.type == "field_declaration":
                    nm = self.field(f, "name")
                    members.append(ir.Assign(self.span(f), [self.name_node(nm)], None, decl="field", type=self.text(self.field(f, "type"))))
        return ir.Class(self.span(n), self.text(name), [], members, name_span=self.span(name), decorators=deco, doc=self.doc_above(n), kind=kind)

    s_union_item = s_struct_item

    def s_enum_item(self, n):
        deco, name, members = self.decorators(), self.field(n, "name"), []
        for v in self.kids(self.field(n, "body")):
            if v.type == "enum_variant":
                nm, value = self.field(v, "name"), self.field(v, "value")
                members.append(ir.Assign(self.span(v), [self.name_node(nm)], self.opt(value), decl="field", type=" ".join(self.text(self.field(v, "body")).split())))
        return ir.Class(self.span(n), self.text(name), [], members, name_span=self.span(name), decorators=deco, doc=self.doc_above(n), kind="enum")

    def s_type_item(self, n):
        if self.owner:                                   # type Item = u32; in an impl block
            return []
        name, t = self.field(n, "name"), self.field(n, "type")
        b = self.named(t) if t is not None else None
        return ir.Class(self.span(n), self.text(name), [b if not isinstance(b, ir.Const) else ir.Name(b.span, " ".join(b.value.split()))] if b is not None else [], [],
                        name_span=self.span(name), kind="type", doc=self.doc_above(n))

    def s_associated_type(self, n):
        return []

    def s_const_item(self, n):
        name, value, t = self.field(n, "name"), self.field(n, "value"), self.typed(self.field(n, "type"))
        if self.text(name) == "_":
            return []
        self.scopes[-1][self.text(name)] = t
        s = ir.Assign(self.span(n), [self.name_node(name)], self.opt(value), decl="const", type=t)
        if self.owner and n.parent is not None and n.parent.type == "declaration_list":
            s.decl = "field"
            self.consts.append((self.owner, s))
            return []
        return s

    s_static_item = s_const_item

    def s_trait_item(self, n):
        deco, name, bases = self.decorators(), self.field(n, "name"), []
        for b in (self.kids(self.field(n, "bounds")) if self.field(n, "bounds") is not None else []):
            if b.type not in ("lifetime", "higher_ranked_trait_bound", "removed_trait_bound"):
                x = self.named(b)
                if not isinstance(x, ir.Const):
                    bases.append(x)
        saved, self.owner = self.owner, ""
        members = []
        for m in self.kids(self.field(n, "body")):
            if m.type == "const_item":
                nm = self.field(m, "name")
                members.append(ir.Assign(self.span(m), [self.name_node(nm)], self.opt(self.field(m, "value")), decl="field", type=self.text(self.field(m, "type"))))
            else:
                members += self.stmts(m)
        self.owner = saved
        return ir.Class(self.span(n), self.text(name), bases, members, name_span=self.span(name), decorators=deco, doc=self.doc_above(n), kind="interface")

    def s_impl_item(self, n):
        t, trait, body = self.field(n, "type"), self.field(n, "trait"), self.field(n, "body")
        own = self.called(t)
        generic = {self.text(self.field(p, "name")) for p in self.kids(self.field(n, "type_parameters") or n) if p.type == "type_parameter"}
        if trait is not None:
            x = self.named(trait)
            if own in generic:                           # impl<T: Read> Ext for T: for everything, so it belongs to the trait
                own = x.name if isinstance(x, ir.Attr) else getattr(x, "id", own)
            elif not isinstance(x, ir.Const):
                self.file.impls.append((own, x))
        saved, self.owner = self.owner, own
        out = self.block(body) if body is not None else []
        for f in out:
            if isinstance(f, ir.Function) and not f.owner:
                f.owner = own
                f.role = "method" if f.params and f.params[0].kind == "self" else "static"
        self.owner = saved
        return out

    def params(self, n) -> list:
        out = []
        for c in (self.kids(n) if n is not None else []):
            sp = self.span(c)
            if c.type == "self_parameter":
                k = next((x for x in self.kids(c) if x.type == "self"), c)
                out.append(ir.Param(sp, ir.Name(self.span(k), "self"), None, self.owner, "self"))
            elif c.type == "parameter":
                p, t = self.field(c, "pattern"), self.typed(self.field(c, "type"))
                if p is not None and p.type == "self":                    # self: Box<Self>
                    out.append(ir.Param(sp, ir.Name(self.span(p), "self"), None, t or self.owner, "self"))
                    continue
                target = self.target(p) if p is not None else ir.Name(sp, "_")
                if isinstance(target, ir.Name):
                    self.scopes[-1][target.id] = t
                out.append(ir.Param(sp, target, None, t))
            elif c.type == "variadic_parameter":
                out.append(ir.Param(sp, ir.Name(sp, "rest"), None, "", "star"))
            elif c.type not in ("attribute_item", "visibility_modifier"):              # |x, (a, b)|
                out.append(ir.Param(sp, self.target(c)))
        return out

    def s_function_item(self, n):
        deco, name, r = self.decorators(), self.field(n, "name"), self.field(n, "return_type")
        mods = next((self.text(c) for c in self.kids(n) if c.type == "function_modifiers"), "")
        doc, returns, body = self.doc_above(n), self.typed(r), self.field(n, "body")
        self.scopes.append({})
        params = self.params(self.field(n, "parameters"))
        saved, self.loops = self.loops, []
        steps = self.body(body, None if r is None or returns in ("()", "!") else self.back) if body is not None else []
        self.loops = saved
        self.scopes.pop()
        role = "" if not (n.parent is not None and n.parent.type == "declaration_list") or self.owner else "method" if params and params[0].kind == "self" else "static" if self.in_trait(n) else ""
        return ir.Function(self.span(n), self.text(name).removeprefix("r#"), params, steps, name_span=self.span(name), is_async="async" in mods, decorators=deco, returns=returns, doc=doc, role=role)

    s_function_signature_item = s_function_item

    @staticmethod
    def in_trait(n):
        return n.parent.parent is not None and n.parent.parent.type == "trait_item"

    # ------------------------------------------------------- blocks that are values

    @staticmethod
    def back(x, sp) -> list:
        return [ir.Return(sp, x)]

    @staticmethod
    def kept(x, sp) -> list:
        return [ir.ExprStmt(sp, x)]

    def body(self, n, give) -> list:
        """The steps of a block. `give` says what happens to its value, None: nothing."""
        kids = self.kids(n)
        if kids and kids[0].type == "label":
            kids = kids[1:]
        self.scopes.append({})
        out = []
        for i, c in enumerate(kids):
            last = i == len(kids) - 1
            if last and give is not None and (c.type not in ITEMS or c.type == "expression_statement" and not self.has_token(c, ";")):
                self.now, self.attrs = self.attrs, []
                out += self.value(self.kids(c)[0] if c.type == "expression_statement" else c, give)
            else:
                out += self.stmts(c)
        self.scopes.pop()
        return out

    def value(self, n, give) -> list:
        """Steps that work out the value of `n` and hand it to `give`."""
        while n.type == "parenthesized_expression" and self.kids(n):
            n = self.kids(n)[0]
        t, sp = n.type, self.span(n)
        if t in ("block", "const_block"):
            return self.body(n if t == "block" else self.field(n, "body"), give)
        if t == "unsafe_block":
            return [ir.Block(sp, self.body(self.kids(n)[0], give))]
        if t == "if_expression" and (give is None or not self.small(n)):
            return [self.branch(n, give)]
        if t == "match_expression":
            return [self.match(n, give)]
        if t in ("loop_expression", "while_expression", "for_expression"):
            return [self.loop(n, give)]
        if t in ("return_expression", "break_expression", "continue_expression", "assignment_expression", "compound_assignment_expr"):
            return self.act(n, sp)
        if t == "macro_invocation":
            return self.macro_stmt(n, give)
        if give is None:
            return [] if t == "unit_expression" else self.act(n, sp)
        return give(self.expr(n), sp)

    def act(self, n, sp) -> list:
        """An expression on a line of its own."""
        while n.type == "parenthesized_expression" and self.kids(n):
            n = self.kids(n)[0]
        t, k = n.type, self.kids(n)
        if t in BLOCKS or t in ("while_expression", "for_expression"):
            out = self.value(n, None)
            return [ir.Block(self.span(n), out)] if t == "block" and len(out) > 1 else out
        if t == "macro_invocation":
            return self.macro_stmt(n)
        if t == "return_expression":
            return self.value(k[0], self.back) if k and k[0].type in BLOCKS else [ir.Return(sp, self.expr(k[0]) if k else None)]
        if t == "break_expression":
            label = next((self.text(x).lstrip("'") for x in k if x.type == "label"), "")
            v = next((x for x in k if x.type != "label"), None)
            out = []
            if v is not None:
                give = next((g for l, g in reversed(self.loops) if not label or l == label), None)
                out = self.value(v, give or self.kept)
            return [*out, ir.Jump(sp, "break", label)] if not out or not isinstance(out[-1], ir.Return) else out
        if t == "continue_expression":
            return [ir.Jump(sp, "continue", self.text(k[0]).lstrip("'") if k else "")]
        if t in ("assignment_expression", "compound_assignment_expr"):
            left, right = self.field(n, "left"), self.field(n, "right")
            op = "=" if t == "assignment_expression" else next(c.type for c in n.children if not c.is_named and c.type.endswith("="))
            to = self.expr(left) if self.text(left) != "_" else ir.Name(self.span(left), "_")
            if right.type in BLOCKS and not (right.type == "if_expression" and self.small(right)):
                return self.value(right, lambda x, at: [ir.Assign(at, [to], x, op=op)])
            s = ir.Assign(sp, [to], self.expr(right), op=op)
            if op == "/=" and (self.whole(left) or self.whole(right)):
                s.op = "//="
            return [s]
        return [ir.ExprStmt(sp, self.expr(n))]

    def s_expression_statement(self, n):
        k = self.kids(n)
        return self.act(k[0], self.span(n)) if k else []

    def s_block(self, n):
        return self.act(n, self.span(n))

    s_if_expression = s_match_expression = s_for_expression = s_while_expression = s_loop_expression = s_unsafe_block = s_block
    s_return_expression = s_break_expression = s_continue_expression = s_assignment_expression = s_compound_assignment_expr = s_block

    def s_let_declaration(self, n):
        p, t, v, other, sp = self.field(n, "pattern"), self.typed(self.field(n, "type")), self.field(n, "value"), self.field(n, "alternative"), self.span(n)
        if other is not None:                            # let Some(x) = find() else { return };
            binds: list = []
            x = self.expr(v)
            pat = self.patterns(p, binds)[0]
            return ir.If(sp, ir.Unary((*self.span(p)[:2], *self.span(v)[2:]), "not", ir.Match((*self.span(p)[:2], *self.span(v)[2:]), pat, x, binds)), self.body(other, None), [])
        if v is not None and v.type == "closure_expression" and p.type == "identifier":
            f = self.expr(v).fn
            f.name, f.name_span, f.span, f.is_arrow, f.is_expr = self.text(p), self.span(p), sp, False, False
            return f
        if v is not None and v.type in BLOCKS and not (v.type == "if_expression" and self.small(v)):
            to = self.target(p)
            steps = self.value(v, lambda x, at: [ir.Assign(at, [to], x)])
            self.learn(p, t, None)
            if len(steps) == 1 and isinstance(steps[0], ir.Assign):      # let x = { y };
                steps[0].decl, steps[0].span, steps[0].type = "let", sp, t
                return steps
            return [ir.Assign((*sp[:2], *self.span(self.field(n, "type") or p)[2:]), [to], None, decl="let", type=t), *steps]
        x = self.opt(v)
        to = self.target(p)
        self.learn(p, t, v)
        if p.type == "tuple_struct_pattern" and isinstance(to, ir.TupleLit) and len(to.items) == 1 and x is not None:     # let Wrapper(x) = w;
            to, x = to.items[0], ir.Attr(x.span, x, "0")
        return ir.Assign(sp, [to], x, decl="let", type=t)

    def learn(self, p, t, v):
        if p.type == "identifier":
            self.scopes[-1][self.text(p)] = t or self.typeof(v)

    def s_empty_statement(self, n):
        return []

    def small(self, n) -> bool:
        """if a { 1 } else { 2 }"""
        c, a, b = self.field(n, "condition"), self.field(n, "consequence"), self.field(n, "alternative")
        b = self.kids(b)[0] if b is not None and self.kids(b) else None
        if b is None or b.type != "block" or c.type in ("let_condition", "let_chain") or n.end_byte - n.start_byte > 160:
            return False
        for x in (a, b):
            k = self.kids(x)
            if len(k) != 1 or k[0].type in ITEMS or k[0].type in BLOCKS or k[0].type in ("return_expression", "break_expression", "continue_expression", "assignment_expression", "compound_assignment_expr", "for_expression", "while_expression") \
                    or k[0].type == "macro_invocation" and self.text(self.field(k[0], "macro")) in ENDS | {"bail"}:
                return False
        return True

    def branch(self, n, give) -> ir.If:
        alt = self.field(n, "alternative")
        alt = self.kids(alt)[0] if alt is not None and self.kids(alt) else None
        self.scopes.append({})
        test = self.test(self.field(n, "condition"))
        yes = self.body(self.field(n, "consequence"), give)
        self.scopes.pop()
        no = [] if alt is None else [self.branch(alt, give)] if alt.type == "if_expression" else self.body(alt, give)
        return ir.If(self.span(n), test, yes, no)

    def test(self, n) -> ir.Node:
        if n.type == "let_condition":
            binds: list = []
            x = self.expr(self.field(n, "value"))
            return ir.Match(self.span(n), self.patterns(self.field(n, "pattern"), binds)[0], x, binds)
        if n.type == "let_chain":
            k = [self.test(c) for c in self.kids(n)]
            x = k[0]
            for y in k[1:]:
                x = ir.Binary((*x.span[:2], *y.span[2:]), "and", x, y)
            return x
        return self.expr(n)

    def matched(self, x, p, sp) -> ir.Node:
        """matches!(x, Some(n) if n > 1)"""
        binds: list = []
        pats = self.patterns(p, binds)
        pat = pats[0]
        for q in pats[1:]:
            pat = ir.Binary((*pat.span[:2], *q.span[2:]), "or", pat, q)
        guard = self.guard(p)
        m = ir.Match(sp, pat, x, binds)
        return m if guard is None else ir.Binary(sp, "and", m, guard)

    def guard(self, p):
        if p.type == "match_arm":
            p = self.field(p, "pattern")
        c = self.field(p, "condition") if p.type == "match_pattern" else None
        return self.test(c) if c is not None else None

    def match(self, n, give) -> ir.Switch:
        subject, cases = self.expr(self.field(n, "value")), []
        for a in self.kids(self.field(n, "body")):
            if a.type != "match_arm":
                continue
            binds: list = []
            self.scopes.append({})
            tests = self.patterns(a, binds)
            guard = self.guard(a)
            if len(tests) == 1 and isinstance(tests[0], ir.Name) and tests[0].id == "_" and guard is None:
                tests = []
            cases.append(ir.Case(self.span(a), tests, self.value(self.field(a, "value"), give), guard, binds))
            self.scopes.pop()
        return ir.Switch(self.span(n), subject, cases, falls=False)

    def loop(self, n, give) -> ir.Loop:
        label = next((self.text(c).lstrip("'") for c in self.kids(n) if c.type == "label"), "")
        sp, body = self.span(n), self.field(n, "body")
        self.loops.append((label, give if n.type == "loop_expression" else None))
        self.scopes.append({})
        if n.type == "loop_expression":
            s = ir.Loop(sp, "while", None, None, ir.Const((sp[0], sp[1], sp[0], sp[1] + 4), True, "bool"), [], [], self.body(body, None), [], label=label)
        elif n.type == "while_expression":
            test = self.test(self.field(n, "condition"))
            s = ir.Loop(sp, "while", None, None, test, [], [], self.body(body, None), [], label=label)
        else:
            it, over, p = self.gone_through(self.field(n, "value"), self.field(n, "pattern"))
            target = self.target(p) if self.text(p) != "_" else ir.Name(self.span(p), "_")
            s = ir.Loop(sp, "each", target, it, None, [], [], self.body(body, None), [], over=over, label=label)
        self.scopes.pop()
        self.loops.pop()
        return s

    def gone_through(self, v, p) -> tuple:
        """What a `for` goes over, and how."""
        x = v
        while x.type in ("parenthesized_expression", "reference_expression"):
            x = self.field(x, "value") or self.kids(x)[-1]
        if x.type == "range_expression":
            k, op = self.kids(x), next(c.type for c in x.children if c.type in ("..", "..=", "..."))
            if len(k) == 2 and self.text(k[0]) == "0" and op == "..":
                if p.type == "identifier":
                    self.scopes[-1][self.text(p)] = self.typeof(k[1]) or "usize"
                return self.expr(k[1]), "times", p
            if p.type == "identifier" and k:
                self.scopes[-1][self.text(p)] = self.typeof(k[0]) or self.typeof(k[-1])
            return self.expr(x), "", p
        two = p.type == "tuple_pattern" and len(self.kids(p)) + sum(self.text(c) == "_" for c in p.children) >= 2
        f = self.field(x, "function") if x.type == "call_expression" else None
        if f is not None and f.type == "field_expression":
            name, o = self.text(self.field(f, "field")), self.field(f, "value")
            if name == "enumerate" and two:
                return self.expr(o), "numbered", p
            if name in ("keys", "into_keys", "values", "values_mut", "into_values"):
                return self.expr(o), "keys" if "keys" in name else "values", p
            if two and name in ("iter", "iter_mut", "into_iter", "drain") and MAP.match(self.bare(self.typeof(o))):
                return self.expr(o), "pairs", p
        if two and MAP.match(self.bare(self.typeof(x))):
            return self.expr(x), "pairs", p
        return self.expr(v), "channel" if re.match(r"(\w+::)*Receiver\b", self.bare(self.typeof(x))) else "", p

    # ---------------------------------------------------------------- patterns

    def patterns(self, n, binds) -> list:
        """A | B -> [A, B], written as expressions. The names that come to be are added to `binds`."""
        if n.type == "match_arm":
            n = self.field(n, "pattern")
        if n.type == "match_pattern":
            k = [c for c in self.kids(n) if c != self.field(n, "condition")]
            if not k:
                return [ir.Name(self.span(n)[:2] + (self.span(n)[0], self.span(n)[1] + 1), "_")]
            n = k[0]
        if n.type == "or_pattern":
            return [x for c in self.kids(n) for x in self.patterns(c, binds)] or [ir.Name(self.span(n), "_")]
        return [self.pattern(n, binds)]

    def pattern(self, n, binds) -> ir.Node:
        t, sp, k = n.type, self.span(n), self.kids(n)
        if t in ("identifier", "shorthand_field_identifier"):
            x = self.x_identifier(n)
            if isinstance(x, ir.Name) and (x.id[:1].islower() or x.id[:1] == "_" and x.id != "_"):
                binds.append(x)
                self.scopes[-1][x.id] = ""
            return x
        if t in ("ref_pattern", "mut_pattern", "reference_pattern"):
            k = [c for c in k if c.type != "mutable_specifier"]
            return self.pattern(k[-1], binds) if k else ir.Name(sp, "_")
        if t in ("tuple_pattern", "slice_pattern"):
            items = [self.pattern(c, binds) for c in self.slots(n)]
            return ir.TupleLit(sp, items) if t == "tuple_pattern" else ir.ListLit(sp, items)
        if t == "tuple_struct_pattern":
            typ = self.field(n, "type")
            return ir.Call(sp, self.named(typ), [self.pattern(c, binds) for c in self.slots(n) if c != typ], [])
        if t == "struct_pattern":
            kw, rest = [], []
            for f in k:
                if f.type == "field_pattern":
                    nm, p = self.field(f, "name"), self.field(f, "pattern")
                    kw.append((self.text(nm), self.pattern(p if p is not None else nm, binds)))
                elif f.type == "remaining_field_pattern":
                    rest = [ir.Spread(self.span(f), ir.Name(self.span(f), "_"))]
            return ir.Call(sp, self.named(self.field(n, "type")), rest, kw)
        if t == "captured_pattern":                      # n @ 1..=5
            x = self.pattern(k[0], binds)
            if k[-1].type == "remaining_field_pattern":
                return ir.Spread(sp, x)
            return ir.Binary(sp, "as", self.pattern(k[-1], binds), x)
        if t == "remaining_field_pattern":
            return ir.Spread(sp, ir.Name(sp, "_"))
        if t == "or_pattern":
            x = self.pattern(k[0], binds)
            for c in k[1:]:
                y = self.pattern(c, binds)
                x = ir.Binary((*x.span[:2], *y.span[2:]), "or", x, y)
            return x
        if t == "range_pattern":
            op = next((c.type for c in n.children if c.type in ("..", "..=", "...")), "..")
            a, b = self.field(n, "left"), self.field(n, "right")
            if a is not None and b is None and len(k) > 1:
                b = k[-1]
            if b is None and a is None and k:
                b = k[-1]
            return self.range(sp, self.opt(a), self.opt(b), op)
        if t in ("scoped_identifier", "scoped_type_identifier"):
            return self.x_scoped_identifier(n)
        if t in ("_", "wildcard"):
            return ir.Name(sp, "_")
        if t == "generic_pattern":
            return self.pattern(k[0], binds)
        if t == "const_block":
            return self.nested(n)
        return self.expr(n)

    def slots(self, n) -> list:
        """The parts of (a, _, b): `_` is a bare token, but it is a part."""
        return [c for c in n.children if c.type not in self.comment_types and (c.is_named or c.type == "_")]

    def target(self, n) -> ir.Node:
        """The left side of `let`, and parameters: patterns that always fit."""
        t, sp = n.type, self.span(n)
        if t in ("ref_pattern", "mut_pattern", "reference_pattern"):
            k = [c for c in self.kids(n) if c.type != "mutable_specifier"]
            return self.target(k[-1]) if k else ir.Name(sp, "_")
        if t in ("tuple_pattern", "slice_pattern"):
            items = [self.target(c) for c in self.slots(n)]
            return ir.TupleLit(sp, items) if t == "tuple_pattern" else ir.ListLit(sp, items)
        if t == "tuple_struct_pattern":
            items = [self.target(c) for c in self.slots(n) if c != self.field(n, "type")]
            return items[0] if len(items) == 1 and n.parent is not None and n.parent.type in ("parameter", "closure_parameters") else ir.TupleLit(sp, items)
        if t == "struct_pattern":
            return ir.DictPat(sp, [(self.text(self.field(f, "name")), self.target(self.field(f, "pattern") or self.field(f, "name"))) for f in self.kids(n) if f.type == "field_pattern"])
        if t == "captured_pattern":
            x = self.target(self.kids(n)[0])
            return ir.Spread(sp, x) if self.kids(n)[-1].type == "remaining_field_pattern" else x
        if t == "remaining_field_pattern":
            return ir.Spread(sp, ir.Name(sp, "_"))
        if t in ("identifier", "shorthand_field_identifier", "self"):
            x = ir.Name(sp, self.text(n).removeprefix("r#"))
            self.scopes[-1].setdefault(x.id, "")
            return x
        if t == "or_pattern":
            return self.target(self.kids(n)[0])
        return ir.Name(sp, "_")

    # ------------------------------------------------------------- expressions

    def nested(self, n) -> ir.Node:
        """foo(match x { ... }): steps in the middle of an expression."""
        steps = self.value(n, self.kept)
        if len(steps) == 1 and isinstance(steps[0], ir.ExprStmt):
            return steps[0].x
        return ir.Raw(self.span(n), self.text(n), steps)

    x_match_expression = x_block = x_unsafe_block = x_loop_expression = x_while_expression = x_for_expression = x_const_block = x_try_block = nested

    def x_return_expression(self, n):
        return ir.Raw(self.span(n), self.text(n), self.act(n, self.span(n)))

    x_break_expression = x_continue_expression = x_return_expression

    def x_if_expression(self, n):
        if not self.small(n):
            return self.nested(n)
        a, b = self.field(n, "consequence"), self.kids(self.field(n, "alternative"))[0]
        return ir.Ternary(self.span(n), self.expr(self.field(n, "condition")), self.expr(self.kids(a)[0]), self.expr(self.kids(b)[0]))

    def x_let_condition(self, n):
        return self.test(n)

    x_let_chain = x_let_condition

    def x_identifier(self, n):
        t = self.text(n).removeprefix("r#")
        return ir.Name(self.span(n), self.owner if t == "Self" and self.owner else t)

    x_type_identifier = x_field_identifier = x_shorthand_field_identifier = x_self = x_super = x_crate = x_metavariable = x_primitive_type = x_identifier

    def x_scoped_identifier(self, n):
        p, f = self.field(n, "path"), self.field(n, "name")
        if p is None or p.type == "self":                                # ::std::x, self::x
            return self.x_identifier(f)
        o = self.named(p)
        if isinstance(o, ir.Name) and o.id == "super" and self.mods:     # still this file
            return self.x_identifier(f)
        return ir.Attr(self.span(n), o, self.text(f).removeprefix("r#"), name_span=self.span(f))

    x_scoped_type_identifier = x_scoped_identifier

    def x_generic_function(self, n):
        return self.expr(self.field(n, "function"))

    def x_generic_type(self, n):
        return self.named(n)

    x_bracketed_type = x_qualified_type = x_generic_type

    def x_field_expression(self, n):
        o, f = self.field(n, "value"), self.field(n, "field")
        return ir.Attr(self.span(n), self.expr(o), self.text(f).removeprefix("r#"), name_span=self.span(f))

    def x_call_expression(self, n):
        f = self.field(n, "function")
        args = [self.expr(c) for c in self.kids(self.field(n, "arguments")) if c.type != "attribute_item"]
        x = ir.Call(self.span(n), self.expr(f), args, [])
        if f.type == "generic_function" and isinstance(x.fn, ir.Attr) and x.fn.name in ("parse", "collect", "sum", "product", "try_into", "into", "downcast_ref", "json"):      # parse::<i32>()
            return ir.Cast(x.span, x, self.text(self.field(f, "type_arguments"))[1:-1].strip())
        return x

    def x_struct_expression(self, n):
        kw = []
        for f in self.kids(self.field(n, "body")):
            if f.type == "field_initializer":
                kw.append((self.text(self.field(f, "field")), self.expr(self.field(f, "value"))))
            elif f.type == "shorthand_field_initializer":
                x = next(c for c in self.kids(f) if c.type != "attribute_item")
                kw.append((self.text(x), self.x_identifier(x)))
            elif f.type == "base_field_initializer":
                kw.append((None, self.expr(self.kids(f)[0])))
        return ir.Call(self.span(n), self.named(self.field(n, "name")), [], kw, is_new=True)

    def x_closure_expression(self, n):
        b, r = self.field(n, "body"), self.field(n, "return_type")
        self.scopes.append({})
        saved, self.loops = self.loops, []
        params = self.params(self.field(n, "parameters"))
        plain = b.type not in BLOCKS | {"assignment_expression", "compound_assignment_expr", "return_expression", "break_expression", "continue_expression", "async_block", "for_expression", "while_expression"} \
            and not (b.type == "macro_invocation" and self.text(self.field(b, "macro")) in ENDS) or b.type == "if_expression" and self.small(b)
        if b.type == "block" and len(self.kids(b)) == 1 and self.kids(b)[0].type not in ITEMS | BLOCKS | {"macro_invocation", "return_expression"}:
            b, plain = self.kids(b)[0], True
        steps = [ir.Return(self.span(b), self.expr(b))] if plain else self.value(b, self.back) if b.type != "async_block" else self.body(self.kids(b)[-1], self.back)
        self.loops = saved
        self.scopes.pop()
        return ir.Lambda(self.span(n), ir.Function(self.span(n), "->", params, steps, is_async=self.has_token(n, "async") or b.type == "async_block", is_expr=plain, is_arrow=True, returns=self.typed(r)))

    def x_async_block(self, n):
        saved, self.loops = self.loops, []
        steps = self.body(self.kids(n)[-1], self.back)
        self.loops = saved
        return ir.Lambda(self.span(n), ir.Function(self.span(n), "->", [], steps, is_async=True, is_arrow=True, role="block"))

    def x_gen_block(self, n):
        return self.nested(self.kids(n)[-1])

    def x_await_expression(self, n):
        return ir.Await(self.span(n), self.expr(self.kids(n)[0]))

    def x_try_expression(self, n):
        return ir.Unary(self.span(n), "?", self.expr(self.kids(n)[0]))

    def x_yield_expression(self, n):
        return ir.Yield(self.span(n), self.expr(self.kids(n)[0]) if self.kids(n) else None)

    def x_unary_expression(self, n):
        op = n.children[0].type
        return ir.Unary(self.span(n), "not" if op == "!" else op, self.expr(self.kids(n)[0]))

    def x_negative_literal(self, n):
        x = self.expr(self.kids(n)[0])
        return ir.Const(self.span(n), -x.value, x.type) if isinstance(x, ir.Const) else x

    def x_reference_expression(self, n):
        return ir.Unary(self.span(n), "&mut" if any(c.type == "mutable_specifier" for c in n.children) else "&", self.expr(self.field(n, "value")))

    def x_type_cast_expression(self, n):
        return ir.Cast(self.span(n), self.expr(self.field(n, "value")), self.typed(self.field(n, "type")))

    def x_binary_expression(self, n):
        x = super().x_binary_expression(n)
        if x.op == "/" and (self.whole(self.field(n, "left")) or self.whole(self.field(n, "right"))):
            x.whole = True
        return x

    def x_assignment_expression(self, n):
        return ir.AssignExpr(self.span(n), self.expr(self.field(n, "left")), "=", self.expr(self.field(n, "right")))

    def x_compound_assignment_expr(self, n):
        return ir.AssignExpr(self.span(n), self.expr(self.field(n, "left")), next(c.type for c in n.children if not c.is_named and c.type.endswith("=")), self.expr(self.field(n, "right")))

    def range(self, sp, a, b, op) -> ir.Node:
        if a is not None and b is not None:
            return ir.Binary(sp, "..=" if op == "..." else op, a, b)
        if b is not None and op != "..":
            b = ir.Const(b.span, b.value + 1, b.type) if isinstance(b, ir.Const) and isinstance(b.value, int) else ir.Binary(b.span, "+", b, ir.Const(b.span, 1, "int"))
        return ir.Slice(sp, a, b, None)

    def x_range_expression(self, n):
        i = next(i for i, c in enumerate(n.children) if c.type in ("..", "..=", "..."))
        a, b = ([c for c in part if c.is_named and c.type not in self.comment_types] for part in (n.children[:i], n.children[i + 1:]))
        return self.range(self.span(n), self.expr(a[0]) if a else None, self.expr(b[0]) if b else None, n.children[i].type)

    def x_index_expression(self, n):
        o, i = self.kids(n)[:2]
        x = self.expr(i)
        if isinstance(x, ir.Binary) and x.op in ("..", "..="):
            hi = x.right if x.op == ".." else self.range(x.span, None, x.right, "..=").hi
            x = ir.Slice(x.span, x.left, hi, None)
        return ir.Index(self.span(n), self.expr(o), x)

    def x_array_expression(self, n):
        size, k = self.field(n, "length"), [c for c in self.kids(n) if c.type != "attribute_item"]
        if size is not None:
            return ir.Binary(self.span(n), "*", ir.ListLit(self.span(k[0]), [self.expr(k[0])]), self.expr(size))
        return ir.ListLit(self.span(n), [self.expr(c) for c in k])

    def x_tuple_expression(self, n):
        return ir.TupleLit(self.span(n), [self.expr(c) for c in self.kids(n) if c.type != "attribute_item"])

    def x_unit_expression(self, n):
        return ir.Const(self.span(n), None, "unit")

    def x_integer_literal(self, n):
        raw = self.text(n)
        t = re.sub(r"_?[iu](8|16|32|64|128|size)$", "", raw) if raw[:2].lower() == "0x" else re.sub(r"_?([iu](8|16|32|64|128|size)|f(32|64))$", "", raw)
        t = t.replace("_", "")
        try:
            return ir.Const(self.span(n), int(t, 0 if t[:2] in ("0x", "0b", "0o") else 10), "int")
        except ValueError:
            return self.x_float_literal(n)

    def x_float_literal(self, n):
        try:
            return ir.Const(self.span(n), float(re.sub(r"_?f(32|64)$", "", self.text(n)).replace("_", "")), "float")
        except ValueError:
            return ir.Raw(self.span(n), self.text(n))

    def x_boolean_literal(self, n):
        return ir.Const(self.span(n), self.text(n) == "true", "bool")

    def x_char_literal(self, n):
        t = self.text(n)
        return ir.Const(self.span(n), unescape(t[2:-1] if t[0] == "b" else t[1:-1]), "byte" if t[0] == "b" else "char")

    def x_string_literal(self, n):
        t = self.text(n)
        raw = re.sub(r"\\\r?\n\s*", "", t[t.find('"') + 1:-1])
        return self.quote(n, raw, unescape(raw), t[0] == "b")

    def x_raw_string_literal(self, n):
        m = re.match(r'(b?c?r)(#*)"(.*)"\2$', self.text(n), re.S)
        raw = m[3] if m else self.text(n)
        return self.quote(n, raw.replace("\\", "\\\\"), raw, bool(m) and m[1][0] == "b")

    def quote(self, n, raw, value, is_bytes):
        if is_bytes:
            return ir.Const(self.span(n), value.encode("latin-1", "replace"), "bytes")
        x = ir.Const(self.span(n), value, "str")
        self.quoted[id(x)] = (x, raw)
        return x
