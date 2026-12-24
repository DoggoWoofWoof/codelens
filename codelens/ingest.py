"""Getting a repository onto disk and deciding which files matter.

Nothing from the repository is ever executed: we clone (hooks off, no submodules, no LFS) and read text.
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tomllib
from collections import defaultdict
from pathlib import Path

from .frontends import FRONTENDS, OTHER_LANGS

HOME = Path(__file__).resolve().parent.parent / ".cache"
OTHERS_PER_FOLDER = 25
MAX_SOURCE = 3_000_000          # bytes; bigger "source" files are nearly always generated. A minified one is left out at any size

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "site-packages", "dist", "build", "out", ".next", ".nuxt", "target",
             "__pycache__", ".cache", ".idea", ".vscode", "coverage", ".pytest_cache", ".mypy_cache", ".ruff_cache", "bower_components",
             ".gradle", ".expo", ".turbo", "Pods", ".tox", "htmlcov", ".ipynb_checkpoints", "wandb", ".eggs",
             # other people's code copied in (Redis keeps jemalloc and Lua in deps/, Go programs keep libraries in vendor/)
             "deps", "vendor", "third_party", "third-party", "thirdparty", "3rdparty"}
# Artifact/experiment dump directories skipped only when they grow large (>= DUMP_THRESHOLD files) alongside real code
DUMP_DIRS = {"outputs", "output", "results", "checkpoints", "mlruns", "logs", "saved_models", "scratch", "scratchpad", "snapshots", "anon_snapshot"}
DUMP_THRESHOLD = 40
GENERATED = re.compile(r"(\.pb\.go|\.pb\.gw\.go|(^|/)(zz_generated[^/]*|bindata|[^/]*_gen)\.go|\.min\.(js|css)|\.bundle\.js|\.d\.ts|_pb2\.py|\.generated\.\w+|-lock\.json|\.lock)$", re.I)
SECRET = re.compile(r"(^|/)(\.env(\.(?!example|sample|template)[^/]*)?|[^/]*\.(pem|key|pfx|p12)|id_rsa[^/]*|credentials\.json)$", re.I)

REMOTE = re.compile(r"^(?:https?://|git@)(?P<host>[\w.-]+)[/:](?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?(?:/tree/(?P<branch>[^\s?#]+?))?/?(?:[?#].*)?$")
SHORT = re.compile(r"^(?P<owner>\w[\w.-]*)/(?P<repo>[\w.-]+)$")


class IngestError(Exception):
    pass


def git(*args, cwd=None, timeout=600) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_LFS_SKIP_SMUDGE": "1"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=flags)


def resolve_source(source: str, refresh: bool = False) -> tuple[Path, str, str]:
    """A GitHub URL, `owner/repo`, or a local folder -> (folder, display name, origin)."""
    source = source.strip().strip('"')
    if not source:
        raise IngestError("Give me a GitHub link, owner/repo, or a folder on this computer.")
    local = Path(source).expanduser()
    if local.is_dir():
        return local.resolve(), local.resolve().name, str(local.resolve())
    m = REMOTE.match(source)
    if m is None and (s := SHORT.match(source)):
        host, owner, repo, branch = "github.com", s["owner"], s["repo"].removesuffix(".git"), None
    elif m:
        host, owner, repo, branch = m["host"], m["owner"], m["repo"], m["branch"]
    else:
        raise IngestError(f"'{source}' is not a folder on this computer or a repository link.")
    dest = HOME / "repos" / f"{owner}__{repo}{'__' + re.sub(r'[^\w.-]', '_', branch) if branch else ''}"
    url = f"https://{host}/{owner}/{repo}.git"
    if dest.is_dir() and refresh:
        r = git("pull", "--ff-only", "--depth", "1", cwd=dest)
        if r.returncode:
            raise IngestError(f"Could not update {owner}/{repo}: {last_line(r.stderr)}")
    if not dest.is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        args = ["-c", "core.symlinks=false", "-c", "core.longpaths=true", "clone", "--depth", "1", "--single-branch", "--no-tags"]
        if branch:
            args += ["--branch", branch]
        tmp = dest.with_name(dest.name + ".part")
        r = git(*args, "--", url, str(tmp))
        if r.returncode:
            raise IngestError(f"Could not clone {owner}/{repo}: {last_line(r.stderr)}")
        tmp.rename(dest)
    return dest, f"{owner}/{repo}", url


def last_line(s: str) -> str:
    lines = [ln for ln in s.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else "git gave no reason"


def list_files(root: Path) -> tuple[list, dict]:
    """The files of a folder. Uses git's view when there is one (so .gitignore counts), a plain walk otherwise."""
    names = git_names(root) if (root / ".git").exists() else None
    if names is None:
        names = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".git")]
            rel = Path(d).relative_to(root).as_posix()
            names += [f if rel == "." else f"{rel}/{f}" for f in files]
            if len(names) > 300_000:
                break
        texts = {}
        for n in names:                                         # no git here, but its .gitignore files still say what is not the project's own
            if n == ".gitignore" or n.endswith("/.gitignore"):
                try:
                    if os.lstat(root / n).st_size < 1_000_000 and (root / n).is_file() and not (root / n).is_symlink():
                        texts[n] = (root / n).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    pass
        names = unignored(names, texts)                         # the same rule as a folder picked in the browser
    base = str(root)

    def size(n):
        try:
            st = os.lstat(f"{base}/{n}")
        except OSError:
            return None
        return st.st_size if stat.S_ISREG(st.st_mode) else None
    return choose(names, size)


