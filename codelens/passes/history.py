"""History: what a repository's own commits teach, read from git without a model.

A commit is a worked example. Its subject says what kind of change it was (a fix, a feature, a refinement) and, for a fix,
the symptom ("fix report hang", "speed up map load"); its diff shows the code it targeted (the functions its hunks sit in)
and the lines that had to change. Reading those lines through the lever patterns Ask uses says what kind of lever real
fixes touched for each symptom: hang fixes add time limits, cost fixes change model options, blank screens stop
swallowing errors. Features say which kinds of file get changed together when something is added.

Where it shows:
  - on a question page: past fixes in the same files (guess what each changed, then read its diff), the files that
    needed the most fixes, and for "add" questions how features were added in this part;
  - `python -m codelens learn <folder> ...` or `learn --repo owner/name ...` reads many repositories into your memory file
    (~/.codelens/learned.json): per symptom, how often fixes touched each kind of lever; which kinds of file features
    change together; and the forms of lever lines fixes took out. Ask uses them on every project: levers that past
    fixes touched come first, and a line written the way fixes keep removing is marked. Only counts and line forms
    (names x, numbers 0, strings '') are kept, on your machine; no code and no commit messages.
"""
from __future__ import annotations

import functools
import hashlib
import itertools
import re
import shutil
import subprocess
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

FIX = re.compile(r"\b(fix|fixe[sd]|bug|hotfix|regress|crash|hang|stuck|freez|memory leak|race condition|deadlock|timeout|timed out|too slow|slow (?:load|start|down)|"
                 r"speed(?:s|ing)? up|faster|perf|latenc|stale|broken|fail|wrong|incorrect|cheaper|(?:cut|reduce|lower|trim|save)s? (?:\w+ ){0,2}(?:cost|token|spend))\w*", re.I)
CODE = re.compile(r"\.(py|ts|mts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|rb|php|cs|c|h)$")   # C was left out: redis gave no moves
COMMENT = ("//", "#", "*", "/*", "<!--", '"""', "'''")
MAX_FILES = 25                       # the pure-Python reader only (no git program): a bigger commit is left out there
MAX_LINES = 400


def mine(repo, n=2000, only=None, lens_ids=None):
    """Fix commits among the last n, newest first: subject, date, files, the symptoms its message names, the kinds of lever
    its changed lines touch, and a few of those lines. `only`: keep commits touching these files."""
    from .ask import COMPILED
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
                    "symptoms": subject_symptoms(subj), "lenses": dict(lens.most_common()), "lines": shown})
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


# commits that teach nothing about how code breaks: written by a bot, a version bump, a merge, a release
BOT = re.compile(r"\[bot\]|dependabot|renovate|github-actions|snyk|greenkeeper|semantic-release|pre-commit-ci", re.I)
CHORE = re.compile(r"^(bump |chore\(deps|build\(deps|fix\(deps|update dependenc|merge (branch|pull request|remote)|release v?\d|v?\d+\.\d+\.\d+$|initial commit$|wip$)", re.I)
REVERT = re.compile(r'^Revert "(.+)"')
# What a fix commit's subject says went wrong: cue -> (symptom, regex on the lower-cased subject). Checked blind
# against 30-subject samples per symptom from 18 repositories: the share that really named the symptom went from
# 93% to 97% (slow), 13% to 97% (hangs), 27% to 60% (fails) and 61% to 80% (wrong) next to the question words.
# Every other cue was judged later, row by row and then on rows not seen before (each one's comment says how it
# did), and leaks became a symptom of their own.
SUBJECT_CUES = {
    # slow
    "perf:": ("slow", r"^perf(?:\([^)]*\))?!?:"),
    # "slow" only where the program is: slow animations (a simulator setting), slow files a test exercises, a slow
    # gold pulse or "slowly reaching" are not (all 16 rows judged: 5 of 16 before, every one of the 5 after)
    "slow": ("slow", r"\bslow(?:ness|downs?)\b|\b(?:fix\w*|avoid\w*|prevent\w*|reduc\w*) (?:a |the |very )?slow\b|"
                     r"\b(?:is|are|was|were|be|being|too|very|really|so|unusably|extremely) slow\b|\bslower\b|"
                     r"\bslow (?:\S+ ){0,2}(?:loads?|loading|start\w*|quer(?:y|ies)|compression|render\w*|paths?|respons\w*|builds?|lookups?)\b"),
    "speed up": ("slow", r"\bspeed(?:s|ing)?[ -]?up\b|\bspeedups?\b"),
    "faster": ("slow", r"\bfaster\b"),
    "performance": ("slow", r"\bperformance\b|\bperf\b(?! test)"),
    "latency": ("slow", r"\blatenc(?:y|ies)\b(?! (?:metrics?|histograms?|stats?|tracking|measurements?|buckets?))"),
    # "lag" alone is a measure in the data (consumer group lag, replica lag, claims lag): 0 of 10 such rows were slow
    "lag": ("slow", r"\blaggy\b|\b(?:ui|input|scroll\w*|typing|animation|frame|keystroke) lag\b|\blag(?:s|ging)? (?:when|while)\b|\bsluggish\b|\bjank(?:y)?\b"),
    "optimize": ("slow", r"\boptimi[sz](?:e|es|ing|ation|ations)\b"),
    "quadratic": ("slow", r"\bquadratic\b|\bo\(n\^?2\)|\bo\(n\*\*2\)"),
    "re-render": ("slow", r"\b(?:unnecessary|extra|excessive|redundant|needless) (?:re-?renders?|re-?computations?|work|calls|requests|queries|allocations?|copies)\b"),
    "allocations": ("slow", r"\b(?:fewer|reduce[sd]?|avoid(?:s|ed)?|less) (?:allocations?|copies|copying|memory)\b"),
    # hangs
    "hang": ("hangs", r"\bhang(?:s|ing)?\b|\bhung\b"),
    "freeze": ("hangs", r"\bfreez(?:es|ing)\b|\bfroze\b|\b(?:ui|page|app|browser|editor|tab|screen|event[- ]loop|process) freeze\b|\bfreeze (?:when|on|in|after|while|during)\b"),
    "stuck": ("hangs", r"\bstuck\b"),
    "deadlock": ("hangs", r"\b(?:dead|live)lock(?:s|ed|ing)?\b"),
    "infinite": ("hangs", r"\binfinite(?:ly)? (?:loop|recursion|wait|spin|render|re-?render|retr(?:y|ies)|load(?:ing)?)s?\b|\bendless(?:ly)? (?:loop|wait|spin|render|load(?:ing)?)s?\b"),
    "never": ("hangs", r"\bnever (?:resolv|return|finish|complet|end|settl|exit|terminat|clos|stop|load)(?:s|es|ed|d)\b"),
    # a timeout the program did not keep, so it waited on: "times out" and "timed out" name a state or a trigger
    # (a timed out script, destroy the socket when it times out) and "add a timeout" an option (all 21 rows judged:
    # 6 named a wait that ran on, 5 of them honour or enforce a timeout; the sixth is told by "indefinite blocking")
    "timeout": ("hangs", r"\b(?:honou?r\w*|respect\w*|enforc\w*|ignor\w*|obey\w*)\b (?:\S+ ){0,3}time ?outs?\b"),
    "unresponsive": ("hangs", r"\bunresponsive\b|\bnot respond\w*"),
    "forever": ("hangs", r"\b(?:block|wait|spin|run|load|hang|poll)(?:s|ed|ing)? forever\b|\bindefinite(?:ly)? (?:block|wait|hang|poll|stall)\w*|"
                         r"\b(?:block|wait|hang|poll|stall)(?:s|ed|ing)? indefinitely\b"),
    # fails
    "crash": ("fails", r"\bcrash(?:es|ed|ing)?\b"),
    "panic": ("fails", r"\bpanic(?:s|ked|king)?\b|\bsegfaults?\b|\bsegmentation fault\b"),
    # memory errors: named a crash in 8 of 8 rows judged blind; an exception's or error's own name did in 7 of 22 (most were
    # names in the code: a leak "on OutOfDirectMemoryError", throwOnError), so names stay out
    "memory": ("fails", r"\bsig(?:abrt|segv|bus|fpe|ill)\b|\buse[- ]after[- ]free\b|\bdouble[- ]free\b|\bnull(?: pointer)? (?:deref\w*|reference)\b|"
                        r"\bnullptr deref\w*|\bout[- ]of[- ]bounds\b|\b(?:stack|buffer|heap) overflow\b"),
    "exception": ("fails", r"\bexceptions?\b|\bthrows?\b|\bthrown\b|\bunhandled\b|\buncaught\b"),
    "error names": ("fails", r"\b(?:type|reference|key|attribute|index|value|runtime|syntax|assertion|import|name)error\b|\bnull ?pointer\b|\bnpe\b|\bcannot read propert|\bis not a function\b|\bundefined is not\b|\bis undefined\b|\bis null\b"),
    # "fail" names what went wrong where something fails to, on, with or under something: "handle X failures",
    # "a failed read", "single point of failure", "propagate failures" name code. Fresh rows judged blind: of those
    # the word alone kept, 1 of 10 said the program failed; of those this form keeps, 13 of 15 (left out: 5 of 15)
    "fails": ("fails", r"\bfail(?:s|ed|ing|ures?)? (?:to|on|with|for|in|under|when|while|if|after|at)\b"),
    # "error" alone is mostly a word for code (error scope, error symbols, a field error, propagate errors, error
    # timings): 8 of 54 rows judged blind named a failure someone ran into. Kept where the fix stops one happening or
    # fixes something raising one: on fresh rows judged blind, 11 of 15 kept were right, 4 of 15 left out
    "error": ("fails", r"\bfix\w*(?: \S+){0,4} (?:rais|throw)(?:es|s|ing)? (?:an? |the )?(?:\w+ )?errors?\b|"
                       r"\b(?:avoid\w*|prevent\w*|don'?t|do not|never|no longer)\b(?: \S+){0,4} errors?\b"
                       r"(?! (?:messages?|handling|texts?|copy|pages?|boundar\w*|codes?|types?|states?|reporting|formatting|display|logging|logs?|spam))"),
    "broken": ("fails", r"\bbroken\b|\bbreakage\b|\bbroke\b|\bbreaks\b(?! (?:line|change|point|word))|\bbreaking (?!changes?\b)\w+"),
    "not working": ("fails", r"\b(?:doesn'?t|does not|don'?t|do not|didn'?t|not|stopped|stop|no longer) work(?:s|ing)?\b|"
                             r"\bmake[s]? (?:\S+ ){1,4}work\b|\bwork(?:s)? (?:again|correctly|properly)\b"),
    # a status someone got, not a count (500 mi, 500 ids, "of 500"): all 11 rows judged, 4 named a failure
    "http": ("fails", r"\b(?:404|500|502|503)s?\b(?= (?:on|when|for|errors?|responses?|pages?|status)\b)|\b(?:404|500|502|503) (?:not found|internal)\b|"
                      r"\b(?:a|an|instead of an?|returns?|returned|returning|got|gets|getting|giving|gives|throws?|threw|http) (?:404|500|502|503)\b"),
    # wrong
    "wrong": ("wrong", r"\bwrong(?:ly)?\b|\bincorrect(?:ly)?\b|\binaccura\w+|\berroneous\w*"),
    # stale only where it names what someone sees or reads: "stale effects", "stale timeouts", "stale callbacks" name code
    "stale": ("wrong", r"\bstale (?:data|values?|rows?|results?|counts?|totals?|numbers?|figures?|caches?|cached \w+|reads?|"
                       r"responses?|content|info(?:rmation)?|lists?|pages?|copy|copies|views?|ui|screens?|answers?|prices?|items?|"
                       r"entries|records?|index \w+)\b|\b(?:show|shows|showed|showing|display\w*|render\w*|return\w*|serv\w*|"
                       r"read(?:s|ing)?|use[sd]?|using|keep\w*) (?:a |the )?stale\b|\boutdated\b|\bout of date\b|\bout of sync\b"),
    "mismatch": ("wrong", r"\bmismatch(?:es|ed|ing)?\b|\bmis(?:calculat|count|report|label|pars|match|order|align|detect)\w*"),
    # "duplicate" alone names no symptom: duplicate code, imports, keys or input far more often than a repeat someone saw
    # (judged blind: 6 of 30 random rows, and two rules tried on fresh rows kept no better). What was seen twice still counts.
    "twice": ("wrong", r"\b(?:show\w*|display\w*|render\w*|print\w*|log(?:s|ged|ging)?|sen[dt]\w*|fir(?:e|es|ed|ing)|emit\w*|count\w*|"
                       r"charg\w*|list(?:s|ed|ing)?|dispatch\w*|notif\w*|email\w*|post(?:s|ed|ing)?|submit\w*)\b(?: \S+){0,4} twice\b|"
                       r"\b(?:shown|displayed|rendered|printed|logged|sent|listed|counted|charged|emailed) (?:\S+ )?(?:twice|two times)\b|"
                       r"\bdouble[- ](?:count|submit|charg)\w*"),
    "flicker": ("wrong", r"\bflicker(?:s|ing)?\b|\bjump(?:s|ing|y)\b"),
    "lost": ("wrong", r"\b(?:is|are|was|were|gets?|got|being|not|never|be) lost\b|\blos(?:e|es|ing) (?:data|state|focus|changes|input|messages?|events?)\b|\bdisappear(?:s|ed|ing)?\b|\bvanish(?:es|ed|ing)?\b"),
    # leaks: memory or a resource (a buffer, a handle, a thread, a connection) kept after use. 24 of 30 rows judged blind
    # were; the other six said something leaked into or across a place it does not belong, or leaked errors or keys
    # (see CUE_NOT). Of 23 rows the first drop rule took out, 4 were leaks ("leaks when errors are encountered"), so it
    # was narrowed until none were; then 13 of 15 kept rows not seen before were leaks
    "leak": ("leaks", r"\bleak(?:s|ed|ing)?\b"),
    # cost
    # what the program cost, not "at the cost of" or what a chunk costs: all 8 rows judged, 1 said so
    "cost": ("cost", r"\bcost(?:s|ed)? (?:\d+ ?%|(?:\d+x|twice|double|more|too much)\b)|\bcostly\b|\bcheaper\b|"
                     r"\b(?:reduc|cut|lower|sav|halv)\w* (?:the |our |llm |api |token |model |query )?costs?\b|\bover-?spend\w*"),
    "tokens": ("cost", r"\b(?:fewer|less|reduce[sd]?|reducing|save[sd]?|saving|cut(?:s|ting)?) (?:llm |prompt |input |output )?tokens?\b|\btoken (?:usage|count|budget|cost|spend)s?\b"),
}
_SUBJECT = {k: (s_, re.compile(p_)) for k, (s_, p_) in SUBJECT_CUES.items()}
# what a cue does not count on, taken out of the subject before that cue is looked for. Judged blind on rows the rule had
# not seen: "wrong" before a piece of code or text (a type, a link, a check, an error message) names the cause, and 1 of 11
# such rows said the program gave a wrong result, against 9 of 10 of the rest; "mismatch" beside a type, hydration, a
# warning or an error the fix throws said it 1 of 15 times, the rest 8 of 15.
_TRIGGER = (r"\b(?:when|whenever|if|on|upon|after|once|via|during|while|before)\b(?: [\w'.()/-]+){0,3}? "
            r"(?:fail\w*|throw\w*|thrown|errors?|erroring|errored|exceptions?|reject\w*)\b")
