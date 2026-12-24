"""Views of the link graph: a map you can zoom into, the neighbourhood of one function, and search."""
from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict

from .. import ingest, ir
from .concepts import card, detect
from .explain import Explainer, first_sentence
from .tour import file_roles, is_test

MAX_BOXES = 34
OPEN_TO = 30                                                 # a map level opens folders in place until it has about this many boxes


def roles_of(project):
    return project.once("roles", lambda: file_roles(project))


def file_edges(project) -> dict:
    """(file, file) -> Counter of symbol names that tie them together, from calls, uses and imports."""
    def make():
        out = defaultdict(Counter)
        for p, imps in project.linker.file_imports.items():
            for q, names in imps.items():
                if q != p:
                    c = out[(p, q)]
                    for n in names or [posixpath.basename(q)]:
                        c[n] += 1
        syms = project.linker.symbols
        for src, es in project.linker.out.items():
            a = syms.get(src)
            for e in es:
                b = syms.get(e.dst)
                if a is not None and b is not None and a.path != b.path and e.conf > 0:
                    out[(a.path, b.path)][b.name if e.kind != "http" else e.name] += 1
        return dict(out)
    return project.once("file_edges", make)


def zoom(project, folder: str, tests: bool = False, first: bool = False) -> dict:
    """The map of one folder: its folders and files as boxes, and what they use of each other."""
    roles = roles_of(project)
    files = [p for p in project.facts if (tests or roles[p] != "test") and (not folder or p.startswith(folder + "/"))]
    while first and files:                                   # start where nearly all the code is, not at config files and one `src`
        tops = Counter("/".join(p.split("/")[:folder.count("/") + 2 if folder else 1]) for p in files if p.count("/") > (folder.count("/") + 1 if folder else 0))
        big, n = tops.most_common(1)[0] if tops else ("", 0)
        if n < len(files) * 0.85 or n < 6:
            break
        folder, files = big, [p for p in files if p.startswith(big + "/")]
    while True:                                              # a folder holding a single folder is not worth a click
        inner = {p[len(folder) + 1 if folder else 0:].split("/")[0] + ("/" if "/" in p[len(folder) + 1 if folder else 0:] else "") for p in files}
        if len(inner) == 1 and next(iter(inner)).endswith("/"):
            folder = (folder + "/" if folder else "") + next(iter(inner))[:-1]
        else:
            break
    cut = len(folder) + 1 if folder else 0
    opened = set()                                           # folders drawn open, as a frame around their own boxes

    def box(p):
        if folder and not p.startswith(folder + "/"):
            top, mine = p.split("/"), folder.split("/")
            i = 0
            while i < len(mine) and i < len(top) - 1 and top[i] == mine[i]:
                i += 1
            return "../" + "/".join(top[:i + 1])
        parts, at = p[cut:].split("/"), folder
        for i, seg in enumerate(parts):
            at = (at + "/" if at else "") + seg
            if at not in opened or i == len(parts) - 1:
                return at
        return at

    def grouped():
        out = defaultdict(list)
        for p in files:
            out[box(p)].append(p)
        return out
    groups = grouped()
    tried = set()
    while True:                                              # a map of four folders says little: open the biggest ones in place
        shut = sorted((g for g in groups if g not in project.facts and g not in tried), key=lambda g: -len(groups[g]))
        if not shut:
            break
        g = shut[0]
        tried.add(g)
        inner = {p[len(g) + 1:].split("/")[0] for p in groups[g]}
        if len(groups) - 1 + len(inner) <= OPEN_TO:
            opened.add(g)
            groups = grouped()
    edges, names, outside = Counter(), defaultdict(Counter), Counter()
    inside = set(files)
    for (a, b), c in file_edges(project).items():
        if (a in inside or b in inside) and (tests or roles.get(a) != "test" and roles.get(b) != "test"):
            x, y = box(a), box(b)
            if x != y:
                n = sum(c.values())
                edges[(x, y)] += n
                names[(x, y)].update(c)
                for z in (x, y):
                    if z.startswith("../"):
                        outside[z] += n
    weight = Counter()
    for (x, y), n in edges.items():
        weight[x] += n
        weight[y] += n
    keep = sorted(groups, key=lambda g: (-weight[g], -len(groups[g])))[:MAX_BOXES]
    hidden = [g for g in groups if g not in set(keep)]
    near = [z for z, _ in outside.most_common(7)]
    ids = set(keep) | set(near)
    nodes = []

    def frame(g):                                            # the open folder a box is drawn inside, if any
        up = posixpath.dirname(g)
        return up if up in opened else None

    def short_name(g):
        up = frame(g)
        return g[len(up) + 1:] if up else g[cut:]
    for g in keep:
        ps = groups[g]
        single = g in project.facts
        r = Counter(roles[p] for p in ps)
        nodes.append({"id": g, "name": short_name(g), "kind": "file" if single else "folder", "role": r.most_common(1)[0][0], "roles": dict(r), "files": len(ps), "lines": sum(project.facts[p].loc for p in ps),
                      "about": about_file(project, g) if single else about_folder(project, g, ps), "group": frame(g) and "in:" + frame(g)})
    frames = []
    for f in sorted(opened):
        ps = [p for p in files if p.startswith(f + "/")]
        frames.append({"id": "in:" + f, "path": f, "name": short_name(f), "parent": frame(f) and "in:" + frame(f), "files": len(ps),
                       "lines": sum(project.facts[p].loc for p in ps), "about": about_folder(project, f, ps)})
    for z in near:
        p = z[3:]
        nodes.append({"id": z, "name": p, "kind": "outside", "role": roles.get(p, "logic"), "files": 1 if p in project.facts else sum(1 for q in project.facts if q.startswith(p + "/")), "lines": 0, "about": ""})
    return {"level": "folder", "folder": folder, "nodes": nodes, "hidden": sorted(hidden), "frames": frames,
            "edges": [{"from": x, "to": y, "n": n, "names": [k for k, _ in names[(x, y)].most_common(8)], "more": max(0, len(names[(x, y)]) - 8)} for (x, y), n in edges.items() if x in ids and y in ids]}


