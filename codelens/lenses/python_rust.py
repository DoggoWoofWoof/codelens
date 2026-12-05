"""Rust as Python. Three things carry most of the work:

  - Result becomes an exception: `f()?` is just f(), `Err(e)` is `raise e`, `match f() { Ok .. Err .. }` is try/except.
  - Option becomes "maybe None": `if let Some(x) = f()` is `if (x := f()) is not None`.
  - A chain like xs.iter().filter(..).map(..).collect() becomes one comprehension. While it is being read it is a `Flow`.

Borrowing, lifetimes, boxes and locks have no counterpart and disappear, which is also how to read the code the first time.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field, fields, replace
from typing import Optional

from .. import ir
from ..passes.names import commas
from .python_go import GoPrinter
from .python_view import P_ADD, P_AND, P_CMP, P_MUL, P_NOT, P_OR, P_POST, P_TERNARY, P_UNARY, Printer, ident, quote

INTS = ("i8", "i16", "i32", "i64", "i128", "isize", "u8", "u16", "u32", "u64", "u128", "usize", "NonZeroUsize", "NonZeroU32", "NonZeroU64")
BASIC = {**dict.fromkeys(INTS, "int"), "f32": "float", "f64": "float", "bool": "bool", "char": "str", "str": "str", "String": "str", "()": "None", "!": "NoReturn", "_": "Any", "Duration": "timedelta",
         "Path": "Path", "PathBuf": "Path", "OsStr": "str", "OsString": "str", "Bytes": "bytes", "BytesMut": "bytearray", "Result": "None", "Any": "Any", "Error": "Exception", "Value": "Any"}
WRAPS = {"Result", "Box", "Rc", "Arc", "RefCell", "Cell", "Mutex", "RwLock", "Cow", "Pin", "Ref", "RefMut", "MutexGuard", "RwLockReadGuard", "RwLockWriteGuard", "OnceCell", "OnceLock", "LazyLock", "Lazy", "ManuallyDrop",
         "Weak", "Reverse", "Json", "State", "Data", "Extension", "Wrapping", "MaybeUninit", "NonNull", "PhantomData", "AsRef", "Into", "Saturating"}
LISTS = {"Vec": "list", "VecDeque": "deque", "LinkedList": "deque", "BinaryHeap": "list", "SmallVec": "list", "HashSet": "set", "BTreeSet": "set", "IndexSet": "set", "FxHashSet": "set",
         "HashMap": "dict", "BTreeMap": "dict", "IndexMap": "dict", "FxHashMap": "dict", "Map": "dict", "Iterator": "Iterator", "IntoIterator": "Iterable", "DoubleEndedIterator": "Iterator", "ExactSizeIterator": "Iterator",
         "Stream": "AsyncIterator", "Receiver": "Queue", "Sender": "Queue", "SyncSender": "Queue", "UnboundedReceiver": "Queue", "UnboundedSender": "Queue", "Future": "Awaitable", "JoinHandle": "Task"}
EMPTY = {"list": "[]", "dict": "{}", "set": "set()", "deque": "deque()", "str": '""', "int": "0", "float": "0.0", "bool": "False", "bytes": 'b""', "Queue": "Queue()"}
PLACES = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
THING = {"Some", "Box.new", "Rc.new", "Arc.new", "RefCell.new", "Cell.new", "Mutex.new", "RwLock.new", "Arc.clone", "Rc.clone", "Cow.Borrowed", "Cow.Owned", "Pin.new", "Box.pin", "Reverse", "Wrapping", "black_box", "pin!", "OsStr.new"}

# {0} {1}: arguments. {0.} where a dot or bracket follows, {0=} {0*} {0+} inside a comparison, * or +. The sign in front says what the whole is.
PATHS = {
    "String.new": '""', "String.with_capacity": '""', "Instant.now": "time.perf_counter()", "SystemTime.now": "datetime.now()", "Utc.now": "datetime.now(UTC)", "Local.now": "datetime.now()",
    "Duration.from_secs": "timedelta(seconds={0})", "Duration.from_millis": "timedelta(milliseconds={0})", "Duration.from_micros": "timedelta(microseconds={0})", "Duration.from_secs_f64": "timedelta(seconds={0})", "Duration.from_nanos": "timedelta(microseconds={0*} / 1000)",
    "fs.read_to_string": "Path({0}).read_text()", "fs.read": "Path({0}).read_bytes()", "fs.write": "Path({0}).write_text({1})", "fs.remove_file": "os.remove({0})", "fs.create_dir_all": "os.makedirs({0}, exist_ok=True)", "fs.read_dir": "Path({0}).iterdir()", "fs.rename": "os.rename({0}, {1})", "fs.copy": "shutil.copy({0}, {1})",
    "File.open": "open({0})", "File.create": 'open({0}, "w")', "Path.new": "Path({0})", "PathBuf.from": "Path({0})", "PathBuf.new": "Path()", "env.args": "sys.argv", "env.var": "os.environ[{0}]", "env.current_dir": "Path.cwd()", "process.exit": "sys.exit({0})",
    "thread.spawn": "start_thread({0})", "tokio.spawn": "asyncio.create_task({0})", "task.spawn": "asyncio.create_task({0})", "task.spawn_blocking": "asyncio.to_thread({0})", "io.stdin": "sys.stdin", "io.stdout": "sys.stdout", "io.stderr": "sys.stderr", "thread.current": "threading.current_thread()",
    "Regex.new": "re.compile({0})", "serde_json.from_str": "json.loads({0})", "serde_json.from_slice": "json.loads({0})", "serde_json.from_reader": "json.load({0})", "serde_json.to_string": "json.dumps({0})", "serde_json.to_string_pretty": "json.dumps({0}, indent=2)", "serde_json.to_vec": "json.dumps({0}).encode()", "serde_json.to_value": "{0}",
    "cmp.max": "max({0}, {1})", "cmp.min": "min({0}, {1})", "iter.repeat": "repeat({0})", "iter.once": "[{0}]", "iter.empty": "[]", "iter.from_fn": "iter({0}, None)", "iter.successors": "successors({0}, {1})", "String.from_utf8": "{0.}.decode()", "String.from_utf8_lossy": '{0.}.decode(errors="replace")', "str.from_utf8": "{0.}.decode()",
    "char.from": "chr({0})", "char.from_u32": "chr({0})", "char.from_digit": "str({0})", "u8.from": "ord({0})", "u32.from": "int({0})", "f64.from": "float({0})", "i32.from": "int({0})", "i64.from": "int({0})", "u64.from": "int({0})", "usize.from": "int({0})", "usize.try_from": "int({0})", "i32.try_from": "int({0})", "u32.try_from": "int({0})",
    "mem.take": "taken({0})", "mem.replace": "replaced({0}, {1})", "Command.new": "Command({0})", "Some": "{0}", "thread_rng": "random.Random()", "rand.random": "random.random()", "rand.thread_rng": "random.Random()", "rand.rng": "random.Random()",
}
METHODS = {
    "len": "len({0})", "contains": "={1=} in {0=}", "contains_key": "={1=} in {0=}", "push": "{0.}.append({1})", "push_back": "{0.}.append({1})", "push_front": "{0.}.appendleft({1})", "pop_front": "{0.}.popleft()", "pop_back": "{0.}.pop()",
    "trim": "{0.}.strip()", "trim_start": "{0.}.lstrip()", "trim_end": "{0.}.rstrip()", "trim_matches": "{0.}.strip({1})", "trim_start_matches": "{0.}.lstrip({1})", "trim_end_matches": "{0.}.rstrip({1})", "to_lowercase": "{0.}.lower()", "to_uppercase": "{0.}.upper()", "to_ascii_lowercase": "{0.}.lower()", "to_ascii_uppercase": "{0.}.upper()",
    "starts_with": "{0.}.startswith({1})", "ends_with": "{0.}.endswith({1})", "strip_prefix": "{0.}.removeprefix({1})", "strip_suffix": "{0.}.removesuffix({1})", "split_once": "{0.}.split({1}, 1)", "rsplit_once": "{0.}.rsplit({1}, 1)", "as_bytes": "{0.}.encode()", "into_bytes": "{0.}.encode()", "to_digit": "int({0}, {1})",
    "is_alphabetic": "{0.}.isalpha()", "is_ascii_alphabetic": "{0.}.isalpha()", "is_numeric": "{0.}.isdigit()", "is_ascii_digit": "{0.}.isdigit()", "is_digit": "{0.}.isdigit()", "is_alphanumeric": "{0.}.isalnum()", "is_ascii_alphanumeric": "{0.}.isalnum()", "is_whitespace": "{0.}.isspace()", "is_ascii_whitespace": "{0.}.isspace()", "is_uppercase": "{0.}.isupper()",
    "is_lowercase": "{0.}.islower()", "is_ascii_uppercase": "{0.}.isupper()", "is_ascii_lowercase": "{0.}.islower()", "eq_ignore_ascii_case": "={0.}.lower() == {1.}.lower()", "abs": "abs({0})", "powi": "**{0.} ** {1.}", "powf": "**{0.} ** {1.}", "pow": "**{0.} ** {1.}", "sqrt": "math.sqrt({0})", "floor": "math.floor({0})", "ceil": "math.ceil({0})",
    "round": "round({0})", "trunc": "math.trunc({0})", "sin": "math.sin({0})", "cos": "math.cos({0})", "tan": "math.tan({0})", "tanh": "math.tanh({0})", "exp": "math.exp({0})", "ln": "math.log({0})", "log2": "math.log2({0})", "log10": "math.log10({0})", "atan2": "math.atan2({0}, {1})", "hypot": "math.hypot({0}, {1})", "is_nan": "math.isnan({0})",
    "wrapping_add": "+{0+} + {1+}", "wrapping_sub": "+{0+} - {1+}", "wrapping_mul": "*{0*} * {1*}", "saturating_add": "+{0+} + {1+}", "saturating_sub": "max({0+} - {1+}, 0)", "saturating_mul": "*{0*} * {1*}", "checked_add": "+{0+} + {1+}", "checked_sub": "+{0+} - {1+}", "checked_mul": "*{0*} * {1*}", "rem_euclid": "*{0*} % {1*}", "div_ceil": "*-(-{0*} // {1*})",
    "clamp": "min(max({0}, {1}), {2})", "mul_add": "+{0*} * {1*} + {2+}", "elapsed": "+time.perf_counter() - {0+}", "as_secs_f64": "{0.}.total_seconds()", "as_secs": "int({0.}.total_seconds())", "as_millis": "int({0.}.total_seconds() * 1000)", "or_insert": "{0.}.or_insert({1})", "to_vec": "list({0})", "to_path_buf": "{0}", "is_file": "{0.}.is_file()",
    "recv": "{0.}.get()", "send": "{0.}.put({1})", "try_recv": "{0.}.get_nowait()", "file_name": "{0.}.name", "extension": "{0.}.suffix", "exists": "{0.}.exists()", "concat": '"".join({0})', "cmp": "compare({0}, {1})", "partial_cmp": "compare({0}, {1})", "total_cmp": "compare({0}, {1})", "is_dir": "{0.}.is_dir()", "with_extension": "{0.}.with_suffix({1})",
    "first": "next(iter({0}), None)", "last": "={0.}[-1] if {0} else None", "first_mut": "{0.}[0]", "last_mut": "{0.}[-1]", "remove_entry": "{0.}.pop({1})", "is_ok": "succeeds(lambda: {0})", "is_err": "fails(lambda: {0})", "ok": "or_none(lambda: {0})", "dedup": "remove_repeats({0})", "read_to_string": "{0.}.read()", "ok_or": "or_raise({0}, {1})", "is_finite": "math.isfinite({0})",
}
# methods that give back what they are called on, as far as Python is concerned
STAY = {"iter", "into_iter", "iter_mut", "by_ref", "copied", "cloned", "peekable", "fuse", "unwrap", "as_ref", "as_mut", "as_deref", "as_deref_mut", "as_str", "as_mut_str", "as_slice", "as_mut_slice", "borrow", "borrow_mut", "lock", "to_owned", "into", "try_into", "into_boxed_str",
        "into_inner", "into_boxed_slice", "deref", "as_path", "par_iter", "into_par_iter", "boxed", "unlock", "get_ref", "upgrade", "downgrade", "into_string", "as_os_str", "display", "into_response", "leak", "to_str", "to_string_lossy", "into_owned", "values_mut_ref", "into_iter_sorted"}
# after one of these there are many things, so .map() works on each of them. Without: .map() works on what may be missing.
MANY = {"iter", "into_iter", "iter_mut", "chars", "bytes", "lines", "split", "split_whitespace", "keys", "values", "values_mut", "into_values", "into_keys", "drain", "windows", "chunks", "chunks_exact", "char_indices", "args", "enumerate", "zip", "rev", "skip", "step_by", "chain",
        "flat_map", "par_iter", "into_par_iter", "splitn", "rsplit", "split_terminator", "matches", "find_iter", "captures_iter", "take_while", "skip_while", "cycle", "split_inclusive", "split_ascii_whitespace", "ancestors", "components", "read_dir", "iterdir", "args_os", "vars", "scan", "map_while", "tuple_windows", "sorted", "successors", "into_par_iter_mut"}
KEEPS_MANY = {"map", "filter", "filter_map", "take", "copied", "cloned", "peekable", "fuse", "by_ref", "inspect", "flatten", "boxed", "into_iter"}
ENDS = {"collect", "sum", "product", "count", "any", "all", "find", "find_map", "position", "fold", "max", "min", "max_by_key", "min_by_key", "max_by", "min_by", "last", "nth", "next", "unzip", "reduce", "join"}


@dataclass
class Flow:
    """`elt for target in it if conds`, or only `it` while nobody has asked for a name."""
    it: str
    target: str = ""
    elt: str = ""
    conds: list = field(default_factory=list)
    pair: Optional[tuple] = None                 # (key, value), when every element is written as those two

    def inside(self) -> str:
        if not self.target:
            return self.it
        e = self.elt or (f"({self.target})" if "," in self.target else self.target)
        return f"{e} for {self.target} in {self.it}" + "".join(f" if {c}" for c in self.conds)

    def text(self) -> str:
        return f"({self.inside()})" if self.target else self.it


class RustPrinter(GoPrinter):
    wait = "await "

    def __init__(self, lang):
        super().__init__(lang)
        self.kinds: dict = {}                    # variable -> its type in Python, when that is known
        self.want, self.ret = "", ""             # the Rust type a value is about to become; what this function gives back
        self.notes: list = []                    # said in a comment at the end of the line
        self.guards: list = []

    def emit(self, text, span):
        notes, self.notes = list(dict.fromkeys(self.notes)), []
        if notes and "\n" not in text:
            text += "  # " + "; ".join(notes)
        super().emit(text, span)

    def r(self, x) -> tuple:
        m = getattr(self, "x_" + type(x).__name__, None)
        return m(x) if m else (self.e(x), 0)

    # ------------------------------------------------------------------- types

    def t(self, text):
        t = re.sub(r"^(?:&\s*|'\w+\s+|(?:mut|dyn|impl|unsafe|\*const|\*mut)\s+|for\s*<[^>]*>\s*)+", "", (text or "").strip()).strip()
        if not t or len(t) > 160:
            return ""
        if t in BASIC:
            return BASIC[t]
        if t[0] == "(" and t[-1] == ")":
            parts = [self.t(p) or "Any" for p in commas(t[1:-1])]
            return f"tuple[{', '.join(parts)}]" if len(parts) > 1 or t[:-1].rstrip().endswith(",") else parts[0] if parts else "None"
        if t[0] == "[" and t[-1] == "]":
            inner = re.split(r";(?=[^;]*$)", t[1:-1])[0].strip()
            return "bytes" if inner == "u8" else f"list[{self.t(inner) or 'Any'}]"
        if re.match(r"(?:\w+::)*(?:Fn|FnMut|FnOnce|fn)\s*\(|extern\b", t):
            return "Callable"
        t = outer_plus(t)
        m = re.fullmatch(r"([\w:]+?)(?:::)?\s*<(.*)>", t, re.S)
        if not m:
            return (BASIC.get(t.split("::")[-1]) or self.path(t)) if re.fullmatch(r"[\w:]+", t) else ""
        leaf, args = m[1].split("::")[-1], [a for a in commas(m[2]) if a[:1] != "'"]
        inner = [self.t(re.sub(r"^\w+\s*=\s*", "", a)) or "Any" for a in args]
        if not inner:
            return self.t(m[1])
        if leaf == "Option":
            return inner[0] if inner[0].endswith("None") else inner[0] + " | None"
        if leaf in WRAPS:
            return inner[0]
        if leaf == "Vec" and args[0] == "u8":
            return "bytearray"
        if leaf in LISTS:
            return f"{LISTS[leaf]}[{', '.join(inner[:2 if LISTS[leaf] == 'dict' else 1])}]"
        return f"{self.path(m[1])}[{', '.join(inner)}]"

    @staticmethod
    def path(t) -> str:
        parts = [p for p in t.split("::") if p]
        while len(parts) > 1 and parts[0] in ("crate", "super", "self", "Self"):
            parts = parts[1:]
        return ".".join(name_(p) for p in parts)

    def returns(self, fn):
        return self.t(fn.returns)

    def start(self, py, in_class=False) -> str:
        """What `Default` gives for a type."""
        head = re.sub(r"\[.*", "", py, flags=re.S)
        if not py or py.endswith("None") or py == "Any":
            return "None"
        got = EMPTY.get(head)
        if in_class and head not in ("str", "int", "float", "bool", "bytes"):
            return f"field(default_factory={head})"
        return got or f"{head}()"

    # -------------------------------------------------------------- statements

    def s_Class(self, c):
        methods = self.extra.get(c.name, [])
        if c.kind == "type" and not methods:
            t = (self.t(c.bases[0].id) or ident(c.bases[0].id)) if c.bases and isinstance(c.bases[0], ir.Name) else self.e(c.bases[0]) if c.bases else ""
            return self.emit(f"{name_(c.name)} = {t or 'Any'}", c.span)
        own = [m for m in c.body if isinstance(m, ir.Assign) and m.value is None]
        more = [m for m in c.body if isinstance(m, ir.Assign) and m.value is not None]
        derived = {ir.dotted(a) for d in c.decorators if isinstance(d, ir.Call) and ir.dotted(d.fn) == "derive" for a in d.args}
        loose = c.kind == "struct" and bool(own) and all(m.targets[0].id.isdigit() for m in own)
        plain = c.kind == "enum" and not any(m.type for m in own)
        bases = [self.e(b) for b in c.bases] if c.kind == "interface" else []
        bases += ["Protocol"] if c.kind == "interface" else ["NamedTuple"] if loose else ["Enum"] if plain and own else []
        if c.kind == "struct" and own and not loose:
            self.head("@dataclass", c.span)
        self.head(f"class {name_(c.name)}{'(' + ', '.join(bases) + ')' if bases else ''}:" + ("  # always one of these" if c.kind == "enum" and not plain else ""), c.span)
        self.indent += 1
        n = len(self.lines)
        if c.doc:
            self.docstring(c.doc, c.span)
        if c.kind == "enum":
            for m in c.body:
                if isinstance(m, ir.Assign) and (m.value is None or plain and not m.type):
                    self.variant(m, plain)
            more = [] if plain else more
        else:
            for i, m in enumerate(own):
                typ = self.t(m.type) or "Any"
                nm = (PLACES[i] if i < len(PLACES) else f"place_{i + 1}") if loose and len(own) > 1 else "value" if loose else name_(m.targets[0].id)
                self.emit(f"{nm}: {typ}" + (f" = {self.start(typ, True)}" if "Default" in derived else ""), m.span)
        for m in more:
            typ = self.t(m.type)
            self.emit(f"{name_(m.targets[0].id)}{': ClassVar[' + typ + ']' if typ else ''} = {self.e(m.value)}", m.span)
        for m in c.body:
            if isinstance(m, ir.Function):               # what a trait asks for, and what it brings along
                if len(self.lines) > n and m.body:
                    self.lines.append(("", m.span[0], m.span[0]))
                if m.body:
                    self.function(m, m.role != "static")
                    continue
                ps = self.params(replace(m, params=numbered([p for p in m.params if p.kind != "self"])))
                ret = self.returns(m)
                if m.role == "static":
                    self.head("@staticmethod", m.span)
                self.emit(f"{'async ' if m.is_async else ''}def {name_(m.name)}({', '.join((['self'] if m.role != 'static' else []) + ps)}){' -> ' + ret if ret else ''}: ...", m.span)
        for f in methods:
            if len(self.lines) > n:
                self.lines.append(("", f.span[0], f.span[0]))
            self.function(f, True)
        if len(self.lines) == n:
            self.emit("pass", c.span)
        self.indent -= 1

    def variant(self, m, plain):
        nm, t = name_(m.targets[0].id), re.sub(r"#\[[^\]]*\]\s*|//[^\n]*\n", "", m.type).strip()
        if not t:
            return self.emit(f"{nm} = {self.e(m.value) if m.value is not None else 'auto()' if plain else quote(nm)}", m.span)
        parts = commas(t[1:-1])
        self.head("@dataclass", m.span)
        self.head(f"class {nm}:", m.span)
        self.indent += 1
        for i, p in enumerate(parts):
            f = re.match(r"(?:pub(?:\([^)]*\))?\s+)?(?:r#)?(\w+)\s*:(?!:)\s*(.*)", p, re.S) if t[0] == "{" else None
            self.emit(f"{name_(f[1]) if f else 'value' if len(parts) == 1 else PLACES[i % 8]}: {self.t(f[2] if f else p) or 'Any'}", m.span)
        if not parts:
            self.emit("pass", m.span)
        self.indent -= 1

    def function(self, fn, method=False, name=""):
        if fn.name[-1:] == "!":
            return self.emit(f"# {fn.name} is a macro: it writes code while the program is being built", (*fn.span[:2], fn.span[0], 0))
        saved = self.kinds, self.ret, self.want
        self.kinds = {**self.kinds, **{p.target.id: self.t(p.type) for p in fn.params if isinstance(p.target, ir.Name)}}
        self.ret, self.want = fn.returns, ""
        if fn.role == "static" or fn.owner and not any(p.kind == "self" for p in fn.params):
            method = False
        if not fn.is_async and any(isinstance(n, ir.Await) for n in ir.walk(fn.body, into_functions=False)):
            fn = replace(fn, is_async=True)              # the body is a stream! { } or similar, which Python writes as an async function
        web = [d for d in fn.decorators if isinstance(d, ir.Call) and d.args and isinstance(d.args[0], ir.Const) and d.args[0].type == "str"]
        super().function(replace(fn, decorators=web, name=name_(fn.name) if fn.name != "->" else fn.name), method, name)
        self.kinds, self.ret, self.want = saved

    def wanted(self, x, typ, prec=0) -> str:
        saved, self.want = self.want, typ
        t = self.e(x, prec)
        self.want = saved
        return t

    def s_Assign(self, s):
        t, v = s.targets[0], s.value
        if isinstance(t, ir.Name) and s.decl:
            typ = self.t(s.type) or self.kind(v)
            self.kinds[t.id] = typ
        if v is None:                                    # `let x;` and then a match that fills it
            typ = self.t(s.type)
            return self.emit(f"{self.e(t)}: {typ}", s.span) if typ and isinstance(t, ir.Name) else None
        if isinstance(t, ir.DictPat):
            return self.unpack(t, s)
        bv = bare(v)
        if isinstance(t, ir.TupleLit) and len(t.items) == 2 and isinstance(bv, ir.Call) and re.search(r"(^|\.)(channel|unbounded_channel|sync_channel|unbounded|bounded)$", ir.dotted(bv.fn)):
            return self.emit(f"{' = '.join(self.e(x) for x in t.items)} = Queue({self.e(bv.args[0]) if bv.args else ''})", s.span)
        if isinstance(t, (ir.Unary, ir.Call)):
            return self.into_what(t, s)
        val = self.wanted(v, s.type, P_TERNARY if isinstance(v, ir.Lambda) else 0)
        if isinstance(v, ir.TupleLit):
            val = ", ".join(self.e(x, P_TERNARY) for x in v.items) + ("," if len(v.items) == 1 else "")
        self.emit(f"{', '.join(self.e(x, P_TERNARY) for x in t.items) if isinstance(t, ir.TupleLit) else self.e(t)} {s.op} {val}", s.span)

    def into_what(self, t, s):
        """*count += 1, *map.entry(k).or_insert(0) += 1, *xs.last_mut().unwrap() = 3"""
        x, v = bare(t), s.value
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name in ("or_insert", "or_default") and isinstance(x.fn.obj, ir.Call) and isinstance(x.fn.obj.fn, ir.Attr) and x.fn.obj.fn.name == "entry" and x.fn.obj.args:
            m, k = self.e(x.fn.obj.fn.obj, P_POST), self.e(x.fn.obj.args[0])
            if s.op != "=":
                zero = self.e(x.args[0]) if x.args else "0"
                return self.emit(f"{m}[{k}] = {m}.get({k}, {zero}) {s.op[:-1]} {self.e(v, P_MUL)}", s.span)
            return self.emit(f"{m}[{k}] = {self.e(v)}", s.span)
        left = self.spot(x)
        if isinstance(x, ir.Name) and x.id != "self":
            self.notes.append(f"written to what {left} points at, so the owner sees it too")
        try:
            ast.parse(f"{left} {s.op} 0")
        except SyntaxError:
            return self.emit(f"write_to({left}, {self.e(v)})", s.span)
        self.emit(f"{left} {s.op} {self.e(v)}", s.span)

    def spot(self, x) -> str:
        """The place an expression names: xs.get_mut(i).unwrap() is xs[i]."""
        x = bare(x)
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr):
            n, o = x.fn.name, x.fn.obj
            if n in STAY | {"expect"}:
                return self.spot(o)
            if n in ("get_mut", "get", "entry", "index_mut") and x.args:
                return f"{self.e(o, P_POST)}[{self.e(x.args[0])}]"
            if n in ("last_mut", "back_mut"):
                return f"{self.e(o, P_POST)}[-1]"
            if n in ("first_mut", "front_mut"):
                return f"{self.e(o, P_POST)}[0]"
        return self.e(x)

    def s_Return(self, s):
        x = s.x
        m = x.args[0] if isinstance(x, ir.Call) and isinstance(x.fn, ir.Name) and x.fn.id.endswith("!") and len(x.args) == 1 else x
        if isinstance(m, ir.Raw) and m.parts and isinstance(m.parts[0], STEPS) and any(isinstance(n, ir.Yield) for n in ir.walk(m.parts, into_functions=False)):
            self.emit(f"# {x.fn.id if m is not x else 'this'} makes a stream: each `yield` hands out the next item", (s.span[0], 0, s.span[0], 0))
            return self.stmts(m.parts)                    # stream! { ... yield x ... } is what Python calls a generator
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Name) and len(x.args) == 1:
            if x.fn.id == "Ok":
                if isinstance(x.args[0], ir.Const) and x.args[0].type == "unit":
                    return self.emit("return", s.span)
                x = x.args[0]
            elif x.fn.id == "Err":
                return self.emit(f"raise {self.error(x.args[0])}", s.span)
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Name) and x.fn.id == "bail!":
            return self.emit(f"raise Exception({', '.join(self.e(a) for a in x.args)})", s.span)
        if x is None:
            return self.emit("return", s.span)
        if isinstance(x, ir.TupleLit):
            return self.emit(f"return {', '.join(self.e(i, P_TERNARY) for i in x.items)}", s.span)
        self.emit(f"return {self.wanted(x, self.ret)}", s.span)

    def error(self, x) -> str:
        x = bare(x)
        while isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name in ("into", "to_string", "to_owned", "context") and not x.args:
            x = x.fn.obj
        t = self.e(x)
        return f"Exception({t})" if isinstance(x, (ir.Const, ir.Template)) or t.startswith("str(") or self.kind(x) == "str" else t

    def s_Raise(self, s):
        x = s.x
        d, a = ir.dotted(x.fn), x.args
        if d in ("todo!", "unimplemented!"):
            return self.emit(f"raise NotImplementedError{'(' + self.e(a[0]) + ')' if a else ''}", s.span)
        said = ", ".join(self.e(i) for i in a) or ('"this cannot happen"' if d == "unreachable!" else "")
        self.emit(f"raise {'AssertionError' if d == 'unreachable!' else 'Exception'}({said})", s.span)

    # `if let`, `while let` and `match`

    def opened(self, m):
        """if let P = x  ->  (the test, steps that take the parts out), or None when Python needs `match` or `try` for it"""
        p = m.pattern
        x = bare(m.x)
        if leaf(p) == "Some" and isinstance(p, ir.Call) and len(p.args) == 1 and isinstance(p.args[0], ir.TupleLit) and always(p.args[0]) \
                and isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name in ("split_once", "rsplit_once") and len(x.args) == 1:
            sep = self.e(x.args[0], P_CMP + 1)             # if let Some((k, v)) = line.split_once('=')
            return f"{sep} in {self.e(x.fn.obj, P_CMP + 1)}", [ir.Assign(p.span, [p.args[0]], m.x, decl="let")]
        if leaf(p) == "Some" and isinstance(p, ir.Call) and len(p.args) == 1 and m.binds:
            a, v = p.args[0], self.e(m.x, P_TERNARY)
            if isinstance(a, ir.Name) and a in m.binds:
                self.locals.add(a.id)
                return (f"{ident(a.id)} is not None" if v == ident(a.id) else f"({ident(a.id)} := {v}) is not None"), []
            if always(a):
                return f"(found := {v}) is not None", [ir.Assign(a.span, [a], ir.Name(a.span, "found"), decl="let")]
            return None
        if m.binds or leaf(p) in ("Ok", "Err"):
            return None
        return self.x_Match(m)[0], []

    def quiet(self, f) -> bool:
        """Can this be written without a helper function in front? Between `if` and `elif` there is no room for one."""
        saved = self.hoisted, dict(self.fnames), list(self.notes), self.after
        self.hoisted, self.after = [], []
        got = f()
        fine = got is not None and not self.hoisted and not self.after
        self.hoisted, self.fnames, self.notes, self.after = saved
        return fine

    def s_If(self, s, kw="if"):
        t = s.test
        if isinstance(t, ir.Unary) and t.op == "not" and isinstance(t.x, ir.Match):
            return self.let_else(t.x, s.body, s.span)
        got = self.opened(t) if isinstance(t, ir.Match) else (self.e(t), [])
        if got is None:
            how = leaf(t.pattern)
            a = t.pattern.args[0] if isinstance(t.pattern, ir.Call) and t.pattern.args else None
            if how == "Ok" and a is not None and always(a):
                return self.tried(t.x, s.span, a, s.body, s.orelse)
            if how == "Err" and isinstance(a, ir.Name):
                return self.tried(t.x, s.span, None, s.orelse, s.body, a.id)
            rest = [ir.Case(s.orelse[0].span, [], s.orelse)] if s.orelse else []
            return self.cases(t.x, [ir.Case(s.span, [t.pattern], s.body, None, t.binds), *rest], s.span)
        test, first = got
        self.head(f"{kw} {test}:", s.span)
        self.block([*first, *s.body], s.span)
        nxt = s.orelse[0] if len(s.orelse) == 1 and isinstance(s.orelse[0], ir.If) else None
        if nxt is not None and not (isinstance(nxt.test, ir.Unary) and nxt.test.op == "not" and isinstance(nxt.test.x, ir.Match)) and self.quiet(lambda: self.opened(nxt.test) if isinstance(nxt.test, ir.Match) else self.e(nxt.test)):
            self.s_If(nxt, "elif")
        elif s.orelse:
            self.head("else:", s.orelse[0].span)
            self.block(s.orelse)

    def let_else(self, m, body, span):
        p, line = m.pattern, (span[0], 0, span[0], 0)
        a = p.args[0] if isinstance(p, ir.Call) and len(p.args) == 1 else None
        if leaf(p) == "Some" and a is not None and always(a):
            nm = self.e(a) if isinstance(a, ir.Name) else "found"
            self.emit(f"{nm} = {self.e(m.x)}", line)
            self.head(f"if {nm} is None:", span)
            self.block(body, span)
            return None if isinstance(a, ir.Name) else self.emit(f"{self.e(a)} = found", line)
        if leaf(p) == "Ok" and a is not None and always(a):
            return self.tried(m.x, span, a, [], body)
        self.cases(m.x, [ir.Case(span, [p], [], None, m.binds), ir.Case(span, [], body)], span)

    def tried(self, x, span, to, fine, bad, name=""):
        """A Result that is looked at is an exception that is caught."""
        self.head("try:", span)
        self.indent += 1
        t = self.e(to) if to is not None and not (isinstance(to, ir.Const) or isinstance(to, ir.Name) and to.id == "_") else ""
        self.emit(f"{t} = {self.e(x)}" if t else self.e(x), (span[0], 0, span[0], 0))
        self.indent -= 1
        self.head(f"except Exception{' as ' + ident(name) if name and name != '_' else ''}:", bad[0].span if bad else span)
        self.block(bad, span)
        if fine:
            self.head("else:", fine[0].span)
            self.block(fine, span)

    def s_Loop(self, s):
        m = s.test if s.kind == "while" and isinstance(s.test, ir.Match) else None
        if m is None:
            if isinstance(s.target, ir.DictPat):
                self.around.append(s.label)
                Printer.s_Loop(self, s)
                self.around.pop()
                return None
            return super().s_Loop(s)
        self.around.append(s.label)
        p, x = m.pattern, bare(m.x)
        a = p.args[0] if leaf(p) == "Some" and isinstance(p, ir.Call) and len(p.args) == 1 else None
        step = x.fn.name if isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and not x.args else ""
        if a is not None and always(a) and step == "next":
            self.head(f"for {self.e(a)} in {self.e(x.fn.obj)}:", s.span)
            self.block(s.body, s.span)
        elif a is not None and always(a) and step in ("pop", "pop_front", "pop_back") and ir.dotted(x.fn.obj):
            self.head(f"while {self.e(x.fn.obj)}:", s.span)
            self.block([ir.Assign((*s.span[:2], s.span[0], 999), [a], x, decl="let"), *s.body], s.span)
        elif self.quiet(lambda: self.opened(m)):
            test, first = self.opened(m)
            self.head(f"while {test}:", s.span)
            self.block([*first, *s.body], s.span)
        else:
            self.head("while True:", s.span)
            line = (*s.span[:2], s.span[0], 999)
            self.block([ir.If(line, ir.Unary(line, "not", m), [ir.Jump(line, "break")], []), *s.body], s.span)
        self.around.pop()

    def s_Switch(self, s):
        if s.subject is None:                            # tokio::select!
            return super().s_Switch(s)
        if self.compared(s) or self.looked_into(s):
            return
        self.cases(s.subject, s.cases, s.span)

    def compared(self, s) -> bool:
        """match a.cmp(&b) { Less => ..., Greater => ..., Equal => ... }"""
        x = bare(s.subject)
        names = [leaf(c.tests[0]) if len(c.tests) == 1 else "" if c.tests else "Equal" for c in s.cases]
        if not (isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name == "cmp" and len(x.args) == 1) or any(n not in ("Less", "Greater", "Equal") for n in names) or any(c.guard for c in s.cases):
            return False
        a, b = self.e(x.fn.obj, P_CMP + 1), self.e(x.args[0], P_CMP + 1)
        for i, (n, c) in enumerate(zip(names, s.cases)):
            last = i == len(names) - 1 and i > 0
            self.head("else:" if last else f"{'elif' if i else 'if'} {a} { {'Less': '<', 'Greater': '>', 'Equal': '=='}[n]} {b}:", c.span)
            self.block(c.body, c.span)
        return True

    def looked_into(self, s) -> bool:
        """match with two arms: Some and None, or Ok and Err"""
        cs = s.cases
        if len(cs) != 2 or any(c.guard is not None or len(c.tests) > 1 for c in cs):
            return False
        names = [leaf(c.tests[0]) if c.tests else "" for c in cs]
        i = next((i for i, n in enumerate(names) if n in ("Some", "Ok")), None)
        if i is None or not isinstance(cs[i].tests[0], ir.Call) or len(cs[i].tests[0].args) != 1:
            return False
        good, bad, a = cs[i], cs[1 - i], cs[i].tests[0].args[0]
        if not (always(a) or names[i] == "Ok" and isinstance(a, ir.Const) and a.type == "unit"):
            return False
        one = good.body[0] if len(good.body) == 1 else None
        same = isinstance(one, ir.Assign) and isinstance(one.value, ir.Name) and isinstance(a, ir.Name) and one.value.id == a.id and one.op == "=" and isinstance(one.targets[0], ir.Name)
        if names[i] == "Some" and names[1 - i] in ("None", "_", ""):
            if same:                                     # let x = match find() { Some(y) => y, None => return }
                to = self.e(one.targets[0])
                self.emit(f"{to} = {self.e(s.subject)}", (s.span[0], 0, s.span[0], 0))
                self.head(f"if {to} is None:", bad.span)
                self.block(bad.body, bad.span)
                return True
            test, first = self.opened(ir.Match(s.span, good.tests[0], s.subject, good.binds))
            if i:
                test = re.sub(r" is not None$", " is None", test)
            self.head(f"if {test}:", s.span)
            self.block(bad.body if i else [*first, *good.body], cs[0].span)
            self.head("else:", cs[1].span)
            self.block([*first, *good.body] if i else bad.body, cs[1].span)
            return True
        if names[i] == "Ok" and (names[1 - i] == "" or names[1 - i] == "Err" and isinstance(bad.tests[0], ir.Call) and isinstance(bad.tests[0].args[0], ir.Name)):
            self.tried(s.subject, s.span, one.targets[0] if same else a, [] if same else good.body, bad.body, bad.tests[0].args[0].id if bad.tests else "")
            return True
        return False

    def cases(self, subject, cases, span):
        what, heads, none = self.e(subject), [], False
        for c in cases:
            self.guards = []
            if len(c.tests) > 1 and any(spanning(t) for t in c.tests) and all(isinstance(t, (ir.Const, ir.Attr)) or spanning(t) for t in c.tests):
                n = self.spare()
                text, self.guards = n, [" or ".join(self.holds(t, n) for t in c.tests)]
            else:
                text = " | ".join(self.pat(t, none) for t in c.tests) or "_"
            none = none or any(leaf(t) == "None" for t in c.tests) and c.guard is None
            g = self.guards + ([self.e(c.guard, P_NOT)] if c.guard is not None else [])
            heads.append(f"case {text}" + ("" if not g else f" if {g[0]}" if len(g) == 1 else f" if {' and '.join(f'({x})' if ' or ' in x else x for x in g)}") + ":")
        self.head(f"match {what}:", span)
        self.indent += 1
        for h, c in zip(heads, cases):
            self.head(h, c.span)
            self.block(c.body, c.span)
        self.indent -= 1

    def spare(self) -> str:
        n = next(n for n in ("n", "n2", "n3", "n4", "n5", "n6", "n7", "n8", "n9", "n10", "n_") if n not in self.locals)
        self.locals.add(n)
        return n

    def pat(self, p, none=False) -> str:
        """A pattern as Python writes it. What has no place in a pattern goes to `guards`."""
        if isinstance(p, ir.Name):
            if p.id in ("_", "None"):
                return p.id
            if p.id[:1].islower() or p.id[:1] == "_":
                self.locals.add(p.id)
                return ident(p.id)
            if not p.id.isupper():
                return f"{name_(p.id)}()"
        if isinstance(p, ir.Const) and p.type not in ("byte", "unit"):
            return self.e(p)
        if isinstance(p, ir.Const) and p.type == "unit":
            return "None"
        if isinstance(p, ir.Attr) and re.fullmatch(r"\w+(\.\w+)+", self.e(p)):
            return self.e(p)
        if isinstance(p, ir.Call):
            if leaf(p) == "Some" and len(p.args) == 1:
                t = self.pat(p.args[0])
                if not none and (t == "_" or t.isidentifier() and t != "None"):
                    t = self.spare() if t == "_" else t
                    self.guards.append(f"{t} is not None")
                return t
            args = [self.pat(a) for a in p.args if not isinstance(a, ir.Spread)] + [f"{ident(k)}={self.pat(v)}" for k, v in p.kwargs if k]
            return f"{self.e(p.fn)}({', '.join(args)})"
        if isinstance(p, ir.TupleLit):
            return "(" + ", ".join(self.pat(x) for x in p.items) + ("," if len(p.items) == 1 else "") + ")"
        if isinstance(p, ir.ListLit):
            return "[" + ", ".join(self.pat(x) for x in p.items) + "]"
        if isinstance(p, ir.Spread):
            return "*" + (self.pat(p.x) if isinstance(p.x, ir.Name) else "_")
        if isinstance(p, ir.Binary) and p.op == "or":
            return f"({self.pat(p.left)} | {self.pat(p.right)})".replace("((", "(", 1).replace(") |", " |", 1) if isinstance(p.left, ir.Binary) and p.left.op == "or" else f"({self.pat(p.left)} | {self.pat(p.right)})"
        if isinstance(p, ir.Binary) and p.op == "as":
            n = self.pat(p.right)
            if spanning(p.left):
                self.guards.append(self.holds(p.left, n))
                return n
            t = self.pat(p.left)
            return n if t == "_" else f"{t} as {n}"
        if isinstance(p, ir.Unary) and p.op in ("&", "&mut", "*"):
            return self.pat(p.x)
        if isinstance(p, ir.Unary) and p.op == "-":
            return self.e(p)
        if p is None or isinstance(p, ir.Raw):
            return "_"
        n = self.spare()
        self.guards.append(self.holds(p, n))
        return n

    def holds(self, p, v) -> str:
        """The condition for a number, a range or a constant."""
        if isinstance(p, ir.Binary) and p.op in ("..", "..="):
            return f"{self.e(p.left, P_CMP + 1)} <= {v} {'<' if p.op == '..' else '<='} {self.e(p.right, P_CMP + 1)}"
        if isinstance(p, ir.Slice):
            return " and ".join(([f"{v} >= {self.e(p.lo, P_CMP + 1)}"] if p.lo is not None else []) + ([f"{v} < {self.e(p.hi, P_CMP + 1)}"] if p.hi is not None else [])) or "True"
        return f"{v} == {self.e(p, P_CMP + 1)}"

    def x_Match(self, m):
        p, x = m.pattern, m.x
        v = self.e(x, P_CMP + 1)
        if leaf(p) == "None" and isinstance(p, ir.Name):
            return f"{v} is None", P_CMP
        if leaf(p) == "Some" and isinstance(p, ir.Call) and len(p.args) == 1 and isinstance(p.args[0], ir.Name):
            a = p.args[0]
            if a.id == "_":
                return f"{v} is not None", P_CMP
            if a in m.binds:
                return self.opened(m)[0], P_CMP
        alts = flat_or(p)
        if not m.binds:
            if all(isinstance(a, (ir.Const, ir.Attr)) for a in alts):
                return (f"{v} == {self.e(alts[0], P_CMP + 1)}" if len(alts) == 1 else f"{v} in ({', '.join(self.e(a) for a in alts)})"), P_CMP
            if all(isinstance(a, (ir.Const, ir.Attr)) or spanning(a) for a in alts):
                return " or ".join(self.holds(a, v) for a in alts), P_CMP if len(alts) == 1 else P_OR
            if all(isinstance(a, ir.Call) and leaf(a) not in ("Some", "Ok", "Err") and not any(isinstance(y, ir.Const) for y in ir.walk([*a.args, *(w for _, w in a.kwargs)])) for a in alts):
                return f"isinstance({self.e(x)}, {' | '.join(self.e(a.fn) for a in alts)})", P_POST
            if leaf(p) in ("Ok", "Err") and isinstance(p, ir.Call) and len(p.args) == 1 and isinstance(p.args[0], ir.Name):
                return f"{'succeeds' if leaf(p) == 'Ok' else 'fails'}(lambda: {self.e(x)})", P_POST
        saved, self.guards = self.guards, []
        t = " | ".join(self.pat(a) for a in alts)
        t += f" if {' and '.join(self.guards)}" if self.guards else ""
        self.guards = saved
        return f"matches({self.e(x)}, {quote(t)})", P_POST

    # ------------------------------------------------------- calls as statements

    def s_ExprStmt(self, s):
        x = bare(s.x)
        x = x.x if isinstance(x, ir.Await) else x
        if isinstance(x, ir.Raw) and x.parts and isinstance(x.parts[0], STEPS):
            return self.stmts(x.parts)
        if isinstance(x, ir.Call) and not x.is_new:
            d, a = two(x.fn), x.args
            if isinstance(x.fn, ir.Name) and x.fn.id == "drop" and len(a) == 1 and isinstance(bare(a[0]), (ir.Name, ir.Attr, ir.Index)):
                return self.emit(f"del {self.e(a[0])}", s.span)
            if d == "mem.swap" and len(a) == 2:
                p, q = self.spot(a[0]), self.spot(a[1])
                return self.emit(f"{p}, {q} = {q}, {p}", s.span)
            if isinstance(x.fn, ir.Attr) and self.doing(x.fn.name, x.fn.obj, a, s):
                return None
            if isinstance(x.fn, ir.Name) and x.fn.id in ("Ok", "Some") and len(a) == 1 and isinstance(a[0], ir.Const):
                return None
        if isinstance(x, ir.Const) and x.type == "unit":
            return None
        self.emit(self.e(s.x), s.span)

    def doing(self, n, o, a, s) -> bool:
        """Methods that change something and have their own statement in Python."""
        if n in ("unwrap", "expect") and isinstance(bare(o), ir.Call) and not isinstance(o, ir.Await):      # tx.send(x).unwrap();
            self.s_ExprStmt(ir.ExprStmt(s.span, o))
            return True
        out = ""
        if n == "for_each" and len(a) == 1 and isinstance(a[0], ir.Lambda) and len(a[0].fn.params) == 1:
            f = a[0].fn
            self.head(f"for {self.e(f.params[0].target)} in {self.flow(o).text()}:", s.span)
            self.block(returns_go_on(f.body), s.span)
            return True
        if n == "push_str" and len(a) == 1:
            out = f"{self.spot(o)} += {self.e(a[0])}"
        elif n == "push" and len(a) == 1 and (isinstance(a[0], ir.Const) and a[0].type == "char" or self.kind(o) == "str"):
            out = f"{self.spot(o)} += {self.e(a[0])}"
        elif n == "insert" and len(a) == 2:
            out = f"{self.e(o, P_POST)}.insert({self.e(a[0])}, {self.e(a[1])})" if self.kind(o).startswith(("list", "str")) else f"{self.e(o, P_POST)}[{self.e(a[0])}] = {self.e(a[1], P_TERNARY)}"
        elif n == "insert" and len(a) == 1:
            out = f"{self.e(o, P_POST)}.add({self.e(a[0])})"
        elif n == "remove" and len(a) == 1:
            out = f"{self.e(o, P_POST)}.pop({self.e(a[0])}{'' if self.kind(o).startswith('list') else ', None'})"
        elif n == "truncate" and len(a) == 1:
            out = f"del {self.e(o, P_POST)}[{self.e(a[0])}:]"
        elif n == "swap" and len(a) == 2:
            t, i, j = self.e(o, P_POST), self.e(a[0]), self.e(a[1])
            out = f"{t}[{i}], {t}[{j}] = {t}[{j}], {t}[{i}]"
        elif n == "retain" and len(a) == 1:
            f = self.applied(a[0], "")
            out = f and f"{self.spot(o)}[:] = [{f[0]} for {f[0]} in {self.e(o)} if {f[1]}]"
        elif n in ("sort", "sort_unstable") and not a:
            out = f"{self.spot(o)}.sort()"
        elif n in ("sort_by_key", "sort_unstable_by_key", "sort_by_cached_key") and len(a) == 1:
            out = f"{self.spot(o)}.sort(key={self.e(a[0])})"
        elif n in ("sort_by", "sort_unstable_by") and len(a) == 1:
            how = self.order(a[0])
            out = f"{self.spot(o)}.sort({how})"
        elif n == "read_line" and len(a) == 1:
            out = f"{self.spot(a[0])} = {'input()' if 'stdin' in self.e(o) else self.e(o, P_POST) + '.readline()'}"
        elif n == "set" and len(a) == 1 and ir.dotted(bare(o)):
            out = f"{self.e(o)} = {self.e(a[0])}"
        if out:
            self.emit(out, s.span)
        return bool(out)

    def order(self, f) -> str:
        """|a, b| b.age.cmp(&a.age)  ->  key=lambda b: b.age, reverse=True"""
        fn = f.fn if isinstance(f, ir.Lambda) else None
        x = bare(fn.body[0].x) if fn is not None and len(fn.body) == 1 and isinstance(fn.body[0], ir.Return) and len(fn.params) == 2 else None
        while isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name in ("unwrap", "expect", "unwrap_or"):
            x = bare(x.fn.obj)
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and x.fn.name in ("cmp", "partial_cmp", "total_cmp") and len(x.args) == 1 and all(isinstance(p.target, ir.Name) for p in fn.params):
            p, q = (p.name for p in fn.params)
            l, r = x.fn.obj, x.args[0]
            first = {n.id for n in ir.walk(l) if isinstance(n, ir.Name)} & {p, q}
            if first in ({p}, {q}):
                v, w = (p, q) if first == {p} else (q, p)
                lt, rt = self.e(l), self.e(renamed(r, {w: v}))
                if lt == rt:
                    return ", ".join(([] if lt == ident(v) else [f"key=lambda {ident(v)}: {lt}"]) + (["reverse=True"] if v == q else []))
        return f"key=cmp_to_key({self.e(f)})"

    def s_Import(self, s):
        head, *rest = s.module.split("::")
        names = [("*" if n == "*" else n if n in (a, "") else f"{n} as {a}") for n, a, _ in s.names]
        if head in ("std", "core", "alloc"):
            got = {n for n, _, _ in s.names}
            want = {"fs": "from pathlib import Path", "env": "import os, sys", "thread": "from threading import Thread", "process": "import sys", "mpsc": "from queue import Queue", "path": "from pathlib import Path",
                    "Duration": "from datetime import timedelta", "Instant": "import time", "VecDeque": "from collections import deque"}
            lines = list(dict.fromkeys(want[k] for k in want if k in got or k in rest))
            for ln in lines:
                self.emit(ln, s.span)
            return None
        if head == "self" and not rest and not names:    # mod x { ... }: what is in it comes right below
            return None
        if not s.names and s.whole:
            if head == "self":
                return self.emit(f"from . import {ident(s.whole)}", s.span)
            return self.emit(f"import {ident(head)}" + (f" as {ident(s.whole)}" if s.whole != head else ""), s.span)
        ups = 0
        parts = [head, *rest]
        while parts and parts[0] in ("crate", "self", "super"):
            ups += {"crate": 1, "self": 1, "super": 2 if not ups else 1}[parts[0]] if not (parts[0] == "crate" and ups) else 0
            parts = parts[1:]
        mod = "." * ups + ".".join(ident(p) for p in parts)
        if self.indent and "*" in names:
            return self.emit(f"# from here on, what is in {mod or 'this module'} can be named without `{parts[-1] if parts else mod}.` in front", s.span)
        if names:
            self.emit(f"from {mod or '.'} import {', '.join(ident(n) if n.isidentifier() else n for n in names)}", s.span)

    # ------------------------------------------------------------- expressions

    def x_Name(self, x):
        if x.id == "self" and x.id in self.me:
            return "self", P_POST
        if x.id == "None":
            return "None", P_POST
        if x.id not in self.locals and x.id in BASIC and x.id not in ("Error", "Result", "Value", "Any", "_"):
            return BASIC[x.id], P_POST
        return name_(x.id), P_POST

    def x_Const(self, x):
        if x.type == "byte":
            return f"ord({quote(str(x.value))})", P_POST
        if x.type == "type":
            return self.t(x.value) or "object", P_POST
        return Printer.x_Const(self, x)

    def x_Attr(self, x):
        d = two(x)
        m = re.fullmatch(r"([iu])(\d+|size)\.(MAX|MIN)", d)
        if m:
            bits = 64 if m[2] == "size" else int(m[2])
            return {"uMAX": (f"2**{bits} - 1", P_ADD), "uMIN": ("0", P_POST), "iMAX": (f"2**{bits - 1} - 1", P_ADD), "iMIN": (f"-2**{bits - 1}", P_UNARY)}[m[1] + m[3]]
        named = {"INFINITY": "math.inf", "NEG_INFINITY": "-math.inf", "NAN": "math.nan", "MAX": "sys.float_info.max", "MIN": "-sys.float_info.max", "EPSILON": "sys.float_info.epsilon"}
        if d[:4] in ("f64.", "f32.") and d[4:] in named:
            return named[d[4:]], P_UNARY
        if d.startswith("consts.") and d[7:].isupper():
            return f"math.{ {'PI': 'pi', 'E': 'e', 'TAU': 'tau'}.get(d[7:], d[7:])}", P_POST
        if isinstance(x.obj, ir.Name) and x.obj.id in ("crate", "super"):
            return name_(x.name), P_POST
        if x.name.isdigit():
            return f"{self.e(x.obj, P_POST)}[{x.name}]", P_POST
        return f"{self.e(x.obj, P_POST)}.{name_(x.name)}", P_POST

    def x_Unary(self, x):
        if x.op == "?" and re.match(r"(\w+::)*Option\s*<", self.ret or ""):
            self.notes.append("`?`: if this is None, the function gives back None right here")
        if x.op in ("&", "&mut", "*", "?"):
            return self.r(x.x)
        y = bare(x.x)
        if x.op == "not" and isinstance(y, ir.Call) and isinstance(y.fn, ir.Attr) and not y.args:
            o = self.e(y.fn.obj, P_CMP + 1)
            how = {"is_empty": (self.e(y.fn.obj), 0), "is_none": (f"{o} is not None", P_CMP), "is_some": (f"{o} is None", P_CMP)}.get(y.fn.name)
            if how:
                return (f"bool({how[0]})", P_POST) if y.fn.name == "is_empty" and self.want else how
        return Printer.x_Unary(self, x)

    def x_Binary(self, x):
        if x.op in ("..", "..="):
            lo, hi = self.e(x.left), self._shift(x.right, 1) if x.op == "..=" else self.e(x.right)
            return (f"range({hi})" if lo == "0" else f"range({lo}, {hi})"), P_POST
        if x.op in ("==", "!="):
            for p, q in ((x.left, x.right), (x.right, x.left)):
                if isinstance(bare(q), ir.Name) and bare(q).id == "None":
                    return f"{self.e(p, P_CMP + 1)} {'is' if x.op == '==' else 'is not'} None", P_CMP
        if x.op == "*" and isinstance(x.left, ir.ListLit) and len(x.left.items) == 1:
            i = x.left.items[0]
            if not isinstance(i, (ir.Const, ir.Name)) or self.kind(i):
                return f"[{self.e(i)} for _ in range({self.e(x.right)})]", P_POST
            return f"[{self.e(i)}] * {self.e(x.right, P_MUL + 1)}", P_MUL
        return super().x_Binary(x)

    def x_Slice(self, x):
        if x.step is None and x.hi is None and x.lo is not None and not self.__dict__.get("_index"):
            return f"count({self.e(x.lo)})", P_POST                       # for i in 0..
        return super().x_Slice(x)

    def x_Index(self, x):
        saved, self._index = self.__dict__.get("_index"), True
        out = super().x_Index(x)
        self._index = saved
        return out

    def x_TupleLit(self, x):
        if not x.items:
            return "()", P_POST
        if all(isinstance(i, (ir.Name, ir.Attr, ir.TupleLit, ir.Spread)) for i in x.items) and len(x.items) > 1:
            return ", ".join(self.e(i, P_TERNARY) for i in x.items), 0
        return self.seq(x.items, "(", ")"), P_POST

    def x_Cast(self, x):
        y = bare(x.x)
        if x.type.startswith("format"):
            return self.r(x.x)
        if isinstance(y, ir.Call) and isinstance(y.fn, ir.Attr) and y.fn.name in ("parse", "collect", "sum", "product", "into", "try_into", "json", "downcast_ref") and x.span == x.x.span:
            saved, self.want = self.want, x.type
            out = self.r(x.x)
            self.want = saved
            return out
        t = self.t(x.type)
        if x.type == "char":
            return f"chr({self.e(x.x)})", P_POST
        if t == "int" and (isinstance(y, ir.Const) and y.type in ("char", "byte") or self.kind(y) == "str"):
            return (self.r(y) if y.type == "byte" else (f"ord({self.e(y)})", P_POST)) if isinstance(y, ir.Const) else (f"ord({self.e(y)})", P_POST)
        if t == "int" and (isinstance(y, ir.Const) and y.type == "int" or self.kind(y) == "int" or isinstance(y, ir.Call) and isinstance(y.fn, ir.Attr) and y.fn.name in ("len", "count")):
            return self.r(x.x)
        return (f"{t}({self.e(x.x)})", P_POST) if t in ("int", "float") else self.r(x.x)

    def x_Raw(self, x):
        steps = [s for s in x.parts if isinstance(s, STEPS)]
        if not steps:
            return f"rust({quote(' '.join(x.text.split()))})", P_POST
        k = self.fnames["value"] = self.fnames.get("value", 0) + 1          # steps inside an expression: do them first, keep the result
        nm = "value" if k == 1 else f"value_{k}"
        saved, hoisted, after, notes = self.lines, self.hoisted, self.after, self.notes
        self.lines, self.hoisted, self.after, self.notes = [], [], [], []
        self.stmts(keep(steps, nm))
        self.flush()
        body, self.lines, self.after, self.notes = self.lines, saved, after, notes
        self.hoisted = hoisted + body
        return nm, P_POST

    def x_Lambda(self, x, name=""):
        if x.fn.role == "block":                         # async { ... }
            return Printer.x_Lambda(self, replace(x, fn=replace(x.fn, role="")), name or "task")[0] + "()", P_POST
        return super().x_Lambda(replace(x, fn=replace(x.fn, params=numbered(x.fn.params))), name)

    def kind(self, x) -> str:
        """The Python type of a value, when it is plain to see."""
        x = bare(x)
        if isinstance(x, ir.Name):
            return self.kinds.get(x.id, "")
        if isinstance(x, ir.Const):
            return {"str": "str", "char": "str", "int": "int", "float": "float", "bool": "bool", "byte": "int"}.get(x.type, "")
        if isinstance(x, ir.Template):
            return "str"
        if isinstance(x, ir.ListLit) or isinstance(x, ir.Binary) and x.op == "*" and isinstance(x.left, ir.ListLit):
            return "list"
        if isinstance(x, ir.Call) and not x.is_new:
            head, _, way = two(x.fn).partition(".")
            if way in ("new", "with_capacity", "from"):
                return "str" if head == "String" else LISTS.get(head, "")
            if isinstance(x.fn, ir.Attr) and x.fn.name in ("to_string", "trim", "to_lowercase", "to_uppercase"):
                return "str"
            if isinstance(x.fn, ir.Attr) and x.fn.name in ("len", "count"):
                return "int"
            if isinstance(x.fn, ir.Attr) and x.fn.name in STAY | {"expect", "clone"}:
                return self.kind(x.fn.obj)
        return self.t(x.type) if isinstance(x, ir.Cast) and not x.type.startswith("format") else ""

    # chains: xs.iter().filter(...).map(...)

    def many(self, x) -> bool:
        x = bare(x)
        if isinstance(x, ir.Binary) and x.op in ("..", "..=") or isinstance(x, (ir.Slice, ir.ListLit)):
            return True
        if isinstance(x, ir.Call):
            if isinstance(x.fn, ir.Attr):
                return x.fn.name in MANY or x.fn.name in KEEPS_MANY and self.many(x.fn.obj) or two(x.fn) in ("iter.repeat", "iter.once", "env.args", "fs.read_dir", "iter.from_fn")
            return False
        return isinstance(x, ir.Name) and self.kinds.get(x.id, "").startswith(("Iterator", "Iterable"))

    def applied(self, f, var):
        """(name, body) of a small function, for use inside a comprehension; None when the name that is there already does not fit."""
        fn = f.fn if isinstance(f, ir.Lambda) else None
        if fn is not None and len(fn.params) == 1 and len(fn.body) == 1 and isinstance(fn.body[0], ir.Return) and fn.body[0].x is not None and not fn.is_async:
            p, x = fn.params[0].target, fn.body[0].x
            if not always(p):
                return None
            if isinstance(p, ir.Name) and var and p.id != "_":
                if not var.isidentifier():
                    return None
                x = renamed(x, {p.id: var})
            elif var:
                return None
            self.locals |= {n.id for n in ir.target_names(p)}
            return var or self.e(p), self.e(x, P_TERNARY), x
        v = var or "x"
        if not v.isidentifier():
            return None
        self.locals.add(v)
        if fn is not None:
            nm = self.x_Lambda(f, "each_item")[0]
            return v, f"({nm})({v})" if nm.startswith("lambda") else f"{nm}({v})", None
        arg = ir.Name(f.span, v)
        if isinstance(f, ir.Attr) and isinstance(f.obj, ir.Name) and (f.obj.id in ("str", "char", "Option", "Result") or f.obj.id in ("String", "Vec", "Path", "f64", "f32", "u8") and f.name not in ("from", "new")):
            x = ir.Call(f.span, ir.Attr(f.span, arg, f.name), [], [])      # .map(str::trim)
        else:
            x = ir.Call(f.span, f, [arg], [])
        return v, self.e(x, P_TERNARY), x

    def on(self, o, f):
        """The flow of `o`, and what `f` makes of one of its things."""
        w = self.flow(o)
        if w.elt:
            w = Flow(w.text())
        got = self.applied(f, w.target)
        if got is None:
            w = Flow(w.text())
            got = self.applied(f, "")
        if got is None:
            return Flow(f"map({self.e(f)}, {w.it})"), None, None
        w.target = got[0]
        return w, got[1], got[2]

    def flow(self, x) -> Flow:
        x = bare(x)
        if not isinstance(x, ir.Call) or not isinstance(x.fn, ir.Attr) or not self.many(x):
            return Flow(self.e(x))
        n, o, a = x.fn.name, x.fn.obj, x.args
        if n in STAY and not a:
            return self.flow(o)
        if n in ("map", "filter", "filter_map", "flat_map", "inspect") and len(a) == 1:
            w, body, src = self.on(o, a[0])
            if body is None:
                return w
            if n == "filter":
                w.conds = [*w.conds, body]
            elif n == "map":
                w.elt = body
                if isinstance(src, ir.TupleLit) and len(src.items) == 2:
                    w.pair = tuple(self.e(i, P_TERNARY) for i in src.items)
            elif n == "filter_map":
                w.conds, w.elt = [*w.conds, f"(y := {body}) is not None"], "y"
            elif n == "flat_map":
                w = Flow(f"{w.it}{''.join(' if ' + c for c in w.conds)} for y in {body}", w.target, "y")
            return w
        w = self.flow(o) if n not in ("chars", "bytes", "lines", "keys", "values", "split") else None
        if n == "flatten" and not a:
            return Flow(f"{w.text()} for x in xs", "xs", "x")
        it = w.text() if w is not None else ""
        e = [self.e(i) for i in a]
        if n == "enumerate":
            return Flow(f"enumerate({it})")
        if n == "zip" and a:
            return Flow(f"zip({it}, {self.flow(a[0]).text()})")
        if n == "chain" and a:
            return Flow(f"chain({it}, {self.flow(a[0]).text()})")
        if n == "rev":
            return Flow(f"reversed({it})" if not w.target and not it.startswith(("zip(", "enumerate(", "chain(")) else f"reversed(list({w.inside()}))" if w.target else f"reversed(list({it}))")
        simple = w is not None and not w.target and re.fullmatch(r"[\w.]+(\[[^\[\]]*\])?", it)
        if n == "skip" and a:
            return Flow(f"{it}[{e[0]}:]" if simple else f"islice({it}, {e[0]}, None)")
        if n == "take" and a:
            return Flow(f"{it}[:{e[0]}]" if simple else f"islice({it}, {e[0]})")
        if n == "step_by" and a:
            m = re.fullmatch(r"range\((.*)\)", it)
            return Flow((f"range({m[1]}, {e[0]})" if ", " in m[1] else f"range(0, {m[1]}, {e[0]})") if m else f"{it}[::{e[0]}]" if simple else f"islice({it}, 0, None, {e[0]})")
        if n in ("take_while", "skip_while", "map_while") and a:
            return Flow(f"{ {'take_while': 'takewhile', 'skip_while': 'dropwhile', 'map_while': 'map_while'}[n]}({e[0]}, {it})")
        if n == "windows" and a:
            return Flow(f"pairwise({it})" if e[0] == "2" else f"windows({it}, {e[0]})")
        if n in ("chunks", "chunks_exact") and a:
            return Flow(f"batched({it}, {e[0]})")
        if n == "cycle":
            return Flow(f"cycle({it})")
        if n == "char_indices":
            return Flow(f"enumerate({it})")
        if n == "drain":
            return Flow(f"taken_out_of({it}{', ' + e[0] if e and e[0] != ':' else ''})")
        t = self.e(o, P_POST)
        if n == "chars":
            return Flow(self.e(o))
        how = {"bytes": "encode()", "lines": "splitlines()", "split_whitespace": "split()", "split_ascii_whitespace": "split()", "keys": "keys()", "into_keys": "keys()", "values": "values()", "values_mut": "values()", "into_values": "values()",
               "split_terminator": "split({0})", "find_iter": "finditer({0})", "captures_iter": "finditer({0})", "components": "parts"}.get(n)
        if how and ("{0}" not in how or e):
            return Flow(f"{t}.{how.replace('{0}', e[0] if e else '')}")
        if n == "split" and len(a) == 1:
            if isinstance(a[0], ir.Lambda) or isinstance(a[0], ir.Attr):
                return Flow(f"split_where({t}, {e[0]})")
            return Flow(f"{t}.split({e[0]})")
        if n == "splitn" and len(a) == 2:
            return Flow(f"{t}.split({e[1]}, {self._shift(a[0], -1)})")
        if two(x.fn) in PATHS:
            got = self.filled(PATHS[two(x.fn)], a)
            if got:
                return Flow(got[0])
        return Flow(self.call_text(self.e(x.fn, P_POST), self.args(x)))

    def ended(self, n, o, a):
        """The method at the end of a chain, which makes one thing out of many."""
        if n in ("any", "all", "find", "position", "find_map", "max_by_key", "min_by_key") and len(a) == 1:
            if n in ("max_by_key", "min_by_key"):
                return f"{n[:3]}({self.flow(o).text()}, key={self.e(a[0])}, default=None)"
            if n == "position":
                w, body, _ = self.on(o, a[0])
                return body and not w.conds and f"next((i for i, {'(' + w.target + ')' if ',' in w.target else w.target} in enumerate({w.it}) if {body}), None)"
            w, body, _ = self.on(o, a[0])
            if body is None:
                return None
            if n == "find":
                w.conds = [*w.conds, body]
                return f"next(({w.inside()}), None)"
            if n == "find_map":
                w.conds, w.elt = [*w.conds, f"(y := {body}) is not None"], "y"
                return f"next(({w.inside()}), None)"
            w.elt = body
            return f"{n}({w.inside()})"
        w = self.flow(o)
        if n == "collect" and not a:
            py = re.sub(r"\[.*| \| None$", "", self.t(self.want) or "list", flags=re.S)
            if py == "dict":
                return "{" + f"{w.pair[0]}: {w.pair[1]} " + w.inside()[len(w.elt) + 1:] + "}" if w.pair else f"dict({w.inside()})"
            if py == "str":
                return f'"".join({w.inside()})'
            if py == "set":
                return f"{{{w.inside()}}}" if w.target else f"set({w.it})"
            if py in ("deque", "bytes", "bytearray", "tuple"):
                return f"{py}({w.inside()})"
            return f"[{w.inside()}]" if w.target else w.it if re.search(r"\.(split|splitlines)\([^()]*\)$|^\[", w.it) else f"list({w.it})"
        if n in ("sum", "product", "max", "min") and not a:
            return f"{ {'product': 'math.prod'}.get(n, n)}({w.inside()}{', default=None' if n in ('max', 'min') and not w.target else ''})"
        if n == "count" and not a:
            if w.target:
                return f"sum(1 for {w.target} in {w.it}{''.join(' if ' + c for c in w.conds)})"
            return f"len({w.it})" if re.fullmatch(r"[\w.]+(\(\))?", w.it) else f"len(list({w.it}))"
        if n == "fold" and len(a) == 2:
            return f"reduce({self.e(a[1])}, {w.text()}, {self.e(a[0])})"
        if n == "reduce" and len(a) == 1:
            return f"reduce({self.e(a[0])}, {w.text()})"
        if n == "last" and not a:
            return f"list({w.inside()})[-1]" if w.target or "(" in w.it else f"{w.it}[-1]"
        if n == "nth" and len(a) == 1:
            return f"next(islice({w.text()}, {self.e(a[0])}, None), None)"
        if n == "next" and not a:
            return f"next(iter({w.text()}), None)"
        if n == "unzip" and not a:
            return f"zip(*{w.text()})"
        if n == "join" and len(a) == 1:
            return f"{self.e(a[0], P_POST)}.join({w.inside()})"
        if n in ("max_by", "min_by") and len(a) == 1:
            return f"{n[:3]}({w.text()}, {self.order(a[0]).replace(', reverse=True', '') or 'default=None'})"
        return None

    def idiom(self, x):
        e, a, n = self.e, x.args, len(x.args)
        d = two(x.fn)
        if x.is_new:
            base = next((v for k, v in x.kwargs if k is None), None)
            kw = [f"{ident(k)}={self.e(v, P_TERNARY if isinstance(v, ir.TupleLit) else 0)}" for k, v in x.kwargs if k]
            if base is not None and not (isinstance(bare(base), ir.Call) and two(bare(base).fn).split(".")[-1] == "default"):
                return self.call_text("replace", [e(base), *kw])
            return self.call_text(e(x.fn, P_POST), kw)
        if isinstance(x.fn, ir.Name):
            return self.named_call(x.fn.id, a, n)
        if d in THING and n == 1:
            return self.r(a[0])
        head, _, way = d.partition(".")
        if head in LISTS and way in ("new", "with_capacity", "default"):
            return EMPTY.get(LISTS[head])
        if head in LISTS and way in ("from", "from_iter") and n == 1:
            x0 = bare(a[0])
            if LISTS[head] == "dict" and isinstance(x0, ir.ListLit) and x0.items and all(isinstance(i, ir.TupleLit) and len(i.items) == 2 for i in x0.items):
                return self.r(ir.DictLit(x0.span, [tuple(i.items) for i in x0.items]))
            return f"{LISTS[head]}({self.flow(a[0]).inside()})"
        if d in ("String.from", "Cow.from", "Box.from", "Arc.from") and n == 1:
            return self.r(a[0]) if self.kind(a[0]) == "str" else f"str({e(a[0])})"
        if d in PATHS and (n or "{" not in PATHS[d]):
            got = self.filled(PATHS[d], a)
            if got:
                return self.r(a[0]) if PATHS[d] == "{0}" else got
        if d in ("thread.sleep", "time.sleep") and n == 1:
            m = re.fullmatch(r"timedelta\((\w+)=([^=()]+)\)", e(a[0]))
            return f"{'asyncio' if d[1] == 'i' else 'time'}.sleep({m[2]}{' / 1000' if m[1] == 'milliseconds' else ''})" if m and m[1] in ("seconds", "milliseconds") else f"{'asyncio' if d[1] == 'i' else 'time'}.sleep({e(a[0], P_POST)}.total_seconds())"
        if d == "Default.default" and not a:
            py = self.t(self.want)
            return self.start(py) if py else "default()"
        if way == "default" and not a and head[:1].isupper():
            return f"{e(x.fn.obj, P_POST)}()"
        return self.method(x.fn.name, x.fn.obj, a, n, d) if isinstance(x.fn, ir.Attr) else None      # (|| ...)() and the like: an ordinary call

    def named_call(self, name, a, n):
        e = self.e
        if name in THING and n == 1:
            return self.r(a[0])
        if name == "Ok" and n == 1:
            return self.r(a[0])
        if name in ("println!", "print!", "eprintln!", "eprint!"):
            more = ([", end=\"\""] if "ln" not in name else []) + ([", file=sys.stderr"] if name[0] == "e" else [])
            return f"print({', '.join(e(i) for i in a)}{''.join(more) if a else ''.join(more).lstrip(', ')})"
        if name in ("write!", "writeln!") and n:
            return f"print({e(a[1])}, file={e(a[0])})" if name == "writeln!" and n > 1 else f"print(file={e(a[0])})" if n == 1 else f"{e(a[0], P_POST)}.write({e(a[1])})"
        if name in ("info!", "warn!", "error!", "debug!", "trace!"):
            return f"log.{ {'warn!': 'warning', 'trace!': 'debug'}.get(name, name[:-1])}({', '.join(e(i) for i in a)})"
        if name in ("anyhow!", "eyre!", "format_err!") and n:
            return f"Exception({', '.join(e(i) for i in a)})"
        if name == "dbg!" and n == 1:
            return f"show({e(a[0])})"
        if name == "env!" and n:
            return f"os.environ[{e(a[0])}]"
        if name == "include_str!" and n:
            return f"Path({e(a[0])}).read_text()"
        if name == "concat!" and n:
            return " + ".join(e(i, P_ADD) for i in a), P_ADD
        if name == "drop" and n == 1:
            return f"discard({e(a[0])})"
        if name == "replace" or name == "channel":
            return None
        return None

    def method(self, name, o, a, n, d):
        e = self.e
        if name in ENDS and (self.many(o) or name in ("collect", "fold", "unzip", "max_by_key", "min_by_key", "position") or name == "join" and n == 1 and not self.kind(o) == "Path"):
            got = self.ended(name, o, a)
            if got:
                return got
        me = ir.Call(o.span, ir.Attr(o.span, o, name), a, [])
        if self.many(me) and name not in STAY:
            w = self.flow(me)
            return w.text()
        if name in ("unwrap", "expect") and n <= 1:
            b = self.through(o)
            if isinstance(b, ir.Call) and isinstance(b.fn, ir.Attr) and b.fn.name in ("get", "get_mut") and len(b.args) == 1 and not isinstance(b.args[0], ir.Lambda):
                return f"{e(b.fn.obj, P_POST)}[{e(b.args[0])}]"
            if isinstance(b, ir.Call) and isinstance(b.fn, ir.Attr) and b.fn.name == "next" and not b.args:
                return f"next({self.flow(b.fn.obj).text()})"
            return self.r(o)
        if name in STAY and (n == 0 or name in ("try_into",)):
            return self.r(o)
        if name in ("context", "with_context", "wrap_err", "wrap_err_with", "map_err", "or_context") and n == 1:
            why = a[0].fn.body[0].x if isinstance(a[0], ir.Lambda) and len(a[0].fn.body) == 1 and isinstance(a[0].fn.body[0], ir.Return) else a[0]
            if name != "map_err" and isinstance(why, (ir.Const, ir.Template)) and len(e(why)) < 70:
                self.notes.append(f"if it fails: {e(why)}")
            elif name == "map_err":
                self.notes.append("errors get another type on the way")
            return self.r(o)
        if name in ("ok_or_else", "ok_or") and n == 1:
            why = self.lazy(a[0]) if name == "ok_or_else" else a[0]
            return f"or_raise({e(o)}, {self.error(why) if isinstance(why, ir.Node) else why})"
        if name in ("unwrap_or", "unwrap_or_else", "unwrap_or_default", "or", "or_else") and n <= 1:
            return self.otherwise(name, o, a)
        if name in ("map", "and_then", "map_or", "map_or_else", "is_some_and", "is_ok_and", "then") and n and not self.many(o):
            return self.maybe(name, o, a)
        if name == "then_some" and n == 1:
            return f"{e(a[0], P_OR)} if {e(o, P_OR)} else None", P_TERNARY
        if n == 0:
            if name == "is_empty":
                return f"not {e(o, P_NOT)}", P_NOT
            if name in ("is_some", "is_none"):
                return f"{e(o, P_CMP + 1)} is {'not ' if name == 'is_some' else ''}None", P_CMP
            if name == "to_string":
                return self.r(o) if self.kind(o) == "str" else f"str({e(o)})"
            if name == "clone":
                return f"copy({e(o)})" if self.kind(o).startswith(("list", "dict", "set", "deque", "bytearray")) else self.r(o)
            if name == "parse":
                py = self.t(self.want).removesuffix(" | None")
                return f"{py}({e(o)})" if py and py not in ("Any", "None", "str", "bool") else f"parse({e(o)})" if py != "str" else self.r(o)
            if name == "or_default":
                o = bare(o)
                if isinstance(o, ir.Call) and isinstance(o.fn, ir.Attr) and o.fn.name == "entry" and o.args:
                    return f"{e(o.fn.obj, P_POST)}.setdefault({e(o.args[0])}, [])"
            if name == "take" and ir.dotted(bare(o)):
                return f"taken({e(o)})"
        if name in ("or_insert", "or_insert_with") and n == 1 and isinstance(bare(o), ir.Call) and isinstance(bare(o).fn, ir.Attr) and bare(o).fn.name == "entry" and bare(o).args:
            b = bare(o)
            v = self.lazy(a[0]) if name == "or_insert_with" else a[0]
            return f"{e(b.fn.obj, P_POST)}.setdefault({e(b.args[0])}, {e(v) if isinstance(v, ir.Node) else v})"
        if name in ("max", "min") and n == 1:
            return f"{name}({e(o)}, {e(a[0])})"
        if name in ("get", "get_mut") and n == 1 and self.kind(o).startswith("list"):
            if isinstance(a[0], (ir.Slice, ir.Binary)) and getattr(a[0], "op", "..") in ("..", "..="):
                return self.r(ir.Index(o.span, o, a[0] if isinstance(a[0], ir.Slice) else ir.Slice(a[0].span, a[0].left, a[0].right, None)))
            i = e(a[0])
            return f"{e(o, P_POST)}[{i}] if {i} < len({e(o)}) else None", P_TERNARY
        if name == "get_mut" and n == 1:
            return f"{e(o, P_POST)}.get({e(a[0])})"
        if name == "remove" and n == 1:
            return f"{e(o, P_POST)}.pop({e(a[0])}{'' if self.kind(o).startswith('list') else ', None'})"
        if name == "repeat" and n == 1:
            return f"{e(o, P_MUL)} * {e(a[0], P_MUL + 1)}", P_MUL
        if name == "extend" and n == 1:
            return f"{e(o, P_POST)}.{'update' if self.kind(o).startswith(('dict', 'set')) else 'extend'}({self.flow(a[0]).inside()})"
        how = METHODS.get(name)
        if how and n + 1 == len(set(re.findall(r"\{(\d)", how))):
            return self.filled(how, [o, *a])
        return None

    def through(self, x):
        """Behind .copied(), .cloned() and the like."""
        x = bare(x)
        while isinstance(x, ir.Call) and isinstance(x.fn, ir.Attr) and not x.args and x.fn.name in ("copied", "cloned", "as_ref", "as_mut", "as_deref"):
            x = bare(x.fn.obj)
        return x

    def lazy(self, f):
        """|| make()  ->  make(), as an expression when it is one, as text otherwise"""
        fn = f.fn if isinstance(f, ir.Lambda) else None
        if fn is not None and len(fn.body) == 1 and isinstance(fn.body[0], ir.Return) and fn.body[0].x is not None and not any(n.id == p.name for p in fn.params for n in ir.walk(fn.body[0].x) if isinstance(n, ir.Name)):
            return fn.body[0].x
        if fn is None:
            return ir.Call(f.span, f, [], [])
        nm = self.x_Lambda(f, "otherwise")[0]
        args = "error" if fn.params else ""
        return f"({nm})({args})" if nm.startswith("lambda") else f"{nm}({args})"

    def otherwise(self, name, o, a):
        e, b = self.e, self.through(o)
        if name == "unwrap_or_default" or not a:
            py = self.t(self.want) or self.kind(o)
            py = py.removesuffix(" | None")
            other = self.start(py) if py else ""
            if not other:
                return f"or_default({e(o)})"
        else:
            v = self.lazy(a[0]) if name in ("unwrap_or_else", "or_else") else a[0]
            other = e(v) if isinstance(v, ir.Node) else v
        if isinstance(b, ir.Call) and isinstance(b.fn, ir.Attr) and len(b.args) == 1:
            if two(b.fn) == "env.var":
                return f"os.environ.get({e(b.args[0])}, {other})"
            if b.fn.name == "get" and not self.kind(b.fn.obj).startswith("list"):
                return f"{e(b.fn.obj, P_POST)}.get({e(b.args[0])}, {other})"
        t = e(o)
        if re.fullmatch(r"[\w.]+", t):
            return f"{t} if {t} is not None else {other}", P_TERNARY
        return f"first_not_none({t}, {other})"

    def maybe(self, name, o, a):
        """x.map(f): only if there is something"""
        e = self.e
        if name == "then":                               # ok.then(|| value)
            v = self.lazy(a[0])
            return f"{e(v, P_OR) if isinstance(v, ir.Node) else v} if {e(o, P_OR)} else None", P_TERNARY
        f, other = a[-1], "None"
        if name in ("map_or", "map_or_else") and len(a) == 2:
            v = self.lazy(a[0]) if name == "map_or_else" else a[0]
            other = e(v, P_TERNARY) if isinstance(v, ir.Node) else v
        t = e(o, P_TERNARY)
        var = t if t.isidentifier() else ""
        got = self.applied(f, var)
        if got is None:
            return f"apply({e(f)}, {t})"
        v, body = got[0], got[1]
        if not v.isidentifier():                         # .map(|(a, b)| ...)
            return f"apply(lambda found: {body if not got else self.e(renamed_pair(f))}, {t})" if isinstance(f, ir.Lambda) and isinstance(f.fn.params[0].target, ir.TupleLit) else f"apply({e(f)}, {t})"
        test = f"{v} is not None" if v == t else f"({v} := {t}) is not None"
        if name in ("is_some_and", "is_ok_and"):
            return f"{test} and {body}", P_AND
        return f"{body} if {test} else {other}", P_TERNARY


STEPS = (ir.If, ir.Switch, ir.Loop, ir.Block, ir.Return, ir.Raise, ir.Jump, ir.Assign, ir.ExprStmt, ir.Function, ir.Assert)


def name_(name: str) -> str:
    return name + "_" if name in ("None", "True", "False") else ident(name)


def bare(x):
    """Without the signs Python does not have."""
    while isinstance(x, ir.Unary) and x.op in ("&", "&mut", "*", "?"):
        x = x.x
    return x


def two(fn) -> str:
    """std::fs::read -> fs.read"""
    return ".".join(ir.dotted(fn).split(".")[-2:])


def leaf(p) -> str:
    f = p.fn if isinstance(p, ir.Call) else p
    return f.name if isinstance(f, ir.Attr) else f.id if isinstance(f, ir.Name) else ""


def always(p) -> bool:
    """Does this pattern fit whatever comes?"""
    if isinstance(p, ir.Name):
        return p.id[:1].islower() or p.id[:1] == "_"
    return isinstance(p, ir.TupleLit) and bool(p.items) and all(always(x) for x in p.items)


def spanning(p) -> bool:
    return isinstance(p, ir.Binary) and p.op in ("..", "..=") or isinstance(p, ir.Slice) or isinstance(p, ir.Const) and p.type == "byte"


def flat_or(p) -> list:
    return [*flat_or(p.left), *flat_or(p.right)] if isinstance(p, ir.Binary) and p.op == "or" else [p]


def outer_plus(t: str) -> str:
    """Shape + Send + 'static -> Shape"""
    depth = 0
    for i, c in enumerate(t):
        depth += (c in "<([") - (c in ")]" or c == ">" and t[i - 1] != "-")
        if c == "+" and not depth:
            return t[:i].strip()
    return t


