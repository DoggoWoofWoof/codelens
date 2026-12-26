"""Bodies: what a fix commit's message body says went wrong, read without a model.

A subject is short ("Fix header parsing"); the body often says what the user saw ("returned the wrong value when the
header had a trailing space"). The body is cleaned first: trailers, templates, checklists, logs, stack traces, code and
links go, and for a Motivation/Modifications/Result body only Motivation and Result are read. Then the subject's cues are
run sentence by sentence, with stricter wording for the words bodies use loosely, and a sentence about tests, CI, docs,
what a message says or an error the fix adds on purpose gives nothing.

A body adds a symptom only by the cues trusted for it (TRUSTED_CUES), and only where the subject names none. The first
measurement trusted whole symptoms and failed: judged blind on commits never looked at while the rules were written, one
judge found wrong 77% right, hangs 59%, fails 47%, slow 19%, and with wrong from bodies fewer move links passed (57
across repositories against 65). The misses name a cause, not what the user saw ("called the wrong method", "a race"),
or are side remarks ("also faster", "performance"). Judged again cue by cue, writing down blind what each row named:
crash, memory errors, an exception, a 500, hang, forever, infinite, deadlock, stuck, unresponsive, twice, lost and stale
were right 65 of 70 times, and 53 of 57 on rows not seen before; "wrong" 10 of 13 (it is often the cause), race, error,
leak, mismatch and every slow word half the time or less. With those cues trusted, 303 more fixes carry a symptom (hangs
146 to 199, fails 674 to 818, wrong 217 to 338) and the shuffle test passes as many links at the same rate of luck (57
across repositories and 47 within one, against 59 and 42; shuffled copies 5.7 and 4.7, against 5.8 and 4.1).
"""
import hashlib
import json
import re

from .history import _CUE_NOT, ADDS_ERROR, MEASURES, NOT_PROGRAM, NOT_RUNTIME, QUIET, SUBJECT_CUES, TELLS, TELLS_ERROR, TEST_NAME

TRUSTED = ()             # the symptoms bodies may add whatever the cue: none, see the numbers above
# the cues bodies may add a symptom by: the words for a crash, a hang or a wrong result that a body uses the way a
# subject does. Not slow ("also faster", "performance" are side remarks), not leaks, race, error or mismatch.
TRUSTED_CUES = frozenset({"crash", "memory", "exception", "http", "hang", "forever", "infinite", "deadlock", "stuck",
                          "unresponsive", "twice", "lost", "stale"})
WINDOW = 2000            # characters of cleaned body read and kept: no symptom found in the measurement needed more

# ---- cleaning: what is not prose goes ----
TRAILER = re.compile(
    r"^\s*(?:signed-off-by|co-authored-by|reviewed-by|reviewed-on|reviewed-at|reviewers?|change-id|pr-url|pull request resolved|pull-request|"
    r"acked-by|tested-by|reported-by|suggested-by|helped-by|cc|git-svn-id|gitorigin-revid|differential revision|"
    r"\(?cherry[- ]picked from|cherry-picked-from|original-pr|backport(?:ed)?(?: of| from)?|bug|issue|issues|fixes|fix|fixed|closes|close|closed|"
    r"resolves|resolve|resolved|refs?|references?|related|see|see also|ticket|jira|bugzilla|rdar|test plan|testing|tested|tests|"
    r"approved-by|merged-by|assisted-by|generated-by|made-with)\b\s*(?:[:#(]|$|\s+\S*#?\d)", re.I)
TRAILER_FIXES = re.compile(r"^\s*(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?|refs?|see|part of|related to|follow[- ]up (?:to|of|for)|towards)\s*:?\s*(?:[\w./-]*#\d+|https?://\S+|gh-\d+|bpo-\d+|\(?#\d+\)?)\s*[.,;]?\s*$", re.I)
SKIP_SECTION = re.compile(r"^\s*(?:#{1,6}\s*|\*\*|__)?\s*(?:check\s*list|pr checklist|checklist|test(?:ing)?(?: plan| instructions| steps| coverage| results)?|how (?:was this|to) tested?|screenshots?|"
                          r"type of change|related (?:issues?|prs?|pull requests?)|issue(?:s)? (?:addressed|fixed|resolved)|release notes?|changelog|documentation|"
                          r"breaking changes?|migration|notes? for (?:review|reviewers?)|review(?:er)? notes?|links?|references?|additional (?:context|info\w*)|"
                          r"before(?: / after| and after)?|after|demo|what(?:'s| is) next|todo|to do|dependencies|checks?|confirmation|self[- ]review|"
                          r"preview|backport(?:s|ing)?|follow[- ]ups?|performance impact)\b\s*(?:\*\*|__)?\s*:?\s*(?:\*\*|__)?\s*$", re.I)