def about_file(project, p) -> str:
    f = project.facts[p]
    doc = f.symbols[0].doc if f.symbols else ""
    if doc:
        return first_sentence(doc, 160)
    top = [s.name for s in f.symbols if s.kind not in ("module", "variable") and not s.parent and not s.cls and not s.anonymous]
    return ("Defines " + ", ".join(top[:4]) + (f" and {len(top) - 4} more" if len(top) > 4 else "")) if top else ""


def about_folder(project, folder, ps) -> str:
    init = folder + "/__init__.py"
    if init in project.facts and project.facts[init].symbols[0].doc:
        return first_sentence(project.facts[init].symbols[0].doc, 160)
    said = next((project.facts[p].symbols[0].doc for p in sorted(ps) if p.endswith((".go", "/mod.rs", "/lib.rs")) and posixpath.dirname(p) in (folder, folder + "/src") and project.facts[p].symbols[0].doc), "")
    if said:                                                  # go: the comment above `package x` is about the whole folder
        return first_sentence(said, 160)
    n = Counter(posixpath.basename(p) for p in ps)
    return ", ".join(list(n)[:4]) + (f" and {len(ps) - 4} more" if len(ps) > 4 else "")


def zoom_file(project, path) -> dict:
    """One file: its functions and classes, how they call each other, and who outside is involved."""
    lk = project.linker
    roles = roles_of(project)
    f = project.facts[path]
    top = [s for s in f.symbols if s.kind != "module" and not s.anonymous and not s.parent and not s.cls and (s.kind != "variable" or lk.inc.get(s.id))]
    if not top:                                               # the whole file inside one nameless function, `(() => { ... })()`: show what is in it
        wraps = {s.id for s in f.symbols if s.anonymous and not s.parent and s.kind != "module"}
        top = [s for s in f.symbols if s.parent in wraps and not s.anonymous and not s.cls and s.kind != "variable"] if len(wraps) == 1 else []
    if len(top) == 1 and top[0].id in lk.classes:             # a file that is one class: show its methods
        top = [s for s in f.symbols if s.cls == top[0].id and s.kind == "method"] or top
    mine = {s.id for s in top}
    owner = {}
    for s in f.symbols:
        x = s
        while x is not None and x.id not in mine:
            x = lk.symbols.get(x.parent or x.cls)
        owner[s.id] = x.id if x is not None else f"{path}::"
    edges, kinds, out_in = {}, {}, Counter()

    def link(a, b, e):
        k = (a, b)
        if a != b:
            x = edges.setdefault(k, {"from": a, "to": b, "n": 0, "conf": 0, "kind": e.kind, "span": e.span, "path": lk.symbols[e.src].path, "names": []})
            x["n"] += 1
            x["conf"] = max(x["conf"], e.conf)
    for s in f.symbols:
        for e in lk.out.get(s.id, ()):
            t = lk.symbols.get(e.dst)
            if t is None:
                continue
            if t.path == path:
                link(owner[s.id], owner.get(t.id, f"{path}::"), e)
            else:
                out_in["> " + t.path] += 1
                link(owner[s.id], "> " + t.path, e)
                edges[(owner[s.id], "> " + t.path)]["names"] = list(dict.fromkeys([*edges[(owner[s.id], "> " + t.path)]["names"], t.name]))[:6]
        for e in lk.inc.get(s.id, ()):
            t = lk.symbols.get(e.src)
            if t is not None and t.path != path and not is_test(t.path):
                out_in["< " + t.path] += 1
                link("< " + t.path, owner[s.id], e)
    used = {x for k in edges for x in k}
    near = [z for z, _ in out_in.most_common(14)]
    if len(top) > MAX_BOXES + 10:
        top = sorted(top, key=lambda s: -sum(1 for k in edges if s.id in k))[:MAX_BOXES + 10]
    nodes = [{"id": s.id, "name": s.name, "kind": s.kind, "role": roles[path], "lines": s.span[2] - s.span[0] + 1, "path": path, "span": s.span, "sid": s.id, "about": first_sentence(s.doc, 140) if s.doc else ""} for s in top]
    if f"{path}::" in used:
        nodes.append({"id": f"{path}::", "name": "top of the file", "kind": "module", "role": roles[path], "lines": 0, "path": path, "span": None, "sid": "", "about": "Code that runs when the file is loaded."})
    nodes += [{"id": z, "name": z[2:], "kind": "outside", "role": roles.get(z[2:], "logic"), "lines": 0, "path": z[2:], "span": None, "sid": "", "about": "Used by this file" if z[0] == ">" else "Uses this file"} for z in near]
    ids = {n["id"] for n in nodes}
    return {"level": "file", "folder": path, "nodes": nodes, "hidden": [], "edges": [e for (a, b), e in edges.items() if a in ids and b in ids]}


