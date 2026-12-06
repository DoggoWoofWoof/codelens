"""Java -> IR."""
from __future__ import annotations

import tree_sitter_java as grammar
from tree_sitter import Language

from .. import ir
from .base import CFamily, unescape


def _scoped_names(n):
    """a.b.C as a scoped type: its names, left to right."""
    out = []
    for c in n.children:
        if c.type == "scoped_type_identifier":
            out += _scoped_names(c)
        elif c.type == "type_identifier":
            out.append(c)
    return out


class JavaFrontend(CFamily):
    def lower(self):
        f = super().lower()
        f.type_uses = self.type_uses()
        return f

    def type_uses(self) -> list:
        """Each class or interface named as a type: `Shape s`, `List<Order>`, `throws BadInput`, `a.b.Config`.
        Not a generic's own letter (`<T>`), which is made there."""
        out, skip, stack = [], set(), [self.tree.root_node]
        while stack:
            n = stack.pop()
            t = n.type
            if t in ("line_comment", "block_comment", "string_literal", "character_literal"):
                continue
            if t == "type_parameter":
                skip.update(c.start_byte for c in n.children if c.type in ("type_identifier", "identifier"))
            elif t == "scoped_type_identifier":
                parts = [self.text(c) for c in _scoped_names(n)]
                if parts:
                    out.append((tuple(parts), self.span(n)))
                continue
            elif t == "type_identifier" and n.start_byte not in skip:
                out.append(((self.text(n),), self.span(n)))
            stack.extend(reversed(n.children))
        return out

    lang = "java"
    grammar = Language(grammar.language())
    comment_types = {"line_comment", "block_comment"}

    # ------------------------------------------------------------- statements

    def s_package_declaration(self, n):
        self.file.package = self.text(self.kids(n)[-1])
        return []

    def s_import_declaration(self, n):
        path = self.text(next(c for c in self.kids(n) if c.type in ("scoped_identifier", "identifier")))
        sp = self.span(n)
        if any(c.type == "asterisk" for c in n.children):
            return ir.Import(sp, path, [("*", "*", sp)])
        mod, _, name = path.rpartition(".")
        return ir.Import(sp, mod, [(name, name, sp)])

    def _modifiers(self, n):
        m = next((c for c in n.children if c.type == "modifiers"), None)
        words = self.text(m).split() if m is not None else []
        decs = []
        for a in (self.kids(m) if m is not None else []):
            if a.type in ("marker_annotation", "annotation"):
                name = self.expr(self.field(a, "name"))
                args = self.field(a, "arguments")
                if args is not None:
                    pos, kw = [], []
                    for c in self.kids(args):
                        if c.type == "element_value_pair":
                            kw.append((self.text(self.field(c, "key")), self.expr(self.field(c, "value"))))
                        else:
                            pos.append(self.expr(c))
                    decs.append(ir.Call(self.span(a), name, pos, kw))
                else:
                    decs.append(name)
        return words, decs

    def _class(self, n, kind="class"):
        name, body = self.field(n, "name"), self.field(n, "body")
        _, decs = self._modifiers(n)
        bases = []
        sup = self.field(n, "superclass")
        if sup is not None:
            bases += [self.type_name(c) for c in self.kids(sup)]
        itf = self.field(n, "interfaces")
        if itf is not None:
            bases += [self.type_name(c) for tl in self.kids(itf) for c in self.kids(tl)]
        members = []
        if kind == "record":
            kind = "class"
            for p in self.params(self.field(n, "parameters")):
                members.append(ir.Assign(p.span, [p.target], None, decl="field", type=p.type))
        for c in (self.kids(body) if body is not None else []):
            if c.type == "enum_constant":
                a = self.field(c, "arguments")
                v = ir.TupleLit(self.span(a), [self.expr(x) for x in self.kids(a)]) if a is not None else None
                members.append(ir.Assign(self.span(c), [self.name_node(self.field(c, "name"))], v, decl="field"))
            elif c.type == "enum_body_declarations":
                members += [s for x in self.kids(c) for s in self.stmts(x)]
            else:
                members += self.stmts(c)
        return ir.Class(self.span(n), self.text(name), bases, members, name_span=self.span(name), decorators=decs,
                        kind=kind, doc=self.doc_above(n))

    def type_name(self, n):
        if n.type == "generic_type":
            n = self.kids(n)[0]
        return ir.Name(self.span(n), self.text(n))

    def s_class_declaration(self, n):
        return self._class(n)

    def s_interface_declaration(self, n):
        return self._class(n, "interface")

    def s_enum_declaration(self, n):
        return self._class(n, "enum")

    def s_record_declaration(self, n):
        return self._class(n, "record")

    def s_annotation_type_declaration(self, n):
        return []

    def s_field_declaration(self, n, decl="field"):
        typ, out = self.text(self.field(n, "type")), []
        many = self.fields(n, "declarator")
        for d in many:
            out.append(ir.Assign(self.span(n) if len(many) == 1 else self.span(d), [self.name_node(self.field(d, "name"))],
                                 self.opt(self.field(d, "value")), decl=decl, type=typ))
        return out

    def s_local_variable_declaration(self, n):
        return self.s_field_declaration(n, "let")

    s_constant_declaration = s_field_declaration

    def s_method_declaration(self, n):
        name, (words, decs) = self.field(n, "name"), self._modifiers(n)
        ctor = n.type == "constructor_declaration"
        return ir.Function(self.span(n), self.text(name), self.params(self.field(n, "parameters")),
                           self.block(self.field(n, "body")), name_span=self.span(name), decorators=decs,
                           returns=self.text(self.field(n, "type")), doc=self.doc_above(n),
                           role="constructor" if ctor else "static" if "static" in words else "method")

    s_constructor_declaration = s_method_declaration

    def s_static_initializer(self, n):
        return self.block(self.kids(n)[0]) if self.kids(n) else []

    def params(self, n):
        out = []
        for c in (self.kids(n) if n is not None else []):
            if c.type == "formal_parameter":
                out.append(ir.Param(self.span(c), self.name_node(self.field(c, "name")), None, self.text(self.field(c, "type"))))
            elif c.type == "spread_parameter":
                d = next((x for x in self.kids(c) if x.type == "variable_declarator"), None)
                if d is not None:
                    out.append(ir.Param(self.span(c), self.name_node(self.field(d, "name")), None, "", "star"))
            elif c.type == "identifier":
                out.append(ir.Param(self.span(c), self.name_node(c)))
        return out

    def s_explicit_constructor_invocation(self, n):
        fn = self.expr(self.field(n, "constructor"))
        return ir.ExprStmt(self.span(n), ir.Call(self.span(n), fn, self._args(self.field(n, "arguments")), []))

    def s_enhanced_for_statement(self, n):
        return ir.Loop(self.span(n), "each", self.name_node(self.field(n, "name")), self.expr(self.field(n, "value")),
                       None, [], [], self.body_of(self.field(n, "body")), [])

    def s_try_statement(self, n):
        handlers, final, items = [], [], []
        res = self.field(n, "resources")
        for r in (self.kids(res) if res is not None else []):
            if r.type == "resource" and self.field(r, "name") is not None:
                items.append((self.expr(self.field(r, "value")), self.name_node(self.field(r, "name"))))
        for c in self.kids(n):
            if c.type == "catch_clause":
                p = next((x for x in self.kids(c) if x.type == "catch_formal_parameter"), None)
                types = [ir.Name(self.span(t), self.text(t)) for ct in self.kids(p) if ct.type == "catch_type"
                         for t in self.kids(ct)] if p is not None else []
                typ = types[0] if len(types) == 1 else ir.TupleLit(self.span(p), types) if types else None
                handlers.append(ir.Handler(self.span(c), typ, self.name_node(self.field(p, "name")) if p is not None else None,
                                           self.block(self.field(c, "body"))))
            elif c.type == "finally_clause":
                final = self.block(self.kids(c)[0])
        body = self.block(self.field(n, "body"))
        if items:
            body = [ir.With(self.span(n), items, body)]
        return ir.Try(self.span(n), body, handlers, [], final) if handlers or final else body

    s_try_with_resources_statement = s_try_statement

    def s_synchronized_statement(self, n):
        k = self.kids(n)
        return ir.With(self.span(n), [(self.expr(k[0]), None)], self.block(k[-1]))

    def s_switch_expression(self, n):
        return self._switch(n)

    def _switch(self, n):
        cases = []
        for g in self.kids(self.field(n, "body")):
            tests, body = [], []
            for c in self.kids(g):
                if c.type == "switch_label":
                    tests += [self.expr(x) for x in self.kids(c)]
                else:
                    body += self.stmts(c)
            if g.type == "switch_rule" and not (body and isinstance(body[-1], (ir.Return, ir.Raise, ir.Jump))):
                body.append(ir.Jump(self.span(g), "break"))
            cases.append(ir.Case(self.span(g), tests, body))
        return ir.Switch(self.span(n), self.expr(self.field(n, "condition")), cases)

    def s_yield_statement(self, n):
        return ir.Return(self.span(n), self.expr(self.kids(n)[0]))

    def s_assert_statement(self, n):
        k = self.kids(n)
        return ir.Assert(self.span(n), self.expr(k[0]), self.expr(k[1]) if len(k) > 1 else None)

    # ------------------------------------------------------------ expressions

    def _args(self, a):
        return [self.expr(c) for c in self.kids(a)] if a is not None else []

    x_decimal_integer_literal = CFamily.number
    x_hex_integer_literal = CFamily.number
    x_octal_integer_literal = CFamily.number
    x_binary_integer_literal = CFamily.number
    x_decimal_floating_point_literal = CFamily.number

    def x_string_literal(self, n):
        t = self.text(n)
        q = 3 if t.startswith('"""') else 1
        return ir.Const(self.span(n), unescape(t[q:-q]), "str")

    def x_character_literal(self, n):
        return ir.Const(self.span(n), unescape(self.text(n)[1:-1]), "char")

    def x_field_access(self, n):
        f = self.field(n, "field")
        return ir.Attr(self.span(n), self.expr(self.field(n, "object")), self.text(f), name_span=self.span(f))

    def x_scoped_identifier(self, n):
        f = self.field(n, "name")
        return ir.Attr(self.span(n), self.expr(self.field(n, "scope")), self.text(f), name_span=self.span(f))

    x_scoped_type_identifier = CFamily.x_identifier

    def x_generic_type(self, n):
        return self.type_name(n)

    def x_array_access(self, n):
        return ir.Index(self.span(n), self.expr(self.field(n, "array")), self.expr(self.field(n, "index")))

    def x_method_invocation(self, n):
        name, obj = self.field(n, "name"), self.field(n, "object")
        fn = self.name_node(name) if obj is None else ir.Attr(
            (*self.span(obj)[:2], *self.span(name)[2:]), self.expr(obj), self.text(name), name_span=self.span(name))
        return ir.Call(self.span(n), fn, self._args(self.field(n, "arguments")), [])

    def x_object_creation_expression(self, n):
        call = ir.Call(self.span(n), self.type_name(self.field(n, "type")), self._args(self.field(n, "arguments")), [], is_new=True)
        body = next((c for c in self.kids(n) if c.type == "class_body"), None)
        if body is not None:          # anonymous class: keep its methods reachable
            members = [s for c in self.kids(body) for s in self.stmts(c)]
            call.args.append(ir.Raw(self.span(body), "{ ... }", members))
        return call

    def x_array_creation_expression(self, n):
        v = self.field(n, "value")
        if v is not None:
            return self.expr(v)
        dims = [self.expr(self.kids(d)[0]) for d in self.fields(n, "dimensions") if self.kids(d)]
        sp = self.span(n)
        e = ir.Const(sp, None, "null")
        prim = self.text(self.field(n, "type"))
        if prim in ("int", "long", "short", "byte", "double", "float"):
            e = ir.Const(sp, 0, "int")
        elif prim == "boolean":
            e = ir.Const(sp, False, "bool")
        for d in reversed(dims):
            e = ir.Binary(sp, "*", ir.ListLit(sp, [e]), d)
        return e

    def x_array_initializer(self, n):
        return ir.ListLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    x_element_value_array_initializer = x_array_initializer

    def x_lambda_expression(self, n):
        p, body = self.field(n, "parameters"), self.field(n, "body")
        params = [ir.Param(self.span(p), self.name_node(p))] if p.type == "identifier" else self.params(p)
        is_expr = body.type != "block"
        stmts = [ir.Return(self.span(body), self.expr(body))] if is_expr else self.block(body)
        return ir.Lambda(self.span(n), ir.Function(self.span(n), "->", params, stmts, name_span=self.span(n),
                                                   is_expr=is_expr, is_arrow=True))

    def x_method_reference(self, n):
        k = self.kids(n)
        if len(k) == 2:
            return ir.Attr(self.span(n), self.expr(k[0]), self.text(k[1]), name_span=self.span(k[1]))
        return self.expr(k[0])

    def x_cast_expression(self, n):
        return ir.Cast(self.span(n), self.expr(self.field(n, "value")), self.text(self.field(n, "type")))

    def x_instanceof_expression(self, n):
        right = self.field(n, "right")
        return ir.Binary(self.span(n), "instanceof", self.expr(self.field(n, "left")),
                         self.type_name(right) if right is not None else ir.Raw(self.span(n), ""))

    def x_switch_expression(self, n):
        return ir.Raw(self.span(n), self.text(n), [self._switch(n)])

    def x_class_literal(self, n):
        return self.type_name(self.kids(n)[0])
