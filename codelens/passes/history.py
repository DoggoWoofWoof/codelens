"""History: what a repository's own commits teach, read from git without a model.

A commit is a worked example. Its subject says what kind of change it was (a fix, a feature, a refinement) and, for a fix,
the symptom ("fix report hang", "speed up map load"); its diff shows the code it targeted (the functions its hunks sit in)
and the lines that had to change. Reading those lines through the lever patterns Ask uses says what kind of lever real
fixes touched for each symptom: hang fixes add time limits, cost fixes change model options, blank screens stop
swallowing errors. Features say which kinds of file get changed together when something is added.

Where it shows:
  - on a question page: past fixes in the same files (guess what each changed, then read its diff), the files that
    needed the most fixes, and for "add" questions how features were added in this part;
  - `python -m codelens learn <folder> ...` or `learn --org <name>` reads many repositories into your memory file
    (~/.codelens/learned.json): per symptom, how often fixes touched each kind of lever; which kinds of file features
    change together; and the forms of lever lines fixes took out. Ask uses them on every project: levers that past
    fixes touched come first, and a line written the way fixes keep removing is marked. Only counts and line forms
    (names x, numbers 0, strings '') are kept, on your machine; no code and no commit messages.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

FIX = re.compile(r"\b(fix|fixe[sd]|bug|hotfix|regress|crash|hang|stuck|freez|memory leak|race condition|deadlock|timeout|timed out|too slow|slow (?:load|start|down)|"
                 r"speed(?:s|ing)? up|faster|perf|latenc|stale|broken|fail|wrong|incorrect|cheaper|(?:cut|reduce|lower|trim|save)s? (?:\w+ ){0,2}(?:cost|token|spend))\w*", re.I)
CODE = re.compile(r"\.(py|ts|tsx|js|jsx|mjs|go|rs|java|kt|rb|php|cs)$")
COMMENT = ("//", "#", "*", "/*", "<!--", '"""', "'''")
MAX_FILES = 25                       # a fix that touches more is a sweep or a merge of many things: it teaches little
MAX_LINES = 400


def mine(repo, n=2000, only=None, lens_ids=None):
    """Fix commits among the last n, newest first: subject, date, files, the symptoms its message names, the kinds of lever
    its changed lines touch, and a few of those lines. `only`: keep commits touching these files."""
    from .ask import COMPILED, symptoms_of
    from .gitread import Missing, hunks, lines
    ids = lens_ids or list(COMPILED)
    out = []
    for e in repo.log(n):
        subj = e["subject"]
        files = [f for f in e["files"] if CODE.search(f)]
        if not FIX.search(subj) or not files or len(e["files"]) > MAX_FILES:
            continue
        if only is not None and not (set(files) & only):
            continue
        try:
            c = repo.commit(e["sha"])
            base = repo._parent(c)
            ch = [x for x in repo.changes(base["tree"] if base else None, c["tree"]) if x[0] in files]
        except Missing:
            continue
        lens = Counter()
        shown = []
        seen = 0
        for path, old, new in ch:
            try:
                a, b = repo._bytes(old, {}), repo._bytes(new, {})
            except Missing:
                continue
            if b"\0" in a[:4000] or b"\0" in b[:4000] or len(a) + len(b) > 2_000_000:
                continue
            for ln in hunks(lines(a), lines(b)):
                if not ln or ln[0] not in "+-" or ln.startswith(("+++", "---")):
                    continue
                seen += 1
                if seen > MAX_LINES:
                    break
                text = ln[1:].strip()
                if not text or len(text) > 300:
                    continue
                hit = [l for l in ids if COMPILED[l].search(text)]
                for l in hit:
                    lens[l] += 1
                if hit and len(shown) < 6:
                    shown.append({"path": path, "sign": ln[0], "text": text[:180], "lens": hit[0]})
        out.append({"sha": e["sha"], "date": e["date"], "subject": subj[:160], "files": files[:12],
                    "symptoms": symptoms_of(subj), "lenses": dict(lens.most_common()), "lines": shown})
    return out


KINDS_CONV = {"fix": "fix", "bugfix": "fix", "hotfix": "fix", "perf": "fix", "feat": "feature", "feature": "feature",
              "refactor": "refine", "style": "refine", "chore": "refine", "docs": "refine", "test": "refine", "tests": "refine",
              "build": "refine", "ci": "refine", "revert": "fix"}