def _glob(p: str) -> str:
    """One .gitignore pattern as a regular expression: `*` and `?` stay inside a folder, `**` crosses folders."""
    out, i, n = [], 0, len(p)
    while i < n:
        c = p[i]
        if c == "*" and p.startswith("**", i) and (i == 0 or p[i - 1] == "/") and (i + 2 == n or p[i + 2] == "/"):
            if i + 2 == n:
                out.append(".*")                                  # `logs/**`: everything inside
                i += 2
            else:
                out.append("(?:.*/)?")                            # `**/x`, `a/**/b`: no folders or any number of them
                i += 3
            continue
        if c == "*":
            out.append("[^/]*")
            while i + 1 < n and p[i + 1] == "*":
                i += 1
        elif c == "?":
            out.append("[^/]")
        elif c == "[" and "]" in p[i + 2:]:
            j = p.index("]", i + 2)
            body = p[i + 1:j]
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body).replace("\\", "\\\\") + "]")
            i = j + 1
            continue
        elif c == "\\" and i + 1 < n:
            out.append(re.escape(p[i + 1]))
            i += 2
            continue
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def _rule(line: str):
    """(pattern, re-includes?, folders only?) for one line of a .gitignore, or None for a blank line or a comment."""
    if not line.strip() or line.startswith("#"):
        return None
    line = re.sub(r"(?<!\\)[ \t]+$", "", line)
    neg = line.startswith("!")
    if neg:
        line = line[1:]
    if line.startswith(("\\!", "\\#")):
        line = line[1:]
    folders = line.endswith("/")
    line = line.rstrip("/")
    if not line:
        return None
    anchored = "/" in line                                        # `/x` and `a/b` count from the .gitignore's folder
    body = _glob(line.lstrip("/"))
    if body.count("[^/]*") + body.count("(?:.*/)?") + body.endswith(".*") > 3:   # `*a*a*a*b` can take minutes on one long name: left out
        return None
    return re.compile(("" if anchored else "(?:.*/)?") + body), neg, folders


def unignored(names: list, ignores: dict) -> list:
    """The names git would not ignore, for a folder read without git (a folder or a zip picked in the browser).
    `ignores` maps each .gitignore's path to its text. As in git: a .gitignore counts for its own folder and below, a
    later line beats an earlier one, a deeper file beats a shallower one, and nothing inside an ignored folder comes back."""
    rules = {}
    for path, text in ignores.items():
        rules[path.rsplit("/", 1)[0] if "/" in path else ""] = [r for r in map(_rule, text.splitlines()) if r]
    if not any(rules.values()):
        return list(names)

    def ignored(item: str, folder: bool) -> bool:
        out, parts = False, item.split("/")
        for k in range(len(parts)):                               # the .gitignore of each folder above the item, top first
            for rx, neg, only in rules.get("/".join(parts[:k]), ()):
                if (folder or not only) and rx.fullmatch("/".join(parts[k:])):
                    out = not neg
        return out

    gone = {}

    def out(d: str) -> bool:
        if d not in gone:
            up = d.rsplit("/", 1)[0] if "/" in d else None
            gone[d] = (up is not None and out(up)) or ignored(d, True)
        return gone[d]
    return [n for n in names if not ("/" in n and out(n.rsplit("/", 1)[0])) and not ignored(n, False)]


