"""JavaScript, JSX, TypeScript and TSX -> IR."""
from __future__ import annotations

import html
import re

import tree_sitter_javascript as js_grammar
import tree_sitter_typescript as ts_grammar
from tree_sitter import Language

from .. import ir
from .base import CFamily, unescape
from .python import merge_text


class JavaScriptFrontend(CFamily):
    lang = "javascript"
    grammar = Language(js_grammar.language())
    comment_types = {"comment", "html_comment", "hash_bang_line"}

    def unwrap_string(self, n) -> str:
        return unescape(self.text(n)[1:-1])

    def type_text(self, n) -> str:
        return self.text(n).lstrip(":").strip() if n is not None else ""

    # ------------------------------------------------------------- statements

    def _declaration(self, n, kind):
        out = []
        many = [c for c in self.kids(n) if c.type == "variable_declarator"]
        for c in many:
            name, value = self.field(c, "name"), self.field(c, "value")
            sp = self.span(n) if len(many) == 1 else self.span(c)
            while value is not None and value.type in ("parenthesized_expression", "as_expression", "satisfies_expression") \
                    and self.kids(value) and self.kids(value)[0].type in FUNCTION_EXPRS:
                value = self.kids(value)[0]
            if value is not None and value.type in FUNCTION_EXPRS and name.type == "identifier":
                # const f = () => {...}   reads as a function called f, so treat it as one
                fn = self._function(value, self.text(name), self.span(name), sp, n)
                out.append(fn)
                continue
            if value is not None and value.type == "class" and name.type == "identifier":
                cls = self.s_class_declaration(value)
                cls.name, cls.name_span, cls.span = self.text(name), self.span(name), sp
                out.append(cls)
                continue
            out.append(ir.Assign(sp, [self.target(name)], self.opt(value), decl=kind,
                                 type=self.type_text(self.field(c, "type"))))
        return out

    def s_lexical_declaration(self, n):
        return self._declaration(n, self.text(self.field(n, "kind")) or "let")

    def s_variable_declaration(self, n):
        return self._declaration(n, "var")

    def s_using_declaration(self, n):
        return self._declaration(n, "const")

    def _function(self, n, name, name_span, span=None, outer=None, role=""):
        body = self.field(n, "body")
        single = self.field(n, "parameter")
        params = [ir.Param(self.span(single), self.target(single))] if single is not None \
            else self.params(self.field(n, "parameters"))
        is_expr = body is not None and body.type != "statement_block"
        if body is None:
            stmts = []
        elif is_expr:
            stmts = [ir.Return(self.span(body), self.expr(body))]
        else:
            stmts = self.block(body)
        fn = ir.Function(span or self.span(n), name, params, stmts, name_span=name_span,
                         is_async=self.has_token(n, "async"), is_expr=is_expr, is_arrow=n.type == "arrow_function",
                         is_generator="generator" in n.type or (n.type == "method_definition" and self.has_token(n, "*")),
                         returns=self.type_text(self.field(n, "return_type")), doc=self._doc(outer or n), role=role)
        return fn

    def _doc(self, n):
        if n.parent is not None and n.parent.type == "export_statement":
            n = n.parent
        return self.doc_above(n)

    def s_function_declaration(self, n):
        name = self.field(n, "name")
        return self._function(n, self.text(name), self.span(name))

    s_generator_function_declaration = s_function_declaration

    def s_function_signature(self, n):
        return []

    def params(self, n):
        out = []
        for c in (self.kids(n) if n is not None else []):
            sp, default, typ, kind, t = self.span(c), None, "", "", c
            if c.type in ("required_parameter", "optional_parameter"):
                t = self.field(c, "pattern")
                typ = self.type_text(self.field(c, "type"))
                default = self.opt(self.field(c, "value"))
                if t is None or t.type == "this":
                    continue
            if t.type == "assignment_pattern":
                default, t = self.expr(self.field(t, "right")), self.field(t, "left")
            if t.type == "rest_pattern":
                kind, t = "star", self.kids(t)[0]
            out.append(ir.Param(sp, self.target(t), default, typ, kind))
        return out

    def target(self, n):
        t = n.type
        if t in ("array_pattern", "array"):
            return ir.TupleLit(self.span(n), [self.target(c) for c in self.kids(n)])
        if t in ("object_pattern", "object"):
            items, rest = [], None
            for c in self.kids(n):
                if c.type in ("shorthand_property_identifier_pattern", "shorthand_property_identifier"):
                    items.append((self.text(c), self.name_node(c)))
                elif c.type in ("pair_pattern", "pair"):
                    items.append((self.key_text(self.field(c, "key")), self.target(self.field(c, "value"))))
                elif c.type == "object_assignment_pattern":
                    left = self.field(c, "left")
                    items.append((self.text(left), ir.DefaultPat(self.span(c), self.name_node(left),
                                                                 self.expr(self.field(c, "right")))))
                elif c.type in ("rest_pattern", "spread_element"):
                    rest = self.target(self.kids(c)[0])
            return ir.DictPat(self.span(n), items, rest)
        if t == "assignment_pattern":
            return ir.DefaultPat(self.span(n), self.target(self.field(n, "left")), self.expr(self.field(n, "right")))
        if t in ("rest_pattern", "spread_element"):
            return ir.Spread(self.span(n), self.target(self.kids(n)[0]))
        return self.expr(n)

    def key_text(self, n):
        return self.unwrap_string(n) if n.type == "string" else self.text(n)

    def s_class_declaration(self, n):
        name = self.field(n, "name")
        bases = []
        for h in (c for c in self.kids(n) if c.type == "class_heritage"):
            ext = [c for c in self.kids(h) if c.type == "extends_clause"]
            for e in ext:
                bases += [self.expr(c) for c in self.fields(e, "value")]
            if not ext:
                bases += [self.expr(c) for c in self.kids(h) if c.type not in ("implements_clause",)]
        body, extra = [], []
        for c in self.kids(self.field(n, "body")) if self.field(n, "body") is not None else []:
            if c.type == "method_definition":
                fname = self.field(c, "name")
                nm = self.key_text(fname)
                role = "constructor" if nm == "constructor" else "static" if self.has_token(c, "static") else \
                    "getter" if self.has_token(c, "get") else "setter" if self.has_token(c, "set") else "method"
                fn = self._function(c, nm, self.span(fname), role=role)
                if nm == "constructor":
                    extra = self._param_properties(c)
                    fn.body = extra + fn.body
                body.append(fn)
            elif c.type in ("field_definition", "public_field_definition"):
                fname = self.field(c, "name") or self.field(c, "property")
                value = self.field(c, "value")
                if fname is None:
                    continue
                if value is not None and value.type in FUNCTION_EXPRS:
                    body.append(self._function(value, self.text(fname), self.span(fname), self.span(c), c, role="method"))
                else:
                    body.append(ir.Assign(self.span(c), [self.name_node(fname)], self.opt(value), decl="field",
                                          type=self.type_text(self.field(c, "type"))))
            elif c.type == "class_static_block":
                body.extend(self.block(self.field(c, "body")))
        return ir.Class(self.span(n), self.text(name) or "(anonymous)", bases, body,
                        name_span=self.span(name) if name is not None else self.span(n), doc=self._doc(n),
                        decorators=[self.expr(self.kids(c)[0]) for c in self.kids(n) if c.type == "decorator" and self.kids(c)])

    def _param_properties(self, ctor):
        """TypeScript `constructor(private api: Api)` also assigns this.api = api."""
        out = []
        for p in self.kids(self.field(ctor, "parameters")):
            if any(c.type in ("accessibility_modifier", "readonly") for c in p.children):
                pat = self.field(p, "pattern")
                if pat is not None and pat.type == "identifier":
                    sp, nm = self.span(p), self.text(pat)
                    out.append(ir.Assign(sp, [ir.Attr(sp, ir.Name(sp, "this"), nm, name_span=self.span(pat))],
                                         ir.Name(self.span(pat), nm), type=self.type_text(self.field(p, "type"))))
        return out

    s_abstract_class_declaration = s_class_declaration

    def s_interface_declaration(self, n):
        name = self.field(n, "name")
        fields = []
        body = self.field(n, "body")
        for c in (self.kids(body) if body is not None else []):
            f = self.field(c, "name")
            if f is not None:
                typ = self.type_text(self.field(c, "type")) or self.type_text(self.field(c, "return_type"))
                fields.append(ir.Assign(self.span(c), [self.name_node(f)], None, decl="field", type=typ))
        return ir.Class(self.span(n), self.text(name), [], fields, name_span=self.span(name), kind="interface", doc=self._doc(n))

    def s_type_alias_declaration(self, n):
        name, value = self.field(n, "name"), self.field(n, "value")
        fields = []
        if value is not None and value.type == "object_type":
            for c in self.kids(value):
                f = self.field(c, "name")
                if f is not None:
                    fields.append(ir.Assign(self.span(c), [self.name_node(f)], None, decl="field",
                                            type=self.type_text(self.field(c, "type"))))
        return ir.Class(self.span(n), self.text(name), [], fields, name_span=self.span(name), kind="type", doc=self._doc(n))

    def s_enum_declaration(self, n):
        name, fields = self.field(n, "name"), []
        for c in self.kids(self.field(n, "body")):
            f = self.field(c, "name") if c.type == "enum_assignment" else c
            v = self.field(c, "value") if c.type == "enum_assignment" else None
            fields.append(ir.Assign(self.span(c), [self.name_node(f)], self.opt(v), decl="field"))
        return ir.Class(self.span(n), self.text(name), [], fields, name_span=self.span(name), kind="enum", doc=self._doc(n))

    def s_ambient_declaration(self, n):
        return []

    def s_internal_module(self, n):
        return self.block(self.field(n, "body"))

    s_module = s_internal_module

    def s_for_in_statement(self, n):
        kind = self.text(self.field(n, "kind"))
        target = self.target(self.field(n, "left"))
        return ir.Loop(self.span(n), "each", target, self.expr(self.field(n, "right")), None, [], [],
                       self.body_of(self.field(n, "body")), [], over="keys" if self.text(self.field(n, "operator")) == "in" else "",
                       is_async=self.has_token(n, "await")) if kind or target else []

    def s_try_statement(self, n):
        h, f = self.field(n, "handler"), self.field(n, "finalizer")
        handlers = []
        if h is not None:
            p = self.field(h, "parameter")
            handlers.append(ir.Handler(self.span(h), None, self.target(p) if p is not None else None,
                                       self.block(self.field(h, "body"))))
        return ir.Try(self.span(n), self.block(self.field(n, "body")), handlers, [],
                      self.block(self.field(f, "body")) if f is not None else [])

    def s_switch_statement(self, n):
        cases = []
        for c in self.kids(self.field(n, "body")):
            body = [s for b in self.fields(c, "body") for s in self.stmts(b)]
            v = self.field(c, "value")
            cases.append(ir.Case(self.span(c), [self.expr(v)] if v is not None else [], body))
        return ir.Switch(self.span(n), self.expr(self.field(n, "value")), cases)

    def s_import_statement(self, n):
        src = self.field(n, "source")
        if src is None:
            return []
        names, whole = [], ""
        for clause in (c for c in self.kids(n) if c.type == "import_clause"):
            for c in self.kids(clause):
                if c.type == "identifier":
                    names.append(("default", self.text(c), self.span(c)))
                elif c.type == "namespace_import":
                    whole = self.text(self.kids(c)[0])
                elif c.type == "named_imports":
                    for s in self.kids(c):
                        nm, alias = self.field(s, "name"), self.field(s, "alias")
                        local = alias if alias is not None else nm
                        names.append((self.text(nm), self.text(local), self.span(local)))
        return ir.Import(self.span(n), self.unwrap_string(src), names, whole=whole)

    def s_export_statement(self, n):
        src = self.field(n, "source")
        module = self.unwrap_string(src) if src is not None else ""
        decl, value = self.field(n, "declaration"), self.field(n, "value")
        is_default = self.has_token(n, "default")
        out = []
        if decl is not None:
            out = self.stmts(decl)
            for s in out:
                for nm in declared(s):
                    self.file.exports[nm] = nm
                    if is_default:
                        self.file.exports["default"] = nm
            if len(out) == 1:
                out[0].span = self.span(n)
            return out
        if value is not None:
            if value.type in FUNCTION_EXPRS or value.type == "class":
                fn = self._function(value, "default", self.span(value), self.span(n), n) if value.type != "class" \
                    else self.s_class_declaration(value)
                self.file.exports["default"] = fn.name
                return [fn]
            e = self.expr(value)
            if isinstance(e, ir.Name):
                self.file.exports["default"] = e.id
                return [ir.Export(self.span(n), [(e.id, "default")])]
            # export default memo(Thing) / connect(...)(Thing): follow the last plain name inside
            inner = [x.id for x in ir.walk(e) if isinstance(x, ir.Name)]
            self.file.exports["default"] = "default"
            return [ir.Assign(self.span(n), [ir.Name(self.span(value), "default")], e, decl="const",
                              type="wraps:" + inner[-1] if inner else "")]
        names = []
        for c in self.kids(n):
            if c.type == "export_clause":
                for s in self.kids(c):
                    local = self.text(self.field(s, "name"))
                    ext = self.text(self.field(s, "alias")) or local
                    names.append((local, ext))
                    self.file.exports[ext] = (module, local) if module else local
            elif c.type == "namespace_export":
                self.file.exports[self.text(self.kids(c)[0])] = (module, "*")
        if module and not names and self.has_token(n, "*"):
            self.file.star_exports.append(module)
        return [ir.Export(self.span(n), names, module)]

    def stmts(self, n):
        out = super().stmts(n)
        # CommonJS: module.exports = x, module.exports = {a, b}, exports.a = x
        for s in out:
            if isinstance(s, ir.Assign) and s.op == "=" and s.value is not None:
                for t in s.targets:
                    d = ir.dotted(t)
                    if d == "module.exports":
                        if isinstance(s.value, ir.Name):
                            self.file.exports["default"] = s.value.id
                        elif isinstance(s.value, ir.DictLit):
                            for k, v in s.value.items:
                                if isinstance(k, ir.Const) and isinstance(v, ir.Name):
                                    self.file.exports[str(k.value)] = v.id
                    elif d.startswith(("exports.", "module.exports.")) and isinstance(s.value, ir.Name):
                        self.file.exports[d.rsplit(".", 1)[1]] = s.value.id
        return out

    # ------------------------------------------------------------ expressions

    def x_string(self, n):
        return ir.Const(self.span(n), self.unwrap_string(n), "str")

    def x_regex(self, n):
        return ir.Const(self.span(n), self.text(n), "regex")

    def x_template_string(self, n):
        parts = []
        for c in n.children[1:-1]:
            if c.type == "template_substitution":
                parts.append(self.expr(self.kids(c)[0]) if self.kids(c) else "")
            else:
                parts.append(unescape(self.text(c)))
        parts = merge_text(parts)
        if all(isinstance(p, str) for p in parts):
            return ir.Const(self.span(n), "".join(parts), "str")
        return ir.Template(self.span(n), parts)

    def x_shorthand_property_identifier(self, n):
        return self.name_node(n)

    x_shorthand_property_identifier_pattern = x_shorthand_property_identifier
    x_private_property_identifier = x_shorthand_property_identifier

    def x_array(self, n):
        return ir.ListLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    def x_array_pattern(self, n):
        return self.target(n)

    x_object_pattern = x_array_pattern
    x_assignment_pattern = x_array_pattern
    x_rest_pattern = x_array_pattern

    def x_object(self, n):
        items = []
        for c in self.kids(n):
            if c.type == "pair":
                k = self.field(c, "key")
                key = self.expr(self.kids(k)[0]) if k.type == "computed_property_name" \
                    else ir.Const(self.span(k), self.key_text(k), "str")
                v = self.field(c, "value")
                if v.type in FUNCTION_EXPRS:
                    nm = self.key_text(k)
                    items.append((key, ir.Lambda(self.span(v), self._function(v, nm, self.span(k)))))
                else:
                    items.append((key, self.expr(v)))
            elif c.type == "shorthand_property_identifier":
                items.append((ir.Const(self.span(c), self.text(c), "str"), self.name_node(c)))
            elif c.type == "spread_element":
                items.append((None, self.expr(self.kids(c)[0])))
            elif c.type == "method_definition":
                f = self.field(c, "name")
                items.append((ir.Const(self.span(f), self.key_text(f), "str"),
                              ir.Lambda(self.span(c), self._function(c, self.key_text(f), self.span(f)))))
        return ir.DictLit(self.span(n), items)

    def x_spread_element(self, n):
        return ir.Spread(self.span(n), self.expr(self.kids(n)[0]))

    def x_member_expression(self, n):
        p = self.field(n, "property")
        return ir.Attr(self.span(n), self.expr(self.field(n, "object")), self.text(p),
                       optional=self.field(n, "optional_chain") is not None, name_span=self.span(p))

    x_nested_identifier = x_member_expression

    def x_subscript_expression(self, n):
        return ir.Index(self.span(n), self.expr(self.field(n, "object")), self.expr(self.field(n, "index")),
                        optional=self.field(n, "optional_chain") is not None)

    def _args(self, a):
        return [self.expr(c) for c in self.kids(a)] if a is not None else []

    def x_call_expression(self, n):
        fn, a = self.field(n, "function"), self.field(n, "arguments")
        args = [self.expr(a)] if a is not None and a.type == "template_string" else self._args(a)
        f = ir.Name(self.span(fn), "import") if fn.type == "import" else self.expr(fn)
        return ir.Call(self.span(n), f, args, [], optional=self.has_token(n, "?.") or any(c.type == "optional_chain" for c in n.children))

    def x_new_expression(self, n):
        return ir.Call(self.span(n), self.expr(self.field(n, "constructor")), self._args(self.field(n, "arguments")), [], is_new=True)

    def x_await_expression(self, n):
        return ir.Await(self.span(n), self.expr(self.kids(n)[0]))

    def x_yield_expression(self, n):
        k = self.kids(n)
        return ir.Yield(self.span(n), self.expr(k[0]) if k else None, delegate=self.has_token(n, "*"))

    def x_arrow_function(self, n):
        name = self.field(n, "name")
        return ir.Lambda(self.span(n), self._function(n, self.text(name) if name is not None else "=>",
                                                      self.span(name) if name is not None else self.span(n)))

    x_function_expression = x_arrow_function
    x_generator_function = x_arrow_function

    def x_class(self, n):
        return ir.Raw(self.span(n), self.text(n), [self.s_class_declaration(n)])

    def x_as_expression(self, n):
        k = self.kids(n)
        return ir.Cast(self.span(n), self.expr(k[0]), self.text(k[1]) if len(k) > 1 else "const")

    x_satisfies_expression = x_as_expression

    def x_type_assertion(self, n):
        return self.expr(self.kids(n)[-1])

    def x_non_null_expression(self, n):
        return self.expr(self.kids(n)[0])

    def x_meta_property(self, n):
        return ir.Name(self.span(n), self.text(n))

    def x_import(self, n):
        return ir.Name(self.span(n), "import")

    # -------------------------------------------------------------------- JSX

    def _jsx(self, n, open_tag, children):
        name = self.field(open_tag, "name")
        tag = self.text(name) if name is not None else ""
        attrs = []
        for a in self.fields(open_tag, "attribute"):
            k = self.kids(a)
            if a.type == "jsx_attribute":
                attrs.append((self.text(k[0]), self.expr(k[1]) if len(k) > 1 else None, self.span(a)))
            elif k:
                e = self.expr(k[0])
                attrs.append((None, e.x if isinstance(e, ir.Spread) else e, self.span(a)))
        is_component = bool(tag) and (tag[0].isupper() or "." in tag)
        return ir.JSX(self.span(n), tag, self.expr(name) if is_component else None, attrs, children)

    def x_jsx_element(self, n):
        kids = []
        for c in self.kids(n):
            if c.type in ("jsx_opening_element", "jsx_closing_element"):
                continue
            if c.type in ("jsx_text", "html_character_reference", "ERROR"):     # a bare & in text trips the grammar
                t = jsx_text(self.text(c))
                if t:
                    if kids and isinstance(kids[-1], ir.Const) and kids[-1].type == "str":
                        kids[-1].value += t
                    else:
                        kids.append(ir.Const(self.span(c), t, "str"))
            elif c.type == "jsx_expression":
                if self.kids(c):
                    kids.append(self.expr(self.kids(c)[0]))
            else:
                kids.append(self.expr(c))
        return self._jsx(n, self.field(n, "open_tag"), kids)

    def x_jsx_self_closing_element(self, n):
        return self._jsx(n, n, [])

    def x_jsx_expression(self, n):
        return self.expr(self.kids(n)[0]) if self.kids(n) else ir.Const(self.span(n), None, "null")

    def x_jsx_fragment(self, n):
        return ir.JSX(self.span(n), "", None, [], [self.expr(c) for c in self.kids(n)])


