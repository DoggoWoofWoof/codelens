"""Check a change: a diff (an agent's work, `git diff`, a pull request's .diff), laid over the code that is open.

For each function it touches: whether it is new, what in it needs a line-by-line read (the same rules as At a glance),
what outside world it reaches, who uses it (how far a mistake travels) and which tests reach it (what to run). Files that
are not code are sorted too: tests, settings, saved data shapes, packages, the build.

The diff may come from before or after the open code, or from long ago: each hunk is placed by its text, not only by
its line numbers. The code open may already hold the change (its added lines are there), or not yet (its removed lines
are there); a hunk whose lines are in neither place is reported as not found.
"""
from __future__ import annotations

import re
from collections import defaultdict

from .glance import Glance, glance, is_test
from .graph import short

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
DEPS = re.compile(r"(^|/)(package\.json|requirements[\w.-]*\.txt|pyproject\.toml|setup\.py|setup\.cfg|Pipfile|go\.mod|Cargo\.toml|pom\.xml|build\.gradle(\.kts)?|Gemfile)$")
LOCKS = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Pipfile\.lock|uv\.lock|go\.sum|Cargo\.lock|Gemfile\.lock|bun\.lockb?)$")
BUILD = re.compile(r"(^|/)(\.github/workflows/|\.gitlab-ci|Dockerfile|docker-compose|Makefile$|\.circleci/|vercel\.json|netlify\.toml|Procfile)")
SETTINGS = re.compile(r"(\.env[\w.-]*|\.ya?ml|\.toml|\.ini|\.cfg|\.conf|(^|/)\.?\w*rc(\.\w+)?|config\.(js|ts|mjs|cjs|json)|tsconfig[\w.-]*\.json|\.json)$")
SCHEMA = re.compile(r"(\.sql|\.prisma|\.graphqls?)$|(^|/)(migrations?|alembic|db/migrate)/", re.I)
STYLE = re.compile(r"\.(css|scss|sass|less|styl)$", re.I)
DATA = re.compile(r"\.(jsonl|ndjson|csv|tsv|parquet)$", re.I)
DOCS = re.compile(r"(\.md|\.mdx|\.rst|\.txt|(^|/)docs?/)", re.I)
NPM_DEP = re.compile(r'^\s*"(@?[\w.\-/]+)"\s*:\s*"[\^~<>=*\w.\-:/+ |@#]*"\s*,?\s*$')
PY_DEP = re.compile(r"^\s*([A-Za-z][\w.\-]*)\s*(\[[\w,\- ]+\])?\s*([<>=!~]=?|$|;|@)")
TOML_DEP = re.compile(r'^\s*"?([A-Za-z][\w.\-]*)\s*([<>=!~]=?[^"]*)?"?\s*,?\s*$')
# package.json: which block an added line sits in says what it is
ADDS = {"dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "bundleDependencies", "bundledDependencies"}
PINS = {"overrides", "resolutions"}
JSON_KEY = re.compile(r'^\s*"([^"]+)"\s*:\s*[\{\[]')
VERSION = re.compile(r':\s*"(?:[\^~]?\s*v?\d|[<>]=?\s*\d|=\s*\d|\*"|x"|latest"|next"|workspace:|npm:|file:|link:|portal:|git\+|git:|github:|https?:|[\w.-]+/[\w.-]+")')


def holders(lines, i):
    """The keys of the JSON objects that hold lines[i], innermost first, read upwards from it. The file's top object
    gives "" last; without it the lines started inside a block and the chain is not complete."""
    depth, keys = 0, []
    for t in reversed(lines[:i]):
        s = re.sub(r'"(?:[^"\\]|\\.)*"', '""', t)          # braces inside strings do not count
        depth += s.count("}") + s.count("]") - s.count("{") - s.count("[")
        if depth < 0:
            m = JSON_KEY.match(t)
            keys.append(m.group(1) if m else "")
            depth = 0
    return keys
MAX = 2_000_000


def parse(text: str) -> tuple[list, list]:
    """A unified diff -> (message lines, [{path, old, status, hunks: [{old, new, head, lines: [(kind, text)]}]}]).
    A hunk's header says how many lines it holds, so a removed line that begins with `--` (an SQL comment) stays a line."""
    files, message, cur, hunk, left = [], [], None, None, [0, 0]
    for ln in text[:MAX].replace("\r\n", "\n").split("\n"):
        if hunk is not None and (left[0] > 0 or left[1] > 0):
            if ln.startswith("\\"):                     # "\ No newline at end of file"
                continue
            k = ln[0] if ln[:1] in ("+", "-", " ") else " "   # a blank line here is context whose space was trimmed
            hunk["lines"].append((k, ln[1:]))
            left[0] -= k != "+"
            left[1] -= k != "-"
            continue
        hunk = None
        if ln.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", ln)
            cur = {"path": m.group(2) if m else "", "old": m.group(1) if m else "", "status": "changed", "hunks": []}
            files.append(cur)
        elif ln.startswith("--- "):
            if cur is None or cur["hunks"] or cur.get("minus"):
                cur = {"path": "", "old": "", "status": "changed", "hunks": []}
                files.append(cur)
            cur["minus"] = True
            cur["old"] = clean(ln[4:]) or cur["old"]
            if ln[4:].split("\t")[0].strip() == "/dev/null":
                cur["status"] = "added"
        elif ln.startswith("+++ ") and cur is not None:
            if ln[4:].split("\t")[0].strip() == "/dev/null":
                cur["status"], cur["path"] = "deleted", cur["path"] or cur["old"]
            else:
                cur["path"] = clean(ln[4:]) or cur["path"]
        elif ln.startswith("new file mode") and cur is not None:
            cur["status"] = "added"
        elif ln.startswith("deleted file mode") and cur is not None:
            cur["status"] = "deleted"
        elif ln.startswith("rename from ") and cur is not None:
            cur["status"], cur["old"] = "renamed", ln[12:].strip()
        elif ln.startswith("@@") and cur is not None:
            m = HUNK.match(ln)
            if m:
                hunk = {"old": int(m.group(1)), "new": int(m.group(3)), "head": m.group(5).strip(), "lines": []}
                cur["hunks"].append(hunk)
                left = [int(m.group(2) or 1), int(m.group(4) or 1)]
        elif not files:
            message.append(ln)
    for f in files:
        f.pop("minus", None)
        if f["status"] == "renamed" and f["path"] == f["old"]:
            f["status"] = "changed"
    return message, [f for f in files if f["path"]]


def clean(p: str) -> str:
    p = p.strip().split("\t")[0]
    if p == "/dev/null":
        return ""
    return p[2:] if p.startswith(("a/", "b/")) else p


def about_message(lines: list) -> list:
    """What `git show` or a pasted pull request says about itself, without the headers."""
    out = []
    for ln in lines:
        if re.match(r"^(commit [0-9a-f]{7,}|Author:|AuthorDate:|Commit:|CommitDate:|Date:|Merge:|From [0-9a-f]{20,}|From:|Subject:|index [0-9a-f]+)", ln):
            if ln.startswith("Subject:"):
                out.append(re.sub(r"^Subject:\s*(\[PATCH[^\]]*\]\s*)?", "", ln))
            continue
        out.append(ln[4:] if ln.startswith("    ") else ln)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out[:40]


def kind_of(path: str, parsed: bool) -> str:
    if is_test(path):
        return "test"
    if LOCKS.search(path):
        return "lock"
    if DEPS.search(path):
        return "deps"
    if SCHEMA.search(path):
        return "schema"
    if BUILD.search(path):
        return "build"
    if parsed:
        return "code"
    if STYLE.search(path):
        return "style"
    if DATA.search(path):
        return "data"
    if DOCS.search(path):
        return "docs"
    if SETTINGS.search(path):
        return "settings"
    return "other"


class Change:
    def __init__(self, project, text: str):
        self.p, self.lk = project, project.linker
        glance(project)                                   # works out every group once, and keeps the full lists
        self.g = project.once("glance_obj", lambda: Glance(project))
        self.message, self.files = parse(text)
        self._texts = {}

    def lines_of(self, path):
        if path not in self._texts:
            t = self.g.text(path) if path in self.p.facts or any(f == path for f, _ in self.p.files) else ""
            self._texts[path] = t.split("\n") if t else []
        return self._texts[path]

    def json_how(self, path, hunk, after, i, line):
        """What an added package.json line does: "adds" a package, "pins" a version, or None (a script, an engine...)."""
        keys = holders(after, i)
        if not keys or keys[-1] != "":                        # the hunk starts inside a block: finish from the open copy
            open_ = self.g.text(path).split("\n")
            near = [j for j, t in enumerate(open_) if t.rstrip() == line.rstrip()]
            if near:
                j = min(near, key=lambda j: abs(j - (hunk["new"] - 1 + i)))
                keys = holders(open_, j)
        if PINS & set(keys):
            return "pins"
        if keys and keys[0] in ADDS:
            return "adds"
        if keys and keys[-1] == "":                           # a known block that holds no packages: scripts, engines...
            return None
        return "adds" if VERSION.search(line) else None       # not found anywhere: go by the value

    def place(self, path, hunk):
        """(state, [(line in the open code, "+" or "-")]): where the hunk's changed lines sit in the open code, if anywhere."""
        now = self.lines_of(path)
        if not now:
            return "missing", []
        rows, o, n = [], hunk["old"], hunk["new"]
        for k, t in hunk["lines"]:
            rows.append((k, t, o, n))
            if k != "+":
                o += 1
            if k != "-":
                n += 1

        def fits(side, d):
            probe = [(r[3] if side == "after" else r[2], r[1]) for r in rows if r[0] in (" ", "+" if side == "after" else "-") and r[1].strip()][:8]
            if not probe:
                return False
            ok = sum(1 for ln, t in probe if 0 < ln + d <= len(now) and now[ln + d - 1].rstrip() == t.rstrip())
            return ok >= max(1, int(len(probe) * .8))

        for side in ("after", "before"):
            for d in sorted(range(-600, 601), key=abs):
                if fits(side, d):
                    out = []
                    for k, t, ol, nl in rows:
                        if k == " ":
                            continue
                        at = (nl if side == "after" else ol) + d
                        out.append((max(1, min(at, len(now))), k))
                    return side, out
        return "missing", []

    def to_json(self):
        g, lk = self.g, self.lk
        touched = defaultdict(lambda: {"added": 0, "removed": 0, "lines": []})
        files, states, deps = [], defaultdict(int), []
        for f in self.files:
            path = f["path"]
            parsed = path in self.p.facts
            added = sum(1 for h in f["hunks"] for k, _ in h["lines"] if k == "+")
            removed = sum(1 for h in f["hunks"] for k, _ in h["lines"] if k == "-")
            row = {"path": path, "old": f["old"] if f["old"] != path else "", "status": f["status"], "added": added, "removed": removed, "hunks": len(f["hunks"]),
                   "kind": kind_of(path, parsed), "parsed": parsed, "placed": 0, "lost": 0}
            if DEPS.search(path):
                for h in f["hunks"]:
                    after = [t for k, t in h["lines"] if k != "-"]
                    i = -1
                    for k, t in h["lines"]:
                        if k == "-":
                            continue
                        i += 1
                        if k != "+":
                            continue
                        m = NPM_DEP.match(t) if path.endswith(".json") else TOML_DEP.match(t) if path.endswith(".toml") else PY_DEP.match(t) if path.endswith((".txt", ".cfg", ".py")) else None
                        if not m or m.group(1).startswith(("name", "version", "description", "main", "type", "private", "license", "scripts", "python")):
                            continue
                        how = "adds"
                        if path.endswith(".json"):
                            how = self.json_how(path, h, after, i, t)
                            if how is None:
                                continue
                        deps.append({"name": m.group(1), "file": path, "how": how})
            if parsed and f["status"] != "deleted":
                for h in f["hunks"]:
                    state, spots = self.place(path, h)
                    states[state] += 1
                    if state == "missing":
                        row["lost"] += 1
                        continue
                    row["placed"] += 1
                    for ln, k in spots:
                        s = g.at(path, ln)
                        key = s.id if s is not None else f"{path}::"
                        t = touched[key]
                        t["added" if k == "+" else "removed"] += 1
                        t["lines"].append(ln)
            files.append(row)
        parts = []
        for sid, t in touched.items():
            s = lk.symbols.get(sid)
            if s is None:
                continue
            r = short(self.p, s)
            span_len = (s.span[2] - s.span[0] + 1) if s.span and s.kind != "module" else 0
            lines = sorted(set(t["lines"]))
            r.update(added=t["added"], removed=t["removed"], first=lines[0] if lines else s.span[0], lines=lines[:200],
                     new=bool(span_len) and t["removed"] == 0 and t["added"] >= span_len * .9,
                     risks=[{"key": k, "title": title, "why": why} for k, title, why in g.risk_all.get(sid, [])][:6],
                     outside=[{"key": k, "title": title, "why": why} for k, title, why in g.outside_all.get(sid, [])][:6],
                     test=is_test(s.path))
            users = [e.src for e in lk.inc.get(sid, ()) if e.conf > 0 and e.src in lk.symbols and e.src != sid]
            named = []
            for u in users:
                n = g.named(u)
                if n is not None and n.id != sid and n.id not in named:
                    named.append(n.id)
            r["users"], r["user_files"] = len(named), len({lk.symbols[u].path for u in named})
            r["callers"] = [short(self.p, lk.symbols[u]) for u in named[:6]]
            tests = self.tests_of(sid) if not r["test"] else []
            r["tests"], r["ntests"] = [short(self.p, lk.symbols[x]) for x in tests[:8]], len(tests)
            parts.append(r)
        weight = lambda r: (-(len(r["risks"]) * 3 + bool(r["outside"]) + (r["users"] > 5)), r["test"], r["path"], r["first"])
        parts.sort(key=weight)
        code_parts = [r for r in parts if not r["test"]]
        return {
            "message": about_message(self.message), "files": files, "parts": parts, "packages": deps[:40],
            "state": max(states, key=states.get) if states else "none", "states": dict(states),
            "sum": {"files": len(files), "added": sum(f["added"] for f in files), "removed": sum(f["removed"] for f in files), "parts": len(code_parts),
                    "risky": sum(1 for r in code_parts if r["risks"]), "untested": sum(1 for r in code_parts if not r["ntests"] and r["kind"] != "module"),
                    "tests": sum(1 for f in files if f["kind"] == "test"), "lost": sum(f["lost"] for f in files)},
        }

    def tests_of(self, sid, depth=4, cap=4000):
        """Test functions that reach `sid` by calls, a few steps back: the tests to run after changing it."""
        lk, seen, todo, out = self.lk, {sid}, [(sid, 0)], []
        while todo and len(seen) < cap:
            now, d = todo.pop(0)
            for e in lk.inc.get(now, ()):
                if e.conf <= 0 or e.src in seen or e.src not in lk.symbols:
                    continue
                seen.add(e.src)
                s = lk.symbols[e.src]
                if is_test(s.path):
                    n = self.g.named(e.src)
                    if n is not None and n.id not in out:
                        out.append(n.id)
                elif d + 1 < depth:
                    todo.append((e.src, d + 1))
        return out


def check(project, body, rest=""):
    """The page sends {diff}; on this computer it may ask for {git: "work" | "last" | <commit id>} instead."""
    text = str(body.get("diff") or "")
    which = str(body.get("git") or "")
    if which:
        text = from_git(project, which)
        if not text.strip():
            return {"error": "Git shows no uncommitted change here: the files are as the last commit left them." if which == "work"
                    else "That change could not be read from git here."}
    if not text.strip():
        return {"error": "There is no change in that text. Paste a diff: the lines starting with + and -, with their file names."}
    out = Change(project, text).to_json()
    if not out["files"]:
        out["error"] = "No file names were found in that text. A diff starts each file with `diff --git a/… b/…` or `--- a/…` and `+++ b/…`."
    return out


def from_git(project, which: str) -> str:
    """`git diff HEAD` ("work") or `git show` of a commit. Git is asked where it can be; where it cannot (the browser, a
    computer without git, a folder git refuses), .git is read directly. Files that look like secrets are left out."""
    if which not in ("work", "last") and not re.fullmatch(r"[0-9a-f]{4,40}", which):
        return ""
    if (project.root / ".git").exists():
        try:
            from ..ingest import git
            if which == "work":
                r = git("diff", "HEAD", "--no-color", "--no-ext-diff", "--no-textconv", cwd=project.root, timeout=60)
            else:
                r = git("show", "--no-color", "--no-ext-diff", "--no-textconv", "--format=medium", "HEAD" if which == "last" else which, cwd=project.root, timeout=60)
            if r.returncode == 0:
                return without_secrets(r.stdout)
        except Exception:
            pass
    try:
        from .gitread import repo_of
        repo = repo_of(project)
        if repo is None:
            return ""
        repo._packs = repo._refs = None
        return repo.work_diff() if which == "work" else repo.show("HEAD" if which == "last" else which)
    except Exception:
        return ""


def without_secrets(text: str) -> str:
    """A diff without the files that look like secrets (.env, keys)."""
    from ..ingest import SECRET
    out, keep = [], True
    for ln in text.split("\n"):
        if ln.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", ln)
            keep = not (m and (SECRET.search(m.group(1)) or SECRET.search(m.group(2))))
        if keep:
            out.append(ln)
    return "\n".join(out)
