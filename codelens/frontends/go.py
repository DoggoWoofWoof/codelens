"""Go -> IR.

Three things need care. A method is written outside its type, so it carries the type's name (`owner`) and the
linker puts the two together. `range` means something different for a slice, a map, a number and a channel, so
this file keeps track of the types it can see. And a `switch` without a value is really a chain of ifs.
"""
from __future__ import annotations

import re

import tree_sitter_go as grammar
from tree_sitter import Language

from .. import ir
from .base import CFamily, unescape

NUMERIC = {"int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "uintptr", "byte", "rune",
           "float32", "float64", "complex64", "complex128"}
BASIC = NUMERIC | {"string", "bool", "error", "any"}
# what a few everyday calls give back, so that a loop over the result is read correctly
GIVES = {"strings.Split": "[]string", "strings.Fields": "[]string", "strings.SplitN": "[]string", "os.Args": "[]string", "len": "int", "cap": "int",
         "flag.Args": "[]string", "sort.StringSlice": "[]string", "filepath.Glob": "[]string", "os.ReadDir": "[]os.DirEntry", "strconv.Atoi": "int",
         "os.ReadFile": "[]byte", "io.ReadAll": "[]byte", "json.Marshal": "[]byte", "time.Tick": "chan time.Time", "time.After": "chan time.Time",
         "os.Environ": "[]string", "url.Query": "map[string][]string"}
COUNTERS = re.compile(r"^(i|j|k?idx|ii|n|index|pos|row|col|line)$|(Idx|Index)$")
TYPES = {"slice_type", "array_type", "implicit_length_array_type", "map_type", "channel_type", "function_type", "interface_type", "struct_type",
         "pointer_type", "generic_type", "qualified_type", "type_identifier", "parenthesized_type", "negated_type"}