NAMES_A_TYPE = {"type_alias_declaration", "interface_declaration", "class_declaration", "abstract_class_declaration", "type_parameter"}


def type_uses(fe) -> list:
    """Every type the code names: in an annotation, a generic, `implements`, `extends`, `as` or `satisfies`. `body: Body`
    gives `(("Body",), span)`; `tok.Scope` gives `(("tok", "Scope"), span)`. The name a declaration gives itself and a
    generic's own parameters (`<T>`) are not uses."""
    out, stack = [], [(fe.tree.root_node, frozenset())]
    while stack:
        n, params = stack.pop()
        t = n.type
        if t == "type_identifier":
            p, name = n.parent, fe.text(n)
            if name not in params and not (p is not None and p.type in NAMES_A_TYPE and p.child_by_field_name("name") == n):
                out.append(((name,), fe.span(n)))
            continue
        if t == "nested_type_identifier":
            parts, last = fe.text(n).replace(" ", "").split("."), n.child_by_field_name("name")
            if all(parts) and last is not None:
                out.append((tuple(parts), fe.span(last)))
            continue
        if t == "type_query":                                # `typeof x` names a value: still a use of x
            x = n.named_children[0] if n.named_children else None
            parts = fe.text(x).replace(" ", "").split(".") if x is not None and x.type in ("identifier", "member_expression") else []
            if parts and all(p.isidentifier() for p in parts):
                out.append((tuple(parts), fe.span(x)))
            continue
        if t in ("string", "template_string", "comment"):
            continue
        tp = n.child_by_field_name("type_parameters")
        if tp is not None:
            params = params | {fe.text(c.child_by_field_name("name")) for c in tp.named_children if c.type == "type_parameter" and c.child_by_field_name("name") is not None}
        stack.extend((c, params) for c in n.named_children)
    return out


