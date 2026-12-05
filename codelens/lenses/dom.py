"""A page as a tree of nodes that remember which source line made them.

Used by lenses/screens.py: React components and plain HTML files both end up as `N` nodes. `to_html` writes them
out for the sandboxed preview: every element gets a number, and that number leads back to the code.
Nothing that could run leaves this file: no scripts, no on* attributes, no frames, no outside addresses.
"""
from __future__ import annotations

import html
import posixpath
import re
from html.parser import HTMLParser

VOID = {"area", "br", "col", "hr", "img", "input", "source", "track", "wbr"}
DROP = {"script", "noscript", "iframe", "object", "embed", "base", "meta", "link", "title", "template", "style", "frame", "frameset", "applet", "portal"}
SVG = {"svg", "g", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "text", "tspan", "defs", "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern", "filter", "use", "symbol", "marker", "title"}
RENAME = {"className": "class", "htmlFor": "for", "defaultValue": "value", "defaultChecked": "checked", "tabIndex": "tabindex", "readOnly": "readonly", "maxLength": "maxlength", "minLength": "minlength", "colSpan": "colspan", "rowSpan": "rowspan",
          "autoFocus": "", "srcSet": "", "srcset": "", "key": "", "ref": "", "children": "", "dangerouslySetInnerHTML": "", "suppressHydrationWarning": "", "suppressContentEditableWarning": "", "style": "", "href": "", "src": "", "action": "", "formAction": "", "formaction": "",
          "srcdoc": "", "autoPlay": "", "autoplay": "", "target": "", "poster": "", "data": "", "ping": "", "background": "", "id": "id", "contentEditable": "contenteditable", "spellCheck": "spellcheck", "crossOrigin": "", "xlinkHref": "", "xlink:href": "", "manifest": ""}
KEEP_CAMEL = {"viewBox", "preserveAspectRatio", "gradientUnits", "gradientTransform", "clipPathUnits", "patternUnits", "stdDeviation", "refX", "refY", "markerWidth", "markerHeight", "textLength", "baseFrequency", "numOctaves"}
UNITLESS = {"opacity", "zIndex", "fontWeight", "lineHeight", "flex", "flexGrow", "flexShrink", "order", "gridRow", "gridColumn", "gridColumnStart", "gridRowStart", "gridColumnEnd", "gridRowEnd", "zoom", "columns", "columnCount", "strokeWidth", "fillOpacity", "strokeOpacity", "aspectRatio", "scale", "WebkitLineClamp", "animationIterationCount"}


class N:
    """tag "#" is text, "?" is a value nobody can know without running the program."""
    __slots__ = ("tag", "attrs", "kids", "up", "span", "path", "on", "comp", "rep", "text", "live", "id", "style", "key")

    def __init__(self, tag, attrs=None, kids=None, span=None, path="", text=""):
        self.tag, self.attrs, self.kids, self.span, self.path, self.text = tag, attrs if attrs is not None else {}, [], span, path, text
        self.up, self.on, self.comp, self.rep, self.live, self.id, self.style, self.key = None, {}, None, None, None, None, {}, ""
        for k in kids or ():
            self.add(k)

    def add(self, k, at=None):
        if k.up is not None:
            k.remove()
        k.up = self
        self.kids.insert(len(self.kids) if at is None else at, k)
        return k

    def remove(self):
        if self.up is not None and self in self.up.kids:
            self.up.kids.remove(self)
        self.up = None

    def walk(self):
        todo = [self]
        while todo:
            n = todo.pop()
            yield n
            todo.extend(reversed(n.kids))

    def content(self) -> str:
        return "".join(n.text for n in self.walk() if n.tag in "#?")

    def classes(self) -> list:
        c = self.attrs.get("class")
        return c.split() if isinstance(c, str) else []


# ------------------------------------------------------------------- selectors

_PART = re.compile(r"([a-zA-Z*][\w-]*)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:([~|^$*]?=)[\"']?([^\"'\]]*)[\"']?)?\]|:([\w-]+)(\([^)]*\))?")


def matches(n: N, sel: str) -> bool:
    return any(_chain(n, re.sub(r"\s*([>+~])\s*", r" \1 ", s.strip()).split()) for s in sel.split(","))


def _chain(n, parts) -> bool:
    if not parts or not _simple(n, parts[-1]):
        return False
    rest = parts[:-1]
    if not rest:
        return True
    if rest[-1] == ">":
        return n.up is not None and _chain(n.up, rest[:-1])
    if rest[-1] in "+~":
        return False
    up = n.up
    while up is not None:
        if _chain(up, rest):
            return True
        up = up.up
    return False


