"""Features: what the program does, each traced from the screen a person uses down to the request it sends.

A newcomer asked to change a feature needs four places: where it is shown, the function that does the work, the address it
asks the server, and the tests that would notice a mistake. The linker already knows every request a function sends
(routes.py) and every call between functions; this walks up from each request to the first part of the screen that sets
it going, and groups the requests by what they ask for (`/transcripts/...`, `/target-lists/...`).

Everything is found, not guessed: a feature is a group of real requests, its screens are real callers, its tests are real
importers. Where the walk up finds no screen (a script, a timer, a server handler) the feature says so.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .tour import is_test

HOLE = re.compile(r"\{[^}]*\}")
UI = re.compile(r"(^|/)(app|pages|screens?|sheets?|overlays?|components?|views?|routes?|ui)/", re.I)
# a function put under a name on an object (`service.directory = (q) => searchDirectory(q)`, `handlers.save = save`): the
# object is then called by that name somewhere the linker cannot follow (`SERVICE.directory(query)`). A factory counts too:
# `service.insightSave = insightSaver(client)` puts what insightSaver makes under insightSave.
PUT = re.compile(r"\b(\w+)\.(\w+)\s*=\s*(?:async\s*)?(?:(?:\([^()]*\)|\w+)\s*=>\s*(?:await\s+)?(?:\w+\.)*(\w+)\s*\(|(\w+)\s*\(|(\w+)\s*[;,\n])")
UP_DEPTH = 10
MAX_FEATURES = 80                       # enough that a search finds the one you want; the filter box narrows them


def shape(url: str) -> str:
    """`/transcripts/{id}/audio-url` -> `/transcripts/:id/audio-url`; a full address keeps its host."""
    u = HOLE.sub(":x", url or "").split("?")[0]
    u = re.sub(r"(:x)+", ":x", u)
    return u or "(an address worked out while it runs)"


LOCAL = re.compile(r"^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|:x)(:[\w:]+)?$", re.I)


def resource(url: str) -> str:
    """What a request asks for: the first real part of its path, or the host of a full address."""
    u = shape(url)
    m = re.match(r"https?://([^/]+)", u)
    if m and not LOCAL.match(m[1]):
        return m[1]
    if m:                                                  # the project's own server run on this machine: group by path
        u = u[m.end():]
    parts = [x for x in u.split("/") if x and x != ":x" and x.lower() not in ("api", "v1", "v2", "v3")]
    return parts[0] if parts else "(dynamic)"


def words(name: str) -> str:
    return re.sub(r"[-_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)).strip().lower()


class Features:
    def __init__(self, p):
        self.p, self.lk = p, p.linker
        self.syms = self.lk.symbols
        self.users_of = defaultdict(set)
        for a, imps in self.lk.file_imports.items():
            for b in imps:
                if b in p.facts and b != a:
                    self.users_of[b].add(a)

    def is_ui(self, s) -> bool:
        f = self.p.facts.get(s.path)
        return bool(f and not is_test(s.path) and (s.kind == "component" or (f.jsx and UI.search(s.path))))

    def owner(self, sid):
        """The named function a person looks for (an anonymous callback belongs to the function around it)."""
        s = self.syms.get(sid)
        while s is not None and (s.anonymous or s.kind == "module") and s.parent in self.syms:
            s = self.syms[s.parent]
        return s

    def screens(self, sid) -> list:
        """Walking up the callers from `sid`: the first screen parts reached on each road, nearest first."""
        seen, edge, found = {sid}, [sid], []
        for depth in range(UP_DEPTH):
            nxt = []
            for x in edge:
                for e in self.lk.inc.get(x, ()):
                    if e.conf <= 0 or e.src in seen:
                        continue
                    seen.add(e.src)
                    s = self.owner(e.src)
                    if s is not None and self.is_ui(s):
                        found.append((depth, s))
                    else:
                        nxt.append(e.src)
                        # a callback's parent is how it is reached too (a hook's effect, a handler made inside a component)
                        o = self.syms.get(e.src)
                        if o is not None and o.parent and o.parent not in seen:
                            seen.add(o.parent)
                            nxt.append(o.parent)
            edge = nxt
            if len(found) >= 6 or not edge:
                break
        out, have = [], set()
        for _, s in found:
            if s.id not in have:
                have.add(s.id)
                out.append(s)
        return out

    def tests(self, path) -> list:
        """Tests that reach the file, its own first: a test named after it, then those importing it directly, then the rest.
        A test that imports half the repository (an audit of everything) says nothing about this file, so it goes last."""
        stem = path.rsplit("/", 1)[-1].split(".")[0].lower()
        seen, edge, found = {path}, [path], []
        for depth in range(3):
            nxt = []
            for f in edge:
                for u in self.users_of.get(f, ()):
                    if u not in seen:
                        seen.add(u)
                        (found if is_test(u) else nxt).append((depth, u))
                        if not is_test(u):
                            nxt[-1] = u
            edge = [x for x in nxt if isinstance(x, str)]
        wide = lambda t: len(self.lk.file_imports.get(t, {}))
        found.sort(key=lambda x: (stem not in x[1].lower(), x[0], wide(x[1]), x[1]))
        return [t for _, t in found][:4]

    def by_imports(self, path) -> list:
        """Where calls cannot be followed (a function handed on in an object or returned by a hook), the screens that bring the
        file in, nearest first. Less exact than a caller: said so on the page."""
        seen, edge = {path}, [path]
        for _ in range(4):
            nxt, ui = [], []
            for f in edge:
                for u in sorted(self.users_of.get(f, ())):
                    if u in seen or is_test(u):
                        continue
                    seen.add(u)
                    fa = self.p.facts.get(u)
                    (ui if fa and fa.jsx and UI.search(u) else nxt).append(u)
            if ui:
                return ui[:3]
            edge = nxt
        return []

    def answered_by(self, c) -> dict:
        """The server code that answers a request, when this repository holds it: {"route": "/api/x", "handler", "hpath", "hline"}."""
        i = c.get("route")
        if i is None or i >= len(self.p.web.routes):
            return {}
        rt = self.p.web.routes[i]
        # a match that shares no fixed word with the address is a guess (a proxy rule, a catch-all): say nothing rather than mislead
        word = lambda u: {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", re.sub(r"\{[^}]*\}|:\w+", "", u))} - {"api", "http", "https"}
        if not (word(c.get("url", "")) & word(rt.path)):
            return {}
        h = self.lk.symbols.get(rt.handler)
        return {"route": rt.path, "handler": h.name if h else "", "hsid": rt.handler, "hpath": rt.file, "hline": rt.span[0] if rt.span else 0}

    def text(self, path) -> str:
        """A file's text, read from disk once per run (the bridge search reads every file for every name)."""
        cache = self.__dict__.setdefault("_texts", {})
        if path not in cache:
            from .course import read_text
            cache[path] = read_text(self.p, path)
        return cache[path]

    def bridges(self) -> dict:
        """function name -> [(object, name, path, line)]: where each function is put under a name on an object."""
        if hasattr(self, "_bridges"):
            return self._bridges
        from .course import read_text
        out = defaultdict(list)
        for path in self.p.facts:
            if is_test(path):
                continue
            text = self.text(path)
            if "=" not in text:
                continue
            for m in PUT.finditer(text):
                fn = m[3] or m[4] or m[5]
                if fn and fn != m[2] and fn not in ("true", "false", "null", "undefined", "this"):
                    out[fn].append((m[1], m[2], path, text.count("\n", 0, m.start()) + 1))
        self._bridges = out
        return out

    def called_as(self, fname) -> list:
        """Where a function is called by the name it was put under: [{via, path, line, fn, source}], nearest to a screen first."""
        from .course import generated, read_text
        from .glance import glance
        glance(self.p)
        g = self.p.once("glance_obj", lambda: None)
        gen = generated(self.p)
        out = []
        for obj, prop, put_path, put_line in self.bridges().get(fname, [])[:3]:
            call = re.compile(r"\.\s*" + re.escape(prop) + r"\s*(?:\?\.)?\s*\(")
            for path in self.p.facts:
                if is_test(path):
                    continue
                text = self.text(path)
                if prop not in text:
                    continue
                for m in call.finditer(text):
                    line = text.count("\n", 0, m.start()) + 1
                    if path == put_path and abs(line - put_line) <= 1:
                        continue
                    s = g.at(path, line) if g is not None else None
                    row = {"via": f"{obj}.{prop}", "to": fname, "path": path, "line": line, "fn": s.name if s else "", "sid": s.id if s else "", "set": f"{put_path}:{put_line}"}
                    if path in gen:                       # a tool wrote it: point at the same line in its source too
                        code = text.splitlines()[line - 1].strip()
                        for src in gen[path]["from"]:
                            st = self.text(src)
                            at = st.find(code[:120]) if len(code) > 12 else -1
                            if at >= 0:
                                row["source"] = f"{src}:{st.count(chr(10), 0, at) + 1}"
                                break
                    out.append(row)
        # a line of a tool's source shown on its own and again as the source of the file the tool wrote: keep the second
        covered = {r["source"] for r in out if r.get("source")}
        out = [r for r in out if f"{r['path']}:{r['line']}" not in covered][:4]
        for r in out:
            r["shown"] = self.named_in_screens(r["fn"], r["path"]) if r["fn"] else []
        return out

    HAND = re.compile(r"\b(\w{4,})\s*:\s*(?:async\s*)?(?:\([^()]*\)|\w+)\s*=>\s*(?:this\.)?(\w+)\s*\(")

    def handed(self, path) -> dict:
        """function -> keys it is handed out under in one file, read once."""
        cache = self.__dict__.setdefault("_handed", {})
        if path not in cache:
            m = defaultdict(set)
            for key, fn in self.HAND.findall(self.text(path)):
                m[fn].add(key)
            cache[path] = m
        return cache[path]

    GENERIC = {"read", "write", "open", "close", "load", "save", "send", "get", "set", "run", "start", "stop", "init", "main", "update", "render", "handle", "finish", "then"}

    def named_in_screens(self, name, home="") -> list:
        """Screen files that name a function, or the key it is handed out under (`ixSave: () => this.ixSaveAll(id)` in the
        file that has it, then `onPress={m.ixSave}` in a screen): where a person sets it going."""
        if len(name) < 4 or name.lower() in self.GENERIC:
            return []
        from .course import read_text
        names = {name}
        if home:
            names |= {k for k in self.handed(home).get(name, ()) if k.lower() not in self.GENERIC}
        word = re.compile(r"\b(" + "|".join(map(re.escape, sorted(names))) + r")\b")
        out = []
        for path, f in sorted(self.p.facts.items()):
            if f.jsx and UI.search(path) and not is_test(path) and path != home and word.search(self.text(path)):
                out.append(path)
                if len(out) >= 3:
                    break
        return out

    def to_json(self) -> dict:
        groups = defaultdict(list)
        stem = lambda path: path.rsplit("/", 1)[-1].split(".")[0]
        for c in self.p.web.calls:
            if is_test(c.get("path", "")):
                continue
            res = resource(c.get("url", ""))
            # an address built from a value (`{base}/notes`) says what it asks for only with the file that builds it
            groups[stem(c.get("path", "")) if c.get("url", "").startswith("{") and not res.startswith("http") else res].append(c)
        # small groups sent from one file are one feature of that file (`/Autocomplete`, `/autocompletes/orgs` from directory.ts)
        home = {k: Counter(c.get("path", "") for c in v).most_common(1)[0][0] for k, v in groups.items()}
        merged = defaultdict(list)
        for k, v in groups.items():
            small = len({shape(c.get("url", "")) for c in v}) <= 2 and "." not in k
            merged[stem(home[k]) if small else k].extend(v)
        groups = merged
        out = []
        for res, calls in groups.items():
            eps, fns, screens, files = [], {}, Counter(), Counter()
            for c in calls:
                s = self.owner(c.get("sid", "")) or self.syms.get(c.get("sid", ""))
                line = (c.get("span") or [0])[0]
                eps.append({"method": (c.get("method") or "GET").upper(), "url": shape(c.get("url", "")), "fn": s.name if s else "", "sid": s.id if s else c.get("sid", ""),
                            "path": c.get("path", ""), "line": line, **self.answered_by(c)})
                files[c.get("path", "")] += 1
                if s and s.id not in fns:
                    fns[s.id] = s
            for s in fns.values():
                for ui in self.screens(s.id):
                    screens[(ui.id, ui.name, ui.path)] += 1
            # one screen once: a page file and the component it draws are the same place to a person
            seen_paths = set()
            for key in sorted(screens, key=lambda k: -screens[k]):
                if key[2] in seen_paths:
                    del screens[key]
                seen_paths.add(key[2])
            via = []
            if not screens:
                for s in fns.values():
                    via += [v for v in self.called_as(s.name) if v not in via]
                    if len(via) >= 4:
                        break
            loose = [] if screens or via else [f for f in self.by_imports(files.most_common(1)[0][0])] if files else []
            # one line per distinct request
            uniq, seen = [], set()
            for e in sorted(eps, key=lambda e: (e["url"], e["method"])):
                k = (e["method"], e["url"], e["fn"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(e)
            main = files.most_common(1)[0][0] if files else ""
            writes = sum(1 for e in uniq if e["method"] in ("POST", "PUT", "PATCH", "DELETE"))
            out.append({"id": res, "name": words(res.split(".")[0]) if not "." in res else res, "outside": "." in res,
                        "endpoints": uniq[:24], "nendpoints": len(uniq), "writes": writes,
                        "files": [f for f, _ in files.most_common(5)], "main": main,
                        "screens": [{"sid": sid, "name": n, "path": pth} for (sid, n, pth), _ in screens.most_common(6)],
                        "via": via[:4], "loose": loose,
                        "tests": self.tests(main) if main else []})
        # the features a person meets most come first: most requests, then those shown on a screen
        out.sort(key=lambda f: (f["outside"], -f["nendpoints"], f["id"]))
        return {"features": out[:MAX_FEATURES], "count": len(out), "requests": len(self.p.web.calls)}


def features(p) -> dict:
    return p.once("features", lambda: Features(p).to_json())
