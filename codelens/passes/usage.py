"""How a repository is used, and what sets each part of it going.

A program is easier to learn from the outside in: first how a person runs it and what they get, then where each run
enters the code, then what happens, in order. This pass finds:
  - the commands the README gives (with the sentence that introduces each one and the one that says what comes out),
    and the scripts in package.json, each matched to the file it runs;
  - the settings a way in reads: command-line options, sub-commands, environment variables, and the settings a script
    sets at its top;
  - the outline of a way in, from the author's own section comments: the chapters of a run;
  - what triggers a piece of code that is not simply called: a click, an event, a timer, a thread, a web request.
"""
from __future__ import annotations

import posixpath
import re

from .. import ir
from .explain import Explainer, code, first_sentence, join_and
from .notes import notes_of
from .tour import is_test, main_of, readme

SHELLS = {"", "sh", "bash", "shell", "console", "zsh", "powershell", "ps", "ps1", "cmd", "bat", "terminal", "shell-session", "text"}
TOOLS = re.compile(r"^(\$\s+|>\s+|PS[^>]*>\s*)?(\.[\\/][\w.-]+|python3?|py|pip3?|uv|poetry|conda|pipx|npm|npx|yarn|pnpm|bun|node|deno|tsx|ts-node|go|cargo|rustc|make|cmake|"
                   r"docker|docker-compose|bash|sh|git|cd|java|javac|mvn|gradle|\./gradlew|torchrun|accelerate|streamlit|uvicorn|gunicorn|flask|jupyter|gcc|cc|clang|deno|wget|curl|"
                   r"export|set|source|mkdir|cp|mv|\.\\\w+|\./\w+)\b")
SETUP = re.compile(r"^(pip3?|uv pip|uv sync|uv add|poetry (install|add)|conda|pipx|npm (i|install|ci)\b|yarn( install| add|$)|pnpm (i|install|add)\b|bun (i|install)\b|"
                   r"git clone|cd\b|mkdir|cp|mv|export|set |source|brew|apt|sudo|python3? -m (venv|pip)|.*\\python(\.exe)? -m pip|.*/python -m pip|go (get|mod|install)|cargo (build|install)|"
                   r"make( install)?$|cmake|docker build|wget|curl|chmod)\b")
TESTS = re.compile(r"^(pytest|python3? -m (pytest|unittest)|npm (run )?test|yarn test|pnpm test|go test|cargo test|make test|jest|vitest)\b")

EVENTS = {
    "click": "the person clicks it", "dblclick": "the person double-clicks it", "change": "the person changes its value", "input": "the person types into it",
    "submit": "the form is sent", "keydown": "a key is pressed", "keyup": "a key is let go", "keypress": "a key is pressed", "pointerdown": "the person presses on it",
    "mousedown": "the person presses on it", "pointerup": "the person lets go", "mouseup": "the person lets go", "pointerenter": "the pointer moves onto it",
    "mouseenter": "the pointer moves onto it", "mouseover": "the pointer moves onto it", "pointerleave": "the pointer leaves it", "mouseleave": "the pointer leaves it",
    "pointermove": "the pointer moves over it", "mousemove": "the pointer moves over it", "wheel": "the person turns the mouse wheel over it", "scroll": "it is scrolled",
    "load": "it has finished loading", "domcontentloaded": "the page has been read", "error": "something fails", "hashchange": "the part of the address after `#` changes (a link inside the page, or Back)",
    "popstate": "the person goes back or forward", "resize": "the window changes size", "message": "a message arrives", "focus": "it gets the keyboard focus",
    "blur": "it loses the keyboard focus", "toggle": "it is opened or closed", "drop": "something is dropped on it", "dragover": "something is dragged over it",
    "paste": "the person pastes", "beforeunload": "the page is about to close", "visibilitychange": "the tab is hidden or shown again", "storage": "another tab changes saved data",
    "close": "it is closed", "open": "it opens", "end": "it ends", "ended": "it ends", "data": "data arrives", "connection": "someone connects", "exit": "the program ends",
    "contextmenu": "the person right-clicks it", "touchstart": "a finger touches it", "touchend": "the finger lifts off it", "touchmove": "a finger moves on it",
    "touchcancel": "the touch is broken off", "animationend": "its animation ends", "transitionend": "its transition ends",
    # React Native
    "press": "the person taps it", "longpress": "the person presses and holds it", "pressin": "a finger goes down on it", "pressout": "the finger lifts off it",
    "changetext": "the person types into it", "submitediting": "the person presses the keyboard's done key", "endediting": "the person leaves the text box",
    "valuechange": "the person changes its value", "refresh": "the person pulls down to refresh", "endreached": "the list is scrolled near its end",
    "requestclose": "the person asks to close it (the Back button, or a swipe)",
}
LISTEN = {"addEventListener", "on", "once", "addListener", "subscribe", "listen", "bind", "connect", "observe", "onmessage", "addRoute"}
SKIP_HOLDERS = {"map", "forEach", "filter", "reduce", "some", "every", "find", "findIndex", "flatMap", "sort", "sorted", "min", "max", "sum", "any", "all", "replace", "key"}


