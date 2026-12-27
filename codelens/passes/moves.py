"""Moves: what a commit changed in the structure of the code, read by parsing each changed function before and after.

A commit's words and the shape of its lines differ from team to team; what a fix does to the code does not. A time limit
added to a call, an empty catch given a body, a guard put in front of the work, a call taken out of a loop, an await
added, a hook given the dependency it was missing: these read the same in any repository and any language. Each is a
move. history keeps how often fixes made each move against how often other commits did, per symptom and per repository,
and keeps a move only when that holds across repositories (history.rebuild). Only move names and counts are kept: no code.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from collections import Counter

# a C function by name, also one that returns a pointer (char *name(...), void **name(...))
C_FUNCS = ["(function_definition declarator: (function_declarator declarator: (identifier) @n)) @f",
           "(function_definition declarator: (pointer_declarator declarator: (function_declarator declarator: (identifier) @n))) @f",
           "(function_definition declarator: (pointer_declarator declarator: (pointer_declarator declarator: "
           "(function_declarator declarator: (identifier) @n)))) @f"]
# extension -> (grammar module, grammar function, function patterns)
GRAMMARS = {
    ".py": ("tree_sitter_python", "language", ["(function_definition name: (identifier) @n) @f"]),
    ".js": ("tree_sitter_javascript", "language", None), ".jsx": ("tree_sitter_javascript", "language", None),
    ".mjs": ("tree_sitter_javascript", "language", None), ".cjs": ("tree_sitter_javascript", "language", None),
    ".ts": ("tree_sitter_typescript", "language_typescript", None), ".mts": ("tree_sitter_typescript", "language_typescript", None),
    ".tsx": ("tree_sitter_typescript", "language_tsx", None),
    ".go": ("tree_sitter_go", "language", ["(function_declaration name: (identifier) @n) @f",
                                          "(method_declaration name: (field_identifier) @n) @f"]),
    ".java": ("tree_sitter_java", "language", ["(method_declaration name: (identifier) @n) @f",
                                              "(constructor_declaration name: (identifier) @n) @f"]),
    ".rs": ("tree_sitter_rust", "language", ["(function_item name: (identifier) @n) @f"]),
    ".c": ("tree_sitter_c", "language", C_FUNCS),
    ".h": ("tree_sitter_c", "language", C_FUNCS),     # headers hold static inline functions
}
JS_FUNCS = ["(function_declaration name: (identifier) @n) @f",
            "(generator_function_declaration name: (identifier) @n) @f",
            "(method_definition name: (property_identifier) @n) @f",
            "(variable_declarator name: (identifier) @n value: (arrow_function)) @f",
            "(variable_declarator name: (identifier) @n value: (function_expression)) @f",
            "(variable_declarator name: (identifier) @n value: (call_expression arguments: (arguments (arrow_function)))) @f",
            "(pair key: (property_identifier) @n value: (arrow_function)) @f"]

# benchmarks and examples: a perf fix often adds a benchmark, whose new loops and calls are not what made the code faster
SHOWCASE = re.compile(r"(?:^|/)(?:asv_bench|benchmarks?|benches|bench|microbench\w*|jmh|examples?|\w+[-_]bench(?:marks?)?)(?:/|$)|(?:^|/)bench(?:mark)?[-_][^/]*$|"
                      r"[-_.]bench(?:marks?)?\.\w+$|Benchmarks?\.(?:java|kt|cs|scala)$")
CALL = {"call", "call_expression", "method_invocation", "new_expression", "macro_invocation", "object_creation_expression"}
TRY = {"try_statement", "try_expression"}
CATCH = {"catch_clause", "except_clause"}
IF = {"if_statement", "if_expression"}
LOOP = {"for_statement", "for_in_statement", "while_statement", "do_statement", "for_expression", "while_expression",
        "loop_expression", "enhanced_for_statement", "for_range_loop"}
AWAIT = {"await", "await_expression"}
EXIT = {"return_statement", "raise_statement", "throw_statement", "continue_statement", "break_statement", "return_expression"}
NULL = {"none", "null", "nil", "null_literal", "undefined"}
BINARY = {"binary_expression", "binary_operator", "comparison_operator"}
BOUNDS = {"<", "<=", ">", ">="}
ONE = re.compile(r"^1[uUlL]{0,3}$")
# a call that frees, releases or drops what it is given (free, sdsfree, listRelease, buf.release(), g_object_unref)
FREES = re.compile(r"free|release|destroy|unref|dispose|decrrefcount", re.I)
# a call that frees and clears in one (git's FREE_AND_NULL, FFmpeg's av_freep, glib's g_clear_pointer, CPython's Py_CLEAR)
FREES_AND_CLEARS = re.compile(r"free_?and_?null|freep$|^g_clear_|^py_clear$|^py_x?setref$", re.I)
NUMBER = {"integer", "float", "number", "int_literal", "float_literal", "decimal_integer_literal", "decimal_floating_point_literal",
          "integer_literal", "float_literal", "number_literal"}
HOOKS = {"useEffect", "useLayoutEffect", "useMemo", "useCallback", "useImperativeHandle"}
LOOP_CALLS = {"forEach", "map", "filter", "reduce", "flatMap", "some", "every"}     # a callback run once per item
EMPTY = re.compile(r"^\s*(?:\{\s*\}|pass|\.\.\.|\(\s*\)\s*=>\s*(?:\{\s*\}|null|undefined|void 0)|null|undefined)\s*$")
WORD = re.compile(r"[A-Za-z_$][\w$]*")
KEY = re.compile(r"^[A-Za-z_$][A-Za-z_$]{1,40}$")     # an option's name is a word: L3709 or data_2 is a generated key
MAX_OPTS = 8          # an object with more keys is data (a style sheet, a table), not the options a call is given
MAX_FILES = 40              # code files parsed per commit, chosen across the whole list: a sweep still teaches, once
MAX_BYTES = 300_000         # a bigger file is generated or data (a bundle, a model, a fixture): what changed in it is no fix


# Families: the same move written with different names in different languages and libraries. A call or an option counts
# towards a family by its name (case ignored), by its whole callee (`Promise.all`, `HashMap::new`) or by a node type; the
# moves then read "added caching", "added a time limit", whatever the library. A family needs no name to be learned twice.
FAMILY_WORDS = {
    "cache": "caching", "concurrent": "concurrency", "timeout": "a time limit", "retry": "a retry", "limit": "a size limit",
    "lock": "a lock", "cancel": "cancelling", "defer": "debouncing or deferring", "cleanup": "a finally, with or defer",
    "lookup": "a lookup table", "convert": "a type conversion", "normalize": "text normalising", "sort": "sorting",
    "dedupe": "de-duplicating", "check": "a type check", "log": "logging",
}
FAMILY_NAMES = {     # a call's last name, lower case
    "cache": {"lru_cache", "alru_cache", "cache", "cached", "memoize", "memoizeone", "memo", "usememo", "cached_property",
              "lrucache", "ttlcache", "createselector", "unstable_cache", "cache_page"},
    "concurrent": {"gather", "create_task", "ensure_future", "taskgroup", "threadpoolexecutor", "processpoolexecutor", "join_all",
                   "try_join_all", "spawn", "allof", "supplyasync", "runasync", "waitgroup", "as_completed", "map_async",
                   "imap_unordered", "starmap", "allsettled"},
    "timeout": {"wait_for", "withtimeout", "withdeadline", "timeout", "timeout_at", "promisetimeout"},
    "retry": {"retry", "withretry", "retrying", "asyncretrying", "retry_call", "pretry", "asyncretry", "backoff"},
    "limit": {"chunksof", "chunk", "chunked", "batched", "islice", "paginate"},
    "lock": {"lock", "rlock", "mutex", "rwmutex", "semaphore", "boundedsemaphore", "acquire", "asynclock", "withlock", "rwlock"},
    "cancel": {"abortcontroller", "abort", "cancel", "withcancel", "cancellationtokensource", "throwifaborted"},
    "defer": {"debounce", "throttle", "usedebounce", "usethrottle", "requestanimationframe", "requestidlecallback",
              "runafterinteractions", "starttransition", "usedeferredvalue", "usetransition"},
    "normalize": {"trim", "strip", "lower", "upper", "tolowercase", "touppercase", "normalize", "casefold", "lstrip", "rstrip",
                  "trimstart", "trimend", "to_lowercase", "to_uppercase", "tolower", "toupper", "trimspace", "tolocalelowercase"},
    "sort": {"sort", "sorted", "sortby", "orderby", "order_by", "sort_by", "sort_by_key", "sort_unstable", "tosorted", "slicestable"},
    "dedupe": {"uniq", "uniqby", "uniqwith", "unique", "dedupe", "dedup", "distinct", "drop_duplicates"},
    "check": {"isfinite", "isnan", "isinstance", "isarray", "isinteger", "issafeinteger", "hasownproperty", "hasown", "callable"},
    "convert": {"tostring", "to_string", "atoi", "parseint", "parsefloat", "itoa", "formatint", "valueof", "bigint"},
}
FAMILY_BARE = {      # only when called bare, not as a method: `set(x)` is a set, `cache.set(k, v)` is not
    "lookup": {"Map", "Set", "WeakMap", "WeakSet", "set", "dict", "frozenset", "defaultdict", "Counter", "OrderedDict",
               "HashMap", "HashSet", "TreeMap", "LinkedHashMap", "ConcurrentHashMap", "collections.defaultdict",
               "collections.Counter"},
    "convert": {"Number", "String", "Boolean", "int", "float", "str", "bool", "Decimal"},
}
FAMILY_CALLEE = [    # the whole callee, spaces and type arguments taken out
    ("concurrent", re.compile(r"^Promise\.(all|allSettled|any|race)$")),
    ("lookup", re.compile(r"(^|::)(HashMap|HashSet|BTreeMap|BTreeSet)::(new|with_capacity|from)$")),
    ("sort", re.compile(r"^sort\.(Slice|SliceStable|Sort|Strings|Ints)$")),
    ("log", re.compile(r"^(console|logger|logging|log|LOG|_log|_logger|self\.log(ger)?|this\.log(ger)?|Log|Logger|slog|tracing)"
                       r"\.(log|warn|warning|error|exception|info|debug|critical|trace)$")),
]
FAMILY_NODES = {"go_statement": "concurrent", "finally_clause": "cleanup", "defer_statement": "cleanup", "with_statement": "cleanup",
                "try_with_resources_statement": "cleanup", "synchronized_statement": "lock"}
FAMILY_OPTS = {      # an option's name, lower case, underscores taken out
    "timeout": {"timeout", "timeouts", "timeoutms", "timeoutseconds", "connecttimeout", "readtimeout", "requesttimeout", "deadline",
                "timelimit", "maxtime"},
    "retry": {"retry", "retries", "maxretries", "retrycount", "retrydelay", "backoff", "attempts", "maxattempts"},
    "limit": {"limit", "pagesize", "perpage", "batchsize", "maxresults", "chunksize", "maxitems", "take", "top"},
    "cache": {"cache", "cachetime", "staletime", "gctime", "ttl", "maxage", "cachecontrol", "revalidate"},
    "cancel": {"signal", "canceltoken", "cancellationtoken"},
}
FAMILY_OF_NAME = {}
for _f, _ns in FAMILY_NAMES.items():
    for _n in _ns:
        FAMILY_OF_NAME.setdefault(_n, []).append(_f)
FAMILY_OF_OPT = {k: f for f, ks in FAMILY_OPTS.items() for k in ks}
SEARCHES = {"includes", "indexOf", "lastIndexOf", "findIndex", "find", "contains", "index"}   # a scan of a list

_lang, _query = {}, {}


def grammar(ext):
    """The tree-sitter language and the query that finds named functions, for a file extension; None when not installed."""
    if ext not in GRAMMARS:
        return None
    if ext not in _lang:
        from importlib import import_module

        from tree_sitter import Language, Query
        mod, fn, pats = GRAMMARS[ext]
        try:
            lang = Language(getattr(import_module(mod), fn)())
        except (ImportError, AttributeError):
            _lang[ext] = None
            return None
        ok = []
        for pat in pats or JS_FUNCS:             # a pattern a grammar does not know is left out, not fatal
            try:
                Query(lang, pat)
                ok.append(pat)
            except Exception:
                pass
        _lang[ext], _query[ext] = lang, Query(lang, "\n".join(ok)) if ok else None
    return (_lang[ext], _query[ext]) if _lang[ext] else None


def functions(src: bytes, ext: str) -> dict:
    """name -> (text, facts) for each named function in a file, and '<top>' for what lies outside them; facts is a
    function to call, so only functions that changed are walked. A function's facts leave out the functions written
    inside it (they are counted on their own)."""
    g = grammar(ext)
    if not g:
        return {}
    from tree_sitter import Parser, QueryCursor
    lang, q = g
    tree = Parser(lang).parse(src)
    found = []
    if q is not None:
        for _, caps in QueryCursor(q).matches(tree.root_node):
            f, n = (caps.get("f") or [None])[0], (caps.get("n") or [None])[0]
            if f is not None and n is not None:
                found.append((f, src[n.start_byte:n.end_byte].decode("utf-8", "replace")))
    own = {(f.start_byte, f.end_byte) for f, _ in found}
    out, seen = {}, Counter()
    for f, name in found:
        seen[name] += 1
        key = name if seen[name] == 1 else f"{name}#{seen[name]}"
        out[key] = (src[f.start_byte:f.end_byte], lambda f=f: facts(f, src, own - {(f.start_byte, f.end_byte)}))
    top = facts(tree.root_node, src, own)                               # cheap: every function's subtree is skipped
    out["<top>"] = (repr(sorted(top.items())).encode(), lambda: top)    # compared by what it does: its text holds every function
    return out


def _text(n, src, cap=200):
    return src[n.start_byte:min(n.end_byte, n.start_byte + cap)].decode("utf-8", "replace")


def _name(call, src):
    """The name a call is made by: the last name in `a.b.c(...)`, `new X(...)`, `m!(...)`."""
    fn = (call.child_by_field_name("function") or call.child_by_field_name("constructor") or call.child_by_field_name("name")
          or call.child_by_field_name("macro") or call.child_by_field_name("type"))
    if fn is None:
        return ""
    t = re.sub(r"<[^<>]*>", "", _text(fn, src, 120))
    w = WORD.findall(t)
    return w[-1] if w else ""


def _callee(call, src):
    """The whole name a call is made by, `asyncio.gather` or `Promise.all`, with spaces and type arguments taken out."""
    fn = (call.child_by_field_name("function") or call.child_by_field_name("constructor") or call.child_by_field_name("macro")
          or call.child_by_field_name("type"))
    if fn is None:                                                        # java: object.name(...)
        nm, ob = call.child_by_field_name("name"), call.child_by_field_name("object")
        t = (_text(ob, src, 80) + "." if ob is not None else "") + (_text(nm, src, 60) if nm is not None else "")
    else:
        t = _text(fn, src, 120)
    return re.sub(r"\s+", "", re.sub(r"<[^<>]*>", "", t))


def _families(name, callee):
    out = list(FAMILY_OF_NAME.get(name.lower(), ()))
    out += [f for f, names in FAMILY_BARE.items() if callee in names]
    out += [f for f, pat in FAMILY_CALLEE if pat.search(callee)]
    return set(out)


def _opt_family(key):
    return FAMILY_OF_OPT.get(key.lower().replace("_", "").replace("-", ""))


def facts(node, src, skip) -> Counter:
    """What a stretch of code does, as counts of plain facts: the calls it makes, the options it passes them, its try and
    catch blocks (and the empty ones), its guards, null checks, awaits, loops and the calls inside them, numbers passed
    to calls, the dependencies given to hooks, its bounds (< or <=), its + 1 and - 1, and pointers cleared after a free."""
    c = Counter()
    stack = [(node, False)]
    while stack:
        n, in_loop = stack.pop()
        t = n.type
        if (n.start_byte, n.end_byte) in skip and n is not node:
            continue
        loop_here = in_loop
        if t in CALL:
            name = _name(n, src)
            if name:
                c[f"call {name}"] += 1
                if FREES_AND_CLEARS.search(name):
                    c["free-null"] += 1
                if in_loop:
                    c[f"inloop {name}"] += 1
                for f in _families(name, _callee(n, src)):
                    c[f"fam {f}"] += 1
                if name in SEARCHES:
                    c["search"] += 1
            args = n.child_by_field_name("arguments")
            if args is not None:
                pos = 0
                for a in args.named_children:
                    if a.type == "keyword_argument":                              # python: f(x, timeout=10)
                        k, v = a.child_by_field_name("name"), a.child_by_field_name("value")
                        if k is not None and KEY.match(_text(k, src)):
                            key = _text(k, src)
                            c[f"opt {key}"] += 1
                            if _opt_family(key):
                                c[f"fam {_opt_family(key)}"] += 1
                            c[f"optc {name}.{key}"] += 1
                            if v is not None and v.type in NUMBER:
                                c[f"optval {key}={_text(v, src, 30)}"] += 1
                    elif a.type == "object" and len(a.named_children) <= MAX_OPTS:   # js: f(x, { signal, timeout: 10 })
                        for p in a.named_children:
                            if p.type == "pair":
                                k, v = p.child_by_field_name("key"), p.child_by_field_name("value")
                                key = _text(k, src, 60).strip("'\"") if k is not None else ""
                                if KEY.match(key):
                                    c[f"opt {key}"] += 1
                                    if _opt_family(key):
                                        c[f"fam {_opt_family(key)}"] += 1
                                    c[f"optc {name}.{key}"] += 1
                                    if v is not None and v.type in NUMBER:
                                        c[f"optval {key}={_text(v, src, 30)}"] += 1
                            elif p.type == "shorthand_property_identifier" and KEY.match(_text(p, src, 60)):
                                key = _text(p, src, 60)
                                c[f"opt {key}"] += 1
                                if _opt_family(key):
                                    c[f"fam {_opt_family(key)}"] += 1
                                c[f"optc {name}.{key}"] += 1
                    elif a.type in NUMBER:
                        c[f"num {name}#{pos}={_text(a, src, 30)}"] += 1
                    elif a.type == "array" and name in HOOKS and pos == 1:
                        c[f"deps {name}={len(a.named_children)}"] += 1
                    if a.type not in ("comment",):
                        pos += 1
                if name == "catch":                                               # promise.catch(() => {})
                    first = next((a for a in args.named_children if a.type != "comment"), None)
                    if first is not None and (EMPTY.match(_text(first, src)) or (
                            first.type in ("arrow_function", "function_expression") and _empty_body(first.child_by_field_name("body"), src))):
                        c["catch-empty"] += 1
                    c["catch"] += 1
            if name in LOOP_CALLS:
                loop_here = True
        elif t in TRY:
            c["try"] += 1
        elif t in CATCH:
            c["catch"] += 1
            body = n.child_by_field_name("body") or next((k for k in n.named_children if k.type in ("block", "statement_block")), None)
            if _empty_body(body, src):
                c["catch-empty"] += 1
        elif t in IF:
            c["if"] += 1
            cons = n.child_by_field_name("consequence")
            if cons is not None and _just_exit(cons):
                c["guard"] += 1
        elif t in LOOP:
            c["loop"] += 1
            loop_here = True
        elif t in AWAIT:
            c["await"] += 1
        elif t == "optional_chain" or t in NULL or (t == "identifier" and _text(n, src, 12) == "undefined"):
            c["null-check"] += 1
        elif t in BINARY:
            op = n.child_by_field_name("operator")
            ops = [_text(op, src, 4)] if op is not None else [_text(k, src, 4) for k in n.children if not k.is_named]
            for o in ops:
                if o == "??":
                    c["null-check"] += 1
                elif o in BOUNDS:
                    c[f"cmp {o}"] += 1                                    # a bound: < or <=, > or >=
                elif o in ("+", "-") and any(x is not None and x.type in NUMBER and ONE.match(_text(x, src, 6))
                                             for x in (n.child_by_field_name("left"), n.child_by_field_name("right"))):
                    c["one"] += 1                                         # n + 1, len - 1
        elif t in ("expression_statement", "assignment_statement") and _clears_after_free(n, src):
            c["free-null"] += 1
        elif t == "unary_expression" and _text(n, src, 7) == "typeof ":
            c["fam check"] += 1
        elif t in FAMILY_NODES:
            c[f"fam {FAMILY_NODES[t]}"] += 1
        for k in n.children:
            if k.is_named:
                stack.append((k, loop_here))
    return c


def _clears_after_free(n, src) -> bool:
    """`p = NULL` (or nil, null, None) within three statements of a call that frees, releases or drops that same `p`:
    `free(t->buf); t->buf = NULL;`, `buf.release(); buf = null;`. Three, not one: a fix that only took out a call between
    the two (curl's lock and unlock around a free) cleared nothing new, and read one back it seemed to."""
    a = n if n.type == "assignment_statement" else next((k for k in n.named_children if k.type in ("assignment_expression", "assignment")), None)
    right = a.child_by_field_name("right") if a is not None else None
    if right is not None and right.type == "expression_list" and len(right.named_children) == 1:
        right = right.named_children[0]
    left = a.child_by_field_name("left") if a is not None else None
    if right is None or right.type not in NULL or left is None:
        return False
    same = re.compile(rf"(?<![\w.>]){re.escape(_text(left, src))}(?!\w)")
    prev, seen = n.prev_named_sibling, 0
    while prev is not None and seen < 3:
        if prev.type != "comment":
            seen += 1
            call = prev if prev.type in CALL else next((k for k in prev.named_children if k.type in CALL), None)
            if call is not None and FREES.search(_name(call, src) or "") and same.search(_text(call, src, 400)):
                return True
        prev = prev.prev_named_sibling
    return False


def version() -> str:
    """Changes when what a read sees as a move does (this file's code, its comments and docstrings left out): a repository
    read with other moves holds none of the new ones, and `learn --stale` reads it again."""
    import ast
    import hashlib
    from pathlib import Path
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            n.body = body[1:] or [ast.Pass()]
    return hashlib.sha1(ast.dump(tree).encode()).hexdigest()[:8]


def _empty_body(body, src) -> bool:
    if body is None:
        return False
    named = [k for k in body.named_children if k.type != "comment"]
    if not named:
        return True
    return len(named) == 1 and (named[0].type in ("pass_statement", "ellipsis") or EMPTY.match(_text(named[0], src)) is not None)


def _just_exit(cons) -> bool:
    """A consequence that only leaves: `if not x: return`, `if (!x) { throw ... }`."""
    if cons.type in EXIT:
        return True
    named = [k for k in cons.named_children if k.type != "comment"]
    return len(named) == 1 and named[0].type in EXIT


def diff(before: Counter, after: Counter) -> set:
    """The moves one function made, from its facts before and after."""
    m = set()
    up, down = after - before, before - after
    for k in up:
        kind, _, rest = k.partition(" ")
        if kind == "fam" and rest in FAMILY_WORDS:
            m.add("made work cancellable" if rest == "cancel" else f"added {FAMILY_WORDS[rest]}")
        elif kind == "opt":
            m.add(f"added option {rest}")
        elif kind == "optc":
            m.add(f"added option {rest.split('.', 1)[-1]} to {rest.split('.', 1)[0]}()")
        elif kind == "call":
            m.add(f"added call {rest}()")
        elif k in ("try", "guard", "null-check", "await", "loop"):
            m.add(f"added {k.replace('-', ' ')}")
        elif k == "catch-empty":
            m.add("added an empty catch")
    for k in down:
        kind, _, rest = k.partition(" ")
        if kind == "fam" and rest in FAMILY_WORDS:
            m.add(f"removed {FAMILY_WORDS[rest]}")
        elif kind == "opt":
            m.add(f"removed option {rest}")
        elif kind == "call":
            m.add(f"removed call {rest}()")
        elif k in ("try", "guard", "null-check", "await", "loop"):
            m.add(f"removed {k.replace('-', ' ')}")
        elif k == "catch-empty":
            m.add("gave an empty catch a body" if down.get("catch", 0) < down[k] else "removed an empty catch")
        elif kind == "inloop" and down.get(f"call {rest}", 0) < down[k]:
            m.add("moved a call out of a loop")
    if up.get("fam lookup") and down.get("search"):
        m.add("replaced a list search with a lookup")
    if up.get("free-null"):
        m.add("cleared a pointer after freeing it")
    if (up.get("cmp <=") and down.get("cmp <")) or (up.get("cmp >=") and down.get("cmp >")):
        m.add("made a bound inclusive (< to <=)")
    if (up.get("cmp <") and down.get("cmp <=")) or (up.get("cmp >") and down.get("cmp >=")):
        m.add("made a bound strict (<= to <)")
    if up.get("one"):
        m.add("added a + 1 or - 1")
    if down.get("one"):
        m.add("removed a + 1 or - 1")
    vb, va = _values(before, "optval"), _values(after, "optval")
    for key in vb.keys() & va.keys():
        if vb[key] != va[key]:
            m.add(f"changed option {key}" + _way(vb[key], va[key]))
    nb, na = _values(before, "num"), _values(after, "num")
    for key in nb.keys() & na.keys():
        if nb[key] != na[key]:
            m.add("changed a number passed to a call" + _way(nb[key], na[key]))
    db, da = _values(before, "deps"), _values(after, "deps")
    for key in db.keys() & da.keys():
        if db[key] != da[key]:
            m.add("added a hook dependency" if max(map(int, da[key])) > max(map(int, db[key])) else "removed a hook dependency")
    return m


def _values(c, kind):
    out = {}
    for k in c:
        if k.startswith(kind + " "):
            key, _, v = k[len(kind) + 1:].rpartition("=")
            out.setdefault(key, set()).add(v)
    return out


def _way(a, b):
    try:
        x, y = max(float(v) for v in a), max(float(v) for v in b)
    except ValueError:
        return ""
    return " (raised)" if y > x else " (lowered)" if y < x else ""


def of_files(old: bytes, new: bytes, ext: str) -> set:
    """The moves between two versions of a file: per function that changed, matched by name. A function only in one
    version adds 'added function' or 'removed function'."""
    return set(per_function(old, new, ext)[0])


def per_function(old: bytes, new: bytes, ext: str):
    """(moves, changed): how many of the functions that changed made each move, and how many changed. A move is
    compared per changed function, not per commit, so a big commit does not make every move look common."""
    a, b = functions(old, ext) if old else {}, functions(new, ext) if new else {}
    m, changed = Counter(), 0
    for name in a.keys() | b.keys():
        if name in a and name in b:
            if a[name][0] != b[name][0]:
                got = diff(a[name][1](), b[name][1]())
                changed += name != "<top>" or bool(got)
                m.update(got)
        elif name in b and name != "<top>":
            m["added function"] += 1
        elif name in a and name != "<top>":
            m["removed function"] += 1
    return m, changed


class Blobs:
    """File contents at any commit, from one long-running `git cat-file --batch`."""

    def __init__(self, root):
        git = shutil.which("git")
        self.p = subprocess.Popen([git, "-C", str(root), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) if git else None

    def get(self, rev: str):
        """The file's bytes; None when it is not there (a new file, a shallow history's edge), False when too big to read."""
        if self.p is None:
            return None
        self.p.stdin.write(rev.encode("utf-8", "replace") + b"\n")
        self.p.stdin.flush()
        head = self.p.stdout.readline().split()
        if len(head) < 3:
            return None                                  # missing (a new file, a shallow history's edge)
        size = int(head[2])
        data = self.p.stdout.read(size)                  # read whatever it is, or the next answer would start inside it
        self.p.stdout.read(1)
        if head[1] != b"blob":
            return None                                  # a folder or a submodule, not a file
        return data if size <= MAX_BYTES else False

    def close(self):
        if self.p is not None:
            self.p.stdin.close()
            self.p.wait(timeout=60)
            self.p.stdout.close()


def of_commits(root, rows, prefix="", counted=False) -> dict:
    """sha -> the set of moves the commit made, or with counted (how many changed functions made each move, how many
    functions changed), for each row given ({sha, status: {path: A/M/D/R:old path}}): each changed code file
    read before and after. `prefix`: the path of root inside its repository, for a project that is one folder of it."""
    from .tour import is_test
    out = {}
    blobs = Blobs(root)
    try:
        for r in rows:
            files = [f for f in r["status"] if f[f.rfind("."):].lower() in GRAMMARS and not is_test(f) and not SHOWCASE.search(f)]   # a test shows, it does not fix
            if len(files) > MAX_FILES:                     # spread over the list, not its first files
                step = len(files) / MAX_FILES
                files = [files[int(i * step)] for i in range(MAX_FILES)]
            m, changed = Counter(), 0
            for f in files:
                st = r["status"][f]
                was = st[2:] if st.startswith("R:") else f              # a renamed file is read at its old path before
                old = None if st == "A" else blobs.get(f"{r['sha']}^:{prefix}{was}")
                new = None if st == "D" else blobs.get(f"{r['sha']}:{prefix}{f}")
                if old is False or new is False or (old is None and new is None):
                    continue
                try:
                    got, n = per_function(old or b"", new or b"", f[f.rfind("."):].lower())
                except (ValueError, RecursionError):
                    continue
                m.update(got)
                changed += n
            out[r["sha"]] = (m, changed)
    finally:
        blobs.close()
    return {k: set(v[0]) for k, v in out.items()} if counted is False else out


OPT_TO = re.compile(r"^added option (.+) to (.+)\(\)$")
CHANGED = re.compile(r"^changed option (.+?)(?: \((?:raised|lowered)\))?$")


def sites(src: bytes, ext: str, moves) -> list:
    """Where in a file each of these moves could be made: a call to F() without option K (for 'added option K to F()'),
    an empty catch ('gave an empty catch a body'), an await inside a loop ('moved a call out of a loop'), a number given
    as option K ('changed option K'), a call given a number ('changed a number passed to a call'). Each: move, line, text.
    Moves with no place to point at (a guard, a null check) give none: they say what to look for, not where."""
    g = grammar(ext)
    want = set(moves)
    opt = {}
    for m in want:
        x = OPT_TO.match(m)
        if x:
            opt.setdefault(x[2], set()).add(x[1])
    changed = {x[1]: m for m in want for x in [CHANGED.match(m)] if x}
    number = next((m for m in want if m.startswith("changed a number passed to a call")), None)
    if not g or not (opt or changed or number or want & {"gave an empty catch a body", "moved a call out of a loop"}):
        return []
    from tree_sitter import Parser
    lang, _ = g
    tree = Parser(lang).parse(src)
    out = []

    def at(n, move):
        line = src[:n.start_byte].count(b"\n") + 1
        text = src[n.start_byte:n.end_byte].split(b"\n", 1)[0][:160].decode("utf-8", "replace").strip()
        out.append({"move": move, "line": line, "text": text})

    stack = [(tree.root_node, False)]
    while stack:
        n, in_loop = stack.pop()
        t = n.type
        here = in_loop
        if t in CALL:
            name = _name(n, src)
            args = n.child_by_field_name("arguments")
            keys, nums = set(), {}
            for a in (args.named_children if args is not None else []):
                if a.type == "keyword_argument":
                    k, v = a.child_by_field_name("name"), a.child_by_field_name("value")
                    if k is not None:
                        keys.add(_text(k, src))
                        if v is not None and v.type in NUMBER:
                            nums[_text(k, src)] = _text(v, src, 30)
                elif a.type == "object":
                    for p in a.named_children:
                        k = p.child_by_field_name("key") if p.type == "pair" else p if p.type == "shorthand_property_identifier" else None
                        if k is not None:
                            key = _text(k, src, 60).strip("'\"")
                            keys.add(key)
                            v = p.child_by_field_name("value") if p.type == "pair" else None
                            if v is not None and v.type in NUMBER:
                                nums[key] = _text(v, src, 30)
            for k in opt.get(name, ()):
                if k not in keys:
                    at(n, f"added option {k} to {name}()")
            for k, v in nums.items():
                if k in changed:
                    at(n, changed[k])
            if number and (nums or any(a.type in NUMBER for a in (args.named_children if args is not None else []))):
                at(n, number)                                          # a time limit, a size, a count: given as a number here
            if name == "catch" and args is not None and "gave an empty catch a body" in want:
                first = next((a for a in args.named_children if a.type != "comment"), None)
                if first is not None and (EMPTY.match(_text(first, src)) or (
                        first.type in ("arrow_function", "function_expression") and _empty_body(first.child_by_field_name("body"), src))):
                    at(n, "gave an empty catch a body")
            if name in LOOP_CALLS:
                here = True
        elif t in CATCH and "gave an empty catch a body" in want:
            body = n.child_by_field_name("body") or next((k for k in n.named_children if k.type in ("block", "statement_block")), None)
            if _empty_body(body, src):
                at(n, "gave an empty catch a body")
        elif t in LOOP:
            here = True
        elif t in AWAIT and in_loop and "moved a call out of a loop" in want:
            at(n, "moved a call out of a loop")
        for k in n.children:
            if k.is_named:
                stack.append((k, here))
    out.sort(key=lambda s: s["line"])
    return out
