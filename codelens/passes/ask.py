"""Ask: a question a person brings to the code ("why is the report slow", "make atlas cheaper", "why does it hang"),
answered with the places in the code that decide it.

Real work arrives as a symptom, not a folder: slow, costly, never finishes, shows nothing, shows the wrong thing. Each
symptom has a short list of things that cause it in every codebase (a model call and its options, a request with no
time limit, a retry loop, a cache, an error caught and dropped, a loading state, a limit), and each of those leaves a
mark in the text that a pattern can find. So this pass splits the question into a topic ("report", "atlas", found the
way Focus finds a part) and symptoms, then reads only the topic's files for the marks the symptoms need, and lays them
out in the order an engineer works the problem:

  1. where it is entered (the address or screen), so you can follow one real run;
  2. the libraries it leans on and the options this code sets on them: what you must know of, say, an agent SDK is
     the knobs actually turned here, each with its line;
  3. the levers for this symptom, grouped by kind, each with why it matters and a what-if to think through;
  4. suspects: places that look like the symptom (a request with no time limit near it, an error swallowed);
  5. how it is measured today (logs, timings, cost fields), so a change can be shown to help.

Everything is a pattern over the code, so it works on any repository; nothing is guessed by a model.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .course import read_text
from .tour import is_test

# kinds of lever: what to look for, why it matters, and a what-if to reason about
LENSES = {
    "model": ("Model calls and their options",
              r"\bmodel\s*[=:]\s*\S|claude-|gpt-\d|\bhaiku\b|\bsonnet\b|\bopus\b|max_tokens|\beffort\s*[=:]|temperature\s*[=:]|thinking",
              "Which model answers, how much it may write and how hard it thinks set most of the time and money of an AI feature.",
              "What if this step used a smaller model, or wrote half as much?"),
    "budget": ("Budgets, limits and what is counted",
               r"budget|cost_usd|\bcost\b|max_turns|maxTurns|rate.?limit|quota|\bMAX_[A-Z_]+\s*=|max_\w+\s*[=:]\s*\d|limit\s*[=:]\s*\d",
               "Limits decide when work stops: too high and a run costs a lot or never ends, too low and it stops half done.",
               "What if this limit were a tenth of what it is?"),
    "network": ("Calls that leave the process",
                r"\bfetch\(|axios\.|requests\.(get|post|put|delete)|httpx\.|aiohttp|urlopen|\.execute\(|\.query\(|clickhouse|boto3|\bs3\b|\.invoke\(|\.ainvoke\(|messages\.create|completions\.create|responses\.create|\.receive_response\(|\.query\(",
                "Every call across the network or to a database waits on someone else; one slow call makes the whole step slow.",
                "What if this call took 30 seconds, or never answered?"),
    "timeout": ("Time limits",
                r"timeout|wait_for|deadline|AbortController|signal\s*:|TimeoutError",
                "A wait with no time limit is how a screen spins forever: nothing fails, so nothing reports it.",
                "What happens to the screen when this limit is reached?"),
    "retry": ("Retries",
              r"retr(y|ies)|backoff|tenacity|attempts?\b",
              "Retries hide failures and multiply cost and time: three tries of a 20-second call is a minute.",
              "What if every try failed: how long until the user hears?"),
    "wait": ("Waiting and polling",
             r"\bsleep\(|setTimeout|setInterval|\bpoll|\.join\(\)|asyncio\.wait\b|await .*\bwait\(",
             "Polling and fixed waits add delay even when the answer is ready.",
             "What if the answer came back in 100 ms: would the user still wait?"),
    "parallel": ("What runs at the same time",
                 r"gather\(|Promise\.all|Semaphore|ThreadPool|ProcessPool|concurren|max_live|\bqueue\b|Queue\(|create_task\(|\bbackground\s*=|BackgroundTasks|run_in_background",
                 "Work done one after another adds up; work done together is bounded by its slowest part and by the caps on how many at once.",
                 "Which of these steps could start without waiting for the one before?"),
    "cache": ("Copies kept to skip work",
              r"cache|memo|lru_|\bttl\b|redis|prewarm|warm",
              "A kept copy skips work (fast, cheap) but can be stale (wrong); prompt caching does the same for repeated model input.",
              "What if this copy were an hour old: who would notice?"),
    "stream": ("Streaming partial results",
               r"stream|EventSource|text/event-stream|\byield\b|partial_messages|include_partial|\bSSE\b|onmessage|websocket|flush\(",
               "Showing parts as they arrive makes a slow answer feel quick; a stream that breaks is a common cause of a screen that never finishes.",
               "What does the user see between the request and the first byte?"),
    "swallow": ("Errors caught and dropped",
                r"except[^:\n]*:\s*(pass|return None|return|continue)\s*$|catch\s*(\([^)]*\))?\s*\{\s*\}|\.catch\(\s*\(\)\s*=>\s*(null|undefined|\{\s*\})\s*\)|except Exception|catch\s*\(\s*\w*\s*\)\s*\{\s*(return|console\.)",
                "An error caught and dropped turns a failure into an empty screen or a spinner that never stops.",
                "If this failed right now, what would the user see?"),
    "cleanup": ("What is opened or kept, and where it is let go",
                r"addEventListener|removeEventListener|setInterval|clearInterval|\bsubscribe\(|unsubscribe|\.close\(|\bfinally\b|\bdefer\b|"
                r"\.release\(|\.dispose\(|\.destroy\(|\bfree\(|WeakMap|WeakRef|\.disconnect\(",
                "Memory or a resource that keeps growing was opened, added or kept and never let go: a listener never removed, "
                "a file or connection left open on the path where something throws, a map that only grows.",
                "Where is each of these closed or removed, and is that still reached when something throws?"),
    "errors": ("Errors reported",
               r"raise HTTPException|status_code\s*=|\.status\(\d|throw new|log\.(error|exception|warning)|logger\.(error|exception|warning)|console\.error|toast|setError",
               "Where failures are turned into a message is where you learn what went wrong, and where a missing message hides it.",
               "Which failure here reaches the user, and which only a log?"),
    "loading": ("Loading states on screen",
                r"isLoading|\bloading\b|spinner|Skeleton|Suspense|setLoading|pending|Still ",
                "The screen decides what a wait looks like; a loading flag never cleared on failure is a classic forever-spinner.",
                "Is this flag turned off on the error path too?"),
    "measure": ("How it is measured today",
                r"perf_counter|time\.time\(\)|performance\.now|elapsed|duration_ms|durationMs|latency|metrics|cost_usd|usage|log\.info|logger\.info|console\.time",
                "Before changing anything, find the number that would show it helped.",
                "Which number here would move if your change worked?"),
}
COMPILED = {k: re.compile(v[1], re.I if k not in ("errors",) else 0) for k, v in LENSES.items()}

# symptom words and the lenses each one needs, in the order to look
SYMPTOMS = [
    ("slow", r"slow|snapp|fast|quick|latenc|lag|speed|perf|sluggish|delay", ["stream", "network", "model", "parallel", "wait", "cache", "timeout"]),
    ("cost", r"cost|cheap|expensive|spend|bill|price|token|budget|money|\$", ["model", "budget", "cache", "network", "retry"]),
    ("hangs", r"hang|stuck|indefinite|forever|never|freez|spin|infinite|endless|long", ["timeout", "stream", "swallow", "retry", "wait", "loading", "budget"]),
    ("leaks", r"leak|memory|\boom\b|out of memory|\bram\b|heap|grow", ["cleanup", "cache", "swallow"]),
    ("fails", r"load|blank|empty|broken|break|error|fail|crash|missing|show|appear|work|404|500", ["swallow", "errors", "loading", "network", "timeout"]),
    ("wrong", r"wrong|incorrect|stale|old|duplicate|outdated|mismatch|reset|jump|flicker|lose|lost|disappear|revert|vanish", ["cache", "swallow", "parallel"]),
    ("add", r"add|intermediate|progress|step|feature|show.*while", ["stream", "model", "parallel"]),
]
WORDS = re.compile(r"[A-Za-z][A-Za-z0-9_-]+")
STOPWORDS = set("""why what how is it the a an and or to of in on for my this that does do did isnt isn't doesnt dont not no make
take takes took get gets got can could should would be been being when where which who with without from by at as so much more
less very too up out its it's are was were reduce increase improve better lot lots there their they them have has had
new some all any one way thing things we i me our you your need needs want let lets will just also please then than into
over under after before every each other another""".split())
MAX_HITS = 8
CODE = re.compile(r"\.(py|ts|tsx|js|jsx|mjs|go|rs|java|kt|rb|php|cs)$")
IMPORT_PY = re.compile(r"^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(?:\(([^)]*)\)|([^\n#]+))", re.M)
IMPORT_JS = re.compile(r"""^\s*import\s+(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s+['"]([^'"]+)['"]""", re.M)


SDKISH = re.compile(r"sdk|anthropic|openai|claude|langchain|langgraph|llm|httpx|requests|aiohttp|axios|boto|clickhouse|redis|sqlalchemy|psycopg|asyncpg|celery|kafka|grpc|prisma|supabase|mongo|elastic", re.I)
UI = re.compile(r"^(react|react-dom|lucide-react|next|@radix-ui/.*|clsx|tailwind.*|framer-motion|@mui/.*|styled-components|classnames|pydantic|fastapi|typing_extensions|numpy|pandas)$")
DOCLINE = re.compile(r"^(#|//|\*|/\*|\"\"\"|''')")


def prose(line: str) -> int:
    """0 for a line of code, 1 for a type or a bare name, 2 for a sentence of prose (a docstring or a comment)."""
    s = line.strip()
    if DOCLINE.match(s) or (len(s.split()) >= 7 and not re.search(r"[(=]", s)):
        return 2
    if not re.search(r"\w\(|=(?!=)|\bawait\b|\breturn\b", s):
        return 1
    return 0


def symptoms_of(q: str) -> list:
    low = q.lower()
    return [name for name, pat, _ in SYMPTOMS if re.search(rf"\b(?:{pat})", low)]


# why it may break, in a question's words: the causes past fixes named (history.CAUSES), for what those fixes did
CAUSE_WORDS = {
    "race": r"\brac(?:e|es|y|ing)\b",
    "off by one": r"off[- ]by[- ]one|one too (?:many|few)|fence ?post",
    "null": r"\bnull|\bnil\b|\b(?:is|returns?|got|gets|be) none\b|undefined|\bnpe\b|nonetype|cannot read propert",
    "await": r"\bawait",
    "overflow": r"overflow|wrap(?:s|ped)? ?around|underflow",
    "bounds": r"out of (?:bounds|range)|index ?error|outofbounds|buffer over",
    "use after free": r"use[- ]after[- ]free|double[- ]free|dangling",
    "uninitialized": r"uninitiali[sz]ed|not initiali[sz]ed|before (?:it is )?initiali[sz]ed",
    "encoding": r"encod|decod|utf|unicode|charset|mojibake|garbled|accent|emoji",
    "time zone": r"time ?zone|\butc\b|\bdst\b|daylight",
    "empty": r"\bempty\b|zero[- ]length",
    "wrong thing used": r"wrong (?:variable|method|function|field|key|index|argument|parameter|column)",
    "case": r"upper ?case|lower ?case|case[- ](?:in)?sensitiv|capital",
}


CAUSE_LENSES = {"race": ["parallel", "cache"], "await": ["wait", "parallel"]}


def causes_of(q: str) -> list:
    low = q.lower()
    return [name for name, pat in CAUSE_WORDS.items() if re.search(pat, low)]


def is_question(q: str) -> bool:
    return bool(symptoms_of(q) or causes_of(q)) and len(WORDS.findall(q)) >= 2


class Ask:
    def __init__(self, p):
        self.p = p
        from .focus import Focus
        self.focus = p.once("focus_obj", lambda: Focus(p))

    def topic(self, q: str):
        """The first word of the question that names a part of the code; the symptom words are not topics."""
        sym = re.compile("(?:" + "|".join(pat for _, pat, _ in SYMPTOMS) + ")", re.I)
        words = [w for w in WORDS.findall(q) if w.lower() not in STOPWORDS and not sym.match(w.lower())]
        for w in words:
            sc = self.focus.scope(w)
            if sc["folders"] or sc["files"] or sc["features"]:
                return w, sc
        # no file or folder is named the word: take the files whose name has it as one of its parts (MapCanvas, map_view)
        for w in words:
            if len(w) < 3:
                continue
            parts = lambda f: {x.lower() for x in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", f.rsplit("/", 1)[-1].split(".")[0])}
            fs = [f for f in self.p.facts if CODE.search(f) and not is_test(f) and f not in self.focus.gen and w.lower() in parts(f)]
            if fs:
                return w, {"folders": [], "files": fs[:30], "features": []}
        return None, None

    def files(self, sc) -> list:
        if not sc:
            return [f for f in self.p.facts if CODE.search(f) and not is_test(f) and f not in self.focus.gen]
        fs = [f for f in self.p.facts if self.focus.inside(f, sc) and CODE.search(f) and not is_test(f) and f not in self.focus.gen]
        for ft in sc["features"]:                       # a feature's screens and code are part of its question too
            for x in [ft["main"]] + [s["path"] for s in ft["screens"]] + [v["path"] for v in ft["via"]] + [e["path"] for e in ft["endpoints"]]:
                if x and x in self.p.facts and x not in fs:
                    fs.append(x)
        return fs

    def answer(self, q: str) -> dict:
        syms = symptoms_of(q)
        lenses = []
        for name, _, ls in SYMPTOMS:
            if name in syms:
                lenses += [l for l in ls if l not in lenses]
        for c in causes_of(q):                          # a cause with a kind of line to look at: what runs at once, what is awaited
            lenses += [l for l in CAUSE_LENSES.get(c, []) if l not in lenses]
        if not lenses:
            lenses = ["network", "timeout", "swallow", "model", "cache"]
        lenses.append("measure")
        # patterns you taught it (explainback.teach): scanned for in every project from then on
        from .explainback import load
        pats = {l: [COMPILED[l]] for l in lenses}
        for a in load()["added"]:
            try:
                rx = re.compile(a["pattern"])
            except re.error:
                continue
            if a["lens"] not in LENSES:
                LENSES[a["lens"]] = (a["lens"].replace("_", " ").capitalize(), a["pattern"], a.get("note") or "A kind of lever you added.", "What if this were the cause?")
            pats.setdefault(a["lens"], []).append(rx)
            if a["lens"] not in lenses:
                lenses.insert(len(lenses) - 1, a["lens"])
        word, sc = self.topic(q)
        files = self.files(sc)
        users = lambda f: len(self.focus.users_of.get(f, ()))

        served = Counter(r.file for r in self.p.web.routes)
        hits = defaultdict(list)
        texts = {}
        for f in files:
            t = read_text(self.p, f, 600_000)
            if not t:
                continue
            texts[f] = t
            for i, line in enumerate(t.splitlines(), 1):
                s = line.strip()
                if not s or len(s) > 400:
                    continue
                for l in lenses:
                    if any(rx.search(s) for rx in pats[l]):
                        hits[l].append((f, i, s))

        # rank each lens: code lines before comments, files used most first, few per file so one file cannot fill it
        def rank(rows):
            per = Counter()
            out = []
            for f, i, s in sorted(rows, key=lambda r: (prose(r[2]), -served.get(r[0], 0), -users(r[0]), r[0], r[1])):
                if per[f] >= 2:
                    continue
                per[f] += 1
                out.append({"path": f, "line": i, "text": s[:200]})
                if len(out) >= MAX_HITS:
                    break
            return out
        levers = [{"id": l, "title": LENSES[l][0], "why": LENSES[l][2], "ask": LENSES[l][3],
                   "n": len(hits[l]), "files": len({r[0] for r in hits[l]}), "hits": rank(hits[l])} for l in lenses]
        levers = [x for x in levers if x["hits"]]

        return {"q": q, "question": True, "symptoms": syms, "topic": word, "found": bool(files),
                "parts": [{"path": d} for d in (sc or {}).get("folders", [])], "files": (sc or {}).get("files", []),
                "read": sorted(texts, key=lambda f: (-served.get(f, 0), -users(f), f))[:MAX_MOVE_FILES],
                "nfiles": len(files), "enter": self.enter(sc), "libs": self.libs(files, texts),
                "suspects": self.suspects(texts, syms), "levers": levers,
                "fixed": self.fixed(files, syms, [x["id"] for x in levers]),
                "added": self.added(files) if "add" in syms else [],
                "hot": self.hot(files),
                "order": self.order(syms)}

    def fixed(self, files, syms, lenses):
        from .history import fixes_for
        try:
            return fixes_for(self.p, files, syms, lenses)
        except Exception:                      # a repository git cannot read (shallow, odd packs) still gets its answer
            return []

    def added(self, files):
        """How features were added in this part before: the commits, and which kinds of file they changed together. With
        no history here, the kinds of file features changed together in every repository learned."""
        from .explainback import load
        from .history import learned_recipe, past, recipe
        try:
            rows = past(self.p, files, ("feature",), k=40)
        except Exception:
            rows = []
        if rows:
            return {"recipe": recipe(rows), "commits": rows[:6], "from": "here"}
        rec = learned_recipe(load())
        return {"recipe": rec, "commits": [], "from": "learned"} if rec else []

    def hot(self, files):
        from .history import hot
        try:
            return hot(self.p, files)
        except Exception:
            return []

    def enter(self, sc):
        if not sc:
            return []
        rs = [r for r in self.p.web.routes if self.focus.inside(r.file, sc)]
        rs.sort(key=lambda r: -len(r.callers))
        out = [{"kind": "address", "text": f"{r.method} {r.path}", "path": r.file, "line": r.span[0] if r.span else 0, "sid": r.handler} for r in rs[:4]]
        out += [{"kind": "screen", "text": pg.path, "path": pg.file, "line": 0, "sid": pg.component} for pg in self.p.web.pages if self.focus.inside(pg.file, sc)][:3]
        for ft in sc["features"][:3]:
            for s in ft["screens"][:1]:
                out.append({"kind": "screen", "text": f"{ft['name']} on {s['path'].rsplit('/', 1)[-1]}", "path": s["path"], "line": s.get("line", 0), "sid": None})
        return out

    def libs(self, files, texts):
        """The outside libraries this part imports most, and the options this code passes to them: the part of a library
        you must know for this work is what is actually turned here."""
        names = defaultdict(set)              # package -> names imported from it
        where = defaultdict(set)
        for f, t in texts.items():
            for m in IMPORT_PY.finditer(t):
                pkg = m[1].split(".")[0]
                if pkg and not m[1].startswith(".") and pkg not in ("typing", "__future__", "dataclasses", "collections", "os", "re", "json", "pathlib", "datetime", "asyncio", "logging", "time", "enum", "functools", "itertools", "abc", "contextlib", "uuid", "math", "sys"):
                    for n in (m[2] or m[3] or "").replace("\n", " ").split(","):
                        n = n.strip().split(" as ")[-1].strip()
                        if n:
                            names[pkg].add(n)
                            where[pkg].add(f)
            for m in IMPORT_JS.finditer(t):
                src = m[3]
                if src.startswith((".", "@/", "~/", "/")) or src in ("react", "react-native"):
                    continue
                pkg = "/".join(src.split("/")[:2]) if src.startswith("@") else src.split("/")[0]
                for n in ([m[1]] if m[1] else []) + (m[2] or "").split(","):
                    n = (n or "").strip().split(" as ")[-1].strip()
                    if n and n != "type":
                        names[pkg].add(n)
                        where[pkg].add(f)
        own = {part for f in self.p.facts for part in f.split("/")[:-1]} | {f.rsplit("/", 1)[-1].split(".")[0] for f in self.p.facts}
        cands = [k for k in names if k not in own and not UI.match(k)]
        ranked = sorted(cands, key=lambda k: (-bool(SDKISH.search(k)), -len(where[k]), k))[:4]
        out = []
        for pkg in ranked:
            knobs = Counter()
            at = {}
            for f in where[pkg]:
                t = texts[f]
                py = f.endswith(".py")
                for n in names[pkg]:
                    if not re.match(r"^[A-Za-z_]\w*$", n):
                        continue
                    for m in re.finditer(rf"(?<![\w.]){re.escape(n)}\s*\(", t):
                        body = self.args(t, m.end())
                        if not py and "<" in body:          # JSX children are not options
                            continue
                        line = t.count("\n", 0, m.start()) + 1
                        keys = (re.findall(r"(?:^|[,(\s])([a-z_]\w*)\s*=(?!=)", body) if py
                                else re.findall(r"(?:^|[,{\s])([a-zA-Z_]\w*)\s*:(?!:)", body))
                        for k in dict.fromkeys(keys):
                            if k in ("type", "http", "https", "self"):
                                continue
                            knobs[(n, k)] += 1
                            at.setdefault((n, k), (f, line))
            out.append({"pkg": pkg, "names": sorted(names[pkg])[:10], "files": len(where[pkg]),
                        "knobs": [{"name": k, "on": n, "n": c, "path": at[(n, k)][0], "line": at[(n, k)][1]} for (n, k), c in knobs.most_common(24)]})
        return [x for x in out if x["names"]]

    @staticmethod
    def args(t, i, cap=4000):
        depth, j = 1, i
        end = min(len(t), i + cap)
        while j < end and depth:
            c = t[j]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            j += 1
        return t[i:j]

    def suspects(self, texts, syms):
        """Lines that look like the symptom itself: a call that leaves the process with no time limit near it (a hang),
        an error caught and dropped (a blank screen)."""
        out = []
        net, tmo = COMPILED["network"], COMPILED["timeout"]
        drop = re.compile(LENSES["swallow"][1])
        for f, t in texts.items():
            lines = t.splitlines()
            for i, s in enumerate(lines):
                st = s.strip()
                if st.startswith(("#", "//", "*", "import ", "from ")):
                    continue
                if ("hangs" in syms or "slow" in syms or "fails" in syms) and net.search(st) and re.search(r"\bawait\b|\bfetch\(|requests\.|httpx\.|urlopen", st):
                    near = "\n".join(lines[max(0, i - 12): i + 12])
                    if not tmo.search(near):
                        out.append({"path": f, "line": i + 1, "text": st[:200], "lens": "timeout", "why": "leaves the process with no time limit within 12 lines"})
                if ("fails" in syms or "hangs" in syms or "wrong" in syms) and drop.search(st):
                    out.append({"path": f, "line": i + 1, "text": st[:200], "lens": "swallow", "why": "catches an error; check that the user still hears about it"})
        users = lambda f: len(self.focus.users_of.get(f, ()))
        out.sort(key=lambda r: (-users(r["path"]), r["path"], r["line"]))
        per, keep = Counter(), []
        for r in out:
            if per[r["path"]] < 2:
                per[r["path"]] += 1
                keep.append(r)
        return keep[:10]

    @staticmethod
    def order(syms):
        """How an engineer works this kind of question, in steps; the page follows it."""
        steps = ["Follow one real run: start where it is entered and read down the path it takes."]
        if "cost" in syms:
            steps.append("Find every model call and what decides its size: which model, how much it may write, how many turns, what goes into each turn.")
        if "slow" in syms:
            steps.append("Split the wait: the time to the first thing shown, then each call that leaves the process; the biggest one is the target.")
        if "hangs" in syms:
            steps.append("Find every wait with no end: calls with no time limit, retries with no cap, a stream that is never closed, a loading flag never cleared.")
        if "fails" in syms:
            steps.append("Find where a failure is caught, and check that it becomes a message on screen rather than nothing.")
        if "wrong" in syms:
            steps.append("Find the copies: caches and saved results, and what makes them refresh.")
        if "add" in syms:
            steps.append("Find the step boundaries: where results are produced and where they are sent to the screen; a new step slots in there.")
        steps.append("Find the number that shows it today, change one lever, and compare.")
        return steps


def ask(p, q: str) -> dict:
    q = (q or "").strip()[:160]
    if not is_question(q):
        return {"q": q, "question": False}
    a = p.once("ask_obj", lambda: Ask(p))
    from .explainback import load, muted, score
    from .history import prior, removed_by
    d = load()
    o = dict(p.once(f"ask:{q.lower()}:{len(d['added'])}", lambda: a.answer(q)))
    # your verdicts so far, from every project: kinds that turned out to matter first, forms you ruled out hidden
    levers = []
    for lv in o["levers"]:
        hits = [{**h, "removed": removed_by(d, lv["id"], h["text"])} for h in lv["hits"] if not muted(d, lv["id"], h["text"])]
        # a line written the way past fixes kept taking out comes first; then the forms your verdicts say matter
        hits.sort(key=lambda h: (-min(h["removed"], 5), -score(d, lv["id"], h["text"])))
        if hits:
            levers.append({**lv, "hits": hits, "weight": round(score(d, lv["id"]), 2), "hidden": len(lv["hits"]) - len(hits),
                           "prior": round(prior(d, o["symptoms"], lv["id"]), 2)})
    order = {l: i for i, l in enumerate(x["id"] for x in o["levers"])}
    # your own verdicts first; then how often past fixes for these symptoms touched each kind, across every repo learned
    levers.sort(key=lambda lv: (-round(lv["weight"], 1), -round(lv["prior"], 1), order[lv["id"]]))
    o["levers"] = levers
    o["suspects"] = [{**x, "removed": removed_by(d, x["lens"], x["text"])} for x in o["suspects"] if not muted(d, x["lens"], x["text"])]
    try:
        o["moves"] = general_moves(p, d, o)
    except Exception:                          # no parser for moves here (the website's stand-in): the page goes on without them
        o["moves"] = []
    o["learned"] = {"repos": sum(r.get("status") == "in" for r in ((d.get("history") or {}).get("repos") or {}).values()), "verdicts": sum(v.get("real", 0) + v.get("not", 0) for v in d["lenses"].values()), "added": len(d["added"])}
    return o


MAX_MOVE_FILES = 40     # files of the part asked about that are searched for places a general fix move could be made


def general_moves(p, d, o) -> list:
    """The moves fixes make in every repository learned (history.moves_for), each with the places in the files asked about
    where it could be made, and how many of this repository's own past fixes shown made it. Generic moves come with no
    places: they are what to look for, not where. A move that takes out a call or an option is shown only when the files
    asked about use that name: a fix cannot remove what the code does not have (len() on a TypeScript page)."""
    from .history import moves_for, slug_of
    from .moves import GRAMMARS, sites
    out = moves_for(d, o["symptoms"], k=12, repo=p.once("history:slug", lambda: slug_of(p.root)), causes=causes_of(o.get("q") or ""))
    if not out:
        return []
    want = [m["move"] for m in out]
    named = {m: x[1] or x[2] for m in want for x in [re.match(r"removed (?:call ([\w$]+)\(\)|option (?:[\w$]+\.)?([\w$]+))$", m)] if x}
    names = tuple(sorted(set(named.values())))
    kept = p.once("moves:sites", dict)
    found, used = {m: [] for m in want}, set()
    for f in o.get("read") or []:
        ext = f[f.rfind("."):].lower()
        if ext not in GRAMMARS:
            continue
        key = (f, tuple(want))
        if key not in kept:
            try:
                b = (p.root / f).read_bytes()
                kept[key] = (sites(b, ext, want),
                             {n for n in names if re.search(rb"(?<![\w$])" + re.escape(n.encode()) + rb"(?![\w$])", b)})
            except (OSError, ValueError, RecursionError):
                kept[key] = ([], set())
        got, has = kept[key]
        used |= has
        for s_ in got:
            if len(found[s_["move"]]) < 6:
                found[s_["move"]].append({"path": f, **s_})
    out = [m for m in out if m["move"] not in named or named[m["move"]] in used]
    out = [m for m in out if m["scope"] != "repo"][:6] + [m for m in out if m["scope"] == "repo"][:6]
    mine = Counter(m for c in o.get("fixed") or [] for m in c.get("moves") or [])
    return [{**m, "sites": found[m["move"]], "here": mine.get(m["move"], 0)} for m in out]


def ask_brief(p, q: str) -> str:
    o = ask(p, q)
    if not o.get("question"):
        return ""
    L = [f"# Question: {o['q']}", "",
         "Facts found in the code by CodeLens; every `path:line` can be opened. Teach this with the repo-tutor skill: start from",
         "one real run, explain each lever from its smallest version, and test with the what-if questions.", "",
         f"Topic: {o['topic'] or 'the whole repository'} ({o['nfiles']} files). Symptoms: {', '.join(o['symptoms']) or 'none named'}.", "",
         *(["## Fixed before in this part (read how it was mended)"] + [f"- {x['date']} {x['sha'][:8]} {x['subject']} (touched: {', '.join(list(x['lenses'])[:3]) or 'no lever kind'})" for x in o.get("fixed", [])] + [""] if o.get("fixed") else []),
         "## How to work it"] + [f"{i}. {s}" for i, s in enumerate(o["order"], 1)]
    if o["enter"]:
        L += ["", "## Where it is entered"] + [f"- {e['kind']}: {e['text']} ({e['path']}:{e['line']})" for e in o["enter"]]
    for lib in o["libs"]:
        if lib["knobs"]:
            L += ["", f"## {lib['pkg']}: the options this code sets"] + [f"- `{k['name']}` on {k['on']} ({k['path']}:{k['line']}), {k['n']}x" for k in lib["knobs"]]
    for lv in o["levers"]:
        L += ["", f"## {lv['title']}", lv["why"], f"What if: {lv['ask']}"] + [f"- {h['path']}:{h['line']}  `{h['text']}`" for h in lv["hits"]]
    if o["suspects"]:
        L += ["", "## Suspects"] + [f"- {s['path']}:{s['line']} {s['why']}: `{s['text']}`" for s in o["suspects"]]
    return "\n".join(L) + "\n"