# ---------------------------------------------------------------- commands


def readme_blocks(text: str, ok=lambda c: False):
    """(start line, commands, said before, said after) for each block of commands in a README: fenced or indented."""
    lines = text.split("\n")
    out, i, n = [], 0, len(lines)

    def para(lo, hi, step):
        got, k = [], lo
        while 0 <= k < n and k != hi:
            t = lines[k].strip()
            if not t:
                if got:
                    break
            elif t.startswith(("```", "#", "|", "<", "![")) or (re.match(r"^\s{4,}\S", lines[k]) and step < 0):
                break
            else:
                got.append(t)
            k += step
        if step < 0:
            got.reverse()
        s = " ".join(got)
        s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"\*\*|__|(?<!\w)\*(?!\s)|(?<!\s)\*(?!\w)", "", s).strip()
        return s if len(s) <= 320 else s[:320].rsplit(" ", 1)[0] + "…"

    while i < n:
        m = re.match(r"^\s*(```|~~~)\s*([\w+-]*)", lines[i])
        if m:
            lang = m[2].lower()
            j = i + 1
            while j < n and not lines[j].strip().startswith(m[1]):
                j += 1
            if lang in SHELLS:
                body = [l for l in lines[i + 1:j]]
                cmds = commands_in(body, ok)
                if cmds:
                    out.append((i + 1, cmds, para(i - 1, -1, -1), para(j + 1, n, 1)))
            i = j + 1
            continue
        if re.match(r"^( {4}|\t)\S", lines[i]) and (i == 0 or not lines[i - 1].strip()):
            j = i
            while j < n and (re.match(r"^( {4}|\t)", lines[j]) or not lines[j].strip() and j + 1 < n and re.match(r"^( {4}|\t)\S", lines[j + 1])):
                j += 1
            cmds = commands_in(lines[i:j], ok)
            if cmds:
                out.append((i + 1, cmds, para(i - 1, -1, -1), para(j, n, 1)))
            i = j
            continue
        i += 1
    return out


def commands_in(body, ok=lambda c: False) -> list:
    """Lines that look like commands a person types: [(command, its own trailing comment)].
    A line that does not begin with a known tool may still run one of the repository's own programs (`ok` says so)."""
    out, joined = [], []
    for raw in body:                                        # a line ending in \ (or ` in PowerShell) goes on in the one below
        if joined and re.search(r"[\\`^]\s*$", joined[-1]):
            joined[-1] = re.sub(r"[\\`^]\s*$", " ", joined[-1]) + raw.strip()
        else:
            joined.append(raw)
    for raw in joined:
        t = raw.strip()
        if not t or t.startswith(("#", "//", "REM ")):
            continue
        t = re.sub(r"^(\$|>|PS[^>]*>)\s+", "", t)
        if not TOOLS.match(t + " ") and not ok(t):
            return [] if not out else out                   # prose or output, not a list of commands
        cmd, _, note = t.partition(" #")
        cmd = cmd.strip()
        if re.search(r"->|=>|→", cmd):                        # a drawing of a pipeline, not a command
            return out
        if len(cmd) > 160 or "=" in cmd.split(" ")[0]:
            continue
        out.append((cmd, note.strip()))
    return out


def kind_of(cmd: str) -> str:
    c = re.sub(r"^\.?[\\/]?\.venv[\\/](Scripts|bin)[\\/]", "", cmd)
    return "test" if TESTS.match(c) else "setup" if SETUP.match(c) else "run"


