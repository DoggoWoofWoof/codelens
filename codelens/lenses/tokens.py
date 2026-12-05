"""Source text as coloured tokens, with every variable knowing which other tokens are the same variable.

A line is a list of tokens: "plain text", or [text, class], or [text, class, binding id].
Classes: k keyword, s string, n number, c comment, f function, t type, p parameter, v local variable,
         g module-level name, i imported name, a attribute, x from outside the file, j tag, o operator
"""
from __future__ import annotations

import re

from .. import ingest
from ..frontends import frontend_for

KIND = {"param": "p", "local": "v", "import": "i", "function": "f", "class": "t", "global": "g", "external": "x"}
WORDS = {"true", "false", "null", "undefined", "none", "true_literal", "false_literal", "null_literal", "this", "super", "boolean_type", "void_type", "integral_type", "floating_point_type", "primitive_type", "predefined_type", "ellipsis", "storage_class_specifier", "type_qualifier",
         "nil", "iota", "self", "crate", "mutable_specifier", "boolean_literal"}
STRINGS = re.compile(r"string|char_literal|rune_literal|character|template_chars|escape_sequence|heredoc|text_block|system_lib")
NUMBERS = re.compile(r"^(integer|float|int_literal|float_literal|imaginary_literal|integer_literal|number|number_literal|decimal_.*|hex_.*|octal_.*|binary_.*)$")
NAMES = re.compile(r"identifier$")
MAX_LINES = 15_000


def leaves(node):
    """Leaf nodes in order, without recursion (nesting can be deep)."""
    todo = [node]
    while todo:
        n = todo.pop()
        if n.child_count and n.type != "regex":
            todo.extend(reversed(n.children))
        else:
            yield n


def classify(n, src) -> str:
    t = n.type
    if "comment" in t:
        return "c"
    up = n.parent
    ut = up.type if up is not None else ""
    if t == "regex" or ut == "regex":
        return "s"
    if STRINGS.search(t) and t not in ("string_type",):
        return "s"
    if t == "jsx_text":
        return "w"
    if ut in ("lifetime", "label") and n.type in ("'", "identifier"):
        return "t"                                               # rust: 'a
    if not n.is_named:
        if ut == "macro_invocation" and t == "!":
            return "f"
        if ut in ("string", "template_string", "string_literal", "char_literal", "character_literal", "system_lib_string", "interpreted_string_literal", "raw_string_literal", "rune_literal") and t in ('"', "'", "`", '"""'):
            return "s"
        return "k" if t[:1].isalpha() or t[:1] == "#" and len(t) > 1 or t in ("@interface",) else "o" if not re.match(r"[\[\](){},;.:`]+$", t) else ""
    if NUMBERS.match(t):
        return "n"
    if t in WORDS:
        return "k"
    if NAMES.search(t) or t in ("type_identifier",):
        if t == "type_identifier":
            return "t"
        if ut in ("jsx_opening_element", "jsx_closing_element", "jsx_self_closing_element"):
            return "j"
        if ut in ("decorator", "annotation", "marker_annotation", "attribute_item") or ut == "attribute" and up.parent is not None and up.parent.type in ("attribute_item", "inner_attribute_item"):
            return "f"
        if t in ("property_identifier", "field_identifier", "shorthand_property_identifier", "private_property_identifier") or ut == "attribute" and up.child_by_field_name("attribute") == n or ut == "jsx_attribute":
            g = up.parent
            if ut in ("method_definition", "method_declaration", "method_elem", "method_spec") or g is not None and g.type in ("call", "call_expression") and g.child_by_field_name("function") == up:
                return "f"
            return "a"
        if ut == "keyword_argument" and up.child_by_field_name("name") == n:
            return "a"
        if ut in ("method_invocation", "method_declaration", "function_declarator", "function_definition") and (up.child_by_field_name("name") == n or up.child_by_field_name("declarator") == n):
            return "f"
        if ut == "macro_invocation" or ut in ("function_item", "function_signature_item", "macro_definition") and up.child_by_field_name("name") == n:
            return "f"
        if ut == "scoped_identifier" and up.child_by_field_name("name") == n and up.parent is not None and up.parent.type in ("call_expression", "generic_function") and up.parent.child_by_field_name("function") == up:
            return "f"
        return "v"
    return ""


