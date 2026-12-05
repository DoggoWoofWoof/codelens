"""Python -> IR."""
from __future__ import annotations

import tree_sitter_python as grammar
from tree_sitter import Language

from .. import ir
from .base import Lowering, unescape


class PythonFrontend(Lowering):
    lang = "python"
    comment_types = {"comment", "line_continuation"}
    grammar = Language(grammar.language())

    # ------------------------------------------------------------- statements

    def s_expression_statement(self, n):
        out = []
        k = self.kids(n)
        if len(k) > 1 and not any(c.type in ("assignment", "augmented_assignment") for c in k):
            return [ir.ExprStmt(self.span(n), ir.TupleLit(self.span(n), [self.expr(c) for c in k]))]
        for c in k:
            if c.type in ("assignment", "augmented_assignment"):
                out.append(self._assign(c))
            else:
                out.append(ir.ExprStmt(self.span(n), self.expr(c)))
        return out

    def _assign(self, n):
        op = self.field(n, "operator")
        targets = [self.target(self.field(n, "left"))]
        typ = self.text(self.field(n, "type"))
        right = self.field(n, "right")
        while right is not None and right.type == "assignment":
            targets.append(self.target(self.field(right, "left")))
            right = self.field(right, "right")
        return ir.Assign(self.span(n), targets, self.opt(right), op=self.text(op) if op else "=", type=typ)

    def target(self, n):
        if n.type in ("pattern_list", "tuple_pattern", "expression_list", "tuple"):
            return ir.TupleLit(self.span(n), [self.target(c) for c in self.kids(n)])
        if n.type in ("list_pattern", "list"):
            return ir.ListLit(self.span(n), [self.target(c) for c in self.kids(n)])
        if n.type in ("list_splat_pattern", "list_splat"):
            return ir.Spread(self.span(n), self.target(self.kids(n)[0]))
        if n.type == "as_pattern_target":
            return self.target(self.kids(n)[0]) if self.kids(n) else self.name_node(n)
        return self.expr(n)

    def s_return_statement(self, n):
        k = self.kids(n)
        return ir.Return(self.span(n), self.expr(k[0]) if k else None)

    def s_if_statement(self, n):
        node = ir.If(self.span(n), self.expr(self.field(n, "condition")), self.block(self.field(n, "consequence")), [])
        cur = node
        for alt in self.fields(n, "alternative"):
            if alt.type == "elif_clause":
                nxt = ir.If(self.span(alt), self.expr(self.field(alt, "condition")),
                            self.block(self.field(alt, "consequence")), [])
                cur.orelse = [nxt]
                cur = nxt
            else:
                cur.orelse = self.block(self.field(alt, "body"))
        return node

    def _else(self, n):
        for alt in self.fields(n, "alternative"):
            return self.block(self.field(alt, "body"))
        return []

    def s_for_statement(self, n):
        return ir.Loop(self.span(n), "each", self.target(self.field(n, "left")), self.expr(self.field(n, "right")),
                       None, [], [], self.block(self.field(n, "body")), self._else(n),
                       is_async=self.has_token(n, "async"))

    def s_while_statement(self, n):
        return ir.Loop(self.span(n), "while", None, None, self.expr(self.field(n, "condition")), [], [],
                       self.block(self.field(n, "body")), self._else(n))

    def s_try_statement(self, n):
        handlers, orelse, final = [], [], []
        for c in self.kids(n):
            if c.type in ("except_clause", "except_group_clause"):
                k = self.kids(c)
                body = next((x for x in k if x.type == "block"), None)
                head = next((x for x in k if x.type != "block"), None)
                typ = name = None
                if head is not None and head.type == "as_pattern":
                    typ, name = self._as_pattern(head)
                elif head is not None:
                    typ = self.expr(head)
                handlers.append(ir.Handler(self.span(c), typ, name, self.block(body)))
            elif c.type == "else_clause":
                orelse = self.block(self.field(c, "body"))
            elif c.type == "finally_clause":
                final = self.block(next((x for x in self.kids(c) if x.type == "block"), None))
        return ir.Try(self.span(n), self.block(self.field(n, "body")), handlers, orelse, final)

    def _as_pattern(self, n):
        alias = self.field(n, "alias")
        return self.expr(self.kids(n)[0]), (self.target(alias) if alias is not None else None)

    def s_with_statement(self, n):
        items = []
        clause = next((c for c in self.kids(n) if c.type == "with_clause"), None)
        stack = [c for c in (self.kids(clause) if clause else [])]
        for c in stack:
            v = self.field(c, "value") if c.type == "with_item" else c
            items.append(self._as_pattern(v) if v.type == "as_pattern" else (self.expr(v), None))
        return ir.With(self.span(n), items, self.block(self.field(n, "body")), is_async=self.has_token(n, "async"))

    def s_function_definition(self, n, decorators=(), outer=None):
        name = self.field(n, "name")
        body = self.block(self.field(n, "body"))
        doc = ""
        if body and isinstance(body[0], ir.ExprStmt) and isinstance(body[0].x, ir.Const) and body[0].x.type == "str":
            doc = dedent_doc(body[0].x.value)
            body = body[1:]
        if not doc:
            doc = self.doc_above(outer or n)
        fn = ir.Function(self.span(n), self.text(name), self.params(self.field(n, "parameters")), body,
                         name_span=self.span(name), is_async=self.has_token(n, "async"),
                         decorators=list(decorators), returns=self.text(self.field(n, "return_type")), doc=doc)
        fn.is_generator = any(isinstance(x, ir.Yield) for st in body for x in ir.walk(st, into_functions=False))
        for d in decorators:
            t = ir.dotted(d if not isinstance(d, ir.Call) else d.fn)
            if t in ("staticmethod", "classmethod"):
                fn.role = "static"
            elif t == "property" or t.endswith("cached_property"):
                fn.role = "getter"
            elif t.endswith(".setter"):
                fn.role = "setter"
        return fn

    def params(self, n):
        out, kwonly = [], False
        for c in (self.kids(n) if n is not None else []):
            sp, t = self.span(c), c.type
            if t in ("keyword_separator", "positional_separator"):
                kwonly = kwonly or t == "keyword_separator"
                continue
            kind, typ, default, target = ("kwonly" if kwonly else ""), "", None, None
            if t in ("default_parameter", "typed_default_parameter"):
                target, default = self.target(self.field(c, "name")), self.expr(self.field(c, "value"))
                typ = self.text(self.field(c, "type"))
            elif t == "typed_parameter":
                typ = self.text(self.field(c, "type"))
                c = self.kids(c)[0]
                t = c.type
            if t in ("list_splat_pattern", "dictionary_splat_pattern"):
                kind = "star" if t == "list_splat_pattern" else "starstar"
                target = self.name_node(self.kids(c)[0]) if self.kids(c) else self.name_node(c)
                kwonly = kwonly or kind == "star"
            if target is None:
                target = self.target(c)
            out.append(ir.Param(sp, target, default, typ, kind))
        return out

    def s_class_definition(self, n, decorators=(), outer=None):
        name, bases, kwargs = self.field(n, "name"), [], []
        for c in (self.kids(self.field(n, "superclasses")) if self.field(n, "superclasses") else []):
            if c.type == "keyword_argument":
                kwargs.append((self.text(self.field(c, "name")), self.expr(self.field(c, "value"))))
            else:
                bases.append(self.expr(c))
        body = self.block(self.field(n, "body"))
        doc = ""
        if body and isinstance(body[0], ir.ExprStmt) and isinstance(body[0].x, ir.Const) and body[0].x.type == "str":
            doc = dedent_doc(body[0].x.value)
            body = body[1:]
        for b in body:
            if isinstance(b, ir.Function):
                b.role = b.role or ("constructor" if b.name == "__init__" else "method")
            elif isinstance(b, ir.Assign):
                b.decl = "field"
        return ir.Class(self.span(n), self.text(name), bases, body, name_span=self.span(name),
                        decorators=list(decorators), doc=doc or self.doc_above(outer or n), kwargs=kwargs)

    def s_decorated_definition(self, n):
        decs = [self.expr(self.kids(c)[0]) for c in self.kids(n) if c.type == "decorator" and self.kids(c)]
        d = self.field(n, "definition")
        r = (self.s_function_definition if d.type == "function_definition" else self.s_class_definition)(d, decs, n)
        r.span = self.span(n)
        return r

    def s_import_statement(self, n):
        out = []
        for c in self.fields(n, "name"):
            if c.type == "aliased_import":
                mod = self.text(self.field(c, "name"))
                out.append(ir.Import(self.span(n), mod, [], whole=self.text(self.field(c, "alias"))))
            else:
                out.append(ir.Import(self.span(n), self.text(c), [], whole=self.text(c).split(".")[0]))
        return out

    def s_import_from_statement(self, n):
        m = self.field(n, "module_name")
        level, mod = 0, ""
        if m is not None and m.type == "relative_import":
            for c in self.kids(m):
                if c.type == "import_prefix":
                    level = self.text(c).count(".")
                else:
                    mod = self.text(c)
        else:
            mod = self.text(m)
        names = []
        for c in self.fields(n, "name"):
            if c.type == "aliased_import":
                a = self.field(c, "alias")
                names.append((self.text(self.field(c, "name")), self.text(a), self.span(a)))
            else:
                names.append((self.text(c), self.text(c), self.span(c)))
        if any(c.type == "wildcard_import" for c in self.kids(n)):
            names.append(("*", "*", self.span(n)))
        return ir.Import(self.span(n), mod, names, level=level)

    def s_future_import_statement(self, n):
        return []

    def s_raise_statement(self, n):
        k = self.kids(n)
        return ir.Raise(self.span(n), self.expr(k[0]) if k else None)

    def s_assert_statement(self, n):
        k = self.kids(n)
        return ir.Assert(self.span(n), self.expr(k[0]), self.expr(k[1]) if len(k) > 1 else None)

    def s_pass_statement(self, n):
        return ir.Jump(self.span(n), "pass")

    def s_break_statement(self, n):
        return ir.Jump(self.span(n), "break")

    def s_continue_statement(self, n):
        return ir.Jump(self.span(n), "continue")

    def s_delete_statement(self, n):
        return ir.ExprStmt(self.span(n), ir.Unary(self.span(n), "delete", self.expr(self.kids(n)[0])))

    def s_global_statement(self, n):
        return ir.Scope(self.span(n), "global", [self.text(c) for c in self.kids(n)])

    def s_nonlocal_statement(self, n):
        return ir.Scope(self.span(n), "nonlocal", [self.text(c) for c in self.kids(n)])

    def s_match_statement(self, n):
        cases = []
        for c in self.kids(self.field(n, "body")):
            if c.type != "case_clause":
                continue
            pats = [p for p in self.kids(c) if p.type == "case_pattern"]
            guard = self.field(c, "guard")
            g = self.expr(self.kids(guard)[0]) if guard is not None and self.kids(guard) else None
            default = len(pats) == 1 and self.text(pats[0]) == "_" and g is None
            tests = [] if default else [ir.Raw(self.span(p), self.text(p), self._pattern_parts(p)) for p in pats]
            cases.append(ir.Case(self.span(c), tests, self.block(self.field(c, "consequence")), g))
        return ir.Switch(self.span(n), self.expr(self.field(n, "subject")), cases, falls=False)

    def _pattern_parts(self, p):
        return [self.name_node(x) for x in self.kids(p) if x.type == "dotted_name" and "." not in self.text(x)]

    def s_type_alias_statement(self, n):
        return []

    def s_print_statement(self, n):      # python 2
        args = [self.expr(c) for c in self.kids(n)]
        return ir.ExprStmt(self.span(n), ir.Call(self.span(n), ir.Name(self.span(n), "print"), args, []))

    # ------------------------------------------------------------ expressions

    def x_identifier(self, n):
        return self.name_node(n)

    def x_dotted_name(self, n):
        k = self.kids(n)
        e = self.name_node(k[0])
        for c in k[1:]:
            e = ir.Attr(self.span(n), e, self.text(c), name_span=self.span(c))
        return e

    def x_type(self, n):
        return self.expr(self.kids(n)[0]) if self.kids(n) else self.raw(n)

    def x_integer(self, n):
        t = self.text(n).replace("_", "")
        try:
            return ir.Const(self.span(n), int(t, 0), "int")
        except ValueError:
            return ir.Raw(self.span(n), self.text(n))

    def x_float(self, n):
        try:
            return ir.Const(self.span(n), float(self.text(n).replace("_", "")), "float")
        except ValueError:
            return ir.Raw(self.span(n), self.text(n))

    def x_true(self, n):
        return ir.Const(self.span(n), True, "bool")

    def x_false(self, n):
        return ir.Const(self.span(n), False, "bool")

    def x_none(self, n):
        return ir.Const(self.span(n), None, "null")

    def x_ellipsis(self, n):
        return ir.Const(self.span(n), "...", "ellipsis")

    def x_string(self, n):
        start = self.text(n.children[0]).lower() if n.children else ""
        raw = "r" in start.rstrip("\"'")
        parts, dynamic = [], False
        for c in n.children[1:-1]:
            if c.type == "interpolation":
                dynamic = True
                e = self.field(c, "expression")
                parts.append(self.expr(e) if e is not None else "")
                fmt = self.field(c, "format_specifier")
                if fmt is not None:
                    parts[-1] = ir.Cast(self.span(c), parts[-1], "format" + self.text(fmt))
            else:
                t = self.text(c)
                parts.append(t if raw else unescape(t))
        if dynamic:
            return ir.Template(self.span(n), merge_text(parts))
        return ir.Const(self.span(n), "".join(p for p in parts), "str")

    def x_concatenated_string(self, n):
        parts = [self.expr(c) for c in self.kids(n)]
        if all(isinstance(p, ir.Const) for p in parts):
            return ir.Const(self.span(n), "".join(str(p.value) for p in parts), "str")
        flat = []
        for p in parts:
            flat.extend(p.parts if isinstance(p, ir.Template) else [str(p.value)] if isinstance(p, ir.Const) else [p])
        return ir.Template(self.span(n), merge_text(flat))

    def x_attribute(self, n):
        a = self.field(n, "attribute")
        return ir.Attr(self.span(n), self.expr(self.field(n, "object")), self.text(a), name_span=self.span(a))

    def x_subscript(self, n):
        subs = [self.expr(c) for c in self.fields(n, "subscript")]
        idx = subs[0] if len(subs) == 1 else ir.TupleLit(self.span(n), subs)
        return ir.Index(self.span(n), self.expr(self.field(n, "value")), idx)

    def x_slice(self, n):
        parts, i = [None, None, None], 0
        for c in n.children:
            if c.type == ":":
                i += 1
            elif c.is_named and i < 3:
                parts[i] = self.expr(c)
        return ir.Slice(self.span(n), *parts)

    def x_call(self, n):
        args, kwargs = [], []
        a = self.field(n, "arguments")
        if a is not None and a.type == "generator_expression":
            args.append(self.expr(a))
        else:
            for c in (self.kids(a) if a is not None else []):
                if c.type == "keyword_argument":
                    kwargs.append((self.text(self.field(c, "name")), self.expr(self.field(c, "value"))))
                elif c.type == "dictionary_splat":
                    kwargs.append((None, self.expr(self.kids(c)[0])))
                else:
                    args.append(self.expr(c))
        return ir.Call(self.span(n), self.expr(self.field(n, "function")), args, kwargs)

    def x_list_splat(self, n):
        return ir.Spread(self.span(n), self.expr(self.kids(n)[0]))

    x_list_splat_pattern = x_list_splat

    def x_dictionary_splat(self, n):
        return ir.Spread(self.span(n), self.expr(self.kids(n)[0]))

    def x_binary_operator(self, n):
        return ir.Binary(self.span(n), self.text(self.field(n, "operator")), self.expr(self.field(n, "left")),
                         self.expr(self.field(n, "right")))

    x_boolean_operator = x_binary_operator

    def x_comparison_operator(self, n):
        operands, ops = [], []
        for c in n.children:
            if c.is_named and c.type not in ("not in", "is not"):
                operands.append(self.expr(c))
            else:
                ops.append(" ".join(self.text(c).split()))
        sp = self.span(n)
        e = ir.Binary(sp, ops[0], operands[0], operands[1]) if len(operands) > 1 else operands[0]
        for i in range(1, min(len(ops), len(operands) - 1)):        # a < b < c
            e = ir.Binary(sp, "and", e, ir.Binary(sp, ops[i], operands[i], operands[i + 1]))
        return e

    def x_unary_operator(self, n):
        return ir.Unary(self.span(n), self.text(self.field(n, "operator")), self.expr(self.field(n, "argument")))

    def x_not_operator(self, n):
        return ir.Unary(self.span(n), "not", self.expr(self.field(n, "argument")))

    def x_conditional_expression(self, n):
        a, test, b = (self.kids(n) + [None, None, None])[:3]
        return ir.Ternary(self.span(n), self.expr(test), self.expr(a), self.expr(b))

    def x_lambda(self, n):
        body = self.field(n, "body")
        fn = ir.Function(self.span(n), "lambda", self.params(self.field(n, "parameters")),
                         [ir.Return(self.span(body), self.expr(body))], name_span=self.span(n), is_expr=True)
        return ir.Lambda(self.span(n), fn)

    def x_list(self, n):
        return ir.ListLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    x_list_pattern = x_list

    def x_tuple(self, n):
        return ir.TupleLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    x_expression_list = x_tuple
    x_pattern_list = x_tuple
    x_tuple_pattern = x_tuple

    def x_set(self, n):
        return ir.SetLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    def x_dictionary(self, n):
        items = []
        for c in self.kids(n):
            if c.type == "pair":
                items.append((self.expr(self.field(c, "key")), self.expr(self.field(c, "value"))))
            elif c.type == "dictionary_splat":
                items.append((None, self.expr(self.kids(c)[0])))
        return ir.DictLit(self.span(n), items)

    def _comp(self, n, kind):
        gens, body = [], self.field(n, "body")
        for c in self.kids(n):
            if c.type == "for_in_clause":
                right = [x for x in c.children_by_field_name("right") if x.is_named]
                it = self.expr(right[0]) if len(right) == 1 else ir.TupleLit(self.span(c), [self.expr(x) for x in right])
                gens.append((self.target(self.field(c, "left")), it, []))
            elif c.type == "if_clause" and gens:
                gens[-1][2].append(self.expr(self.kids(c)[0]))
        if kind == "dict" and body is not None and body.type == "pair":
            return ir.Comp(self.span(n), kind, self.expr(self.field(body, "value")), self.expr(self.field(body, "key")), gens)
        return ir.Comp(self.span(n), kind, self.expr(body), None, gens)

    def x_list_comprehension(self, n):
        return self._comp(n, "list")

    def x_set_comprehension(self, n):
        return self._comp(n, "set")

    def x_dictionary_comprehension(self, n):
        return self._comp(n, "dict")

    def x_generator_expression(self, n):
        return self._comp(n, "gen")

    def x_await(self, n):
        return ir.Await(self.span(n), self.expr(self.kids(n)[0]))

    def x_yield(self, n):
        k = self.kids(n)
        return ir.Yield(self.span(n), self.expr(k[0]) if k else None, delegate=self.has_token(n, "from"))

    def x_named_expression(self, n):
        return ir.AssignExpr(self.span(n), self.expr(self.field(n, "name")), "=", self.expr(self.field(n, "value")))

    def x_as_pattern(self, n):
        return self.expr(self.kids(n)[0])


def merge_text(parts):
    out = []
    for p in parts:
        if isinstance(p, str) and out and isinstance(out[-1], str):
            out[-1] += p
        elif p != "":
            out.append(p)
    return out


def dedent_doc(s: str) -> str:
    lines = s.strip("\n").splitlines()
    if not lines:
        return ""
    rest = [ln for ln in lines[1:] if ln.strip()]
    pad = min((len(ln) - len(ln.lstrip()) for ln in rest), default=0)
    return "\n".join([lines[0].strip()] + [ln[pad:] for ln in lines[1:]]).strip()