class Usage:
    def __init__(self, project):
        self.p, self.lk = project, project.linker
        self.paths = set(project.facts)
        self.all = {f for f, _ in project.files}

    def file(self, rel, base="") -> str | None:
        for cand in (posixpath.normpath(posixpath.join(base, rel)), posixpath.normpath(rel)):
            cand = cand.lstrip("./") if cand.startswith("./") else cand
            if cand in self.paths:
                return cand
        return None

    def target(self, cmd: str, base="", depth=0):
        """The file a command runs, and the words after it: `python train.py config/x.py` -> ('train.py', 'config/x.py')."""
        words = cmd.replace("\\", "/").split()
        if not words:
            return None, ""
        w0 = re.sub(r"^.*/(python3?|python\.exe)$", r"\1", words[0])
        rest = words[1:]
        if w0 in ("uv", "poetry", "pipenv") and rest[:1] == ["run"]:
            return self.target(" ".join(rest[1:]), base, depth)
        if w0 in ("python", "python3", "py", "pypy", "torchrun", "accelerate", "deepspeed") or w0 in ("streamlit", "deno", "bun", "node", "tsx", "ts-node", "bash", "sh") and rest:
            k = 0
            while k < len(rest) and rest[k].startswith("-") and rest[k] != "-m":
                k += 2 if rest[k] in ("--nproc_per_node", "--config_file") and "=" not in rest[k] else 1
            if rest[k:k + 1] == ["-m"] and len(rest) > k + 1:
                mod = rest[k + 1].replace(".", "/")
                f = self.file(mod + "/__main__.py", base) or self.file(mod + ".py", base)
                return f, " ".join(rest[k + 2:])
            if rest[k:k + 1] in (["run"], ["launch"]) and w0 in ("streamlit", "deno", "accelerate"):
                k += 1
            if k < len(rest):
                return self.file(rest[k], base), " ".join(rest[k + 1:])
            return None, ""
        if w0 in ("uvicorn", "gunicorn", "hypercorn") and rest:
            mod = next((r for r in rest if ":" in r and not r.startswith("-")), "")
            return self.file(mod.split(":")[0].replace(".", "/") + ".py", base), ""
        if w0 in ("npm", "yarn", "pnpm", "bun") and depth < 3:
            name = rest[1] if rest[:1] == ["run"] and len(rest) > 1 else rest[0] if rest else "start"
            for folder, m in self.p.manifests.items():
                if not isinstance(m, dict) or (base and folder != base and not folder.startswith(base)):
                    continue
                s = (m.get("scripts") or {}).get(name)
                if isinstance(s, str):
                    f, args = self.target(s.split("&&")[-1].strip(), folder, depth + 1)
                    if f:
                        return f, args
            return None, ""
        if w0 in ("vite", "next", "react-scripts", "expo", "astro", "nuxt") or w0 == "npx" and rest[:1] and rest[0] in ("vite", "next", "expo"):
            for p in ("index.html", "src/main.tsx", "src/main.jsx", "src/main.ts", "src/main.js", "src/index.tsx", "src/index.jsx", "src/index.js", "app/layout.tsx", "pages/_app.tsx", "App.tsx", "App.js"):
                f = self.file(p, base)
                if f:
                    return f, ""
            return None, ""
        if w0 == "go" and rest[:1] == ["run"]:
            d = (rest[1] if len(rest) > 1 else ".").rstrip("/")
            d = posixpath.dirname(d) if d.endswith(".go") else d
            for p, f in self.p.facts.items():
                if f.lang == "go" and posixpath.dirname(p) == posixpath.normpath(posixpath.join(base, d)).replace(".", "") and main_of(f):
                    return p, " ".join(rest[2:])
            return None, ""
        if w0 == "cargo" and rest[:1] == ["run"]:
            if "--bin" in rest:
                b = rest[rest.index("--bin") + 1] if rest.index("--bin") + 1 < len(rest) else ""
                return self.file(f"src/bin/{b}.rs", base) or self.file(f"src/bin/{b}/main.rs", base), ""
            return self.file("src/main.rs", base), " ".join(rest[rest.index("--") + 1:]) if "--" in rest else ""
        # ./name: a launcher script next to the code (codelens.cmd, run.sh) that runs one of its files
        stem = re.sub(r"^\./|\.exe$", "", words[0])
        if depth < 2:
            for ext in (".cmd", ".bat", ".sh", ".ps1", ""):
                launcher = posixpath.normpath(posixpath.join(base, stem + ext))
                if launcher in self.all and launcher not in self.paths:
                    try:
                        text = (self.p.root / launcher).read_text("utf-8", "replace")[:4000]
                    except OSError:
                        continue
                    for ln in text.split("\n"):
                        ln = re.sub(r"%\*|\$@|\$\*|\$args|@args", "", ln).strip().strip('"')
                        ln = re.sub(r"^(@?\w*\s*)?\S*?(python3?|python\.exe|node)(\.exe)?\"?\s", r"\2 ", ln)
                        if re.match(r"(python3?|node)\s", ln):
                            f, args = self.target(ln, posixpath.dirname(launcher), depth + 1)
                            if f:
                                return f, " ".join(x for x in (args, " ".join(rest)) if x)
        # name: a program built from name.c (or a script with that name)
        for ext in ("", ".c", ".cpp", ".go", ".rs", ".py", ".sh", ".js"):
            f = self.file(stem + ext, base)
            if f and (ext in ("", ".py", ".sh", ".js") or main_of(self.p.facts[f])):
                return f, " ".join(rest)
        return None, ""

    def default(self, sid) -> str:
        """How a way in is run when the README does not say."""
        s = self.lk.symbols.get(sid)
        if s is None:
            return ""
        path, lang = s.path, self.p.facts[s.path].lang
        stem = posixpath.basename(path).rsplit(".", 1)[0]
        if path.endswith(".ipynb"):
            return "open it in Jupyter and run its cells"
        if path.endswith((".html", ".htm")):
            return f"open {path} in a browser"
        if lang == "python":
            if path.endswith("__main__.py"):
                return "python -m " + posixpath.dirname(path).replace("/", ".")
            return "python " + path
        if lang in ("c", "cpp"):
            return f"./{stem}"
        if lang == "go":
            return "go run ./" + posixpath.dirname(path) if "/" in path else "go run ."
        if lang == "rust":
            return f"cargo run --bin {stem}" if "/bin/" in path else "cargo run"
        if lang in ("javascript", "typescript"):
            return "node " + path
        return ""

    def door_of(self, path):
        if path is None:
            return None
        f = self.p.facts[path]
        m = main_of(f)
        return m.id if m else f"{path}::" if f"{path}::" in self.lk.symbols else None

    def commands(self) -> list:
        """Every command the README gives, in its order, and every package.json script."""
        out, seen = [], set()
        rd, _ = readme(self.p)
        if rd:
            try:
                text = (self.p.root / rd).read_text("utf-8", "replace")[:60000]
            except OSError:
                text = ""
            for line, cmds, before, after in readme_blocks(text, lambda c: " " in c.strip() and self.target(c)[0] is not None):
                for k, (cmd, note) in enumerate(cmds):
                    if cmd in seen:
                        continue
                    seen.add(cmd)
                    path, args = self.target(cmd)
                    out.append({"cmd": cmd, "kind": kind_of(cmd), "path": path or "", "sid": self.door_of(path) or "", "args": args,
                                "before": before if k == 0 else "", "after": after if k == len(cmds) - 1 else "", "note": note, "from": rd, "line": line})
        for folder, m in sorted(self.p.manifests.items()):
            scripts = m.get("scripts") if isinstance(m, dict) else None
            if not isinstance(scripts, dict) or folder.count("/") > 1:
                continue
            for name, s in list(scripts.items())[:12]:
                cmd = f"npm run {name}" if name not in ("start", "test") else f"npm {name}"
                if not isinstance(s, str) or cmd in seen:
                    continue
                seen.add(cmd)
                path, args = self.target(s.split("&&")[-1].strip(), folder)
                out.append({"cmd": cmd, "kind": "test" if name.startswith("test") else "setup" if name in ("build", "lint", "format", "prepare", "postinstall", "typecheck") else "run",
                            "path": path or "", "sid": self.door_of(path) or "", "args": args, "before": "", "after": "", "note": f"runs `{s[:120]}`",
                            "from": posixpath.join(folder, "package.json"), "line": 0})
        return out[:30]

    # ---------------------------------------------------------------- what a way in reads

    def options(self, sid) -> dict:
        """Command-line options, sub-commands, environment variables, and the settings a script sets at its top."""
        s = self.lk.symbols.get(sid)
        if s is None:
            return {}
        d = self.p.detail(s.path)
        body = d.file.body
        flags, subs, env, sets, override = [], [], [], [], ""
        for n in ir.walk(body):
            if isinstance(n, ir.Call):
                name = ir.dotted(n.fn) or ""
                last = name.split(".")[-1]
                if last == "add_argument" and n.args and isinstance(n.args[0], ir.Const) and isinstance(n.args[0].value, str):
                    kw = {k: v for k, v in n.kwargs if k}
                    help_ = kw.get("help")
                    flags.append({"name": " ".join(a.value for a in n.args if isinstance(a, ir.Const) and isinstance(a.value, str)),
                                  "help": help_.value if isinstance(help_, ir.Const) and isinstance(help_.value, str) else "",
                                  "default": text_of(d, kw["default"]) if "default" in kw else ""})
                elif last == "add_parser" and n.args and isinstance(n.args[0], ir.Const):
                    subs.append(str(n.args[0].value))
                elif name in ("os.environ.get", "os.getenv", "environ.get", "getenv", "env::var", "os.Getenv", "System.getenv") and n.args and isinstance(n.args[0], ir.Const):
                    env.append(str(n.args[0].value))
                elif name == "exec" and n.args and isinstance(n.args[0], ir.Call):
                    inner = n.args[0]
                    while isinstance(inner, ir.Call) and isinstance(inner.fn, ir.Attr) and inner.fn.name == "read":
                        inner = inner.fn.obj
                    if isinstance(inner, ir.Call) and ir.dotted(inner.fn) == "open" and inner.args and isinstance(inner.args[0], ir.Const):
                        override = str(inner.args[0].value)
            elif isinstance(n, ir.Binary) and n.op in ("==", "===") and any(argv_item(x) for x in (n.left, n.right)):
                other = n.right if argv_item(n.left) else n.left
                if isinstance(other, ir.Const) and isinstance(other.value, str):
                    subs.append(other.value)
            elif isinstance(n, ir.Index) and ir.dotted(n.obj) in ("os.environ", "process.env") and isinstance(n.index, ir.Const):
                env.append(str(n.index.value))
            elif isinstance(n, ir.Attr) and ir.dotted(n.obj) == "process.env":
                env.append(n.name)
        if sid.endswith("::"):
            for st in body:
                if isinstance(st, ir.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ir.Name) and simple(st.value) and st.op in ("=", ""):
                    sets.append({"name": st.targets[0].id, "value": text_of(d, st.value), "line": st.span[0],
                                 "note": next((x["text"] for x in notes_of(self.p, d).by_line.get(st.span[0], ()) if x.get("end")), "")})
        why_override = ""
        if override:
            f = self.file(override, posixpath.dirname(s.path)) or self.file(override)
            mod = self.lk.symbols.get(f"{f}::") if f else None
            why_override = first_sentence(mod.doc, 220) if mod is not None else ""
        uniq = lambda xs: list(dict.fromkeys(xs))
        return {"flags": flags[:30], "subcommands": uniq(subs)[:12], "env": uniq(env)[:16], "settings": sets[:48] if len(sets) >= 3 else [],
                "override": {"path": f if override and f else override, "says": why_override} if override else None}

    # ---------------------------------------------------------------- the chapters of a run

    def outline(self, sid) -> list:
        """The author's section comments at the top level of a way in, each with what that part of the code uses: the chapters of one run."""
        s = self.lk.symbols.get(sid)
        if s is None:
            return []
        d, fn = (self.p.detail(s.path), None) if sid.endswith("::") else self.p.function(sid)
        body = d.file.body if sid.endswith("::") else getattr(fn, "body", None)
        if not body:
            return []
        notes = notes_of(self.p, d)
        heads = []
        for k, st in enumerate(body):
            own = [x for x in notes.by_line.get(st.span[0], ()) if not x.get("end")]
            if own:
                heads.append((k, own[0]["text"], own[0]["line"]))
        if len(heads) < 2:
            return []
        out = []
        x = Explainer(self.p, d)
        edges = [e for e in self.lk.out.get(sid, ()) if e.kind in ("call", "new", "render") and e.conf > 0 and e.dst in self.lk.symbols]
        quiet = lambda st: isinstance(st, ir.Import) or isinstance(st, ir.ExprStmt) and isinstance(st.x, ir.Const)
        if heads[0][0] > 0 and not all(quiet(st) for st in body[:heads[0][0]]):
            heads.insert(0, (0, "", body[0].span[0]))
        for h, (k, title, line) in enumerate(heads):
            stop = heads[h + 1][0] if h + 1 < len(heads) else len(body)
            part = body[k:stop]
            lo, hi = part[0].span[0], part[-1].span[2]
            uses, defs = [], []
            for e in sorted(edges, key=lambda e: e.span):
                if lo <= e.span[0] <= hi:
                    t = self.lk.symbols[e.dst]
                    name = t.qual.split(".")[-2] if t.role == "constructor" and "." in t.qual else t.name
                    if name not in uses and not is_test(t.path):
                        uses.append(name)
            for st in part:
                if isinstance(st, (ir.Function, ir.Class)):
                    defs.append(st.name)
            first = ""
            if not uses and not defs:
                try:
                    st = [st for st in part if not isinstance(st, (ir.Function, ir.Class)) and not quiet(st)][0]
                    if isinstance(st, ir.If) and st.body:
                        inner = x.statement(st.body[0])
                        first = f"If {x.condition(st.test)}: {inner[:1].lower() + inner[1:]}"
                    else:
                        first = x.statement(st)
                except Exception:
                    first = ""
            title = re.sub(r"^[-=#*~_\s]+|[-=#*~_\s]+$", "", title)
            out.append({"title": title[:1].upper() + title[1:] if title else "First", "line": lo, "end": hi, "uses": uses[:6], "defines": defs[:4],
                        "first": first if len(first) <= 220 else first[:220].rsplit(" ", 1)[0] + "…"})
        return out[:40]