def tokens(text: str, ext: str, names=None) -> list:
    """`names` is the file's NamePass, when there is one: it knows what each identifier stands for."""
    lines = text.split("\n")[:MAX_LINES]
    fe = frontend_for(ext)
    if fe is None or ext in (".html", ".htm"):
        out = generic(lines, ext)
        if ext in (".html", ".htm") and names is not None and names.at:
            from .dom import script_mask
            masked = script_mask(text)
            js = tokens(masked, ".js", names)
            for i, ln in enumerate(masked.split("\n")[:len(out)]):
                if ln.strip():
                    out[i] = js[i] if len(ln) == len(lines[i]) and ln.strip() == lines[i].strip() else out[i]
        return out
    src = text.encode("utf-8")
    low = fe(src, "x" + ext)
    marks = [[] for _ in lines]                                  # per line: (start, end, class)
    for n in leaves(low.tree.root_node):
        cls = classify(n, src)
        if not cls:
            continue
        a, b = n.start_point, n.end_point
        if a[0] >= len(lines):
            break
        c0, c1 = low.col(a[0], a[1]), low.col(b[0], b[1])
        if a[0] == b[0]:
            marks[a[0]].append((c0, c1, cls))
        else:
            marks[a[0]].append((c0, len(lines[a[0]]), cls))
            for r in range(a[0] + 1, min(b[0], len(lines))):
                marks[r].append((0, len(lines[r]), cls))
            if b[0] < len(lines):
                marks[b[0]].append((0, c1, cls))
    out = []
    at = names.at if names is not None else {}
    kinds = [KIND.get(b.kind, "v") for b in names.bindings] if names is not None else []
    for i, ms in enumerate(marks):
        ln, pos, row = lines[i], 0, []
        for a, b, cls in ms:
            if a < pos or a >= b:
                continue
            if a > pos:
                row.append(ln[pos:a])
            bid = at.get((i + 1, a)) if cls in ("v", "t", "j", "f", "a") else None
            if bid is not None:
                k = kinds[bid]
                row.append([ln[a:b], cls if cls in ("j", "f", "t") and k in "gix" else k, bid])
            elif cls == "v" and names is None and re.match(r"[A-Z]\w*[a-z]", ln[a:b]):
                row.append([ln[a:b], "t"])
            else:
                if row and isinstance(row[-1], list) and len(row[-1]) == 2 and row[-1][1] == cls and a == pos:
                    row[-1][0] += ln[a:b]
                else:
                    row.append([ln[a:b], cls])
            pos = b
        if pos < len(ln):
            row.append(ln[pos:])
        out.append(row)
    return out


# ------------------------------------------------------------ languages without a frontend

HASH = {".py", ".yml", ".yaml", ".toml", ".sh", ".bash", ".ps1", ".rb", ".r", ".cfg", ".ini", ".graphql", ".dockerfile", ""}
KEYWORDS = set("""func fn let mut const var val def fun class struct enum interface trait impl type pub private public protected static return if else elif for while do switch case match
break continue package import use mod from export default new async await yield throw try catch finally in of is as not and or null nil none true false self this super void int bool string select
where insert into values update delete create table alter drop join left right inner outer on group by order limit with primary key references unique foreign begin end then fi done echo""".split())