# --------------------------------------------------------------------------- one function

def say_of(project, d, s) -> str:
    """What a function does, in a sentence: its own comment, or else what the code shows."""
    try:
        return Explainer(project, d).function(s, d.functions.get(s.id))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return first_sentence(s.doc, 260)


def plain_doc(doc) -> str:
    """The comment without the lines that only say who wrote it and since when."""
    return chr(10).join(x for x in doc.splitlines() if not x.strip().startswith(("@author", "@since", "@version", "@see"))).strip()


def short(project, s) -> dict:
    return {"sid": s.id, "name": s.name, "qual": s.qual, "kind": s.kind, "path": s.path, "span": s.span, "at": s.name_span, "role": roles_of(project).get(s.path, "logic")}


def neighbours(project, sid, up=2, down=2, limit=44) -> dict:
    """Who calls this, and what it calls, a few steps out."""
    lk = project.linker
    nodes, edges = {sid: 0}, {}
    more = {}

    def grow(start, table, side, depth):
        level = [start]
        for d in range(1, depth + 1):
            nxt = []
            for x in level:
                es, seen = [], set()
                for e in table.get(x, ()):
                    o = e.dst if side > 0 else e.src
                    if o != x and o in lk.symbols and (e.kind != "ref" or d == 1 and side < 0) and (side > 0 or not is_test(lk.symbols[o].path) or is_test(lk.symbols[sid].path)) and lk.symbols[o].kind != "variable":
                        if o not in seen:
                            seen.add(o)
                            es.append((e, o))
                cap = 14 if d == 1 else 5
                if len(es) > cap:
                    more[x] = more.get(x, 0) + len(es) - cap
                for e, o in es[:cap]:
                    k = (e.src, e.dst)
                    if o not in nodes:
                        if len(nodes) >= limit:
                            more[x] = more.get(x, 0) + 1
                            continue
                        nodes[o] = d * side
                        nxt.append(o)
                    edges.setdefault(k, {"from": e.src, "to": e.dst, "kind": e.kind, "conf": e.conf, "span": e.span, "path": lk.symbols[e.src].path, "name": e.name})
            level = nxt
    grow(sid, lk.inc, -1, up)
    grow(sid, lk.out, 1, down)
    out = []
    for n, d in nodes.items():
        s = lk.symbols[n]
        x = short(project, s)
        if s.kind == "module":
            x["name"] = posixpath.basename(s.path)
        out.append({**x, "id": n, "depth": d, "about": first_sentence(s.doc, 120), "more": more.get(n, 0)})
    libs = sorted({e for e in lk.external.get(sid, ())})
    return {"root": sid, "nodes": out, "edges": list(edges.values()), "libraries": libs[:30]}


