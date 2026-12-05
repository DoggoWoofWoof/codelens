"""The teacher's notebook: ideas worth knowing, and how to spot them in the IR.

CARDS is a plain dictionary, so adding a concept is: write a card, then add one line to `detect`.
Each card: (title, what it is, the same idea in Python).
"""
from __future__ import annotations

import re

from .. import ir
from . import ideas

CARDS = {
    "async": ("async / await", "Some work is mostly waiting: network, disk, timers. `await` says \"pause this function here and let other work run until the answer is back\". A function that uses it must be marked `async`, and calling it gives you a promise of a result, not the result.", "async def load():\n    data = await fetch(url)\n    return data"),
    "parallel": ("Waiting for many things at once", "`Promise.all` / `asyncio.gather` start every task first and then wait for all of them, so the total time is that of the slowest one, not the sum.", "a, b = await asyncio.gather(load_a(), load_b())"),
    "closure": ("Closure", "A function defined inside another one keeps access to the outer function's variables, even after the outer one has finished. The variables travel with the function like a backpack.", "def counter():\n    n = 0\n    def add():\n        nonlocal n\n        n += 1\n        return n\n    return add"),
    "callback": ("Callback", "Passing a function as an argument so that someone else can call it later: when a click happens, when data arrives, or once per item.", "button.on_click(lambda event: save())"),
    "arrow": ("Arrow function", "`x => x * 2` is a short way to write a function. With braces you need an explicit `return`; without them the expression is returned automatically.", "double = lambda x: x * 2"),
    "destructuring": ("Destructuring", "Pulling several values out of an object or list in one line. `const {name, age} = user` makes two variables. `= value` inside it is a fallback for when the key is missing.", "name, age = user[\"name\"], user[\"age\"]\nfirst, *rest = items"),
    "spread": ("Spread `...`", "Unpacks a list or object into another one. Copying and changing in one go, `{...user, name: \"A\"}`, gives a *new* object and leaves the old one untouched, which is what React needs to notice a change.", "{**user, \"name\": \"A\"}\n[*old, new_item]"),
    "optional": ("Optional chaining `?.`", "`a?.b` gives `undefined` instead of crashing when `a` is missing. `??` then supplies a fallback for missing values (but, unlike `||`, keeps `0` and empty text).", "value = a.b if a is not None else None"),
    "ternary": ("Conditional expression", "An `if` that produces a value, so it fits inside another expression.", "label = \"on\" if active else \"off\""),
    "comprehension": ("Comprehension", "Builds a list, set or dictionary from a loop in one expression. Read it as: give me this, for each of these, but only if that.", "squares = []\nfor x in xs:\n    if x > 0:\n        squares.append(x * x)\n# same as\nsquares = [x * x for x in xs if x > 0]"),
    "map_filter": ("map / filter / reduce", "Whole-list operations that take a small function. `map` changes every item, `filter` keeps some, `reduce` folds the list into one value.", "[f(x) for x in xs]           # map\n[x for x in xs if ok(x)]     # filter\ntotal = sum(xs)              # reduce"),
    "generator": ("Generator (`yield`)", "A function that hands out values one at a time and pauses in between. Nothing is computed until someone asks for it, so it can stream data that would not fit in memory.", "def lines(path):\n    for line in open(path):\n        yield line.strip()"),
    "decorator": ("Decorator `@something`", "Wraps a function the moment it is defined. `@app.get(\"/\")` registers it as a web route, `@property` makes a method look like a field, `@cache` remembers results. The line above is just `f = something(f)`.", "@cache\ndef slow(x): ...\n# same as\nslow = cache(slow)"),
    "context": ("Context manager (`with`)", "Guarantees a clean-up step. The file is closed, the lock released or the transaction ended even if the code inside fails.", "with open(path) as f:\n    text = f.read()\n# f is closed here, no matter what"),
    "errors": ("try / except", "Run something that may fail, and say what to do if it does. The `finally` part runs either way. If nobody catches an error it travels up through every caller.", "try:\n    data = load()\nexcept ValueError as e:\n    data = default"),
    "guard": ("Guard clauses", "Handling the bad cases first and leaving early. What is left below can assume everything is fine, so the main path stays flat instead of nested.", "if not user:\n    return None\n# from here on there is a user"),
    "recursion": ("Recursion", "A function that calls itself on a smaller piece of the problem. Look for two things: the case where it stops, and how each call gets smaller.", "def depth(node):\n    if node is None:\n        return 0\n    return 1 + max(depth(node.left), depth(node.right))"),
    "memo": ("Remembering results", "Keeping answers in a table so the same work is not done twice. It trades memory for speed.", "@functools.cache\ndef fib(n): ..."),
    "class": ("Class and object", "A class is a blueprint, an object is one thing built from it. `self` / `this` is the particular object a method is working on; the constructor fills in its starting values.", "class Cart:\n    def __init__(self):\n        self.items = []"),
    "inheritance": ("Inheritance", "A class that starts from another one and changes or adds parts. `super()` calls the parent's version. Methods you cannot find in this class are probably in its parent.", "class Admin(User):\n    def __init__(self, name):\n        super().__init__(name)"),
    "dataclass": ("Data class / schema", "A class that mostly lists fields and their types. The tool (dataclass, Pydantic, ...) writes the constructor, and some also check the incoming data.", "@dataclass\nclass Point:\n    x: int\n    y: int = 0"),
    "property": ("Property", "A method you use like a field: `user.full_name`, with no brackets. It is worked out each time it is read.", "@property\ndef full_name(self):\n    return self.first + \" \" + self.last"),
    "static": ("Static and class methods", "They belong to the class, not to one object, so there is no particular `self`. Often used as alternative constructors, like `User.from_json(...)`.", "@classmethod\ndef from_json(cls, data):\n    return cls(**data)"),
    "state": ("React state (`useState`)", "Ordinary variables are forgotten every time a component is drawn again. `useState` keeps a value between draws, and calling its setter is what triggers a new draw. Never change the value directly.", "# think of it as\nself.count = 0\ndef set_count(v):\n    self.count = v\n    self.render()"),
    "effect": ("React effect (`useEffect`)", "Runs code *after* the page was drawn: loading data, timers, subscriptions. The list at the end says when to run again: `[]` means once, `[id]` means whenever `id` changes. A returned function is the clean-up.", "def on_change(id):      # called after render\n    self.data = load(id)"),
    "ref": ("React ref (`useRef`)", "A box that survives re-draws, like state, but changing it does not cause a new draw. Often holds the real page element.", "self.input_box = None   # kept, but no re-render"),
    "memo_hook": ("useMemo / useCallback", "Keeps the last result (or function) and only makes a new one when something in the list at the end changes. Purely about speed, or about not confusing other hooks.", "@cache   # with the list as the cache key"),
    "context_react": ("React context", "Shares a value with a whole part of the page without handing it through every component in between.", "a module-level setting every function below can read"),
    "props": ("Props", "The arguments of a component. `<Card title=\"Hi\" />` is really a call, `Card({title: \"Hi\"})`. Data goes down through props; children report back by calling functions they were given.", "def Card(title, children): ..."),
    "jsx": ("JSX", "HTML-looking syntax that is really function calls. Inside `{ }` you are back in JavaScript. `{ok && <X/>}` shows X only if `ok`, and `{xs.map(...)}` draws one per item.", "div(className=\"card\")[h2[title], body]"),
    "list_key": ("`key` in lists", "When React draws a list it uses `key` to recognise which item is which after a change. Use an id from the data; the position breaks when items move.", "items_by_id = {item.id: item for item in items}"),
    "controlled": ("Controlled input", "The text box shows a state variable, and every keystroke updates that variable. The state is the single source of truth, the box just mirrors it.", "box.value = self.text\nbox.on_change = lambda v: self.set_text(v)"),
    "route": ("Web route", "Connects an address and a method (GET, POST, ...) to a function. The server picks the function by the address and sends back what it returns.", "@app.get(\"/users/{id}\")\ndef get_user(id: int): ..."),
    "middleware": ("Middleware", "A function every request passes through before (and after) it reaches its route: logging, sign-in checks, reading the body. Calling `next()` hands it on.", "@app.middleware(\"http\")\nasync def log(request, call_next):\n    return await call_next(request)"),
    "di": ("Dependency injection", "The function says what it needs as a parameter and the framework supplies it. `Depends(get_db)` means: call `get_db` first and give me the result. Tests can hand in a fake.", "def list_users(db = Depends(get_db)): ..."),
    "orm": ("Database model (ORM)", "Each class is a table and each object a row. Queries are written as method calls, and the library turns them into SQL.", "session.query(User).filter(User.age > 18)"),
    "env": ("Environment variables", "Settings and secrets come from outside the code, so they differ per machine and do not end up on GitHub.", "key = os.environ[\"API_KEY\"]"),
    "regex": ("Regular expression", "A small pattern language for text. `\\d+` is one or more digits, `.*` is anything, `^` and `$` are the start and end, brackets capture a part.", "m = re.match(r\"(\\w+)@(\\w+)\", text)"),
    "types": ("Types", "They describe what a value looks like, for the editor and the checker. In TypeScript they vanish when the code runs; in Python they are hints that are not enforced.", "def area(w: float, h: float) -> float: ..."),
    "generic": ("Generics `<T>`", "A placeholder for a type, filled in by whoever uses it. `List<T>` works for any T, while keeping track of which one it is.", "T = TypeVar(\"T\")\ndef first(xs: list[T]) -> T: ..."),
    "module_nn": ("Neural network module", "In PyTorch a model is a class: `__init__` creates the layers (which hold the weights) and `forward` says how data flows through them. Calling `model(x)` runs `forward`.", "class Net(nn.Module):\n    def __init__(self): ...\n    def forward(self, x): ..."),
    "residual": ("Residual (skip) connection", "The input is added back to the output of some layers, `x + f(x)`. The layers only have to learn a correction, and gradients get a shortcut, which makes deep networks trainable.", "x = x + self.block(x)"),
    "training": ("Training loop", "Always the same five steps: predict, measure the loss, clear old gradients, backpropagate, let the optimiser nudge the weights.", "for x, y in loader:\n    loss = loss_fn(model(x), y)\n    opt.zero_grad()\n    loss.backward()\n    opt.step()"),
    "no_grad": ("Turning gradients off", "While testing you do not need the bookkeeping for backpropagation. `torch.no_grad()` skips it, saving memory and time.", "with torch.no_grad():\n    out = model(x)"),
    "vectorised": ("Whole-array maths", "NumPy and PyTorch work on entire arrays at once instead of looping in Python. Shapes must fit; a size of 1 is stretched to match (broadcasting).", "y = x * 2 + 1      # every element, no loop"),
    "pointer": ("Pointer", "A variable that holds the *address* of something. `&x` gives the address of x, `*p` is the thing at address p, and `p->name` is a field of it. Passing a pointer lets a function change the original.", "# every Python variable already works this way:\n# it refers to an object, it does not contain it"),
    "malloc": ("Manual memory", "`malloc` asks for memory that stays until you `free` it. Forgetting to free leaks it; using it after freeing is a bug that may only show up much later.", "node = Node()   # Python frees it for you"),
    "struct": ("Struct", "A bundle of named values stored together, like a class with fields but without methods.", "@dataclass\nclass Node:\n    data: int\n    next: \"Node | None\""),
    "interface": ("Interface", "A list of methods a class promises to have. Code can then work with anything that keeps the promise, without knowing the actual class.", "class Shape(Protocol):\n    def area(self) -> float: ..."),
    "stream": ("Streams", "Java's version of chained list operations: start with `.stream()`, transform step by step, and collect the result at the end.", "[f(x) for x in xs if ok(x)]"),
    "mutable_default": ("Watch out: mutable default", "A default like `items=[]` is created once and shared by every call, so one call's changes show up in the following ones. The usual fix is `items=None`.", "def add(x, items=None):\n    items = items or []"),
    "bare_except": ("Watch out: swallowed error", "The error is caught and nothing is done with it, so if something breaks here you will not see why.", "except ValueError as e:\n    log.warning(e)"),
    "main": ("`if __name__ == \"__main__\"`", "True only when this file is run directly, not when another file imports it. It is the usual front door of a script.", "if __name__ == \"__main__\":\n    main()"),
}

