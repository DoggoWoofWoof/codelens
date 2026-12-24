"""The linker: joins per-file facts into one graph of the whole repository.

resolve(ref, path) answers "what does this point at?" with a target tuple (kind, id, confidence):

    ("fn", sid, c)  ("class", sid, c)  ("inst", class sid, c)  ("var", sid, c)
    ("module", path, c)  ("dir", folder, c)  ("ext", "torch.nn.Linear", c)

Confidence is shown in the UI rather than hidden:
    2 = followed names and imports only
    1 = needed a type we inferred (x = Foo(); x.bar())
    0 = a guess: nothing known about the receiver, but only one method in the repo has that name
"""
from __future__ import annotations

import posixpath
import re
import sys
from collections import defaultdict
from dataclasses import dataclass

from .names import ClassInfo, FileFacts

JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts")
FN_KINDS = {"function", "method", "component", "hook"}
CLASS_KINDS = {"class", "interface", "struct", "enum", "type"}

# method names too common to guess from
COMMON = set("""get set add append extend insert remove pop clear copy update keys values items sort reverse index count join split
strip replace format find startswith endswith lower upper encode decode read write close open flush seek map filter reduce forEach
push shift unshift slice splice concat includes indexOf some every then catch finally toString valueOf call apply bind has delete
entries next send end on once off emit use listen start stop run init main test log error warn info debug json text status save
create load parse stringify from of is equals hashCode size length isEmpty contains put containsKey stream collect toList print
println printf render setState query execute fetch commit rollback connect all first one scalar to cuda cpu eval train step backward
item mean sum max min view reshape detach numpy float long int bool type size dim shape""".split())


@dataclass(slots=True)
class Edge:
    src: str
    dst: str
    kind: str       # call new render ref http
    conf: int
    span: tuple
    name: str = ""