def signature(s, lang, doc=None) -> str:
    def written(span):                           # a default value as the code writes it
        if not isinstance(span, (tuple, list)) or doc is None or not span[0] or span[2] > len(doc.lines):
            return "…"
        ls = doc.lines[span[0] - 1:span[2]]
        t = " ".join((ls[0][span[1]:span[3]] if len(ls) == 1 else " ".join([ls[0][span[1]:], *ls[1:-1], ls[-1][:span[3]]])).split())
        return t if len(t) <= 30 else t[:29] + "…"
    if lang in ("go", "rust"):                   # as it is written there
        ps = [p[0] if lang == "rust" and p[3] == "self" else f"{p[0]} {p[1]}".strip() if lang == "go" else f"{p[0]}: {p[1]}" if p[1] else p[0] for p in s.params if lang == "rust" or p[3] != "self"]
        return f"({', '.join(ps)})" + (f" {'-> ' if lang == 'rust' else ''}{s.returns}" if s.returns else "")
    ps = []
    for p in s.params:
        n, t, d, k = (list(p) + ["", None, ""])[:4]
        star = {"star": "*", "kwstar": "**", "rest": "..."}.get(k, "")
        ps.append(f"{star}{n}" + (f": {t}" if t else "") + (f" = {written(d)}" if d else ""))
    return f"({', '.join(ps)})" + (f" -> {s.returns}" if s.returns else "")


def fields_of(project, d, cls, info) -> list:
    """What an object of this class holds: declared in the class body, or set as self.x in its methods."""
    rows, x = {}, Explainer(project, d) if d is not None else None

    def put(name, span, type_, value):
        if name in info.fields and name not in rows:
            rows[name] = {"name": name, "span": span, "type": type_ or "", "value": x.src(value.span, 90) if value is not None else ""}
    for n in ir.walk(cls) if isinstance(cls, ir.Class) else ():
        if isinstance(n, ir.Assign):
            for t in n.targets:
                if isinstance(t, ir.Attr) and isinstance(t.obj, ir.Name) and t.obj.id in ("self", "this"):
                    put(t.name, t.span, n.type, n.value)
                elif any(n is x for x in cls.body):
                    for m in ir.target_names(t):
                        put(m.id, m.span, n.type, n.value)
    return list(rows.values()) + [{"name": f, "span": None, "type": "", "value": ""} for f in info.fields if f not in rows]


SHOWN = 300                                                  # users (or used parts) sent to a page; counts are of all of them