FEATURE = re.compile(r"^(add|adds|added|new|build|builds|support|introduce|implement|wire|wires|let|lets|allow|enable|show|shows|draw|draws|create)\b|\bfeat\b|\bnew\b", re.I)
REFINE = re.compile(r"\b(refactor|tidy|tidies|clean|rename|move[sd]?|simplif|split|extract|polish|restyl|reorder|dedupe|format|lint|typo|comment|docs?)\w*", re.I)
# a subject that says how the code behaves now, against how it did: "a drag no longer resets the map", "saved accounts
# always load", "the list keeps its page". Many teams (and agents) write fixes this way and never say "fix".
BEHAVIOUR = re.compile(r"\b(no longer|instead of|again|always|never|stops?|keeps?|stays?|doesn'?t|don'?t|won'?t|can'?t|only after|not (?:lost|shown|reset))\b", re.I)
CONV = re.compile(r"^(\w+)(\([^)]*\))?!?:\s*")
TARGET = re.compile(r"(?:def|class|function|func|fn|interface|type|const|let|var|public|private|protected|static)\s+(?:async\s+)?\*?\s*([A-Za-z_]\w*)")


def kind_of(subject: str) -> str:
    """fix, feature, refine or change, from the subject: a conventional prefix (fix:, feat(x):) if there is one, else its words."""
    m = CONV.match(subject)
    if m and m[1].lower() in KINDS_CONV:
        return KINDS_CONV[m[1].lower()]
    if m:                                       # a scope ("admin: add a person"): the words after it say the kind
        subject = subject[m.end():]
    if FIX.search(subject):
        return "fix"
    if REFINE.search(subject):
        return "refine"
    if BEHAVIOUR.search(subject):
        return "fix"
    if FEATURE.search(subject):
        return "feature"
    return "change"


def role(path: str) -> str:
    """What kind of file a change touched, from its path: the parts a feature usually spans."""
    from .tour import is_test
    low = path.lower()
    if is_test(path):
        return "test"
    if low.endswith((".md", ".rst", ".txt")):
        return "docs"
    if re.search(r"(^|/)(migrations?|alembic|models?|schemas?|entities|types?)(/|\.)", low) or low.endswith((".sql", ".prisma", ".d.ts")):
        return "model"
    if low.endswith((".json", ".yaml", ".yml", ".toml", ".ini", ".env", ".cfg")) or re.search(r"(^|/)(config|settings)(/|\.)", low):
        return "config"
    if low.endswith((".tsx", ".jsx", ".vue", ".svelte", ".html", ".css")) or re.search(r"(^|/)(components?|screens?|pages?|views?|ui)/", low):
        return "screen"
    if re.search(r"(^|/)(routers?|routes?|server|handlers?|controllers?|endpoints?|backend)/", low) or low.endswith((".py", ".go", ".rb", ".java", ".rs")):
        return "server"
    if CODE.search(low):
        return "client"
    return "other"


def mine_git(root, n=3000, paths=None, relative=True, branches=False):
    """Every commit among the last n (no merges), from the git program in one call with no-context diffs: its kind, the
    symptoms its subject names, the roles of the files it touched together, the functions it targeted (from the diff's
    hunk headers), the kinds of lever its changed lines touch, a few of those lines, and the forms of lever lines it took
    out for good (`gone`). `paths`: only commits touching these files (relative to root). `relative`: paths as seen from
    root, for a project that is a folder inside a bigger repository (off for a bare clone). `branches`: every branch, not
    only the one checked out (a team that works on `stage` and merges to `main` rarely has its fixes on `main` alone).
    None when git is missing."""
    args = [f"-n{n}", "--no-merges"] + (["--branches"] if branches else [])
    if paths:
        args += ["--full-diff", "--", *paths]   # the commits that touched these, read whole: a feature's other files count
    text = _git_log(root, ["-U0", "--no-ext-diff", "-p"], args, relative)
    return None if text is None else _parse(text)


def patches(root, shas, relative=True):
    """The same reading, for chosen commits only (a question page reads the few it shows, not the whole history)."""
    if not shas:
        return []
    text = _git_log(root, ["-U0", "--no-ext-diff", "-p", "--no-walk=unsorted"], list(shas), relative)
    return [] if text is None else _parse(text)