class Linker:
    def __init__(self, facts: dict, aliases: list, packages: dict, modules: dict | None = None, crates: dict | None = None):
        self.facts: dict[str, FileFacts] = facts
        self.aliases = aliases           # [(base folder, pattern prefix, [target prefixes], exact)]
        self.packages = packages         # workspace package name -> folder
        self.modules = modules or {}     # go: module path -> folder, from go.mod
        self.crates = crates or {}       # rust: crate name -> folder, from Cargo.toml
        self.files = set(facts)
        self._c_mods, self._c_reached, self._c_tails = {}, {}, None   # c: #include lookups, done once each
        self._calls = {}                                     # class -> what calling one of its objects runs
        self.dirs = {posixpath.dirname(p) for p in facts}
        for d in list(self.dirs):
            while d:
                d = posixpath.dirname(d)
                self.dirs.add(d)
        self.symbols = {}
        self.classes: dict[str, ClassInfo] = {}
        self.method_index = defaultdict(list)
        self.class_index = defaultdict(list)
        self.c_functions = defaultdict(list)
        self.c_values = defaultdict(list)                   # c: top-level values made in a .c file, by name
        self.py_index = defaultdict(list)
        self.macros = defaultdict(list)                      # rust: "name!" -> symbols
        for path, f in facts.items():
            for s in f.symbols:
                self.symbols[s.id] = s
                if s.cls and s.kind == "method":
                    self.method_index[s.name].append(s.id)
                if s.kind in CLASS_KINDS:
                    self.class_index[s.name].append(s.id)
                if f.lang == "rust" and s.name[-1:] == "!":
                    self.macros[s.name].append(s.id)
                if f.lang == "c" and s.kind == "function":
                    self.c_functions[s.name].append(s.id)
                if f.lang == "c" and s.kind == "variable" and not s.parent and path.endswith(".c"):
                    self.c_values[s.name].append(s.id)
            self.classes.update(f.classes)
            if f.lang == "python":
                self._index_python(path)
        twins = defaultdict(list)                            # f, f#2, f#3: made more than once in one place
        for sid, s in self.symbols.items():
            if s.kind in ("function", "class", "struct", "enum", "type", "interface") and not s.cls:
                twins[sid.split("#")[0]].append(sid)
        self.twins = {k: v for k, v in twins.items() if len(v) > 1}
        self.folders = defaultdict(list)                     # go: folder -> its files
        for path, f in facts.items():
            if f.lang == "go":
                self.folders[posixpath.dirname(path)].append(path)
        self._memo: dict = {}
        self.keep_var = False                                # stop at a constant, not at what it holds
        self.child, self.parent = {}, {}                     # rust: (file, module name) -> file, and back
        self._found: dict = {}
        self._walked: set = set()
        self._join_modules()
        self.fits: dict = {}                                 # go, rust: interface or trait -> the types that have all of its methods
        self._join_types()
        self.out: dict[str, list] = defaultdict(list)
        self.inc: dict[str, list] = defaultdict(list)
        self.linked: set = set()                             # (from, to) for every link, to skip repeats quickly
        self.external: dict[str, set] = defaultdict(set)     # owner sid -> {"torch.cat", ...}
        self.file_imports: dict[str, dict] = {}              # path -> {path: [names]}
        self.package_use = defaultdict(set)                  # external package -> files
        self._subs: dict | None = None
        self.table_targets: dict[str, list[str]] = {}

    def _index_python(self, path):
        mod = path.rsplit(".", 1)[0]
        if mod.endswith("/__init__"):
            mod = mod[:-9]
        parts = mod.split("/")
        for i in range(len(parts)):
            self.py_index[".".join(parts[i:])].append((path, "/".join(parts[:i])))

    def _join_types(self):
        """Methods and `impl Trait for Type` that are written in another file than the type: put them where they belong."""
        for path, f in self.facts.items():
            for sid, owner in f.loose:
                t = self.resolve(("ext", owner), path) or ()
                if t[:1] == ("class",):
                    s = self.symbols[sid]
                    s.cls = t[1]
                    self.classes[t[1]].members.setdefault(s.name, sid)
                    if sid not in self.method_index[s.name]:
                        self.method_index[s.name].append(sid)
            for owner, ref, name in f.impls:
                t = self.resolve(("ext", owner), path) or ()
                if t[:1] == ("class",) and name not in self.classes[t[1]].base_names:
                    info, far = self.classes[t[1]], self.symbols[t[1]].path != path
                    info.bases.append(("at", path, ref) if far and ref else ref)
                    info.base_names.append(name)
        self._memo.clear()
        self._found.clear()
        for sid, info in self.classes.items():               # rust says it aloud: impl Trait for Type
            s = self.symbols.get(sid)
            if s is not None and s.lang == "rust" and s.kind != "interface":
                for b in info.bases:
                    t = self.resolve(b, s.path)
                    if t and t[0] == "class" and self.symbols[t[1]].kind == "interface" and sid not in self.fits.setdefault(t[1], []):
                        self.fits[t[1]].append(sid)
        go = [(sid, info) for sid, info in self.classes.items() if sid in self.symbols and self.symbols[sid].lang == "go"]
        types = [(sid, set(info.members)) for sid, info in go if self.symbols[sid].kind != "interface" and info.members]
        for sid, info in go:
            if self.symbols[sid].kind == "interface" and info.members:
                want = set(info.members)
                for b in info.bases:
                    t = self.resolve(b, self.symbols[sid].path)
                    want |= set(self.classes[t[1]].members) if t and t[0] == "class" else {"?"}
                hits = [t for t, has in types if want <= has]
                if hits:
                    self.fits[sid] = hits

    # ---------------------------------------------------------------- modules

    def module(self, level, module, path, lang):
        """(module as written, in this file) -> ("module", file) | ("dir", folder) | ("ext", name)"""
        here = posixpath.dirname(path)
        if lang == "python":
            return self._py_module(level, module, here)
        if lang in ("javascript", "typescript"):
            return self._js_module(module, here)
        if lang == "java":
            return ("ext", module)
        if lang == "c":
            key = (level, module, here)
            got = self._c_mods.get(key)
            if got is None:
                got = self._c_module(level, module, here)
                self._c_mods[key] = got
            return got
        if lang == "go":
            return self._go_package(module, here)
        if lang == "rust":
            return self._rust_module(module, path)
        return ("ext", module)

    def _go_package(self, module, here):
        for name, folder in sorted(self.modules.items(), key=lambda m: -len(m[0])):
            if module == name or module.startswith(name + "/"):
                at = posixpath.normpath(posixpath.join(folder, module[len(name) + 1:])).removeprefix("./")
                at = "" if at == "." else at
                return ("dir", at) if at in self.folders else ("ext", module)
        if not self.modules and "/" in module:               # no go.mod: the longest end of the path that is a folder here
            parts = module.split("/")
            for i in range(1, len(parts)):
                if "/".join(parts[i:]) in self.folders:
                    return ("dir", "/".join(parts[i:]))
        return ("ext", module)

    # rust: the files of a crate hang together by `mod name;`, from lib.rs or main.rs down

    def _join_modules(self):
        rust = sorted((p for p, f in self.facts.items() if f.lang == "rust"), key=lambda p: (not p.endswith("lib.rs"), p))
        for path in rust:
            for _, module, names, _ in self.facts[path].imports:
                if module.startswith("self::") and not names:
                    f = self._rust_child(path, module.split("::")[1:])
                    if f:
                        self.child[path, module.split("::")[-1]] = f
                        self.parent.setdefault(f, path)

    def _rust_child(self, path, rel):
        folder, base = posixpath.split(path)
        own = posixpath.join(folder, base[:-3])
        for at in ((folder, own) if base in ("mod.rs", "lib.rs", "main.rs") else (own, folder)):
            for cand in (posixpath.join(at, *rel) + ".rs", posixpath.join(at, *rel, "mod.rs")):
                if cand in self.files and cand != path:
                    return cand
        return None

    def _rust_parent(self, path):
        if path in self.parent:
            return self.parent[path]
        folder, base = posixpath.split(path)
        if base == "mod.rs":
            folder, base = posixpath.split(folder)
        elif base in ("lib.rs", "main.rs", "build.rs"):
            return None
        return next((c for c in (posixpath.join(folder, n) for n in ("mod.rs", "lib.rs", "main.rs")) if c in self.files and c != path), None) or \
            (folder + ".rs" if folder + ".rs" in self.files else None)

    def _rust_root(self, path):
        seen = {path}
        while True:
            up = self._rust_parent(path)
            if up is None or up in seen:
                break
            seen.add(up)
            path = up
        folder, base = posixpath.split(path)
        if base in ("lib.rs", "main.rs", "build.rs") or posixpath.basename(folder) in ("bin", "tests", "examples", "benches"):
            return path
        while folder:                                        # nobody says `mod` to this file (a macro might): the nearest crate
            for n in ("lib.rs", "main.rs", "src/lib.rs", "src/main.rs"):
                if posixpath.join(folder, n) in self.files:
                    return posixpath.join(folder, n)
            folder = posixpath.dirname(folder)
        return path

    def _rust_path(self, module, path, d=0):
        """a::b::c as it is written in a file -> a target, ("ext", ...) when it leads out of the repository, None when it gets lost."""
        head, *rest = module.split("::")
        t = None
        if head == "crate":
            t = ("module", self._rust_root(path), 2)
        elif head == "self":
            t = ("module", path, 2)
        elif head == "super":
            up = self._rust_parent(path)
            t = ("module", up, 2) if up else None
            if t is None:
                return None
        elif head in self.facts[path].top and self.facts[path].top[head] != ("imp", 0, module, "") and d < 12:
            t = self.resolve(self.facts[path].top[head], path, d + 1)
            t = t if t and t[0] not in ("var", "fn") else None          # the start of a path is never a function: rocket::build() inside fn rocket()
        if t is None and head in self.crates and head not in ("std", "core", "alloc"):
            t = next((("module", c, 2) for c in (posixpath.join(self.crates[head], n) for n in ("src/lib.rs", "lib.rs", "src/main.rs")) if c in self.files), None)
        if t is None and (path, head) in self.child:
            t = ("module", self.child[path, head], 2)
        if t is None:
            return ("ext", ".".join([head, *rest]), 2)
        for name in rest:
            t = self.member(t, name, d + 1)
            if t is None:
                return None
        return t

    def _rust_module(self, module, path):
        t = self._rust_path(module, path)
        return t[:2] if t else ("ext", module.replace("::", "."))

    def _rust_member(self, path, name, d):
        """What `name` is in a module, through every `use other::*` there."""
        if name == "super":
            up = self._rust_parent(path)
            return ("module", up, 2) if up else None
        key, first = (path, name), not self._walked
        if key in self._found:
            return self._found[key]
        if key in self._walked:
            return None
        self._walked.add(key)
        f, t = self.facts[path], None
        if name in f.top:
            t = self.resolve(f.top[name], path, d) or self._var(path, name)
        if t is None:
            c = self.child.get(key) or (self._rust_child(path, [name]) if name[:1].islower() and (path, name) not in self.child else None)
            t = ("module", c, 2) if c else None
        for _, module, names, _ in f.imports if t is None and d < 14 else ():
            if "*" in names:
                m = self._rust_path(module, path, d + 1)
                if m and m[0] != "ext" and m[1] != path:
                    t = self.member(m, name, d + 1)
                    if t:
                        break
        if first:
            self._walked.clear()
        if t is not None or first:
            self._found[key] = t
        return t

    def _py_module(self, level, module, here):
        if level:
            base = here
            for _ in range(level - 1):
                base = posixpath.dirname(base)
            target = posixpath.join(base, module.replace(".", "/")) if module else base
            for cand in (target + ".py", posixpath.join(target, "__init__.py")):
                if cand in self.files:
                    return ("module", cand)
            return ("dir", target) if target in self.dirs else ("ext", module or ".")
        best, score = None, -1
        top = module.split(".")[0]
        for p, root in self.py_index.get(module, ()):
            ancestor = root == "" or here == root or here.startswith(root + "/")
            if top in sys.stdlib_module_names and not (ancestor and root == here):
                continue
            if not ancestor and root.split("/")[-1] not in ("src", "lib", "app", "backend", "server", "python") and "." not in module:
                continue
            s = (1000 if ancestor else 0) + len(posixpath.commonprefix([root + "/", here + "/"])) - len(root) * 0.01
            if s > score:
                best, score = p, s
        if best:
            return ("module", best)
        folder = module.replace(".", "/")
        d = here
        while True:
            cand = posixpath.join(d, folder)
            if cand in self.dirs and top not in sys.stdlib_module_names:
                return ("dir", cand)
            if not d:
                break
            d = posixpath.dirname(d)
        return ("ext", module)

    def _js_file(self, target):
        target = posixpath.normpath(target)
        if target in self.files:
            return target
        for e in JS_EXTS:
            if target + e in self.files:
                return target + e
        stem, ext = posixpath.splitext(target)
        if ext in (".js", ".jsx", ".mjs"):                     # TypeScript writes ./x.js for x.ts
            for e in JS_EXTS:
                if stem + e in self.files:
                    return stem + e
        for e in JS_EXTS:
            if posixpath.join(target, "index" + e) in self.files:
                return posixpath.join(target, "index" + e)
        return None

    def _js_module(self, module, here):
        if module.startswith("."):
            f = self._js_file(posixpath.join(here, module))
            return ("module", f) if f else ("ext", module)
        for base, prefix, targets, exact in sorted(self.aliases, key=lambda a: (-len(a[0]), -len(a[1]))):
            if base and not (here == base or here.startswith(base + "/")):
                continue
            if (module == prefix) if exact else module.startswith(prefix):
                for t in targets:
                    f = self._js_file(posixpath.join(base, t + ("" if exact else module[len(prefix):])))
                    if f:
                        return ("module", f)
        for name, folder in self.packages.items():
            if module == name or module.startswith(name + "/"):
                rest = module[len(name):].lstrip("/")
                for cand in ((rest, "src/" + rest) if rest else ("src/index", "index", "lib/index", "src/main")):
                    f = self._js_file(posixpath.join(folder, cand))
                    if f:
                        return ("module", f)
        return ("ext", module)

    # --------------------------------------------------------------- resolving

    def resolve(self, ref, path, depth=0):
        if ref is None or depth > 14:
            return None
        key = (ref, path, self.keep_var)
        if key in self._memo:
            return self._memo[key]
        self._memo[key] = None           # breaks cycles
        r = self._resolve(ref, path, depth + 1)
        self._memo[key] = r
        return r

    def _resolve(self, ref, path, d):
        kind = ref[0]
        facts = self.facts.get(path)
        lang = facts.lang if facts else ""
        if kind == "sym":
            return self._symbol(ref[1], d)
        if kind == "imp":
            _, level, module, name = ref
            if lang == "java":
                return self._java_class(name, module, path) or ("ext", f"{module}.{name}", 2)
            if lang == "rust":
                t = self._rust_path(module, path, d)
                t = self.member(t, name, d) if t and name else t
                return t or (self._only_class(name or module.split("::")[-1]))
            m = self.module(level, module, path, lang)
            if m[0] == "ext":
                base = m[1]
                if name in ("", "default", "*cjs"):
                    return ("ext", base, 2)
                return ("ext", f"{base}.{name}", 2)
            if name == "":
                return (*m, 2)
            return self.member_of_module(m, name, d)
        if kind == "star" and lang == "rust":
            for _, module in ref[1]:
                m = self._rust_path(module, path, d)
                t = self.member(m, ref[2], d) if m and m[0] != "ext" else None
                if t:
                    return t
            return self._global(ref[2], path, lang) or ("ext", ref[2], 2)
        if kind == "star":
            for level, module in ref[1]:
                m = self.module(level, module, path, lang)
                if m[0] != "ext":
                    t = self.member_of_module(m, ref[2], d)
                    if t:
                        return t
            return self._global(ref[2], path, lang) or ("ext", ref[2], 2)
        if kind == "ext":
            return self._global(ref[1], path, lang) or ("ext", ref[1], 2)
        if kind == "attr":
            base = self.resolve(ref[1], path, d) if ref[1] is not None else None
            if base is None:
                return self._guess(ref[2], lang)
            t = self.member(base, ref[2], d)
            if t is None and base[0] in ("var",):
                return self._guess(ref[2], lang)
            return t
        if kind == "inst":
            b = self.resolve(ref[1], path, d)
            if b is None:
                return None
            if b[0] == "class":
                return ("inst", b[1], min(b[2], 1))
            return b if b[0] in ("ext", "inst") else None
        if kind == "ret":
            b = self.resolve(ref[1], path, d)
            if b is None:
                return None
            if b[0] == "class":
                return ("inst", b[1], min(b[2], 1))
            if b[0] == "ext":
                return ("ext", b[1] + "()", b[2])
            if b[0] == "inst" and lang == "rust" and self.symbols[b[1]].kind == "enum":
                return b                                     # Shape::Circle(2.0)
            if b[0] == "fn":
                s = self.symbols[b[1]]
                t = self.resolve(s.ret_type, s.path, d) if s.ret_type else None
                t = self.resolve(t[1][0][0], t[1][1], d) if t and t[0] == "multi" and t[1][0] else t
                return (t[0], t[1], min(t[2], 1)) if t else None
            return None
        if kind == "at":
            return self.resolve(ref[2], ref[1], d)
        if kind in ("many", "multi"):
            return (kind, (ref[1], path), 2)
        if kind in ("item", "nth"):
            b = self._value(ref[1], path, d) if kind == "nth" else self.resolve(ref[1], path, d)
            if b is None:
                return None
            if b[0] == "ext" or kind == "nth" and b[0] != "multi":
                return b if b[0] == "ext" or not ref[2] else None
            if b[0] == "many":
                return self.resolve(b[1][0], b[1][1], d)
            if b[0] == "multi":
                i = ref[2] if kind == "nth" else 0
                return self.resolve(b[1][0][i], b[1][1], d) if i < len(b[1][0]) else None
            return None
        if kind == "super":
            info = self.classes.get(ref[1])
            for b in (info.bases if info else ()):
                t = self.resolve(b, path, d)
                if t and t[0] == "class":
                    return ("inst", t[1], 2)
                if t and t[0] == "ext":
                    return t
            return None
        return None

    def _value(self, ref, path, d):
        """Like resolve, but the result list of a function stays a list."""
        if ref[0] == "ret":
            b = self.resolve(ref[1], path, d)
            s = self.symbols[b[1]] if b and b[0] == "fn" else None
            if s is not None and s.ret_type:
                return self.resolve(s.ret_type, s.path, d)
        return self.resolve(ref, path, d)

    def _symbol(self, sid, d):
        s = self.symbols.get(sid)
        if s is None:
            return None
        if s.kind in FN_KINDS:
            return ("fn", sid, 2)
        if s.kind in CLASS_KINDS:
            return ("class", sid, 2)
        if s.kind == "variable":
            if self.keep_var:
                return ("var", sid, 2)
            if sid in self.classes:
                return ("inst", sid, 2)
            t = self.resolve(s.ref, s.path, d) if s.ref and s.ref != ("sym", sid) else None
            return t if t and t[0] in ("inst", "class", "fn", "module", "many") else ("var", sid, 2)
        return None

    def _global(self, name, path, lang):
        if lang == "c":                                      # not in the headers it includes: a function, value or type made elsewhere
            here = posixpath.dirname(path)
            for kind, hits in (("fn", self.c_functions.get(name, ())), ("var", self.c_values.get(name, ())),
                               ("class", [h for h in self.class_index.get(name, ()) if self.symbols[h].lang == "c"])):
                same = [h for h in hits if posixpath.dirname(h.split("::")[0]) == here]
                if not hits or kind == "var" and len(hits) > 1 and not same:
                    continue
                if kind == "var":
                    return self._symbol((same or hits)[0], 0)
                return (kind, (same or hits)[0], 2 if len(hits) == 1 or same else 0)
        if lang == "java":
            return self._java_class(name, None, path)
        if lang == "go":
            return self._in_folder(posixpath.dirname(path), name, self.facts[path].package)
        if lang == "rust":
            if name[-1:] == "!":
                hits = self.macros.get(name, ())
                near = [h for h in hits if h.split("::")[0] == path] or hits
                return ("fn", near[0], 2 if len(near) == 1 else 0) if near else None
            t = self._rust_member(path, name, 6) if name in self.facts[path].top else None
            return t or self._only_class(name)
        return None

    def _only_class(self, name):
        hits = self.class_index.get(name, ())
        return ("class", hits[0], 1) if len(hits) == 1 else None

    def _in_folder(self, folder, name, package="", d=0):
        """A Go package is a folder: every file sees the names of the others."""
        for p in self.folders.get(folder, ()):
            f = self.facts[p]
            if name in f.top and (not package or f.package == package) and (f.top[name] or ("", ))[0] != "imp":
                t = self.resolve(f.top[name], p, d) or self._var(p, name)
                if t:
                    return t
        return None

    def _java_class(self, name, package, path):
        hits = self.class_index.get(name)
        if not hits:
            return None
        want = package if package is not None else self.facts[path].package
        for h in hits:
            if self.facts[self.symbols[h].path].package == want:
                return ("class", h, 2)
        return ("class", hits[0], 1) if len(hits) == 1 and package is None else None

    def _c_module(self, level, module, here):
        for cand in (posixpath.normpath(posixpath.join(here, module)), module):
            if cand in self.files:
                return ("module", cand)
        if self._c_tails is None:                            # file name -> the files that end in it
            self._c_tails = defaultdict(list)
            for p in self.files:
                self._c_tails[p.rsplit("/", 1)[-1]].append(p)
        hits = [p for p in self._c_tails.get(module.rsplit("/", 1)[-1], ()) if p.endswith("/" + module)] if level else []
        return ("module", min(hits, key=len)) if hits else ("ext", module)

    def _c_reach(self, path):
        """The file and the headers it includes, and theirs, each once, in the order the compiler meets them."""
        got = self._c_reached.get(path)
        if got is None:
            got, seen, todo = [], {path}, [(path, 0)]
            while todo:
                p, depth = todo.pop()
                got.append(p)
                if depth >= 14:
                    continue
                f = self.facts[p]
                more = []
                for level, module, names, _ in f.imports:
                    if "*" in names:
                        mod = self.module(level, module, p, f.lang)
                        if mod[0] == "module" and mod[1] not in seen and mod[1] in self.facts:
                            seen.add(mod[1])
                            more.append((mod[1], depth + 1))
                todo.extend(reversed(more))
            self._c_reached[path] = got
        return got

    def member_of_module(self, m, name, d):
        if m[0] == "dir" and m[1] in self.folders:
            return self._in_folder(m[1], name, d=d)
        if m[0] == "dir":
            for cand in (f"{m[1]}/{name}.py", f"{m[1]}/{name}/__init__.py"):
                if cand in self.files:
                    return ("module", cand, 2)
            return ("dir", f"{m[1]}/{name}", 2) if f"{m[1]}/{name}" in self.dirs else None
        path = m[1]
        f = self.facts[path]
        if f.lang == "rust":
            return self._rust_member(path, name, d)
        if f.lang in ("javascript", "typescript"):
            if name == "*cjs":
                if "default" in f.exports:
                    name = "default"
                else:
                    return ("module", path, 2)
            e = f.exports.get(name)
            if isinstance(e, tuple):
                mod = self.module(0, e[0], path, f.lang)
                if mod[0] == "ext":
                    return ("ext", f"{mod[1]}.{e[1]}", 2)
                return (*mod, 2) if e[1] == "*" else self.member_of_module(mod, e[1], d + 1) if d < 14 else None
            local = e or (name if name in f.top else None)
            if local is not None and local in f.top:
                t = self.resolve(f.top[local], path, d)
                return t or self._var(path, local)
            for s in f.star_exports:
                mod = self.module(0, s, path, f.lang)
                if mod[0] == "module" and mod[1] != path and d < 14:
                    t = self.member_of_module(mod, name, d + 1)
                    if t:
                        return t
            return None
        if f.lang == "c":
            for q in self._c_reach(path):
                top = self.facts[q].top
                if name in top:
                    return self.resolve(top[name], q, d) or self._var(q, name)
            return None
        if name in f.top:
            return self.resolve(f.top[name], path, d) or self._var(path, name)
        if path.endswith("/__init__.py") or path == "__init__.py":
            folder = posixpath.dirname(path)
            for cand in (posixpath.join(folder, name + ".py"), posixpath.join(folder, name, "__init__.py")):
                if cand in self.files:
                    return ("module", cand, 2)
        for level, module, names, _ in f.imports:
            if "*" in names and d < 14:
                mod = self.module(level, module, path, f.lang)
                if mod[0] != "ext" and mod[1] != path:
                    t = self.member_of_module(mod, name, d + 1)
                    if t:
                        return t
        return None

    def _var(self, path, name):
        sid = f"{path}::{name}"
        return ("var", sid, 2) if sid in self.symbols else None

    def member(self, base, name, d=0):
        kind, ident, conf = base
        if kind in ("module", "dir"):
            return self.member_of_module(base, name, d)
        if kind == "ext":
            return ("ext", f"{ident}.{name}", conf)
        if kind in ("class", "inst"):
            return self.class_member(ident, name, conf, d)
        return None

    def class_member(self, cid, name, conf, d, seen=()):
        info = self.classes.get(cid)
        if info is None or cid in seen or d > 14:
            return None
        sid = info.members.get(name)
        if sid:
            return ("fn", sid, conf)
        path = self.symbols[cid].path
        if name in info.fields and self.symbols[cid].kind == "enum" and self.symbols[cid].lang == "rust":
            return ("inst", cid, conf)                       # Shape::Circle
        if name in info.fields:
            t = self.resolve(info.fields[name], path, d) if info.fields[name] else None
            return (t[0], t[1], min(t[2], 1)) if t else None
        for b in info.bases:
            t = self.resolve(b, path, d)
            if t and t[0] == "class":
                r = self.class_member(t[1], name, conf, d + 1, (*seen, cid))
                if r:
                    return r
        return None

    def _called(self, cid):
        """What runs when an object of this class is called like a function: its __call__, or for a PyTorch module
        its forward, and for a Keras layer its call (the library's own __call__ runs those)."""
        if cid not in self._calls:
            r = self.class_member(cid, "__call__", 2, 0)
            if r is None:
                up = [a for a in self.ancestors(cid) if a not in self.symbols]
                name = "forward" if any(a.startswith(("torch.", "pytorch_lightning.", "lightning.")) for a in up) else \
                    "call" if any(a.startswith(("tensorflow.", "keras.", "tf_keras.")) for a in up) else None
                r = self.class_member(cid, name, 2, 0) if name else None
            self._calls[cid] = r[1] if r and r[0] == "fn" and r[1] in self.symbols else None
        return self._calls[cid]

    def _guess(self, name, lang):
        if name in COMMON or len(name) < 4:
            return None
        hits = self.method_index.get(name, ())
        same = lambda a, b: a == b or {a, b} <= {"javascript", "typescript"}   # a c field is not a python method
        return ("fn", hits[0], 0) if len(hits) == 1 and same(self.symbols[hits[0]].lang, lang) else None

    def ancestors(self, cid, seen=None):
        """Every base class: local ones as symbol ids, others as dotted external names."""
        seen = seen if seen is not None else []
        info = self.classes.get(cid)
        if info is None:
            return seen
        path = self.symbols[cid].path
        for ref, text in zip(info.bases, info.base_names):
            t = self.resolve(ref, path)
            name = t[1] if t else text
            if name in seen:
                continue
            seen.append(name)
            if t and t[0] == "class":
                self.ancestors(t[1], seen)
        return seen

    def subclasses(self, cid) -> list:
        """All local classes/structs built on `cid` or implementing interface/trait `cid`."""
        if self._subs is None:
            subs = defaultdict(list)
            for k in self.classes:
                for a in self.ancestors(k):
                    if a != k and a in self.classes and k not in subs[a]:
                        subs[a].append(k)
            for iface, impls in self.fits.items():
                for k in impls:
                    if k != iface and k in self.classes and k not in subs[iface]:
                        subs[iface].append(k)
            self._subs = dict(subs)
        return self._subs.get(cid, ())

    def dispatch_targets(self, sid) -> list:
        """Concrete subclass/implementer methods, or functions stored in a dispatch table variable."""
        if sid in self.table_targets:
            return self.table_targets[sid]
        s = self.symbols.get(sid)
        if s is None or s.kind != "method" or s.cls not in self.classes:
            return []
        return [m for k in self.subclasses(s.cls)
                if (m := self.classes[k].members.get(s.name)) in self.symbols and m != sid]

    # ----------------------------------------------------------------- linking

    def link(self):
        for path, f in self.facts.items():
            imps: dict = {}
            for level, module, names, _ in f.imports:
                if f.lang == "rust":
                    self._rust_import(module, names, path, imps)
                    continue
                m = self.module(level, module, path, f.lang)
                if m[0] == "module" and m[1] != path:
                    hit = False
                    if f.lang == "python" and m[1].endswith("__init__.py"):
                        for n in names:              # from pkg import submodule
                            t = self.member_of_module(m, n, 0)
                            if t and t[0] == "module" and t[1] != path:
                                imps.setdefault(t[1], []).append(n)
                                hit = True
                    if not hit or len(names) > 1:
                        imps.setdefault(m[1], []).extend(names)
                elif m[0] == "dir" and f.lang != "go":
                    for n in names:
                        t = self.member_of_module(m, n, 0)
                        if t and t[0] == "module":
                            imps.setdefault(t[1], []).append(n)
                elif m[0] == "ext":
                    self.package_use[package_name(m[1], f.lang)].add(path)
            self.file_imports[path] = imps
            for s in f.sites:
                self._site(s, path)
        self._fixtures()
        self._tables_and_events()
        for path, f in self.facts.items():
            if f.lang in ("java", "c", "go"):              # no explicit file imports there: use the calls
                for s in f.symbols:
                    for e in self.out.get(s.id, ()):
                        other = e.dst.split("::")[0]
                        if other != path and e.conf > 0:            # a guess by name alone is not a sign the file is used
                            names = self.file_imports[path].setdefault(other, [])
                            nm = self.symbols[e.dst].name
                            if nm not in names:
                                names.append(nm)

    def _fixtures(self):
        """pytest hands a test each fixture its parameters name, so `def test_x(db):` uses the fixture `db` from
        its own file, or else from the nearest conftest.py in its folder or a folder above."""
        made = defaultdict(dict)                             # file -> fixture name -> sid
        for s in self.symbols.values():
            if s.lang == "python" and s.kind in ("function", "method") and any(d.split(".")[-1] == "fixture" for d in s.decorators):
                made[s.path][s.name] = s.id
        if not made:
            return
        for s in self.symbols.values():
            if s.lang != "python" or s.kind not in ("function", "method") or not s.params:
                continue
            for p in s.params:
                name, at, conf = p[0], posixpath.dirname(s.path), 2
                sid = made.get(s.path, {}).get(name)
                while sid is None:
                    conf = 1
                    sid = made.get(posixpath.join(at, "conftest.py") if at else "conftest.py", {}).get(name)
                    if not at:
                        break
                    at = posixpath.dirname(at)
                if sid is not None and sid != s.id and (s.id, sid) not in self.linked:
                    self.add_edge(Edge(s.id, sid, "ref", conf, s.name_span, name))

    def _tables_and_events(self):
        """Resolve dispatch tables (`HANDLERS = {'a': fn}`) and event emitter/listener pairs (`emit('x')` -> `on('x', fn)`)."""
        callables = ("function", "method", "component", "hook", "class")
        for path, f in self.facts.items():
            for var_sid, refs in f.dispatch_tables.items():
                if var_sid not in self.symbols:
                    continue
                targets, seen = [], set()
                for ref in refs:
                    t = self.resolve(ref, path)
                    if t and t[0] in ("fn", "class") and t[1] in self.symbols and self.symbols[t[1]].kind in callables and t[1] not in seen:
                        seen.add(t[1])
                        targets.append(t[1])
                if len(targets) >= 2:
                    self.table_targets[var_sid] = targets

        listeners: dict[str, list[str]] = defaultdict(list)
        emits: list[tuple[str, str, tuple]] = []
        for path, f in self.facts.items():
            for kind, owner, ev, cref, span in f.events:
                if kind == "on" and cref is not None:
                    t = self.resolve(cref, path)
                    if t and t[0] in ("fn", "class") and t[1] in self.symbols and self.symbols[t[1]].kind in callables:
                        if t[1] not in listeners[ev]:
                            listeners[ev].append(t[1])
                elif kind == "emit" and owner in self.symbols:
                    emits.append((owner, ev, span))
        for owner, ev, span in emits:
            for h in listeners.get(ev, ())[:8]:
                if h != owner and (owner, h) not in self.linked:
                    self.add_edge(Edge(owner, h, "call", 1, span, ev))

    def _rust_import(self, module, names, path, imps):
        m = self._rust_path(module, path)
        if m and m[0] == "ext":
            self.package_use[package_name(m[1], "rust")].add(path)
            return
        for n in names or [""]:
            t = self.member(m, n) if m and n not in ("", "*") else m
            if t and t[0] == "ext":                          # crate::Error, which itself comes from somewhere else
                t = m
            if t and t[0] != "ext":
                f = t[1] if t[0] == "module" else self.symbols[t[1]].path if t[1] in self.symbols else None
                if f and f != path:
                    imps.setdefault(f, []).extend([n] if n else [])

    def _maybe_javafx_launch(self, s):
        if s.kind != "call" or s.owner not in self.symbols:
            return
        if s.name != "launch" and not s.name.endswith(".launch"):
            return
        ocls = self.symbols[s.owner].cls
        if ocls in self.classes and "javafx.application.Application" in self.ancestors(ocls):
            st = self.classes[ocls].members.get("start")
            if st and st != s.owner and (s.owner, st) not in self.linked:
                self.add_edge(Edge(s.owner, st, "call", 1, s.span, s.name))

    def _site(self, s, path):
        if s.ref[0] in ("sym", "imp", "star"):           # the name said is a constant: it is used here, whatever it holds
            self.keep_var = True
            try:
                v = self.resolve(s.ref, path)
            finally:
                self.keep_var = False
            if v is not None and v[0] == "var" and v[1] != s.owner and (s.owner, v[1]) not in self.linked:
                self.add_edge(Edge(s.owner, v[1], "ref", v[2], s.span, s.name))
        t = self.resolve(s.ref, path)
        if t is None:
            self._maybe_javafx_launch(s)
            return
        kind, ident, conf = t
        if kind == "ext":
            if s.kind != "ref":
                self.external[s.owner].add(ident)
                if ident == "launch" or ident.endswith(".launch"):
                    self._maybe_javafx_launch(s)
            return
        if kind == "class" and s.kind in ("call", "new"):
            ctor = self.classes[ident].members.get("__init__") or self.classes[ident].members.get("constructor") \
                or self.classes[ident].members.get(self.symbols[ident].name)
            self.add_edge(Edge(s.owner, ctor or ident, "new", conf, s.span, s.name))
        elif kind in ("fn", "class"):
            if ident == s.owner and s.kind == "ref":
                return
            if s.kind == "ref" and (s.owner, ident) in self.linked:
                return
            self.add_edge(Edge(s.owner, ident, "call" if s.kind == "new" else s.kind, conf, s.span, s.name))
            for other in self.twins.get(ident.split("#")[0], ()):   # which version exists depends on the code around them:
                if other != ident and other != s.owner:              # only the name fits, so a guess, and walks keep to the first
                    self.add_edge(Edge(s.owner, other, "call" if s.kind == "new" else s.kind, 0, s.span, s.name))
        elif kind == "var" and (s.owner, ident) not in self.linked:
            self.add_edge(Edge(s.owner, ident, "ref", conf, s.span, s.name))    # calling a constant that holds a function: it is used
        elif kind == "inst" and self.symbols[ident].lang == "rust" and self.symbols[ident].kind == "enum" and s.name in self.classes[ident].fields:
            if s.kind != "ref" or (s.owner, ident) not in self.linked:
                self.add_edge(Edge(s.owner, ident, "new" if s.kind != "ref" else "ref", conf, s.span, s.name))
        elif kind == "inst" and s.kind == "call" and self.symbols[ident].lang == "python":   # model(x): the object is called
            m = self._called(ident)
            if m is not None and m != s.owner:
                self.add_edge(Edge(s.owner, m, "call", conf, s.span, s.name))

    def add_edge(self, e: Edge):
        if e.dst not in self.symbols:
            return
        self.out[e.src].append(e)
        self.inc[e.dst].append(e)
        self.linked.add((e.src, e.dst))


def package_name(module: str, lang: str) -> str:
    if lang in ("javascript", "typescript"):
        parts = module.split("/")
        return "/".join(parts[:2]) if module.startswith("@") else parts[0]
    if lang == "java":
        return ".".join(module.split(".")[:3])
    if lang == "c":
        return module
    if lang == "go":                                         # github.com/gin-gonic/gin, but net/http
        parts = module.split("/")
        return "/".join(parts[:3 if parts[0] in ("github.com", "gitlab.com", "golang.org", "bitbucket.org") else 2 if "." in parts[0] else 9])
    if lang == "rust":
        return re.split(r"::|[.]", module)[0]
    return re.split(r"[.]", module)[0]
