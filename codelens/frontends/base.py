"""Shared machinery for frontends: tree-sitter plumbing, spans, and dispatch by node type.

A frontend subclasses `Lowering` and writes one method per grammar node:

    def s_if_statement(self, n): ...   # s_ = statement, returns a Node or a list of Nodes
    def x_call(self, n): ...           # x_ = expression, returns a Node

Anything without a method becomes ir.Raw. Raw keeps the text *and* lowers whatever is inside, so
calls and variables buried in unusual syntax still reach the graph. `FileIR.raws` counts what
fell through, which tells you what to add next (`python -m codelens check <repo>` prints it).
"""
from __future__ import annotations

from tree_sitter import Language, Parser

from .. import ir

JS_OPS = {"===": "==", "!==": "!=", "&&": "and", "||": "or"}


class Lowering:
    lang = ""
    grammar: Language
    comment_types = {"comment"}
    # punctuation-only wrappers that simply mean "look at my one child"
    transparent = {"parenthesized_expression"}

    def __init__(self, src: bytes, path: str):
        self.src = src
        self.path = path
        self.file = ir.FileIR(path=path, lang=self.lang, body=[])
        self._lines = src.split(b"\n")
        self._ascii = [ln.isascii() for ln in self._lines]
        self.tree = Parser(self.grammar).parse(src)

    # ---------------------------------------------------------------- helpers

    def text(self, n) -> str:
        return self.src[n.start_byte:n.end_byte].decode("utf-8", "replace") if n is not None else ""

    def col(self, row: int, byte_col: int) -> int:
        if row >= len(self._ascii) or self._ascii[row]:
            return byte_col
        return len(self._lines[row][:byte_col].decode("utf-8", "replace"))

    def span(self, n) -> ir.Span:
        (r0, c0), (r1, c1) = n.start_point, n.end_point
        return (r0 + 1, self.col(r0, c0), r1 + 1, self.col(r1, c1))

    def kids(self, n) -> list:
        return [c for c in n.named_children if c.type not in self.comment_types]

    def field(self, n, name):
        return n.child_by_field_name(name)

    def fields(self, n, name) -> list:
        return [c for c in n.children_by_field_name(name) if c.is_named and c.type not in self.comment_types]

    def has_token(self, n, *tokens) -> bool:
        return any(not c.is_named and c.type in tokens for c in n.children)

    def name_node(self, n) -> ir.Name:
        return ir.Name(self.span(n), self.text(n))

    def doc_above(self, n) -> str:
        """The comment block sitting directly on top of a definition."""
        out, prev, line = [], n.prev_sibling, n.start_point[0]
        while prev is not None and prev.type in self.comment_types and line - prev.end_point[0] <= 1:
            out.append(self.text(prev))
            line, prev = prev.start_point[0], prev.prev_sibling
        return clean_comment("\n".join(reversed(out)))

    # --------------------------------------------------------------- dispatch

    def lower(self) -> ir.FileIR:
        root = self.tree.root_node
        self.file.body = self.block(root)
        if root.has_error:
            self.file.errors = self._count_errors(root)
        return self.file

    def _count_errors(self, root) -> int:
        n, stack = 0, [root]
        while stack:
            x = stack.pop()
            if x.type == "ERROR" or x.is_missing:
                n += 1
                continue
            if x.has_error:
                stack.extend(x.children)
        return n

    def block(self, n) -> list:
        """Statements inside a block-like node (or a single statement used as a body)."""
        if n is None:
            return []
        out = []
        for c in self.kids(n):
            out.extend(self.stmts(c))
        return out

    def stmts(self, n) -> list:
        if n is None or n.type in self.comment_types:
            return []
        m = getattr(self, "s_" + n.type, None)
        if m is not None:
            r = m(n)
            return r if isinstance(r, list) else ([] if r is None else [r])
        return [ir.ExprStmt(self.span(n), self.expr(n))]

    def expr(self, n) -> ir.Node:
        if n is None:
            return ir.Const(ir.NOSPAN, None, "null")
        while n.type in self.transparent:
            k = self.kids(n)
            if not k:
                break
            n = k[0]
        m = getattr(self, "x_" + n.type, None)
        if m is not None:
            return m(n)
        return self.raw(n)

    def opt(self, n):
        return None if n is None else self.expr(n)

    def raw(self, n) -> ir.Raw:
        t = n.type
        self.file.raws[t] = self.file.raws.get(t, 0) + 1
        parts = []
        for c in self.kids(n):
            if hasattr(self, "x_" + c.type):
                parts.append(self.expr(c))
            elif hasattr(self, "s_" + c.type):
                parts.extend(self.stmts(c))
            elif c.named_child_count:
                parts.append(self.raw(c))
        return ir.Raw(self.span(n), self.text(n), parts)


