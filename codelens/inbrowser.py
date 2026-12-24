"""CodeLens inside a browser tab: what is different when there is no computer underneath, only a web page.

web/engine/worker.js starts Python (Pyodide) in a background worker and loads this module. Three things are special here:
  - the parsers are the same tree-sitter grammars, but built for the web and run by web/engine/trees.js, so `tree_sitter` itself is a small
    stand-in that reads the trees that file hands over;
  - files come from GitHub or from a folder the reader picked, and arrive a few at a time;
  - nothing can be stored on disk, so what is worth keeping is handed back to the page.
"""
from __future__ import annotations

import gc
import json
import shutil
import sys
from pathlib import Path
from struct import Struct
from types import ModuleType

# ------------------------------------------------------------- tree_sitter, as far as CodeLens uses it

_row = Struct("11i").unpack_from
WIDTH = 44                                                   # bytes
_words: dict = {}                                            # grammar -> (type names, {field name: number})


class Source:
    """What all nodes of one tree share. It knows no nodes, so a finished tree disappears at once."""
    __slots__ = ("src", "rows", "types", "fields")

    def __init__(self, src, rows, types, fields):
        self.src, self.rows, self.types, self.fields = src, rows, types, fields


class Node:
    __slots__ = ("_s", "id", "type", "start_byte", "end_byte", "start_point", "end_point", "is_named", "is_missing", "has_error", "_field", "_next", "_up", "_kids", "_named")

    def __init__(self, s, i):
        self._s, self.id = s, i
        t, self.start_byte, self.end_byte, r0, c0, r1, c1, self._field, flags, self._next, self._up = _row(s.rows, i * WIDTH)
        self.type, self.start_point, self.end_point = s.types[t], (r0, c0), (r1, c1)
        self.is_named, self.is_missing, self.has_error = flags & 1 == 1, flags & 2 == 2, flags & 4 == 4
        self._kids = self._named = None

    @property
    def children(self):
        kids = self._kids
        if kids is None:
            kids, s, i, end = [], self._s, self.id + 1, self._next
            while i < end:
                n = Node(s, i)
                kids.append(n)
                i = n._next
            self._kids = kids
        return kids

    @property
    def named_children(self):
        if self._named is None:
            self._named = [n for n in self.children if n.is_named]
        return self._named

    @property
    def child_count(self):
        return len(self.children)

    @property
    def named_child_count(self):
        return len(self.named_children)

    @property
    def parent(self):
        return Node(self._s, self._up) if self._up >= 0 else None

    @property
    def prev_sibling(self):
        last = None
        for n in self.parent.children if self._up >= 0 else ():
            if n.id == self.id:
                break
            last = n
        return last

    @property
    def text(self):
        return self._s.src[self.start_byte:self.end_byte]

    def child_by_field_name(self, name):
        f = self._s.fields.get(name)
        if f is not None:
            for n in self._kids or self.children:
                if n._field == f:
                    return n
        return None

    def children_by_field_name(self, name):
        f = self._s.fields.get(name)
        return [n for n in self.children if n._field == f] if f is not None else []

    def __eq__(self, other):
        return isinstance(other, Node) and other.id == self.id and other._s is self._s

    def __hash__(self):
        return self.id


class Tree:
    def __init__(self, root):
        self.root_node = root


class Parser:
    def __init__(self, grammar):
        self.grammar = grammar

    def parse(self, src: bytes) -> Tree:
        import _codelens_page as trees                       # the functions of trees.js, put there by worker.js
        g = self.grammar
        if g not in _words:
            types, fields = trees.words(g).to_py()
            _words[g] = [sys.intern(t) for t in types], {f: i for i, f in enumerate(fields) if f}
        rows = trees.tree(g, src.decode("utf-8", "replace"))
        return Tree(Node(Source(src, rows.to_bytes(), *_words[g]), 0))


