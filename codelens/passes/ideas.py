"""More pages for the teacher's notebook (concepts.py): the ideas that belong to Go and to Rust.

A card is (title, what it is, the same idea in Python). `go` and `rust` look at one function, `go_type` and `rust_type`
at one type, and they say which cards fit by calling add(card id, where).
"""
from __future__ import annotations

import re

from .. import ir

CARDS = {
    # Go
    "goroutine": ("Goroutine (`go`)", "`go f()` starts `f` and carries on at once, without waiting for it. From then on the two run side by side. Goroutines are very cheap, so a program may start thousands. Something still has to wait for them, usually a `sync.WaitGroup` or a channel, because everything stops when `main` returns.", "threading.Thread(target=f).start()"),
    "channel": ("Channel", "A pipe between goroutines. `ch <- x` puts a value in and `x := <-ch` takes one out. Each side waits until the other is ready, unless the pipe was made with room for some values. `close(ch)` says that nothing more is coming, which is what ends a `for x := range ch` loop.", "q = queue.Queue()\nq.put(x)\nx = q.get()"),
    "select": ("`select`", "Waits for several channels at once and runs the case that is ready first. With a `default` it does not wait at all. A case with `ctx.Done()` or `time.After(...)` is how Go gives up on slow work.", "done, rest = await asyncio.wait(\n    tasks, return_when=asyncio.FIRST_COMPLETED)"),
    "defer": ("`defer`", "Puts a call aside until this function is left, whichever way that happens. It is written right after the thing it cleans up, so opening and closing sit next to each other. With several of them, the last one runs first.", "with open(path) as f:\n    ...          # closed at the end, no matter what"),
    "errors_go": ("Errors are ordinary values", "Go has no try and except. A function that can fail returns an `error` next to its result, and `nil` means that it went well. So `if err != nil { return err }` after a call is Go's `except`, written out each time. The good part: you can see every place where something may go wrong.", "try:\n    n = parse(text)\nexcept ValueError as err:\n    raise"),
    "wrap": ("Wrapping an error", "`fmt.Errorf(\"reading config: %w\", err)` makes a new error that says more and keeps the old one inside. `errors.Is` and `errors.As` can still find the old one.", "raise ConfigError(\"reading config\") from err"),
    "panic": ("`panic` and `recover`", "`panic` stops the normal flow and unwinds the functions one by one, running what they deferred. It is meant for bugs, not for things that may well happen. `recover`, inside a deferred function, is the only way to stop it.", "raise RuntimeError(\"this should never happen\")"),
    "comma_ok": ("`value, ok`", "Looking something up may fail, and Go says so with a second result. `v, ok := m[key]` gives `ok == false` when the key is missing. The same form works for `x.(T)` and for taking from a channel. Without `ok`, a missing key quietly gives the zero value.", "ok = key in m\nv = m.get(key, 0)"),
    "several": ("Several results", "A function can give back more than one value. `_` throws away one that is not needed.", "def divide(a, b):\n    return a // b, a % b\n\nq, r = divide(7, 2)"),
    "zero": ("Zero value", "A variable in Go is never empty. Without a value it starts as the zero of its type: `0`, `\"\"`, `false` or `nil`, and a struct starts with all its fields like that. Good types work from their zero value, like `var mu sync.Mutex`.", "count = 0\nname = \"\"\nfound = False"),
    "go_pointer": ("Pointer", "`&x` is the address of x, and `*T` is the type of such an address. Without a pointer a struct is *copied* when you pass it on, so a change stays in the copy. With one, everybody works on the same thing. `p.name` looks through the pointer by itself.", "# Python variables already point at the same object.\n# copy.copy(x) is what Go does without a pointer"),
    "receiver": ("Method with a receiver", "Methods are written outside their type. The part before the name, `(s *Server)`, says which type it belongs to and what to call the object inside: it is Python's `self`. With a `*` the method can change the object, without it the method works on a copy.", "class Server:\n    def close(self): ..."),
    "fits": ("Interface, without `implements`", "A list of methods. A type never says that it implements an interface: having the methods is enough. So the code that *uses* a thing can decide what it needs, and a test can hand in a small fake.", "class Reader(Protocol):\n    def read(self, n: int) -> bytes: ..."),
    "embed": ("Embedding", "A field with a type but no name. Its fields and methods can be used as if they were written here, so it looks like inheritance. It is really a part inside: the inner object knows nothing about the outer one.", "class Item(Base):   # close, but think \"an Item has a Base\"\n    ..."),
    "go_struct": ("Struct", "A bundle of named values. The methods are written separately, as `func (x *Name) ...`. A capital first letter means that other packages may use it, a small one that it is private. The text in backticks after a field is for tools, for example the name it gets in JSON.", "@dataclass\nclass Config:\n    addr: str = \"\"\n    tags: list[str] = field(default_factory=list)"),
    "named_type": ("A type of its own", "`type Color int` makes a new type. It is stored like an int, but it cannot be mixed up with other ints and it can have methods.", "class Color(int):\n    def __str__(self): ..."),
    "type_switch": ("Type switch", "`switch v := x.(type)` looks at what is really inside an interface value, and in each case `v` has the right type.", "match x:\n    case int(): ...\n    case str(): ..."),
    "slice": ("Slices and `append`", "A slice is a view on a stretch of an array: where it begins, how long it is, and how far it can grow. `append` gives back the new slice, which is why you see `xs = append(xs, x)`. Two slices can share the same memory, so a change in one may show up in the other.", "xs.append(x)\npart = xs[1:3]      # in Python this is a copy"),
    "ctx": ("`context.Context`", "It travels through every call that belongs to one request. When the user goes away or the time is up, `ctx.Done()` closes, and everything that works on the request can stop.", "async with asyncio.timeout(5):\n    await work()"),
    "mutex": ("Lock", "When several goroutines or threads share a variable, only one may touch it at a time. `Lock` waits for its turn and `Unlock` lets the next one in. The fields a lock guards usually sit right below it in the struct.", "with lock:\n    hits[path] += 1"),
    "handler_go": ("Web handler", "The server calls this function for every request to its address. `r` holds the question: address, headers, body. What is written to `w` is the answer.", "@app.get(\"/items\")\ndef items(request): ..."),
    "test_go": ("Test", "Every function `TestXxx(t *testing.T)` in a file ending in `_test.go` is run by `go test`. `t.Errorf` notes a mistake and goes on, `t.Fatalf` stops this test. A list of examples with one loop over it is the usual style.", "@pytest.mark.parametrize(\"text, want\", [...])\ndef test_parse(text, want):\n    assert parse(text) == want"),
    # Rust
    "ownership": ("Ownership", "Every value has exactly one owner. Giving it to a function or to another name *moves* it, and the old name can no longer be used. When the owner goes away the value is freed right there, so there is no garbage collector and no `free`. `.clone()` makes a second copy, so that both sides can have one.", "b = a       # in Python both names keep working;\n            # in Rust `a` is gone after this"),
    "borrow": ("Borrowing: `&` and `&mut`", "`&x` lends a value out for reading, `&mut x` lends it out for changing. The compiler allows many readers or one writer, never both at once, and a loan may not outlive the value. That rule makes whole families of bugs impossible.", "def total(items): ...              # only reads\ndef reset(items): items.clear()    # changes the caller's list"),
    "result": ("`Result` and `?`", "A function that can fail gives back `Ok(value)` or `Err(problem)`. A `?` after a call means: take the value out, or stop here and hand the error to my caller. `unwrap()` and `expect(...)` mean: crash if it failed.", "try:\n    n = parse(text)\nexcept ValueError:\n    raise"),
    "option": ("`Option` instead of null", "A value that may be missing is `Some(x)` or `None`. Because the type says so, you have to deal with the missing case before you can use it: with `if let`, `match`, `?`, or `unwrap_or(...)`.", "item: Item | None = find(id)\nif item is not None:\n    ..."),
    "match": ("`match`", "Compares a value with patterns from top to bottom and can take it apart on the way: `Some(x) => ...` gives you `x`. The compiler checks that no case was forgotten. A `match` has a value, so it can stand on the right of `=`.", "match shape:\n    case Circle(r): ...\n    case _: ..."),
    "enum_data": ("Enum", "A value is exactly one of these kinds, and each kind can carry fields of its own. `match` finds out which one it is.", "@dataclass\nclass Circle: r: float\n@dataclass\nclass Square: side: float\nShape = Circle | Square"),
    "trait": ("Trait", "A list of methods that a type promises to have, like an interface. `impl Display for User` is the place where the promise is kept. A trait can bring methods that already work, built on the others.", "class Shape(Protocol):\n    def area(self) -> float: ..."),
    "rs_struct": ("Struct and `impl`", "A struct holds the data, and its methods are written apart from it in `impl` blocks. Things are private unless they say `pub`.", "@dataclass\nclass Point:\n    x: float\n    y: float"),
    "derive": ("`#[derive(...)]`", "The compiler writes code for you: `Debug` for printing, `Clone` for copying, `PartialEq` for `==`, `Serialize` for JSON.", "@dataclass      # writes __init__, __repr__ and __eq__"),
    "self_kinds": ("`&self`, `&mut self`, `self`", "How a method takes its object. `&self` only looks at it, `&mut self` changes it, and `self` uses it up, so it is gone afterwards. Without any of them the function belongs to the type, like `Point::new()`.", "def area(self): ...\n\n@classmethod\ndef new(cls): ..."),
    "lifetime": ("Lifetime `'a`", "A name for how long a reference is good for. `fn first<'a>(s: &'a str) -> &'a str` says that the result points into `s`, so it may not be used once `s` is gone. Nothing happens when the program runs; it is only for the compiler's check.", "# no counterpart: Python keeps an object alive\n# as long as someone refers to it"),
    "macro": ("Macro `name!`", "The `!` marks code that writes other code while the program is being compiled. `println!` and `format!` check their text against the values, `vec!` makes a list.", "print(f\"{name} is {age}\")\nxs = [1, 2, 3]"),
    "iter_rs": ("Iterator chain", "`iter()` begins it, `map` and `filter` say what to do with each item, and nothing happens until something at the end asks for results: `collect()`, `sum()` or a loop. It is as fast as a loop written by hand.", "[f(x) for x in xs if ok(x)]"),
    "unsafe": ("`unsafe`", "Inside this block the compiler stops checking some rules (raw pointers, calls into C), and the author promises to keep them by hand. Small blocks with a comment that explains why are a good sign.", "# a bit like calling C through ctypes"),
    "smart": ("`Box`, `Rc` and `Arc`", "`Box<T>` keeps a value somewhere else in memory, which is needed for things that contain themselves. `Rc<T>` lets several owners share one value by counting them, and `Arc<T>` does the same across threads. With `RefCell` or `Mutex` inside, the shared value can also be changed.", "# every Python variable is a bit like an Arc:\n# shared, and counted"),
    "block_value": ("The last line is the result", "A block gives back its last line when there is no `;` after it. So a function needs no `return` at the end, and an `if` or `match` can stand on the right of `=`.", "x = 1 if big else 2"),
    "let_else": ("`let ... else`", "Takes a value apart, and leaves the function if it does not have the expected shape. What follows can use the parts.", "if item is None:\n    return\n# from here on there is an item"),
    "test_rs": ("Test", "Functions marked `#[test]` are run by `cargo test`. They often sit in a `mod tests` at the end of the very file they test, which is left out of the real program.", "def test_parse():\n    assert parse(\"1\") == 1"),
}