LIBRARIES = {
    "react": "builds the page out of components", "react-dom": "puts React components on the real page", "next": "React framework: pages, routes and server code in one project",
    "react-router-dom": "switches between pages inside a React app", "react-router": "switches between pages inside a React app", "express": "web server for Node.js", "fastapi": "web server for Python, typed and async",
    "flask": "small web server for Python", "django": "full web framework for Python", "uvicorn": "runs async Python web apps", "pydantic": "checks and converts incoming data", "sqlalchemy": "talks to SQL databases through Python classes",
    "sqlmodel": "database tables and data checks in one class", "mongoose": "talks to MongoDB through models", "prisma": "typed database access", "@prisma/client": "typed database access", "axios": "sends web requests",
    "requests": "sends web requests", "httpx": "sends web requests, also async", "zod": "checks that data has the right shape", "tailwindcss": "styling through small class names", "lucide-react": "icons",
    "framer-motion": "animations", "motion": "animations", "zustand": "shared state for React", "redux": "shared state in one store", "@reduxjs/toolkit": "shared state in one store", "@tanstack/react-query": "loads and caches server data",
    "torch": "PyTorch: tensors and neural networks", "torchvision": "image datasets, models and transforms for PyTorch", "tensorflow": "neural networks (Google)", "keras": "neural networks with a simple interface", "transformers": "pretrained language and vision models",
    "numpy": "fast maths on arrays", "pandas": "tables of data", "matplotlib": "plots", "seaborn": "statistical plots", "sklearn": "classic machine learning", "scipy": "scientific maths", "PIL": "opens and edits images", "cv2": "computer vision",
    "torch_geometric": "neural networks on graphs", "networkx": "graphs and networks", "tqdm": "progress bars", "jsonwebtoken": "sign-in tokens", "bcrypt": "hashes passwords", "bcryptjs": "hashes passwords", "cors": "allows requests from other websites",
    "dotenv": "reads settings from a .env file", "openai": "calls OpenAI models", "anthropic": "calls Claude", "langchain": "building blocks for LLM apps", "langgraph": "LLM workflows as a graph", "faiss": "fast similarity search", "chromadb": "stores and searches embeddings",
    "sentence_transformers": "turns sentences into vectors", "pytest": "tests", "jest": "tests", "vitest": "tests", "vite": "dev server and bundler", "typescript": "types for JavaScript", "eslint": "finds mistakes in JavaScript", "socket.io": "live two-way messages",
    "recharts": "charts for React", "d3": "data-driven graphics", "three": "3D graphics", "clsx": "joins class names", "date-fns": "works with dates", "stripe": "payments", "resend": "sends e-mail", "nodemailer": "sends e-mail", "ioredis": "talks to Redis",
    "redis": "fast in-memory store", "celery": "background jobs", "bullmq": "background jobs", "pg": "talks to PostgreSQL", "psycopg2": "talks to PostgreSQL", "streamlit": "data apps from a script", "gradio": "demo pages for models", "argparse": "command-line options",
    "org.springframework": "web framework for Java", "jakarta.persistence": "maps Java classes to database tables", "stdio.h": "printing and reading", "stdlib.h": "memory and utilities", "string.h": "text functions", "pthread.h": "threads", "math.h": "maths functions",
    "supabase": "hosted database and sign-in", "@supabase/supabase-js": "hosted database and sign-in", "firebase": "hosted database and sign-in", "react-hook-form": "forms", "next-auth": "sign-in for Next.js", "drizzle-orm": "typed SQL", "openpyxl": "Excel files",
    "reportlab": "makes PDF files", "bs4": "reads data out of HTML", "selenium": "drives a browser", "playwright": "drives a browser", "lightning": "organises PyTorch training", "accelerate": "runs PyTorch on any device", "datasets": "ready-made datasets", "peft": "fine-tunes big models cheaply",
}

