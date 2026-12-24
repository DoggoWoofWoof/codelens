"""Course: a repository taught the way a system design course is taught, over days, ending in a first contribution.

A newcomer who reads code file by file learns names, not the system. This lays the repository out as modules a person works
through in order, each with what they will be able to do at the end, the time it takes, the places to look (each opens a
view), what to answer from memory before going on, and a check they can run on themselves:

  0. Ground rules        how it is run and tested, and the rules the authors wrote down for anyone changing it
  1. The ways in          where the program is entered and what sets each part going
  2. The vocabulary       the data shapes everything passes around
  3. The architecture     the layers, what each one may use, and the loops that break the layering
  4. The flows            one action end to end, then two more
  5. The edges            where it meets the network, files, settings and other programs, and the places to read line by line
  6. How it changes       where the work happens, which files a tool writes (never edit those), and how a change is checked
  7. Capstone             a first contribution picked from the authors' own to-do notes, with the files, the users and the tests

Three things here are new to CodeLens and are used elsewhere too:
  generated(p)   files a tool writes, read from their own header, with the files the header names (edit those instead)
  rules(p)       what the authors' own guide files tell a contributor to do or never do
  tasks(p)       the authors' to-do notes, each with where it is, who depends on it, which tests reach it, and how risky it is

Nothing here is written by a model: it is all found in the repository, so a module says only what the code and its files say.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .glance import glance
from .layers import layers
from .tour import is_test
from .walk import made_said, named_files

# files a contributor is told how to work in, best first
GUIDES = re.compile(r"^(\.github/)?(agents|claude|contributing|contributors?|hacking|development|develop|style|styleguide|conventions|coding[-_]?style|code_of_conduct|"
                    r"pull_request_template|architecture|design)\.(md|markdown|rst|txt)$|^docs?/(contributing|development|architecture|style|conventions)[^/]*\.(md|rst)$", re.I)
RULE = re.compile(r"\b(never|always|must|must not|do not|don't|dont|only|avoid|prefer|required?|make sure|should not|shouldn't|keep|before (you )?(commit|push|merge|open))\b", re.I)
TODO = re.compile(r"(?://|#|/\*+|\*|--|<!--)\s*(TODO|FIXME|HACK|XXX|BUG)\b[:(\s-]*(.{0,180})", re.I)
TODO_FILE = re.compile(r"^(todo|roadmap|backlog)\.(md|txt)$|(^|/)todo\.md$", re.I)
OPEN_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(?:\[ \]\s+)?(.{12,220})$")
DONE_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\[[xX]\]")
MOCK = re.compile(r"(^|/)(__mocks__|__fixtures__|mocks?|stubs?)(/|$)", re.I)
LINES_AN_HOUR = 250                    # careful reading with the views open: a person who also guesses and checks reads about this much
MIN_MODULE, MAX_MODULE = 30, 150       # minutes


def mins(lines: int, base: int = 20) -> int:
    return int(max(MIN_MODULE, min(MAX_MODULE, base + 60 * lines / LINES_AN_HOUR)) // 5 * 5)


def read_text(p, path, limit=3_000_000) -> str:
    try:
        with open(p.root / path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


# ------------------------------------------------------------------------- files a tool writes

def generated(p) -> dict:
    """path -> {said, from: [files the header names], folder}. Read from the first lines of every source file."""
    def make():
        out = {}
        for path in p.facts:
            said = made_said(p, path)
            if said:
                out[path] = {"said": said[:200], "from": named_files(p, path, said)}
        return out
    return p.once("generated", make)


def generated_groups(p) -> list:
    """The generated files, folded into folders that share one source, with the command that remakes them."""
    gen = generated(p)
    if not gen:
        return []
    by = defaultdict(list)
    for path, g in gen.items():
        by[(path.rsplit("/", 1)[0] if "/" in path else "", tuple(g["from"]))].append(path)
    # folders under one source fold into their common folder
    merged = defaultdict(list)
    for (folder, src), files in by.items():
        merged[src].append((folder, files))
    cmds = commands(p)
    out = []
    for src, groups in merged.items():
        files = sorted(f for _, fs in groups for f in fs)
        folders = sorted({f for f, _ in groups})
        top = common(folders)
        tools = [s for s in src if s.endswith((".py", ".js", ".mjs", ".ts", ".sh", ".go", ".rb"))]
        sources = [s for s in src if s not in tools]
        remake = next((c for c in cmds if any(t.rsplit("/", 1)[-1] in (c["cmd"] + " " + (c.get("note") or "")) for t in tools)), None) if tools else None
        remake = remake or (script_for(p, tools) if tools else None)
        out.append({"folder": top or "(top folder)", "files": len(files), "sample": files[:6], "sources": sources, "tools": tools,
                    "said": gen[files[0]]["said"], "remake": remake["cmd"] if remake else ""})
    out.sort(key=lambda g: -g["files"])
    return out


def script_for(p, tools):
    """The package.json script that runs one of these tools: {"cmd": "npm run design"}."""
    import json
    for f in ("package.json",):
        try:
            scripts = json.loads(read_text(p, f, 200_000) or "{}").get("scripts") or {}
        except ValueError:
            continue
        for name, body in scripts.items():
            if any(t in body or t.rsplit("/", 1)[-1] in body for t in tools):
                return {"cmd": f"npm run {name}"}
    return None


def common(paths) -> str:
    if not paths:
        return ""
    parts = [x.split("/") for x in paths]
    out = []
    for bits in zip(*parts):
        if len(set(bits)) != 1:
            break
        out.append(bits[0])
    return "/".join(out)


def commands(p) -> list:
    try:
        return glance(p)["run"]["steps"] + p.once("course_cmds", lambda: __import__("codelens.passes.usage", fromlist=["Usage"]).Usage(p).commands())
    except Exception:
        return []


# ------------------------------------------------------------------------- the authors' rules

def paragraphs(text):
    """(first line, text) for each paragraph or list item, wrapped lines joined; headings and fences stand alone."""
    cur, start, fence = [], 0, False
    for n, line in enumerate(text.splitlines(), 1):
        t = line.strip()
        if t.startswith("```"):
            fence = not fence
            if cur:
                yield start, " ".join(cur)
            cur = []
            continue
        if fence:
            continue
        item = re.match(r"^(?:[-*+]|\d+\.)\s+", t)
        if not t or t.startswith("#") or item:
            if cur:
                yield start, " ".join(cur)
            cur = []
            if t.startswith("#"):
                yield n, t
                continue
            if not t:
                continue
            t = t[item.end():]
        if not cur:
            start = n
        cur.append(t)
    if cur:
        yield start, " ".join(cur)


def rules(p) -> dict:
    """The guide files a contributor should read, and the lines in them that tell a contributor what to do."""
    def make():
        files = [f for f, _ in p.files if GUIDES.search(f)]
        files.sort(key=lambda f: (f.count("/"), 0 if re.search(r"agents|claude|contributing", f, re.I) else 1, f))
        docs = sorted(f for f, _ in p.files if re.match(r"^docs?/[^/]+\.(md|rst)$", f, re.I) and f not in files)[:12]
        out = []
        for f in files[:6]:
            heading = ""
            for n, block in paragraphs(read_text(p, f, 200_000)):
                if block.startswith("#"):
                    heading = block.lstrip("#").strip()[:80]
                    continue
                if block.startswith(("```", "|", ">", "<")):
                    continue
                # a wrapped paragraph is one thought: cut it into sentences and keep the ones that tell you what to do
                sents = re.split(r"(?<=[.!?])\s+(?=[A-Z`*])", re.sub(r"\*\*|__", "", block))
                for i, sent in enumerate(sents):
                    if not (18 <= len(sent) <= 300 and RULE.search(sent)):
                        continue
                    # "Never edit them by hand" says nothing without the sentence that says what "them" is
                    if i and re.search(r"\b(them|they|it|its|those|these|this|that)\b", sent, re.I) and not RULE.search(sents[i - 1]):
                        sent = sents[i - 1] + " " + sent
                    out.append({"path": f, "line": n, "text": sent.strip()[:400], "under": heading})
                if len(out) >= 60:
                    break
        return {"files": files, "docs": docs, "rules": out[:40], "nrules": len(out)}
    return p.once("rules", make)


# ------------------------------------------------------------------------- the authors' to-do notes

def tasks(p) -> dict:
    """To-do notes in the code and in to-do files, each with what a contributor needs to pick it up safely."""
    def make():
        glance(p)
        g = p.once("glance_obj", lambda: None)
        lk, gen = p.linker, generated(p)
        users_of = defaultdict(set)                       # file -> files that import it
        for a, imps in lk.file_imports.items():
            for b in imps:
                if b in p.facts and b != a:
                    users_of[b].add(a)
        risky = set()
        try:
            for grp in glance(p)["risks"]:
                risky.update(r["path"] for r in grp.get("rows", []))
        except Exception:
            pass

        def tests_for(path):
            seen, edge, found = {path}, [path], []
            for _ in range(3):
                nxt = []
                for f in edge:
                    for u in users_of.get(f, ()):
                        if u in seen:
                            continue
                        seen.add(u)
                        (found if is_test(u) else nxt).append(u)
                edge = nxt
            return sorted(found)[:6]

        code = []
        for path, f in p.facts.items():
            if path in gen or MOCK.search(path):
                continue
            text = read_text(p, path)
            if "TODO" not in text.upper() and "FIXME" not in text.upper() and "HACK" not in text.upper() and "XXX" not in text:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                m = TODO.search(line)
                if not m or (m[1] == "XXX" and not m[2].strip()):
                    continue
                what = m[2].strip().rstrip("*/ ->").strip()
                if len(what) < 6:
                    continue
                s = g.at(path, n) if g is not None else None
                if s is None and g is not None:            # a note just above a function is about that function
                    below = next((x for x in g.fns_of(path) if n < x.span[0] <= n + 3), None)
                    s = g.named(below.id) if below else None
                code.append({"path": path, "line": n, "kind": m[1].upper(), "text": what[:200], "fn": s.name if s else "", "sid": s.id if s else "",
                             "users": len(users_of.get(path, ())), "tests": tests_for(path), "risky": path in risky, "test": is_test(path)})
        for t in code:
            # small, tested, outside the risky places, and not leaned on by everything: a good first change
            t["score"] = (2 if t["tests"] else 0) + (0 if t["risky"] else 2) + (2 if t["users"] <= 3 else 1 if t["users"] <= 10 else 0) + (1 if t["kind"] == "TODO" else 0) - (1 if t["test"] else 0)
            t["level"] = "good first" if t["score"] >= 6 else "needs context" if t["score"] >= 4 else "hard"
        code.sort(key=lambda t: (-t["score"], t["path"], t["line"]))

        notes = []
        for f, _ in p.files:
            if not TODO_FILE.search(f):
                continue
            heading = ""
            for n, line in enumerate(read_text(p, f, 200_000).splitlines(), 1):
                s = line.strip()
                if s.startswith("#"):
                    heading = s.lstrip("#").strip()[:80]
                    continue
                if DONE_ITEM.match(line) or re.search(r"\b(done|not building|won't|wontfix)\b", heading, re.I):
                    continue
                m = OPEN_ITEM.match(line)
                if m and not line.startswith(("    ", "\t\t")):
                    notes.append({"path": f, "line": n, "text": re.sub(r"\*\*|`", "", m[1]).strip()[:220], "under": heading})
                if len(notes) >= 30:
                    break
        return {"code": code[:40], "ncode": len(code), "notes": notes, "levels": dict(Counter(t["level"] for t in code))}
    return p.once("tasks", make)


# ------------------------------------------------------------------------- the course

def course(p) -> dict:
    return p.once("course", lambda: Course(p).to_json())


def go(v, **kw):
    return {"v": v, **kw}


class Course:
    def __init__(self, p):
        self.p = p
        self.g = glance(p)
        self.L = layers(p)
        self.gen = generated(p)

    def loc(self, paths) -> int:
        return sum(self.p.facts[f].loc for f in paths if f in self.p.facts)

    def m0(self):
        r, steps = rules(self.p), self.g["run"]["steps"]
        look = [{"text": "Read the README, in the author's own words", "go": go("start", g="0")}]
        look += [{"text": f"Read `{f}`: the authors' rules for anyone changing this repository", "open": f} for f in r["files"][:4]]
        look += [{"text": f"Run `{s['cmd']}`" + (f" ({s['kind']})" if s.get("kind") else ""), "cmd": s["cmd"]} for s in steps[:6]]
        lines = sum(len(read_text(self.p, f, 100_000).splitlines()) for f in r["files"][:4])
        return {"id": "rules", "title": "Ground rules: run it, test it, and learn the house rules",
                "why": "Every system has rules that are not in the code: how it is built, what must never be done, what a reviewer checks first. Learn them before reading a line, so nothing you change later is rejected for a reason you could have read.",
                "goal": ["Run the program and its tests on your own machine", "Say the rules a change must follow, from memory", "Know which files are written by tools and must never be edited by hand"],
                "minutes": mins(lines // 3, 30), "look": look, "rules": r["rules"][:20], "nrules": r["nrules"], "docs": r["docs"],
                "recall": ["Which command runs the tests, and how long do they take on your machine?", "Name three rules from the guide files without looking.",
                           "Which folder must you never edit by hand, and what do you edit instead?" if self.gen else "What would a reviewer check first in a change to this repository?"],
                "check": "Run the tests before you change anything, and write down how many pass. That number is your baseline."}

    def m1(self):
        starts = self.g["starts"][:6]
        look = [{"text": "Learn it in order, from the first way in", "go": go("order", **{"from": None})}]
        look += [{"text": f"{s['name']}: {s.get('why', '')}".strip(": "), "fn": s.get("sid"), "path": s.get("path")} for s in starts]
        return {"id": "doors", "title": "The ways in: where it starts and what sets each part going",
                "why": "A system is easiest to understand from its edges inward. Each way in (a page, a command, a request, a timer) is a promise the system makes to the outside: every other part exists to keep one of them.",
                "goal": ["Name every way in and what triggers it", "For each, say which file it begins in", "Tell what the program does first when it starts"],
                "minutes": mins(self.loc([s["path"] for s in starts if s.get("path")]) // 2, 25), "look": look,
                "recall": ["List the ways in from memory, then check.", "What happens first when the main way in starts?", "Which way in would a user notice first if it broke?"],
                "check": "Put a breakpoint (or a print) on the first line of the main way in and run it. Was it reached when you expected?"}

    def m2(self):
        rows = self.g["shapes"]["rows"][:8]
        look = [{"text": "See every shape with its fields, makers and changers", "go": go("entities")}] if self.p.once("overview_has_entities", lambda: True) else []
        look += [{"text": f"{x['name']}: in {x.get('files', 0)} files" + (f", holds {', '.join(x['fields'][:5])}" if x.get("fields") else ""), "fn": x.get("sid"), "path": x.get("path")} for x in rows]
        return {"id": "shapes", "title": "The vocabulary: the data shapes everything passes around",
                "why": "In system design the data model comes before the boxes and arrows: once you know what is stored and passed, most functions read as 'take this shape, change it, hand it on'.",
                "goal": ["Draw the main shapes and how they refer to each other", "Say where each one is made and who changes it", "Read a function and name the shapes it takes and gives back"],
                "minutes": mins(sum(x.get("nfields", 0) for x in rows) * 6, 30), "look": look,
                "recall": [f"What does {rows[0]['name']} hold, roughly?" if rows else "Which shape do most functions take in?",
                           "Which shape is saved, and which only lives while the program runs?", "Which function makes the most important shape?"],
                "check": "Sketch the shapes on paper with arrows between those that refer to each other. Then open Data & State and correct the sketch."}

    def m3(self):
        L = self.L
        layers_ = L.get("layers", [])
        look = [{"text": "See the layers, base at the bottom", "go": go("layers")}, {"text": "Open the map of folders and files", "go": go("map", at=None)}]
        loops = L.get("loops", [])
        base = layers_[-1]["parts"][:4] if layers_ else []
        return {"id": "layers", "title": "The architecture: layers, boundaries and what may use what",
                "why": "Architecture is the set of decisions that are expensive to change: which part may use which. Learn the layers bottom up so every part you meet only uses parts you already know, and learn where the rules are broken, because that is where changes ripple furthest.",
                "goal": ["Draw the layers from memory, base to ways in", "Say which part a new piece of code belongs in", "Point at the loops, where parts use each other, and say why they are risky"],
                "minutes": mins(40 * len(L.get("parts", [])), 30), "look": look,
                "layers": [{"title": x["title"], "parts": x["parts"][:8]} for x in layers_], "loops": loops[:5], "notes": L.get("notes", [])[:4],
                "recall": ["Name the base layer's parts." + (f" (Hint: {', '.join(base[:2])})" if base else ""), "Which part would you put a new network call in?",
                           f"There {'is a loop' if len(loops) == 1 else f'are {len(loops)} loops'} between parts: which, and why does it matter?" if loops else "Is there any part that uses a part above it?"],
                "check": "Draw the layers as boxes on paper, then open Layers and compare. Every box you placed wrong is one to read again."}

    def m4(self):
        starts = self.g["starts"][:3]
        look = [{"text": f"Follow {s['name']} end to end, guessing each step (Guess as you go)", "go": go("journey", act=s.get("sid"))} for s in starts if s.get("sid")]
        look.append({"text": "Then pick a function on the way and Walk it with your own inputs", "go": go("function")})
        return {"id": "flows", "title": "The flows: one action end to end, then two more",
                "why": "Boxes and arrows say what may happen; a flow says what does. Following real requests through the layers is how you learn where state changes, where time is spent and where errors are caught.",
                "goal": ["Tell the story of one action from trigger to result, naming each function", "Say where the action reads or changes state", "Say what happens when a step fails"],
                "minutes": 45 * max(1, len(look) - 1), "look": look,
                "recall": ["Retell the first action's steps from memory.", "Where in that action is data saved or sent?", "Which step would you put a log line in to debug it?"],
                "check": "Change one line inside the action (a message, a number), run it, and see the change where you predicted. Then undo it."}

    def m45(self):
        from .features import features
        fs = [f for f in features(self.p)["features"] if not f["outside"]][:6]
        if not fs:
            return None
        look = [{"text": f"{f['name']}: {f['nendpoints']} addresses, start at {f['main']}", "go": go("features", ft=f["id"])} for f in fs]
        first = fs[0]
        e = first["endpoints"][0] if first["endpoints"] else None
        return {"id": "features", "title": "The features: each one from the screen to the request",
                "why": "A feature is where a change starts: someone asks for one to work differently. Learn each the way the change travels, from the screen a person uses, through the code it sets going, to the request it sends and the tests that would notice.",
                "goal": ["For any feature, say which screen shows it and which function sends its request", "Say which file you would open first to change it", "Name the tests that would catch a mistake"],
                "minutes": mins(25 * len(fs), 30), "look": look,
                "recall": [f"Which function sends `{e['method']} {e['url']}`, and in which file?" if e else "Which function sends the first feature's request?",
                           f"The screen does not import that function. How does it reach it?" if first["via"] else "Which screen shows the first feature?",
                           "Which feature changes data, not just reads it? What happens if that request fails?"],
                "check": "Pick a feature you have not opened. Guess its screen, its sending function and its test, then open Features and compare."}

    def m5(self):
        outside = self.g["outside"]
        risks = self.g["risks"]
        look = [{"text": f"{x['title']}: {x.get('about', '')}", "group": x["key"]} for x in outside[:6]]
        look += [{"text": f"Read line by line: {x['title']} ({x.get('count', len(x.get('rows', [])))} places)", "risk": x["key"]} for x in risks[:4]]
        return {"id": "edges", "title": "The edges: the outside world, failure, and the places to read line by line",
                "why": "Most incidents start where code meets something it does not control: the network, files, settings, other programs, two things running at once. A system design answer always says what happens when those fail; so should you.",
                "goal": ["List what it talks to outside itself", "For each, say what happens when it is slow or fails", "Know which places need a line-by-line review in any change"],
                "minutes": mins(30 * sum(len(x.get("rows", [])) for x in outside[:6]), 30), "look": look,
                "recall": ["What does it talk to over the network?", "Which settings must be set for it to run?", "Name one place where two things run at once."],
                "check": "Pick one outside call and find what the code does when it fails. If nothing handles it, that is a finding worth writing down."}

    def m6(self):
        hist = self.g.get("history") or {}
        hot = [h for h in hist.get("hot", []) if h["path"] not in self.gen]
        groups = generated_groups(self.p)
        look = [{"text": "Check a change: paste a recent commit and guess what it touches", "go": go("change")}, {"text": "Practice: ten questions, guess first", "go": go("practice")}]
        look += [{"text": f"{h['path']}: changed {h['n']} times", "open": h["path"]} for h in hot[:5]]
        return {"id": "change", "title": "How it changes: where the work happens, what tools write, how a change is checked",
                "why": "A repository is a history of decisions. The files that change most are where the work is; the files a tool writes are where hand edits are lost; the tests are how the authors say 'this still works'.",
                "goal": ["Name the files that change most and why", "Never edit a generated file: say which source and command remake it", "Say which tests reach a file before you change it"],
                "minutes": 60, "look": look, "generated": groups, "hot": hot[:8], "recent": hist.get("recent", [])[:5],
                "recall": ["Which file changes most, and what does it do?", "You need to change a generated file. What do you edit, and what do you run?" if groups else "Which tests would you run after changing the busiest file?",
                           "Read the last commit's message: what changed and why?"],
                "check": "Take the last real commit, paste its diff into Check a change, and guess which parts it touches before you look."}

    def m7(self):
        t = tasks(self.p)
        firsts = [x for x in t["code"] if x["level"] == "good first"][:8] or t["code"][:8]
        return {"id": "capstone", "title": "Capstone: your first contribution",
                "why": "You have learned the system; now change it the way its authors would. A small, tested change outside the risky places, explained in a message a reviewer can check in five minutes.",
                "goal": ["Pick a task you can finish in a day", "Change it, run the tests, and check the change with Check a change", "Write a commit message that says what changed and why"],
                "minutes": 180, "tasks": firsts, "notes": t["notes"][:12], "ncode": t["ncode"], "levels": t["levels"],
                "steps": ["Pick one task below. Open its function and read who uses it (Links) and which tests reach it.",
                          "Before changing anything, run those tests and note the result.",
                          "Make the smallest change that does the task. If the file is written by a tool, change its source and run the command that remakes it.",
                          "Run the tests again, then paste your diff into Check a change: every part it says you touched should be one you meant to.",
                          "Write the message: one line of what, a few of why, and how you checked it. Follow the house rules from module 0."],
                "recall": ["Who uses the function you changed?", "Which tests reach it, and did they pass before and after?", "What would a reviewer ask about your change?"],
                "check": "Your change is ready when the tests pass, Check a change shows only parts you meant to touch, and you can explain it in two sentences."}

    def to_json(self):
        mods = [m for m in (self.m0(), self.m1(), self.m2(), self.m3(), self.m4(), self.m45(), self.m5(), self.m6(), self.m7()) if m]
        total = sum(m["minutes"] for m in mods)
        day, left, days = 1, 90, []
        for m in mods:                                     # about ninety minutes a day, a module never split across more than two days
            m["day"] = day
            left -= m["minutes"]
            if left <= 0:
                day += 1
                left = 90
        return {"modules": mods, "minutes": total, "days": day if left < 90 else day - 1 or 1,
                "generated": generated_groups(self.p), "ngenerated": len(self.gen)}