CUE_NOT = {
    "wrong": r"\b(?:wrong|incorrect|erroneous)(?:ly)? (?:\S+ ){0,2}(?:links?|types?|typings?|annotations?|signatures?|credentials?|passwords?|"
             r"descriptions?|docs?|docstrings?|documentation|comments?|operators?|comparisons?|conditions?|checks?|variables?|imports?|"
             r"spelling|typos?|errs?|errors?|errno|messages?|warnings?)\b|\btypes?\b[^.]{0,60}\b(?:is|are|was|were) (?:wrong|incorrect)\b",
    "mismatch": r"^.*\b(?:types?|typings?|hydration|warn\w*|throw\w*|reject\w*|raise\w*|\w*exceptions?|errors?|assert\w*)\b.*$",
    # a failure, a throw or an error after "when", "on", "after" or "via" is what set the bug off, not what went wrong
    # (keep data on a failed refetch, fire close when the connection fails, stop when its callback throws). For
    # "exception", fresh rows judged blind: 4 of 6 kept were right, 0 of 6 taken out
    "fails": _TRIGGER, "exception": _TRIGGER, "error": _TRIGGER,
    # line, text and word breaks, breaking a call (a formatter), breaking API changes, and input that came broken
    # (a broken pipe, WAL, AOF tail or PATH): all 43 "broken" rows judged, 14 named a failure, 14 of the 16 left
    "broken": r"\b(?:line|text|word|mid-word|page|column|soft|hard)[- ]breaks?\b|\bbroken words\b|\b(?:prefer |before |tie[- ])breaking\b|"
              r"\bbreaking (?:up|out|down|apart|into|calls?|eligible|deprecations?|\w+ (?:api )?changes?)\b|"
              r"\bbroken[- ](?:pipes?|wal|aof|path|stdout|stdin|links?|bench\w*|failpoints?|helper\w*)\b|\bbreaks? (?:right )?(?:before|after) returns?\b",
    "panic": r"\bpanic (?:messages?|text|output|info|details)\b|\b(?:details|info|context|values?) in (?:the |a )?(?:\w+ )?panics?\b",
    "speed up": r"\bspeedups? extras?\b",
    "leak": r"\bleak(?:s|ed|ing)? (?:\S+ ){0,3}(?:into|across|past|outside|between)\b|\bleak(?:s|ed|ing)? to\b|::leak\b|"
            r"\bleak(?:s|ed|ing)? (?:(?!(?:for|in|when|on|with|during|after|if|while|of)\b)\S+ ){0,2}"
            r"(?:errors?|exceptions?|secrets?|credentials?|tokens?|keys?|info\w*)\b|"
            r"\b(?:key-names?|credentials?|secrets?|info\w*|pii|types?) leaks?\b|\bleak (?:\S+ )?(?:scope|detect\w*|checks?|checker|tests?|reports?|profiles?)\b",            # the name of a package's extras, not a speed-up
    "http": r"\b(?:404|500|502|503)(?:-| (?:mi|km|ms|miles?|ids?|npis?|hcps?|providers?|rows?|items?|records?|lines?|characters?|bytes?))\b",
}
_CUE_NOT = {k: re.compile(p_) for k, p_ in CUE_NOT.items()}
# words for a cause, not for what went wrong: a race or an off-by-one ended in a crash, a hang, a leak or a wrong value,
# and the subject seldom says which. Judged blind against the text of the commit: 8 of 30 "race" subjects and 1 of 3
# "off by one" ones said the program gave a wrong result. They still tell a fix (fix_words), with no symptom.
CAUSE_CUES = {"race": r"\brace(?:[ -]conditions?|s)?\b|\bdata race\b|\bracy\b", "off by one": r"\boff[- ]by[- ]one\b"}
_CAUSE = {k: re.compile(p_) for k, p_ in CAUSE_CUES.items()}
# a fix whose subject is about docs, tests, the build or the tooling: what it fixed was not the program at run time
NOT_RUNTIME = re.compile(r"\b(?:readme|docs?|documentation|document(?:ed|ing)|docstrings?|typos?|spelling|grammar|changelog|comments?|examples?)\b|"
                         r"^\w*\((?:tests?|ci|docs?|examples?|build|deps|chore)\b|^(?:\w+(?:\([^)]*\))?: )?document\b|\bwpt\b|\bxfails?\b|\bstale[ -]bot\b|\bstale\.ya?ml\b|\bgithub actions?\b|"
                         r"\b(?:in|for|of|the|fix(?:es|ed)?) (?:\w+ )?tests?\b|\btests? (?:on|for|in|that|which|fail\w*|break\w*|hang\w*|timeouts?|flak\w*)\b|"
                         r"\btest(?!ing\b|ed\b|ers?\b|s\b)[a-z0-9_]{4,}\b|"
                         r"\b(?:failing|failed|flaky|broken|fix(?:es|ed)?) (?:(?:\w+ )?tests?|ci|builds?|checks?|lint\w*|jobs?|workflows?|specs?|benchmarks?)\b|"
                         r"\b(?:tests?|ci|builds?|lint\w*|jobs?|workflows?|benchmarks?|checkstyle|clippy|mypy|tsc|eslint|type[- ]?check\w*) "
                         r"(?:fail\w*|break\w*|broken|errors?|timeouts?|time ?outs?|flak\w*)\b|"
                         r"\b(?:type|lint|linting|checkstyle|clippy|mypy|tsc|eslint|compiler?|compilation|build|warnings?) errors?\b")
# an error the fix adds on purpose (throw on bad input, raise ValueError): not a failure it fixed
ADDS_ERROR = re.compile(r"(?<!not )(?<!n't )(?<!never )\b(?:throws?|raises?|throwing|raising|emit|emits)\b "
                        r"(?:on|if|when|for|early|(?:(?:an?|the|right|proper|clear|better|descriptive|helpful|meaningful|correct) )*\w*(?:error|exception))\b|"
                        r"\bshould (?:throw|raise|error|fail)\b|\b(?:fail|crash|panic)[ -](?:fast|early)\b|\bfail(?:s|ing|ed)? to (?:raise|throw|error|reject|warn)\b|(?:^|: )fail (?!to\b)\w+")
QUIET = {"exception", "error names", "error", "fails"}
_LEAK = re.compile(r"\bleak(?:s|ed|ing)?\b")
# about what is logged or said, not about what failed: the error cues alone do not make it a failure
TELLS = re.compile(r"\b(?:log|logs|logging|logged|spam|warn|warns|warning|warnings|diagnostics?|reason|wording|say|says|said|explain\w*|messages?)\b")
TELLS_ERROR = re.compile(r"\b(?:surfac\w*|report(?:s|ed|ing)?|record(?:s|ed|ing)?|preserv\w*|show(?:s|ing)?|display\w*|expos\w*|chain\w*|forward\w*|sinks?)\b"
                         r" (?:\S+ ){0,3}(?:errors?|failures?|exceptions?)\b")
MEASURES = re.compile(r"\b(?:add|added|adds|record\w*|track\w*|measur\w*|report\w*|expos\w*)\b[^.]{0,30}\blatenc")



def subject_cues(subject: str) -> list:
    """Which symptom cues a commit subject names. Stricter than the question words (ask.symptoms_of): a subject is
    written by the one who fixed it, so a word only counts where it says what went wrong at run time."""
    low = subject.lower().replace("`", "")
    if NOT_RUNTIME.search(low):
        return []
    got = [k for k, (_, r) in _SUBJECT.items() if r.search(_CUE_NOT[k].sub(" ", low) if k in _CUE_NOT else low)]
    # a leak is what went wrong; the exception or the failure is when it happened (leak on exception, leak via a
    # failed future, leak when an OOME is thrown): 6 of 6 such rows judged blind named no failure
    if _LEAK.search(low):
        got = [k for k in got if k not in QUIET]
    if TELLS.search(low) or TELLS_ERROR.search(low) or (ADDS_ERROR.search(low) and not re.search(r"(?:\b(?:not|never|no longer|stop\w*|avoid\w*|prevent\w*|instead of)\b|n't\b)[^.]{0,24}\b(?:throw|raise|error|fail)|\bfix\w*\b.{0,40}\b(?:raising|throwing)\b", low)):
        got = [k for k in got if k not in QUIET]
    if MEASURES.search(low):
        got = [k for k in got if k != "latency"]
    return got


def subject_symptoms(subject: str) -> list:
    """The symptoms a commit subject names, each once, in cue order."""
    out = []
    for k in subject_cues(subject or ""):
        if SUBJECT_CUES[k][0] not in out:
            out.append(SUBJECT_CUES[k][0])
    return out