def git_names(root: Path, depth: int = 0) -> list | None:
    """The files git sees in `root`. A repository kept inside it shows up in git's list only as its folder (`app/`), so
    its own files are listed from it, a few levels deep at most. An inner repository the outer one ignores is usually
    someone else's code kept beside it (cloned baselines, a paper template), so it stays out, unless the outer folder has
    almost no code of its own: then it is a wrapper around the inner one (docs and designs around `app/`)."""
    r = git("ls-files", "-co", "--exclude-standard", "-z", cwd=root, timeout=60)
    if r.returncode != 0:
        return None
    names = [x for x in r.stdout.split("\0") if x]
    if depth < 3 and sum(1 for x in names if ext_of(x) in FRONTENDS) < 5:
        ign = git("ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z", cwd=root, timeout=60)
        names += [x for x in ign.stdout.split("\0") if x.endswith("/") and x.strip("/").rsplit("/", 1)[-1] not in SKIP_DIRS] \
            if ign.returncode == 0 else []
    out = []
    for n in names:
        bare = n.rstrip("/")
        last = bare.rsplit("/", 1)[-1]
        if depth < 3 and (n.endswith("/") or "." not in last) and (root / bare / ".git").exists():
            inner = git_names(root / bare, depth + 1)
            if inner is not None:
                out += [f"{bare}/{m}" for m in inner]
                continue
        if not n.endswith("/"):
            out.append(n)
    return out


def choose(names, size) -> tuple[list, dict]:
    """([(posix path, size)], {folder: how many more non-code files it has}) of the files worth showing.
    `size(name)` gives the bytes, or None for what is not a plain file."""
    out, others, more = [], {}, {}
    names = set(names)
    copies = tuple(n[:-len("modules.txt")] for n in names if n.endswith("vendor/modules.txt"))          # go: copies of other people's packages

    def dump_root(path: str) -> str | None:
        parts = path.split("/")[:-1]
        for i, part in enumerate(parts):
            if part in DUMP_DIRS:
                return "/".join(parts[:i + 1])
        return None

    dump_counts, non_dump_code = {}, 0
    for n in names:
        parts = n.split("/")[:-1]
        if any(p in SKIP_DIRS for p in parts) or (copies and n.startswith(copies)):
            continue
        dr = dump_root(n)
        if dr is not None:
            dump_counts[dr] = dump_counts.get(dr, 0) + 1
        elif ext_of(n) in FRONTENDS:
            non_dump_code += 1
    heavy_dumps = {d for d, cnt in dump_counts.items() if cnt >= DUMP_THRESHOLD} if non_dump_code >= 3 else set()

    dup_groups = defaultdict(lambda: defaultdict(set))
    for n in names:
        parts = n.split("/")
        if len(parts) < 2 or any(p in SKIP_DIRS for p in parts[:-1]) or (copies and n.startswith(copies)):
            continue
        if dump_root(n) in heavy_dumps:
            continue
        for depth in range(min(len(parts) - 1, 4)):
            parent = "/".join(parts[:depth])
            dup_groups[parent][parts[depth]].add("/".join(parts[depth + 1:]))
    dup_roots: set[str] = set()
    for parent, kids in dup_groups.items():
        cands = [(c, rels) for c, rels in kids.items()
                 if len(rels) >= 20 and sum(1 for r in rels if ext_of(r) in FRONTENDS) >= 8]
        if len(cands) < 2:
            continue
        cands.sort(key=lambda x: (-len(x[1]), x[0]))
        kept = []
        for c, rels in cands:
            if any(len(rels & krels) / min(len(rels), len(krels)) >= 0.75 for _, krels in kept):
                dup_roots.add(f"{parent}/{c}" if parent else c)
            else:
                kept.append((c, rels))
    dup_prefixes = tuple(r + "/" for r in sorted(dup_roots))

    for n in sorted(names):
        folder, _, _ = n.rpartition("/")
        if folder and any(part in SKIP_DIRS for part in folder.split("/")) or copies and n.startswith(copies):
            continue
        dr = dump_root(n)
        if dr in heavy_dumps:
            more[dr] = more.get(dr, 0) + 1
            continue
        if dup_prefixes and n.startswith(dup_prefixes):
            hit = next(r[:-1] for r in dup_prefixes if n.startswith(r))
            more[hit] = more.get(hit, 0) + 1
            continue
        if not language(n):                 # images, data, binaries: show a few per folder, count the rest
            k = others[folder] = others.get(folder, 0) + 1
            if k > OTHERS_PER_FOLDER:
                more[folder] = more.get(folder, 0) + 1
                continue
        bytes_ = size(n)
        if bytes_ is not None:
            out.append((n, bytes_))
    return out, more


def ext_of(path: str) -> str:
    dot = path.rfind(".")
    return path[dot:].lower() if dot > path.rfind("/") + 1 else ""


def language(path: str) -> str:
    e = ext_of(path)
    return FRONTENDS[e][0] if e in FRONTENDS else OTHER_LANGS.get(e, "")


