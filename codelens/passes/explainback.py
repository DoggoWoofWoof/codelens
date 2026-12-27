"""Explain it back: the finish line of a question is your own explanation, checked against the code, not a model's.

A suspect is not a finding. Before CodeLens says "you can explain this", you write the cause as a chain, one step a line,
each step pointing at a `path:line` and saying what happens there. Every check is deterministic:

  - the line exists, and the words you use for it are on it or in the function holding it (you read it, not guessed it);
  - each step is joined to the one before: same file, one imports the other, a request from one is answered by the other,
    or one names the other's function (the run can actually go from one to the next);
  - you name an experiment (a log, a timing, a test) and where it goes, and answer a what-if.

The memory: every time you mark a lever "real cause" or "not it", the verdict is kept in a plain JSON file in your home
folder (~/.codelens/learned.json, or $CODELENS_HOME). It holds counts per kind of lever and per form of line, and patterns
you add yourself. Ask reads it on every project: the levers that turned out to matter rise, forms you called "not it"
three times sink out of view, and a pattern you add once is found everywhere after. The file is yours to read, edit and
carry between machines; nothing in it goes anywhere else.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from .course import read_text

LOCK = threading.Lock()
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
REF = re.compile(r"([\w./\[\]()@+-]+\.[A-Za-z]{1,5}):(\d+)")
FILLER = set("""the and that this then with from into when where which what will would calls call called returns return
sets set gets get runs run line here there because after before goes sends send reads read writes write file function method
value values data does done not its it's are was were has have had can could should for but all any one two uses use used
makes make made back out only also just very more less than them they their""".split())
EXPERIMENT = re.compile(r"\b(log|print|console|timing|timer|time|measure|test|assert|breakpoint|debugger|profile|trace|count|perf|bisect|revert|disable|comment)\w*", re.I)
KEEP_NAMES = {"fetch", "timeout", "retry", "cache", "model", "max_tokens", "Promise", "all", "gather", "catch", "except"}
KEYWORDS = {"await", "async", "return", "try", "pass", "null", "None", "undefined", "new", "throw", "raise", "if", "else", "def", "function", "const", "let"}


# ---------------------------------------------------------------------- the memory
def home() -> Path:
    return Path(os.environ.get("CODELENS_HOME") or Path.home() / ".codelens")


def load() -> dict:
    try:
        d = json.loads((home() / "learned.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("version", 1)
    d.setdefault("lenses", {})          # lens -> {"real": n, "not": n}
    d.setdefault("patterns", {})        # "lens|shape" -> {"real": n, "not": n, "seen": example}
    d.setdefault("added", [])           # [{"lens", "pattern", "note"}] patterns you taught it
    d.setdefault("chains", [])          # finished explanations
    return d


def save(d: dict) -> None:
    try:
        home().mkdir(parents=True, exist_ok=True)
        tmp = home() / "learned.json.tmp"
        with tmp.open("w", encoding="utf-8") as f:     # written as it is made, not built whole first
            json.dump(d, f, indent=1, ensure_ascii=False)
        tmp.replace(home() / "learned.json")
    except OSError:
        pass                            # a read-only home (the in-browser engine) keeps nothing; the page still works


def shape(text: str) -> str:
    """A line reduced to its form, so one verdict counts for every line written the same way: names become x, numbers 0,
    strings ''. Two `.catch(() => null)` lines share a shape; so do two fetches of different addresses."""
    s = re.sub(r"(['\"`]).*?\1", "''", text.strip())
    s = re.sub(r"\b\d+(\.\d+)?\b", "0", s)
    s = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: m[0] if m[0] in KEEP_NAMES or m[0] in KEYWORDS else "x", s)
    s = re.sub(r"x(\.x)+", "x", s)
    return re.sub(r"\s+", " ", s)[:120]


def score(d: dict, lens: str, text: str = "") -> float:
    """How likely a lever of this kind (and this form) is to matter, from your verdicts: 0.5 with no evidence."""
    l = d["lenses"].get(lens, {})
    s = (l.get("real", 0) + 1) / (l.get("real", 0) + l.get("not", 0) + 2)
    if text:
        pt = d["patterns"].get(f"{lens}|{shape(text)}")
        if pt:
            s = 0.5 * s + 0.5 * (pt.get("real", 0) + 1) / (pt.get("real", 0) + pt.get("not", 0) + 2)
    return s


def muted(d: dict, lens: str, text: str) -> bool:
    """A form you have called "not it" three times and never "real" stops showing."""
    pt = d["patterns"].get(f"{lens}|{shape(text)}")
    return bool(pt) and pt.get("not", 0) >= 3 and not pt.get("real", 0)


def verdict(body: dict) -> dict:
    lens, text, v = str(body.get("lens") or ""), str(body.get("text") or ""), body.get("verdict")
    if v not in ("real", "not") or not lens:
        return {"ok": False, "error": "Say real or not, for a kind of lever."}
    with LOCK:
        d = load()
        d["lenses"].setdefault(lens, {"real": 0, "not": 0})[v] += 1
        pt = d["patterns"].setdefault(f"{lens}|{shape(text)}", {"real": 0, "not": 0, "seen": text[:160]})
        pt[v] += 1
        save(d)
    return {"ok": True, "lens": d["lenses"][lens], "pattern": pt}


def teach(body: dict) -> dict:
    """A pattern you add: a regex for a kind of lever this codebase spells its own way (a house retry helper, a client)."""
    lens, pat, note = str(body.get("lens") or ""), str(body.get("pattern") or ""), str(body.get("note") or "")[:200]
    if not lens or not pat:
        return {"ok": False, "error": "Give a kind and a pattern."}
    try:
        re.compile(pat)
    except re.error as e:
        return {"ok": False, "error": f"Not a pattern: {e}"}
    with LOCK:
        d = load()
        if not any(a["lens"] == lens and a["pattern"] == pat for a in d["added"]):
            d["added"].append({"lens": lens, "pattern": pat, "note": note})
        save(d)
    return {"ok": True, "added": d["added"]}


def memory() -> dict:
    d = load()
    return {"where": str(home() / "learned.json"), "lenses": d["lenses"], "added": d["added"],
            "patterns": len(d["patterns"]), "chains": len(d["chains"])}


# ---------------------------------------------------------------------- checking a chain
class Checker:
    def __init__(self, p):
        self.p = p
        from .glance import Glance
        self.g = p.once("glance_obj", lambda: Glance(p))
        self.imports = p.linker.file_imports
        self.served = {}
        for c in p.web.calls:
            if c.get("route") is not None:
                self.served.setdefault(c["path"], set()).add(p.web.routes[c["route"]].file)

    def resolve(self, path: str) -> str | None:
        path = path.strip().replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        if path in self.p.facts:
            return path
        ends = [f for f in self.p.facts if f.endswith("/" + path)]
        return ends[0] if len(ends) == 1 else None

    def joined(self, a: dict, b: dict) -> str:
        """How the run gets from step a to step b, or "" when the code shows no way."""
        if a["path"] == b["path"]:
            return "same file"
        if b["path"] in self.imports.get(a["path"], ()) or a["path"] in self.imports.get(b["path"], ()):
            return "one imports the other"
        if b["path"] in self.served.get(a["path"], ()) or a["path"] in self.served.get(b["path"], ()):
            return "a request from one is answered by the other"
        for x, y in ((a, b), (b, a)):
            if y.get("fn") and re.search(rf"\b{re.escape(y['fn'])}\b", x.get("body", "")):
                return f"{x.get('fn') or x['path']} names {y['fn']}"
        return ""

    def step(self, raw: str) -> dict:
        m = REF.search(raw)
        out = {"raw": raw.strip(), "ok": False, "why": []}
        if not m:
            out["why"].append("Point it at the code: write the place as path:line.")
            return out
        path = self.resolve(m[1])
        if not path:
            out["why"].append(f"No file {m[1]} here (or more than one ends that way).")
            return out
        lines = read_text(self.p, path, 3_000_000).splitlines()
        n = int(m[2])
        if not 1 <= n <= len(lines):
            out["why"].append(f"{path} has {len(lines)} lines, not {n}.")
            return out
        sym = self.g.at(path, n)
        lo, hi = (sym.span[0], sym.span[2]) if sym else (max(1, n - 6), min(len(lines), n + 6))
        body = "\n".join(lines[lo - 1:hi])
        said = raw[:m.start()] + raw[m.end():]
        words = {w for w in IDENT.findall(said) if w.lower() not in FILLER}
        found = {w for w in words if re.search(rf"\b{re.escape(w)}\b", body, re.I)}
        out.update(path=path, line=n, text=lines[n - 1].strip()[:200], fn=sym.name if sym else "", body=body, found=sorted(found))
        if not words:
            out["why"].append("Say what happens there, using the names on the line (the call, the variable, the value).")
        elif not found:
            out["why"].append(f"None of {', '.join(sorted(words)[:5])} is on that line or in its function: read it again.")
        out["ok"] = not out["why"]
        return out

    def check(self, body: dict) -> dict:
        raws = [s for s in str(body.get("chain") or "").splitlines() if s.strip()]
        steps = [self.step(r) for r in raws[:12]]
        for i in range(1, len(steps)):
            a, b = steps[i - 1], steps[i]
            if a.get("path") and b.get("path"):
                how = self.joined(a, b)
                b["link"] = how
                if not how:
                    b["ok"] = False
                    b["why"].append(f"Nothing in the code takes the run from {a['path'].rsplit('/', 1)[-1]}:{a['line']} to here: add the step between.")
        start = set(body.get("start") or [])
        if steps and steps[0].get("path") and start and steps[0]["path"] not in start:
            steps[0]["note"] = "A run does not start here; fine if the chain begins mid-way, but say what leads to it."
        exp, wi = str(body.get("experiment") or "").strip(), str(body.get("whatif") or "").strip()
        names = {s["path"].rsplit("/", 1)[-1] for s in steps if s.get("path")}
        gaps = []
        if len(steps) < 2:
            gaps.append("A cause is a chain: at least two steps, from what starts it to what you see.")
        if not EXPERIMENT.search(exp) or not (REF.search(exp) or any(n in exp for n in names)):
            gaps.append("Name the experiment and where it goes: what you would log, time or test, at which file or line.")
        if len(wi.split()) < 6:
            gaps.append("Answer the what-if: if your cause were wrong, what else would you expect to see?")
        done = bool(steps) and all(s["ok"] for s in steps) and not gaps
        for s in steps:
            s.pop("body", None)
        if done:
            with LOCK:
                d = load()
                d["chains"].append({"repo": Path(str(self.p.root)).name, "q": str(body.get("q") or "")[:160],
                                    "steps": [s["raw"] for s in steps], "experiment": exp, "whatif": wi})
                d["chains"] = d["chains"][-200:]
                save(d)
        return {"steps": steps, "gaps": gaps, "done": done}


def check_chain(p, body: dict) -> dict:
    return p.once("explain_back_obj", lambda: Checker(p)).check(body)