def argv_item(n) -> bool:
    return isinstance(n, ir.Index) and ir.dotted(n.obj) in ("sys.argv", "process.argv", "os.Args", "argv")


def simple(v) -> bool:
    if isinstance(v, ir.Const):
        return True
    if isinstance(v, ir.Unary) and isinstance(v.x, ir.Const):
        return True
    if isinstance(v, ir.Name) and v.id in ("True", "False", "None", "true", "false", "null"):
        return True
    if isinstance(v, (ir.ListLit, ir.TupleLit)) and len(v.items) <= 6 and all(isinstance(i, ir.Const) for i in v.items):
        return True
    if isinstance(v, ir.Binary) and all(isinstance(z, ir.Const) for z in (v.left, v.right)):
        return True
    return False


def text_of(d, node) -> str:
    try:
        a, b, c, e = node.span
        if a == c:
            return d.lines[a - 1][b:e].strip()[:80]
        return (d.lines[a - 1][b:] + " …").strip()[:80]
    except Exception:
        return ""


# ---------------------------------------------------------------- what sets code going


def path_to(root, span):
    """The chain of nodes from `root` (a list of statements) down to the node at `span`."""
    want = (span[0], span[1])
    end = (span[2], span[3]) if len(span) > 3 else None      # a method call is linked at its name: `go` in `this.go(x)` ends where `this.go` ends
    stack = [(n, [n]) for n in reversed(root)] if isinstance(root, list) else [(root, [root])]
    while stack:
        n, chain = stack.pop()
        sp = getattr(n, "span", None)
        if sp and isinstance(n, (ir.Call, ir.Name, ir.Attr)) and ((sp[0], sp[1]) == want or isinstance(n, ir.Attr) and end is not None and len(sp) > 3 and (sp[2], sp[3]) == end):
            return chain
        if sp and sp[0] and not (sp[0] <= want[0] <= max(sp[2], sp[0])):
            continue
        for c in reversed(list(ir.children(n))):
            stack.append((c, chain + [c]))
    return []