def about_symbol(project, sid) -> dict | None:
    """The card for one function or class."""
    lk = project.linker
    s = lk.symbols.get(sid)
    if s is None:
        return None
    d, fn = project.function(sid)
    say = ""
    concepts = []
    if fn is not None:
        say = say_of(project, d, s)
        concepts = [{**card(c), "span": sp} for c, sp in detect(project, d, s, fn)]

    def side(table, get, key=None):
        out, seen = [], {}
        for e in table.get(key or sid, ()):
            o = lk.symbols.get(get(e))
            if o is None:
                continue
            if o.id in seen:
                x = seen[o.id]
                x["times"] += 1
                if x["how"] == "ref" and e.kind != "ref":          # calls or makes it as well as naming it: say the stronger
                    x.update(how=e.kind, conf=e.conf, use={"path": lk.symbols[e.src].path, "span": e.span})
                continue
            x = seen[o.id] = {**short(project, o), "how": e.kind, "conf": e.conf, "use": {"path": lk.symbols[e.src].path, "span": e.span}, "times": 1, "test": is_test(o.path)}
            if o.kind == "module":
                x["name"] = posixpath.basename(o.path)
            out.append(x)
        return out
    out = {**short(project, s), "doc": plain_doc(s.doc)[:3000], "say": say, "signature": signature(s, s.lang, d) if s.kind in ("function", "method", "component", "hook") else "", "async": s.is_async, "decorators": s.decorators[:6], "lines": s.span[2] - s.span[0] + 1, "hash": s.hash,
           "params": [{"name": p[0], "type": p[1] if len(p) > 1 else ""} for p in s.params], "returns": s.returns, "callers": side(lk.inc, lambda e: e.src), "callees": side(lk.out, lambda e: e.dst), "libraries": sorted(lk.external.get(sid, ()))[:30],
           "concepts": concepts, "routes": [{"id": i, "method": r.method, "path": r.path} for i, r in enumerate(project.web.routes) if r.handler == sid], "owner": short(project, lk.symbols[s.cls]) if s.cls in lk.symbols else None}
    for cal in out["callees"]:
        impls = lk.dispatch_targets(cal["sid"])
        if impls:
            cal["impls"] = [short(project, lk.symbols[m]) for m in impls[:8]]
    if s.kind == "method" and s.cls in lk.classes:
        above_cls = [a for a in [*lk.ancestors(s.cls), *(a for a, fit in lk.fits.items() if s.cls in fit)] if a in lk.classes]
        overrides = [short(project, lk.symbols[m]) for a in dict.fromkeys(above_cls) if (m := lk.classes[a].members.get(s.name)) in lk.symbols and m != sid]
        if overrides:
            out["overrides"] = overrides[:16]
    implementations = [short(project, lk.symbols[m]) for m in lk.dispatch_targets(sid)]
    if implementations:
        out["implementations"] = implementations[:30]
    c = lk.classes.get(sid)
    if c is not None:
        out["members"] = [{**short(project, lk.symbols[m]), "say": say_of(project, d, lk.symbols[m]), "decorators": lk.symbols[m].decorators[:4]} for m in c.members.values() if m in lk.symbols]
        out["fields"] = fields_of(project, d, fn, c)[:60]
        above = lk.ancestors(sid)
        above += [a for a, fit in lk.fits.items() if sid in fit and a not in above]               # go: having the methods is enough
        out["bases"] = [short(project, lk.symbols[a]) if a in lk.symbols else {"name": a.split(".")[-1], "sid": "", "qual": a} for a in above][:12]
        kids = [k for k in dict.fromkeys([*(k for k in lk.classes if k != sid and sid in lk.ancestors(k)), *lk.fits.get(sid, ())]) if k in lk.symbols]
        out["children"] = [short(project, lk.symbols[k]) for k in kids][:30]
        ctor = c.members.get("__init__") or c.members.get("constructor") or c.members.get(s.name)
        inside = lambda o: o.id == sid or o.path == s.path and o.span[:2] >= s.span[:2] and o.span[2:] <= s.span[2:]   # its own code
        if ctor in lk.symbols and ctor != sid:          # `Row(1)` links to Row.__init__: whoever makes a Row uses Row
            known = {x["sid"] for x in out["callers"]}
            for x in side(lk.inc, lambda e: e.src, ctor):
                if x["sid"] not in known and not inside(lk.symbols[x["sid"]]):
                    out["callers"].append(x)
        known = {x["sid"] for x in out["callers"]}
        for m in c.members.values():                     # Factory.make(): using a part of a class from outside uses the class
            if m == ctor or m not in lk.symbols:
                continue
            for x in side(lk.inc, lambda e: e.src, m):
                if x["sid"] not in known and not inside(lk.symbols[x["sid"]]):
                    out["callers"].append({**x, "how": "part", "part": lk.symbols[m].name})
                    known.add(x["sid"])
        known = {x["sid"] for x in out["callers"]}
        for k in kids:                                   # built on it: a use as well, even with no line that calls it
            o = lk.symbols[k]
            if k not in known:
                out["callers"].append({**short(project, o), "how": "base", "conf": 2, "use": {"path": o.path, "span": o.name_span},
                                       "times": 1, "test": is_test(o.path)})
        f = project.facts.get(s.path)
        if s.lang == "c" and s.kind in ("struct", "enum") and f is not None:   # `struct { ... } jobs[8];`: jobs is made in its shape
            known = {x["sid"] for x in out["callers"]}
            for v in f.symbols:
                if v.kind == "variable" and v.id not in known and v.span[:2] <= s.span[:2] and v.span[2:] >= s.span[2:]:
                    out["callers"].append({**short(project, v), "how": "shape", "conf": 2, "use": {"path": v.path, "span": v.name_span},
                                           "times": 1, "test": is_test(v.path)})
    for k in ("callers", "callees"):                    # counted whole, sent in part
        out[k + "_all"], out[k + "_files"] = len(out[k]), len({x["path"] for x in out[k]})
        out[k] = out[k][:SHOWN]
    if s.kind not in ("function", "method", "component", "hook", "module"):
        macro = s.lang == "c" and s.kind == "variable" and d is not None and 0 < s.span[0] <= len(d.lines) \
            and d.lines[s.span[0] - 1].lstrip().startswith("#")
        out["signature"] = out["signature"] or (macro_value(d, s) if macro else defined_as(d, s))
        if not out["signature"] and s.lang == "c" and s.kind == "type" and d is not None and 0 < s.name_span[0] <= len(d.lines):
            m = re.search(r"\btypedef\s+([^()]+?)\s*$", d.lines[s.name_span[0] - 1][:s.name_span[1]])
            out["signature"] = f" = {m.group(1)}" if m else ""             # typedef struct bag holder: holder = struct bag
        f = project.facts.get(s.path)
        out["say"] = out["say"] or about_thing(s, out, None if f is None or f.lang not in ("javascript", "typescript") else s.name in f.exports, macro)
    return out


