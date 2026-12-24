"""One opened repository: source in, linked graph out, and cached details on demand.

Memory matters on a laptop, so the full IR of a file is thrown away after its facts are extracted.
Opening a file or function re-parses just that file (milliseconds) and keeps the last few around.
"""
from __future__ import annotations

import gc
import hashlib
import pickle
import posixpath
import re
import threading
import time
from collections import Counter, OrderedDict
from functools import lru_cache
from pathlib import Path

from . import ingest, ir
from .frontends import frontend_for, missing, parse
from .lenses.dom import script_mask
from .passes import routes
from .passes.link import Linker
from .passes.names import NamePass


@lru_cache(1)
def code_version() -> str:
    h = hashlib.blake2b(digest_size=5)
    here = Path(__file__).parent
    for f in (here / "ir.py", here / "passes" / "names.py", here / "passes" / "routes.py", *sorted((here / "frontends").glob("*.py"))):
        h.update(f.read_bytes())
    return h.hexdigest()


class Detail:
    """Everything about one file: text, IR, bindings."""
    __slots__ = ("path", "text", "lines", "file", "names", "functions")

    def __init__(self, path, text, file, names):
        self.path, self.text, self.lines, self.file, self.names = path, text, text.split("\n"), file, names
        self.functions = {n.sid: n for n in ir.walk(file.body) if isinstance(n, (ir.Function, ir.Class)) and n.sid}