def renamed(x, names: dict):
    """A copy of an expression in which some variables have other names."""
    if isinstance(x, ir.Name):
        return replace(x, id=names[x.id]) if x.id in names else x
    if isinstance(x, (list, tuple)):
        return type(x)(renamed(i, names) for i in x)
    if isinstance(x, ir.Node):
        new = {f.name: renamed(getattr(x, f.name), names) for f in fields(x) if isinstance(getattr(x, f.name), (ir.Node, list, tuple)) and f.name not in ("span", "name_span")}
        return replace(x, **new)
    return x


def renamed_pair(f):
    """|(a, b)| a + b  ->  found[0] + found[1]"""
    p, x = f.fn.params[0].target, f.fn.body[0].x
    return renamed(x, {n.id: f"found[{i}]" for i, n in enumerate(p.items) if isinstance(n, ir.Name)})


def numbered(params: list) -> list:
    """Python wants different names for the parameters nobody uses."""
    blank = [p for p in params if p.name == "_"]
    return [replace(p, target=ir.Name(p.target.span, f"_{blank.index(p) + 1}")) if p in blank else p for p in params] if len(blank) > 1 else params


def returns_go_on(body: list) -> list:
    """In a loop, leaving the small function early means going on with the next item."""
    if body and isinstance(body[-1], ir.Return):
        body = [*body[:-1], *([ir.ExprStmt(body[-1].span, body[-1].x)] if body[-1].x is not None else [])]

    def go(ss):
        out = []
        for s in ss:
            if isinstance(s, ir.Return):
                s = ir.Jump(s.span, "continue")
            elif isinstance(s, ir.If):
                s = replace(s, body=go(s.body), orelse=go(s.orelse))
            out.append(s)
        return out
    return go(body)


def keep(steps: list, name: str) -> list:
    """The last value of some steps goes into a variable."""
    if not steps:
        return steps
    out = []
    for i, s in enumerate(steps):
        last = i == len(steps) - 1
        before_break = not last and isinstance(steps[i + 1], ir.Jump) and steps[i + 1].kind == "break"
        if isinstance(s, ir.ExprStmt) and (last or before_break):
            s = ir.Assign(s.span, [ir.Name(s.span, name)], s.x)
        elif isinstance(s, ir.If) and last:
            s = replace(s, body=keep(s.body, name), orelse=keep(s.orelse, name))
        elif isinstance(s, ir.Switch) and last:
            s = replace(s, cases=[replace(c, body=keep(c.body, name)) for c in s.cases])
        elif isinstance(s, (ir.Block, ir.Loop)) and last:
            s = replace(s, body=keep(s.body, name))
        out.append(s)
    return out