def stand_in():
    """Make `import tree_sitter` and the grammar modules find the code above."""
    def module(name, **names):
        m = sys.modules[name] = ModuleType(name)
        m.__dict__.update(names)
    module("tree_sitter", Language=lambda name: name, Parser=Parser)
    for g in ("python", "javascript", "java", "c", "go", "rust"):
        module(f"tree_sitter_{g}", language=lambda g=g: g)
    module("tree_sitter_typescript", language_typescript=lambda: "typescript", language_tsx=lambda: "tsx")


# ------------------------------------------------------------------- what the worker asks for

def warm():
    """Load the parts the first page needs while the reader is still typing an address."""
    sys.setrecursionlimit(6000)
    from importlib import import_module

    from . import api
    from .frontends import FRONTENDS
    api.ASSETS = "cl-asset:"
    for m in {m for _, m, _ in FRONTENDS.values()}:
        import_module(f"codelens.frontends.{m}")


def compiled() -> str:
    """The files Python made of our source text, so the next visit need not make them again."""
    return json.dumps([f.as_posix() for f in Path("/app/codelens").rglob("*.pyc")])


def skipped_folders() -> str:
    from .ingest import SKIP_DIRS
    return json.dumps(sorted(SKIP_DIRS))


def unignored(names: str, ignores: str) -> str:
    """A folder or a zip from this computer, without what its .gitignore files leave out: git would not show it either."""
    from . import ingest
    return json.dumps(ingest.unignored(json.loads(names), json.loads(ignores)))


def choose(files: str, how: str) -> str:
    """The files worth listing, out of all names (or [name, size] pairs) a repository has."""
    from . import ingest
    rows = json.loads(files)
    sizes = dict.fromkeys(rows, 0) if how == "names" else {p: n or 0 for p, n in rows}
    out, more = ingest.choose(sizes, sizes.get)
    return json.dumps({"files": out, "more": more})


BIG_FILES, BIG_BYTES, OTHERS = 3000, 25_000_000, 900
SMALL = {"css": 400_000, "html": 400_000, "json": 60_000, "markdown": 100_000, "toml": 60_000, "go.mod": 60_000, "yaml": 60_000}


def plan(files: str) -> str:
    """Which files to fetch before reading starts: all the code, then the style sheets, pages and settings that explain it."""
    from . import ingest
    from .frontends import needs
    rows = json.loads(files)
    code = [(p, n) for p, n in rows if ingest.analysable(p, n)]
    other = [p for p, n in sorted(rows, key=lambda r: (r[0].count("/"), r[0])) if not ingest.analysable(p, n) and n <= SMALL.get(ingest.language(p), 0) and not ingest.SECRET.search(p) and not ingest.GENERATED.search(p)]
    out = {"first": [p for p, _ in code] + other[:OTHERS], "grammars": sorted({g for p, _ in code for g in needs(p)} | {"python"})}
    size = sum(n for _, n in code if n < ingest.MAX_SOURCE)
    if len(code) > BIG_FILES or size > BIG_BYTES:
        parts: dict = {}
        for p, n in code:
            folder = p.split("/")[0] if "/" in p else ""
            parts.setdefault(folder, [0, 0])
            parts[folder][0] += 1
            parts[folder][1] += n
        for _ in range(3):                                   # a folder that holds nearly everything is no choice at all: look inside it
            top = max(parts, key=lambda k: parts[k][1])
            if not top or parts[top][1] < 0.6 * size:
                break
            del parts[top]
            for p, n in code:
                if p.startswith(top + "/"):
                    rest = p[len(top) + 1:]
                    k = f"{top}/{rest.split('/')[0]}" if "/" in rest else top
                    parts.setdefault(k, [0, 0])
                    parts[k][0] += 1
                    parts[k][1] += n
        rows = [[k, *v] for k, v in parts.items() if k]
        out["big"] = {"files": len(code), "bytes": size, "parts": sorted(rows, key=lambda r: -r[2])[:14]}
    return json.dumps(out)


_facts = None                                                # what reading found, on its way to the browser's own storage


