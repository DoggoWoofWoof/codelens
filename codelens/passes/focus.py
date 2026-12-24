"""Focus: everything about one thing a person names ("ultra", "notes", "auth", a folder, an address), as one short path.

A newcomer rarely wants the whole repository first. They heard a word ("it uses something called ultra now") and want to
know what it is, how it is entered, what it talks to, where to start reading, and that they understood. This pass finds
the thing on every side it has (a backend folder and the frontend folder of the same name, the features whose addresses
carry the word), then answers in that order, with the authors' own explanation first: the opening docstring or comment of
its main files and the first paragraph of its own README, so the words come from the people who built it.

The path ends with a check made only from this scope (practice questions on its functions and routes) so a session has a
finish line: a score, and the list of what you can now say without looking.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .course import generated, read_text
from .tour import is_test

DOC_PY = re.compile(r'^\s*(?:#[^\n]*\n|\s)*(?:[rRbBuU]{0,2})("""|\'\'\')(.*?)\1', re.S)
DOC_JS = re.compile(r"^\s*(?:(?:'use [a-z]+'|\"use [a-z]+\");?\s*)?(/\*\*?(.*?)\*/|(?://[^\n]*\n\s*)+)", re.S)
STOP = {"src", "app", "lib", "components", "pages", "frontend", "backend", "server", "client", "packages", "apps", "tests", "test"}


def lead_doc(text: str, path: str) -> str:
    """The opening explanation of a file: its module docstring, or the comment block it starts with. First paragraph."""
    if path.endswith(".py"):
        m = DOC_PY.match(text)
        body = m[2] if m else ""
    else:
        m = DOC_JS.match(text)
        body = (m[2] if m and m[2] is not None else (m[1] if m else "")) or ""
        body = re.sub(r"^\s*(?://+|\*+)\s?", "", body, flags=re.M)
    if not body.strip() and not path.endswith(".py"):
        # many files open with imports and explain themselves just after them: the first comment block in the opening lines
        head = "\n".join(l for l in text.splitlines()[:60] if not re.match(r"\s*(import|export \* from|const \w+ = require)\b", l))
        m = re.search(r"/\*\*?(.*?)\*/|((?:^[ \t]*//[^\n]*\n){2,})", head, re.S | re.M)
        if m:
            body = re.sub(r"^\s*(?://+|\*+)\s?", "", m[1] or m[2] or "", flags=re.M)
    para = re.split(r"\n\s*\n", body.strip())[0] if body.strip() else ""
    para = " ".join(para.split())
    return para if len(para) >= 30 and not re.match(r"(?i)(copyright|license|eslint|@ts-|prettier|generated)", para) else ""


def md_lead(text: str) -> str:
    """A README's first real paragraph (not a heading, badge, table or code)."""
    for block in re.split(r"\n\s*\n", text):
        b = block.strip()
        if not b or b.startswith(("#", "!", "|", "```", "<", "[!", "---")):
            continue
        b = " ".join(b.split())
        if len(b) >= 40:
            return b[:700]
    return ""


