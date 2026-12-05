"""The layers of a repository: its parts stacked so that each one uses only the parts below it.

A map of folders shows where the code is kept; this shows how it is built. Each part (a folder, a file, or in a
repository of one or two files, a top-level function or class) is placed by what it uses: the parts that use nothing
else here are the base, at the bottom; every other part sits one layer above the highest part it uses; the parts
nothing uses are the ways in, on top. Arrows point down, at what is used. Parts that use each other (a cycle) share a
layer, and are named, since a cycle is where the design folds back on itself and the two have to be learned together.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict

from .graph import about_file, about_folder, file_edges, roles_of
from .tour import is_test

MOST = 24           # parts in the picture: enough to show the design, few enough to take in at once
FEWEST = 6          # a picture of fewer parts opens its biggest folder
LEFT_OUT = ("test", "config")
SYMBOL_KINDS = ("function", "class", "struct", "component", "interface", "enum", "type")
FILE_NAME = re.compile(r"\.(js|mjs|ts|py|css|html?)$")
PLAIN = {"default", "__init__", "constructor", "new", "init", "__call__"}     # names every part hands out: they say nothing about this one


def code_files(p) -> list:
    roles = roles_of(p)
    return sorted(f for f in p.facts if roles.get(f) not in LEFT_OUT and not is_test(f) and (p.facts[f].loc > 0 or f.endswith((".html", ".htm"))))


def group(files) -> dict:
    """file -> the part it belongs to. Every part starts as a top folder (or a file at the top), and the biggest folders
    are opened in place while the picture stays small, so a repository kept in one `src/` still shows its insides."""
    unit = {f: f.split("/")[0] for f in files}

    def opened(u):
        return {f: (u + "/" + f[len(u) + 1:].split("/")[0]) if unit[f] == u else unit[f] for f in files}
    tried = set()
    while True:
        sizes = Counter(unit.values())
        folders = {u for f, u in unit.items() if f != u}
        shut = sorted((u for u in folders if u not in tried), key=lambda u: (-sizes[u], u))
        if not shut:
            return unit
        u = shut[0]
        tried.add(u)
        new = opened(u)
        n = len(set(new.values()))
        if n <= MOST or len(sizes) < FEWEST and n <= MOST * 1.5:
            unit = new


def tarjan(nodes, out) -> list:
    """Strongly connected components, each a list: parts that can reach each other by following uses."""
    index, low, on, stack, comps, n = {}, {}, set(), [], [], 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(out.get(root, ())))]
        index[root] = low[root] = n
        n += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = n
                    n += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(out.get(w, ()))))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    comps.append(comp)
    return comps


class Layers:
    def __init__(self, p):
        self.p, self.lk = p, p.linker
        self.files = code_files(p)
        got = self.symbol_parts() if len(self.files) <= 2 else None
        self.by_symbol = got is not None
        self.parts, self.edges = got or self.file_parts()
        if not self.edges and not self.by_symbol and len(self.files) <= 8:     # small files that never use each other: their functions may
            got = self.symbol_parts()
            if got and got[1]:
                self.by_symbol, (self.parts, self.edges) = True, got

    # ------------------------------------------------------------------ the parts and what ties them

    def file_parts(self):
        unit = group(self.files)
        parts = defaultdict(list)
        for f, u in unit.items():
            parts[u].append(f)
        edges = defaultdict(Counter)
        for (a, b), names in file_edges(self.p).items():
            if a not in unit or b not in unit:
                continue
            for n, c in names.items():
                to = b
                if posixpath.basename(b) == "__init__.py":    # `from . import ingest` uses ingest.py, not the package's __init__.py
                    pkg = posixpath.dirname(b)
                    to = next((t for t in (posixpath.join(pkg, n + ".py"), posixpath.join(pkg, n, "__init__.py")) if t in unit), b)
                if unit[a] != unit[to]:
                    edges[(unit[a], unit[to])][n] += c
        return dict(parts), dict(edges)

    def top(self, sid):
        """The top-level function or class a symbol is written in."""
        s = self.lk.symbols.get(sid)
        while s is not None and (s.parent or s.cls) and (s.parent or s.cls) in self.lk.symbols:
            s = self.lk.symbols[s.parent or s.cls]
        return s

    def symbol_parts(self):
        """A repository of one or two files: its top-level functions and classes are the parts."""
        keep = {s.id: s for s in self.lk.symbols.values() if s.path in self.files and not s.parent and not s.cls and not s.anonymous and s.kind in SYMBOL_KINDS}
        if len(keep) < 3:
            return None
        edges = defaultdict(Counter)
        for src, es in self.lk.out.items():
            a = self.top(src)
            if a is None or a.id not in keep:
                continue
            for e in es:
                b = self.top(e.dst)
                if b is not None and b.id in keep and b.id != a.id and e.conf > 0:
                    edges[(a.id, b.id)][self.lk.symbols[e.dst].name] += 1
        return {sid: [s.path] for sid in keep for s in [keep[sid]]}, dict(edges)

    # -------------------------------------------------------------------- the stack

    def stack(self):
        out = defaultdict(set)
        for a, b in self.edges:
            out[a].add(b)
        joined = {x for e in self.edges for x in e}
        alone = sorted(u for u in self.parts if u not in joined)
        nodes = sorted(u for u in self.parts if u in joined)
        comps = tarjan(nodes, out)
        comp_of = {u: i for i, c in enumerate(comps) for u in c}
        cout = defaultdict(set)
        cin = defaultdict(set)
        for a, b in self.edges:
            if comp_of[a] != comp_of[b]:
                cout[comp_of[a]].add(comp_of[b])
                cin[comp_of[b]].add(comp_of[a])
        height = {}
        for i in range(len(comps)):                       # tarjan lists a component after every component it reaches
            height[i] = 1 + max((height[j] for j in cout[i]), default=-1)
        tops = max(height.values(), default=0)
        for i in height:                                  # nothing uses it: a way in, drawn on top
            if not cin[i] and cout[i]:
                height[i] = tops
        return comps, comp_of, height, alone

    # ------------------------------------------------------------------- in words

    def name(self, u) -> str:
        if self.by_symbol:
            s = self.lk.symbols[u]
            many = len({x[0] for x in self.parts.values()}) > 1
            return f"{posixpath.basename(s.path)}: {s.qual or s.name}" if many else s.qual or s.name
        return u

    def about(self, u) -> str:
        if self.by_symbol:
            s = self.lk.symbols[u]
            from .explain import first_sentence
            return first_sentence(s.doc, 160) if s.doc else ""
        fs = self.parts[u]
        try:
            return about_file(self.p, u) if u in self.p.facts else about_folder(self.p, u, fs)
        except (IndexError, AttributeError):
            return ""

    def doors(self) -> dict:
        try:
            from .walk import Walk
            ds = self.p.once("doors", lambda: Walk(self.p).doors)
        except Exception:                                 # the ways in are extra: the layers stand without them
            return {}
        out = defaultdict(list)
        for d in ds:
            for u, fs in self.parts.items():
                if (d["sid"] == u) if self.by_symbol else (d["path"] in fs):
                    out[u].append({"name": d["name"], "why": d["why"], "kind": d.get("kind", ""), "sid": d["sid"], "path": d["path"]})
        return out

    def to_json(self) -> dict:
        comps, comp_of, height, alone = self.stack()
        roles = roles_of(self.p)
        doors = self.doors()
        users, used = defaultdict(set), defaultdict(set)
        given = defaultdict(Counter)
        for (a, b), names in self.edges.items():
            users[b].add(a)
            used[a].add(b)
            given[b].update(names)
        tops = max(height.values(), default=0)
        layers = []
        for h in range(tops, -1, -1):
            ids = sorted((u for c, hh in height.items() if hh == h for u in comps[c]), key=lambda u: (-len(users[u]), u))
            if not ids:
                continue
            if h == tops and tops > 0 and all(not users[u] for u in ids):
                title, say = "Ways in", "Nothing else here uses these: they are where the program is entered (a page, a script, a server, a command), what a library hands to the programs that use it, or code nothing calls yet."
            elif h == 0:
                title, say = "The base", "These use nothing else in the repository. Everything above is built on them, so they are the easiest place to begin."
            else:
                title, say = f"Layer {h + 1}", "Each part here uses something in a layer below it, and is used by a layer above."
            layers.append({"title": title, "say": say, "parts": ids})
        parts = []
        for u, fs in self.parts.items():
            langs = Counter(self.p.facts[f].lang for f in fs)
            s = self.lk.symbols.get(u) if self.by_symbol else None
            parts.append({"id": u, "name": self.name(u), "kind": (s.kind if s else "file" if u in self.p.facts else "folder"), "path": s.path if s else (u if u in self.p.facts else ""),
                          "span": s.span if s else None, "files": len(fs), "lines": (s.span[2] - s.span[0] + 1) if s else sum(self.p.facts[f].loc for f in fs),
                          "langs": [l for l, _ in langs.most_common(3)], "role": Counter("page" if f.endswith((".html", ".htm")) else roles.get(f, "logic") for f in fs).most_common(1)[0][0],
                          "about": self.about(u), "doors": doors.get(u, [])[:4], "hands": [] if self.by_symbol else [n for n, _ in given[u].most_common(9) if n not in PLAIN and not FILE_NAME.search(n)][:6],
                          "users": len(users[u]), "uses": len(used[u]), "alone": u in alone})
        edges = [{"from": a, "to": b, "n": sum(c.values()), "names": [k for k, _ in c.most_common(10) if k not in PLAIN][:8], "more": max(0, len(c) - 8),
                  "loop": comp_of.get(a) == comp_of.get(b)} for (a, b), c in self.edges.items()]
        loops = [sorted(c, key=self.name) for c in comps if len(c) > 1]
        islands = self.islands()
        return {"by": "symbol" if self.by_symbol else "file", "layers": layers, "parts": parts, "edges": edges, "alone": alone,
                "loops": loops, "islands": islands, "notes": self.notes(layers, loops, users, islands)}

    def islands(self) -> list:
        """Groups of parts with no use between them at all: often two programs that talk over the network, a message or a file."""
        near = defaultdict(set)
        for a, b in self.edges:
            near[a].add(b)
            near[b].add(a)
        seen, out = set(), []
        for u in sorted(near):
            if u in seen:
                continue
            todo, got = [u], []
            seen.add(u)
            while todo:
                x = todo.pop()
                got.append(x)
                for y in near[x]:
                    if y not in seen:
                        seen.add(y)
                        todo.append(y)
            out.append(sorted(got))
        out.sort(key=len, reverse=True)
        return out if len(out) > 1 else []

    def notes(self, layers, loops, users, islands) -> list:
        out = []
        n = sum(len(l["parts"]) for l in layers)
        if not n:
            return ["No part of this repository uses another in a way CodeLens can see, so there is nothing to stack. The Map and the files still show every part."]
        what = "top-level functions and classes" if self.by_symbol else "parts"
        out.append(f"{n} {what} in {len(layers)} layer{'s' if len(layers) != 1 else ''}. Arrows point down, at what is used: to learn it, begin at the base and go up; to see what it does, begin at the top.")
        busy = max(users, key=lambda u: (len(users[u]), u), default=None)
        if busy is not None and len(users[busy]) >= 3:
            out.append(f"`{self.name(busy)}` is used by more parts than any other ({len(users[busy])}): a change there reaches the most code.")
        for c in loops[:3]:
            names = [f"`{self.name(u)}`" for u in c]
            said = " and ".join(names) if len(names) == 2 else ", ".join(names[:-1]) + f" and {names[-1]}"
            out.append(f"{said} use each other, so they share a layer and are easiest to learn together.")
        if islands:
            small = [i for i in islands[1:] if len(i) > 1]
            out.append(f"The parts form {len(islands)} groups that never use each other in the code{': the smaller ones are ' + '; '.join(', '.join(f'`{self.name(u)}`' for u in i[:4]) for i in small[:3]) if small else ''}. "
                       "Separate groups are often separate programs: a page and a server, or a tool beside the main code. They may still talk, over the network, through messages or through files, in ways the code does not show as calls.")
        return out


def layers(p) -> dict:
    return p.once("layers", lambda: Layers(p).to_json())