# A fix told by its words alone, for commits with no fix: label. Each rule was kept only where commits labelled fix:/feat:
# agreed with it at least nine times in ten, and the whole was checked blind on repositories that label nothing (tokio,
# grpc-go, netty, ruff, httpx): of the commits it called fixes, 77% and 87% on two fresh samples really fixed the program,
# against 55% and 77% for the looser words it replaces.
FIX_RULES = {
    "fix word": r"^(?:fix|fixes|fixed|fixing|hotfix|bugfix)\b(?!-)|\b(?:fix|fixes|fixed)\b(?!-)",
    "bug": r"\bbugs?\b|\bbugfix\b|\bregress(?:ion|ions|ed)?\b",
    "leak": r"\b(?:memory |resource |fd |socket |connection )?leak(?:s|ed|ing)?\b",
    "no longer": r"\bno longer\b",
    "don't harm": r"(?:\bdo not|n't|\bnever|\bstop(?:s|ped)?|\bavoid(?:s|ed|ing)?|\bprevent(?:s|ed|ing)?)\b(?: [\w'-]+){0,3} (?:crash\w*|panic\w*|throw\w*|hang\w*|"
                  r"fail\w*|los[ei]\w*|lost|reset\w*|drop\w*|leak\w*|block\w*|overflow\w*|corrupt\w*|break\w*|error\w*|duplicat\w*|double\w*|skip\w*|ignor\w*|"
                  r"truncat\w*|swallow\w*|miss\w*)\b",
    "handle null": r"\bhandle[sd]? (?:a |an |the )?(?:null|nil|none|undefined|empty|missing|zero|negative|nan|invalid|unknown|edge)\b",
    "make work": r"\bmake[s]? (?:\S+ ){1,4}work\b|\bwork(?:s)? (?:again|correctly|properly)\b",
    "correctly": r"\b(?:correctly|properly)\b",
    "ensure": r"^ensure\b",
}
_FIX = {k: re.compile(v) for k, v in FIX_RULES.items()}
# tests, docs, the build, the tooling and releases: what such a commit fixed is not the program, whatever broke there
NOT_PROGRAM = re.compile(r"\b(?:typos?|spelling|grammar|lint\w*|clippy|flake8|mypy|eslint|prettier|warnings?|formatting|format|docs?|documentation|"
                         r"docstrings?|comments?|readme|changelog|examples?|tests?|testing|testsuite|test-suite|testdata|interop|kokoro|ci|workflows?|"
                         r"benchmarks?|benches|deps|dependenc\w+|licen[cs]es?|staging|staged|revapi|maven|gradle|pom|publish\w*|packaging|pyright|pylint|"
                         r"circleci|travis|appveyor|editorconfig|changesets?|cargo\.toml|docsrs|msrv|toolchain|"
                         r"type[- ]?check\w*|godoc|javadoc|rustdoc|doc-cfg)\b|"
                         r"\bbuilds? (?:errors?|failures?|fail\w*|break\w*|scripts?|system|config\w*|warnings?|on)\b|\bfix(?:es|ed)? (?:the )?(?:build|compil\w+)\b|"
                         r"^build\b|\bcompil(?:e|ation) (?:errors?|warnings?|failures?)\b|\b(?:broken|dead|doc) links?\b|\bversion number\b|"
                         r"\brelease (?:notes|process|scripts?|workflow)\b|_tests?\b|\btest_|_bench\w*|^(?:upgrade|bump|revert)s?\b|^typing\b|"
                         r"^update (?:to|\w+ to) v?\d|\bupdate to\b")
TEST_NAME = re.compile(r"[a-z0-9]Tests?\b|[a-z0-9]Benchmarks?\b|\bTest[A-Z0-9_]\w*|\bBenchmark[A-Z]\w*")


def fix_words(subject: str) -> bool:
    """Whether a subject's words alone say the commit fixed the program (a bug, a crash, a leak, a slowdown), strictly:
    any word of tests, docs, the build or a release says no, whatever else the subject says."""
    whole = re.sub(r"\s*\(#\d+\)(?:\s*\(#\d+\))*\s*$", "", subject or "")
    bare = re.sub(r"^\[[^\]]{1,24}\]\s*", "", whole)          # "[ty] Revert ...": a tag in brackets says nothing of the kind
    if NOT_PROGRAM.search(whole.lower()) or NOT_PROGRAM.search(bare.lower()) or TEST_NAME.search(whole):
        return False
    m = CONV.match(bare)
    low = (bare[m.end():] if m else bare).strip().lower()
    if any(rx.search(low) for rx in _FIX.values()):
        return True
    # a strong cue (crash, hang, wrong) or a cause (a race); "error", a stale copy or a cost alone can be a feature
    if not NOT_RUNTIME.search(low) and any(rx.search(low) for rx in _CAUSE.values()):
        return True
    return bool(set(subject_cues(low)) - QUIET - {"twice", "stale", "cost"})


def symptoms_of(subject: str, ev: str = "") -> list:
    """What went wrong: what the subject names (subject_symptoms), or, where it names nothing, what the body's evidence
    names by the cues bodies are trusted for (bodies.py)."""
    got = subject_symptoms(subject)
    if got or not ev:
        return got
    from .bodies import body_symptoms
    return body_symptoms(ev, subject)


@functools.lru_cache(maxsize=1)
def _labels():
    """Changes when the labeler does (subjects, fix words, bodies): links counted under other labels are counted again."""
    import hashlib
    import json

    from .bodies import version
    pats = [version(), SUBJECT_CUES, NOT_RUNTIME.pattern, ADDS_ERROR.pattern, sorted(QUIET), TELLS.pattern, TELLS_ERROR.pattern, MEASURES.pattern,
            FIX_RULES, NOT_PROGRAM.pattern, TEST_NAME.pattern, CAUSE_CUES, CUE_NOT]
    return hashlib.sha1(json.dumps(pats, sort_keys=True).encode()).hexdigest()[:8]

# files nobody wrote by hand: their lines say nothing about a fix
VENDOR = re.compile(r"(^|/)(vendor|node_modules|dist|third_party|generated|__generated__|\.next|coverage)/|\.min\.(js|css)$|(\.lock|-lock\.json|\.snap)$")


def label_of(subject: str):
    """The kind a commit says it is with a conventional prefix (fix:, feat(x):), or None: the ground truth the guess is
    checked against."""
    m = CONV.match(subject)
    return KINDS_CONV.get(m[1].lower()) if m else None


def guess_of(subject: str, shape=None) -> str:
    """fix, feature, refine or change from the words of a subject (a prefix taken off) and, for a plain sentence, the
    diff's shape (born: new functions, plus and minus: lines added and taken out)."""
    if fix_words(subject):
        return "fix"
    m = CONV.match(subject)
    if m:                                       # a scope ("admin: add a person"): the words after it say the kind
        subject = subject[m.end():]
    if REFINE.search(subject):
        return "refine"
    if FIX.search(subject) or BEHAVIOUR.search(subject):
        return "change"                         # sounds like a fix, but not surely one: counted as neither fix nor feature
    if FEATURE.search(subject):
        return "feature"
    if shape:
        born, plus, minus = shape
        if born >= 1 and plus >= 3 * max(1, minus) and plus >= 15:
            return "feature"
        if born == 0 and minus >= plus * 0.6:
            return "refine"
    return "change"


def kind_of(subject: str, shape=None) -> str:
    """fix, feature, refine or change: the label if the commit carries one, else the guess."""
    return label_of(subject) or guess_of(subject, shape)


def noise_of(author: str, subject: str):
    """Why a commit is left out of everything learned, or None."""
    if BOT.search(author or ""):
        return "bot"
    if CHORE.search(subject):
        return "chore"
    return None


def drop_reverted(rows):
    """A revert, and the commit it took back, teach nothing: the second was not the fix after all."""
    back = {m[1][:160] for x in rows if (m := REVERT.match(x["subject"]))}
    for x in rows:
        if REVERT.match(x["subject"]):
            x["kind"], x["why"] = "noise", "revert"
        elif x["subject"] in back and x["kind"] != "noise":
            x["kind"], x["why"] = "noise", "reverted"
    return rows


COPY_TAGS = re.compile(r"^(\s*\[[^\]]{1,24}\])+\s*|^(auto-?port|back-?port|cherry-?pick(ed)?)\b[^:]{0,24}:\s*|(\s*\((#|gh-)\d+\))+\s*$", re.I)
# [3.13] ..., Auto-port 4.1: ..., Backport to 1.x: ..., ... (GH-1234) (#1240)


def drop_copies(rows):
    """A fix picked onto other branches (a backport) is one fix: counted once per branch, a repository that keeps four
    release branches gave every backported fix four rows (openssl 63% of its fix rows, nats-server 52%), and the tests
    took the copies for agreeing evidence. A copy changes the same lines, or names the same subject (its branch tag and
    pull request numbers aside) on the same functions; the first read is kept."""
    seen = set()
    for x in rows:
        keys = {k for k in (("lines", x.get("same")), ("subject", COPY_TAGS.sub("", x["subject"]).lower(), tuple(x.get("targets") or ())))
                if k[-1]}
        if keys & seen and x["kind"] != "noise":
            x["kind"], x["why"] = "noise", "copy"
        seen |= keys
    return rows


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
    if re.search(r"(^|/)(routers?|routes?|server|handlers?|controllers?|endpoints?|backend)/", low) or low.endswith((".py", ".go", ".rb", ".java", ".rs", ".c", ".h")):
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
    lines = _git_lines(root, ["-U0", "--no-ext-diff", "-p"], args, relative)
    if lines is None:
        return None
    try:
        return drop_copies(_parse(lines))
    except _Unread:
        return None


def patches(root, shas, relative=True):
    """The same reading, for chosen commits only (a question page reads the few it shows, not the whole history)."""
    if not shas:
        return []
    lines = _git_lines(root, ["-U0", "--no-ext-diff", "-p", "--no-walk=unsorted"], list(shas), relative)
    if lines is None:
        return []
    try:
        return _parse(lines)
    except _Unread:
        return []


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
        sha, date, author, subj, msg, body = _split(block)
        st = {}
        for ln in body.split("\n"):
            k, _, f = ln.partition("\t")
            if f and k[:1] in "AMDT" and not VENDOR.search(f):
                st[f] = k[:1]
        if not st:
            continue
        why = noise_of(author, subj)
        out.append({"sha": sha, "date": date, "subject": subj[:160], "kind": "noise" if why else kind_of(subj), "why": why,
                    "status": st, "files": [f for f in st if CODE.search(f)]})
    return drop_reverted(out)


def _log_cmd(git, root, how, args, relative):
    # --no-textconv: never a repository's converters (Git for Windows turns every PDF into text with one, which can hang
    # and, killed at the time limit, leave the pipe open forever)
    cmd = [git, "-C", str(root), "log", "--format=%x1e%H%x1f%ad%x1f%an%x1f%s%x1f%b%x1d", "--date=short", "--no-color", "--no-textconv", *how]
    return cmd + (["--relative"] if relative else []) + list(args)


class _Unread(Exception):
    """git stopped before its output ended: it failed, or ran past the time limit."""


def _git_lines(root, how, args, relative, timeout=900):
    """The same output a line at a time, never held whole: 3000 commits with their diffs can pass a gigabyte, and held
    as bytes, as text and split into commits that took 5.5 GB. The lines end without their newline. Raises _Unread once
    they run out if git failed or ran past `timeout` seconds. None when git is missing."""
    git = shutil.which("git")
    if not git:
        return None
    cmd = _log_cmd(git, root, how, args, relative)

    def read():
        try:
            run = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise _Unread from e
        late = threading.Timer(timeout, run.kill)
        late.start()
        try:
            for raw in run.stdout:
                yield (raw[:-1] if raw.endswith(b"\n") else raw).decode("utf-8", "replace")
            if run.wait() != 0:
                raise _Unread
        finally:
            late.cancel()
            if run.poll() is None:
                run.kill()
            run.stdout.close()
            run.wait()
    return read()