def names(root, n=3000, paths=None, relative=True):
    """Every commit among the last n with the files it touched and how (A added, M changed, D deleted), no diffs: about
    twenty times quicker than reading the diffs. None when git is missing."""
    args = [f"-n{n}", "--no-merges"]
    if paths:
        args += ["--full-diff", "--", *paths]
    text = _git_log(root, ["--name-status", "--no-renames"], args, relative)
    if text is None:
        return None
    out = []
    for block in text.split("\x1e")[1:]:
        head, _, body = block.partition("\n")
        sha, date, subj = (head.split("\x1f") + ["", "", ""])[:3]
        st = {}
        for ln in body.split("\n"):
            k, _, f = ln.partition("\t")
            if f and k[:1] in "AMDT":
                st[f] = k[:1]
        if not st or len(st) > MAX_FILES:
            continue
        out.append({"sha": sha, "date": date, "subject": subj[:160], "kind": kind_of(subj), "status": st,
                    "files": [f for f in st if CODE.search(f)]})
    return out


def _git_log(root, how, args, relative):
    git = shutil.which("git")
    if not git:
        return None
    cmd = [git, "-C", str(root), "log", "--format=%x1e%H%x1f%ad%x1f%s", "--date=short", "--no-color", *how] + (["--relative"] if relative else [])
    cmd += args
    try:
        run = subprocess.run(cmd, capture_output=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.decode("utf-8", "replace") if run.returncode == 0 else None


def _parse(text):
    """Commits from `git log -p -U0` output in the format above."""
    from .ask import COMPILED, symptoms_of
    from .explainback import shape
    out = []
    for block in text.split("\x1e")[1:]:
        head, _, body = block.partition("\n")
        sha, date, subj = (head.split("\x1f") + ["", "", ""])[:3]
        allf, files, lens, shown, targets, path, seen = [], [], Counter(), [], Counter(), None, 0
        plus = minus = born = 0
        took, put = {}, set()                      # forms of lever lines taken out, and of lines put in
        for ln in body.split("\n"):
            if ln.startswith("diff --git "):
                m = re.match(r"diff --git a/(.*?) b/(.*)$", ln)
                p_ = m[2] if m else None
                if p_:
                    allf.append(p_)
                path = p_ if p_ and CODE.search(p_) else None
                if path:
                    files.append(path)
                continue
            if path is None:
                continue
            if ln.startswith("@@"):
                ctx = ln.split("@@", 2)[-1]
                t = TARGET.search(ctx) or re.search(r"([A-Za-z_]\w*)\s*\(", ctx)
                if t:
                    targets[f"{path}::{t[1]}"] += 1
                continue
            if not ln or ln[0] not in "+-" or ln.startswith(("+++", "---")):
                continue
            seen += 1
            if ln[0] == "+":
                plus += 1
                if TARGET.match(ln[1:].strip()):
                    born += 1
            else:
                minus += 1
            if seen > MAX_LINES:
                continue
            text = ln[1:].strip()
            if not text or len(text) > 300 or text.startswith(COMMENT):    # a comment says, it does not do
                continue
            hit = [l for l in COMPILED if COMPILED[l].search(text)]
            for l in hit:
                lens[l] += 1
            if hit:
                f = shape(text)
                if ln[0] == "-":
                    took.setdefault(f, hit[0])
                else:
                    put.add(f)
                if len(shown) < 30:              # more than are shown: the page picks the ones in the files it is about
                    shown.append({"path": path, "sign": ln[0], "text": text[:180], "lens": hit[0]})
        if not allf or len(allf) > MAX_FILES:
            continue
        kind = kind_of(subj)
        if kind == "change":                   # a plain sentence: read the diff's shape instead
            kind = "feature" if born >= 1 and plus >= 3 * max(1, minus) and plus >= 15 else "refine" if born == 0 and minus >= plus * 0.6 else "change"
        gone = [f"{l}|{f}" for f, l in took.items() if f not in put][:20]     # changed, not just edited (timeout=10 -> 30 keeps its form)
        out.append({"sha": sha, "date": date, "subject": subj[:160], "kind": kind, "files": files[:12],
                    "roles": sorted({role(f) for f in allf} - {"other"}), "targets": [t for t, _ in targets.most_common(8)],
                    "symptoms": symptoms_of(subj), "lenses": dict(lens.most_common()), "lines": shown, "gone": gone})
    return out


def history_of(p, files, n=1500):
    """The commits that touched these files of a project, newest first, with the files each touched (no diffs): from git
    when it is installed, otherwise read from the .git folder by gitread (slower, so fewer commits, read whole; that is
    the path in the browser)."""
    import hashlib
    from .gitread import repo_of
    paths = sorted(files)
    if sum(len(x) + 3 for x in paths) > 20000:    # past what one command line holds on Windows: read all, keep these
        paths = None
    key = hashlib.md5("\n".join(sorted(files)).encode()).hexdigest()[:12]

    def read():
        got = names(p.root, n, paths)
        if got is not None:
            return got
        repo = repo_of(p)
        rows = mine(repo, 150, only=set(files)) if repo else []
        for r in rows:
            r.setdefault("kind", "fix")
            r.setdefault("roles", sorted({role(f) for f in r["files"]}))
            r.setdefault("targets", [])
            r.setdefault("gone", [])
        return rows
    return p.once(f"history:{key}:{n}", read)


def read_whole(p, rows):
    """The full reading (lines, levers, targets, kind by the diff's shape) of these commits, each read once per project."""
    kept = p.once("history:commits", dict)
    want = [c["sha"] for c in rows if "lines" not in c and c["sha"] not in kept]
    if want:
        for got in patches(p.root, want) or []:
            kept[got["sha"]] = got
    out = []
    for c in rows:
        whole = c if "lines" in c else kept.get(c["sha"])
        if whole:
            out.append(whole)
    return out


def past(p, files, kinds=("fix",), symptoms=(), lenses=(), k=6):
    """Past commits of these kinds in this repository that touched these files, best matches first. The list of commits
    is cheap; only the likeliest few are read whole, then ranked again by the levers their lines touch."""
    from .ask import symptoms_of
    if not files:
        return []
    fs, syms, ls = set(files), set(symptoms), set(lenses)
    feature = "feature" in kinds
    first = []
    for c in history_of(p, files):
        here = [f for f in c["files"] if f in fs]
        if not here:
            continue
        maybe = feature and c["kind"] == "change" and any(v == "A" and CODE.search(f) for f, v in c.get("status", {}).items())
        if c["kind"] not in kinds and not maybe:   # a plain sentence that adds a file may be a feature: its diff decides
            continue
        s = 3 * len(syms & set(c.get("symptoms") or symptoms_of(c["subject"]))) + min(2, len(here))
        first.append((s, c["date"], c, here))
    first.sort(key=lambda r: (r[0], r[1]), reverse=True)
    first = first[:max(3 * k, 20)]
    whole = {c["sha"]: c for c in read_whole(p, [c for _, _, c, _ in first])}
    rows = []
    for _, _, c, here in first:
        w = whole.get(c["sha"])
        if not w or w["kind"] not in kinds:
            continue
        s = 3 * len(syms & set(w["symptoms"])) + len(ls & set(w["lenses"])) + min(2, len(here))
        if s >= 2 or feature:
            rows.append((s, w["date"], w, here))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return [_about(c, here) for _, _, c, here in rows[:k]]


def _about(c, here):
    """A commit as a page about these files shows it: their lines and functions first, tests last."""
    from .tour import is_test
    hs = set(here)
    first = lambda path: (path not in hs, is_test(path))
    lines = [l for l in c["lines"] if not is_test(l["path"])] or c["lines"]     # tests only when the fix had nothing else
    return {**c, "here": here, "lines": sorted(lines, key=lambda l: first(l["path"]))[:6],
            "targets": sorted(c["targets"], key=lambda t: first(t.split("::")[0]))}


def fixes_for(p, files, symptoms, lenses, k=6):
    return past(p, files, ("fix",), symptoms, lenses, k)


def hot(p, files, k=5):
    """The files of this part that needed the most fixes: where this code has broken before is where it breaks again.
    Refinements are counted beside them (a file tidied often is one people found hard to change)."""
    fs = set(files)
    fixes, tidies = Counter(), Counter()
    for c in history_of(p, files):
        for f in set(c["files"]) & fs:
            if c["kind"] == "fix":
                fixes[f] += 1
            elif c["kind"] == "refine":
                tidies[f] += 1
    return [{"path": f, "fixes": n, "refines": tidies[f]} for f, n in fixes.most_common(k) if n >= 2]


def recipe(rows) -> list:
    """How features were added: the sets of file roles changed together, most common first, as shares."""
    c = Counter(" + ".join(r["roles"]) for r in rows if r["roles"])
    tot = sum(c.values())
    return [{"roles": k, "share": round(v / tot, 2), "n": v} for k, v in c.most_common(5)] if tot else []


def learned_recipe(d: dict) -> list:
    """The same, from every repository learned."""
    rec = {k: v for k, v in ((d.get("history") or {}).get("recipes") or {}).items() if v > 0}
    tot = sum(rec.values())
    return [{"roles": k, "share": round(v / tot, 2), "n": v} for k, v in sorted(rec.items(), key=lambda kv: -kv[1])[:5]] if tot else []


def _add(into: dict, src: dict, sign=1):
    """Add (or take away) one repository's counts, nested one level for symptom -> lever."""
    for k, v in src.items():
        if isinstance(v, dict):
            _add(into.setdefault(k, {}), v, sign)
        else:
            into[k] = into.get(k, 0) + sign * v
            if into[k] <= 0:
                del into[k]


def learn_dir(root, name, n=3000, relative=True, extra=None):
    """Read one repository's history and keep its counts in the memory file under `name`, replacing what an earlier read
    of it left (so reading again never counts twice). Returns a summary, or None when git could not read it."""
    from .explainback import LOCK, load, save
    every = mine_git(root, n, relative=relative, branches=True)
    if every is None:
        from .gitread import Folder, Repo, _git_dir
        git = _git_dir(Path(root))
        if not git:
            return None
        every = [{**x, "kind": "fix", "roles": sorted({role(f) for f in x["files"]}), "targets": [], "gone": []}
                 for x in mine(Repo(Folder(Path(root), git)), min(n, 600))]
    fx = [x for x in every if x["kind"] == "fix"]
    feats = [x for x in every if x["kind"] == "feature"]
    sym, lens, forms = defaultdict(Counter), Counter(), Counter()
    for x in fx:
        for l in x["lenses"]:
            lens[l] += 1                        # commits that touched the kind, not lines: a big diff counts once
            for s in x["symptoms"] or ["fix"]:
                sym[s][l] += 1
        for f in set(x["gone"]):
            if specific(f):
                forms[f] += 1
    mine_ = {"sym_lens": {s: dict(v) for s, v in sym.items()}, "lens": dict(lens),
             "recipes": dict(Counter(" + ".join(x["roles"]) for x in feats if x["roles"])),
             "feature_lens": dict(Counter(l for x in feats for l in x["lenses"])),
             "forms": dict(forms.most_common(300))}
    kinds = Counter(x["kind"] for x in every)
    with LOCK:
        d = load()
        h = d.setdefault("history", {})
        h.setdefault("repos", {})
        old = h["repos"].get(name)
        for part in mine_:
            h.setdefault(part, {})
            if old:
                _add(h[part], old.get(part) or {}, -1)
            _add(h[part], mine_[part])
        h["repos"][name] = {"kinds": dict(kinds), "commits_read": len(every), **(extra or {}), **mine_}
        save(d)
    return {"repo": name, "fixes": len(fx), "kinds": dict(kinds), "top": lens.most_common(6), "recipes": recipe(feats),
            "by_symptom": {s: v.most_common(3) for s, v in sym.items()}}


def slug_of(root) -> str:
    """owner/name of a folder's GitHub origin (lower case), else the folder's name: one repository read from a folder and
    from its organization keeps one entry, never two."""
    git = shutil.which("git")
    if git:
        try:
            r = subprocess.run([git, "-C", str(root), "remote", "get-url", "origin"], capture_output=True, timeout=30)
            m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", r.stdout.decode("utf-8", "replace").strip())
            if m:
                return m[1].lower()
        except (OSError, subprocess.SubprocessError):
            pass
    return Path(root).name


def learn(folders, n=3000):
    """Read the history of each folder into the memory file. Returns a summary per repository."""
    out = []
    for folder in folders:
        root = Path(folder).expanduser().resolve()
        got = learn_dir(root, slug_of(root), n)
        out.append(got or {"repo": str(root), "error": "not a git repository"})
    return out


def org_repos(org, limit=5000):
    """The repositories of a GitHub organization (or user) you can read, from the GitHub CLI: forks and empty ones left out."""
    import json
    gh = shutil.which("gh")
    if not gh:
        raise RuntimeError("Reading an organization needs the GitHub CLI: install it (https://cli.github.com) and run `gh auth login`.")
    r = subprocess.run([gh, "repo", "list", org, "--limit", str(limit), "--source", "--json", "nameWithOwner,isEmpty,pushedAt"],
                       capture_output=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or f"gh could not list {org}")
    return [x for x in json.loads(r.stdout or b"[]") if not x.get("isEmpty")]


def learn_org(org, n=3000, limit=5000, again=False, say=print):
    """Every repository of an organization, one at a time: a shallow bare clone of its last n commits into a temporary
    folder, read, then deleted. Only the counts stay, in the memory file. A repository read before and not pushed to
    since is skipped (unless `again`), so running it every month reads only what changed."""
    import tempfile
    from .explainback import load
    gh = shutil.which("gh")
    repos = org_repos(org, limit)
    seen = (load().get("history") or {}).get("repos") or {}
    say(f"{len(repos)} repositories in {org}")
    done = []
    for i, x in enumerate(repos, 1):
        name, pushed = x["nameWithOwner"].lower(), x.get("pushedAt") or ""
        if not again and seen.get(name, {}).get("pushed") == pushed:
            say(f"[{i}/{len(repos)}] {name}: read before, nothing pushed since")
            continue
        tmp = Path(tempfile.mkdtemp(prefix="codelens-learn-"))
        try:
            dest = tmp / "repo.git"
            r = subprocess.run([gh, "repo", "clone", name, str(dest), "--", "--bare", "--quiet", "--no-tags", f"--depth={n}",
                                "--no-single-branch"], capture_output=True, timeout=1800)   # every branch, as a local read sees
            if r.returncode != 0:
                say(f"[{i}/{len(repos)}] {name}: could not clone ({r.stderr.decode('utf-8', 'replace').strip()[:120]})")
                continue
            got = learn_dir(dest, name, n, relative=False, extra={"pushed": pushed})
            if got:
                done.append(got)
                say(f"[{i}/{len(repos)}] {name}: {got['kinds']}")
        except subprocess.TimeoutExpired:
            say(f"[{i}/{len(repos)}] {name}: took too long, left out")
        finally:
            remove(tmp)
    return done


def remove(path):
    """Delete a folder git wrote. Git makes its object files read-only, which a plain rmtree cannot delete on Windows:
    make each writable and try again, so no clone is left behind."""
    import os
    import stat

    def again(func, p, *_):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    try:
        shutil.rmtree(path, onexc=again)
    except TypeError:                            # before Python 3.12
        shutil.rmtree(path, onerror=again)
    except OSError:
        pass


def prior(d: dict, symptoms, lens: str) -> float:
    """How much more often past fixes for these symptoms touched this kind of lever than fixes in general, from every
    repository learned (the lift: 1 is no more than usual). A share alone would put the commonest kind first for every
    symptom; the lift puts first what is particular to it: time limits for hangs, model options for cost. 1 with too
    little evidence."""
    sl = (d.get("history") or {}).get("sym_lens") or {}
    every = Counter()
    for row in sl.values():
        every.update({k: max(0, v) for k, v in row.items()})
    tot = hit = 0
    for s in symptoms or ["fix"]:
        row = sl.get(s) or {}
        tot += sum(max(0, v) for v in row.values())
        hit += max(0, row.get(lens, 0))
    if tot < 10 or not every:
        return 1.0
    k, all_ = len(every), sum(every.values())
    return ((hit + 1) / (tot + k)) / ((every[lens] + 1) / (all_ + k))


def specific(form: str) -> bool:
    """A form says something only with words left in it: a lever's own name (timeout, catch, except) or two kept words
    (catch ... null). `x('')` or `await x(x=0)` would match half of any codebase."""
    from .explainback import KEEP_NAMES, KEYWORDS
    words = re.findall(r"[A-Za-z_]\w*", form.split("|", 1)[-1])
    kept = [w for w in words if w != "x"]
    return any(w in KEEP_NAMES for w in kept) or len(set(w for w in kept if w in KEYWORDS)) >= 2


def removed_by(d: dict, lens: str, text: str) -> int:
    """How many fixes, across every repository learned, took out a line of this form: a line written the way fixes
    keep removing is a suspect wherever it appears."""
    from .explainback import shape
    f = f"{lens}|{shape(text)}"
    n = ((d.get("history") or {}).get("forms") or {}).get(f, 0)
    return n if n >= 2 and specific(f) else 0