def _simple(n, s) -> bool:
    if n.tag in "#?" or not s:
        return False
    pos = 0
    for m in _PART.finditer(s):
        if m.start() != pos:
            return False
        pos = m.end()
        tag, ident, cls, attr, op, val, pseudo, _ = m.groups()
        if tag and tag != "*" and n.tag.lower() != tag.lower() or ident and n.attrs.get("id") != ident or cls and cls not in n.classes():
            return False
        if attr:
            have = n.attrs.get(attr)
            if have is None or op == "=" and str(have) != val or op == "^=" and not str(have).startswith(val) or op == "*=" and val not in str(have) or op == "$=" and not str(have).endswith(val):
                return False
        if pseudo == "checked" and not (n.live if isinstance(n.live, bool) else n.attrs.get("checked")):
            return False
    return pos == len(s)


def select(root: N, sel: str) -> list:
    return [n for n in root.walk() if n is not root and matches(n, sel)] if isinstance(sel, str) else []


# ------------------------------------------------------------------ html files

class _Parser(HTMLParser):
    def __init__(self, where):
        super().__init__(convert_charrefs=True)
        self.root = N("root")
        self.at, self.where = self.root, where
        self.scripts, self.styles, self.links, self.raw = [], [], [], None
        self.title = ""

    def handle_starttag(self, tag, attrs):
        line, col = self.getpos()
        text = self.get_starttag_text() or ""
        path, l0, c0 = self.where(line, col)
        nl = text.count("\n")
        n = N(tag, {k: v if v is not None else "" for k, v in attrs}, None, (l0, c0, l0 + nl, len(text) - text.rfind("\n") - 1 if nl else c0 + len(text)), path)
        if tag in ("script", "style", "title"):
            self.raw = n
            (self.scripts if tag == "script" else self.styles if tag == "style" else []).append(n)
            return
        if tag == "link":
            self.links.append(n)
            return
        if tag in ("p", "li", "option", "tr", "td", "th", "dt", "dd") and self.at.tag == tag:     # an end tag that was left out
            self.at = self.at.up or self.root
        self.at.add(n)
        if tag not in VOID and tag not in ("meta", "base"):
            self.at = n

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.at.tag == tag and tag not in VOID:
            self.at = self.at.up or self.root
        if tag in ("script", "style", "title"):
            self.raw = None

    def handle_endtag(self, tag):
        if self.raw is not None and tag == self.raw.tag:
            self.raw = None
            return
        n = self.at
        while n is not None and n.tag != tag:
            n = n.up
        if n is not None and n.up is not None:
            self.at = n.up

    def handle_data(self, data):
        if self.raw is not None:
            if self.raw.tag == "title":
                self.title += data
            self.raw.text += data
        elif data:
            for i, part in enumerate(re.split(r"\x02([^\x03]*)\x03", data)):      # placeholders left by `template`
                if part:
                    self.at.add(N("?" if i % 2 else "#", text=part, span=self.at.span, path=self.at.path))


def parse_html(text, path="", where=None) -> _Parser:
    p = _Parser(where or (lambda l, c: (path, l, c)))
    try:
        p.feed(text)
        p.close()
    except (AssertionError, ValueError):
        pass
    return p


def script_mask(text) -> str:
    """An HTML file as JavaScript: everything outside <script> becomes spaces, so line numbers still fit."""
    out, pos = [], 0
    for m in re.finditer(r"<script\b([^>]*)>(.*?)</script\s*>", text, re.S | re.I):
        kind = re.search(r"\btype\s*=\s*[\"']?([\w/+-]+)", m[1])
        if kind and kind[1].lower() not in ("text/javascript", "module", "application/javascript", "text/babel", "text/jsx"):
            continue
        out.append(re.sub(r"[^\n]", " ", text[pos:m.start(2)]))
        out.append(re.sub(r"\{%.*?%\}", lambda x: " " * len(x[0]), re.sub(r"\{\{(.*?)\}\}", lambda x: ('"' + re.sub(r"[^\w. ]", " ", x[1]) + " " * 2 + '"')[:len(x[0])].ljust(len(x[0])), m[2], flags=re.S), flags=re.S))
        pos = m.end(2)
    out.append(re.sub(r"[^\n]", " ", text[pos:]))
    return "".join(out)


# ------------------------------------------------------ server-side templates

_TAG = re.compile(r"\{%-?\s*(.*?)\s*-?%\}|\{\{-?\s*(.*?)\s*-?\}\}|\{#.*?#\}", re.S)