def _git_log(root, how, args, relative):
    """git log's output whole, for small reads (the files each commit touched, no diffs). None when git is missing."""
    git = shutil.which("git")
    if not git:
        return None
    cmd = _log_cmd(git, root, how, args, relative)
    try:
        run = subprocess.run(cmd, capture_output=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.decode("utf-8", "replace") if run.returncode == 0 else None


def _split(block):
    """One commit of _git_log's output: sha, date, author, subject, message body, and the rest (its diff or files)."""
    head, _, rest = block.partition("\x1d")
    sha, date, author, subj, msg = (head.split("\x1f") + [""] * 5)[:5]
    return sha, date, author, subj.strip(), msg.strip(), rest


def _commits(lines):
    """Each commit in _git_log's format from its lines: (sha, date, author, subject, body, its diff's lines). The diff's
    lines are read from `lines` as they are used, so one commit's diff is never held whole either."""
    at = 0

    def which(ln):
        nonlocal at
        at += ln.startswith("\x1e")
        return at
    for k, group in itertools.groupby(lines, which):
        if not k:
            continue                                     # before the first commit
        head = []
        for ln in group:
            head.append(ln)
            if "\x1d" in ln:
                break
        sha, date, author, subj, msg, rest = _split("\n".join(head)[1:])
        yield sha, date, author, subj, msg, itertools.chain([rest], group)


def _parse(lines):
    """Commits from `git log -p -U0` output in the format above, given as its lines (or whole, as text)."""
    from .ask import COMPILED
    from .bodies import evidence
    from .explainback import shape
    out = []
    for sha, date, author, subj, msg, diff in _commits(lines.split("\n") if isinstance(lines, str) else lines):
        allf, files, lens, shown, targets, path, status = [], [], Counter(), [], Counter(), None, {}
        plus = minus = born = 0
        same = hashlib.md5()                       # the changed lines themselves: a copy on another branch has the same
        took, put = {}, set()                      # forms of lever lines taken out, and of lines put in
        for ln in diff:
            if ln.startswith("diff --git "):
                m = re.match(r"diff --git a/(.*?) b/(.*)$", ln)
                p_ = m[2] if m else None
                if p_ and VENDOR.search(p_):      # a lockfile, a bundle, generated code: not written by hand
                    p_ = None
                if p_:
                    allf.append(p_)
                path = p_ if p_ and CODE.search(p_) else None
                if path:
                    files.append(path)
                    status[path] = "M"
                continue
            if path is None:
                continue
            if ln.startswith(("new file mode", "deleted file mode", "rename from ")):     # how the file changed: A, D or R:old path
                status[path] = "A" if ln[0] == "n" else "D" if ln[0] == "d" else "R:" + ln[12:]
                continue
            if ln.startswith("@@"):
                ctx = ln.split("@@", 2)[-1]
                t = TARGET.search(ctx) or re.search(r"([A-Za-z_]\w*)\s*\(", ctx)
                if t:
                    targets[f"{path}::{t[1]}"] += 1
                continue
            if not ln or ln[0] not in "+-" or ln.startswith(("+++", "---")):
                continue
            same.update(f"{path.rsplit('/', 1)[-1]}{ln[0]}{ln[1:].strip()}\n".encode("utf-8", "replace"))
            if ln[0] == "+":
                plus += 1
                if TARGET.match(ln[1:].strip()):
                    born += 1
            else:
                minus += 1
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
        if not allf:                       # every commit counts once, however many files: a big one is not left out
            continue
        label, guess, why = label_of(subj), guess_of(subj, (born, plus, minus)), noise_of(author, subj)
        kind = "noise" if why else label or guess
        ev = evidence(msg) if kind != "noise" else ""
        gone = [f"{l}|{f}" for f, l in took.items() if f not in put][:20]     # changed, not just edited (timeout=10 -> 30 keeps its form)
        out.append({"sha": sha, "date": date, "subject": subj[:160], "kind": kind, "label": label, "guess": guess, "why": why,
                    "files": files[:12], "status": status,
                    "roles": sorted({role(f) for f in allf} - {"other"}), "targets": [t for t, _ in targets.most_common(8)],
                    "symptoms": symptoms_of(subj, ev), "body": ev, "lenses": dict(lens.most_common()), "lines": shown, "gone": gone,
                    "same": same.hexdigest()[:12] if plus + minus else ""})
    return drop_reverted(out)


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
        s = 3 * len(syms & set(subject_symptoms(c["subject"]))) + min(2, len(here))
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
    top = [c for _, _, c, _ in rows[:k]]
    want = [c for c in top if "moves" not in c and c.get("status")]
    if want:                                       # what each shown commit changed in the code's structure (moves.py)
        try:
            from .moves import of_commits
            got = of_commits(p.root, want, _prefix(p.root))
            for c in want:
                c["moves"] = sorted(got.get(c["sha"], ()))
        except Exception:
            pass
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
    """The same, from every repository accepted into the memory."""
    rec = {k: v for k, v in ((d.get("history") or {}).get("recipes") or {}).items() if v > 0}
    tot = sum(rec.values())
    return [{"roles": k, "share": round(v / tot, 2), "n": round(v)} for k, v in sorted(rec.items(), key=lambda kv: -kv[1])[:5]] if tot else []


def _add(into: dict, src: dict, w=1.0):
    """Add one repository's counts, weighted, nested as deep as they go (symptom -> lever)."""
    for k, v in src.items():
        if isinstance(v, dict):
            _add(into.setdefault(k, {}), v, w)
        else:
            into[k] = into.get(k, 0) + w * v


# ---------------------------------------------------------------- checks before anything is added
# Nothing read from a repository goes into the memory as it is read. Its commits are cleaned first (bots, version bumps,
# merges, reverts and the commits they took back, lockfiles and generated files: see noise_of, drop_reverted, VENDOR),
# then the repository is judged (judge), then the memory is rebuilt from the repositories that passed (rebuild), and the
# rebuild tests what was learned on repositories it did not learn from (held_out) before a question page may use it.
MIN_COMMITS = 20      # fewer readable commits: too little to measure anything about the repository, so it is left out
MIN_CHECK = 10        # guesses checked against labels: fewer and the share right means little
MIN_RIGHT = 0.6       # the share of word-guesses a label must confirm before the unlabelled commits' guesses count
MAX_COPY = 0.5        # this share of commits in common with a repository already in: a fork, a mirror, a template copy
CAP = 400             # one repository weighs at most this many fixes (and features), so one long history cannot set the rest
SKETCH = 32           # commit ids kept per repository, to tell copies apart: the smallest ones, cut to 10 characters
MIN_HELD = 20         # held-out lever counts a symptom needs before its test means anything
ALPHA = 10            # a symptom's own counts start from the levers of every fix and move off them only with evidence
KEEP_FORMS = 100      # removed forms kept per repository


def sketch(rows, k=SKETCH):
    """The k smallest commit ids of a repository: two repositories' sketches estimate the share of commits they have in
    common without keeping either history (commit ids are random, so the smallest are a fair sample)."""
    return sorted({x["sha"][:10] for x in rows if x.get("sha")})[:k]


def overlap(a, b, k=SKETCH) -> float:
    """The estimated share of commits two repositories have in common (Jaccard), from their sketches."""
    if not a or not b:
        return 0.0
    union = sorted(set(a) | set(b))[:k]
    both = set(a) & set(b)
    return sum(x in both for x in union) / len(union)


KEEP_MOVES = 300      # moves kept per repository and kind of commit


def _prefix(root) -> str:
    """Where root sits inside its repository ('' at the top): paths read with --relative need it back to read files."""
    git = shutil.which("git")
    if not git:
        return ""
    try:
        return subprocess.run([git, "-C", str(root), "rev-parse", "--show-prefix"], capture_output=True,
                              timeout=30).stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def attach_moves(root, rows, relative=True):
    """Each fix's moves (moves.py: what it changed in the code's structure), and those of as many other commits, an even
    sample, to compare against. In place: rows read get `moves`."""
    from .moves import of_commits
    prefix = _prefix(root) if relative else ""
    fx = [x for x in rows if x["kind"] == "fix" and x.get("status")]
    ot = sorted((x for x in rows if x["kind"] in ("feature", "refine", "change") and x.get("status")),
                key=lambda x: x["sha"])[:max(len(fx), 50)]          # commit ids are random: sorted by id is a fair sample
    got = of_commits(root, fx + ot, prefix, counted=True)
    for x in fx + ot:
        if x["sha"] in got:
            m, n = got[x["sha"]]
            x["moves"], x["funcs"] = dict(m), n    # how many of the functions it changed made each move; how many changed
    return rows


def summarize(every):
    """One repository's commits as counts, kept apart by where each commit's kind came from: its own label (fix:,
    feat:), or a guess from its words and diff. The two are only merged after the guesses are checked (rebuild)."""
    rows = [x for x in every if x["kind"] != "noise"]
    out = {"commits_read": len(rows), "kinds": dict(Counter(x["kind"] for x in rows)),
           "noise": dict(Counter(x.get("why") or "noise" for x in every if x["kind"] == "noise")),
           "guesses": {}, "labels": dict(Counter(x["label"] for x in rows if x.get("label"))), "sketch": sketch(every),
           "fix": {"label": _fixes([]), "guess": _fixes([])}, "feature": {"label": _feats([]), "guess": _feats([])}}
    for x in rows:                                 # how often the words alone guess what the label says
        if x.get("label") in ("fix", "feature", "refine") and x.get("guess") in ("fix", "feature"):
            g = out["guesses"].setdefault(x["guess"], [0, 0])
            g[0] += x["label"] == x["guess"]
            g[1] += 1
    for src in ("label", "guess"):
        pick = (lambda x: x.get("label") is not None) if src == "label" else (lambda x: x.get("label") is None)
        out["fix"][src] = _fixes([x for x in rows if x["kind"] == "fix" and pick(x)])
        out["feature"][src] = _feats([x for x in rows if x["kind"] == "feature" and pick(x)])
    fix_forms = set(out["fix"]["label"]["forms"]) | set(out["fix"]["guess"]["forms"])
    other = [x for x in rows if x["kind"] != "fix"]
    mv, funcs, _, _, read = _moves_of(other)
    out["other"] = {"n": len(other), "forms": dict(Counter(f for x in other for f in set(x.get("gone") or ()) if f in fix_forms)),
                    "parsed": read, "funcs": funcs, "moves": dict(mv.most_common(KEEP_MOVES))}
    return out


def _fixes(rows):
    sym, lens, forms = defaultdict(Counter), Counter(), Counter()
    for x in rows:
        for l in x["lenses"]:
            lens[l] += 1                        # commits that touched the kind, not lines: a big diff counts once
            for s in x["symptoms"] or ["fix"]:
                sym[s][l] += 1
        for f in set(x.get("gone") or ()):
            if specific(f):
                forms[f] += 1
    mv, funcs, symv, symf, read = _moves_of(rows)
    return {"n": len(rows), "sym_lens": {s: dict(v) for s, v in sym.items()}, "lens": dict(lens),
            "forms": dict(forms.most_common(KEEP_FORMS)), "parsed": read, "funcs": funcs, "moves": dict(mv.most_common(KEEP_MOVES)),
            "sym_funcs": dict(symf), "sym_moves": {s: dict(v.most_common(KEEP_MOVES)) for s, v in symv.items()},
            "commits": _compact(rows)}


def _compact(rows):
    """Each commit read for moves as [symptoms, functions changed, [[move number, functions that made it], ...], subject,
    evidence], with the move names once: what the shuffle test needs (move_links), and the subject and the cleaned body
    (bodies.evidence) so a better labeler can count the same commits again without reading the repository (_relabel).
    No code."""
    names, idx, out = [], {}, []
    seen = Counter()
    for x in rows:
        seen.update(x.get("moves") or {})
    for x in rows:
        if "moves" not in x:
            continue
        ms = []
        for m, c in x["moves"].items():
            if seen[m] < 2 or m in NOT_A_MOVE:  # made by one function in the whole repository: it can vote in no test
                continue
            if m not in idx:
                idx[m] = len(names)
                names.append(m)
            ms.append([idx[m], c])
        out.append([x.get("symptoms") or [], x.get("funcs", 0), ms, (x.get("subject") or "")[:120], x.get("body") or ""])
    return {"moves": names, "rows": out}


def _moves_of(rows):
    """Moves summed over the functions commits changed: (moves, functions changed, the same per symptom, commits read)."""
    mv, funcs, symv, symf, read = Counter(), 0, defaultdict(Counter), Counter(), 0
    for x in rows:
        if "moves" not in x:
            continue
        read += 1
        mv.update(x["moves"])
        funcs += x.get("funcs", 0)
        for s in x.get("symptoms") or ["fix"]:
            symv[s].update(x["moves"])
            symf[s] += x.get("funcs", 0)
    return mv, funcs, symv, symf, read


def _feats(rows):
    return {"n": len(rows), "recipes": dict(Counter(" + ".join(x["roles"]) for x in rows if x.get("roles"))),
            "feature_lens": dict(Counter(l for x in rows for l in x["lenses"]))}


def judge(h: dict, name: str, rep: dict):
    """Whether a repository's counts may go in: 'in', or 'held' with the reasons (a held repository waits for
    `codelens learn --accept NAME`), or 'skipped' when there is too little to read."""
    why = []
    if rep["commits_read"] < MIN_COMMITS:
        return "skipped", [f"{rep['commits_read']} readable commits, fewer than {MIN_COMMITS}: too little to check"]
    for other, r in (h.get("repos") or {}).items():
        if other != name and r.get("status") == "in":
            o = overlap(rep["sketch"], r.get("sketch"))
            if o >= MAX_COPY:
                why.append(f"shares about {o:.0%} of its commits with {other}: a copy would count the same fixes twice")
    return ("held" if why else "in"), why


def trusted(r: dict, pool: dict) -> dict:
    """Whether a repository's guessed kinds count, per kind: when its labels confirm its own guesses often enough, or,
    with too few labels to tell, when every other repository's labels confirm them. Returns {kind: (yes, right, of)}.
    Its own labels decide only when it labels both that kind and others: a history labelled only chore: can never
    confirm a fix guess, and one labelled only fix: always would."""
    out = {}
    labels = r.get("labels") or {}
    for kind in ("fix", "feature"):
        right, of = (r.get("guesses") or {}).get(kind, [0, 0])
        both = labels.get(kind, 0) >= MIN_CHECK and sum(v for k, v in labels.items() if k != kind) >= MIN_CHECK
        if of < MIN_CHECK or not both:
            right, of = pool.get(kind, [0, 0])
        out[kind] = (of >= MIN_CHECK and right / of >= MIN_RIGHT, right, of)
    return out


def rebuild(h: dict):
    """The memory's shared counts, from the repositories that passed, each weighed so no one history outweighs the rest,
    with each repository's guessed kinds counted only when labels confirmed them. Then the held-out test. In place."""
    inn = {k: r for k, r in (h.get("repos") or {}).items() if r.get("status") == "in" and "fix" in r}
    pool = {"fix": [0, 0], "feature": [0, 0]}
    for r in inn.values():
        for kind, (a, b) in (r.get("guesses") or {}).items():
            pool[kind][0] += a
            pool[kind][1] += b
    h["guesses"] = pool
    for part in ("sym_lens", "lens", "recipes", "feature_lens"):
        h[part] = {}
    forms = {}
    for name, r in inn.items():
        use = trusted(r, pool)
        r["uses"] = {k: [bool(v[0]), v[1], v[2]] for k, v in use.items()}
        fx = [r["fix"]["label"]] + ([r["fix"]["guess"]] if use["fix"][0] else [])
        ft = [r["feature"]["label"]] + ([r["feature"]["guess"]] if use["feature"][0] else [])
        nf, nt = sum(x["n"] for x in fx), sum(x["n"] for x in ft)
        r["weight"] = {"fix": round(min(1.0, CAP / nf), 3) if nf else 0, "feature": round(min(1.0, CAP / nt), 3) if nt else 0}
        for x in fx:
            _add(h["sym_lens"], x["sym_lens"], r["weight"]["fix"])
            _add(h["lens"], x["lens"], r["weight"]["fix"])
        for x in ft:
            _add(h["recipes"], x["recipes"], r["weight"]["feature"])
            _add(h["feature_lens"], x["feature_lens"], r["weight"]["feature"])
        mine_ = Counter()
        for x in fx:
            mine_.update(x["forms"])
        for f, n in mine_.items():
            e = forms.setdefault(f, {"fix": 0, "other": 0, "repos": 0, "nfix": 0, "nother": 0})
            e["fix"] += n                       # fixes that took it out, against other commits that did, in the same repositories
            e["other"] += (r.get("other") or {}).get("forms", {}).get(f, 0)
            e["repos"] += 1
            e["nfix"] += nf
            e["nother"] += (r.get("other") or {}).get("n", 0)
    for part in ("sym_lens", "lens", "recipes", "feature_lens"):
        h[part] = _round(h[part])
    h["forms"] = forms
    if BATCH and "move_links" in h:            # a batch of repositories works the links out once, at its end (finish_batch)
        h["move_links"] = {**h["move_links"], "~shuffled": {**h["move_links"].get("~shuffled", {}), "key": "stale"}}
    else:
        h["move_links"] = move_links(inn, h.get("move_links"))
        h["era_links"] = era_links(inn, h.get("era_links"))
        h["cause_links"] = cause_links(inn, h.get("cause_links"))
    keep = {m for s_, row in h["move_links"].items() if s_ != "~shuffled" for m, e in row.items() if e["ok"]}
    h["moves"] = fix_moves(inn, keep)
    h["sym_moves"] = {}
    for r in inn.values():
        for x in _fix_parts(r):
            _add(h["sym_moves"], {s: {m: v for m, v in row.items() if m in keep} for s, row in (x.get("sym_moves") or {}).items()},
                 r["weight"]["fix"])
    h["sym_moves"] = _round(h["sym_moves"])
    h["validation"] = {**held_out(h, inn), "moves": held_out(h, inn, "sym_moves", keep)["symptoms"] if keep else {}}
    return h


def _fix_parts(r):
    """A repository's fix counts as rebuild used them: labelled, and guessed when labels confirmed the guesses."""
    return [r["fix"]["label"]] + ([r["fix"]["guess"]] if (r.get("uses") or {}).get("fix", [False])[0] else [])


MIN_MOVE_REPOS = 2    # repositories where a symptom's fixes made a move more often than other fixes, before the link is used
MIN_LINK_FUNCS = 15   # functions a symptom's fixes changed in one repository, before it can vote on a link
LINK_RATIO = 1.3      # how much more often, to vote for it
NO_LINK = {"fix", "add"}  # a fix with no symptom word, and "add" (features have their own page section)


def _fix_counts(r):
    """A repository's fixes as rebuild used them, summed: (moves, functions changed, moves by symptom, functions by symptom)."""
    mv, fn, sm, sf = Counter(), 0, defaultdict(Counter), Counter()
    for x in _fix_parts(r):
        mv.update(x.get("moves") or {})
        fn += x.get("funcs", 0)
        for s_, row in (x.get("sym_moves") or {}).items():
            sm[s_].update(row)
        sf.update(x.get("sym_funcs") or {})
    return mv, fn, sm, sf


SHUFFLES = 40        # rounds with each unit's symptoms shuffled among its own fixes: how a link's score spreads by luck
CALIBRATE = 10       # runs of the whole test on data whose symptoms are shuffled, to count the links it passes by luck
MIN_K = 8            # functions, in all, that made the move in fixes for the symptom, before the link is tested
FDR = 0.1            # at most this share of the links used may be luck, as counted on data whose symptoms are shuffled
NOT_A_MOVE = {"added function", "removed function"}   # counted per file, not per changed function: no rate to compare


def _relabel(syms, sub):
    """A row's symptoms from its kept subject and evidence under today's labeler; rows read before subjects were kept
    keep theirs."""
    return symptoms_of(sub[0], sub[1] if len(sub) > 1 else "") if sub and sub[0] else syms


def _fix_rows(r):
    """A repository's fix commits read for moves, as rebuild used them: (symptoms, functions changed, {move: functions})."""
    out = []
    for x in _fix_parts(r):
        c = x.get("commits") or {}
        names = c.get("moves") or []
        out += [(_relabel(syms, sub), fn, {names[i]: k for i, k in ms}) for syms, fn, ms, *sub in c.get("rows") or []]
    return out


def _by_symptom(rows):
    sm, sf = defaultdict(Counter), Counter()
    for syms, fn, ms in rows:
        for s_ in syms or ["fix"]:
            sm[s_].update(ms)
            sf[s_] += fn
    return sm, sf


def _units(rows):
    mv, fn = Counter(), 0
    for _, f, ms in rows:
        mv.update(ms)
        fn += f
    return mv, fn, rows


def _z(a, n_s, c, rn):
    """How much more often a symptom's fixes made a move than the other fixes, in one unit: the log odds ratio over its
    standard error (half a count added to each cell)."""
    import math
    b, d = max(0, n_s - a), max(0, rn - c)
    lor = math.log((a + .5) * (d + .5) / ((b + .5) * (c + .5)))
    return lor / math.sqrt(1 / (a + .5) + 1 / (b + .5) + 1 / (c + .5) + 1 / (d + .5))


def _scores(units, labels, allowed, want=None, pooled=False):
    """(symptom, move) -> [sum of z, units that could tell, k, n, other k, other n, units for, units against, spread]
    over the units, each counted once, whatever its size. A unit tells about a link when the symptom's fixes and the
    other fixes changed at least MIN_LINK_FUNCS functions each and the move was made at all. `want`: only these links.
    `pooled`: every unit tells, however few its fixes, and adds how many more of them made the move than its share
    (and that count's spread) instead of a z: the stratified count, for labels too rare for any one unit to say much."""
    out = {}
    by_s = {}
    for s_, m in want or ():
        by_s.setdefault(s_, []).append(m)
    for (mv, fn, rows), l in zip(units, labels):
        sm, sf = _by_symptom([(l[i], f, ms) for i, (_, f, ms) in enumerate(rows)])
        for s_, n_s in sf.items():
            rn = fn - n_s
            gate = 1 if pooled else MIN_LINK_FUNCS
            if s_ in NO_LINK or n_s < gate or rn < gate:
                continue
            row = sm.get(s_) or {}
            for m in (by_s.get(s_, ()) if want is not None else (x for x in mv if x in allowed)):
                a = row.get(m, 0)
                c = max(0, mv.get(m, 0) - a)
                if a + c == 0:
                    continue
                e = out.get((s_, m))
                if e is None:
                    e = out[(s_, m)] = [0.0, 0, 0, 0, 0, 0, 0, 0, 0.0]
                if pooled:                       # its fixes' share of the functions that made the move, and its spread
                    nn, mm = n_s + rn, a + c
                    e[0] += a - n_s * mm / nn
                    e[8] += n_s * rn * mm * (nn - mm) / (nn * nn * (nn - 1))
                else:
                    e[0] += _z(a, n_s, c, rn)
                e[1] += 1
                e[2] += a
                e[3] += n_s
                e[4] += c
                e[5] += rn
                e[6] += a >= 2 and (a + .5) / (n_s + 1) > LINK_RATIO * (c + .5) / (rn + 1)
                e[7] += c >= 3 and (a + .5) / (n_s + 1) * LINK_RATIO < (c + .5) / (rn + 1)
    return out


def _tested(groups, need, pooled=False):
    """The shuffle test for links scored within each group of units (one group of every repository; or, per repository,
    its older and newer half). A link's score is the sum of its units' z over the square root of their number; its
    spread by luck is measured over SHUFFLES rounds with each unit's symptoms shuffled among its own fixes (which keeps
    commits whole, so many functions changed by one commit count as the one commit they are); its p-value is how far
    the real score lies above that spread, in spreads. Links with at least MIN_K functions and `need` units for are
    tested. The whole test also runs CALIBRATE times on data whose symptoms are shuffled, where there is nothing to find;
    the cut is the lowest score at which those runs pass, on average, at most FDR as many links as the real data does.
    `pooled`: scored by the stratified count (see _scores), every unit telling however small.
    Returns ({(group, symptom, move): entry}, used set, links passed by luck per run, links tested)."""
    import math
    import random
    rnd = random.Random(0)
    allowed = []
    for units in groups:
        total = Counter()
        for mv, _, _ in units:
            total.update(mv)
        allowed.append({m for m, v in total.items() if v >= MIN_K and m not in NOT_A_MOVE})

    def shuffled(labels):
        out = []
        for g in labels:
            gg = []
            for unit in g:
                unit = list(unit)
                rnd.shuffle(unit)
                gg.append(unit)
            out.append(gg)
        return out

    def score(e):
        if pooled:
            return e[0] / math.sqrt(e[8]) if e[8] > 0 else 0.0
        return e[0] / math.sqrt(e[1]) if e[1] else 0.0

    def run(labels):
        found, cands = {}, {}
        for gi, (units, ls) in enumerate(zip(groups, labels)):
            sc = _scores(units, ls, allowed[gi], pooled=pooled)
            found[gi] = sc
            cands[gi] = [k for k, e in sc.items() if e[2] >= MIN_K and e[6] >= need and e[6] > e[7] and score(e) > 0]
        luck = {(gi, s_, m): [] for gi, ks in cands.items() for s_, m in ks}
        for _ in range(SHUFFLES):
            for gi, ls in enumerate(shuffled(labels)):
                if not cands[gi]:
                    continue
                sc = _scores(groups[gi], ls, allowed[gi], want=cands[gi], pooled=pooled)
                for s_, m in cands[gi]:
                    luck[(gi, s_, m)].append(score(sc[(s_, m)]) if (s_, m) in sc else 0.0)
        tested = {}
        for key, xs in luck.items():
            mu = sum(xs) / len(xs)
            sd = max(1.0, math.sqrt(sum((x - mu) ** 2 for x in xs) / max(1, len(xs) - 1)))
            tested[key] = (score(found[key[0]][key[1:]]) - mu) / sd
        return found, tested

    real = [[[syms for syms, _, _ in rows] for _, _, rows in units] for units in groups]
    found, tested = run(real)
    decoys = [sorted(run(shuffled(real))[1].values(), reverse=True) for _ in range(CALIBRATE)]
    # the cut: the lowest score at which the links shuffled data passes, on average, are at most FDR of the real ones
    # (a score's spread by luck is only roughly normal, so its p-value is not trusted: luck is counted instead)
    ranked = sorted(tested.values(), reverse=True)
    cut, chance = None, 0.0
    for i, t in enumerate(ranked, 1):
        false = sum(sum(1 for z in d if z >= t) for d in decoys) / max(1, len(decoys))
        if false <= FDR * i:
            cut, chance = t, false
    used = {k for k, z in tested.items() if cut is not None and z >= cut}
    luck = [sum(1 for z in d if cut is not None and z >= cut) for d in decoys]
    out = {}
    for gi, sc in found.items():
        for (s_, m), e in sc.items():
            if e[6] < 2 and (gi, s_, m) not in tested:
                continue
            zc = tested.get((gi, s_, m))
            lift = round(((e[2] + .5) / (e[3] + 1)) / ((e[4] + .5) / (e[5] + 1)), 2)
            out[(gi, s_, m)] = {"up": e[6], "down": e[7], "of": e[1], "k": e[2], "n": e[3], "lift": lift,
                                "z": round(score(e), 2), "zc": None if zc is None else round(zc, 2), "ok": (gi, s_, m) in used}
    return out, used, luck, len(tested)


def _summary(key, used, luck, tested):
    chance = round(sum(luck) / max(1, len(luck)), 2)
    return {"key": key, "rounds": SHUFFLES, "runs": CALIBRATE, "fdr": FDR, "tested": tested, "used": used, "chance": chance,
            "luck": luck, "share": round(chance / used, 2) if used else None,
            "why": "" if used else f"no score kept the links shuffled data passes under {int(FDR * 100)}% of the real ones"}


def _key(inn, *extra):
    import hashlib
    import json
    return hashlib.sha1(json.dumps([sorted([n, r.get("commits_read"), (r.get("weight") or {}).get("fix"), r.get("uses")]
                                           for n, r in inn.items()), [SHUFFLES, CALIBRATE, LINK_RATIO, MIN_LINK_FUNCS, MIN_K, FDR, "decoys", _labels()],
                                    *extra], default=str).encode()).hexdigest()[:12]


FAMILY = 0.1     # of the smaller's calls, made by the two repositories alone: past it, the two are one codebase


def families(inn: dict) -> list:
    """The repositories read, grouped by codebase. A fork and its parent (valkey and redis; neovim, which ports vim's
    patches, and vim) share their code: a link both show is one codebase's, not two, and a ported fix is one fix. Two
    are one codebase when the functions their fixes and other commits call that no other repository calls are FAMILY of
    the smaller one's calls (and ten at least): on 75 repositories those two pairs shared 18% and 11%; the next, two
    date libraries over the same Date API, 7%."""
    calls = {}
    for name, r in inn.items():
        got = set()
        for x in _fix_parts(r) + [r.get("other") or {}]:
            c = x.get("commits") or {}
            got |= {m.split(" call ", 1)[1] for m in [*(c.get("moves") or []), *(x.get("moves") or {})] if " call " in m}
        calls[name] = got
    who = defaultdict(list)
    for name, got in calls.items():
        for f in got:
            who[f].append(name)
    root = {n: n for n in inn}

    def top(n):
        while root[n] != n:
            n = root[n]
        return n
    for (a, b), k in Counter(tuple(sorted(v)) for v in who.values() if len(v) == 2).items():
        if k >= max(10, FAMILY * min(len(calls[a]), len(calls[b]))):
            root[top(b)] = top(a)
    out = defaultdict(list)
    for n in sorted(inn):
        out[top(n)].append(n)
    return list(out.values())


PORT = re.compile(r"^(?:\w+-)?patch:?\s*v?\d[\w.,{}]*:\s*", re.I)    # vim-patch:9.1.0123: / patch 9.1.0123:


def _ported(subject: str) -> str:
    """A fix's subject as a port of it to another codebase reads too: its patch number, branch tag and pull request
    numbers aside."""
    return re.sub(r"\W+", " ", COPY_TAGS.sub("", PORT.sub("", subject or "")).lower()).strip()


def _codebases(inn: dict, label) -> list:
    """Each codebase's fix rows (families) as units: (label(symptoms, [subject, body]), functions, {move: functions}),
    label None leaving a row out. A fix another repository of the codebase holds already (a port, by its subject) is
    counted once."""
    per = []
    for fam in families(inn):
        rows, seen = [], set()
        for name in fam:
            mine = set()
            for x in _fix_parts(inn[name]):
                c = x.get("commits") or {}
                names = c.get("moves") or []
                for syms, fn, ms, *sub in c.get("rows") or []:
                    p = _ported(sub[0]) if sub and sub[0] else ""
                    if len(p) > 25 and p in seen:
                        continue
                    mine.add(p)
                    got = label(syms, sub)
                    if got is not None:
                        rows.append((got, fn, {names[i]: k for i, k in ms}))
            seen |= mine
        per.append(_units(rows))
    return per


def move_links(inn: dict, old=None) -> dict:
    """symptom -> move -> whether fixes for that symptom made the move more often than the other fixes did, counted over
    the functions they changed, in every repository read (_tested: each repository's z counts once; luck measured by
    shuffling symptoms; the cut set where shuffled data passes at most FDR as many links). A link used held in at least
    MIN_MOVE_REPOS repositories and in more than not. '~shuffled' holds the counts. Links that held in fewer than two repositories are not kept. Kept from `old` while the
    repositories are unchanged. A fork and its parent count as one repository (families)."""
    key = _key(inn, "codebases", FAMILY)
    if old and (old.get("~shuffled") or {}).get("key") == key:
        return old
    for r in inn.values():
        if not _fix_rows(r) and _fix_counts(r)[1]:
            return {"~shuffled": {"key": key, "used": 0, "why": "a repository was read by an older version: read it again"}}
    out, used, luck, tested = _tested([_codebases(inn, _relabel)], MIN_MOVE_REPOS)
    sh = _summary(key, len(used), luck, tested)
    links = {}
    for (_, s_, m), e in out.items():
        if e["up"] >= 2:
            links.setdefault(s_, {})[m] = {**e, "ok": e["ok"] and not sh["why"]}
    links["~shuffled"] = sh
    return links


def era_links(inn: dict, old=None) -> dict:
    """repository -> symptom -> move: links that hold within one repository over time. Its fixes, newest first, are cut
    into a newer and an older half; a link is used for that repository when its fixes for the symptom made the move more
    often than its other fixes in both halves, tested as move_links does, every repository's links at once. Only used
    links are kept, for pages on that repository. '~shuffled' holds the counts."""
    key = _key(inn, "eras")
    if old and (old.get("~shuffled") or {}).get("key") == key:
        return old
    names, groups = [], []
    for name, r in inn.items():
        newer, older = [], []
        for x in _fix_parts(r):
            c = x.get("commits") or {}
            mn = c.get("moves") or []
            rows = [(_relabel(syms, sub), fn, {mn[i]: k for i, k in ms}) for syms, fn, ms, *sub in c.get("rows") or []]
            half = len(rows) // 2
            newer += rows[:half]
            older += rows[half:]
        if len(newer) >= 20 and len(older) >= 20:
            names.append(name)
            groups.append([_units(older), _units(newer)])
    if not groups:
        return {"~shuffled": {"key": key, "used": 0, "why": "no repository has 20 fixes read in each half of its history"}}
    out, used, luck, tested = _tested(groups, 2)
    sh = _summary(key, len(used), luck, tested)
    links = {}
    if not sh["why"]:
        for gi, s_, m in used:
            links.setdefault(names[gi], {}).setdefault(s_, {})[m] = out[(gi, s_, m)]
    links["~shuffled"] = {**sh, "repos": len(groups)}
    return links


# why it broke, as a fix's subject or body names it, beside what went wrong: (how a page says it, the words). Judged
# blind on 87 fixes the words picked: race, off-by-one and use after free right every time; CSS overflow, protocol
# "decoding", a caller's "wrong parameter" and an "UNINITIALIZED state" were the misses, and are left out. Then on 72
# fixes from repositories never looked at: 67 right ("undefined behaviour" is no null value, and is left out too).
CAUSES = {
    "race": ("a race", r"\brace[- ]conditions?\b|\bdata races?\b|\bracy\b|\braces? (?:with|between|against)\b|\b(?:a|the|this|shutdown|init|startup) race\b"),
    "off by one": ("an off-by-one", r"\boff[- ]by[- ]one\b|\bfence ?post\b|\bby (?:one|1) (?:too (?:many|few|far)|short)\b|\bincrement by 1\b"),
    "null": ("a null value", r"\bnull ?pointer\b|\bnull (?:deref\w*|reference|check)\b|\bnil (?:pointer|deref\w*|map)\b|\bnpe\b|"
             r"\bcannot read propert\w* of (?:null|undefined)\b|\bundefined is not\b|\bnonetype\b|\bis (?:null|nil|none|undefined)\b(?!-)(?! (?:behaviou?r|for)\b)"),
    "await": ("a missing await", r"\b(?:missing|missed|forgot(?:ten)?|forgetting|without(?: an?)?) (?:an? )?await\b|\bnot awaited\b|\bunawaited\b|\bfloating promises?\b"),
    "overflow": ("an overflow", r"\b(?:integer|int|uint\d*|size|length|counter|buffer|stack) overflows?\b|(?<![-\w])(?<!horizontal )(?<!vertical )"
                 r"(?<!text )(?<!grid )(?<!scroll )(?<!content )overflows?\b(?![- ](?:[xy]\b|hidden|auto|scroll|bleed|visible|clip|menu|ellipsis))|"
                 r"\bwrap(?:s|ped)?[- ]?around\b|\bunderflows?\b"),
    "bounds": ("an index out of bounds", r"\bout[- ]of[- ]bounds?\b|\bindex(?:outofbounds| out of (?:range|bounds))\b|\bover-?reads?\b|\bbuffer over(?:flow|run|read|write)s?\b"),
    "use after free": ("memory used after it was freed", r"\buse[- ]after[- ]free\b|\bdangling (?:pointer|reference)s?\b|\bdouble[- ]free\b"),
    "uninitialized": ("a value used before it was set", r"\buninitiali[sz]ed\b(?! state)|\bnot (?:yet )?initiali[sz]ed\b|\bbefore (?:it is |being )?initiali[sz]ed\b"),
    "encoding": ("text encoding", r"\b(?:utf-?8|utf-?16|unicode|non-ascii|charsets?|surrogates?|byte order mark|mojibake|latin-?1|code ?points?)\b|"
                 r"\b(?:character|text|string|file ?name|path|url|uri|percent|html|entity|param\w*) (?:en|de)cod\w+|\bentities (?:\S+ ){0,2}decoded\b|"
                 r"\bencoding (?:fallback|detection|errors?)\b"),
    "time zone": ("time zones", r"\btime ?zones?\b|\butc\b|\bdst\b|\bdaylight saving\b"),
    "empty": ("empty input", r"\bempty (?:list|array|string|input|body|response|result|set|map|dict|buffer|payload|file|value|object)s?\b|\bzero[- ]length\b"),
    "wrong thing used": ("the wrong variable or call", r"(?<!with )(?<!with a )\b(?:the )?wrong (?:variable|method|function|field|key|index|argument|parameter|"
                         r"object|offset|pointer|buffer|id|column|table|attribute)\b|\bwrongly (?:using|used|calling|called|passing|passed)\b"),
    "case": ("letter case", r"\bcase[- ](?:sensitiv\w*|insensitiv\w*)\b|\b(?:upper|lower)[- ]?case\b"),
}
_CAUSE_RX = {k: re.compile(r) for k, (_, r) in CAUSES.items()}


def causes_of(subject: str, ev: str = "") -> list:
    """Why it broke: the causes a fix's subject or body names (CAUSES), each sentence of the body read as bodies.py reads
    it for symptoms, tests and CI left out. A subject about docs, tests or the build names none."""
    if not subject or NOT_RUNTIME.search(subject.lower()):
        return []
    from .bodies import _TESTY, sentences, skipped
    texts = [subject.lower()] + ([s.lower() for s in sentences(ev) if not _TESTY.search(s.lower())] if ev and not skipped(subject) else [])
    return [k for k, rx in _CAUSE_RX.items() if any(rx.search(x) for x in texts)]


def cause_links(inn: dict, old=None) -> dict:
    """cause -> move: as move_links, with each fix labelled by the causes it names instead of its symptoms, and tested
    on its own (shuffled within each repository, its own count of luck). Causes are named rarely (a repository has a
    few off-by-ones in 3000 commits), so the test is pooled: every repository's few fixes count, where move_links waits
    for 15 functions in one. On 65 repositories it passed 28 links against 2.6 by luck; waiting, 15 against 0.8, and
    none for use after free. Kept from `old` while nothing changed. A fork and its parent count as one (families)."""
    key = _key(inn, "causes", {k: r for k, (_, r) in CAUSES.items()}, "pooled", "codebases", FAMILY)
    if old and (old.get("~shuffled") or {}).get("key") == key:
        return old
    per = _codebases(inn, lambda syms, sub: causes_of(sub[0], sub[1] if len(sub) > 1 else "") if sub and sub[0] else None)
    out, used, luck, tested = _tested([per], MIN_MOVE_REPOS, pooled=True)
    sh = _summary(key, len(used), luck, tested)
    links = {}
    for (_, c_, m), e in out.items():
        if e["up"] >= 2:
            links.setdefault(c_, {})[m] = {**e, "ok": e["ok"] and not sh["why"]}
    links["~shuffled"] = sh
    return links


def fix_moves(inn: dict, keep=()) -> dict:
    """For each move, how often fixes made it against how often other commits did, per changed function, and in how
    many repositories fixes made it more often. Kept: moves in a used link, and those fixes made in two repositories.
    Information only: by itself, being a fix is no shape (fixes and features add guards and null checks alike)."""
    out, tf, to = {}, 0, 0
    for r in inn.values():
        mv, pf, _, _ = _fix_counts(r)
        po = (r.get("other") or {}).get("funcs", 0)
        if pf < MIN_LINK_FUNCS or po < MIN_LINK_FUNCS:     # too few read on one side to compare
            continue
        tf, to = tf + pf, to + po
        cf = mv
        co = (r.get("other") or {}).get("moves") or {}
        for m in set(cf) | set(co):
            a, b = cf.get(m, 0), co.get(m, 0)
            e = out.setdefault(m, {"fix": 0, "other": 0, "repos": 0, "won": 0, "lost": 0})
            e["fix"] += a
            e["other"] += b
            e["repos"] += a > 0
            if a + b >= 3:                         # enough in this repository to say which side makes it more
                e["won" if (a + .5) / (pf + 1) > (b + .5) / (po + 1) else "lost"] += 1
    keep = set(keep)
    for m in [m for m, e in out.items() if m not in keep and (e["fix"] < 2 or e["repos"] < 2)]:
        del out[m]
    for e in out.values():
        e["lift"] = round(((e["fix"] + 1) / (tf + 2)) / ((e["other"] + 1) / (to + 2)), 2) if tf and to else 1.0
        e["ok"] = bool(e["won"] >= MIN_MOVE_REPOS and e["won"] > e["lost"] and e["lift"] > 1)
    return out


def _round(d):
    return {k: _round(v) if isinstance(v, dict) else round(v, 2) for k, v in d.items() if isinstance(v, dict) or v > 0.004}


def _used(r, part):
    """A repository's counts of one part, as rebuild used them (labelled, and guessed when trusted), unweighted."""
    out = {}
    kind = "fix" if part in ("sym_lens", "sym_moves") else "feature"
    srcs = ["label"] + (["guess"] if (r.get("uses") or {}).get(kind, [False])[0] else [])
    for s in srcs:
        _add(out, r[kind][s].get(part) or {})
    return out


def held_out(h: dict, inn: dict, part="sym_lens", keep=None) -> dict:
    """Test the levers learned per symptom on repositories they were not learned from: for each repository, take its
    counts out of the memory, then ask whether knowing the symptom predicts the kinds of line its fixes changed better
    than not knowing it (bits gained per lever touched, smoothed). A symptom whose gain does not hold up across
    repositories is not used to order a question page's levers (prior returns 1 for it)."""
    import math
    pool = h.get(part) or {}

    def used(r):
        u = _used(r, part)
        return {s: {l: v for l, v in row.items() if keep is None or l in keep} for s, row in u.items()}
    levers = sorted({l for row in pool.values() for l in row} | {l for r in inn.values() for row in used(r).values() for l in row})
    k = max(1, len(levers))
    out, fits = {}, {}
    for name, r in inn.items():
        mine_ = used(r)
        if not any(mine_.values()):
            continue
        w = (r.get("weight") or {}).get("fix", 0)
        rest = {s: {l: v - w * mine_.get(s, {}).get(l, 0) for l, v in row.items()} for s, row in pool.items()}
        every = Counter()
        for row in rest.values():
            every.update({l: max(0.0, v) for l, v in row.items()})
        all_ = sum(every.values())
        gain_r = n_r = 0
        for s, row in mine_.items():
            cond = {l: max(0.0, v) for l, v in (rest.get(s) or {}).items()}
            tot = sum(cond.values())
            n = sum(row.values())
            if not n:
                continue
            pa = {l: (every.get(l, 0) + 1) / (all_ + k) for l in row}        # every fix, add-one smoothed
            # the symptom's own, shrunk toward every fix: add-one alone would favour the smaller count for levers neither saw
            g = sum(c * math.log2(((cond.get(l, 0) + ALPHA * pa[l]) / (tot + ALPHA)) / pa[l]) for l, c in row.items())
            top_c = [l for l, _ in sorted(cond.items(), key=lambda kv: -kv[1])[:3]]
            top_a = [l for l, _ in sorted(every.items(), key=lambda kv: -kv[1])[:3]]
            e = out.setdefault(s, {"gain": 0.0, "n": 0, "won": 0, "lost": 0, "top3": 0, "base3": 0})
            e["gain"] += g
            e["n"] += n
            e["top3"] += sum(c for l, c in row.items() if l in top_c)
            e["base3"] += sum(c for l, c in row.items() if l in top_a)
            if n >= 5:
                e["won" if g > 0 else "lost"] += 1
            gain_r += g
            n_r += n
        if n_r:
            fits[name] = round(gain_r / n_r, 3)
            if part == "sym_lens":
                r["fit"] = fits[name]
    for s, e in out.items():
        e["ok"] = bool(e["n"] >= MIN_HELD and e["gain"] > 0 and e["won"] >= 2 and e["won"] > e["lost"])
        e["gain"] = round(e["gain"] / e["n"], 3) if e["n"] else 0
        e["top3"] = round(e["top3"] / e["n"], 2) if e["n"] else 0
        e["base3"] = round(e["base3"] / e["n"], 2) if e["n"] else 0
    return {"symptoms": out, "repos": len(fits)}


READER = 3      # bumped when the reading changes, so `learn --stale` reads again: 2, a backported fix counts once; 3, ported too


def reader():
    """What a repository was read with: this reading and these moves. One read with others is read again."""
    from .moves import version
    return f"{READER}.{version()}"


def learn_dir(root, name, n=3000, relative=True, extra=None, dry=False):
    """Read one repository's history, check it, and keep its counts in the memory file under `name` (replacing an earlier
    read of it, so reading again never counts twice). It goes into the shared counts only if it passes judge; then the
    memory is rebuilt and tested (rebuild). `dry`: check and report, write nothing. Returns a summary, or None when git
    could not read it."""
    from .explainback import LOCK, load, save
    every = mine_git(root, n, relative=relative, branches=True)
    if every is None:
        from .gitread import Folder, Repo, _git_dir
        git = _git_dir(Path(root))
        if not git:
            return None
        every = [{**x, "kind": "fix", "label": None, "guess": "fix", "roles": sorted({role(f) for f in x["files"]}),
                  "targets": [], "gone": []} for x in mine(Repo(Folder(Path(root), git)), min(n, 600))]
    try:
        attach_moves(root, every, relative)
    except Exception:                             # a parser fault costs this repository its moves, never its other counts
        pass
    rep = summarize(every)
    with LOCK:
        d = load()
        h = d.setdefault("history", {})
        repos = h.setdefault("repos", {})
        old = repos.get(name) or {}
        if old.get("status") == "dropped":
            return {"repo": name, "status": "dropped", "why": ["dropped earlier: `codelens learn --accept` brings it back"],
                    "kinds": old.get("kinds") or {}}
        status, why = judge(h, name, rep)
        if old.get("accepted") and status == "held":
            status, why = "in", [f"accepted by you ({'; '.join(why)})"]
        repos[name] = {**{k: v for k, v in old.items() if k in ("accepted", "pushed")}, "status": status, "why": why,
                       "read": reader(), **(extra or {}), **(rep if status != "skipped" else {k: rep[k] for k in ("commits_read", "kinds", "noise")})}
        rebuild(h)
        r = repos[name]
        out = {"repo": name, "status": status, "why": why, "kinds": rep["kinds"], "noise": rep["noise"],
               "guesses": rep["guesses"], "uses": r.get("uses"), "weight": r.get("weight"), "fit": r.get("fit")}
        if not dry:
            save(d)
    return out


def review(d: dict) -> dict:
    """What the memory holds and why: each repository's status and reasons, how often labels confirmed the guesses, and
    the held-out test per symptom."""
    h = d.get("history") or {}
    return {"repos": {k: {x: r.get(x) for x in ("status", "why", "kinds", "noise", "uses", "weight", "fit", "commits_read")}
                      for k, r in sorted((h.get("repos") or {}).items())},
            "guesses": h.get("guesses") or {}, "validation": h.get("validation") or {},
            "links": sorted(({"for": s_, "move": m, **e} for s_, row in (h.get("move_links") or {}).items() if s_ != "~shuffled"
                             for m, e in row.items()), key=lambda x: (not x["ok"], -(x.get("zc") or -99), -x["up"]))[:40],
            "shuffled": (h.get("move_links") or {}).get("~shuffled") or {},
            "causes": {"shuffled": (h.get("cause_links") or {}).get("~shuffled") or {},
                       "links": sorted(({"for": c_, "move": m, **e} for c_, row in (h.get("cause_links") or {}).items() if c_ != "~shuffled"
                                        for m, e in row.items() if e.get("ok")), key=lambda x: (-x["up"], x["for"], x["move"]))},
            "eras": {"shuffled": (h.get("era_links") or {}).get("~shuffled") or {},
                     "links": {repo: sorted(f"{s_} -> {m}" for s_, row in lk.items() for m in row)
                               for repo, lk in sorted((h.get("era_links") or {}).items()) if repo != "~shuffled"}},
            "moves": {m: e for m, e in (h.get("moves") or {}).items() if not m.startswith(("added call", "removed call", "added option",
                                                                                            "removed option"))}}


def decide(names, status):
    """Accept held repositories into the memory ('in'), or drop repositories out of it ('dropped': counts removed and
    never read again until accepted). Returns {name: what happened}."""
    from .explainback import LOCK, load, save
    out = {}
    with LOCK:
        d = load()
        h = d.setdefault("history", {})
        repos = h.setdefault("repos", {})
        for nm in names:
            nm = nm.lower()
            r = repos.get(nm)
            if r is None:
                out[nm] = "not in the memory"
            elif status == "in" and "fix" not in r:
                out[nm] = "nothing kept to accept: read it again (it was skipped, dropped or read by an older version)"
            elif status == "in":
                r.update(status="in", accepted=True, why=["accepted by you"])
                out[nm] = "accepted"
            else:
                repos[nm] = {"status": "dropped", "why": ["dropped by you"], "pushed": r.get("pushed"), "kinds": r.get("kinds")}
                out[nm] = "dropped"
        rebuild(h)
        save(d)
    return out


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


def partial(root) -> bool:
    """A partial clone keeps no file contents: reading its old diffs would fetch every past version one at a time."""
    git = shutil.which("git")
    try:
        r = subprocess.run([git, "-C", str(root), "config", "--get-regexp", r"remote\..*\.promisor|extensions\.partialclone"],
                           capture_output=True, timeout=30) if git else None
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(r and r.returncode == 0 and r.stdout.strip())


BATCH = False    # while true, rebuild keeps the old move links: their shuffle test runs once, when a batch is done


def finish_batch():
    """Work the move links out for the memory as it now stands (after a batch of repositories was read with BATCH on)."""
    global BATCH
    from .explainback import LOCK, load, save
    BATCH = False
    with LOCK:
        d = load()
        h = d.get("history") or {}
        if h.get("repos"):
            rebuild(h)
            save(d)


def learn(folders, n=3000, dry=False, say=None):
    """Read the history of each folder, check it, and keep what passes. Returns a summary per repository; `say` hears
    each as it is done."""
    out = []
    for folder in folders:
        root = Path(folder).expanduser().resolve()
        if partial(root):
            got = {"repo": slug_of(root), "status": "skipped", "why": ["a partial clone: its old diffs would be downloaded one "
                                                                      "file at a time; read it with --repo OWNER/NAME instead"]}
        else:
            got = learn_dir(root, slug_of(root), n, dry=dry) or {"repo": str(root), "status": "error", "why": ["not a git repository"]}
        out.append(got)
        if say:
            say(got)
    return out


GONE = re.compile(r"Could not resolve to a Repository|not found|404", re.I)   # the repository is not there: trying again won't help


def _retry(cmd, timeout, tries=3, wait=20, before=None):
    """A command over the network, tried again after a longer pause each time it fails: a dropped connection must not
    leave a repository out of a run. Not when the answer says the repository is not there. `before` runs before each
    try (to clear what a failed clone left). `cmd` may be a function of the try's number."""
    for k in range(tries):
        if before:
            before()
        r = subprocess.run(cmd(k) if callable(cmd) else cmd, capture_output=True, timeout=timeout)
        if r.returncode == 0 or k == tries - 1 or GONE.search(r.stderr.decode("utf-8", "replace")):
            return r
        time.sleep(wait * (k + 1))
    return r


STEP = 1000      # commits fetched at a time: a dropped connection costs one step and its tries, not the whole clone


def _clone(gh, name, dest, n, wait):
    """A shallow bare clone of the last n commits of every branch, fetched STEP commits at a time: the first STEP with
    the clone, then fetched again a step deeper until n or the whole history is in. Each step is tried again on its own,
    over HTTP/1.1 after the first try (a large repository needed it when HTTP/2 streams kept being cancelled)."""
    first = min(n, STEP)
    r = _retry(lambda k: [gh, "repo", "clone", name, str(dest), "--", "--bare", "--quiet", "--no-tags", f"--depth={first}",
                          "--no-single-branch"] + (["-c", "http.version=HTTP/1.1"] if k else []),
               1800, wait=wait, before=lambda: remove(dest))     # every branch, as a local read sees
    git, got = shutil.which("git") or "git", first
    while r.returncode == 0 and got < n:
        shallow = subprocess.run([git, "-C", str(dest), "rev-parse", "--is-shallow-repository"], capture_output=True, timeout=60)
        if shallow.stdout.strip() != b"true":
            break                                                  # the whole history is in
        got = min(n, got + STEP)              # --depth from every tip, as one clone of n counts it (--deepen counts from the edge)
        r = _retry(lambda k: [git, "-C", str(dest)] + (["-c", "http.version=HTTP/1.1"] if k else []) +
                   ["fetch", "--quiet", "--no-tags", "--update-head-ok", f"--depth={got}", "origin", "+refs/heads/*:refs/heads/*"],
                   1800, wait=wait)
    return r


def learn_repos(names, n=3000, again=False, say=print, dry=False, wait=20, _last=False):
    """Only the repositories named (owner/name), one at a time: a shallow bare clone of the last n commits of every branch
    into a temporary folder, read and checked, then deleted. Only the counts of what passes stay, in the memory file. A
    repository read before and not pushed to since is skipped (unless `again`, or it was read with other moves). Never a
    whole organization: name each."""
    import json
    import tempfile
    from .explainback import load
    gh = shutil.which("gh")
    if not gh:
        raise RuntimeError("Reading a GitHub repository needs the GitHub CLI: install it (https://cli.github.com) and run `gh auth login`.")
    seen, mv = (load().get("history") or {}).get("repos") or {}, reader()
    seen = {k: {x: r[x] for x in ("status", "pushed", "read") if x in r} for k, r in seen.items()}   # not the whole memory all run
    done, failed = [], []
    for i, want in enumerate(names, 1):
        tag = f"[{i}/{len(names)}] {want}"
        v = _retry([gh, "repo", "view", want, "--json", "nameWithOwner,pushedAt"], 120, wait=wait)
        if v.returncode != 0:
            err = v.stderr.decode("utf-8", "replace").strip()
            say(f"{tag}: {'not found' if GONE.search(err) else 'could not reach it'} ({err[:120]})")
            failed += [] if GONE.search(err) else [want]
            continue
        info = json.loads(v.stdout)
        name, pushed = info["nameWithOwner"].lower(), info.get("pushedAt") or ""
        was = seen.get(name) or {}
        if was.get("status") == "dropped":
            say(f"{tag}: dropped earlier, not read")
            continue
        if not again and was.get("pushed") == pushed and "status" in was and (was.get("read") == mv or was["status"] == "skipped"):
            say(f"{tag}: read before, nothing pushed since")             # read another way: read again
            continue
        tmp = Path(tempfile.mkdtemp(prefix="codelens-learn-"))
        try:
            dest = tmp / "repo.git"
            r = _clone(gh, name, dest, n, wait)
            if r.returncode != 0:
                say(f"{tag}: could not clone ({r.stderr.decode('utf-8', 'replace').strip()[:120]})")
                failed.append(want)
                continue
            got = learn_dir(dest, name, n, relative=False, extra={"pushed": pushed}, dry=dry)
            if got:
                done.append(got)
                say(f"{tag}: {line(got)}")
            else:
                say(f"{tag}: git could not read its history in time, left out")
        except subprocess.TimeoutExpired:
            say(f"{tag}: took too long, left out")
        finally:
            remove(tmp)
    if failed and not _last:                     # a connection that dropped for minutes: each tried once more, at the end
        say(f"Trying again, once: {' '.join(failed)}")
        time.sleep(wait * 3)
        return done + learn_repos(failed, n, again, say, dry, wait, _last=True)
    if failed:
        say(f"Not read, the connection failed {len(failed)} time(s) over: {' '.join(failed)}. What the memory held for them "
            "before is kept; run again with just these to read them.")
    return done


def line(got: dict) -> str:
    """One repository's result in a line: what happened to it and why."""
    k = got.get("kinds") or {}
    bits = [got.get("status", "?"), f"fix {k.get('fix', 0)}, feature {k.get('feature', 0)}, refine {k.get('refine', 0)}"]
    if got.get("noise"):
        bits.append("left out " + ", ".join(f"{v} {w}" for w, v in got["noise"].items()))
    u = got.get("uses") or {}
    if u.get("fix") and not u["fix"][0]:
        bits.append(f"guessed fixes not counted (labels confirmed {u['fix'][1]} of {u['fix'][2]})")
    if (got.get("weight") or {}).get("fix", 1) < 1:
        bits.append(f"weighed {got['weight']['fix']:.2f} (a long history)")
    return "; ".join(bits + list(got.get("why") or []))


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
    repository accepted (the lift: 1 is no more than usual). A share alone would put the commonest kind first for every
    symptom; the lift puts first what is particular to it: time limits for hangs, model options for cost. Only symptoms
    whose levers held up on repositories they were not learned from count (held_out); 1 for the rest, and with too
    little evidence."""
    h = d.get("history") or {}
    sl = h.get("sym_lens") or {}
    ok = {s for s, e in ((h.get("validation") or {}).get("symptoms") or {}).items() if e.get("ok")}
    syms = [s for s in symptoms or ["fix"] if s in ok]
    if not syms:
        return 1.0
    every = Counter()
    for row in sl.values():
        every.update({k: max(0, v) for k, v in row.items()})
    tot = hit = 0
    for s in syms:
        row = sl.get(s) or {}
        tot += sum(max(0, v) for v in row.values())
        hit += max(0, row.get(lens, 0))
    if tot < 10 or not every:
        return 1.0
    k, all_ = len(every), sum(every.values())
    pa = (every[lens] + 1) / (all_ + k)
    return ((hit + ALPHA * pa) / (tot + ALPHA)) / pa          # shrunk as held_out tests it


def specific(form: str) -> bool:
    """A form says something only with words left in it: a lever's own name (timeout, catch, except) or two kept words
    (catch ... null). `x('')` or `await x(x=0)` would match half of any codebase."""
    from .explainback import KEEP_NAMES, KEYWORDS
    words = re.findall(r"[A-Za-z_]\w*", form.split("|", 1)[-1])
    kept = [w for w in words if w != "x"]
    return any(w in KEEP_NAMES for w in kept) or len(set(w for w in kept if w in KEYWORDS)) >= 2


def moves_for(d: dict, symptoms, k=6, repo=None, causes=()) -> list:
    """The moves past fixes for these symptoms, and for these causes (cause_links, said as CAUSES says them), made more
    often than other fixes, in at least two repositories and in more than not (move_links), strongest first; then, for
    `repo`, the ones its own fixes made in both halves of its history (era_links, scope 'repo'). Each: move, symptom or
    cause, repositories for and against, functions that made it and that changed, how many times as often as other
    fixes."""
    h = d.get("history") or {}
    links, own = h.get("move_links") or {}, (h.get("era_links") or {}).get(repo or "") or {}
    out, seen = [], set()
    rows = [(s_, m, e) for s_ in symptoms or [] for m, e in (links.get(s_) or {}).items() if e.get("ok")]
    rows += [(CAUSES[c][0], m, e) for c in causes or [] if c in CAUSES
             for m, e in ((h.get("cause_links") or {}).get(c) or {}).items() if e.get("ok")]
    # broadest first (a lesson from two repositories of one library says little about another stack), then strongest
    for s_, m, e in sorted(rows, key=lambda x: (-x[2]["up"], -(x[2].get("zc") or 0), -x[2]["lift"])):
        if m in seen:
            continue
        seen.add(m)
        out.append({"move": m, "for": s_, "scope": "all", "repos": e["up"], "against": e["down"],
                    "of": max(e.get("of") or 0, e["up"] + e["down"]), "made": e["k"], "funcs": e["n"], "lift": e["lift"]})
    out = out[:k]
    mine = [(s_, m, e) for s_ in symptoms or [] for m, e in (own.get(s_) or {}).items() if e.get("ok")]
    for s_, m, e in sorted(mine, key=lambda x: -x[2]["lift"])[:k]:
        if m not in seen:
            seen.add(m)
            out.append({"move": m, "for": s_, "scope": "repo", "repos": 2, "of": 2, "made": e["k"], "funcs": e["n"], "lift": e["lift"]})
    return out


def removed_by(d: dict, lens: str, text: str) -> int:
    """How many fixes, across the repositories accepted, took out a line of this form: a line written the way fixes keep
    removing is a suspect wherever it appears. Counted only when fixes in at least two repositories took it out, and
    fixes took it out more often than other commits did for their number (else it is churn, not a lesson)."""
    from .explainback import shape
    f = f"{lens}|{shape(text)}"
    e = ((d.get("history") or {}).get("forms") or {}).get(f)
    if not isinstance(e, dict) or not specific(f) or e.get("repos", 0) < 2 or e.get("fix", 0) < 2:
        return 0
    nf, no = e.get("nfix", 0), e.get("nother", 0)
    if nf and no and e["fix"] / nf <= e.get("other", 0) / no:
        return 0
    return e["fix"]
