"""C -> IR."""
from __future__ import annotations

import tree_sitter_c as grammar
from tree_sitter import Language

try:
    from tree_sitter import Query, QueryCursor
except ImportError:                                          # the browser's stand-in has no queries: walk the tree instead
    Query = QueryCursor = None

from .. import ir
from .base import CFamily, clean_comment, unescape


class CFrontend(CFamily):
    lang = "c"
    grammar = Language(grammar.language())

    def unwrap(self, d):
        """Peel a declarator down to (name node, suffix, sizes) - `*p`, `a[3]`, `(*fp)(int)`."""
        suffix, size = "", []
        while d is not None and d.type not in ("identifier", "field_identifier", "type_identifier"):
            if d.type == "pointer_declarator":
                suffix += "*"
            elif d.type == "array_declarator":
                suffix += "[]"
                if self.field(d, "size") is not None:
                    size.append(self.field(d, "size"))       # int a[2][3]: the 3 comes first
            elif d.type == "function_declarator":
                suffix += "()"
            nxt = self.field(d, "declarator")
            d = nxt if nxt is not None else (self.kids(d)[0] if self.kids(d) else None)
        return d, suffix, size

    # ------------------------------------------------------------- statements

    def s_preproc_include(self, n):
        p = self.field(n, "path")
        t = self.text(p)
        return ir.Import(self.span(n), t.strip('<>"'), [("*", "*", self.span(n))], level=0 if t.startswith("<") else 1)

    def s_preproc_def(self, n):
        name, v = self.field(n, "name"), self.text(self.field(n, "value")).strip()
        sp = self.span(n)
        try:
            val = ir.Const(sp, int(v, 0), "int")
        except ValueError:
            val = ir.Const(sp, v[1:-1], "str") if v[:1] == '"' else ir.Raw(sp, v) if v else None
        return ir.Assign((sp[0], sp[1], sp[0], sp[1] + len(self.text(n).rstrip())), [self.name_node(name)], val, decl="const")

    def s_preproc_function_def(self, n):
        name = self.field(n, "name")
        params = [ir.Param(self.span(c), self.name_node(c)) for c in self.kids(self.field(n, "parameters")) if c.type == "identifier"]
        body = ir.Raw(self.span(n), self.text(self.field(n, "value")).strip())
        return ir.Function(self.span(n), self.text(name), params, [ir.Return(self.span(n), body)], name_span=self.span(name),
                           doc="A macro: the compiler pastes this text in wherever the name is used.")

    def s_preproc_ifdef(self, n):
        out = []
        for c in self.kids(n):
            if c.type not in ("identifier", "binary_expression", "preproc_defined", "unary_expression"):
                out += self.stmts(c)
        return out

    s_preproc_if = s_preproc_ifdef
    s_preproc_else = s_preproc_ifdef
    s_preproc_elif = s_preproc_ifdef
    s_linkage_specification = s_preproc_ifdef
    s_declaration_list = s_preproc_ifdef

    def s_preproc_call(self, n):
        return []

    def s_function_definition(self, n):
        d = self.field(n, "declarator")
        ptr = ""
        while d is not None and d.type != "function_declarator":
            ptr += "*" if d.type == "pointer_declarator" else ""
            d = self.field(d, "declarator")
        if d is None:
            return []
        name, _, _ = self.unwrap(self.field(d, "declarator"))
        if name is None:
            return []
        params = []
        for c in self.kids(self.field(d, "parameters")):
            if c.type != "parameter_declaration" or self.field(c, "declarator") is None:
                continue
            pn, suf, _ = self.unwrap(self.field(c, "declarator"))
            if pn is not None:
                params.append(ir.Param(self.span(c), self.name_node(pn), None, self.text(self.field(c, "type")) + suf))
        return ir.Function(self.span(n), self.text(name), params, self.block(self.field(n, "body")), name_span=self.span(name),
                           returns=self.text(self.field(n, "type")) + ptr, doc=self.doc_above(n))

    def s_declaration(self, n, decl="let"):
        base = self.text(self.field(n, "type"))
        out = []
        t = self.field(n, "type")
        if t is not None and t.type in ("struct_specifier", "union_specifier", "enum_specifier") and self.field(t, "body") is not None:
            out += self.stmts(t)
            base = self.text(self.field(t, "name"))
        ds = self.fields(n, "declarator")
        extern = decl != "field" and any(c.type == "storage_class_specifier" and self.text(c) == "extern" for c in self.kids(n))
        for d in ds:
            v = self.field(d, "value") if d.type == "init_declarator" else None
            name, suf, size = self.unwrap(self.field(d, "declarator") if d.type == "init_declarator" else d)
            if name is None or suf.endswith("()") and v is None:
                continue              # a function prototype: `char *f(int);` says what f takes, f is elsewhere
            if extern and v is None:
                continue              # `extern int x;`: x is made in another file
            sp = self.span(n) if len(ds) == 1 else self.span(d)
            val = self.opt(v)
            if val is None and size and decl != "field":
                val = self.room(sp, t, base, suf, size)
            out.append(ir.Assign(sp, [self.name_node(name)], val, decl=decl, type=base + suf))
        return out

    def room(self, sp, t, base, suffix, sizes):
        """What an array holds before anything is put in it. (C leaves rubbish there; zeros are what people mean.)"""
        if suffix.startswith("*"):
            e = ir.Const(sp, None, "null")
        elif base.split(" ")[-1] == "char":                  # a row of characters is a text
            e, sizes = ir.Const(sp, "", "str"), sizes[1:]
        elif base.split(" ")[-1] in ("float", "double"):
            e = ir.Const(sp, 0.0, "float")
        elif t is not None and (t.type == "struct_specifier" or t.type == "type_identifier" and not base.endswith("_t") and not base.isupper()):
            e = ir.Raw(sp, base.replace("struct ", "") + "()")
        else:
            e = ir.Const(sp, 0, "int")
        for s in sizes:
            e = ir.Binary(sp, "*", ir.ListLit(sp, [e]), self.expr(s))
        return e

    def s_field_declaration(self, n):
        return self.s_declaration(n, "field")

    def _struct(self, n, name_node=None, kind="struct"):
        name = name_node if name_node is not None else self.field(n, "name")
        body, members = self.field(n, "body"), []
        for c in (self.kids(body) if body is not None else []):
            if c.type == "enumerator":
                members.append(ir.Assign(self.span(c), [self.name_node(self.field(c, "name"))], self.opt(self.field(c, "value")), decl="field"))
            else:
                members += self.stmts(c)
        return ir.Class(self.span(n), self.text(name) or "(anonymous)", [], members,
                        name_span=self.span(name) if name is not None else self.span(n), kind=kind, doc=self.doc_above(n))

    def s_struct_specifier(self, n):
        return self._struct(n) if self.field(n, "body") is not None else []

    s_union_specifier = s_struct_specifier

    def s_enum_specifier(self, n):
        return self._struct(n, kind="enum") if self.field(n, "body") is not None else []

    def s_type_definition(self, n):
        t = self.field(n, "type")
        if t is not None and t.type in ("struct_specifier", "union_specifier", "enum_specifier") and self.field(t, "body") is not None:
            name, _, _ = self.unwrap(self.field(n, "declarator"))
            c = self._struct(t, name, "enum" if t.type == "enum_specifier" else "struct")
            c.span, c.doc = self.span(n), self.doc_above(n)
            tag = self.text(self.field(t, "name"))
            if tag and name is not None and tag != self.text(name):
                c.aka = tag
            return c
        out = []
        for d in self.fields(n, "declarator"):
            name, _, _ = self.unwrap(d)
            if name is None or t is not None and t.type in ("struct_specifier", "union_specifier", "enum_specifier") \
                    and self.text(self.field(t, "name")) == self.text(name):
                continue                      # typedef struct dict dict: the struct's own name again
            out.append(ir.Class(self.span(n), self.text(name), [], [], name_span=self.span(name), kind="type", doc=self.doc_above(n)))
        return out

    def lower(self):
        f = super().lower()
        f.type_uses = self.type_uses()
        return f

    def walk_uses(self) -> dict:
        """The nodes the type-uses query captures, in the same order, found by walking the tree (for the browser)."""
        got = {"t": [], "made": [], "tag": [], "ifdef": [], "test": []}
        stack = [self.tree.root_node]
        while stack:
            n = stack.pop()
            k = n.type
            if k == "type_identifier":
                got["t"].append(n)
            elif k == "type_definition":
                got["made"] += [x for x in n.children_by_field_name("declarator") if x.is_named]
            elif k in ("struct_specifier", "union_specifier", "enum_specifier"):
                x = n.child_by_field_name("name")
                if x is not None and x.is_named:
                    got["tag"].append(x)
            elif k == "preproc_ifdef":
                x = n.child_by_field_name("name")
                if x is not None and x.type == "identifier":
                    got["ifdef"].append(x)
            elif k in ("preproc_if", "preproc_elif", "array_declarator"):
                x = n.child_by_field_name("size" if k == "array_declarator" else "condition")
                if x is not None and x.is_named:
                    got["test"].append(x)
            stack.extend(reversed(n.children))
        return got

    _USES = None

    def type_uses(self) -> list:
        """Each struct, union, enum or typedef named as a type: `node_t *n`, `struct list *l`, `sizeof(header_t)`.
        Not the names being made (`typedef ... node_t;`, `struct list {`). Also each name a #if, #elif, #ifdef or
        #ifndef tests, and each name in an array's size (`char buf[BUF_LEN]`): the statements leave those out.
        A header guard (`#ifndef LIST_H` then `#define LIST_H`) is not a use. Found by one query, which runs in C;
        in the browser, which has no queries, by walking the tree."""
        if Query is None:
            got = self.walk_uses()
        else:
            if CFrontend._USES is None:
                CFrontend._USES = Query(self.grammar, """
                    (type_identifier) @t
                    (type_definition declarator: (_) @made)
                    (struct_specifier name: (_) @tag)
                    (union_specifier name: (_) @tag)
                    (enum_specifier name: (_) @tag)
                    (preproc_ifdef name: (identifier) @ifdef)
                    (preproc_if condition: (_) @test)
                    (preproc_elif condition: (_) @test)
                    (array_declarator size: (_) @test)""")
            got = QueryCursor(CFrontend._USES).captures(self.tree.root_node)
        got = {k: sorted(v, key=lambda n: (n.start_byte, -n.end_byte)) for k, v in got.items()}   # one order both ways
        out, skip = [], set()
        for d in got.get("made", ()):
            name, _, _ = self.unwrap(d)
            if name is not None:
                skip.add(name.start_byte)
        for name in got.get("tag", ()):
            skip.add(name.start_byte)
            if name.parent.child_by_field_name("body") is None:
                out.append((("struct " + self.text(name),), self.span(name)))
        for n in got.get("t", ()):
            if n.start_byte not in skip:
                out.append(((self.text(n),), self.span(n)))
        for name in got.get("ifdef", ()):
            after = [c for c in name.parent.named_children if c.start_byte > name.start_byte][:1]
            if not (after and after[0].type == "preproc_def" and self.text(self.field(after[0], "name")) == self.text(name)):
                out.append(((self.text(name),), self.span(name)))
        for part in got.get("test", ()):
            todo = [part]
            while todo:
                x = todo.pop()
                if x.type == "identifier":
                    out.append(((self.text(x),), self.span(x)))
                elif x.type not in ("string_literal", "char_literal"):
                    todo.extend(x.named_children)
        return out

    def s_switch_statement(self, n):
        cases = []
        for c in self.kids(self.field(n, "body")):
            if c.type != "case_statement":
                continue
            v = self.field(c, "value")
            rest = [x for x in self.kids(c) if v is None or x.start_byte != v.start_byte]
            cases.append(ir.Case(self.span(c), [self.expr(v)] if v is not None else [], [s for x in rest for s in self.stmts(x)]))
        return ir.Switch(self.span(n), self.expr(self.field(n, "condition")), cases)

    def s_goto_statement(self, n):
        return ir.Jump(self.span(n), "goto", self.text(self.field(n, "label")))

    # ------------------------------------------------------------ expressions

    def x_string_literal(self, n):
        return ir.Const(self.span(n), unescape(self.text(n)[1:-1]), "str")

    def x_concatenated_string(self, n):
        return ir.Const(self.span(n), "".join(unescape(self.text(c)[1:-1]) for c in self.kids(n) if c.type == "string_literal"), "str")

    def x_char_literal(self, n):
        return ir.Const(self.span(n), unescape(self.text(n)[1:-1]), "char")

    def x_call_expression(self, n):
        a = self.field(n, "arguments")
        return ir.Call(self.span(n), self.expr(self.field(n, "function")), [self.expr(c) for c in self.kids(a)], [])

    def x_field_expression(self, n):
        f = self.field(n, "field")
        return ir.Attr(self.span(n), self.expr(self.field(n, "argument")), self.text(f), name_span=self.span(f))

    def x_subscript_expression(self, n):
        return ir.Index(self.span(n), self.expr(self.field(n, "argument")), self.expr(self.field(n, "index")))

    def x_pointer_expression(self, n):
        return ir.Unary(self.span(n), self.text(self.field(n, "operator")), self.expr(self.field(n, "argument")))

    def x_cast_expression(self, n):
        return ir.Cast(self.span(n), self.expr(self.field(n, "value")), self.text(self.field(n, "type")))

    def x_sizeof_expression(self, n):
        sp = self.span(n)
        inner = self.field(n, "value") or self.field(n, "type")
        one = inner.named_children if inner is not None and inner.type == "parenthesized_expression" else []
        if len(one) == 1 and one[0].type == "identifier":           # sizeof(entry): a type or a value, found like any name
            return ir.Call(sp, ir.Name(sp, "sizeof"), [self.name_node(one[0])], [])
        return ir.Call(sp, ir.Name(sp, "sizeof"), [ir.Raw(sp, self.text(inner).strip("()"))], [])

    def x_initializer_list(self, n):
        ks = self.kids(n)
        if ks and all(c.type == "initializer_pair" for c in ks):
            return ir.DictLit(self.span(n), [(ir.Const(self.span(c), self.text(self.field(c, "designator")).lstrip("."), "str"),
                                              self.expr(self.field(c, "value"))) for c in ks])
        return ir.ListLit(self.span(n), [self.expr(c) for c in ks])

    def x_compound_literal_expression(self, n):
        return self.expr(self.field(n, "value"))


__all__ = ["CFrontend", "clean_comment"]