NETTY_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?(motivation|modifications?|result|rationale|summary|description|problem|background|context|why|what|changes?|solution|fix|"
                        r"details?|overview|the problem|current behou?r|expected behou?r|steps to reproduce|reproduction|issue|analysis|root cause|cause|"
                        r"proposal|approach|implementation|explanation|reason)\b\s*(?:\*\*|__)?\s*:?\s*(?:\*\*|__)?\s*(.*)$", re.I)
PROBLEM_HEADS = {"motivation", "problem", "background", "context", "why", "the problem", "current behaviour", "current behavior", "issue",
                 "analysis", "root cause", "cause", "reason", "rationale", "what", "description", "summary", "explanation", "overview", "details"}
TRACE = re.compile(r"^\s*(?:traceback \(most recent call last\)|file \"[^\"]+\", line \d+|at [\w.$<>/\\\[\] -]+\(.*\)|at [\w.$<>/\\-]+:\d+(?::\d+)?|caused by:|"
                   r"goroutine \d+|panic: |thread '[^']*' panicked|stack backtrace|\d+: .*::|\s*\d+\s+at |\.\.\. \d+ more|"
                   r"\w+(?:\.\w+)*(?:error|exception)\b:.*$|error\[e\d+\]|"
                   r"\[?\d{4}-\d\d-\d\d[ t]\d\d:\d\d|\d\d:\d\d:\d\d[.,]\d+|warning:|error:|note:|=+ (?:fail|error|test|short)|fail(?:ed)?\s*[:.]\s*\w+/|--- (?:fail|pass)|"
                   r"(?:ok|fail)\s+\S+/\S+\s+[\d.]+s|assertionerror|\$ |>>> |\.\.\. |in \[\d+\]:|\d+ passed|\d+ failed|\^+\s*$)", re.I)
URL = re.compile(r"https?://\S+|\b(?:www\.)\S+|<https?[^>]*>")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
FENCE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[^\n]*$|\Z)")
INLINE_CODE = re.compile(r"`[^`\n]{0,200}`")
CHECKBOX = re.compile(r"^\s*[-*]\s*\[[ xX]\]")
BOILER = re.compile(r"^\s*(?:thanks|thank you|cheers|hope this helps|closes?\b|this pr|pr description|please (?:review|see|merge)|what does this pr do|"
                    r"\*?\*?(?:note|nb|n\.b\.|cc)\b\*?\*?\s*:?\s*@|@\w+|/cc\b|\[skip ci\]|\[ci skip\]|\*\*\*\s*$|-{3,}\s*$|_{3,}\s*$|={3,}\s*$|\[.*\]:\s*https?://)", re.I)
SQUASH_NOISE = re.compile(r"^\s*[*-]\s*(?:(?:fix|feat|chore|refactor|test|tests|docs?|perf|ci|style|build|bug|enh|api|cln|typ|dep|regr|ref|tst|perf|wip)(?:\([^)]*\))?!?:|wip|fixup|fix(?:ed)? (?:lint|typo|test|tests|ci|docs?|merge conflicts?|build)|address(?:ed)? (?:review|comments?|feedback)|update(?:d)? (?:tests?|docs?|changelog|snapshots?)|"
                          r"merge (?:branch|remote|pull)|lint|typo|rebase|format(?:ting)?|pre-commit.*|\[pre-commit.*|apply suggestions?.*|review (?:comments?|feedback|fixes))\b.*$", re.I)