class GoFrontend(CFamily):
    lang = "go"
    grammar = Language(grammar.language())
    op_map = {"&&": "and", "||": "or"}
    null_words = {"nil"}

    def __init__(self, src, path):
        super().__init__(src, path)
        self.scopes, self.iota = [{}], 0
        self.named, self.members, self.gives = {}, {}, dict(GIVES)       # type -> what it is, field -> its type, function -> what it returns
        for c in self.kids(self.tree.root_node):
            if c.type == "type_declaration":
                for t in self.kids(c):
                    body = self.field(t, "type")
                    if body is None:
                        continue
                    self.named[self.text(self.field(t, "name"))] = self.text(body) if body.type != "struct_type" else "struct"
                    if body.type == "struct_type":
                        for f in self.kids(self.kids(body)[0]) if self.kids(body) else []:
                            for nm in self.fields(f, "name"):
                                self.members[self.text(nm)] = self.text(self.field(f, "type"))
            elif c.type in ("function_declaration", "method_declaration"):
                self.gives.setdefault(self.text(self.field(c, "name")), self.result(c)[0])

    # ------------------------------------------------------------------ types

    def result(self, n) -> tuple:
        """(the first type a function returns, all of them as text, the results that have a name)"""
        r = self.field(n, "result")
        if r is None:
            return "", "", []
        if r.type != "parameter_list":
            return self.text(r), self.text(r), []
        types, names = [], []
        for p in self.kids(r):
            t, ns = self.text(self.field(p, "type")), self.fields(p, "name")
            types += [t] * max(1, len(ns))
            names += [(x, t) for x in ns]
        return (types[0] if types else ""), types[0] if len(types) == 1 else f"({', '.join(types)})", names

    def typeof(self, n) -> str:
        """The type of an expression as text, when it can be seen from this file. "" = don't know."""
        if n is None:
            return ""
        k = n.type
        if k in ("parenthesized_expression", "literal_element", "expression_list"):
            return self.typeof(self.kids(n)[0]) if len(self.kids(n)) == 1 else ""
        if k == "identifier":
            t = self.text(n)
            return next((s[t] for s in reversed(self.scopes) if t in s), "")
        if k == "composite_literal":
            return self.text(self.field(n, "type"))
        if k in ("interpreted_string_literal", "raw_string_literal"):
            return "string"
        if k in ("int_literal", "float_literal"):
            return "int" if k == "int_literal" else "float64"
        if k == "selector_expression":
            return self.gives.get(self.text(n)) or self.members.get(self.text(self.field(n, "field")), "")
        if k == "call_expression":
            fn = self.field(n, "function")
            if self.text(fn) in ("make", "new", "append") and self.field(n, "arguments").named_child_count:
                a = self.kids(self.field(n, "arguments"))[0]
                return self.typeof(a) if self.text(fn) == "append" else self.text(a)
            if fn.type == "selector_expression" and self.text(fn) not in self.gives:
                return self.gives.get(self.text(self.field(fn, "field")), "")
            return self.gives.get(self.text(fn)) or (self.text(fn) if self.text(fn) in BASIC else "")
        if k == "unary_expression":
            t, op = self.typeof(self.field(n, "operand")), self.text(self.field(n, "operator"))
            return "*" + t if op == "&" and t else re.sub(r"^(<-)?chan(<-)?\s*", "", self.deep(t)) if op == "<-" else t.lstrip("*") if op == "*" else t
        if k == "index_expression":
            return self.item(self.typeof(self.field(n, "operand")))
        if k == "slice_expression":
            return self.typeof(self.field(n, "operand"))
        if k == "binary_expression":
            return self.typeof(self.field(n, "left")) or self.typeof(self.field(n, "right"))
        if k in ("type_conversion_expression", "type_assertion_expression"):
            return self.text(self.field(n, "type"))
        return ""

    def deep(self, t: str) -> str:
        """Through pointers and names for types: *Set -> map[string]bool."""
        for _ in range(4):
            t = t.lstrip("*").strip()
            if t not in self.named:
                break
            t = self.named[t]
        return t

    def item(self, t: str) -> str:
        t = self.deep(t)
        if t.startswith("map["):
            d = 0
            for i, c in enumerate(t):
                d += (c == "[") - (c == "]")
                if c == "]" and not d:
                    return t[i + 1:]
        return re.sub(r"^\[[^\]]*\]", "", t) if t.startswith("[") else ""

    def sort_of(self, t: str) -> str:
        t = self.deep(t)
        return "map" if t.startswith("map[") else "list" if t.startswith("[") or t == "string" else "chan" if re.match(r"(<-)?chan\b", t) \
            else "int" if t in NUMERIC else "func" if t.startswith("func") else ""

    def learn(self, names, values):
        if len(names) == len(values):
            for a, b in zip(names, values):
                if a.type == "identifier":
                    self.scopes[-1][self.text(a)] = self.typeof(b)
        elif names and values and names[0].type == "identifier":
            self.scopes[-1][self.text(names[0])] = self.typeof(values[0])

    def type_expr(self, n):
        """A type where the IR wants an expression: the class in `Foo{...}` or `x.(*Foo)`."""
        while n.type in ("pointer_type", "parenthesized_type") and self.kids(n):
            n = self.kids(n)[0]
        if n.type == "generic_type":
            return self.type_expr(self.field(n, "type"))
        if n.type in ("type_identifier", "identifier"):
            return ir.Name(self.span(n), self.text(n))
        if n.type == "qualified_type":
            p, f = self.field(n, "package"), self.field(n, "name")
            return ir.Attr(self.span(n), ir.Name(self.span(p), self.text(p)), self.text(f), name_span=self.span(f))
        return ir.Const(self.span(n), self.text(n), "type")

    # ----------------------------------------------------------- declarations

    def s_package_clause(self, n):
        self.file.package, self.file.doc = self.text(self.kids(n)[0]), self.doc_above(n)
        return []

    def s_import_declaration(self, n):
        out = []
        for s in self.kids(n):
            for c in self.kids(s) if s.type == "import_spec_list" else [s]:
                path, name, sp = self.text(self.field(c, "path"))[1:-1], self.field(c, "name"), self.span(c)
                alias = self.text(name) if name is not None else ""
                if alias == ".":
                    out.append(ir.Import(sp, path, [("*", "*", sp)]))
                else:
                    out.append(ir.Import(sp, path, [], whole="" if alias == "_" else alias or package_called(path)))
        return out

    def s_type_declaration(self, n):
        specs = self.kids(n)
        out = []
        for t in specs:
            name, body = self.field(t, "name"), self.field(t, "type")
            sp = self.span(n) if len(specs) == 1 else self.span(t)
            doc, bases, members, kind = self.doc_above(t) or (self.doc_above(n) if len(specs) == 1 else ""), [], [], "type"
            if body is None:
                continue
            if body.type == "struct_type":
                kind = "struct"
                for f in (self.kids(self.kids(body)[0]) if self.kids(body) else []):
                    typ, names = self.field(f, "type"), self.fields(f, "name")
                    if names:
                        members.append(ir.Assign(self.span(f), [self.name_node(x) for x in names], None, decl="field", type=self.text(typ)))
                    elif typ is not None:                                  # embedded: its fields and methods are ours too
                        b = self.type_expr(typ)
                        bases.append(b)
                        members.append(ir.Assign(self.span(f), [ir.Name(b.span, b.name if isinstance(b, ir.Attr) else self.text(typ).lstrip("*"))],
                                                 None, decl="field", type=self.text(typ)))
            elif body.type == "interface_type":
                kind = "interface"
                for m in self.kids(body):
                    if m.type in ("method_elem", "method_spec"):
                        nm = self.field(m, "name")
                        self.scopes.append({})
                        members.append(ir.Function(self.span(m), self.text(nm), self.params(self.field(m, "parameters")), [], name_span=self.span(nm),
                                                   returns=self.result(m)[1], doc=self.doc_above(m), role="method"))
                        self.scopes.pop()
                    elif m.type in ("type_elem", "constraint_elem") and len(self.kids(m)) == 1 and self.kids(m)[0].type in ("type_identifier", "qualified_type"):
                        bases.append(self.type_expr(self.kids(m)[0]))
            else:
                b = self.type_expr(body)
                bases.append(b if not isinstance(b, ir.Const) else ir.Name(b.span, b.value))
            out.append(ir.Class(sp, self.text(name), bases, members, name_span=self.span(name), kind=kind, doc=doc))
        return out

    def s_const_declaration(self, n):
        out, last, i = [], (None, ""), 0
        specs = [s for s in self.kids(n) if s.type == "const_spec"]
        for s in specs:
            names, value, typ = self.fields(s, "name"), self.field(s, "value"), self.field(s, "type")
            own = value is not None
            last = (value, self.text(typ)) if own else last
            self.iota, i = i, i + 1
            vals = [fold(self.expr(v)) for v in self.kids(last[0])] if last[0] is not None else []
            for k, nm in enumerate(names):
                v = vals[k] if k < len(vals) else None
                if v is not None and not own and isinstance(v, ir.Const):
                    v.span = self.span(s)
                self.scopes[-1][self.text(nm)] = last[1] or (self.typeof(self.kids(last[0])[k]) if k < len(vals) else "")
                if self.text(nm) != "_":
                    out.append(ir.Assign(self.span(s) if len(names) == 1 else self.span(nm), [self.name_node(nm)], v, decl="const", type=last[1]))
        return out

    def s_var_declaration(self, n):
        out = []
        for s in self.kids(n):
            for c in self.kids(s) if s.type == "var_spec_list" else [s]:
                names, value, typ = self.fields(c, "name"), self.field(c, "value"), self.text(self.field(c, "type"))
                vals = self.kids(value) if value is not None else []
                one = len(names) == 1
                if typ:
                    self.scopes[-1].update({self.text(x): typ for x in names})
                else:
                    self.learn(names, vals)
                if len(vals) == len(names) or not vals:
                    for k, nm in enumerate(names):
                        out.append(ir.Assign(self.span(n) if one and s.type != "var_spec_list" and len(self.kids(n)) == 1 else self.span(c) if one else self.span(nm),
                                             [self.name_node(nm)], self.expr(vals[k]) if vals else None, decl="let", type=typ))
                else:
                    out.append(ir.Assign(self.span(c), [ir.TupleLit(self.span(names[0]), [self.name_node(x) for x in names])], self.many(value), decl="let", type=typ))
        return out

    def params(self, n):
        out = []
        for c in (self.kids(n) if n is not None else []):
            typ, many = self.text(self.field(c, "type")), c.type == "variadic_parameter_declaration"
            for nm in self.fields(c, "name"):
                self.scopes[-1][self.text(nm)] = "[]" + typ if many else typ
                out.append(ir.Param(self.span(c) if len(self.fields(c, "name")) == 1 else self.span(nm), self.name_node(nm), None, typ, "star" if many else ""))
            if not self.fields(c, "name") and typ:
                out.append(ir.Param(self.span(c), ir.Name(self.span(c), "_"), None, typ, "star" if many else ""))
        return out

    def function(self, n, name, **kw):
        self.scopes.append({})
        got = self.params(self.field(n, "receiver"))
        for p in got:
            p.kind = "self"
        params = got + self.params(self.field(n, "parameters"))
        _, returns, named = self.result(n)
        first = []
        for x, t in named:                        # (n int, err error): variables that are there from the beginning, and what a bare `return` gives back
            self.scopes[-1][self.text(x)] = t
            if self.text(x) != "_":
                first.append(ir.Assign(self.span(x), [self.name_node(x)], None, decl="result", type=t))
        outer, self.results = getattr(self, "results", ([], False)), ([self.name_node(x) for x, _ in named], bool((returns or "").strip(")").split(" ")[-1].split(",")[-1] == "error"))
        body = first + self.block(self.field(n, "body"))
        self.results = outer
        self.scopes.pop()
        return ir.Function(self.span(n), name, params, body, returns=returns, **kw)

    def s_function_declaration(self, n):
        name = self.field(n, "name")
        f = self.function(n, self.text(name), name_span=self.span(name), doc=self.doc_above(n))
        recv = self.field(n, "receiver")
        if recv is not None:
            t = next((self.field(p, "type") for p in self.kids(recv)), None)
            b = self.type_expr(t) if t is not None else None
            f.owner, f.role = b.id if isinstance(b, ir.Name) else "", "method"
        return f

    s_method_declaration = s_function_declaration

    # ------------------------------------------------------------- statements

    def s_statement_list(self, n):
        return self.block(n)

    def s_block(self, n):
        self.scopes.append({})
        out = self.block(n)
        self.scopes.pop()
        return out

    def stmts(self, n):
        out = super().stmts(n)
        if n is not None and n.type == "block" and n.parent is not None and n.parent.type in ("statement_list", "block"):
            return [ir.Block(self.span(n), out)]                          # a bare { ... } has its own variables
        return out

    def many(self, n):
        k = self.kids(n) if n.type == "expression_list" else [n]
        return self.expr(k[0]) if len(k) == 1 else ir.TupleLit(self.span(n), [self.expr(c) for c in k])

    def s_short_var_declaration(self, n):
        left, right = self.field(n, "left"), self.field(n, "right")
        if len(self.kids(left)) == 1 and self.kids(right)[0].type == "func_literal":        # double := func(x int) int {...}
            nm = self.kids(left)[0]
            f = self.expr(self.kids(right)[0]).fn
            f.name, f.name_span, f.span, f.is_arrow = self.text(nm), self.span(nm), self.span(n), False
            return f
        value = self.many(right)
        self.learn(self.kids(left), self.kids(right))
        return ir.Assign(self.span(n), [self.many(left)], value, decl="let")

    def s_assignment_statement(self, n):
        op = self.text(self.field(n, "operator"))
        t, v = self.many(self.field(n, "left")), self.many(self.field(n, "right"))
        if op == "&^=":
            op, v = "&=", ir.Unary(v.span, "~", v)
        return ir.Assign(self.span(n), [t], v, op=op)

    def s_expression_statement(self, n):
        x = self.expr(self.kids(n)[0])
        ends = isinstance(x, ir.Call) and re.fullmatch(r"panic|os\.Exit|log\.(Fatal|Panic)(f|ln)?|[tb]\.(Fatalf?|FailNow|Skipf?|SkipNow)", ir.dotted(x.fn))
        return ir.Raise(self.span(n), x) if ends else ir.ExprStmt(self.span(n), x)

    def s_inc_statement(self, n):
        return ir.Assign(self.span(n), [self.expr(self.kids(n)[0])], ir.Const(self.span(n), 1, "int"), op="+=" if n.type == "inc_statement" else "-=")

    s_dec_statement = s_inc_statement

    def s_send_statement(self, n):
        return ir.ExprStmt(self.span(n), ir.Binary(self.span(n), "<-", self.expr(self.field(n, "channel")), self.expr(self.field(n, "value"))))

    def s_receive_statement(self, n):
        left, v = self.field(n, "left"), self.expr(self.field(n, "right"))
        return ir.Assign(self.span(n), [self.many(left)], v, decl="let" if self.has_token(n, ":=") else "") if left is not None else ir.ExprStmt(self.span(n), v)

    def s_defer_statement(self, n):
        return ir.Later(self.span(n), "defer" if n.type == "defer_statement" else "go", self.expr(self.kids(n)[0]))

    s_go_statement = s_defer_statement

    def s_return_statement(self, n):
        k = self.kids(n)
        if k:
            x = self.many(k[0])
            last = x.items[-1] if isinstance(x, ir.TupleLit) and x.items else x
            if self.results[1] and isinstance(last, ir.Const) and last.value is None:
                last.type = "noerror"                          # `return n, nil`: it went well
            return ir.Return(self.span(n), x)
        r = [ir.Name(self.span(n), x.id) for x in self.results[0] if x.id != "_"]
        return ir.Return(self.span(n), None if not r else r[0] if len(r) == 1 else ir.TupleLit(self.span(n), r))

    def s_goto_statement(self, n):
        return ir.Jump(self.span(n), "goto", self.text(self.kids(n)[0]) if self.kids(n) else "")

    def s_fallthrough_statement(self, n):
        return ir.Jump(self.span(n), "fallthrough")

    def s_labeled_statement(self, n):
        label = self.text(self.field(n, "label"))
        out = [s for c in self.kids(n)[1:] for s in self.stmts(c)]
        for s in out:
            if isinstance(s, (ir.Loop, ir.Switch)):
                s.label = label
        return out

    def first(self, n, name="initializer"):
        """`if v, ok := m[k]; ok {`: the part before the semicolon."""
        x = self.field(n, name)
        return self.stmts(x) if x is not None else []

    def scoped(self, n, first, then):
        return ir.Block(self.span(n), [*first, then]) if first else then

    def s_if_statement(self, n):
        self.scopes.append({})
        first = self.first(n)
        alt = self.field(n, "alternative")
        r = ir.If(self.span(n), self.expr(self.field(n, "condition")), self.body_of(self.field(n, "consequence")), self.body_of(alt) if alt is not None else [])
        self.scopes.pop()
        return self.scoped(n, first, r)

    def s_for_statement(self, n):
        self.scopes.append({})
        head = next((c for c in self.kids(n) if c != self.field(n, "body")), None)
        sp = self.span(n)
        if head is not None and head.type == "range_clause":
            loop = self._range(n, head)
        elif head is not None and head.type == "for_clause":
            init, upd = self.first(head), self.field(head, "update")
            cond = self.field(head, "condition")
            loop = ir.Loop(sp, "count", None, None, self.opt(cond), init, self.stmts(upd) if upd is not None else [], self.body_of(self.field(n, "body")), [])
        else:
            test = self.expr(head) if head is not None else ir.Const((sp[0], sp[1], sp[0], sp[1] + 3), True, "bool")
            loop = ir.Loop(sp, "while", None, None, test, [], [], self.body_of(self.field(n, "body")), [])
        self.scopes.pop()
        return loop

    def _range(self, n, head):
        left, right = self.field(head, "left"), self.field(head, "right")
        names = self.kids(left) if left is not None else []
        it, t = self.expr(right), self.typeof(right)
        sort, first = self.sort_of(t), self.text(names[0]) if names else "_"
        if len(names) == 2 and self.text(names[1]) == "_":
            names = names[:1]
        if not sort and names:
            sort = "list" if first == "_" or COUNTERS.search(first) else "map"
        if sort in ("chan", "int", "func"):
            over = {"chan": "channel", "int": "times", "func": ""}[sort]
        elif len(names) == 2:
            over = ("values" if sort == "map" else "") if first == "_" else "pairs" if sort == "map" else "numbered"
        else:
            over = "keys" if sort == "map" else "places"
        if has_decl := self.has_token(head, ":="):
            vals = [None, self.item(t)] if sort != "int" else ["int"]
            for x, v in zip(names, vals):
                self.scopes[-1][self.text(x)] = v or ("int" if sort == "list" else "")
        shown = names[1:] if len(names) == 2 and first == "_" else names
        target = None if not shown or (len(shown) == 1 and self.text(shown[0]) == "_") else \
            self.expr(shown[0]) if len(shown) == 1 else ir.TupleLit(self.span(left), [self.expr(x) for x in shown])
        if target is None:
            target = ir.Name((*self.span(head)[:2], *self.span(head)[:2]), "_")
            over = over if over == "times" or sort in ("chan", "func") else "places"
        return ir.Loop(self.span(n), "each", target, it, None, [], [], self.body_of(self.field(n, "body")), [], over=over, fresh=has_decl)

    # ---------------------------------------------------------------- switches

    def s_expression_switch_statement(self, n):
        self.scopes.append({})
        first, value, cases = self.first(n), self.field(n, "value"), []
        for c in self.kids(n):
            if c.type in ("expression_case", "default_case"):
                tests = self.field(c, "value")
                cases.append(ir.Case(self.span(c), [self.expr(t) for t in self.kids(tests)] if tests is not None else [],
                                     [s for x in self.kids(c) if x != tests for s in self.stmts(x)]))
        self.scopes.pop()
        if value is None:
            return self.scoped(n, first, self.chain(n, cases))
        return self.scoped(n, first, ir.Switch(self.span(n), self.expr(value), [leave(c) for c in cases]))

    def s_type_switch_statement(self, n):
        """switch v := x.(type) { case *Foo: ... }  ->  if x is a Foo: v = x; ..."""
        self.scopes.append({})
        first, alias, value, cases = self.first(n), self.field(n, "alias"), self.field(n, "value"), []
        for c in self.kids(n):
            if c.type not in ("type_case", "default_case"):
                continue
            types = self.fields(c, "type")
            tests = [ir.Binary(self.span(t), "is", self.expr(value), ir.Const(self.span(t), None, "null")) if self.text(t) == "nil"
                     else ir.Binary(self.span(t), "instanceof", self.expr(value), self.type_expr(t)) for t in types]
            body = []
            if alias is not None:
                nm = self.kids(alias)[0]
                t = self.text(types[0]) if len(types) == 1 and self.text(types[0]) != "nil" else ""
                self.scopes.append({self.text(nm): t})
                body.append(ir.Assign(self.span(types[0]) if types else self.span(c), [self.name_node(nm)],
                                      ir.Cast(self.span(value), self.expr(value), t) if t else self.expr(value), decl="let", type=t))
            body += [s for x in self.kids(c) if x not in types for s in self.stmts(x)]
            if alias is not None:
                self.scopes.pop()
                if not any(isinstance(x, ir.Name) and x.id == self.text(nm) for s in body[1:] for x in ir.walk(s)):
                    body = body[1:]
            cases.append(ir.Case(self.span(c), tests, body))
        self.scopes.pop()
        return self.scoped(n, first, self.chain(n, cases))

    def chain(self, n, cases):
        """A switch on nothing: the first case that is true. Written as if / else if, unless something jumps inside it."""
        sp = self.span(n)
        if any(isinstance(x, ir.Jump) and x.kind in ("fallthrough", "break") and not x.label for c in cases for x in own(c.body)):
            return ir.Switch(sp, ir.Const((sp[0], sp[1], sp[0], sp[1] + 6), True, "bool"), [leave(c) for c in cases])
        rest = next((c.body for c in cases if not c.tests), [])
        for c in reversed([c for c in cases if c.tests]):
            test = c.tests[0]
            for t in c.tests[1:]:
                test = ir.Binary((*test.span[:2], *t.span[2:]), "or", test, t)
            rest = [ir.If((*c.span[:2], *sp[2:]), test, c.body, rest)]
        if rest and isinstance(rest[0], ir.If) and any(c.tests for c in cases):
            rest[0].span = sp
        return rest[0] if len(rest) == 1 else ir.Block(sp, rest)

    def s_select_statement(self, n):
        cases = []
        for c in self.kids(n):
            com = self.field(c, "communication") if c.type == "communication_case" else None
            tests = []
            self.scopes.append({})
            if com is not None and com.type == "receive_statement":
                left, right = self.field(com, "left"), self.field(com, "right")
                got = self.expr(right)
                if left is not None:
                    to = self.many(left)
                    self.learn(self.kids(left), [right])
                    tests = [ir.Match(self.span(com), to, got, ir.target_names(to) if self.has_token(com, ":=") else [])]
                else:
                    tests = [got]
            elif com is not None:
                tests = [s.x for s in self.stmts(com)]
            cases.append(leave(ir.Case(self.span(c), tests, [s for x in self.kids(c) if x != com for s in self.stmts(x)])))
            self.scopes.pop()
        return ir.Switch(self.span(n), None, cases)

    # ------------------------------------------------------------- expressions

    x_int_literal = CFamily.number
    x_float_literal = CFamily.number
    x_package_identifier = CFamily.x_identifier
    x_label_name = CFamily.x_identifier

    def x_iota(self, n):
        return ir.Const(self.span(n), self.iota, "int")

    def x_nil(self, n):
        return ir.Const(self.span(n), None, "null")

    def x_interpreted_string_literal(self, n):
        return ir.Const(self.span(n), unescape(self.text(n)[1:-1]), "str")

    def x_raw_string_literal(self, n):
        return ir.Const(self.span(n), self.text(n)[1:-1], "str")

    def x_rune_literal(self, n):
        return ir.Const(self.span(n), unescape(self.text(n)[1:-1]), "char")

    def x_binary_expression(self, n):
        e = super().x_binary_expression(n)
        if e.op == "&^":
            return ir.Binary(e.span, "&", e.left, ir.Unary(e.right.span, "~", e.right))
        if e.op == "/" and self.typeof(self.field(n, "left")) in NUMERIC - {"float32", "float64"} and "float" not in self.typeof(self.field(n, "right")):
            e.whole = True
        return e

    def x_unary_expression(self, n):
        op = self.text(self.field(n, "operator"))
        return ir.Unary(self.span(n), {"!": "not", "^": "~"}.get(op, op), self.expr(self.field(n, "operand")))

    def x_selector_expression(self, n):
        f = self.field(n, "field")
        return ir.Attr(self.span(n), self.expr(self.field(n, "operand")), self.text(f), name_span=self.span(f))

    def x_index_expression(self, n):
        return ir.Index(self.span(n), self.expr(self.field(n, "operand")), self.expr(self.field(n, "index")))

    def x_slice_expression(self, n):
        return ir.Index(self.span(n), self.expr(self.field(n, "operand")),
                        ir.Slice(self.span(n), self.opt(self.field(n, "start")), self.opt(self.field(n, "end")), None))

    def x_variadic_argument(self, n):
        return ir.Spread(self.span(n), self.expr(self.kids(n)[0]))

    def x_type_assertion_expression(self, n):
        return ir.Cast(self.span(n), self.expr(self.field(n, "operand")), self.text(self.field(n, "type")))

    def _args(self, n):
        return [self.expr(c) for c in self.kids(n)] if n is not None else []

    def x_type_conversion_expression(self, n):
        t, x = self.field(n, "type"), self.expr(self.field(n, "operand"))
        if t.type == "generic_type":                                      # Map[string](x) looks the same as a call of a generic function
            return ir.Call(self.span(n), self.type_expr(t), [x], [])
        return ir.Cast(self.span(n), x, self.text(t))

    def x_call_expression(self, n):
        fn, args, sp = self.field(n, "function"), self.field(n, "arguments"), self.span(n)
        while fn.type == "parenthesized_expression":
            fn = self.kids(fn)[0]
        name, k = self.text(fn), self.kids(args)
        if fn.type == "identifier" and k:
            if name == "make":
                return self._make(sp, self.name_node(fn), k)
            if name == "new" and k[0].type in ("type_identifier", "identifier", "qualified_type", "selector_expression"):
                t = self.type_expr(k[0]) if k[0].type != "selector_expression" else self.expr(k[0])
                return zero(sp, self.text(k[0])) if self.text(k[0]) in BASIC else ir.Unary(sp, "&", ir.Call(sp, t, [], [], is_new=True))
            if name in BASIC and len(k) == 1:
                return ir.Cast(sp, self.expr(k[0]), name)
        if fn.type == "unary_expression" and len(k) == 1 and self.has_token(fn, "*"):                             # (*time.Time)(n)
            t = self.text(self.field(fn, "operand")).lstrip("*")
            if t in BASIC or t in self.named or re.fullmatch(r"\w+\.[A-Z]\w*", t):
                return ir.Cast(sp, self.expr(k[0]), name)
        if fn.type in TYPES and len(k) == 1:
            return ir.Cast(sp, self.expr(k[0]), self.text(fn))
        return ir.Call(sp, self.expr(fn), self._args(args), [])

    def _make(self, sp, fn, k):
        t = self.deep(self.text(k[0]))
        if t.startswith("map["):
            return ir.DictLit(sp, [])
        if t.startswith("["):
            size = self.expr(k[1]) if len(k) > 1 else None
            if size is None or (isinstance(size, ir.Const) and size.value == 0):
                return ir.ListLit(sp, [])
            return ir.Binary(sp, "*", ir.ListLit(sp, [zero(sp, self.item(t))]), size)
        return ir.Call(sp, fn, [ir.Const(self.span(k[0]), self.text(k[0]), "type"), *(self.expr(x) for x in k[1:])], [])

    def x_func_literal(self, n):
        f = self.function(n, "->", name_span=(*self.span(n)[:2], self.span(n)[0], self.span(n)[1] + 4), is_arrow=True)
        return ir.Lambda(self.span(n), f)

    def x_composite_literal(self, n):
        return self.literal(self.span(n), self.field(n, "type"), self.field(n, "body"))

    def x_literal_element(self, n):
        return self.expr(self.kids(n)[0]) if self.kids(n) else ir.Const(self.span(n), None, "null")

    def literal(self, sp, t, body, text=""):
        """T{...}. Inside []T{{...}, {...}} the inner ones leave the type out, so it is handed down."""
        if t is not None and t.type == "generic_type":
            t = self.field(t, "type")
        text = text or self.text(t)
        shape = self.deep(text)
        sort, inner = self.sort_of(shape), self.item(shape)

        def value(x, want):
            x = self.kids(x)[0] if x.type == "literal_element" and self.kids(x) else x
            if x.type != "literal_value":
                return self.expr(x)
            return self.literal(self.span(x), None, x, want)
        pairs = [(self.kids(c)[0] if c.type == "keyed_element" else None, self.kids(c)[-1] if c.type == "keyed_element" else c) for c in self.kids(body)]
        named = re.fullmatch(r"(gin\.H|echo\.Map|fiber\.Map|bson\.M|url\.Values|http\.Header|logrus\.Fields|log\.Fields)", text)     # maps under another name
        if sort == "map" or named or pairs and any(k is not None and (self.kids(k)[0] if k.type == "literal_element" and self.kids(k) else k).type != "identifier" for k, _ in pairs) and sort != "list":
            key = shape[4:shape.find("]")] if sort == "map" else ""
            return ir.DictLit(sp, [(value(k, key) if k is not None else None, value(v, inner)) for k, v in pairs])
        if sort == "list":
            return ir.ListLit(sp, [value(v, inner) for _, v in pairs])
        fields = {self.text(k): v for k, v in pairs if k is not None}
        name = self.type_expr(t) if t is not None else self._called(sp, text)
        if isinstance(name, ir.Const):
            name = ir.Name(sp[:2] + (sp[0], sp[1] + 1), "struct")
        return ir.Call(sp, name, [value(v, "") for k, v in pairs if k is None], [(k, value(v, self.members.get(k, ""))) for k, v in fields.items()], is_new=True)

    def _called(self, sp, text):
        """A type known only by its text, as an expression."""
        at = (sp[0], sp[1], sp[0], sp[1] + 1)
        parts = re.sub(r"\[.*$", "", text.lstrip("*")).split(".")
        if not all(p.isidentifier() for p in parts):
            return ir.Name(at, "struct")
        e = ir.Name(at, parts[0])
        for p in parts[1:]:
            e = ir.Attr(at, e, p, name_span=at)
        return e