def event_words(ev: str, obj: str = "") -> str:
    e = ev.lower().removeprefix("on")
    if e in EVENTS:
        return EVENTS[e]
    return f"the {code(ev)} message is sent" + (f" on {code(obj)}" if obj else "")


def trigger(x, root, span, kind="call"):
    """What sets the code at `span` going, when it is not simply run in order: the innermost function it sits in, and who holds that function.
    -> (words, span of the holder) or None."""
    chain = path_to(root, span)
    if not chain:
        return None
    # a name handed over (`addEventListener("hashchange", route)`): the holder is the node above the name
    k = len(chain) - 1
    if kind == "call":
        k = max((i for i, n in enumerate(chain[:-1]) if isinstance(n, (ir.Lambda, ir.Function))), default=-1)
        if k < 0:
            return None
    fn = chain[k]
    holder = chain[k - 1] if k > 0 else None
    if isinstance(holder, ir.Lambda) and k > 1:
        fn, holder = holder, chain[k - 2]
    if holder is None:
        return None
    if isinstance(holder, ir.DictLit):
        for key, val in holder.items:
            if val is fn and isinstance(key, ir.Const) and isinstance(key.value, str) and re.match(r"on[A-Za-z]", key.value):
                return f"when {event_words(key.value[2:])}", holder.span
        return None
    if isinstance(holder, ir.JSX):                               # `<button onClick={save}>`, `<Pressable onPress={() => go()}>`
        for name, val, _ in holder.attrs:
            if val is not fn or not name:
                continue
            ev = name[2:].lower() if re.match(r"on[A-Z]", name) else ""
            if ev and (ev in EVENTS or not holder.tag_expr):
                return f"when {event_words(name[2:])}", holder.span
            if holder.tag_expr is not None and holder.tag:     # a component's own prop (`onSelect`, `renderItem`): it decides when
                return f"whenever {code(holder.tag)} calls its {code(name)} (it is handed to {code(holder.tag)}, not run on the spot)", holder.span
        return None
    if isinstance(holder, ir.Assign) and holder.value is fn and holder.targets and isinstance(holder.targets[0], ir.Attr) and re.match(r"on[a-z]", holder.targets[0].name):
        return f"when {event_words(holder.targets[0].name[2:])}", holder.span
    if isinstance(holder, ir.Call):
        name = ir.dotted(holder.fn) or ""
        last = name.split(".")[-1]
        for kname, val in holder.kwargs:
            if val is fn and kname:
                if kname == "target" and last in ("Thread", "Process", "Timer"):
                    return ("on a separate thread, alongside the rest of the program" if last != "Process" else "in a separate process"), holder.span
                if re.match(r"on[A-Z]", kname):
                    return f"when {event_words(kname[2:])}", holder.span
                if kname in ("key", "default"):
                    return None
        if last in SKIP_HOLDERS:
            return None
        if last in ("setTimeout", "after", "call_later", "Timer"):
            ms = next((a for a in holder.args[1:2] if isinstance(a, ir.Const)), None)
            return (f"a moment later (after {ms.value} ms), once the code around it has finished" if ms is not None and last == "setTimeout" else "a little later, on a timer"), holder.span
        if last == "setInterval":
            ms = next((a for a in holder.args[1:2] if isinstance(a, ir.Const)), None)
            return (f"again and again, every {ms.value} ms" if ms is not None else "again and again, on a timer"), holder.span
        if last == "requestAnimationFrame":
            return "just before the browser next draws the screen", holder.span
        if last in ("then",):
            return f"once {x.phrase(holder.fn.obj) if isinstance(holder.fn, ir.Attr) else 'the work before it'} is ready", holder.span
        if last in ("catch",):
            return "if the work before it fails", holder.span
        if last == "finally":
            return "after the work before it, whether it worked or not", holder.span
        if last in ("useEffect", "useLayoutEffect"):
            return "after the screen is drawn, and again whenever what it depends on changes", holder.span
        if last in ("register",) and name.startswith("atexit"):
            return "when the program ends", holder.span
        if last == "signal" and len(holder.args) > 1:
            return f"when the program receives the signal {x.phrase(holder.args[0])}", holder.span
        if last in LISTEN or last.startswith("on") and len(last) > 2 and last[2].isupper():
            ev = next((a.value for a in holder.args[:1] if isinstance(a, ir.Const) and isinstance(a.value, str)), "")
            if ev:
                obj = ir.dotted(holder.fn.obj) if isinstance(holder.fn, ir.Attr) else ""
                dom = obj in ("", "window", "document", "self", "globalThis") or ev.lower() in EVENTS
                return f"when {event_words(ev, '' if dom else obj)}", holder.span
            if last.startswith("on") and len(last) > 2:
                return f"when {event_words(last[2:])}", holder.span
        # handed to some other function that runs it when it chooses (`button("Open", () => open(x))`): say who, not when
        if name and last not in ("Promise", "useMemo", "useState", "partial") and any(a is fn for a in holder.args):
            return f"whenever `{name}` calls it back (it is handed to `{name}`, not run on the spot)", holder.span
    return None