def template(read, path, blocks=None, depth=0) -> list:
    """Jinja / Django / Twig-like templates -> [(text, path, offset in that file)].
    Loops run once, conditions take their first branch, values become placeholders."""
    text = read(path)
    if text is None or depth > 6:
        return []
    blocks = dict(blocks or {})
    out, pos, skip, stack = [], 0, 0, []
    parent = None
    mine: dict = {}

    def emit(piece):
        if skip:
            return
        for name, part in reversed(stack):
            if name == "block":
                part.append(piece)
                return
        out.append(piece)
    for m in _TAG.finditer(text):
        if m.start() > pos:
            emit((text[pos:m.start()], path, pos))
        pos = m.end()
        stmt, value = m[1], m[2]
        if value is not None:
            f = re.match(r"url_for\(\s*['\"]([\w.]+)['\"](?:\s*,\s*filename\s*=\s*['\"]([^'\"]+)['\"])?", value)
            if f:
                emit(("/static/" + f[2] if f[2] else "/@" + f[1], path, m.start()))
            elif re.match(r"(super|csrf_token|form\.hidden_tag)\(", value):
                pass
            else:
                name = re.split(r"\s*\|\s*", value)[0]
                lit = re.fullmatch(r"['\"](.*)['\"]", name)
                emit((lit[1] if lit else "\x02" + name[:60] + "\x03", path, m.start()))
            continue
        if stmt is None:
            continue
        word, _, rest = stmt.partition(" ")
        if word == "extends":
            q = re.search(r"['\"]([^'\"]+)['\"]", rest)
            parent = q and q[1]
        elif word == "include":
            q = re.search(r"['\"]([^'\"]+)['\"]", rest)
            if q and not skip:
                for piece in template(read, _near(read, path, q[1]), blocks, depth + 1):
                    emit(piece)
        elif word == "static" or word == "load":
            q = re.search(r"['\"]([^'\"]+)['\"]", rest)
            if word == "static" and q:
                emit(("/static/" + q[1], path, m.start()))
        elif word == "block":
            stack.append(("block", []))
            mine[len(stack)] = rest.split()[0] if rest else ""
        elif word == "endblock" and stack:
            name = mine.pop(len(stack), "")
            _, part = stack.pop()
            part = blocks.get(name, part)
            mine[("done", name)] = part
            if parent is None or stack:
                for piece in part:
                    emit(piece)
        elif word in ("if", "unless"):
            stack.append(("if", skip))
        elif word in ("else", "elif", "elseif", "empty") and stack and stack[-1][0] == "if":
            skip = 1
        elif word in ("endif", "endunless") and stack and stack[-1][0] == "if":
            skip = stack.pop()[1]
    if pos < len(text):
        emit((text[pos:], path, pos))
    if parent:
        done = {k[1]: v for k, v in mine.items() if isinstance(k, tuple)}
        return template(read, _near(read, path, parent), {**done, **blocks}, depth + 1)
    return out


def _near(read, path, name):
    """templates/base.html, seen from templates/users/list.html"""
    d = posixpath.dirname(path)
    while True:
        c = posixpath.join(d, name) if d else name
        if read(c) is not None:
            return c
        if not d:
            return name
        d = posixpath.dirname(d)


def load_page(read, path) -> _Parser:
    """Read an HTML file (template or not) and keep every position pointing at the file it came from."""
    pieces = template(read, path)
    text, marks, at = [], [], 0
    for t, p, off in pieces:
        marks.append((at, p, off))
        text.append(t)
        at += len(t)
    whole = "".join(text)
    starts = [0]
    for m in re.finditer("\n", whole):
        starts.append(m.end())
    lines: dict = {}
    import bisect
    offsets = [m[0] for m in marks]

    def where(line, col):
        off = starts[min(line - 1, len(starts) - 1)] + col
        i = max(bisect.bisect_right(offsets, off) - 1, 0)
        if not marks:
            return path, line, col
        base, p, src = marks[i]
        o = src + off - base
        if p not in lines:
            t = read(p) or ""
            lines[p] = [0, *(m.end() for m in re.finditer("\n", t))]
        ln = bisect.bisect_right(lines[p], o) - 1
        return p, ln + 1, o - lines[p][ln]
    return parse_html(whole, path, where)


# --------------------------------------------------------------------- writing

def kebab(s):
    return ("-" if s.startswith(("Webkit", "Moz", "Ms")) else "") + re.sub(r"(?<!^)([A-Z])", lambda m: "-" + m[1].lower(), s[:1].lower() + s[1:]) if not s.startswith("--") else s