CARDS |= ideas.CARDS
LIBRARIES |= ideas.LIBRARIES


def card(cid) -> dict:
    t, what, py = CARDS[cid]
    return {"id": cid, "title": t, "text": what, "python": py}


def detect(project, detail, sym, fn) -> list:
    """[(concept id, span)] found in one function or class, most specific first."""
    lang, js = detail.file.lang, detail.file.lang in ("javascript", "typescript")
    found: dict = {}

    def add(cid, span):
        found.setdefault(cid, span)

    ext = project.linker.external.get(sym.id, set())
    if isinstance(fn, ir.Class):
        anc = project.linker.ancestors(sym.id)
        if lang in ("go", "rust"):
            (ideas.go_type(add, fn, anc) if lang == "go" else ideas.rust_type(add, fn, detail.lines))
            return list(found.items())
        if any(a.endswith(("nn.Module", "LightningModule", "keras.Model", "layers.Layer")) for a in anc):
            add("module_nn", fn.name_span)
        elif anc and any(a.split(".")[-1] in ("BaseModel", "SQLModel", "Schema", "TypedDict", "NamedTuple") for a in anc) or "dataclass" in " ".join(sym.decorators):
            add("dataclass", fn.name_span)
        elif fn.kind in ("interface", "struct"):
            add("interface" if fn.kind == "interface" and lang == "java" else "struct" if lang == "c" else "types", fn.name_span)
        elif fn.bases:
            add("inheritance", fn.name_span)
        else:
            add("class", fn.name_span)
        if any(a.split(".")[-1] in ("Base", "SQLModel", "Model", "Document") for a in anc) or "Entity" in sym.decorators:
            add("orm", fn.name_span)
        return list(found.items())
    if not isinstance(fn, ir.Function):
        return []

    if lang in ("go", "rust"):
        (ideas.go if lang == "go" else ideas.rust)(add, fn, detail.lines)
    if fn.is_async:
        add("async", fn.name_span)
    if fn.is_generator:
        add("generator", fn.name_span)
    if sym.role == "static" or "classmethod" in sym.decorators:
        add("static", fn.name_span)
    for d in fn.decorators if lang != "rust" else ():
        name = ir.dotted(d.fn if isinstance(d, ir.Call) else d)
        leaf = name.split(".")[-1]
        add("property" if leaf in ("property", "cached_property") else "memo" if leaf in ("cache", "lru_cache") else
            "route" if leaf in ("get", "post", "put", "delete", "patch", "route", "GetMapping", "PostMapping", "RequestMapping") else
            "static" if leaf in ("staticmethod", "classmethod") else "decorator", d.span)
    for p in fn.params:
        if isinstance(p.default, (ir.ListLit, ir.DictLit)) and lang == "python":
            add("mutable_default", p.span)
        if isinstance(p.default, ir.Call) and ir.dotted(p.default.fn).split(".")[-1] == "Depends" or "Depends(" in p.type:
            add("di", p.span)
    if sym.kind == "component" and fn.params:
        add("props", fn.params[0].span)
    if js and len(fn.params) >= 3 and fn.params[-1].name == "next":
        add("middleware", fn.params[-1].span)
    if re.search(r"<\w+( extends [^>]+)?>\(", detail.lines[fn.span[0] - 1]) and lang in ("typescript", "java"):
        add("generic", fn.name_span)

    calls = []
    for n in ir.walk(fn.body):
        t = type(n)
        if t is ir.Call:
            name = ir.dotted(n.fn)
            leaf = n.fn.name if isinstance(n.fn, ir.Attr) else name
            calls.append(leaf)
            hook = {"useState": "state", "useReducer": "state", "useEffect": "effect", "useLayoutEffect": "effect", "useRef": "ref", "useMemo": "memo_hook",
                    "useCallback": "memo_hook", "useContext": "context_react", "createContext": "context_react"}.get(leaf)
            if hook and js:
                add(hook, n.span)
            elif name in ("Promise.all", "Promise.allSettled", "asyncio.gather"):
                add("parallel", n.span)
            elif leaf in ("map", "filter", "reduce", "flatMap") and isinstance(n.fn, ir.Attr) and js:
                add("map_filter", n.span)
            elif leaf == "stream" and lang == "java":
                add("stream", n.span)
            elif name in ("malloc", "calloc", "realloc"):
                add("malloc", n.span)
            elif name in ("os.getenv", "os.environ.get"):
                add("env", n.span)
            elif name.startswith("re.") and lang == "python":
                add("regex", n.span)
            elif leaf == "no_grad":
                add("no_grad", n.span)
            hit = project.links(detail.path).get((n.fn.name_span if isinstance(n.fn, ir.Attr) else n.fn.span)[:2])
            if hit and hit[0] == sym.id:
                add("recursion", n.span)
            if any(isinstance(a, ir.Lambda) for a in n.args) and leaf not in ("map", "filter", "reduce", "flatMap", "useCallback", "useMemo", "useEffect", "useState") and lang != "rust":
                add("callback", n.span)
        elif t is ir.Comp:
            add("comprehension", n.span)
        elif t is ir.Const and n.type == "regex":
            add("regex", n.span)
        elif t is ir.With:
            add("context", n.span)
        elif t is ir.Try:
            add("errors", n.span)
            for h in n.handlers:
                if all(isinstance(x, ir.Jump) or isinstance(x, ir.ExprStmt) and isinstance(x.x, ir.Const) for x in h.body):
                    add("bare_except", h.span)
        elif t is ir.Ternary:
            add("ternary", n.span)
        elif t is ir.JSX:
            add("jsx", n.span)
            names = {a for a, _, _ in n.attrs}
            if "key" in names:
                add("list_key", n.span)
            if n.tag in ("input", "textarea", "select") and {"value", "onChange"} <= names:
                add("controlled", n.span)
        elif t is ir.Assign and js and n.targets and isinstance(n.targets[0], (ir.DictPat, ir.TupleLit, ir.ListLit)):
            add("destructuring", n.targets[0].span)
        elif t is ir.Spread and js or t is ir.DictLit and js and any(k is None for k, _ in n.items):
            add("spread", n.span)
        elif t in (ir.Attr, ir.Call) and n.optional or t is ir.Binary and n.op == "??":
            add("optional", n.span)
        elif t is ir.Lambda and n.fn.is_arrow and lang not in ("go", "rust"):
            add("arrow", n.span)
        elif t is ir.Unary and n.op in ("*", "&") and lang == "c":
            add("pointer", n.span)
        elif t is ir.Await:
            add("async", n.span)
        elif t is ir.Yield:
            add("generator", n.span)
        elif t is ir.Function:
            lo, hi = n.span[:2], n.span[2:]                   # its own variables, and those of functions inside it, do not count
            outer = {b.id for b in detail.names.bindings if b.owner == sym.id and b.kind in ("param", "local") and not any(lo <= tuple(d[:2]) < hi for d in b.defs[:1])}
            if any(isinstance(m, ir.Name) and detail.names.at.get(m.span[:2]) in outer for m in ir.walk(n.body)):
                add("closure", n.name_span if n.name_span[0] else n.span)
        elif t is ir.Binary and n.op == "+" and lang == "python" and sym.name in ("forward", "call"):
            l, r = n.left, n.right
            if isinstance(l, ir.Name) and isinstance(r, ir.Call) or isinstance(r, ir.Name) and isinstance(l, ir.Call):
                add("residual", n.span)
        if t is ir.Attr and n.name == "env" and isinstance(n.obj, ir.Name) and n.obj.id == "process":
            add("env", n.span)
    if "backward" in calls and "step" in calls:
        add("training", fn.name_span)
    guards = [s for s in fn.body[:8] if isinstance(s, ir.If) and not s.orelse and len(s.body) == 1 and isinstance(s.body[0], (ir.Return, ir.Raise)) and not (lang == "go" and "err" in detail.lines[s.span[0] - 1])]
    if guards and len(fn.body) > 2:
        add("guard", guards[0].span)
    if any(x.startswith(("numpy.", "torch.")) for x in ext):
        add("vectorised", fn.name_span)
    order = {c: i for i, c in enumerate(["mutable_default", "bare_except", "training", "residual", "recursion", "route", "di", "state", "effect", "generator", "closure", "parallel", "async", "memo", "middleware",
                                         "pointer", "malloc", "context", "decorator", "handler_go", "test_go", "test_rs", "select", "goroutine", "channel", "unsafe", "lifetime", "errors_go", "result",
                                         "defer", "match", "borrow", "option", "wrap", "mutex", "ctx", "comma_ok", "ownership", "guard"])}
    late = {"receiver": 80, "self_kinds": 80, "zero": 72, "slice": 60, "go_pointer": 65, "several": 60, "macro": 85, "block_value": 84, "ternary": 90, "arrow": 91, "jsx": 60, "types": 92, "vectorised": 70, "spread": 50, "optional": 55}
    return sorted(found.items(), key=lambda kv: order.get(kv[0], late.get(kv[0], 40)))