class Focus:
    def __init__(self, p):
        self.p = p
        self.lk = p.linker
        self.gen = generated(p)
        self.users_of = defaultdict(set)
        for a, imps in self.lk.file_imports.items():
            for b in imps:
                if b != a:
                    self.users_of[b].add(a)
        self.folders = Counter()
        for f in p.facts:
            parts = f.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                self.folders["/".join(parts[:i])] += 1

    # ---------------------------------------------------------------- what the word names
    def scope(self, q: str) -> dict:
        """Folders, files and features the word names. A folder counts when one of its own path parts is the word (or
        starts with it), so "ultra" finds ultra/ and frontend/src/components/ultra/ but not a file that merely mentions it."""
        w = q.strip().strip("/").lower()
        if not w:
            return {"folders": [], "files": [], "features": []}
        if "/" in w:                                         # a path: the folder or file itself
            folders = [d for d in self.folders if d.lower() == w or d.lower().endswith("/" + w)]
            files = [f for f in self.p.facts if f.lower() == w]
        else:
            hit = lambda part: part.lower() == w or (len(w) >= 4 and part.lower().startswith(w) and len(part) <= len(w) + 4)
            # a folder named exactly the word counts at any size; one that only starts with it needs a second file
            folders = [d for d in self.folders if hit(d.rsplit("/", 1)[-1]) and (d.rsplit("/", 1)[-1].lower() == w or self.folders[d] >= 2) and not is_test(d + "/")]
            folders = [d for d in folders if not any(d.startswith(o + "/") for o in folders)]    # the outermost of nested matches
            stem = lambda f: f.rsplit("/", 1)[-1].split(".")[0].lower()
            files = [f for f in self.p.facts if not any(f.startswith(d + "/") for d in folders) and (stem(f) == w or (len(w) >= 4 and stem(f).startswith(w)))
                     and not is_test(f) and f not in self.gen][:12]
        folders.sort(key=lambda d: -self.folders[d])
        from .features import features
        feats = [f for f in features(self.p)["features"]
                 if w in f["id"].lower() or any(w in e["url"].lower() for e in f["endpoints"]) or any(f["main"].startswith(d + "/") for d in folders)]
        if not folders and not files and feats:
            # nothing is named the word, but features carry it in their addresses: their files are the part to learn
            seen = []
            for f in feats:
                for x in [f["main"]] + [e["path"] for e in f["endpoints"] if w in e["url"].lower()] + [v["path"] for v in f["via"]] + [sc["path"] for sc in f["screens"]]:
                    if x and x not in seen and x in self.p.facts:
                        seen.append(x)
            files = seen[:12]
        return {"folders": folders[:6], "files": files, "features": feats[:6]}

    def inside(self, path, sc) -> bool:
        return path in sc["files"] or any(path.startswith(d + "/") for d in sc["folders"])

    # ---------------------------------------------------------------- the answer
    def explain(self, q: str) -> dict:
        sc = self.scope(q)
        mine = [f for f in self.p.facts if self.inside(f, sc) and f not in self.gen]
        if not mine and not sc["features"]:
            return {"q": q, "found": False, "suggest": self.suggest()}
        code = [f for f in mine if not is_test(f)]
        tests = sorted({f for f in mine if is_test(f)} | {u for f in code for u in self.users_of.get(f, ()) if is_test(u)})

        # in the authors' words: the folder's README, then the opening docstrings of its most used files
        said = []
        for d in sc["folders"]:
            for name in ("README.md", "readme.md", "CONTRACT.md", "AGENTS.md", "primer.md", "index.md"):
                t = read_text(self.p, f"{d}/{name}", 60_000)
                if t and md_lead(t):
                    said.append({"path": f"{d}/{name}", "text": md_lead(t)})
                    break
        users = lambda f: len(self.users_of.get(f, ()))
        ranked = sorted(code, key=lambda f: (-users(f), f))
        # the files that say what it does come first: the ones answering its addresses, the ones named like a core
        # (server, main, session, engine, core, app), then the most used; a settings or types file explains least
        served = Counter(r.file for r in self.p.web.routes if self.inside(r.file, sc))
        CORE = re.compile(r"(^|/)(server|main|app|index|session|agent_session|engine|core|graph|service|worker|spawn|runner|api)\.[a-z]+$")
        LOW = re.compile(r"(^|/)(config|settings|types?|constants?|utils?|helpers?|errors?)\.[a-z]+$")
        order = sorted(code, key=lambda f: (bool(LOW.search(f)), -served[f], not CORE.search(f), -users(f), f))
        for f in order[:60]:
            doc = lead_doc(read_text(self.p, f, 20_000), f)
            if doc:
                said.append({"path": f, "text": doc[:600]})
            if len(said) >= 8:
                break

        # parts: one row per folder found, with its size and what kind of code it holds
        parts = []
        for d in sc["folders"]:
            fs = [f for f in code if f.startswith(d + "/")]
            langs = Counter(self.p.facts[f].lang for f in fs)
            parts.append({"path": d, "files": len(fs), "lines": sum(self.p.facts[f].loc for f in fs),
                          "langs": [l for l, _ in langs.most_common(2)], "side": "screens" if any(self.p.facts[f].jsx for f in fs) else "code"})

        # ways in: routes it answers, pages it draws, programs run on their own
        routes = [{"method": r.method, "path": r.path, "file": r.file, "line": r.span[0] if r.span else 0, "handler": r.handler,
                   "callers": len(r.callers)} for r in self.p.web.routes if self.inside(r.file, sc)]
        routes.sort(key=lambda r: (-r["callers"], r["path"]))
        pages = [{"path": pg.path, "file": pg.file, "sid": pg.component} for pg in self.p.web.pages if self.inside(pg.file, sc)]
        mains = [f for f in code if f.endswith(".py") and "__main__" in read_text(self.p, f, 400_000) and "if __name__" in read_text(self.p, f, 400_000)][:6]

        # what it talks to: requests in and out of the scope, and imports across its edge, summed by folder
        def top(path):
            parts_ = path.split("/")
            return "/".join(parts_[:2]) if len(parts_) > 2 else parts_[0]
        asks_in, asks_out = Counter(), Counter()
        for r in self.p.web.routes:
            for c in r.callers:
                a, b = self.inside(c.get("path", ""), sc), self.inside(r.file, sc)
                if b and not a:
                    asks_in[top(c.get("path", ""))] += 1
                elif a and not b:
                    asks_out[top(r.file)] += 1
        # between its own sides: the screens of one folder asking the server of another (frontend/.../ultra -> ultra/)
        part_of = lambda path: next((d for d in sc["folders"] if path.startswith(d + "/")), "")
        between = Counter()
        for r in self.p.web.routes:
            for c in r.callers:
                a, b = part_of(c.get("path", "")), part_of(r.file)
                if a and b and a != b:
                    between[(a, b)] += 1
        used_by, uses = Counter(), Counter()
        for f in code:
            for u in self.users_of.get(f, ()):
                if not self.inside(u, sc) and not is_test(u):
                    used_by[top(u)] += 1
            for g in self.lk.file_imports.get(f, {}):
                if g in self.p.facts and not self.inside(g, sc):
                    uses[top(g)] += 1
        pkgs = Counter()
        for f in code:
            for pkg in (self.lk.package_use.get(f) or ()):
                pkgs[pkg.split("/")[0] if not pkg.startswith("@") else "/".join(pkg.split("/")[:2])] += 1

        key = [{"path": f, "users": users(f), "lines": self.p.facts[f].loc, "doc": next((s["text"][:160] for s in said if s["path"] == f), "")} for f in ranked[:10]]
        shapes = []
        for s in self.lk.symbols.values():
            if s.kind == "class" and self.inside(s.path, sc) and not is_test(s.path):
                n = len(self.lk.inc.get(s.id, ()))
                if n >= 2:
                    shapes.append((n, s))
        shapes.sort(key=lambda x: (-x[0], x[1].name))

        w = q.strip().lower()
        docs = []
        if len(w) >= 3:
            for f, _ in self.p.files:
                if f.endswith(".md") and not self.inside(f, sc) and "node_modules" not in f:
                    t = read_text(self.p, f, 200_000).lower()
                    n = len(re.findall(r"\b" + re.escape(w) + r"\b", t))
                    if n >= 2:
                        docs.append({"path": f, "n": n})
            docs.sort(key=lambda d: -d["n"])

        out = {"q": q, "found": True, "parts": parts, "files": sc["files"], "said": said,
               "routes": routes[:25], "nroutes": len(routes), "pages": pages[:12], "mains": mains,
               "between": [{"from": a, "to": b, "n": n} for (a, b), n in between.most_common(6)],
               "asks_in": asks_in.most_common(6), "asks_out": asks_out.most_common(6),
               "used_by": used_by.most_common(6), "uses": uses.most_common(6), "packages": pkgs.most_common(8),
               "features": [{"id": f["id"], "name": f["name"], "n": f["nendpoints"], "main": f["main"]} for f in sc["features"]],
               "key": key, "shapes": [{"name": s.name, "sid": s.id, "path": s.path, "users": n} for n, s in shapes[:8]],
               "tests": tests[:10], "ntests": len(tests), "docs": docs[:6],
               "nfiles": len(code), "lines": sum(self.p.facts[f].loc for f in code)}
        out["steps"] = self.steps(out)
        return out

    def steps(self, o) -> list:
        """The path through it, each step something to do and a question to answer before moving on."""
        st = []
        if o["said"]:
            st.append({"do": "Read what its authors say it is", "ask": "In one sentence, without looking: what is it for, and what does it hand back?"})
        if o["routes"] or o["pages"]:
            st.append({"do": "Find its ways in: the addresses it answers and the screens it draws", "ask": "Which way in would a person use first, and which file answers it?"})
        if o["asks_in"] or o["used_by"] or o["uses"] or o["asks_out"]:
            st.append({"do": "See what it talks to on each side", "ask": "Who calls it, and what does it depend on? What breaks first if that is down?"})
        if o["key"]:
            st.append({"do": "Read the most used file from the top", "ask": "Name the two functions everything else goes through."})
        st.append({"do": "Check yourself: questions made only from this part", "ask": ""})
        return st

    def suggest(self) -> list:
        """Words worth trying: the biggest named folders that are not just 'src' or 'components'."""
        seen, out = set(), []
        least = 4 if len(self.p.facts) >= 60 else 1
        for d, n in self.folders.most_common(400):
            name = d.rsplit("/", 1)[-1]
            if name.lower() in STOP or name.startswith((".", "_")) or name.lower() in seen or n < least or is_test(d + "/"):
                continue
            seen.add(name.lower())
            out.append(name)
            if len(out) >= 12:
                break
        return out