def css_text(style) -> str:
    """{marginTop: 4} -> margin-top:4px"""
    if isinstance(style, str):
        return clean_css_value(style)
    out = []
    for k, v in style.items() if isinstance(style, dict) else ():
        if isinstance(v, bool) or not isinstance(v, (str, int, float)) or not isinstance(k, str) or not re.fullmatch(r"[-\w]+", k) or v == "":
            continue
        if isinstance(v, (int, float)) and k not in UNITLESS and not k.startswith("--") and v:
            v = f"{v:g}px"
        out.append(f"{kebab(k)}:{clean_css_value(str(v)).replace(';', '')}")
    return ";".join(out)


def clean_css_value(v):
    return re.sub(r"[<>{}]|/\*|\\", "", v)


def chip(label) -> str:
    """What to show where the value is only known at run time: user.profile.name -> name, lists.length -> lists.length"""
    t = re.sub(r"\.(split|slice|trim|toString|toUpperCase|toLowerCase|toFixed|toLocaleString|charAt|substring|replace|map|filter|join)(\([^()]*\))?(\[\d+\])?|\(\)", "", label).strip()
    t = re.sub(r"\[\d+\]$", "", t)
    if not re.fullmatch(r"[\w$@.\[\]-]+", t) and (m := re.search(r"[^\w\s]\.([A-Za-z_]\w*)$", t)):
        return m[1][:30]
    if re.fullmatch(r"[\w$@.\[\]-]+", t):
        parts = t.split(".")
        return (".".join(parts[-2:]) if parts[-1] in ("length", "size", "count", "total") else parts[-1])[-30:] or label[-30:]
    if re.search(r"\s[-+*/%]\s", t):
        names = [x.split(".")[-1] for x in re.findall(r"[A-Za-z_$][\w$.]*", t)]
        return f"{names[-1][:24]}…" if names else "a number"
    return t if len(t) < 30 else t[:28] + "…"


def to_html(root: N, page) -> tuple[str, list]:
    """(html, elements). `page` answers: src(url, node) -> a safe address or "", comp(node) -> index."""
    els, out = [], []

    def write(n, svg=False, depth=0):
        if n.tag == "#":
            out.append(html.escape(n.text, quote=False))
            return
        if n.tag == "?":
            t = n.text
            out.append(f'<cl-x title="{html.escape(t)}">{html.escape(chip(t))}</cl-x>' if not svg else html.escape(chip(t)))
            return
        if n.tag in ("root", "", "html", "head", "body") or depth > 120:
            for k in n.kids:
                write(k, svg, depth + 1)
            return
        tag = re.sub(r"[^\w:-]", "", n.tag)
        if not tag or tag.lower() in DROP and not (svg and tag == "title"):
            return
        svg = svg or tag == "svg"
        n.id = len(els)
        e = {"path": n.path, "span": n.span, "comp": page.comp(n), "tag": tag, "on": sorted(n.on), "rep": n.rep}
        els.append(e)
        page.nodes.append(n)
        a = [f'data-i="{n.id}"']
        for k, v in n.attrs.items():
            if v is None or v is False or not isinstance(v, (str, int, float)) or re.match(r"on[A-Z]|on[a-z]+$", k) or k in RENAME and not RENAME[k]:
                continue
            name = RENAME.get(k, k)
            if name != k or "-" in k or not svg or k in KEEP_CAMEL:
                pass
            else:
                name = kebab(k)
            if name not in KEEP_CAMEL and name.lower() != name:
                name = name.lower()
            if not re.fullmatch(r"[A-Za-z_][\w:.-]*", name):
                continue
            a.append(name if v is True else f'{name}="{html.escape(str(v))}"')
        style = ";".join(x for x in (css_text(n.attrs.get("style")) if n.attrs.get("style") else "", css_text(n.style) if n.style else "") if x)
        if style:
            style = re.sub(r"url\(\s*['\"]?([^'\")]*)['\"]?\s*\)", lambda m: f"url('{page.src(m[1], n)}')", style)
            a.append(f'style="{html.escape(style)}"')
        if tag == "a":
            a.append('href="#"')
            h = n.attrs.get("href")
            e["href"] = str(h) if h is not None else ""
        elif tag in ("img", "image", "source", "video", "audio"):
            src = page.src(str(n.attrs.get("src") or ""), n)
            if src:
                a.append(f'src="{html.escape(src)}"')
            elif tag == "img":
                tag = "cl-img"
                a.append(f'data-alt="{html.escape(str(n.attrs.get("alt") or "picture"))}"')
                w, h = n.attrs.get("width"), n.attrs.get("height")
                if isinstance(w, (int, str)) and isinstance(h, (int, str)) and str(w).isdigit() and str(h).isdigit():
                    a.append(f'data-size="{w}x{h}"')
        elif tag == "use":
            h = str(n.attrs.get("href") or n.attrs.get("xlinkHref") or "")
            if h.startswith("#"):
                a.append(f'href="{html.escape(h)}"')
        elif tag == "form":
            e["form"] = True
        if n.rep:
            a.append("data-rep" + ("" if n.rep[1] == 0 else '="more"'))
        if tag == "textarea":
            v = n.attrs.get("value")
            out.append(f"<textarea {' '.join(x for x in a if not x.startswith('value='))}>{html.escape(str(v)) if isinstance(v, (str, int, float)) else ''}{html.escape(n.content())}</textarea>")
            return
        if tag == "select" and isinstance(n.attrs.get("value"), (str, int, float)):
            for o in n.walk():
                if o.tag == "option":
                    val = o.attrs.get("value", o.content())
                    o.attrs["selected"] = str(val) == str(n.attrs["value"])
        out.append(f"<{tag} {' '.join(a)}>")
        if tag in VOID:
            return
        for k in n.kids:
            write(k, svg, depth + 1)
        out.append(f"</{tag}>")
    write(root)
    return "".join(out), els