for _t in TYPES - {"type_identifier", "parenthesized_type"}:
    setattr(GoFrontend, "x_" + _t, GoFrontend.type_expr)


def package_called(path: str) -> str:
    """The name an import gets when the code gives none: the last part, without a version. gopkg.in/yaml.v3 -> yaml"""
    parts = path.split("/")
    last = parts[-2] if re.fullmatch(r"v\d+", parts[-1]) and len(parts) > 1 else parts[-1]
    last = re.sub(r"\.v\d+$", "", last)
    return re.sub(r"^go-|-go$|\.go$|^go\.", "", last).replace("-", "_").replace(".", "_")


def own(body):
    """Everything inside, except what sits in a loop, switch or function of its own (a `break` there means something else)."""
    for s in body:
        yield s
        if not isinstance(s, (ir.Loop, ir.Switch, ir.Function, ir.Class, ir.Lambda)):
            yield from own(list(ir.children(s)))


def leave(c: ir.Case) -> ir.Case:
    """Go leaves a switch after each case by itself. The IR is like C there, so say it."""
    last = c.body[-1] if c.body else None
    if isinstance(last, ir.Jump) and last.kind == "fallthrough":
        c.body.pop()
    elif not isinstance(last, (ir.Return, ir.Raise, ir.Jump)):
        c.body.append(ir.Jump((c.span[2], c.span[3], c.span[2], c.span[3]), "break"))
    return c


def zero(sp, t: str) -> ir.Node:
    t = t.strip()
    if t in NUMERIC:
        return ir.Const(sp, 0.0 if t.startswith("float") else 0, "float" if t.startswith("float") else "int")
    return ir.Const(sp, "", "str") if t == "string" else ir.Const(sp, False, "bool") if t == "bool" else ir.Const(sp, None, "null")


def fold(e):
    """1 << iota, iota + 1 and friends: a number the reader would work out anyway."""
    if isinstance(e, ir.Binary):
        a, b = fold(e.left), fold(e.right)
        if isinstance(a, ir.Const) and isinstance(b, ir.Const) and isinstance(a.value, int) and isinstance(b.value, int) and "iota" != a.type:
            v = {"+": lambda: a.value + b.value, "-": lambda: a.value - b.value, "*": lambda: a.value * b.value, "|": lambda: a.value | b.value,
                 "<<": lambda: a.value << b.value if 0 <= b.value < 200 else None}.get(e.op, lambda: None)()
            if v is not None:
                return ir.Const(e.span, v, "int")
    return e