def analysable(path: str, size: int) -> bool:
    return ext_of(path) in FRONTENDS and size <= (20_000_000 if path.endswith(".ipynb") else MAX_SOURCE) and not GENERATED.search(path)


def read_source(root: Path, path: str) -> str:
    """Text of a file. Notebooks come back as one Python file with `# %%` cell markers."""
    raw = (root / path).read_bytes()
    text = raw.decode("utf-8-sig", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return notebook_to_python(text) if path.endswith(".ipynb") else text


def notebook_to_python(text: str) -> str:
    try:
        nb = json.loads(text)
    except ValueError:
        return "# This notebook is not valid JSON, so there is nothing to show.\n"
    cells = nb.get("cells")
    if cells is None:
        cells = [c for ws in nb.get("worksheets", []) for c in ws.get("cells", [])]
    out, n = [], 0
    for c in cells:
        src = c.get("source", c.get("input", ""))
        src = "".join(src) if isinstance(src, list) else str(src)
        if c.get("cell_type") == "code":
            n += 1
            out.append(f"# %% [cell {n}]")
            magic = src.lstrip().startswith("%%")
            for ln in src.split("\n"):
                s = ln.lstrip()
                out.append("# " + ln if magic or s.startswith(("!", "%", "?")) or s.endswith("??") else ln)
        elif src.strip():
            out.append("# %% [notes]")
            out += ["# " + ln for ln in src.split("\n")]
        out.append("")
    return "\n".join(out)


def looks_minified(text: str) -> bool:
    n = text.count("\n") + 1
    return len(text) > 5000 and len(text) / n > 350


def loads_jsonc(text: str):
    """JSON with comments and trailing commas (tsconfig)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
        elif text.startswith("/*", i):
            i = text.find("*/", i)
            i = n if i < 0 else i + 2
        else:
            out.append(c)
            i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


def js_config(root: Path, files: list) -> tuple[list, dict, dict]:
    """(path aliases, workspace packages, {folder: package.json}) for the linker and the tour."""
    aliases, packages, manifests = [], {}, {}
    for path, size in files:
        base = os.path.basename(path)
        folder = os.path.dirname(path).replace("\\", "/")
        if base in ("tsconfig.json", "jsconfig.json", "tsconfig.base.json", "tsconfig.app.json") and size < 100_000:
            try:
                opts = loads_jsonc(read_source(root, path)).get("compilerOptions", {}) or {}
            except (ValueError, AttributeError):
                continue
            url = os.path.normpath(os.path.join(folder, opts.get("baseUrl", "."))).replace("\\", "/")
            url = "" if url == "." else url
            for pat, targets in (opts.get("paths") or {}).items():
                exact = not pat.endswith("*")
                aliases.append((folder, pat.rstrip("*"), [_rel(url, folder, t.rstrip("*")) for t in targets], exact))
            if "baseUrl" in opts:
                aliases.append((folder, "", [_rel(url, folder, "")], False))
        elif base == "package.json" and size < 200_000:
            try:
                m = json.loads(read_source(root, path))
            except ValueError:
                continue
            if isinstance(m, dict):
                manifests[folder] = m
                if m.get("name") and folder:
                    packages[m["name"]] = folder
    folders = {f for f, *_ in aliases}
    for folder in manifests:                # "@/..." -> src/ is the convention even without a tsconfig
        if not any(f == folder for f in folders):
            aliases.append((folder, "@/", ["src/", ""], False))
    return aliases, packages, manifests


def go_and_rust(root: Path, files: list) -> tuple[dict, dict]:
    """({go module path: folder}, {rust crate name: folder}), from go.mod and Cargo.toml."""
    modules, crates = {}, {}
    for path, size in files:
        folder, _, base = path.rpartition("/")
        if base not in ("go.mod", "Cargo.toml") or size > 200_000:
            continue
        try:
            text = read_source(root, path)
            if base == "go.mod":
                m = re.search(r"^module\s+\"?([^\s\"]+)", text, re.M)
                if m:
                    modules[m[1]] = folder
            else:
                t = tomllib.loads(text)
                name = (t.get("lib") or {}).get("name") or (t.get("package") or {}).get("name")
                if name:
                    crates[name.replace("-", "_")] = folder
        except (OSError, ValueError, AttributeError):
            continue
    return modules, crates


def _rel(url, folder, target):
    full = os.path.normpath(os.path.join(url, target)).replace("\\", "/")
    full = "" if full == "." else full
    r = os.path.relpath(full or ".", folder or ".").replace("\\", "/")
    r = "" if r == "." else r
    return r + "/" if target.endswith("/") and r else r