LIBRARIES = {
    # Go
    "github.com/gin-gonic/gin": "web server", "github.com/labstack/echo": "web server", "github.com/go-chi/chi": "sorts web requests by address", "github.com/gofiber/fiber": "web server in the style of Express",
    "github.com/gorilla/mux": "sorts web requests by address", "github.com/julienschmidt/httprouter": "sorts web requests by address, fast", "github.com/gorilla/websocket": "live two-way messages", "github.com/spf13/cobra": "command-line programs with subcommands",
    "github.com/spf13/pflag": "command-line options", "github.com/spf13/viper": "reads settings from files and the environment", "github.com/urfave/cli": "command-line programs", "github.com/stretchr/testify": "handy checks for tests", "github.com/google/go-cmp": "compares values in tests",
    "gorm.io/gorm": "talks to SQL databases through structs", "github.com/jmoiron/sqlx": "SQL rows straight into structs", "github.com/lib/pq": "talks to PostgreSQL", "github.com/jackc/pgx": "talks to PostgreSQL", "github.com/mattn/go-sqlite3": "a database in one file",
    "github.com/go-sql-driver/mysql": "talks to MySQL", "go.mongodb.org/mongo-driver": "talks to MongoDB", "github.com/redis/go-redis": "talks to Redis", "github.com/go-redis/redis": "talks to Redis", "go.uber.org/zap": "fast logging", "github.com/sirupsen/logrus": "logging",
    "github.com/rs/zerolog": "fast logging", "google.golang.org/grpc": "calls between servers", "google.golang.org/protobuf": "compact messages with a fixed shape", "github.com/golang/protobuf": "compact messages with a fixed shape", "github.com/golang-jwt/jwt": "sign-in tokens",
    "github.com/google/uuid": "unique ids", "github.com/joho/godotenv": "reads settings from a .env file", "github.com/prometheus/client_golang": "measurements for monitoring", "github.com/pkg/errors": "errors with more detail", "github.com/fsnotify/fsnotify": "notices when files change",
    "github.com/charmbracelet/bubbletea": "apps inside the terminal", "github.com/charmbracelet/lipgloss": "styles for the terminal", "github.com/fatih/color": "colours in the terminal", "github.com/BurntSushi/toml": "reads TOML files", "gopkg.in/yaml.v3": "reads YAML files",
    "gopkg.in/yaml.v2": "reads YAML files", "golang.org/x/sync": "waits for groups of goroutines", "golang.org/x/crypto": "more cryptography", "golang.org/x/net": "more networking", "golang.org/x/text": "languages and text encodings", "golang.org/x/sys": "talks to the operating system",
    "golang.org/x/tools": "reads and checks Go code", "golang.org/x/time": "limits how often something happens", "golang.org/x/oauth2": "sign-in with other services", "github.com/aws/aws-sdk-go-v2": "talks to Amazon's cloud", "github.com/aws/aws-sdk-go": "talks to Amazon's cloud",
    "k8s.io/client-go": "talks to Kubernetes", "k8s.io/apimachinery": "shared types of Kubernetes", "github.com/hashicorp/golang-lru": "a cache that forgets the oldest", "github.com/go-playground/validator": "checks that data has the right shape", "github.com/docker/docker": "talks to Docker",
    # Rust
    "serde": "turns structs into data formats and back", "serde_json": "JSON", "serde_yaml": "YAML", "toml": "TOML files", "tokio": "runs async code", "futures": "more tools for async code", "clap": "command-line options", "anyhow": "easy errors for programs", "thiserror": "easy errors for libraries",
    "axum": "web server", "actix_web": "web server", "rocket": "web server", "warp": "web server", "hyper": "HTTP, the layer below web servers", "tower": "layers around web services", "tower_http": "layers around web services", "reqwest": "sends web requests", "tracing": "logging that knows what belongs together",
    "tracing_subscriber": "shows what `tracing` records", "log": "logging", "env_logger": "shows what `log` records", "regex": "regular expressions", "rand": "random numbers", "rayon": "loops that use every processor core", "crossbeam": "tools for threads", "sqlx": "SQL, checked while compiling",
    "diesel": "talks to SQL databases through structs", "rusqlite": "a database in one file", "chrono": "dates and times", "time": "dates and times", "bytes": "shared pieces of bytes", "itertools": "more iterator steps", "once_cell": "values made on first use", "lazy_static": "values made on first use",
    "parking_lot": "small, fast locks", "uuid": "unique ids", "libc": "calls into C", "syn": "reads Rust code, for macros", "quote": "writes Rust code, for macros", "proc_macro2": "the base for macros", "wasm_bindgen": "talks to JavaScript in the browser", "web_sys": "the browser's functions",
    "bevy": "game engine", "egui": "windows and buttons", "ratatui": "apps inside the terminal", "crossterm": "controls the terminal", "nom": "builds parsers from small pieces", "indexmap": "a map that keeps its order", "dashmap": "a map shared between threads", "url": "web addresses", "base64": "bytes as text",
    "tonic": "calls between servers", "prost": "compact messages with a fixed shape", "ndarray": "maths on arrays", "criterion": "measures speed", "proptest": "tests with made-up inputs", "tempfile": "files that clean up after themselves", "walkdir": "goes through folders", "memchr": "fast search in bytes",
    "bitflags": "sets of on/off switches", "smallvec": "short lists without extra memory", "num_traits": "maths for any kind of number", "async_trait": "async methods in traits", "dotenvy": "reads settings from a .env file", "jsonwebtoken": "sign-in tokens", "aho_corasick": "finds many words at once",
}