class CFamily(Lowering):
    """Statements and operators that JavaScript, TypeScript, Java and C spell the same way."""

    op_map = JS_OPS
    null_words = {"null", "undefined", "NULL", "nullptr"}

    def body_of(self, n) -> list:
        return self.stmts(n)

    # statements

    def s_expression_statement(self, n):
        k = self.kids(n)
        if not k:
            return []
        return self.expr_stmt(k[0], self.span(n))

    def expr_stmt(self, n, span):
        """`x = 1;` and `i++;` are statements, not values: give them the statement form."""
        while n.type in self.transparent and self.kids(n):
            n = self.kids(n)[0]
        e = self.expr(n)
        if isinstance(e, ir.AssignExpr):
            return self.as_assign(e, span)
        return [ir.ExprStmt(span, e)]

    @staticmethod
    def as_assign(e: ir.AssignExpr, span) -> list:
        if e.op in ("++", "--"):
            one = ir.Const(e.span, 1, "int")
            return [ir.Assign(span, [e.target], one, op="+=" if e.op == "++" else "-=")]
        targets = [e.target]
        v = e.value
        while e.op == "=" and isinstance(v, ir.AssignExpr) and v.op == "=":
            targets.append(v.target)
            v = v.value
        return [ir.Assign(span, targets, v, op=e.op)]

    def s_statement_block(self, n):
        return self.block(n)

    s_block = s_statement_block
    s_compound_statement = s_statement_block

    def s_empty_statement(self, n):
        return []

    def s_if_statement(self, n):
        alt = self.field(n, "alternative")
        if alt is not None and alt.type == "else_clause":
            k = self.kids(alt)
            alt = k[0] if k else None
        return ir.If(self.span(n), self.expr(self.field(n, "condition")),
                     self.body_of(self.field(n, "consequence")), self.body_of(alt) if alt is not None else [])

    def s_while_statement(self, n):
        return ir.Loop(self.span(n), "while", None, None, self.expr(self.field(n, "condition")),
                       [], [], self.body_of(self.field(n, "body")), [])

    def s_do_statement(self, n):
        return ir.Loop(self.span(n), "dowhile", None, None, self.expr(self.field(n, "condition")),
                       [], [], self.body_of(self.field(n, "body")), [])

    def _exprs_as_stmts(self, nodes) -> list:
        out = []
        for x in nodes:
            if x.type in ("sequence_expression", "comma_expression"):
                out.extend(self._exprs_as_stmts(self.kids(x)))
            elif hasattr(self, "s_" + x.type):
                out.extend(self.stmts(x))
            else:
                out.extend(self.expr_stmt(x, self.span(x)))
        return out

    def s_for_statement(self, n):
        init = self.fields(n, "initializer") or self.fields(n, "init")
        upd = self.fields(n, "increment") or self.fields(n, "update")
        cond = self.field(n, "condition")
        if cond is not None and cond.type == "expression_statement":     # older grammars wrap it
            cond = self.kids(cond)[0] if self.kids(cond) else None
        if cond is not None and cond.type == "empty_statement":
            cond = None
        return ir.Loop(self.span(n), "count", None, None, self.opt(cond), self._exprs_as_stmts(init),
                       self._exprs_as_stmts(upd), self.body_of(self.field(n, "body")), [])

    def s_return_statement(self, n):
        k = self.kids(n)
        return ir.Return(self.span(n), self.expr(k[0]) if k else None)

    def s_throw_statement(self, n):
        k = self.kids(n)
        return ir.Raise(self.span(n), self.expr(k[0]) if k else None)

    def s_break_statement(self, n):
        k = self.kids(n)
        return ir.Jump(self.span(n), "break", self.text(k[0]) if k else "")

    def s_continue_statement(self, n):
        k = self.kids(n)
        return ir.Jump(self.span(n), "continue", self.text(k[0]) if k else "")

    def s_labeled_statement(self, n):
        k = self.kids(n)
        return self.stmts(k[-1]) if len(k) > 1 else []

    # expressions

    def x_identifier(self, n):
        t = self.text(n)
        if t in self.null_words:
            return ir.Const(self.span(n), None, "null")
        return ir.Name(self.span(n), t)

    x_type_identifier = x_identifier
    x_property_identifier = x_identifier
    x_field_identifier = x_identifier

    def x_null(self, n):
        return ir.Const(self.span(n), None, "null")

    x_null_literal = x_null
    x_undefined = x_null

    def x_true(self, n):
        return ir.Const(self.span(n), True, "bool")

    def x_false(self, n):
        return ir.Const(self.span(n), False, "bool")

    def x_this(self, n):
        return ir.Name(self.span(n), "this")

    def x_super(self, n):
        return ir.Name(self.span(n), "super")

    def number(self, n):
        t = self.text(n).replace("_", "")
        try:
            return ir.Const(self.span(n), int(t.rstrip("lLuUn"), 0), "int")
        except ValueError:
            pass
        try:
            if len(t) > 1 and t[0] == "0" and t.rstrip("lLuU").isdigit():
                return ir.Const(self.span(n), int(t.rstrip("lLuU"), 8), "int")
            return ir.Const(self.span(n), float(t.rstrip("fFdDlL")), "float")
        except ValueError:
            return ir.Raw(self.span(n), self.text(n))

    x_number = number
    x_number_literal = number

    def x_binary_expression(self, n):
        op = self.text(self.field(n, "operator"))
        return ir.Binary(self.span(n), self.op_map.get(op, op), self.expr(self.field(n, "left")),
                         self.expr(self.field(n, "right")))

    def x_unary_expression(self, n):
        op = self.text(self.field(n, "operator"))
        arg = self.field(n, "argument") or self.field(n, "operand")
        return ir.Unary(self.span(n), "not" if op == "!" else op, self.expr(arg))

    def x_update_expression(self, n):
        arg = self.field(n, "argument") or self.kids(n)[0]
        op = "++" if self.has_token(n, "++") else "--"
        return ir.AssignExpr(self.span(n), self.expr(arg), op, None, prefix=n.children[0].type in ("++", "--"))

    def x_assignment_expression(self, n):
        op = self.field(n, "operator")
        return ir.AssignExpr(self.span(n), self.target(self.field(n, "left")), self.text(op) if op else "=",
                             self.expr(self.field(n, "right")))

    x_augmented_assignment_expression = x_assignment_expression

    def target(self, n):
        return self.expr(n)

    def x_ternary_expression(self, n):
        return ir.Ternary(self.span(n), self.expr(self.field(n, "condition")),
                          self.expr(self.field(n, "consequence")), self.expr(self.field(n, "alternative")))

    x_conditional_expression = x_ternary_expression

    def x_sequence_expression(self, n):
        return ir.TupleLit(self.span(n), [self.expr(c) for c in self.kids(n)])

    x_comma_expression = x_sequence_expression


ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "b": "\b", "f": "\f", "v": "\v", "a": "\a", "\n": ""}


def unescape(s: str) -> str:
    """Good-enough unescaping for string literals in the C family and Python."""
    if "\\" not in s:
        return s
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c != "\\" or i + 1 >= len(s):
            out.append(c)
            i += 1
            continue
        e = s[i + 1]
        i += 2
        size = {"x": 2, "u": 4, "U": 8}.get(e)
        if size:
            h = s[i:i + size]
            if e == "u" and h.startswith("{") and "}" in s[i:]:
                end = s.index("}", i)
                h, size = s[i + 1:end], end + 1 - i
            try:
                out.append(chr(int(h, 16)))
                i += size
                continue
            except (ValueError, OverflowError):
                out.append("\\" + e)
                continue
        out.append(ESCAPES.get(e, e))
    return "".join(out)


def clean_comment(t: str) -> str:
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        for p in ("/**", "/*", "*/", "///", "//", "#", "*"):
            if ln.startswith(p):
                ln = ln[len(p):]
                break
        ln = ln.removesuffix("*/").strip()
        if ln.startswith(("eslint", "@ts-", "prettier-ignore", "istanbul", "!", "go:", "nolint", "+build")):
            continue
        lines.append(ln)
    return "\n".join(lines).strip()