def clean_body(body: str) -> str:
    """The prose of a commit body. Paragraphs are separated by blank lines; empty string when nothing is left."""
    if not body:
        return ""
    t = body.replace("\r\n", "\n").replace("\r", "\n")
    t = HTML_COMMENT.sub("", t)
    t = FENCE.sub("", t)
    lines = t.split("\n")
    keep = []
    skipping = False
    for ln in lines:
        s = ln.strip()
        if not s:
            keep.append("")
            continue
        # indented lines (4 spaces / tab) are code, logs, diffs, quoted output
        if ln.startswith(("    ", "\t")) and not re.match(r"^\s+(?:[-*+]|\d+[.)])\s", ln):
            continue
        if s.startswith((">", "|", "+++", "---", "@@", "diff --git", "index ")) and not s.startswith("---"):
            continue
        if s.startswith("---") and len(s) < 6:
            continue
        if TRAILER.match(ln) or TRAILER_FIXES.match(ln) or CHECKBOX.match(ln):
            continue
        # a section the template made (Checklist, Test plan, Screenshots...) runs to the next heading
        if SKIP_SECTION.match(s):
            skipping = True
            continue
        if re.match(r"^\s*#{1,6}\s+\S", s) or NETTY_HEAD.match(s) and len(s) < 40 and s.rstrip("*_: ").lower() in {h for h in PROBLEM_HEADS | {"modifications", "modification", "result", "solution", "fix", "changes", "change", "proposal", "approach", "implementation", "what", "steps to reproduce", "reproduction", "expected behaviour", "expected behavior"}}:
            skipping = False
            head = re.sub(r"^\s*#{1,6}\s*", "", s).rstrip("*_: ").lower()
            keep.append("\x00" + head)            # section marker, removed at the end
            continue
        if skipping:
            continue
        if TRACE.match(ln) or BOILER.match(ln) or SQUASH_NOISE.match(ln):
            continue
        keep.append(ln)
    t = "\n".join(keep)
    t = URL.sub("", t)
    t = INLINE_CODE.sub(lambda m: m.group(0).strip("`"), t)
    t = re.sub(r"\(\s*\)|\[\s*\]", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def sections(clean: str) -> dict:
    """Split a cleaned body at the section markers: {head -> text}; text before any marker is under ''."""
    out, cur, buf = {}, "", []
    for ln in clean.split("\n"):
        if ln.startswith("\x00"):
            out[cur] = "\n".join(buf).strip() if cur not in out else out[cur] + "\n" + "\n".join(buf).strip()
            cur, buf = ln[1:], []
        else:
            buf.append(ln)
    out[cur] = "\n".join(buf).strip() if cur not in out else out[cur] + "\n" + "\n".join(buf).strip()
    return {k: v for k, v in out.items() if v}


def plain(clean: str) -> str:
    """The cleaned body without section markers."""
    return "\n".join(l for l in clean.split("\n") if not l.startswith("\x00")).strip()


# ---- cues ----
# a subject that says the commit is about something other than the program running: no label from the body either
SUBJECT_SKIP = re.compile(r"^\s*(?:\[[^\]]*\]\s*)*(?:docs?|test|tests|ci|build|chore|style|refactor|typo|lint|deps|release|revert)(?:\([^)]*\))?!?:", re.I)
# a subject about the tooling around the program (CI, build files, release scripts, deploys)
TOOLING_SUBJECT = re.compile(r"\b(?:ci|builds?|maven|gradle|pom|bom|release|deploy\w*|snapshots?|staging|workflows?|github|actions?|docker\w*|dependabot|enforcer|checkstyle|lint\w*|ndk|cargo|artifacts?|licen[sc]e|flaky|fuzz\w*|benchmarks?)\b", re.I)
# a commit that fixes what a review of the author's own pull request found: its body lists findings about unmerged code
REVIEW_SUBJECT = re.compile(r"\b(?:address(?:es|ed|ing)?|self-?review\w*|review(?:s|ed)?(?: findings| fixes| feedback| comments| notes)?|audit(?:s|ed)?(?: fixes| follow-?ups?| findings)?|re-?check|findings?|follow-?ups?|test notes)\b", re.I)

_ART = r"(?:an? |the |this |that |some |spurious |confusing |unexpected |misleading |weird |obscure |cryptic |bogus |random |intermittent |silent |hard |fatal |runtime |uncaught |unhandled )*"
BODY_CUES = dict(SUBJECT_CUES)
BODY_CUES.pop("perf:", None)                      # a squash list's "perf: ..." line is a sub-commit subject
BODY_CUES.update({
    # slow: the bare word is also "slow path", "slow start", "slow tests"
    "slow": ("slow", r"\b(?:is|are|was|were|be|being|become|becomes|became|very|too|so|extremely|really|quite|pretty|noticeably|painfully|unnecessarily|rather|much|even|significantly|a bit|bit|still|also|rather|terribly|awfully)\s+slow(?:er)?\b|"
                     r"\bslowness\b|\bslow[- ]?downs?\b|\bslows? (?:down|it|things|the|everything)\b|\bslower (?:than|by|when|on)\b|\bslowly\b"),
    "performance": ("slow", r"\b(?:performance|perf) (?:problems?|issues?|regressions?|bottlenecks?|degradations?|hits?|bugs?|improvements?|wins?|penalt(?:y|ies)|gains?|cliffs?)\b|"
                            r"\b(?:poor|bad|terrible|better|improv\w+|improved|worse|worst|hurts?|hurting|degrad\w+|regress\w+|boosts?|increas\w+|big|huge|significant|major) (?:the )?(?:runtime |render |rendering |query |startup |parse |parsing |build |load )?(?:performance|perf)\b"),
    "optimize": ("slow", r"\boptimi[sz](?:es|ed|e|ing)\b(?! (?:flag|option|level|setting|mode|pass|passes|deps|barrier|hint|away))"),
    "latency": ("slow", r"\b(?:high|higher|long|longer|added|extra|increased|increases?|reduce[sd]?|reducing|lower|lowers|adds?|causes?|introduces?|cut|cuts) (?:the )?latenc(?:y|ies)\b|\blatenc(?:y|ies) (?:spikes?|issues?|problems?|regression|increase\w*)\b"),
    "lag": ("slow", r"\b(?:ui|page|input|typing|scroll\w*|render\w*|animation|app|editor|frame|noticeable|visible|significant|major|heavy|severe|causes?|causing|introduces?|introduced|removes?|eliminates?) lag\b|\blag(?:gy|ging)\b|\blags (?:when|on|if|during|badly|noticeabl\w+)\b|\bsluggish\b|\bjank\w*"),
    "speed up": ("slow", r"\bspeed(?:s|ing)?[ -]?up\b|\bspeedups?\b"),
    # hangs
    "hang": ("hangs", r"\bhang(?:s|ing)?\b(?! (?:the|a|an|it|them|this|that|under|past|over|off|outside|beyond|above|below|out|around|indent\w*|on (?:a|to)|from|there|in the air))|\bhung\b(?! (?:the|a|an|under|over|from|off|above|below|out|around))"),
    "freeze": ("hangs", r"\bfroze\b|\b(?:ui|page|app|browser|editor|tab|screen|event[- ]loop|process|main thread|thread|renderer|window) (?:\w+ )?(?:freez\w+|froze|freeze)\b|\bfreez(?:es|ing) (?:the )?(?:ui|page|app|browser|main thread|event loop|screen|tab|editor|window|renderer)\b"),
    "stuck": ("hangs", r"\b(?:gets?|got|getting|become|becomes|became|remain\w*|stay\w*|left|leaves|leaving|is|are|was|were|be|been|looked|looks) stuck (?:in|on|at|forever|waiting|spinning|loading|processing|pending|idle|open|there|here|state|mode|retrying|when|after|until)\b(?! at \d)|\bstuck (?:in an? (?:loop|state|retry)|forever|indefinitely|waiting|spinning)\b|\bstuck\b[^.]{0,30}\b(?:skeleton|spinner|loading|thinking|pending)\b"),
    "never": ("hangs", r"\bnever (?:resolv|return|finish|complet|settl|respond|terminat|exit|ends?\b)\w*"),
    "infinite": ("hangs", r"\binfinite(?:ly)? (?:loop|wait|spin|render|re-?render|retr(?:y|ies)|load(?:ing)?)s?\b|\bendless(?:ly)? (?:loop|wait|spin|render|load(?:ing)?)s?\b"),
    "timeout": ("hangs", r"\btimes out\b|\btimed out\b|\btiming out\b|\b(?:never|doesn'?t|does not|without a|no) time ?outs?\b|\b(?:missing|without|lacks?|no) (?:a )?(?:\w+ )?time ?outs?\b|\b(?:add|adds|added|adding|enforce[sd]?|enforcing|respect\w*|honou?r\w*) (?:an? |the )?(?:\w+ )?time ?outs?\b"),
    # fails: the bare word is also "failing tests", "failure mode", "fails the workflow"
    "fails": ("fails", r"\bfail(?:s|ed|ing)? (?:to|with|when|silently|outright|hard|because|during)\b|\bfailures? (?:to|when)\b|"
                       r"\b(?:requests?|calls?|fetch(?:es)?|loads?|parses?|connections?|handshakes?|queries|writes?|reads?|uploads?|downloads?|imports?|exports?|saves?|renders?|initiali[sz]ation) (?:will |would |can |could |may |might |then )?(?:fail|failed|fails|failing)\b"),
    "error": ("fails", r"\b(?:causes?|caused|causing|results? in|resulting in|leads? to|led to|gets?|getting|got|hits?|hitting|sees?|seeing|saw|produces?|produced|triggers?|triggered|raises?|raised|threw|throws?|throwing|encounter\w*|experience\w*|observe\w*|yields?|spurious|bogus) "
                      + _ART + r"(?:\w+ ){0,2}errors?\b|\berrors? (?:occurs?|occurred|is thrown|was thrown|appears?|appeared|happens?|happened|out)\b|\bruntime errors?\b|\berrors out\b"),
    "error names": ("fails", r"\b(?:type|reference|key|attribute|index|value|runtime|syntax|assertion|import|name)error\b|\bnull ?pointer\b|\bnpe\b|\bcannot read propert|\bis not a function\b|\bundefined is not\b|\bstack ?overflow\b|\bout ?of ?memory\b|\boom\b"),
    "exception": ("fails", r"\b(?:uncaught|unhandled|unexpected|spurious) exceptions?\b|\b(?:causes?|caused|causing|results? in|leads? to|led to|threw|thrown|raised) " + _ART + r"(?:\w+ ){0,2}exceptions?\b|\bexceptions? (?:is |was |gets? |being |)(?:thrown|raised|escapes?|escaped|propagat\w+|leaks?)\b"),
    "broken": ("fails", r"\b(?:is|was|are|were|been|got|gets|be|became|becomes|now|still|currently|completely|totally|badly|already|simply|just|entirely|really|quite|pretty|almost|partially|also)\s+broken\b|\bbreaks? (?:when|if|on|in|with|for)\b|\bbreaking (?:when|if|on|in|with|for)\b|\bbroke(?:n)? (?:when|if|on|in|with|for)\b"),
    "http": ("fails", r"\b(?:http|status(?: code)?|returns?|responds? with|response|error|got|gets|getting)\W{0,4}(?:404|500|502|503)\b|\b(?:404|500|502|503) (?:error|response|status|not found|internal|bad|service)\b"),
    "not working": ("fails", r"\b(?:doesn'?t|does not|don'?t|do not|didn'?t|did not|not|stopped|stop|no longer|won'?t|wouldn'?t) (?:\w+ )?work(?:s|ing)?\b(?! (?:around|on (?:it|this)))|\bwork(?:s)? (?:again|correctly|properly)\b|\bmake[s]? (?:\S+ ){1,4}work\b"),
    # wrong
    "duplicate": ("wrong", r"\b(?:fires?|fired|runs?|ran|called|calls|triggered|triggers|sent|sends|emitted|emits|rendered|renders|added|adds|created|creates|registered|registers|invoked|invokes|executed|executes|processed|counted|counts|shown|shows|appears?|listed|inserted|logged|saved|written|applied|dispatched|requested|fetched|loaded|mounted|attached|counted)\s+(?:\w+ )?(?:twice|two times|multiple times|more than once|duplicate\w*)\b|"
                        r"\bduplicate[sd]? (?:entries|entry|events?|requests?|rows?|messages?|notifications?|items?|results?|records?|calls?|submissions?|emails?|renders?|listeners?|handlers?|keys?|ids?|children|nodes?|elements?|tabs?|toasts?|dialogs?|alerts?|logs?)\b|"
                        r"\b(?:double|duplicate)[- ](?:count|submit|render|fire|call|send|post|click|invok|regist|mount|dispatch)\w*|\bdouble(?:s|d)? (?:the )?(?:count|counting|fetch|request|call)\b|\btwice\b(?! as| the)"),
    "stale": ("wrong", r"\bstale (?:value|values|state|result|results|closure|closures|props?|reference|references|snapshot|entries|entry|content|copy|read|reads|ui|view|render|dom|info|information|derived|signal|computed|cache|cached|value)\b|"
                        r"\b(?:shows?|showing|displays?|displaying|returns?|returning|uses?|using|reads?|reading|serves?|serving|renders?|rendering|keeps?|keeping) (?:the )?(?:a )?(?:stale|outdated|out[- ]of[- ]date|old)\b|\bout[- ]of[- ](?:date|sync)\b(?! (?:with (?:upstream|main|master)))|\bgoes? stale\b|\bbecomes? stale\b|\bnever updates?\b"),
    "race": ("wrong", r"\brace[- ]conditions?\b|\bdata races?\b|\brace (?:between|when|where|with|in|on)\b|\braces? (?:with|between)\b|\bracy\b"),
    "mismatch": ("wrong", r"(?<!range )(?<!overload )(?<!type )(?<!version )\bmismatch(?:es|ed|ing)?\b(?! (?:error|warning|message|against))|\bmis(?:calculat|count|report|label|pars|match|order|align|detect)\w*"),
    # cost
    "cost": ("cost", r"\b(?:costs?|costly|cheaper|spend(?:ing)?|expensive)\b(?=[^.]{0,80}\b(?:tokens?|llm|api|openai|anthropic|gemini|claude|gpt|bill\w*|dollars?|credits?|quota|invoice|money|\$\d)\b)|"
                       r"\b(?:tokens?|llm|api|openai|anthropic|gemini|claude|gpt|bill\w*|dollars?|credits?|quota|invoice|money)\b[^.]{0,80}\b(?:costs?|costly|cheaper|spend(?:ing)?|expensive)\b"),
})
for _drop in ("optimize", "speed up", "quadratic", "re-render", "allocations", "broken"):
    BODY_CUES.pop(_drop, None)       # in a body these were right 1 of 7, 0 of 2, 0 of 1, 1 of 4, 0 of 2 and 1 of 5 times
_BODY = {k: (s_, re.compile(p_)) for k, (s_, p_) in BODY_CUES.items()}

# for example / e.g. / i.e. are not about examples
_EG = re.compile(r"\b(?:for example|for instance|e\.g\.|i\.e\.|examples? (?:of|is|are|show)|such as)\b[,:]?")
_NEG_PERF = re.compile(r"\b(?:no|without|negligible|neutral|not (?:expected|affect\w*|impact\w*|hurt\w*|measurable|noticeable|claimed)|doesn'?t (?:affect|impact|hurt)|unaffected|never)\b[^.]{0,40}\b(?:performance|perf|slow\w*|latenc\w*|cost|speed-?up|faster)\b|\b(?:performance|perf)[- ]neutral\b")
# a sentence about a test, a benchmark, CI or the build: what the tooling did, not what the program did wrong
_TESTY = re.compile(r"\b(?:tests?|testing|suites?|specs?|assertions?|benchmarks?|fuzz\w*|flak\w+|ci|coverage|fixtures?|mocks?|snapshots?|changesets?|changelog)\b")
_TOOLY = re.compile(r"\b(?:builds?|maven|gradle|pom|workflows?|pipelines?|docker\w*|enforcer|lint\w*|checkstyle|ndk|cargo|deploy\w*|staging|release[sd]?|github|dependabot|renovate|npm|pnpm|yarn)\b")
_FIXES_TEST = re.compile(r"\b(?:fails?|failed|failing|break\w*|broke\w*|crash\w*|hang\w*|time[sd]? out) (?:without|before|on|in|with(?:out)?) (?:the|this|my|our) (?:fix|change|patch|pr|commit)\b|\b(?:reproduc\w+|repro)\b[^.]{0,30}\b(?:fails?|crash\w*|hang\w*)\b")
# "the regression test fails on main", "fails without the fix", "sample X fails in ssr": a test's verdict, not what the program did
_TEST_CLAIM = re.compile(r"\b(?:regression|repro\w*|scenarios?|samples?|probes?|cases?|checks?|verif\w*|covers?|covering|harness|minimal|reduced|new)\b[^.]{0,60}\b(?:fail\w*|broke\w*|error\w*)\b|"
                         r"\b(?:fail\w*|errors?)\b[^.]{0,40}\b(?:on (?:main|master|head|trunk|origin)|(?:without|before|against) (?:the|this|my|our) (?:fix|change|patch|pr|commit|code)|on (?:untouched|unfixed|the old|the unpatched|current)|pre-?fix|passes? (?:with|after|on)|with the (?:old|previous|original) code)\b|"
                         r"\b(?:fail\w*|errors?)\b[^.]{0,30}\b(?:in|on) (?:ssr|dom|hydration|both|all|each|every|(?:the )?(?:client|server|browser|engines?|modes?|runtimes?))\b[^.]{0,20}$|\b\w+/[\w/.-]+ (?:fails?|errors?)\b")
_WEAK = {"fails", "error", "broken", "exception", "not working", "error names"}
_ASK = re.compile(r"\?\s*$|^(?:what if|why|should|how)\b")


def sentences(text: str):
    text = _EG.sub(" ", text)
    return [s.strip(" -*\t") for s in re.split(r"(?<=[.!?])\s+(?=[A-Z`\"'(\[*-])|\n+", text) if s and s.strip(" -*\t")]


def _cues_of(sentence: str) -> list:
    low = sentence.lower()
    if _ASK.search(low) or NOT_RUNTIME.search(low) or _FIXES_TEST.search(low) or _TESTY.search(low):
        return []
    got = [k for k, (_, r) in _BODY.items() if r.search(_CUE_NOT[k].sub(" ", low) if k in _CUE_NOT else low)]
    if not got:
        return []
    if _TOOLY.search(low) or _TEST_CLAIM.search(low):
        got = [k for k in got if k not in _WEAK]
    quiet_if = TELLS.search(low) or TELLS_ERROR.search(low) or (
        ADDS_ERROR.search(low) and not re.search(r"(?:\b(?:not|never|no longer|stop\w*|avoid\w*|prevent\w*|instead of)\b|n't\b)[^.]{0,24}\b(?:throw|raise|error|fail)|\bfix\w*\b.{0,40}\b(?:raising|throwing)\b", low))
    if quiet_if:
        got = [k for k in got if k not in QUIET]
    if MEASURES.search(low):
        got = [k for k in got if k != "latency"]
    if _NEG_PERF.search(low):
        got = [k for k in got if BODY_CUES[k][0] not in ("slow", "cost")]
    return got


def evidence(body: str) -> str:
    """The part of a commit body that is read and kept: the cleaned prose, at most WINDOW characters (for a
    Motivation/Modifications/Result body, the loose text, Motivation and Result, not Modifications)."""
    c = clean_body(body)
    secs = sections(c)
    if secs.keys() & {"motivation", "modifications", "modification", "result"}:
        return "\n".join(secs.get(h, "") for h in ("", "motivation", "result")).strip()[:WINDOW]
    return plain(c)[:WINDOW]


def skipped(subject: str) -> bool:
    """A subject whose commit is about docs, tests, CI, the build or a review of unmerged code: its body is not read."""
    if not subject:
        return False
    low = subject.lower()
    return bool(SUBJECT_SKIP.search(subject) or re.search(r"\bdocument\b", low) or NOT_RUNTIME.search(low) or NOT_PROGRAM.search(low)
                or TEST_NAME.search(subject) or TOOLING_SUBJECT.search(subject) or REVIEW_SUBJECT.search(subject))


def body_cues(ev: str, subject: str = "") -> list:
    """The cue names a commit's evidence (see evidence) names, in order, each once."""
    if not ev or skipped(subject):
        return []
    out = []
    for s in sentences(ev):
        for k in _cues_of(s):
            if k not in out:
                out.append(k)
    return out


def body_symptoms(ev: str, subject: str = "") -> list:
    """The trusted symptoms (TRUSTED, or by a cue in TRUSTED_CUES) a commit's evidence says its fix addressed, each once."""
    out = []
    for k in body_cues(ev, subject):
        y = BODY_CUES[k][0]
        if (y in TRUSTED or k in TRUSTED_CUES) and y not in out:
            out.append(y)
    return out


def version() -> str:
    """Changes when this labeler does (history's label version includes it)."""
    pats = [BODY_CUES, TRUSTED, sorted(TRUSTED_CUES), WINDOW, SUBJECT_SKIP.pattern, TOOLING_SUBJECT.pattern, REVIEW_SUBJECT.pattern, _TESTY.pattern, _TOOLY.pattern,
            _TEST_CLAIM.pattern, _FIXES_TEST.pattern, _NEG_PERF.pattern, _EG.pattern, sorted(_WEAK), _ASK.pattern, TRAILER.pattern,
            SKIP_SECTION.pattern, TRACE.pattern, BOILER.pattern, SQUASH_NOISE.pattern]
    return hashlib.sha1(json.dumps(pats, sort_keys=True).encode()).hexdigest()[:8]