ERR = re.compile(r"^err$|^e$|Err$|^err\w")
PLAIN = re.compile(r"^&|^\*|^(i|u)(8|16|32|64|128|size)$|^f(32|64)$|^(bool|char|usize|isize)$|^impl |^\(\)$|^Option<&")


def go_type(add, c, anc):
    if c.kind == "interface":
        add("fits", c.name_span)
    elif c.kind == "struct":
        if c.bases:
            add("embed", c.bases[0].span)
        add("go_struct", c.name_span)
    else:
        add("named_type", c.name_span)


def rust_type(add, c, lines):
    for d in c.decorators:
        if ir.dotted(d.fn if isinstance(d, ir.Call) else d) == "derive":
            add("derive", d.span)
    add("trait" if c.kind == "interface" else "enum_data" if c.kind == "enum" else "named_type" if c.kind == "type" else "rs_struct", c.name_span)
    if re.search(r"<'[a-z]\w*", lines[c.name_span[0] - 1]):
        add("lifetime", c.name_span)


def go(add, fn, lines):
    me = next((p for p in fn.params if p.kind == "self"), None)
    for p in fn.params:
        t = p.type.lstrip("*")
        if t == "context.Context":
            add("ctx", p.span)
        elif t in ("testing.T", "testing.B"):
            add("test_go", fn.name_span)
        elif t == "http.ResponseWriter":
            add("handler_go", fn.name_span)
        elif t == "http.Handler" and "http.Handler" in fn.returns:
            add("middleware", fn.name_span)
    if fn.returns.startswith("(") and sum(1 for t in fn.returns.strip("()").split(",") if t.strip() not in ("error", "bool")) > 1:
        add("several", fn.name_span)
    if re.match(r"\s*func\s+(\([^)]*\)\s*)?\w+\[", lines[fn.span[0] - 1]):
        add("generic", fn.name_span)
    for n in ir.walk(fn.body):
        t = type(n)
        if t is ir.Later:
            add("goroutine" if n.kind == "go" else "defer", n.span)
        elif t is ir.Switch and n.subject is None:
            add("select", n.span)
        elif t is ir.Loop and n.over == "channel" or t is ir.Unary and n.op == "<-" or t is ir.Binary and n.op == "<-":
            add("channel", (*n.span[:2], n.span[0], 999))
        elif t is ir.If:
            if any(isinstance(x, ir.Binary) and x.op == "!=" and isinstance(x.left, ir.Name) and ERR.search(x.left.id) and isinstance(x.right, ir.Const) and x.right.value is None for x in ir.walk(n.test)):
                add("errors_go", (*n.span[:2], n.span[0], 999))
            if isinstance(n.test, ir.Binary) and n.test.op == "instanceof" and ".(type)" in lines[n.span[0] - 1]:
                add("type_switch", (*n.span[:2], n.span[0], 999))
        elif t is ir.Assign:
            if n.value is None and n.decl == "let":
                add("zero", n.span)
            to = n.targets[0] if n.targets else None
            if isinstance(to, ir.TupleLit) and len(to.items) == 2 and isinstance(to.items[1], ir.Name) and (isinstance(n.value, (ir.Index, ir.Cast)) or re.fullmatch(r"ok|found|exists", to.items[1].id)):
                add("comma_ok", n.span)
        elif t is ir.Unary and n.op in ("*", "&"):
            add("go_pointer", n.span)
        elif t is ir.Call:
            name = ir.dotted(n.fn)
            if name == "append":
                add("slice", n.span)
            elif name == "fmt.Errorf" and n.args and isinstance(n.args[0], ir.Const) and "%w" in str(n.args[0].value):
                add("wrap", n.span)
            elif name in ("panic", "recover"):
                add("panic", n.span)
            elif name.endswith((".Lock", ".RLock")) and not n.args:
                add("mutex", n.span)
            elif name in ("os.Getenv", "os.LookupEnv"):
                add("env", n.span)
            elif name.startswith("regexp."):
                add("regex", n.span)
    if me is not None:
        add("receiver", me.span)