def focus(p, q: str) -> dict:
    f = p.once("focus_obj", lambda: Focus(p))
    q = (q or "").strip()[:80]
    if not q:
        return {"q": "", "found": False, "suggest": f.suggest()}
    return p.once(f"focus:{q.lower()}", lambda: f.explain(q))


def focus_brief(p, q: str) -> str:
    """The same answer as Markdown, for a tutor that teaches this one part."""
    o = focus(p, q)
    if not o.get("found"):
        return f"# {q}\n\nNothing in this repository is named {q!r}.\n"
    L = [f"# Focus: {q}", "", "Facts found in the code by CodeLens; every path can be opened. Teach this part with the repo-tutor skill:",
         "start from the smallest version, add one real constraint at a time, end with what-if questions.", ""]
    if o["parts"]:
        L.append("## Where it lives")
        L += [f"- `{x['path']}/`: {x['files']} files, {x['lines']:,} lines ({', '.join(x['langs'])}), {x['side']}" for x in o["parts"]]
    if o["said"]:
        L += ["", "## In its authors' words"] + [f"- ({x['path']}) {x['text']}" for x in o["said"]]
    if o["routes"]:
        L += ["", f"## Addresses it answers ({o['nroutes']})"] + [f"- `{r['method']} {r['path']}` ({r['file']}:{r['line']}), asked by {r['callers']}" for r in o["routes"][:15]]
    if o["between"]:
        L += ["", "## Between its own parts (requests)"] + [f"- {x['from']}/ asks {x['to']}/ {x['n']} times" for x in o["between"]]
    for title, k in (("Asked by (requests in)", "asks_in"), ("Asks (requests out)", "asks_out"), ("Used by (imports)", "used_by"), ("Uses", "uses"), ("Packages", "packages")):
        if o[k]:
            L += ["", f"## {title}"] + [f"- {a}: {n}" for a, n in o[k]]
    if o["key"]:
        L += ["", "## Key files"] + [f"- {x['path']} (used by {x['users']}, {x['lines']} lines){': ' + x['doc'] if x['doc'] else ''}" for x in o["key"]]
    if o["tests"]:
        L += ["", "## Tests"] + [f"- {t}" for t in o["tests"]]
    if o["docs"]:
        L += ["", "## Docs that mention it"] + [f"- {d['path']} ({d['n']} times)" for d in o["docs"]]
    return "\n".join(L) + "\n"
