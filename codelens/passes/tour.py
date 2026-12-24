"""Where should I start reading? Built from the graph: who is started, who is used most, what depends on what."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from .. import ingest
from .concepts import LIBRARIES
from .explain import Explainer, code, first_sentence, join_and, words

TEST = re.compile(r"(^|/)(tests?|__tests__|__mocks__|__fixtures__|spec|e2e|fixtures?|mocks?|[^/]*testing|testutils?|testdata|testfiles?|integration(-cli)?|[^/]*[-_]tests?)(/|$)|(^|/)(test_[^/]*|[^/]*_test|conftest|[^/]*\.(test|spec|stories))\.\w+$|src/test/", re.I)
CONFIG = re.compile(r"(^|/)([^/]*\.config\.\w+|setup\.py|\.?eslintrc\.\w+|jest\.setup\.\w+|[^/]*\.d\.ts|reportWebVitals\.\w+|setupTests\.\w+)$")
NICE_LANG = {"python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java", "c": "C", "go": "Go", "rust": "Rust"}
EXAMPLE = re.compile(r"(^|/)_?(examples?|demos?|benches|scripts|tools|hack)(/|$)")
# what starts a web server, and what people call it
SERVERS = {"fastapi.FastAPI": "FastAPI", "flask.Flask": "Flask", "express": "express", "fastify": "fastify", "streamlit.title": "Streamlit", "net/http.ListenAndServe": "web",
           "net/http.ListenAndServeTLS": "web", "axum.serve": "axum", "axum.Server.bind": "axum", "actix_web.HttpServer.new": "Actix", "rocket.build": "Rocket", "warp.serve": "warp"}
GO_SERVERS = re.compile(r"github\.com/(gin-gonic/(gin)|labstack/(echo)|gofiber/(fiber)|go-chi/(chi)|gorilla/(mux))(/v\d+)?\.(Default|New|NewRouter|NewMux)$")


def weight(callees: int, callers: int) -> str:
    """Why a function is worth a stop: how much it ties together and how often it is needed."""
    made = f"Ties together {callees} other functions" if callees > 1 else "Builds on one other function" if callees else ""
    used = "is called from one place" if callers == 1 else f"is called from {callers} places" if callers else ""
    said = " and ".join(x for x in (made, used) if x)
    return said[0].upper() + said[1:] + "." if said else ""


def is_test(path):
    return bool(TEST.search(path))


def file_roles(project) -> dict:
    """path -> one word the map can colour by."""
    web, lk, roles = project.web, project.linker, {}
    pages = {p.file for p in web.pages if p.kind == "next"} | {lk.symbols[p.component].path for p in web.pages if p.component in lk.symbols}
    routes = {r.file for r in web.routes}
    models = set()
    for sid in lk.classes:
        if any(a.endswith(("nn.Module", "LightningModule", "keras.Model", "layers.Layer", "MessagePassing")) for a in lk.ancestors(sid)):
            models.add(lk.symbols[sid].path)
    for p, f in project.facts.items():
        kinds = Counter(s.kind for s in f.symbols if s.kind != "module" and not s.parent and not s.cls)
        fns = kinds["function"] + kinds["component"] + kinds["hook"]
        types = kinds["class"] + kinds["interface"] + kinds["type"] + kinds["enum"] + kinds["struct"]
        methods = sum(1 for s in f.symbols if s.kind == "method" and s.role != "constructor")
        roles[p] = ("test" if is_test(p) else "config" if CONFIG.search(p) else "page" if p in pages else "route" if p in routes else "model" if p in models else
                    "component" if f.jsx else "shapes" if types and not fns and methods <= types else "script" if f.has_main or p.endswith(".ipynb") or f.lang in ("go", "rust") and main_of(f) else "logic")
    return roles


def main_of(f):
    if f.lang == "go" and f.package != "main" or f.lang == "rust" and not re.search(r"(^|/)(main\.rs|src/bin/.*\.rs|examples/.*\.rs|build\.rs)$", f.path):
        return None
    return next((s for s in f.symbols if s.name == "main" and s.kind in ("function", "method") and (f.lang == "java" or not s.parent)), None)


def test_only(project, f, m) -> bool:
    """A C `main` kept to try one file on its own: it sits inside `#ifdef SIPHASH_TEST` and is not the program."""
    try:
        lines = ingest.read_source(project.root, f.path).split("\n")[:(m.span or (0,))[0]]
    except (OSError, AttributeError):
        return False
    depth = 0
    for ln in reversed(lines):
        s = ln.strip()
        if re.match(r"#\s*endif", s):
            depth += 1
        elif re.match(r"#\s*if", s):
            if depth == 0:                                   # `#ifndef X_TEST` and `#if !defined(...)` keep it when not testing
                return not re.match(r"#\s*ifndef", s) and "!" not in s and \
                    bool(re.search(r"TEST|BENCH|DEMO|EXAMPLE|STANDALONE|(?<![a-z])MAIN", s, re.I))
            depth -= 1
    return False


def entry_points(project) -> list:
    """[{path, sid, why, kind}] best first."""
    lk, out, seen = project.linker, [], set()

    def add(path, sid, why, kind, score):
        if path not in seen and not is_test(path):
            seen.add(path)
            out.append({"path": path, "sid": sid, "why": why, "kind": kind, "score": score - path.count("/") * 0.4})

    def reach(p):                                            # of several programs in one repository, the one that uses most of it
        return min(len(lk.file_imports.get(p, ())), 12) * 0.15

    for p, f in project.facts.items():
        ext = {e for s in f.symbols for e in lk.external.get(s.id, ())}
        app = next((SERVERS[e] for e in SERVERS if e in ext), None) or next((next(x for x in m.groups()[1:6] if x) for e in ext if (m := GO_SERVERS.search(e))), None)
        if app:
            n = sum(1 for r in project.web.routes if r.file == p)
            m = main_of(f) if f.lang in ("go", "rust") else None
            if f.lang in ("go", "rust") and m is None and not n:
                continue
            add(p, m.id if m else f"{p}::", f"{'starts' if app == 'web' else 'creates'} the {app} server" + (f" and defines {n} of its routes" if n else ""), "server",
                (10 if f.lang not in ("go", "rust") else 9.3 + reach(p) if m else 8.5) - 5 * bool(EXAMPLE.search(p)))
    for scripts in project.manifests.values():
        for path, why in scripts.get("entries", ()) if isinstance(scripts, dict) else ():
            if path in project.facts:
                add(path, f"{path}::", why, "script", 9)
    for p, f in project.facts.items():
        if f.lang in ("c", "java", "go", "rust"):
            m = main_of(f)
            if m and f.lang == "c" and test_only(project, f, m):
                continue
            if m:
                name = p.split("/")[-2] if "/" in p and re.search(r"(^|/)(cmd|bin)/[^/]+/main\.(go|rs)$", p) else p.rsplit("/", 1)[-1][:-3] if re.search(r"(^|/)src/bin/[^/]+\.rs$", p) else ""
                add(p, m.id, f"has `main()`, where the program{' ' + code(name) if name else ''} starts", "main", 9 + (reach(p) if f.lang in ("go", "rust") else 0) - 5 * bool(EXAMPLE.search(p)))
            elif re.search(r"(^|/)src/lib\.rs$", p):
                add(p, f"{p}::", "is the front of the library: it lists everything other programs can use", "library", 8)
            elif f.lang == "go" and f.package != "main" and f.symbols[0].doc and "/" not in p:
                add(p, f"{p}::", f"introduces the package {code(f.package)}", "library", 7.5)
        elif re.search(r"(^|/)(src/)?(index|main|_app)\.(jsx?|tsx?)$", p) and any(e.endswith(("createRoot", "render", "createRoot().render")) for s in f.symbols for e in lk.external.get(s.id, ())):
            add(p, f"{p}::", "puts the React app on the page", "client", 9.5)
        elif re.search(r"(^|/)app/layout\.(jsx?|tsx?)$", p):
            add(p, f"{p}::", "is the frame around every page", "client", 9)
        elif re.search(r"(^|/)src/app/_layout\.(jsx?|tsx?)$|(^|/)app/_layout\.(jsx?|tsx?)$", p):
            add(p, f"{p}::", "is the mobile app's root navigation layout", "client", 9)
        elif f.lang == "python" and re.search(r"^(src/|lib/)?[\w-]+/__init__\.py$", p) and \
                sum(len(v) for q, v in lk.file_imports.get(p, {}).items() if q.startswith(p.rsplit("/", 1)[0] + "/")) >= 2:
            # a package that hands out names from its own modules: the front of a library
            add(p, f"{p}::", "is the front of the library: it hands out what other programs use", "library", 6.5)
        elif f.has_main:
            fan = len({q for q, i in lk.file_imports.items() if p in i})
            add(p, f"{p}::", "is run directly (`if __name__ == \"__main__\"`)", "script", 7 - fan * 0.5 + (2 if re.search(r"(main|app|run|train|demo)", p.split("/")[-1]) else 0) + min(len(lk.file_imports.get(p, ())), 6) * 0.3)
    if not out:
        for pg in sorted((g for g in project.web.pages if g.file in project.facts), key=lambda g: (g.file.count("/"), g.file))[:2]:
            add(pg.file, pg.component or f"{pg.file}::", "is opened directly in a browser as a web page", "client", 6.5)
        htmls = sorted((p for p in project.facts if p.endswith((".html", ".htm")) and not is_test(p)),
                       key=lambda p: (0 if p.rsplit("/", 1)[-1] == "index.html" else 1, p.count("/"), p))
        for p in htmls[:2]:
            add(p, f"{p}::", "is opened directly in a browser as a web page", "client", 6.2)
        nbs = sorted(((p, f) for p, f in project.facts.items() if p.endswith(".ipynb") and not is_test(p)), key=lambda pf: (pf[0].count("/"), -pf[1].loc, pf[0]))
        for p, _ in nbs[:2]:
            add(p, f"{p}::", "a notebook you can read top to bottom", "notebook", 6)
    out.sort(key=lambda e: -e["score"])
    return out


def reading_order(project) -> list:
    """Files so that everything a file imports comes before it (cycles are kept together)."""
    graph = {p: [q for q in i if q in project.facts] for p, i in project.linker.file_imports.items()}
    index, low, stack, on, order, n = {}, {}, [], set(), [], 0
    for root in sorted(graph, key=lambda p: (p.count("/"), p)):
        if root in index:
            continue
        work = [(root, iter(graph[root]))]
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
                    work.append((w, iter(graph.get(w, ()))))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        order.append(w)
                        if w == v:
                            break
    return order


def readme(project):
    for p, _ in sorted(project.files, key=lambda f: f[0].count("/")):
        if re.fullmatch(r"(.*/)?readme(\.(md|txt|rst))?", p, re.I) and p.count("/") <= 1:
            try:
                text = (project.root / p).read_text("utf-8", "replace")[:6000]
            except OSError:
                continue
            para = []
            for ln in re.sub(r"<!--.*?-->|```.*?```", "", text, flags=re.S).split("\n"):
                t = re.sub(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])|<[^>]+>", "", ln)                # pictures first: badges are pictures inside links
                t = re.sub(r"\[\s*\](\([^)]*\)|\[[^\]]*\])", "", t).strip()
                t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
                if re.match(r"(#|=|-{3}|\*{3}|\||>|[-*+] |\d+\. |\[!)", t) or not t:
                    if len(" ".join(para)) > 40:
                        break
                    para = []
                    continue
                para.append(re.sub(r"[*`]{1,3}|(?<!\w)_+|_+(?!\w)", "", t))
            s = " ".join(para)
            if re.search(r"bootstrapped with|^This is a blank project|^This project contains source code and supporting files", s):
                return p, ""                              # the text a starter kit writes says nothing about this repository
            return p, s if len(s) < 420 else s[:420].rsplit(" ", 1)[0] + "…"
    return None, ""


def importance(project) -> dict:
    """How central a function is: who uses it, how much it ties together, how much it does."""
    lk, score = project.linker, {}
    for sid, s in lk.symbols.items():
        if s.kind in ("function", "method", "component", "hook") and not is_test(s.path) and not CONFIG.search(s.path):
            callers = {e.src for e in lk.inc.get(sid, ()) if e.kind != "ref" and not is_test(e.src)}
            callees = {e.dst for e in lk.out.get(sid, ()) if e.kind != "ref"}
            size = s.span[2] - s.span[0] + 1
            score[sid] = math.log1p(len(callers)) * 1.2 + math.log1p(len(callees)) * 1.6 + math.log1p(size) * 0.5
    return score


def tour(project) -> list:
    lk, web = project.linker, project.web
    stops, used = [], set()
    roles = project.once("roles", lambda: file_roles(project))
    entries = project.once("entries", lambda: entry_points(project))
    score = project.once("importance", lambda: importance(project))
    users = defaultdict(set)
    for p, imps in lk.file_imports.items():
        if not is_test(p):
            for q in imps:
                users[q].add(p)

    def add(title, why, path, sid="", view="code", step=""):
        key = sid or path
        if key in used or len(stops) >= 12:
            return False
        used.add(key)
        s = lk.symbols.get(sid)
        stops.append({"title": title, "why": why, "path": path, "sid": sid if s is not None and s.qual else "", "span": s.span if s is not None and s.qual else None, "view": view, "step": step})
        return True

    def about(sid, limit=150):
        s = lk.symbols[sid]
        if first_sentence(s.doc, limit):
            return first_sentence(s.doc, limit)
        d, fn = project.function(sid)
        t = Explainer(project, d).function(s, fn) if fn is not None else ""
        return t if len(t) < 190 else t[:188].rsplit(" ", 1)[0] + "…"

    rd, _ = readme(project)
    if rd:
        add("What is this for?", "The README, in the author's own words.", rd, step="The idea")
    for e in entries[:2]:
        add(e["path"].split("/")[-1], f"It {e['why']}." if e["kind"] in ("main", "library") else f"This is where it starts: it {e['why']}.", e["path"], e["sid"], "function" if e["kind"] == "main" else "code", "The front door")

    models = [c for c in lk.classes if roles.get(lk.symbols[c].path) == "model" and "nn.Module" in " ".join(lk.ancestors(c)) + "nn.Module" * any(a.endswith(("Model", "LightningModule", "Layer", "MessagePassing")) for a in lk.ancestors(c))]
    if models:
        inside = Counter(e.dst.split("::")[1].split(".")[0] for m in models for e in lk.inc.get(m, ()))
        contains = {m: len({e.dst for s in lk.classes[m].members.values() for e in lk.out.get(s, ()) if e.kind == "new"}) for m in models}
        for m in sorted(models, key=lambda m: -(contains[m] * 2 + math.log1p(lk.symbols[m].span[2] - lk.symbols[m].span[0])))[:2]:
            add(lk.symbols[m].name, f"The network itself. {first_sentence(lk.symbols[m].doc) or 'Open it as a diagram to see every layer and shape.'}", lk.symbols[m].path, m, "models", "The model")
        trains = [s for s, x in score.items() if any(e.endswith(".backward") or e.endswith("backward()") or e.endswith(".fit") for e in lk.external.get(s, ())) or re.search(r"(^|_)train(_|$|er)", lk.symbols[s].name)]
        for t in sorted(trains, key=lambda s: -score[s])[:1]:
            add(lk.symbols[t].name, f"How it learns. {about(t)}", lk.symbols[t].path, t, "function", "The model")

    if web.pages:
        size = lambda p: len(lk.out.get(p.component, ()))
        home = next((p for p in web.pages if p.path == "/"), None)
        main = max(web.pages, key=size)
        for p in [home, main] if home and home is not main else [main]:
            if p:
                add(lk.symbols[p.component].name, f"What you see at `{p.path}`. Open it as a screen and click on things.", lk.symbols[p.component].path, p.component, "screens", "What the user sees")
    served = [r for r in web.routes if not is_test(r.file) and not EXAMPLE.search(r.file)]
    asked = lambda r: next((c for c in r.callers if not is_test(c["path"])), None)
    linked = [r for r in served if r.handler in score and asked(r)]
    if linked:
        r = max(linked, key=lambda r: score[r.handler] + len(r.callers) * 0.2)
        c = asked(r)
        who = lk.symbols[c["sid"]]
        add(f"{r.method} {r.path}", f"One request, end to end: {code(who.name)} in {who.path.split('/')[-1]} asks for it, and this function answers.", lk.symbols[r.handler].path, r.handler, "function", "Browser to server")
    elif served:
        known = [r for r in served if r.handler in score]
        if known:
            r = max(known, key=lambda r: score[r.handler])
            add(f"{r.method} {r.path}", f"The busiest of {len(served)} web routes. {about(r.handler)}", lk.symbols[r.handler].path, r.handler, "function", "What it answers to")

    shapes = [p for p, r in roles.items() if r == "shapes" and len(users[p]) >= 2]
    for p in sorted(shapes, key=lambda p: -len(users[p]))[:2]:
        names = [s.name for s in project.facts[p].symbols if s.kind in ("class", "interface", "type", "struct", "enum")]
        add(p.split("/")[-1], f"The vocabulary: {join_and([code(n) for n in names[:3]])}{' and others' if len(names) > 3 else ''}. {len(users[p])} files use it, so it pays to know it early.", p, "", "code", "The vocabulary")

    files = Counter()
    for sid in sorted(score, key=lambda s: -score[s]):
        s = lk.symbols[sid]
        if s.anonymous or files[s.path] >= 2 or sid in used or roles.get(s.path) in ("page", "test", "config"):
            continue
        callers = {e.src for e in lk.inc.get(sid, ()) if e.kind != "ref"}
        callees = {e.dst for e in lk.out.get(sid, ()) if e.kind != "ref"}
        files[s.path] += 1
        add(f"{s.qual} in {s.path.rsplit('/', 1)[-1]}" if s.qual == "main" else s.qual, f"{weight(len(callees), len(callers))} {about(sid)}".strip(), s.path, sid, "function", "The heart of it")
        if sum(1 for x in stops if x["step"] == "The heart of it") >= 4:
            break
    helpers = sorted((p for p in users if roles.get(p) == "logic" and p in project.facts), key=lambda p: -len(users[p]))
    for p in helpers[:1]:
        if len(users[p]) >= 4:
            add(p.split("/")[-1], f"The toolbox: {len(users[p])} files import it. Skim the names, read the bodies when you need them.", p, "", "code", "The toolbox")
    return stops


def overview(project) -> dict:
    lk, web = project.linker, project.web
    langs = project.languages()
    total = sum(langs.values()) or 1
    kinds = Counter(s.kind for s in lk.symbols.values())
    roles = project.once("roles", lambda: file_roles(project))
    entries = project.once("entries", lambda: entry_points(project))
    rd, about = readme(project)
    pkgs = sorted(((p, len(fs)) for p, fs in lk.package_use.items() if p and not p.startswith((".", "node:")) and not standard(p, project.facts[next(iter(fs))].lang)), key=lambda kv: -kv[1])
    edges = [e for es in lk.out.values() for e in es if e.kind != "ref"]
    what = []
    if web.pages:
        what.append(f"{len(web.pages)} page{'s' * (len(web.pages) != 1)}")
    routes = [r for r in web.routes if not is_test(r.file) and not EXAMPLE.search(r.file)]
    if routes:
        fw = Counter(r.framework for r in routes).most_common(1)[0][0]
        what.append(f"{len(routes)} {fw} route{'s' * (len(routes) != 1)}")
    nm = sum(1 for p, r in roles.items() if r == "model")
    if nm:
        what.append(f"{nm} file{'s' * (nm != 1)} with neural networks")
    nb = sum(1 for p in project.facts if p.endswith(".ipynb"))
    if nb:
        what.append(f"{nb} notebook{'s' * (nb != 1)}")
    main = NICE_LANG.get(langs.most_common(1)[0][0], "") if langs else ""
    kind = "A web app" if web.pages and routes else "A website" if web.pages else "A web server" if routes else "A machine-learning project" if nm else f"A {main} project" if main else "A folder"
    return {
        "id": project.id, "name": project.name, "origin": project.origin, "about": about, "readme": rd,
        "summary": f"{kind}{' in ' if not main or f'{main} project' not in kind or len(langs) > 1 else ''}{'' if main and f'{main} project' in kind and len(langs) == 1 else join_and([NICE_LANG.get(l, l) for l, n in langs.most_common(3) if n / total > 0.04]) or 'files CodeLens cannot parse'}" + (f", with {join_and(what)}." if what else "."),
        "languages": [{"name": NICE_LANG.get(l, l), "lines": n, "share": round(n / total, 4)} for l, n in langs.most_common()],
        "counts": {"files": len(project.files) + sum(project.more.values()), "parsed": len(project.facts), "lines": sum(langs.values()),
                   "functions": kinds["function"] + kinds["method"] + kinds["component"] + kinds["hook"], "classes": kinds["class"] + kinds["interface"] + kinds["struct"] + kinds["enum"] + kinds["type"],
                   "links": len(edges), "guesses": sum(1 for e in edges if e.conf == 0)},
        "packages": [{"name": p, "files": n, "about": LIBRARIES.get(p, "")} for p, n in pkgs[:24]],
        "entries": entries[:8], "skipped": project.skipped, "seconds": round(project.seconds, 2),
        "has": {"models": nm > 0, "screens": bool(web.pages) or any(p.endswith((".html", ".htm")) for p, _ in project.files) or any(f.jsx for f in project.facts.values()), "routes": bool(web.routes), "entities": bool(lk.classes), "requests": bool(web.calls)},
    }


def reading_list(project) -> list:
    from .course import generated
    roles = project.once("roles", lambda: file_roles(project))
    made = generated(project)                          # a tool writes these: they are learned from their source, not read
    out = []
    for p in reading_order(project):
        f = project.facts[p]
        if roles[p] in ("test", "config") or f.loc < 3 or p in made:
            continue
        names = [s.name for s in f.symbols if s.kind != "module" and not s.parent and not s.cls and not s.anonymous]
        out.append({"path": p, "role": roles[p], "lines": f.loc, "uses": len(lk_imports(project, p)), "names": names[:5], "more": max(0, len(names) - 5), "hash": f.symbols[0].hash})
    return out


def lk_imports(project, p):
    return project.linker.file_imports.get(p, {})


def standard(package, lang) -> bool:
    """Does it come with the language? Then it is not worth listing."""
    if lang == "go":
        return "." not in package.split("/")[0]
    return package in ("std", "core", "alloc", "crate", "self", "super", "proc_macro") if lang == "rust" else package in _STD


_STD = {"os", "sys", "re", "json", "typing", "pathlib", "datetime", "time", "collections", "math", "random", "dataclasses", "functools", "itertools", "logging", "__future__", "io", "enum",
        "abc", "copy", "uuid", "hashlib", "subprocess", "shutil", "tempfile", "contextlib", "threading", "string", "csv", "warnings", "traceback", "inspect", "glob", "pickle", "asyncio", "fs", "path",
        "crypto", "http", "https", "url", "util", "child_process", "java.util", "java.io", "java.lang", "java.time", "base64", "urllib", "textwrap", "struct", "gc", "platform", "statistics", "operator", "types",
        "java.util.stream", "java.util.function", "stream", "events", "secrets", "html", "email", "importlib", "concurrent", "multiprocessing", "signal", "socket", "queue", "heapq", "bisect", "decimal", "fractions", "ast"}