def read(pid: str, name: str, origin: str, picked: str, facts) -> str:
    from . import project
    import pickle

    import _codelens_page as page
    given = facts.to_bytes() if facts is not None else b""
    picked = json.loads(picked)

    class Tab(project.Project):
        def listing(self):
            return [(p, n) for p, n in picked["files"]], picked["more"]

        def say(self, stage):
            self.stage = stage
            page.say(stage, self.done, self.total)

        def _load_cache(self):
            try:
                version, data = pickle.loads(given) if given else ("", {})
            except Exception:                                # written by an older CodeLens: just read again
                return {}
            return data if version == project.code_version() else {}

        def _save_cache(self, data):
            global _facts
            _facts = pickle.dumps((project.code_version(), data), protocol=pickle.HIGHEST_PROTOCOL)

    p = Tab(pid, Path("/repos") / pid, name, origin)
    p.id = pid
    p.git_store = Bridge(pid)
    p.analyse()
    project._projects[pid] = p
    return json.dumps({"lines": sum(p.languages().values()), "files": len(p.facts), "facts": _facts is not None})


class Bridge:
    """The .git folder and working tree of a folder picked in the browser, for gitread: web/engine/worker.js reads them a
    slice at a time while Python waits."""

    def __init__(self, pid):
        from .ingest import SKIP_DIRS
        self.pid, self.skip = pid, SKIP_DIRS

    @staticmethod
    def _bytes(b):
        if b is None:
            return None
        out = b.to_bytes()
        b.destroy()
        return out

    def read(self, rel):
        import _codelens_page as page
        return self._bytes(page.git_read(self.pid, rel, 0, -1))

    def read_at(self, rel, at, n):
        import _codelens_page as page
        return self._bytes(page.git_read(self.pid, rel, at, at + n)) or b""

    def names(self, rel):
        import _codelens_page as page
        return json.loads(page.git_names(self.pid, rel))

    def stat(self, path):
        import _codelens_page as page
        s = page.work_stat(self.pid, path)
        return None if s is None else tuple(json.loads(s))

    def work(self, path):
        import _codelens_page as page
        return self._bytes(page.work_read(self.pid, path))

    def seen(self, path):
        """The worker looks in every folder but these (sources.js), so a tracked file missing elsewhere is gone."""
        return not any(d in self.skip or d.startswith(".git") for d in path.split("/")[:-1])


def git_tracked(pid: str) -> str:
    """The files `git diff HEAD` looks at, for the worker to find on disk first. Packs and refs are read again, as they may
    have changed since the folder was opened."""
    from . import project
    from .passes.gitread import repo_of
    p = project.get_project(pid)
    try:
        repo = repo_of(p) if p is not None else None
        if repo is None:
            return "[]"
        repo._packs = repo._refs = None
        return json.dumps(repo.tracked())
    except Exception:
        return "[]"


def take_facts() -> bytes:
    global _facts
    out, _facts = _facts, None
    return out


def close(pid: str):
    from . import api, project
    project._projects.pop(pid, None)
    for k in [k for k, v in api.sessions.items() if v[2] == pid]:
        del api.sessions[k]
    shutil.rmtree(f"/repos/{pid}", ignore_errors=True)
    gc.collect()


def listed(pid: str, path: str) -> bool:
    from . import ingest, project
    p = project.get_project(pid)
    return p is not None and path in p.names() and not ingest.SECRET.search(path)


def is_picture(pid: str, path: str) -> bool:
    from . import api
    return api.picture(api.project(pid), path)


def answer(pid: str, what: str, q: str, body: str | None):
    """(status, JSON text), the way the server would have said it."""
    from . import api
    try:
        return 200, api.answer(pid, what, json.loads(q), json.loads(body) if body else None)
    except api.Stop as e:
        return e.status, json.dumps({"detail": e.text})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return 500, json.dumps({"detail": f"CodeLens hit a problem here: {type(e).__name__}: {e}"})