def rust(add, fn, lines):
    head = " ".join(lines[fn.span[0] - 1:(fn.body[0].span[0] if fn.body and fn.body[0].span[0] else fn.span[0])][:6])
    for d in fn.decorators:
        leaf = ir.dotted(d.fn if isinstance(d, ir.Call) else d).split(".")[-1]
        if leaf == "test":
            add("test_rs", d.span)
    if "Result<" in fn.returns or fn.returns == "Result":
        add("result", fn.name_span)
    if "Option<" in fn.returns or any("Option<" in p.type for p in fn.params):
        add("option", fn.name_span)
    for p in fn.params:
        if p.kind == "self":
            add("self_kinds", p.span)
        elif p.type.startswith("&"):
            add("borrow", p.span)
        elif p.type and not PLAIN.search(p.type) and not re.fullmatch(r"[A-Z]", p.type):
            add("ownership", p.span)
        if re.search(r"\b(Box|Rc|Arc)<", p.type):
            add("smart", p.span)
    if re.search(r"fn \w+<[^(]*'[a-z]|&'[a-z]+ ", head) and "'static" not in head:
        add("lifetime", fn.name_span)
    if re.search(r"fn \w+<[^(]*\b[A-Z]\w*\s*[:,>]", head):
        add("generic", fn.name_span)
    if re.search(r"\bunsafe\s+fn\b", head):
        add("unsafe", fn.name_span)
    for n in ir.walk(fn.body):
        t = type(n)
        first = (*n.span[:2], n.span[0], 999)
        if t is ir.Switch:
            add("match", first)
        elif t is ir.Match:
            add("option" if re.match(r"(Some|None)\b", ir.dotted(n.pattern.fn) if isinstance(n.pattern, ir.Call) else "") else "match", n.span)
        elif t is ir.Unary and n.op == "?":
            add("result", n.span)
        elif t is ir.Unary and n.op in ("&", "&mut"):
            add("borrow", n.span)
        elif t is ir.Block and n.span[0] and lines[n.span[0] - 1][n.span[1]:].startswith("unsafe"):
            add("unsafe", first)
        elif t is ir.If and n.span[0] and re.match(r"let\b", lines[n.span[0] - 1][n.span[1]:]):
            add("let_else", first)
        elif t is ir.Call:
            name = ir.dotted(n.fn)
            leaf = n.fn.name if isinstance(n.fn, ir.Attr) else name
            if name.endswith("!"):
                add("macro", n.span)
            elif leaf == "clone" and not n.args:
                add("ownership", n.span)
            elif leaf in ("iter", "into_iter", "iter_mut", "chars", "lines") and re.search(r"\.(map|filter|fold|sum|collect|any|all|filter_map|flat_map|zip|enumerate)\b", " ".join(lines[n.span[2] - 1:n.span[2] + 2])):
                add("iter_rs", n.span)
            elif name in ("Box.new", "Rc.new", "Arc.new", "Rc.clone", "Arc.clone"):
                add("smart", n.span)
            elif leaf == "lock" and not n.args:
                add("mutex", n.span)
            elif name in ("env.var", "std.env.var"):
                add("env", n.span)
            elif name == "Regex.new":
                add("regex", n.span)
    last = fn.body[-1] if fn.body else None
    if isinstance(last, ir.Return) and last.span[0] and not lines[last.span[0] - 1][last.span[1]:].startswith("return"):
        add("block_value", last.span)