def defined_as(d, s) -> str:
    """What follows the name where a value or a type is defined, on one line: ` = "x"`, `: Shape = {…}`, `<T> = …`."""
    sp = s.name_span
    if d is None or not sp or len(sp) < 4 or not 0 < sp[2] <= len(d.lines):
        return ""
    end = min(s.span[2], sp[2] + 6, len(d.lines))
    text = re.sub(r"\s+", " ", " ".join([d.lines[sp[2] - 1][sp[3]:], *d.lines[sp[2]:end]])).strip().rstrip(";,").strip()
    if not text.startswith(("=", ":", "<")) or text.startswith("::"):
        return ""
    return (" " if text[0] == "=" else "") + (text if len(text) <= 100 else text[:99].rstrip() + "…")


def macro_value(d, s) -> str:
    """C `#define LIMIT 64`: what the name stands for, ` 64`, with lines that end in a backslash joined on."""
    sp = s.name_span
    if not sp or len(sp) < 4 or not 0 < sp[2] <= len(d.lines):
        return ""
    parts, i = [d.lines[sp[2] - 1][sp[3]:]], sp[2]
    while parts[-1].rstrip().endswith("\\") and i < len(d.lines) and len(parts) < 6:
        parts[-1] = parts[-1].rstrip()[:-1]
        parts.append(d.lines[i])
        i += 1
    text = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return " " + (text if len(text) <= 100 else text[:99].rstrip() + "…") if text else ""