class TypeScriptFrontend(JavaScriptFrontend):
    lang = "typescript"
    grammar = Language(ts_grammar.language_typescript())

    def lower(self) -> ir.FileIR:
        f = JavaScriptFrontend.lower(self)
        f.type_uses = type_uses(self)
        return f


class TSXFrontend(JavaScriptFrontend):
    lang = "typescript"
    grammar = Language(ts_grammar.language_tsx())
    lower = TypeScriptFrontend.lower


FUNCTION_EXPRS = {"arrow_function", "function_expression", "generator_function", "function"}


def declared(s) -> list:
    if isinstance(s, (ir.Function, ir.Class)):
        return [s.name]
    if isinstance(s, ir.Assign):
        return [n.id for t in s.targets for n in ir.target_names(t)]
    return []


def jsx_text(t: str) -> str:
    """React's whitespace rule: lines are trimmed and joined, blank lines vanish."""
    t = html.unescape(t)
    if "\n" not in t:
        return t
    lines = t.split("\n")
    out = []
    for i, ln in enumerate(lines):
        ln = re.sub(r"[ \t]+", " ", ln)
        if i > 0:
            ln = ln.lstrip()
        if i < len(lines) - 1:
            ln = ln.rstrip()
        if ln:
            out.append(ln)
    return " ".join(out)