def generic(lines, ext) -> list:
    md = ext == ".md"
    html = ext in (".html", ".htm", ".xml", ".vue", ".svelte")
    css = ext in (".css", ".scss", ".sass", ".less")
    block = re.compile(r"<!--(.*?)(-->|$)") if html or md else re.compile(r"/\*(.*?)(\*/|$)")
    close = "-->" if html or md else "*/"
    parts = [r"(?P<c>" + block.pattern + (r"|#.*$" if ext in HASH else "") + (r"|//.*$" if ext not in HASH and not html and not md and ext != ".css" else "") + (r"|--.*$" if ext == ".sql" else "") + ")",
             r"(?P<s>\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*')"]
    if html:
        parts += [r"(?P<k></?[A-Za-z][\w:-]*|/?>)", r"(?P<a>[@:\w-]+(?==))", r"(?P<f>\{\{.*?\}\}|\{%.*?%\})"]
    elif md:
        parts = [r"(?P<k>^#{1,6} .*$)", r"(?P<s>`[^`]+`)", r"(?P<a>\[[^\]]*\]\([^)]*\))", r"(?P<t>\*\*[^*]+\*\*)"]
    elif css:
        parts += [r"(?P<k>@[\w-]+)", r"(?P<a>(?<![\w-])--?[\w-]+(?=\s*:)|(?<=[\s;{])[a-z-]+(?=\s*:\s))", r"(?P<n>#[0-9a-fA-F]{3,8}\b|\b\d[\d.]*(?:px|rem|em|%|vh|vw|s|ms|deg|fr)?)", r"(?P<t>\.[A-Za-z][\w-]*)"]
    elif ext == ".json":
        parts = [r"(?P<a>\"(?:[^\"\\]|\\.)*\"(?=\s*:))", r"(?P<s>\"(?:[^\"\\]|\\.)*\")", r"(?P<n>-?\b\d[\d.eE+-]*)", r"(?P<k>\b(?:true|false|null)\b)"]
    elif ext in (".yml", ".yaml", ".toml", ".ini", ".cfg"):
        parts += [r"(?P<k>^\s*\[[^\]]+\])", r"(?P<a>^[\s-]*[\w./-]+(?=\s*[:=]))", r"(?P<n>\b\d[\d.]*\b)"]
    elif ext in (".txt", ".lock"):
        return [[ln] if ln else [] for ln in lines]
    else:
        parts += [r"(?P<n>\b\d[\w.]*)", r"(?P<f>[A-Za-z_]\w*(?=\())", r"(?P<w>[A-Za-z_]\w*)"]
    rx, out, inside = re.compile("|".join(parts)), [], False
    for ln in lines:
        row, pos = [], 0
        if inside:
            e = ln.find(close)
            if e < 0:
                out.append([[ln, "c"]] if ln else [])
                continue
            pos, inside = e + len(close), False
            row.append([ln[:pos], "c"])
        if len(ln) > 4000:
            out.append(row + [ln[pos:]])
            continue
        for m in rx.finditer(ln, pos):
            cls = m.lastgroup
            if m.group("c") if "c" in rx.groupindex else None:
                cls = "c"
                inside = m[0].startswith(("/*", "<!--")) and not m[0].endswith(close)
            elif cls in ("w", "f") and m[0].lower() in KEYWORDS:
                cls = "k"
            elif cls == "w":
                cls = "t" if m[0][0].isupper() else ""
            if not cls or not m[0]:
                continue
            if m.start() > pos:
                row.append(ln[pos:m.start()])
            row.append([m[0], cls])
            pos = m.end()
        if pos < len(ln):
            row.append(ln[pos:])
        out.append(row)
    return out


def file_view(project, path) -> dict:
    """Everything the code panel needs for one file."""
    size = dict(project.files).get(path)
    ext = ingest.ext_of(path)
    f = project.facts.get(path)
    out = {"path": path, "size": size, "lang": f.lang if f else ingest.language(path), "lines": [], "links": {}, "symbols": [], "names": [], "note": ""}
    if size is None:
        return {**out, "note": "There is no such file in this repository."}
    if ingest.SECRET.search(path):
        return {**out, "note": "This looks like a file with passwords or keys, so CodeLens does not open it."}
    if f is None and not ingest.language(path):
        kind = "picture" if re.search(r"\.(png|jpe?g|gif|svg|webp|ico|avif|bmp)$", path, re.I) else ""
        raw = b""
        if not kind and size <= 400_000:
            raw = (project.root / path).read_bytes()
        if kind or not raw or b"\0" in raw[:4000]:
            return {**out, "kind": kind or "binary", "note": "" if kind else "This is not a text file."}
    if size > 2_500_000 and not path.endswith(".ipynb"):
        return {**out, "note": f"This file is {size / 1e6:.1f} MB, too large to show."}
    if f is None:
        text = ingest.read_source(project.root, path)
        out["lines"] = tokens(text, ext if ext not in (".ipynb", ".py", ".js") or len(text) < 600_000 and not ingest.looks_minified(text) else ".txt")
        why = project.skipped.get(path, "")
        out["note"] = {"generated": "This file was generated by a tool, so CodeLens does not analyse it.", "minified": "This file is minified: it was written by a tool, not a person."}.get(why, f"CodeLens could not analyse this file: {why}." if "parser" in why else "")
        return out
    d = project.detail(path)
    out["lines"] = tokens(d.text, ".py" if path.endswith(".ipynb") else ext, d.names)
    out["links"] = {f"{l}:{c}": [sid, conf, kind] for (l, c), (sid, conf, kind) in project.links(path).items()}
    out["symbols"] = [{"sid": s.id, "name": s.name, "qual": s.qual, "kind": s.kind, "span": s.span, "at": s.name_span, "up": s.cls or s.parent, "hash": s.hash} for s in f.symbols if s.kind != "module" and not s.anonymous]
    out["names"] = [[b.name, "global" if b.kind == "local" and b.owner.endswith("::") else b.kind, len(b.defs), len(b.uses), outside(b)] for b in d.names.bindings]
    if f.errors:
        out["note"] = f"{f.errors} place{'s' * (f.errors != 1)} in this file did not parse cleanly; the rest is fine."
    return out


def outside(b) -> str:
    r = b.ref
    if b.kind == "import" and r and r[0] == "imp":
        return r[2] or ""
    return ""