class Project:
    def __init__(self, source: str, root: Path, name: str, origin: str):
        self.source, self.root, self.name, self.origin = source, root, name, origin
        self.id = re.sub(r"[^\w.-]+", "-", name).strip("-").lower() + "-" + hashlib.blake2b(str(root).encode(), digest_size=3).hexdigest()
        self.stage, self.done, self.total, self.error = "Listing files", 0, 0, ""
        self.ready = False
        self.files: list = []
        self.more: dict = {}
        self.skipped: dict = {}
        self.facts: dict = {}
        self.linker: Linker | None = None
        self.web = routes.Web()
        self.manifests: dict = {}
        self.seconds = 0.0
        self.lazy: dict = {}              # results computed the first time a lens asks
        self._lru: OrderedDict = OrderedDict()
        self._big = None                  # the last big file read in detail: building it again takes seconds
        self._flows: OrderedDict = OrderedDict()
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- analysis

    def listing(self):
        return ingest.list_files(self.root)

    def say(self, stage):
        """How far along we are, for whoever is watching. The website's version also sends it to the page."""
        self.stage = stage

    def analyse(self):
        t0 = time.perf_counter()
        self.files, self.more = self.listing()
        todo = []
        for p, size in self.files:
            if ingest.analysable(p, size):
                if frontend_for(ingest.ext_of(p)) is None:
                    self.skipped[p] = f"its parser is missing (pip install {missing[ingest.ext_of(p)]})"
                    continue
                todo.append(p)
            elif ingest.ext_of(p) in ingest.FRONTENDS:
                self.skipped[p] = "generated" if ingest.GENERATED.search(p) else "too large"
        self.total = len(todo)
        self.say("Reading code")
        gc.disable()                      # millions of short-lived nodes, no cycles: refcounting is enough
        cache, fresh = self._load_cache(), {}
        try:
            for i, p in enumerate(todo):
                self.done = i
                if i % 8 == 0:
                    self.say("Reading code")
                try:
                    text = ingest.read_source(self.root, p)
                    if p.endswith((".html", ".htm")) and "<script" not in text:
                        continue
                    if ingest.looks_minified(text) and not p.endswith(".ipynb"):
                        self.skipped[p] = "minified"
                        continue
                    digest = hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=12).digest()
                    hit = cache.get(p)
                    facts = hit[1] if hit is not None and hit[0] == digest else self._build(p, text)[1].facts
                    fresh[p] = hit if hit is not None and hit[1] is facts else (digest, facts)
                    self.facts[p] = facts
                except RecursionError:
                    self.skipped[p] = "nested too deeply"
                except OSError as e:
                    self.skipped[p] = f"unreadable ({e.strerror})"
                if i % 200 == 199:
                    gc.collect(0)
        finally:
            gc.enable()
        if len(fresh) != len(cache) or any(cache.get(p) is not v for p, v in fresh.items()):
            self._save_cache(fresh)
        self.done = len(todo)
        self.say("Joining everything up")
        aliases, packages, self.manifests = ingest.js_config(self.root, self.files)
        self.linker = Linker(self.facts, aliases, packages, *ingest.go_and_rust(self.root, self.files))
        gc.disable()
        try:
            self.linker.link()
            routes.connect(self)
        finally:
            gc.enable()
        self.seconds = time.perf_counter() - t0
        self.ready = True

    # Re-opening a repo should be instant: facts are cached per file content. The cache file name
    # includes a hash of CodeLens itself, so editing a frontend or a pass starts from scratch.
    def _cache_file(self) -> Path:
        return ingest.HOME / "facts" / f"{self.id}.{code_version()}.pickle"

    def _load_cache(self) -> dict:
        try:
            with open(self._cache_file(), "rb") as f:
                return pickle.load(f)
        except Exception:                 # missing or written by something else: just parse again
            return {}

    def _save_cache(self, data):
        f = self._cache_file()
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            for old in f.parent.glob(f"{self.id}.*.pickle"):
                old.unlink(missing_ok=True)
            with open(f, "wb") as out:
                pickle.dump(data, out, protocol=pickle.HIGHEST_PROTOCOL)
        except OSError:
            pass

    def _build(self, path, text, need_routes=True):
        file = parse(text.encode("utf-8"), path, ingest.ext_of(path))
        names = NamePass(file, text.split("\n"))
        names.run()
        if need_routes:
            names.facts.web = routes.extract(file, names)
        if path.endswith((".html", ".htm")):
            names.facts.loc = sum(1 for ln in script_mask(text).split("\n") if ln.strip())
            for src in re.findall(r"""<script\b[^>]*\bsrc\s*=\s*["']([^"'{]+|\{\{[^}]*filename\s*=\s*['"][^'"]+)""", text):
                hit = self.find_asset(src, path)
                if hit is not None:
                    names.facts.imports.append((0, "./" + posixpath.relpath("/" + hit, "/" + posixpath.dirname(path)), [], 1))
        return file, names

    # ------------------------------------------------------------------ lookups

    def find_asset(self, url, path="") -> str | None:
        """The file a web address means: next to the page, in a public folder, or by its tail."""
        m = re.search(r"filename\s*=\s*['\"]([^'\"]+)", url)
        url = (m[1] if m else url).split("?")[0].split("#")[0]
        if re.match(r"[a-z]+:|//", url) or not url:
            return None
        names = self.names()
        here = posixpath.normpath(posixpath.join(posixpath.dirname(path), url.lstrip("/") if url.startswith("/") else url))
        tail = url.lstrip("./").removeprefix("static/")
        if not url.startswith("/") and here in names:
            return here
        d = posixpath.dirname(path)
        while True:
            for sub in ("public", "static", "src/assets", "assets", "app", ""):
                c = "/".join(x for x in (d, sub, tail) if x)
                if c in names:
                    return c
                c = "/".join(x for x in (d, sub, url.strip("/")) if x)
                if c in names:
                    return c
            if not d:
                return None
            d = posixpath.dirname(d)

    def names(self) -> set:
        return self.once("names", lambda: {p for p, _ in self.files})

    def has(self, path) -> bool:
        return any(p == path for p, _ in self.files)

    def detail(self, path) -> Detail:
        with self._lock:
            d = self._lru.get(path)
            if d is not None:
                self._lru.move_to_end(path)
                return d
            if self._big is not None and self._big.path == path:
                return self._big
            text = ingest.read_source(self.root, path)
            file, names = self._build(path, text, need_routes=path not in self.facts)
            d = self._lru[path] = Detail(path, text, file, names)
            if len(text) > 200_000:
                self._big = d
            while len(self._lru) > 80:
                self._lru.popitem(last=False)
            return d

    def symbol(self, sid):
        return self.linker.symbols.get(sid)

    def function(self, sid):
        """(Detail, ir.Function | ir.Class) for a symbol id."""
        s = self.symbol(sid)
        if s is None:
            return None, None
        d = self.detail(s.path)
        return d, d.functions.get(sid)

    def links(self, path) -> dict:
        """(line, col) of a name -> (symbol id, confidence, edge kind) for everything in a file that points somewhere."""
        def make():
            out = {}
            for s in self.facts[path].symbols:
                for e in self.linker.out.get(s.id, ()):
                    k = (e.span[0], e.span[1])
                    if k not in out or e.kind != "ref":
                        out[k] = (e.dst, e.conf, e.kind)
            return out
        return self.once(("links", path), make) if path in self.facts else {}

    def flow(self, sid):
        from .passes.flow import Flow
        with self._lock:
            f = self._flows.get(sid)
            if f is None:
                f = self._flows[sid] = Flow(self, sid)
                while len(self._flows) > 200:
                    self._flows.popitem(last=False)
            return f

    def once(self, key, make):
        with self._lock:
            if key not in self.lazy:
                self.lazy[key] = make()
            return self.lazy[key]

    def languages(self) -> Counter:
        c = Counter()
        for f in self.facts.values():
            c[f.lang] += f.loc
        return c


_projects: dict[str, Project] = {}


def open_project(source: str, refresh=False, background=True) -> Project:
    root, name, origin = ingest.resolve_source(source, refresh)
    p = Project(source, root, name, origin)
    if p.id in _projects and not refresh and not _projects[p.id].error:
        return _projects[p.id]
    while len(_projects) >= 3:            # keep memory flat: only the last few stay open
        _projects.pop(next(iter(_projects)))
    _projects[p.id] = p

    def work():
        try:
            p.analyse()
        except Exception as e:            # surfaced in the UI, full trace in the terminal
            import traceback
            traceback.print_exc()
            p.error = f"{type(e).__name__}: {e}"
    if background:
        threading.Thread(target=work, daemon=True).start()
    else:
        p.analyse()
    return p


def get_project(pid: str) -> Project | None:
    return _projects.get(pid)


def open_projects() -> list[Project]:
    return list(_projects.values())