# ------------------------------------------------------------------- stylesheets

def stylesheet(text, path, src, tailwind=None, prefix="", scss=False) -> str:
    """One CSS file, made safe and self-contained. `prefix` scopes a CSS module's class names."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    if scss:
        text = re.sub(r"(?m)(^|\s)//[^\n]*", "", text)
        names = dict(re.findall(r"(?m)^\s*\$([\w-]+)\s*:\s*([^;]+?)(?:\s*!default)?;", text))
        text = re.sub(r"(?m)^\s*\$[\w-]+\s*:[^;]+;", "", text)
        for _ in range(3):
            text = re.sub(r"#?\{?\$([\w-]+)\}?", lambda m: names.get(m[1], "inherit"), text)
        text = re.sub(r"@(include|extend|use|forward|mixin)\b[^;{]*;", "", text)
        text = re.sub(r"&((?:__|--|-)[\w-]+)", r"&:is(&)", text)                # .a { &__b {} } is not valid plain CSS
    text = re.sub(r"@import\s[^;]+;|@charset[^;]+;|@tailwind\s+\w+\s*;|@(plugin|config|source|reference)\s[^;]+;|@custom-variant\s[^;{]*;", "", text)
    text = re.sub(r"@theme[^{]*\{", ":root{", text)
    text = re.sub(r"@utility\s+([\w-]+)\s*\{", r".\1{", text)
    text = re.sub(r"@variant\s+dark\s*\{", "&:is(.dark *){", text)
    if tailwind is not None:
        def apply(m):
            plain, nested = [], []
            for c in m[1].replace("!important", "").split():
                parts = c.split(":")
                d = tailwind.decl(parts[-1].lstrip("-!"), "-" if parts[-1].startswith("-") else "")
                if not d or not d[0]:
                    continue
                if len(parts) == 1:
                    plain.append(d[0])
                elif parts[0] == "dark":
                    nested.append(f".dark &{{{d[0]}}}")
                elif parts[0] in ("hover", "focus", "active", "disabled"):
                    nested.append(f"&:{parts[0]}{{{d[0]}}}")
                elif parts[0] in tailwind.screens:
                    nested.append(f"@media (min-width:{tailwind.screens[parts[0]]}px){{{d[0]}}}")
            return ";".join(plain) + ";" + "".join(nested)
        text = re.sub(r"@apply\s+([^;}]+);?", apply, text)
        text = re.sub(r"theme\(\s*['\"]?colors\.([\w.-]+)['\"]?\s*\)", lambda m: tailwind.colors.get(m[1].replace(".", "-"), "currentColor"), text)
    else:
        text = re.sub(r"@apply[^;}]*;?", "", text)
    text = re.sub(r"url\(\s*['\"]?([^'\")]*)['\"]?\s*\)", lambda m: f"url('{src(m[1], path)}')" if not m[1].startswith("#") else m[0], text)
    if prefix:
        text = re.sub(r":global\(([^)]*)\)", r"\1", text)
        text = re.sub(r"(?<![\w.])\.(-?[A-Za-z_][\w-]*)(?=[^{};]*\{)", lambda m: f".{prefix}{m[1]}", text)
    return text.replace("</", "<\\/").replace("expression(", "").replace("javascript:", "")