def about_thing(s, out, exported=None, macro=False) -> str:
    """A sentence for something that is not a function: what kind of thing it is, then how much of the code uses it."""
    def n(k, one, many=""):
        return f"{k} {one if k == 1 else many or one + 's'}"
    fields, members, name = len(out.get("fields") or ()), len(out.get("members") or ()), f"`{s.name}`"
    if macro and not out.get("signature") and s.path.endswith((".h", ".hpp")) and re.search(r"(_H|_HPP|_INCLUDED)_*$", s.name):
        return "A marker the header sets so the compiler reads it only once, however many files include it."
    if s.kind == "variable" and macro:
        v = (out.get("signature") or "").strip().replace("`", "'")
        head = f"A #define: before the code is compiled, each place that writes {name} gets `{v}` instead." if v else \
            f"A #define with no value: the code asks whether {name} is set (`#ifdef {s.name}`) to choose what gets compiled."
    elif s.kind == "variable":
        head = f"An object kept under one name, holding {n(members, 'function')}." if members else \
            "A value kept under one name at the top of its file" + (", which other files can import." if exported else ", for the code in that file." if exported is False else ".")
    elif s.kind == "interface":
        head = f"A data shape: what an object must have to be used as a {name}" + (f", {n(fields, 'field')} in all." if fields else ".")
    elif s.kind == "type":
        head = f"A data shape with {n(fields, 'field')}." if fields else f"Another name for a type, so the code can write {name} instead of spelling the type out."
    elif s.kind == "enum":
        head = f"A fixed list of {n(fields, 'choice')}." if fields else "A fixed list of choices."
    elif s.kind == "struct":
        head = f"A data shape with {n(fields, 'field')}." if fields else "A data shape."
    elif s.kind == "class":
        head = f"A class: {n(members, 'thing')} it can do" + (f", and {n(fields, 'value')} it keeps." if fields else ".")
    else:
        return ""
    users = out.get("callers_all", len(out.get("callers") or []))
    files = out.get("callers_files", len({u.get("path") for u in out.get("callers") or []}))
    if not users:
        return head + " Nothing else in this repository uses it."
    return head + f" {n(users, 'part')} of the code {'uses' if users == 1 else 'use'} it, in {n(files, 'file')}."


# --------------------------------------------------------------------------------- search

def score(name: str, q: str) -> int:
    n, l = name.lower(), q.lower()
    if n == l:
        return 100
    if n.startswith(l):
        return 80 - min(len(n) - len(l), 20)
    humps = "".join(m[0][-1] for m in re.finditer(r"[A-Z]|(?:^|[_\-/.])[a-z0-9]", name)).lower()
    if humps.startswith(l) and len(l) > 1:
        return 60
    i = n.find(l)
    if i >= 0:
        return 50 - min(i, 20)
    return 0


def search(project, q: str) -> dict:
    q = q.strip()
    if not q:
        return {"symbols": [], "files": []}
    want_path = "/" in q or "." in q
    syms = []
    for s in project.linker.symbols.values():
        if s.kind == "module" or s.anonymous:
            continue
        n = score(s.name, q) or (score(s.qual, q) - 10 if "." in q else 0)
        if n > 0:
            n += {"variable": -15, "method": -3}.get(s.kind, 0) - (12 if is_test(s.path) else 0) + min(len(project.linker.inc.get(s.id, ())), 10) * 0.5
            syms.append((n, s))
    syms.sort(key=lambda x: (-x[0], x[1].path))
    files = []
    for p, _ in project.files:
        n = max(score(posixpath.basename(p), q), score(p, q) if want_path else 0)
        if n > 0:
            files.append((n - p.count("/") - (10 if is_test(p) else 0), p))
    files.sort(key=lambda x: (-x[0], x[1]))
    return {"symbols": [short(project, s) for _, s in syms[:30]], "files": [{"path": p, "role": roles_of(project).get(p, "")} for _, p in files[:12]]}


def grep(project, q: str, limit=200) -> list:
    """Plain text search through the source files."""
    q = q.strip()
    if len(q) < 2:
        return []
    out, low, read = [], q.lower(), 0
    for p, size in project.files:
        if size > 400_000 or not ingest.language(p) or ingest.SECRET.search(p) or ingest.GENERATED.search(p) or p.endswith(".json") and size > 60_000:
            continue
        read += size
        if read > 60_000_000:
            break
        try:
            text = ingest.read_source(project.root, p)
        except OSError:
            continue
        if low not in text.lower():
            continue
        for i, ln in enumerate(text.split("\n")):
            c = ln.lower().find(low)
            if c >= 0:
                a = max(0, c - 60)
                out.append({"path": p, "line": i + 1, "col": c, "text": ("…" if a else "") + ln[a:a + 180].strip("\t"), "at": c - a + (1 if a else 0)})
                if len(out) >= limit:
                    return out
    return out
