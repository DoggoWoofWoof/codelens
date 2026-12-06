"""IR -> plain English, by rules. No model involved: the same code always gives the same sentence.

`Explainer.statement(s)` says what one step does, `phrase(e)` describes a value. Words in `backticks`
are code and are styled as such by the UI. When a rule does not fit, the code itself is shown, which is
always true, rather than a vague sentence.
"""
from __future__ import annotations

import re

from .. import ir
from .phrases import GO, GO_METHODS, RUST, RUST_METHODS, status_number

# {o} = the object a method is called on, {0} {1} = arguments, {*} = all arguments
METHODS = {
    # lists
    "append": "add {0} to the end of {o}", "push": "add {*} to the end of {o}", "extend": "add everything in {0} to {o}",
    "insert": "insert {1} into {o} at position {0}", "unshift": "add {*} to the front of {o}", "pop": "take the last item out of {o}",
    "shift": "take the first item out of {o}", "sort": "sort {o}", "reverse": "reverse {o}", "clear": "empty {o}",
    "remove": "remove {0} from {o}", "concat": "{o} followed by {*}", "includes": "whether {o} contains {0}",
    "contains": "whether {o} contains {0}", "indexOf": "the position of {0} in {o}", "slice": "a part of {o}",
    "join": "the items of {o} joined into one text", "flat": "{o} flattened into one list", "fill": "{o} filled with {0}",
    # dicts, sets, maps
    "update": "merge {0} into {o}", "setdefault": "the {0} entry of {o}, created if missing", "keys": "the keys of {o}",
    "values": "the values of {o}", "items": "the key/value pairs of {o}", "entries": "the key/value pairs of {o}",
    "has": "whether {o} has {0}", "put": "store {1} in {o} under {0}", "containsKey": "whether {o} has the key {0}",
    "isEmpty": "whether {o} is empty", "isBlank": "whether {o} is blank", "isPresent": "whether {o} holds a value", "hasNext": "whether {o} has more",
    "equals": "whether {o} equals {0}", "equalsIgnoreCase": "whether {o} equals {0}, capitals aside", "addAll": "add everything in {0} to {o}",
    "orElse": "the value in {o}, or {0} if there is none", "getOrDefault": "the {0} entry of {o}, or {1} if it is missing",
    # text
    "strip": "{o} without the spaces around it", "trim": "{o} without the spaces around it", "lower": "{o} in lower case",
    "toLowerCase": "{o} in lower case", "upper": "{o} in upper case", "toUpperCase": "{o} in upper case",
    "split": "{o} cut into pieces at {0}", "replace": "{o} with {0} replaced by {1}", "startswith": "whether {o} starts with {0}",
    "startsWith": "whether {o} starts with {0}", "endswith": "whether {o} ends with {0}", "endsWith": "whether {o} ends with {0}",
    "encode": "{o} as raw bytes", "decode": "{o} turned back into text", "toString": "{o} as text", "toFixed": "{o} rounded to {0} decimals",
    "test": "whether {0} matches the pattern {o}", "match": "the parts of {o} that match {0}", "padStart": "{o} padded at the front to {0} characters",
    # promises, requests
    "then": "once {o} is done, carry on with {0}", "catch": "if {o} fails, handle the error", "json": "the JSON data in {o}",
    # files, database
    "read": "everything in {o}", "readlines": "the lines of {o}", "write": "write {0} to {o}", "close": "close {o}", "commit": "save the changes in {o}",
    "rollback": "undo the changes in {o}", "execute": "run a query on {o}", "fetchall": "all rows the query found", "fetchone": "the next row the query found",
    "preventDefault": "stop the browser from doing its usual thing", "stopPropagation": "stop the event from reaching outer elements",
    # tensors
    "backward": "work out how every weight should change (backpropagation from {o})", "zero_grad": "reset the gradients of the last step",
    "step": "take one step with {o}", "detach": "{o} without its gradient history", "item": "the single number inside {o}",
    "cuda": "{o} moved to the GPU", "view": "{o} reshaped to {*}", "reshape": "{o} reshaped to {*}", "unsqueeze": "{o} with an extra dimension at {0}",
    "squeeze": "{o} without its size-1 dimensions", "transpose": "{o} with dimensions {0} and {1} swapped", "contiguous": "{o}, laid out in one piece in memory",
    "masked_fill": "{o} with {1} put wherever {0} holds", "masked_fill_": "put {1} into {o} wherever {0} holds", "to": "{o} moved to {0}", "numel": "how many numbers {o} holds",
    "size": "the shape of {o}", "type_as": "{o} with the same number type as {0}", "float": "{o} as decimal numbers", "long": "{o} as whole numbers", "permute": "{o} with its dimensions reordered to {*}", "softmax": "{o} turned into probabilities",
    "train": "put {o} in training mode", "eval": "put {o} in evaluation mode",
    # network sockets
    "settimeout": "stop waiting on {o} after {0} seconds", "connect_ex": "the result of trying to connect {o} to {0} (`0` if something answered)",
    "connect": "connect {o} to {0}", "bind": "claim the address {0} for {o}", "listen": "have {o} wait for connections", "accept": "the next connection that comes in on {o}",
    "recv": "up to {0} bytes that arrive on {o}", "sendall": "send {0} through {o}", "setsockopt": "set an option on {o}", "shutdown": "close {o} for sending and receiving",
    "start": "start {o}", "is_alive": "whether {o} is still running",
    # command lines
    "parse_args": "the options given on the command line", "add_argument": "describe the command-line option {0}", "add_parser": "a sub-command called {0}",
    "reconfigure": "change how {o} works", "add_subparsers": "room for sub-commands",
}
FUNCTIONS = {
    "socket.socket": "a new network socket", "socket.create_connection": "a network connection to {0}", "sqlite3.connect": "a connection to the database {0}",
    "urlopen": "the answer from the web address {0}", "urllib.request.urlopen": "the answer from the web address {0}", "webbrowser.open": "open {0} in the web browser",
    "json.load": "the JSON data read from {0}", "json.dump": "write {0} as JSON into {1}", "threading.Thread": "a new thread", "shutil.which": "where the program {0} is installed, if it is",
    "len": "the number of items in {0}", "str": "{0} as text", "int": "{0} as a whole number", "float": "{0} as a decimal number",
    "String": "{0} as text", "Number": "{0} as a number", "parseInt": "{0} as a whole number", "parseFloat": "{0} as a decimal number",
    "bool": "whether {0} is non-empty", "Boolean": "whether {0} is non-empty", "list": "{0} as a list", "set": "the distinct items of {0}", "tuple": "{0} as a tuple",
    "sorted": "{0} in sorted order", "reversed": "{0} back to front", "sum": "the sum of {0}", "max": "the largest of {*}", "min": "the smallest of {*}",
    "abs": "{0} without its sign", "round": "{0} rounded", "enumerate": "{0}, numbered", "zip": "{*} paired up", "range": "the numbers of a range",
    "isinstance": "{0} is a {1}", "hasattr": "whether {0} has {1}", "any": "any of {0} is true", "all": "all of {0} are true", "print": "print {*}",
    "input": "what the user types", "open": "the file {0}", "super": "the parent class", "type": "the type of {0}", "iter": "{0}, one at a time",
    "JSON.stringify": "{0} as JSON text", "JSON.parse": "the data in the JSON text {0}", "json.dumps": "{0} as JSON text", "json.loads": "the data in the JSON text {0}",
    "Object.keys": "the keys of {0}", "Object.values": "the values of {0}", "Object.entries": "the key/value pairs of {0}", "Array.from": "{0} as a list",
    "Array.isArray": "{0} is a list", "Object.assign": "{0} with the rest merged in", "Promise.all": "all of {0}, run at the same time",
    "Math.max": "the largest of {*}", "Math.min": "the smallest of {*}", "Math.floor": "{0} rounded down", "Math.ceil": "{0} rounded up", "Math.round": "{0} rounded",
    "Math.abs": "{0} without its sign", "Math.random": "a random number between 0 and 1", "Date.now": "the current time", "time.time": "the current time",
    "datetime.now": "the current time", "console.log": "print {*}", "console.error": "print an error: {*}", "console.warn": "print a warning: {*}",
    "fetch": "the server's answer from {0}", "axios.get": "the server's answer from {0}", "axios.post": "the server's answer after sending {1} to {0}",
    "requests.get": "the server's answer from {0}", "requests.post": "the server's answer after sending data to {0}",
    "setTimeout": "run {0} after {1} ms", "setInterval": "run {0} every {1} ms", "clearTimeout": "cancel the timer {0}", "clearInterval": "stop the timer {0}",
    "useState": "a piece of state, starting as {0}", "useRef": "a box that survives re-renders, starting with {0}", "useContext": "the shared value from {0}",
    "useNavigate": "a function that changes the page", "useRouter": "the page router", "useParams": "the variable parts of the page address",
    "useSearchParams": "the ?query part of the page address", "require": "the module {0}", "Symbol": "a unique marker",
    "os.path.join": "a path built from {*}", "os.path.exists": "whether the path {0} exists", "os.makedirs": "create the folder {0}", "os.getenv": "the environment variable {0}",
    "os.listdir": "everything in the folder {0}", "np.array": "{0} as a NumPy array", "np.zeros": "an array of zeros, shape {0}", "np.concatenate": "{0} glued together",
    "torch.cat": "{0} glued together", "torch.stack": "{0} stacked on a new dimension", "torch.no_grad": "a mode without gradient tracking",
    "torch.tensor": "{0} as a tensor", "torch.zeros": "a tensor of zeros", "torch.randn": "random noise, shape {*}", "torch.save": "save {0} to {1}", "torch.load": "what was saved in {0}",
    "F.relu": "{0} with negatives set to 0", "torch.relu": "{0} with negatives set to 0", "F.softmax": "{0} turned into probabilities", "F.cross_entropy": "how wrong {0} is compared with {1}",
    "pd.read_csv": "the table in {0}", "plt.show": "show the plot", "random.randint": "a random whole number from {0} to {1}", "time.sleep": "wait {0} seconds",
    "printf": "print {*}", "malloc": "{0} bytes of fresh memory", "calloc": "fresh zeroed memory", "free": "give back the memory of {0}", "sizeof": "the size of {0} in bytes",
    "strlen": "the length of the text {0}", "strcmp": "how {0} and {1} compare", "scanf": "read what the user types into {*}", "exit": "stop the program",
    "sys.exit": "stop the program", "process.exit": "stop the program", "System.out.println": "print {*}", "notFound": "show the not-found page", "redirect": "send the user to {0}",
}
STATUS = {200: "all is well", 201: "created", 202: "accepted, not done yet", 204: "done, nothing to show", 301: "moved for good", 302: "look over there", 304: "nothing changed", 400: "the request is wrong",
          401: "sign in first", 403: "not allowed", 404: "not found", 405: "wrong method", 409: "it clashes with what is there", 413: "too big", 415: "wrong kind of content", 422: "the data is not valid",
          429: "too many requests", 500: "the server failed", 501: "not built yet", 502: "another server failed", 503: "not available now", 504: "another server was too slow"}
COMPARE = {"==": "equals", "!=": "is not", "<": "is less than", ">": "is more than", "<=": "is at most", ">=": "is at least",
           "in": "is in", "not in": "is not in", "is": "is", "is not": "is not", "instanceof": "is a"}
MATH = {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "//": "divided (whole) by", "%": "modulo", "**": "to the power of", "@": "matrix-multiplied by"}
ACTION_METHODS = {"add_argument", "reconfigure", "settimeout", "connect", "bind", "listen", "sendall", "setsockopt", "shutdown", "start", "append", "push", "extend", "insert", "unshift", "pop", "shift", "sort", "reverse", "clear", "remove", "update", "put", "then", "catch", "write",
                  "close", "commit", "rollback", "execute", "preventDefault", "stopPropagation", "backward", "zero_grad", "step", "train", "eval"}
ACTION_FUNCTIONS = {"webbrowser.open", "json.dump", "print", "console.log", "console.error", "console.warn", "setTimeout", "setInterval", "clearTimeout", "clearInterval", "os.makedirs", "torch.save",
                    "plt.show", "time.sleep", "printf", "free", "scanf", "exit", "sys.exit", "process.exit", "System.out.println", "notFound", "redirect"}
VERBS = set("""get set add remove delete create make build load save read write fetch send receive update insert find search check validate parse format convert
render draw show hide open close start stop run init initialize setup handle process compute calculate apply merge split join filter sort map reduce generate
train test evaluate predict sample encode decode compress expand register login logout sign verify select toggle reset clear submit upload download export import
log print count list collect extract resolve normalize clean transform assert ensure is has can should to on use compare copy move rename push pop call execute
attach detach connect disconnect listen emit dispatch notify schedule retry wait skip raise throw return forward backward enqueue publish subscribe""".split())


# calls that answer 0 when all went well, and what that means: (equal to 0, not 0)
ZERO = {"connect_ex": ("something answers at {0}", "nothing answers at {0}"), "os.system": ("the command {0} worked", "the command {0} failed"),
        "subprocess.call": ("the command worked", "the command failed"), "memcmp": ("the two blocks of bytes are the same", "the two blocks of bytes differ"),
        "pthread_create": ("the thread started", "the thread could not start")}
MINUS_ONE = {"find", "indexOf", "rfind", "lastIndexOf", "search", "findIndex"}       # these answer -1 for "not there"
BOOL = {"bool", "boolean", "Boolean", "_Bool", "bool_t"}
# Python runs these by itself when code uses an operator on the object: `a + b` runs a.__add__(b)
DUNDER = {
    "__add__": "`a + b`", "__radd__": "`b + a` (when `b` cannot add `a` itself, for example `2 + a`)", "__sub__": "`a - b`", "__rsub__": "`b - a` (when `b` cannot do it itself)",
    "__mul__": "`a * b`", "__rmul__": "`b * a` (when `b` cannot do it itself, for example `2 * a`)", "__truediv__": "`a / b`", "__rtruediv__": "`b / a` (when `b` cannot do it itself)",
    "__floordiv__": "`a // b`", "__mod__": "`a % b`", "__pow__": "`a ** b`", "__rpow__": "`b ** a`", "__matmul__": "`a @ b`", "__neg__": "`-a`", "__pos__": "`+a`", "__abs__": "`abs(a)`",
    "__iadd__": "`a += b`", "__isub__": "`a -= b`", "__imul__": "`a *= b`", "__eq__": "`a == b`", "__ne__": "`a != b`", "__lt__": "`a < b` (and sorting)", "__le__": "`a <= b`", "__gt__": "`a > b`",
    "__ge__": "`a >= b`", "__hash__": "`hash(a)`, and whenever `a` goes into a set or is used as a dictionary key", "__call__": "`a(...)`, calling the object like a function",
    "__len__": "`len(a)`", "__getitem__": "`a[key]`", "__setitem__": "`a[key] = value`", "__delitem__": "`del a[key]`", "__contains__": "`x in a`", "__iter__": "`for x in a`",
    "__next__": "`next(a)`, once per item of a loop", "__enter__": "the start of `with a:`", "__exit__": "the end of `with a:`, even after an error", "__bool__": "`if a:`",
    "__str__": "`str(a)` and `print(a)`", "__repr__": "`repr(a)`, and when `a` is shown in the console or inside a list", "__getattr__": "`a.name`, when `a` has no `name` of its own",
    "__setattr__": "every `a.name = value`", "__del__": "the moment `a` is thrown away", "__format__": "`f\"{a:...}\"`", "__aenter__": "the start of `async with a:`", "__aexit__": "the end of `async with a:`",
    "__await__": "`await a`", "__aiter__": "`async for x in a`", "__post_init__": "the end of setting up a new dataclass object", "__set_name__": "the class being created",
    "__get__": "reading the attribute this object stands for", "__set__": "setting the attribute this object stands for",
}

LOCAL = {"127.0.0.1": "this computer", "localhost": "this computer", "::1": "this computer", "0.0.0.0": "every network address of this computer"}
YESNO = {"is": ("is", "is not"), "was": ("was", "was not"), "has": ("has", "does not have"), "can": ("can", "cannot"), "should": ("should", "should not"), "needs": ("needs", "does not need")}

NOT = {" is empty": " is not empty", " is blank": " is not blank", " holds a value": " holds no value", " has more": " has no more", " contains ": " does not contain ", " equals ": " does not equal ",
       " starts with ": " does not start with ", " ends with ": " does not end with ", " has ": " does not have ", " matches ": " does not match ", " is a ": " is not a ", " says yes": " says no"}


ERROR = re.compile(r"err|\w*(Err|_err|Error)")             # what go calls its errors


def third(verb: str) -> str:
    """parse -> parses, push -> pushes, apply -> applies"""
    if verb in ("is", "has", "can", "should", "to", "on"):
        return verb
    if verb in ("init", "initialize", "setup"):
        return "sets up"
    return verb[:-1] + "ies" if re.search(r"[^aeiou]y$", verb) else verb + ("es" if re.search(r"(s|x|z|ch|sh|o)$", verb) else "s")


def a_(name: str) -> str:
    return f"{'an' if re.match(r'[aeiouAEIOU]', name.split('.')[-1]) else 'a'} {code(name)}"


def words(name: str) -> str:
    """getUserById -> get user by id"""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name.strip("_$").replace("_", " ").replace("-", " "))
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return " ".join(w if w.isupper() and len(w) > 1 else w.lower() for w in s.split())


def first_sentence(doc: str, limit=140) -> str:
    """What a comment says first, without the tables of @param and @author that may follow (or be all there is)."""
    d = re.sub(r"(?m)^\s*@(?:description|desc|summary|brief|fileoverview|file)\b[ :]*", "", doc or "")
    d = re.split(r"(?m)^\s*@[a-zA-Z]+\b", d)[0]
    d = re.sub(r"</?(?:p|b|i|em|strong|code|pre|ul|ol|li|br|a)\b[^>]*>", " ", re.sub(r"\{@\w+\s+([^}]*)\}", r"\1", d))
    d = re.sub(r"(?::[\w.-]+)+:`([^`<]*?)\s*<[^>`]+>`", r"\1", d)                 # Sphinx :class:`base class <pkg.Base>`: its words
    d = re.sub(r"(?::[\w.-]+)+:`!?~([^`]+)`", lambda m: "`" + m[1].rsplit(".", 1)[-1] + "`", d)    # :meth:`~pkg.Table.get`: `get`
    d = re.sub(r"(?::[\w.-]+)+:`!?([^`]+)`", r"`\1`", d)                         # :func:`json.dumps`
    d = re.sub(r"``([^`]+)``", r"`\1`", d)                                          # reST ``code``
    d = " ".join(re.sub(r"[-=_*~#─-╿]{3,}", " ", d).split())
    d = re.sub(r"^%%\s*(\[(markdown|cell|code)[^\]]*\])?\s*", "", d)          # notebook cell markers
    d = re.sub(r"^(GET|POST|PUT|PATCH|DELETE)\s+/\S*[\s:—–-]+(?=\S)", "", d)
    m = re.match(r"(.+?[.!?])(\s|$)", d)
    if m and len(m[1].split()) <= 2 and len(d) > len(m[1]) + 1:        # "NOTE! This returns ...": the point is in the next sentence
        rest = d[len(m[1]):].strip()
        n = re.match(r"(.+?[.!?])(\s|$)", rest)
        d = m[1] + " " + (n[1] if n else rest)
    else:
        d = m[1] if m else d
    return d if len(d) <= limit else d[:limit - 1].rsplit(" ", 1)[0] + "…"


def code(text) -> str:
    return "`" + str(text).replace("`", "'") + "`"


class Explainer:
    def __init__(self, project, detail):
        self.p, self.d = project, detail
        self.links = project.links(detail.path)
        self.lang = detail.file.lang
        self.own = {"go": (GO, GO_METHODS), "rust": (RUST, RUST_METHODS)}.get(self.lang)

    def src(self, span, limit=48):
        if not span or not span[0] or span[2] > len(self.d.lines):
            return ""
        ls = self.d.lines[span[0] - 1:span[2]]
        t = ls[0][span[1]:span[3]] if len(ls) == 1 else " ".join([ls[0][span[1]:].strip(), *(x.strip() for x in ls[1:])])
        t = " ".join(t.split())
        return t if len(t) <= limit else t[:limit - 1] + "…"

    def target(self, fn):
        sp = fn.name_span if isinstance(fn, ir.Attr) else fn.span
        hit = self.links.get((sp[0], sp[1]))
        return self.p.symbol(hit[0]) if hit else None

    def made_in_init(self) -> dict:
        """Fields a class sets up in its constructor with a call: self.c_fc = nn.Linear(...) -> {'c_fc': 'nn.Linear'}"""
        got = getattr(self, "_made", None)
        if got is None:
            got = self._made = {}
            for c in (n for n in ir.walk(self.d.file.body) if isinstance(n, ir.Class)):
                for f in (s for s in c.body if isinstance(s, ir.Function) and s.name in ("__init__", "constructor")):
                    for n in (k for st in f.body for k in ir.walk(st, into_functions=False)):
                        if isinstance(n, ir.Assign) and isinstance(n.value, ir.Call) and n.targets and isinstance(n.targets[0], ir.Attr) \
                                and isinstance(n.targets[0].obj, ir.Name) and n.targets[0].obj.id in ("self", "this"):
                            name = ir.dotted(n.value.fn)
                            if name and name.split(".")[-1][:1].isupper():
                                got.setdefault(n.targets[0].name, name)
        return got

    def callee(self, fn):
        """The project function a call runs, leaving out web requests that our linker matched to the route that answers them."""
        sp = fn.name_span if isinstance(fn, ir.Attr) else fn.span
        hit = self.links.get((sp[0], sp[1]))
        return self.p.symbol(hit[0]) if hit and hit[2] != "http" else None

    # ------------------------------------------------------------- expressions

    def phrase(self, e, depth=0) -> str:
        if e is None:
            return "nothing"
        if depth > 2:
            return code(self.src(e.span))
        r = getattr(self, "p_" + type(e).__name__, None)
        out = r(e, depth) if r else None
        return out or code(self.src(e.span))

    def p_Name(self, e, d):
        return {"self": "this object", "this": "this object", "undefined": "nothing"}.get(e.id) or (f"the error {code(e.id)}" if self.lang == "go" and ERROR.fullmatch(e.id) else "nothing" if e.id == "None" and self.lang == "rust" else code(e.id))

    def p_Const(self, e, d):
        if e.value is None:
            return "no error" if e.type == "noerror" else "nothing"
        if e.type == "type":
            return code(e.value)
        if e.type == "str":
            t = str(e.value).replace("\n", " ")
            if t in LOCAL:
                return f"{LOCAL[t]} ({code(chr(34) + t + chr(34))})"
            return "an empty text" if not t else code('"' + (t if len(t) < 42 else t[:40] + "…") + '"')
        return {True: "true", False: "false"}[e.value] if isinstance(e.value, bool) else code(e.value)

    def p_Attr(self, e, d):
        chain = ir.dotted(e)
        if self.colons(e):                               # Shape::Circle, f64::MAX
            return code(self.src(e.span))
        if isinstance(e.obj, ir.Name) and e.obj.id in ("self", "this"):
            return f"this object's {code(e.name)}"
        if e.name in ("length", "size") and self.d.file.lang != "python":
            return f"the number of items in {self.phrase(e.obj, d + 1)}"
        if chain:
            return code(chain)
        return f"the {code(e.name)} of {self.phrase(e.obj, d + 1)}"

    def colons(self, e) -> bool:
        """rust: is it a::b, not a.b?"""
        if self.lang != "rust" or not isinstance(e, ir.Attr) or not 0 < e.obj.span[2] <= len(self.d.lines):
            return False
        return self.d.lines[e.obj.span[2] - 1][e.obj.span[3]:].lstrip(">").startswith("::")

    def p_Raw(self, e, d):
        s = e.parts[0] if self.lang == "rust" and e.parts else None            # steps in the middle of an expression
        if isinstance(s, ir.Switch) and s.subject is not None:
            return f"one of {len(s.cases)} values, depending on {self.phrase(s.subject, d + 1)}"
        if isinstance(s, ir.If):
            return f"one of two values, depending on whether {self.condition(s.test, d + 1)}"
        if isinstance(s, ir.Loop):
            return "what this loop finds"

    def p_Index(self, e, d):
        o, i = self.phrase(e.obj, d + 1), e.index
        if isinstance(i, ir.Slice):
            s = self.src(e.span, 40)
            return code(s) if len(s) < 30 else f"a slice of {o}"
        if isinstance(i, ir.Const):
            if i.value == 0 and i.type == "int":
                return f"the first item of {o}"
            if i.type == "str":
                return f"the {code(i.value)} entry of {o}"
        if isinstance(i, ir.Unary) and i.op == "-" and isinstance(i.x, ir.Const) and i.x.value == 1:
            return f"the last item of {o}"
        return f"item {self.phrase(i, d + 1)} of {o}"

    def p_Call(self, e, d):
        return self.call(e, d)[0]

    def fill(self, template, o, args, d):
        """Put phrases into a template; None when the call does not have the arguments the template needs."""
        need = [int(x) for x in re.findall(r"\{(\d)\}", template)]
        if any(i >= len(args) for i in need):
            return None
        got = [self.phrase(a, d + 1) for a in args]
        if " is a {1}" in template and len(args) > 1 and isinstance(args[1], ir.TupleLit) and args[1].items:
            ts = [self.phrase(x, d + 1) for x in args[1].items]
            got[1] = ", ".join(ts[:-1]) + " or " + ts[-1] if len(ts) > 1 else ts[0]
        t = template.replace("{o}", o).replace("{*}", join_and(got) or "nothing")
        for i in need:
            t = t.replace("{%d}" % i, got[i])
        return t

    def call(self, e, d=0) -> tuple:
        """(text, is it an action rather than a value?)"""
        sent = self.answer(e, d)
        if sent:
            return sent[0], False
        sym = self.callee(e.fn) if isinstance(e.fn, (ir.Name, ir.Attr)) else None
        name = ir.dotted(e.fn)
        if name == "next" and sym is None and e.args and isinstance(e.args[0], ir.Comp) and e.args[0].gens:
            c = e.args[0]
            tg, it, conds = c.gens[0]
            names = join_and([code(n.id) for n in ir.target_names(tg)])
            what = names if isinstance(c.elt, ir.Name) and code(c.elt.id) == names else self.phrase(c.elt, d + 1)
            where = f" for which {join_and([self.condition(x, d + 1) for x in conds])}" if conds else ""
            other = f", or {self.phrase(e.args[1], d + 1)} if none is" if len(e.args) > 1 else ""
            return f"the first {what} in {self.phrase(it, d + 1)}{where}{other}", False
        if name.split(".")[-1] == "Thread" and sym is None and any(k == "target" for k, _ in e.kwargs):
            runs = next(v for k, v in e.kwargs if k == "target")
            return f"a new thread that runs {self.phrase(runs, d + 1)} alongside the rest of the program", False
        if sym is None and isinstance(e.fn, ir.Attr) and isinstance(e.fn.obj, ir.Name) and e.fn.obj.id in ("self", "this") and e.fn.name in self.made_in_init():
            kind = self.made_in_init()[e.fn.name]
            what = join_and([self.phrase(a, d + 1) for a in e.args[:2]]) or "nothing"
            return f"{what} put through this object's {code(e.fn.name)} (a {code(kind)}, set up in {code('__init__' if self.lang == 'python' else 'constructor')})", False
        if name in ("set", "list", "dict", "tuple", "frozenset", "deque", "OrderedDict", "defaultdict", "Counter") and sym is None and not e.args and not e.kwargs:
            return {"set": "an empty set", "list": "an empty list", "dict": "an empty dictionary", "tuple": "an empty tuple", "frozenset": "an empty set",
                    "deque": "an empty queue", "OrderedDict": "an empty dictionary that keeps its order", "Counter": "an empty tally", "defaultdict": "an empty dictionary"}[name], False
        if name == "sum" and sym is None and len(e.args) == 2:
            return f"{self.phrase(e.args[1], d + 1)} plus the sum of {self.phrase(e.args[0], d + 1)}", False
        if name == "range" and sym is None and 1 <= len(e.args) <= 3:
            a = e.args
            return f"the numbers from {self.phrase(a[0], d + 1) if len(a) > 1 else '`0`'} up to (not including) {self.phrase(a[1] if len(a) > 1 else a[0], d + 1)}" + (f", in steps of {self.phrase(a[2], d + 1)}" if len(a) == 3 else ""), False
        if sym is None or sym.kind == "variable":
            if self.lang in ("c", "go"):
                t = self.c_text(name, e.args, d) if self.lang == "c" else self.go_text(name, e, d)
                if t:
                    return t, not t.startswith(("the text", "an error", "a new channel"))
            if self.own:
                t = self.own[0].get(name) or (self.own[0].get(".".join(name.split(".")[-2:])) if self.lang == "rust" else None) or (self.own[1].get(e.fn.name + "()" * (not e.args)) or self.own[1].get(e.fn.name) if isinstance(e.fn, ir.Attr) else None)
                out = t and self.fill(t.lstrip("!"), self.phrase(e.fn.obj, d + 1) if isinstance(e.fn, ir.Attr) else "", e.args, d)
                if out:
                    return out, t[0] == "!"
            t = FUNCTIONS.get(name) or (FUNCTIONS.get(name.split(".", 1)[1]) if name.startswith(("React.", "window.", "torch.nn.")) else None)
            if t:
                out = self.fill(t, "", e.args, d)
                if out:
                    return out, name in ACTION_FUNCTIONS
            if isinstance(e.fn, ir.Attr) and self.lang != "go":
                fancy = self.array_method(e, d)
                if fancy:
                    return fancy, e.fn.name in ("forEach", "for_each")
                if e.fn.name == "get" and e.args and len(e.args) <= 2 and not name.startswith(("app.", "router.", "axios.", "requests.")):
                    extra = f", or {self.phrase(e.args[1], d + 1)} if it is missing" if len(e.args) == 2 else ""
                    return f"the {self.phrase(e.args[0], d + 1)} entry of {self.phrase(e.fn.obj, d + 1)}{extra}", False
                t = METHODS.get(e.fn.name)
                if t:
                    out = self.fill(t, self.phrase(e.fn.obj, d + 1), e.args, d)
                    if out:
                        return out, e.fn.name in ACTION_METHODS
            if isinstance(e.fn, ir.Name):
                m = re.fullmatch(r"set([A-Z]\w*)", e.fn.id)
                if m and e.args and self.d.file.lang in ("javascript", "typescript"):
                    v = e.args[0]
                    return (f"change the state {code(m[1][:1].lower() + m[1][1:])}" + ("" if isinstance(v, ir.Lambda) else f" to {self.phrase(v, d + 1)}")), True
        short = e.fn.name if isinstance(e.fn, ir.Attr) else name
        if e.is_new or (sym is not None and (sym.kind in ("class", "struct", "enum") or sym.role == "constructor")) or (sym is None and self.lang != "go" and short[:1].isupper() and "_" not in short):
            cname = sym.name if sym is not None and sym.role != "constructor" and sym.kind != "enum" else "struct" if short == "struct" else short
            return f"a new {code(cname)}", False
        if not short:
            return code(self.src(e.span)), False
        args = [self.phrase(a, d + 1) for a in e.args[:3]] + [code(k) if isinstance(v, ir.Name) and v.id == k else f"{self.phrase(v, d + 1)} as {code(k)}" for k, v in e.kwargs[:2] if k]
        more = len(e.args) + len(e.kwargs) - len(args)
        using = f" with {join_and(args)}{' and more' if more > 0 else ''}" if args and d < 2 else ""
        first = words(short).split(" ")[0]
        if args and (d or not using) and len(self.src(e.span, 45)) < 44:
            return code(self.src(e.span, 45)), first in VERBS
        whose = re.sub(r"^(self|this)\.", "", self.src(e.fn.obj.span, 45)) if isinstance(e.fn, ir.Attr) and isinstance(e.fn.obj, (ir.Name, ir.Attr, ir.Call)) else ""
        whose = whose + ("::" if self.colons(e.fn) else ".") if whose and whose not in ("self", "this", "super", "super()") and len(whose) < 30 else ""
        return f"{code(whose + short + '()')}{using}", first in VERBS

    def answer(self, e, d=0):
        """res.status(404).json({...}) and its relatives: what goes back to the browser. -> (text, status, what it was sent on)"""
        if not isinstance(e, ir.Call):
            return None
        if self.lang == "go":
            return self.go_answer(e, d)
        root, how, status = e.fn, "", None
        if isinstance(root, ir.Attr):
            how, root = root.name, root.obj
        while isinstance(root, ir.Call) and isinstance(root.fn, ir.Attr):
            if root.fn.name in ("status", "code") and root.args and isinstance(root.args[0], ir.Const):
                status = root.args[0].value
            root = root.fn.obj
        on = root.id if isinstance(root, ir.Name) else ""
        if on in ("jsonify", "JsonResponse", "JSONResponse") and not how:
            how = "json"
        elif on not in ("res", "resp", "response", "reply", "NextResponse", "Response", "ctx") or self.d.file.lang not in ("javascript", "typescript"):
            return None
        if how == "sendStatus" and e.args and isinstance(e.args[0], ir.Const):
            return self.coded("an empty answer", e.args[0].value), e.args[0].value, on
        if how == "end" and len(e.args) < 2:
            return self.coded(f"an answer with {self.phrase(e.args[0], d + 1)}" if e.args else "an empty answer", status), status, on
        if how not in ("json", "send", "render", "redirect", "sendFile", "download") or not (e.args or e.kwargs and how == "json"):
            return None
        x = e.args[0] if e.args else next((v for k, v in e.kwargs if k == "content"), None)
        more = [v for a in e.args[1:] if isinstance(a, ir.DictLit) for k, v in a.items if isinstance(k, ir.Const) and k.value == "status"] + [v for k, v in e.kwargs if k in ("status", "status_code")]
        status = more[0].value if more and isinstance(more[0], ir.Const) else status
        if how in ("render", "redirect", "sendFile", "download"):
            return f"{ {'render': 'the page', 'redirect': 'the browser on to'}.get(how, 'the file')} {self.phrase(e.args[-1] if how == 'redirect' else x, d + 1)}", status, on
        kind = "a JSON answer" if how == "json" else "an answer"
        said = [v for k, v in x.items if isinstance(k, ir.Const) and k.value in ("error", "message", "detail", "msg")] if isinstance(x, ir.DictLit) and len(x.items) == 1 else []
        if said and isinstance(said[0], ir.Const):
            t = f"{kind} saying {self.phrase(said[0], d + 1)}"
        elif isinstance(x, ir.DictLit) and x.items:
            ks = [str(k.value) if k is not None else "..." + self.src(v.span, 30) for k, v in x.items if k is None or isinstance(k, ir.Const)]
            t = f"{kind} with {join_and([code(k) for k in ks[:4]])}{' and more' if len(ks) > 4 else ''}"
        else:
            t = f"{kind} with {self.phrase(x, d + 1)}" if x is not None else kind
        return self.coded(t, status), status, on

    def go_answer(self, e, d):
        """http.Error(w, "no", 404), c.JSON(200, x), json.NewEncoder(w).Encode(x)"""
        name, a = ir.dotted(e.fn), e.args
        leaf = e.fn.name if isinstance(e.fn, ir.Attr) else ""
        on = name.split(".")[0]

        def status(x):
            return x.value if isinstance(x, ir.Const) and isinstance(x.value, int) else status_number(ir.dotted(x)) if ir.dotted(x) else None
        if name == "http.Error" and len(a) == 3:
            return self.coded(f"an error saying {self.phrase(a[1], d + 1)}", status(a[2])), status(a[2]) or 500, "w"
        if leaf == "WriteHeader" and len(a) == 1:
            return self.coded("the answer's status", status(a[0])), status(a[0]), on
        if leaf == "Encode" and len(a) == 1 and isinstance(e.fn.obj, ir.Call) and ir.dotted(e.fn.obj.fn) == "json.NewEncoder" and e.fn.obj.args and ir.dotted(e.fn.obj.args[0]) in ("w", "rw", "res", "c.Writer"):
            return f"a JSON answer with {self.phrase(a[0], d + 1)}", None, "w"
        if on in ("c", "ctx") and leaf in ("JSON", "String", "HTML", "AbortWithStatusJSON", "IndentedJSON", "XML", "Status", "AbortWithStatus", "SendStatus") and a:
            kind = "a JSON answer" if "JSON" in leaf else "the page" if leaf == "HTML" else "an empty answer" if "Status" in leaf and len(a) == 1 else "an answer"
            x = a[-1] if len(a) > 1 or leaf == "JSON" else None
            return self.coded(kind + (f" with {self.phrase(x, d + 1)}" if x is not None and leaf != "HTML" else ""), status(a[0])), status(a[0]), on
        return None

    @staticmethod
    def coded(t, status):
        return f"{t} (status {status}{', ' + STATUS[status] if status in STATUS else ''})" if isinstance(status, int) else t

    SCAN = {"d": "a whole number", "i": "a whole number", "u": "a whole number", "f": "a decimal number", "g": "a decimal number", "s": "a word", "c": "one character"}

    def c_text(self, name, args, d):
        """printf, scanf and their relatives: the % marks are filled in, so nobody has to count them."""
        if name == "malloc" and len(args) == 1 and isinstance(args[0], ir.Call) and ir.dotted(args[0].fn) == "sizeof" and len(args[0].args) == 1:
            return f"fresh memory for one {self.phrase(args[0].args[0], d + 1)}"     # malloc(sizeof(node)): room for one node
        m = re.fullmatch(r"(f|s|sn)?(printf|scanf)", name)
        if not m:
            return None
        skip = {"f": 1, "s": 1, "sn": 2}.get(m[1], 0)
        if len(args) <= skip or not isinstance(args[skip], ir.Const):
            return None
        where, fmt, rest = self.phrase(args[0], d + 1) if skip else "", str(args[skip].value), list(args[skip + 1:])
        spec = r"%[-+0 #]*(?:\*|\d+)?(?:\.\d+)?(?:hh|h|ll|l|z|L)?(\[[^\]]*\]|[a-zA-Z%])"
        if m[2] == "scanf":
            kinds = [self.SCAN.get(k, "some text" if k[0] == "[" else "a value") for k in re.findall(spec, fmt) if k != "%"]
            into = [self.phrase(a.x if isinstance(a, ir.Unary) and a.op == "&" else a, d + 1) for a in rest]
            if not kinds or not into:
                return None
            what = kinds[0] if len(set(kinds)) == 1 and len(kinds) == 1 else f"{len(kinds)} {kinds[0].split(' ', 1)[1]}s" if len(set(kinds)) == 1 else join_and(kinds)
            return f"read {what} from {where or 'the keyboard'} into {join_and(into)}"
        left = iter(rest)
        t = re.sub(spec, lambda k: "%" if k[1] == "%" else "{" + (self.src(a.span) if (a := next(left, None)) is not None else "?") + "}", fmt).replace("\n", " ").strip()
        t = "an empty line" if not t else code('"' + (t if len(t) < 70 else t[:68] + "…") + '"')
        return f"print {t}" if not skip else f"write {t} into {where}"

    def go_text(self, name, e, d):
        """fmt.Printf and its relatives, and what `make` makes."""
        a = e.args
        if name == "make" and a and isinstance(a[0], ir.Const):
            kind = re.sub(r"^(<-)?chan(<-)?\s*", "", str(a[0].value))
            return f"a new channel for {code(kind)} values" + (f", with room for {self.phrase(a[1], d + 1)}" if len(a) > 1 else "")
        m = re.fullmatch(r"(?:fmt|log|t|b|errors)\.(Printf|Sprintf|Errorf|Fprintf|Fatalf|Panicf|Logf|Skipf|Wrapf)", name)
        at = 1 if m and m[1] in ("Fprintf", "Wrapf") else 0
        if not m or len(a) <= at or not isinstance(a[at], ir.Const) or not isinstance(a[at].value, str):
            return None
        left = iter(a[at + 1:])
        t = re.sub(r"%[-+# 0]*(?:\*|\d+)?(?:\.\d+)?(?:\[\d+\])?([a-zA-Z%])", lambda k: "%" if k[1] == "%" else "{" + (self.src(x.span) if (x := next(left, None)) is not None else "?") + "}", str(a[at].value))
        t = " ".join(t.split())
        t = "an empty line" if not t else code('"' + (t if len(t) < 70 else t[:68] + "…") + '"')
        if m[1] == "Sprintf":
            return f"the text {t}"
        if m[1] == "Errorf" and name.startswith(("fmt", "errors")):
            return f"an error saying {t}"
        if m[1] == "Fprintf":
            return f"write {t} to {self.phrase(a[0], d + 1)}"
        return f"{'write to the log' if name.startswith('log') or m[1] == 'Logf' else 'report a failure' if m[1] in ('Errorf', 'Fatalf') else 'print'}: {t}"

    def array_method(self, e, d):
        n = e.fn.name
        if self.lang == "rust":
            n = {"for_each": "forEach", "any": "some", "all": "every", "position": "findIndex", "flat_map": "flatMap"}.get(n, n)
        if n not in ("map", "filter", "find", "some", "every", "forEach", "reduce", "flatMap", "findIndex", "sort") or not e.args:
            return None
        f = e.args[0]
        xs = self.phrase(e.fn.obj, d + 1)
        fn = f.fn if isinstance(f, ir.Lambda) else None
        item = code(fn.params[0].target.id) if fn and fn.params and isinstance(fn.params[0].target, ir.Name) else "item"
        body = None
        if fn and fn.is_expr and len(fn.body) == 1 and getattr(fn.body[0], "x", None) is not None:
            body = fn.body[0].x
        if n in ("map", "flatMap"):
            if isinstance(f, (ir.Name, ir.Attr)):
                return f"{code(ir.dotted(f))} applied to every item of {xs}"
            return f"for each {item} in {xs}: {self.phrase(body, d + 1)}" if body is not None else f"a new list, with one result for each {item} in {xs}"
        cond = self.condition(body, d + 1) if body is not None else "it passes a check"
        return {"filter": f"only the {item}s in {xs} where {cond}".replace("`s in", "`s in"), "find": f"the first {item} in {xs} where {cond}", "some": f"at least one {item} in {xs} where {cond}",
                "every": f"every {item} in {xs} satisfying: {cond}", "findIndex": f"the position of the first {item} in {xs} where {cond}",
                "forEach": f"go through {xs}, one {item} at a time", "reduce": f"{xs} boiled down to one value", "sort": f"{xs} sorted by a custom rule"}[n]

    def p_Binary(self, e, d):
        if e.op in COMPARE:
            return "whether " + self.condition(e, d)
        if e.op == "or":
            return f"{self.phrase(e.left, d + 1)}, or {self.phrase(e.right, d + 1)} if that is empty"
        if e.op == "and":
            return f"{self.phrase(e.right, d + 1)} (only if {self.condition(e.left, d + 1)})"
        if e.op == "??":
            return f"{self.phrase(e.left, d + 1)} (or {self.phrase(e.right, d + 1)} if missing)"
        if e.op == "*" and isinstance(e.left, ir.ListLit) and len(e.left.items) == 1:
            x, n = e.left.items[0], self.phrase(e.right, d + 1)
            if isinstance(x, ir.Binary) and x.op == "*" and isinstance(x.left, ir.ListLit) and len(x.left.items) == 1:
                return f"a grid of {n} by {self.phrase(x.right, d + 1)}" + (f", all {self.phrase(x.left.items[0], d + 2)}" if isinstance(x.left.items[0], ir.Const) and x.left.items[0].value is not None else "")
            return f"a list of {n} items" + (f", all {self.phrase(x, d + 1)}" if isinstance(x, ir.Const) and x.value is not None else ", to be filled in")
        if e.op in ("..", "..="):
            return f"the numbers from {self.phrase(e.left, d + 1)} up to {'and including' if e.op == '..=' else '(not including)'} {self.phrase(e.right, d + 1)}"
        if e.op == "as":                                 # n @ 1..=5
            return self.phrase(e.right, d)
        if e.op == "*" and any(isinstance(x, ir.Binary) and x.op in COMPARE for x in (e.left, e.right)):   # (x > 0) * g: g where x > 0, else 0
            test, value = (e.left, e.right) if isinstance(e.left, ir.Binary) and e.left.op in COMPARE else (e.right, e.left)
            return f"{self.phrase(value, d + 1)} where {self.condition(test, d + 1)}, and `0` elsewhere"
        if e.op in MATH and d < 2:
            return f"{self.phrase(e.left, d + 1)} {MATH[e.op]} {self.phrase(e.right, d + 1)}"

    def p_Match(self, e, d):
        return self.condition(e, d)

    def p_Unary(self, e, d):
        if e.op == "?" or self.lang == "rust" and e.op in ("&", "*", "&mut") or e.op == "&" and isinstance(e.x, ir.Call):
            return self.phrase(e.x, d)
        if e.op == "<-":
            return f"the next value from {self.phrase(e.x, d + 1)}"
        return self.condition(e, d) if e.op == "not" else {"&": f"the address of {self.phrase(e.x, d + 1)}", "*": f"what {self.phrase(e.x, d + 1)} points to",
                                                          "typeof": f"the type of {self.phrase(e.x, d + 1)}", "delete": f"remove {self.phrase(e.x, d + 1)}"}.get(e.op)

    def p_Ternary(self, e, d):
        return f"{self.phrase(e.a, d + 1)} if {self.condition(e.test, d + 1)}, otherwise {self.phrase(e.b, d + 1)}"

    def p_ListLit(self, e, d):
        return "an empty list" if not e.items else f"a list of {len(e.items)} item{'s' * (len(e.items) > 1)}" if len(e.items) > 3 else f"the list of {join_and([self.phrase(i, d + 1) for i in e.items])}"

    def p_TupleLit(self, e, d):
        if len(e.items) == 2 and isinstance(e.items[0], ir.Const) and e.items[0].value in LOCAL:      # ("127.0.0.1", port): a socket address
            return f"port {self.phrase(e.items[1], d + 1)} on {LOCAL[e.items[0].value]}"
        return join_and([self.phrase(i, d + 1) for i in e.items]) if len(e.items) <= 4 else f"{len(e.items)} values"

    def p_SetLit(self, e, d):
        return f"a set of {len(e.items)} items"

    def p_DictLit(self, e, d):
        what = {"python": "a dictionary", "go": "a map", "rust": "a map"}.get(self.lang, "an object")
        if not e.items:
            return "an empty " + what.split(" ")[1]
        ks = [str(k.value) for k, _ in e.items if isinstance(k, ir.Const)]
        base = next((v for k, v in e.items if k is None), None)
        if base is not None:
            return f"a copy of {self.phrase(base, d + 1)}" + (f" with {join_and([code(k) for k in ks[:4]])} changed" if ks else "")
        return f"{what} with {join_and([code(k) for k in ks[:4]])}{' and more' if len(ks) > 4 else ''}" if ks else what

    def p_Template(self, e, d):
        lit = "".join(p for p in e.parts if isinstance(p, str))
        src = self.src(e.span, 90)
        if lit.startswith(("http", "/", "ws:", "wss:", "#", "?")) or "://" in lit or len(src) <= 72 and "…" not in src:   # short, or an address: the text says it best
            return code(src)
        xs = [self.phrase(p, d + 1) for p in e.parts if isinstance(p, ir.Node)]
        return f"a text built from {join_and(xs[:3])}{' and more' if len(xs) > 3 else ''}" if xs else code(self.src(e.span))

    def p_Lambda(self, e, d):
        ps = [p.name for p in e.fn.params if p.name != "{...}"]
        return "a small function" + (f" of {join_and([code(p) for p in ps])}" if ps else "")

    def p_Await(self, e, d):
        return self.phrase(e.x, d)

    def p_Cast(self, e, d):
        if self.own and self.lang == "rust" and e.type.startswith("format"):                 # {x:?}
            return self.phrase(e.x, d)
        if self.own:
            return f"{self.phrase(e.x, d + 1)} as {a_(e.type)}"
        return self.phrase(e.x, d)

    def p_Spread(self, e, d):
        return f"everything in {self.phrase(e.x, d + 1)}"

    def p_Comp(self, e, d):
        t, it, conds = e.gens[0]
        what = {"list": "a list", "set": "a set", "dict": "a dictionary", "gen": "a stream"}[e.kind]
        names = join_and([code(n.id) for n in ir.target_names(t)])
        where = f", only where {join_and([self.condition(c, d + 1) for c in conds])}" if conds else ""
        return f"{what} of {self.phrase(e.elt, d + 1)} for each {names} in {self.phrase(it, d + 1)}{where}"

    def p_JSX(self, e, d):
        return f"the {code(e.tag)} component" if e.tag_expr is not None else f"a {code('<' + e.tag + '>')} element" if e.tag else "a group of elements"

    def p_AssignExpr(self, e, d):
        if e.op in ("++", "--"):
            return f"{self.phrase(e.target, d + 1)} (then {'one more' if e.op == '++' else 'one less'})"
        return f"{self.phrase(e.value, d + 1)} (stored as {self.phrase(e.target, d + 1)})"

    # -------------------------------------------------------------- conditions

    def condition(self, e, d=0) -> str:
        if d > 3 or e is None:
            return code(self.src(e.span)) if e is not None else "always"
        if isinstance(e, ir.Binary):
            if e.op in ("and", "or"):
                return f"{self.condition(e.left, d + 1)} {e.op} {self.condition(e.right, d + 1)}"
            if e.op in ("==", "!=") and ir.dotted(e.left) == "__name__" and isinstance(e.right, ir.Const) and e.right.value == "__main__":
                return "this file is run directly, not brought in by another file" if e.op == "==" else "this file is brought in by another file"
            if e.op in COMPARE:
                said = self.numbered(e, d)
                if said:
                    return said
                r = e.right
                if self.d.file.lang == "c" and isinstance(e.left, ir.Call) and e.op in ("==", "!="):
                    fn, same = ir.dotted(e.left.fn), e.op == "=="
                    if fn in ("strcmp", "strncmp") and isinstance(r, ir.Const) and r.value == 0 and len(e.left.args) > 1:
                        return f"{self.phrase(e.left.args[0], d + 1)} and {self.phrase(e.left.args[1], d + 1)} are {'the same text' if same else 'different texts'}"
                    t = self.c_text(fn, e.left.args, d) if fn.endswith("scanf") else None
                    if t and (ir.dotted(r) == "EOF" or isinstance(r, ir.Const) and isinstance(r.value, int)):
                        return f"it can {'no longer ' if same and ir.dotted(r) == 'EOF' else ''}{t}"
                nothing = isinstance(r, ir.Const) and r.value is None or isinstance(r, ir.Name) and r.id == "undefined"
                l = self.phrase(e.left, d + 1)
                if nothing and self.lang == "go" and isinstance(e.left, (ir.Name, ir.Attr)) and ERROR.fullmatch(e.left.id if isinstance(e.left, ir.Name) else e.left.name):
                    x = code(ir.dotted(e.left))
                    return f"nothing went wrong ({x} is empty)" if e.op == "==" else f"something went wrong ({x} is set)"
                if nothing and e.op in ("==", "is"):
                    return f"{l} is missing"
                if nothing and e.op in ("!=", "is not"):
                    return f"{l} exists"
                if isinstance(r, ir.Const) and r.value == 0 and r.type == "int" and l.startswith("the number of items in "):
                    x = l[len("the number of items in "):]
                    if e.op in ("==", "<="):
                        return f"{x} is empty"
                    if e.op in (">", "!="):
                        return f"{x} is not empty"
                if e.op == "instanceof":
                    return f"{l} is {a_(self.src(r.span).lstrip('*&'))}"
                return f"{l} {COMPARE[e.op]} {self.phrase(r, d + 1)}"
        if isinstance(e, ir.Match):
            return self.shape(e.pattern, self.phrase(e.x, d + 1))
        if isinstance(e, ir.Unary) and e.op == "not" and isinstance(e.x, ir.Match):
            return f"{self.phrase(e.x.x, d + 1)} does not look like {code(self.src(e.x.pattern.span))}"
        if self.own:                                     # go and rust: only true and false are conditions
            x = e.x if isinstance(e, ir.Unary) and e.op == "not" else e
            if isinstance(x, (ir.Name, ir.Attr)):
                return f"{self.phrase(x, d + 1)} is {'true' if x is e else 'false'}" if self.vague(x) else f"it is {'' if x is e else 'not '}{self.bool_words(x)}"
        if isinstance(e, ir.Unary) and e.op == "not":
            x = e.x
            said = self.predicate(x, d, True)
            if said:
                return said
            if isinstance(x, (ir.Name, ir.Attr)):
                return f"{self.phrase(x, d + 1)} is empty or false" if self.vague(x) else f"it is not {self.bool_words(x)}"
            c = self.condition(x, d + 1)
            for yes, no in NOT.items():
                if c.count(yes) == 1 and " and " not in c and " or " not in c:
                    return c.replace(yes, no)
            return f"not ({c})"
        if isinstance(e, (ir.Name, ir.Attr)):
            return f"{self.phrase(e, d + 1)} is set" if self.vague(e) else f"it is {self.bool_words(e)}"
        if isinstance(e, ir.Call):
            said = self.predicate(e, d)
            if said:
                return said
            t, action = self.call(e, d + 1)
            return re.sub(r"^whether ", "", t) if not t.endswith("()`") and t.startswith("whether ") else t if " is a " in t or t.startswith(("any of", "all of", "at least one", "every ")) else f"{t} says yes"
        if isinstance(e, ir.Const):
            return "always" if e.value else "never"
        return self.phrase(e, d + 1)

    def numbered(self, e, d):
        """`x.connect_ex(a) != 0`, `s.find(t) == -1`, `r.returncode == 0`: a number that stands for yes or no, said as what it means."""
        l, r, op = e.left, e.right, e.op
        if isinstance(l, ir.Const) and not isinstance(r, ir.Const) and op in ("==", "!="):
            l, r = r, l
        val = r.value if isinstance(r, ir.Const) and r.type == "int" else -r.x.value if isinstance(r, ir.Unary) and r.op == "-" and isinstance(r.x, ir.Const) and r.x.type == "int" else None
        if val is None:
            return None
        if isinstance(l, ir.Attr) and l.name in ("returncode", "exitcode", "exit_code", "status") and val == 0 and op in ("==", "!="):
            return f"{self.phrase(l.obj, d + 1)} {'worked' if op == '==' else 'failed'} (it ended with {'code 0' if op == '==' else 'a code other than 0'})"
        if not isinstance(l, ir.Call):
            return None
        name = ir.dotted(l.fn)
        short = l.fn.name if isinstance(l.fn, ir.Attr) else name
        if val == 0 and op in ("==", "!="):
            pair = ZERO.get(name) or (ZERO.get(short) if isinstance(l.fn, ir.Attr) else None)
            if pair:
                return self.fill(pair[op == "!="], self.phrase(l.fn.obj, d + 1) if isinstance(l.fn, ir.Attr) else "", l.args, d)
        if short in MINUS_ONE and isinstance(l.fn, ir.Attr) and l.args:
            there = {(-1, "=="): False, (-1, "!="): True, (-1, ">"): True, (0, ">="): True, (0, "<"): False, (-1, "<="): False}.get((val, op))
            if there is not None:
                o, x = self.phrase(l.fn.obj, d + 1), self.phrase(l.args[0], d + 1)
                return f"{o} {'contains' if there else 'does not contain'} {x}"
        return None

    def predicate(self, e, d, neg=False):
        """A call to one of the project's yes/no functions, said as the question it answers: `free(port)` -> `port` is free."""
        if not isinstance(e, ir.Call) or not isinstance(e.fn, (ir.Name, ir.Attr)):
            return None
        sym = self.target(e.fn)
        if sym is None or sym.kind not in ("function", "method"):
            return None
        m = re.match(r"(is|has|can|should|was|needs)(?:_|(?=[A-Z]))(\w+)$", sym.name)
        if m:
            verb, rest = m.groups()
        elif (sym.returns or "").strip() in BOOL and words(sym.name).split(" ")[0] not in VERBS:
            verb, rest = "is", sym.name
        else:
            return None
        # `api.picture(p)` calls a function kept in another file: its question is about `p`, not about `api`
        method = isinstance(e.fn, ir.Attr) and (sym.kind == "method" or bool(sym.cls)) and not (isinstance(e.fn.obj, ir.Name) and e.fn.obj.id in ("self", "this") and not e.args)
        who = self.phrase(e.fn.obj, d + 1) if method else self.phrase(e.args[0], d + 1) if e.args else "it"
        extra = f" {self.phrase(e.args[0], d + 1)}" if method and e.args else ""
        return f"{who} {YESNO[verb][neg]} {words(rest)}{extra} ({code(sym.name + '()')})"

    def shape(self, p, what) -> str:
        """A pattern in words: `Some(x)` -> there is one, called x."""
        name = ir.dotted(p.fn) if isinstance(p, ir.Call) else ir.dotted(p)
        new = [code(x.id) for a in [*p.args, *(v for _, v in p.kwargs)] for x in ir.walk(a) if isinstance(x, ir.Name) and x.id != "_" and not x.id[:1].isupper()] if isinstance(p, ir.Call) else []
        called = f", called {join_and(new)}" if new else ""
        if name == "Some" and isinstance(p, ir.Call):
            return f"{what} holds a value{called}"
        if name == "None":
            return f"{what} holds no value"
        if name == "Ok" and isinstance(p, ir.Call):
            return f"{what} went well{called}"
        if name == "Err" and isinstance(p, ir.Call):
            return f"{what} failed" + (f", with the error {join_and(new)}" if new else "")
        return f"{what} looks like {code(self.src(p.span))}"

    @staticmethod
    def vague(e):
        n = e.name if isinstance(e, ir.Attr) else e.id
        return not re.match(r"(is|has|can|should|was|did|needs?)(_|[A-Z])", n)

    def bool_words(self, e):
        n = e.name if isinstance(e, ir.Attr) else e.id
        return words(re.sub(r"^(is|was)(_|(?=[A-Z]))", "", n)) + (f" ({code(n)})")

    # -------------------------------------------------------------- statements

    def statement(self, s) -> str:
        r = getattr(self, "s_" + type(s).__name__, None)
        out = r(s) if r else None
        out = out or code(self.src(s.span, 90))
        if self.lang == "rust" and not isinstance(s, (ir.If, ir.Loop, ir.Switch, ir.Block, ir.Function, ir.Class)) and any(isinstance(n, ir.Unary) and n.op == "?" for n in ir.walk(s, into_functions=False)):
            out += " (if that fails or finds nothing, stop here and hand that back)"
        return out[:1].upper() + out[1:] if out[:1] != "`" else out

    def waits(self, e):
        return any(isinstance(n, ir.Await) for n in ir.walk(e, into_functions=False)) if e is not None else False

    def s_Assign(self, s):
        t = s.targets[0]
        wait = "wait for the answer, then " if s.value is not None and self.waits(s.value) else ""
        if s.value is None:
            names = join_and([code(n.id) for n in ir.target_names(t)])
            if names and self.lang == "go" and s.type:
                zero = {"string": "an empty text", "bool": "`false`", "error": "nothing"}.get(s.type) or ("`0`" if re.fullmatch(r"u?int\d*|float\d+|byte|rune|uintptr|time\.Duration", s.type) else "an empty list" if s.type.startswith("[]") else "nothing" if s.type.startswith(("*", "map[", "func(", "chan ")) else f"an empty {code(s.type)}")
                return f"start {names} as {zero}"
            return f"make room for {names}" if names else None
        if s.op != "=":
            v, o = self.phrase(s.value), self.phrase(t)
            return {"+=": f"add {v} to {o}", "-=": f"subtract {v} from {o}", "*=": f"multiply {o} by {v}", "/=": f"divide {o} by {v}",
                    "//=": f"divide {o} by {v} and drop the rest", "??=": f"if {o} is missing, set it to {v}", "|=": f"merge {v} into {o}"}.get(s.op)
        if isinstance(s.value, ir.Call) and isinstance(t, ir.TupleLit) and len(t.items) == 2 and ir.dotted(s.value.fn).split(".")[-1] == "useState" and isinstance(t.items[0], ir.Name):
            init = self.phrase(s.value.args[0]) if s.value.args else "nothing"
            return f"remember {code(t.items[0].id)} between renders, starting as {init}; {code(getattr(t.items[1], 'id', 'its setter'))} changes it"
        if self.lang == "go":
            said = self.go_assign(t, s.value)
            if said:
                return said
        v = self.phrase(s.value)
        if isinstance(t, ir.DictPat):
            return f"{wait}take {join_and([code(n.id) for n in ir.target_names(t)[:6]])} out of {v}"
        if isinstance(t, (ir.TupleLit, ir.ListLit)):
            return f"{wait}unpack {v} into {join_and([self.phrase(x) if not isinstance(x, (ir.TupleLit, ir.DictPat)) else 'its parts' for x in t.items[:6]])}"
        if isinstance(t, ir.Name):
            for q in ("a ", "an "):
                if v.startswith(q + "new ") or v.startswith(q + "empty "):
                    return f"{wait}start {code(t.id)} as {v}" if "empty" in v else f"{wait}make {v} and call it {code(t.id)}"
            if v == "nothing" or isinstance(s.value, ir.Const):
                return f"start {code(t.id)} as {v}"
            if re.match(r"`[^`]*\(\)`", v):
                return f"{wait}run {v} and keep the result as {code(t.id)}"
            return f"{wait}{code(t.id)} becomes {v}"
        if isinstance(t, ir.Attr) and isinstance(t.obj, ir.Name) and t.obj.id in ("self", "this"):
            return f"{wait}remember {v} on this object as {code(t.name)}"
        return f"{wait}set {self.phrase(t)} to {v}"

    def go_assign(self, t, v):
        if isinstance(v, ir.Call) and ir.dotted(v.fn) == "append" and len(v.args) > 1 and self.src(v.args[0].span) == self.src(t.span):
            return f"add {join_and([self.phrase(x) for x in v.args[1:4]])} to the end of {self.phrase(t)}"
        if isinstance(t, ir.TupleLit) and len(t.items) == 2 and isinstance(t.items[1], ir.Name) and not isinstance(v, ir.TupleLit):
            a, b = t.items
            got = f"look at {self.phrase(v)}" if ir.dotted(a) == "_" else f"{self.phrase(a)} becomes {self.phrase(v)}"
            if ERROR.fullmatch(b.id):
                return f"{got}; {code(b.id)} says what went wrong, if anything"
            if b.id in ("ok", "exists", "found", "has", "more"):
                return f"{got}; {code(b.id)} says whether there was one"
        if isinstance(t, ir.Name) and ERROR.fullmatch(t.id) and isinstance(v, ir.Call) and not re.match(r"(fmt|errors)\.", ir.dotted(v.fn)):
            return f"{self.s_ExprStmt(ir.ExprStmt(v.span, v))}; {code(t.id)} says what went wrong, if anything"
        return None

    def s_ExprStmt(self, s):
        e, wait = s.x, ""
        if isinstance(e, ir.Await):
            e, wait = e.x, "wait until this is done: "
        if isinstance(e, ir.Call):
            sent = self.answer(e)
            if sent:
                return f"{wait}send {sent[0]}"
            hook = ir.dotted(e.fn).split(".")[-1]
            if hook in ("useEffect", "useLayoutEffect"):
                deps = e.args[1] if len(e.args) > 1 else None
                when = "after every render" if not isinstance(deps, ir.ListLit) else "once, when this first appears" if not deps.items else \
                    f"whenever {join_and([self.phrase(x) for x in deps.items[:4]])} changes"
                return f"{when}, run this side effect"
            t, action = self.call(e)
            if t.startswith("`"):
                return f"{wait}run {t}"
            if action or t[:1] != "`" and " " in t and t.split(" ")[0].strip("`") in VERBS | {"once", "if", "go", "take", "make", "put", "reset", "work", "wait", "for"}:
                return wait + t
            return f"{wait}run {t}"
        if isinstance(e, ir.Yield):
            return f"hand over {self.phrase(e.x)} and pause here until the next one is wanted"
        if isinstance(e, ir.AssignExpr):
            if e.op in ("++", "--"):
                return f"{'add 1 to' if e.op == '++' else 'subtract 1 from'} {self.phrase(e.target)}"
            return f"set {self.phrase(e.target)} to {self.phrase(e.value)}"
        if isinstance(e, ir.Binary) and e.op == "<-":
            return f"send {self.phrase(e.right)} into the channel {self.phrase(e.left)}"
        if isinstance(e, ir.Unary) and e.op == "<-":
            return f"wait until something comes out of {self.phrase(e.x)}"
        if isinstance(e, ir.Unary) and e.op == "?":
            return self.s_ExprStmt(ir.ExprStmt(s.span, e.x))
        if isinstance(e, ir.Binary) and e.op == "and":
            return f"if {self.condition(e.left)}: {self.phrase(e.right)}"
        return None

    def s_Return(self, s):
        if s.x is None:
            return "stop here"
        if isinstance(s.x, ir.JSX) or isinstance(s.x, ir.Ternary) and isinstance(s.x.a, ir.JSX):
            return f"draw {self.phrase(s.x)} on the page"
        if self.lang == "rust" and isinstance(s.x, ir.Call) and ir.dotted(s.x.fn) == "Ok" and s.x.args and isinstance(s.x.args[0], ir.Const) and s.x.args[0].type == "unit":
            return "all went well: finish without an error"
        if self.lang == "rust" and isinstance(s.x, ir.Call) and ir.dotted(s.x.fn) == "Err" and len(s.x.args) == 1:
            return f"stop with an error: {self.phrase(s.x.args[0])}"
        sent = self.answer(s.x.x if isinstance(s.x, ir.Await) else s.x)
        if sent and sent[2][:1].islower() and sent[2] != "jsonify":
            return f"send {sent[0]} and stop here"
        if isinstance(s.x, ir.Call) and self.lang == "python":         # return print(...): done for what it does, and the function ends
            t, action = self.call(s.x)
            if action:
                return f"{t}, and stop here"
        return f"give back {self.phrase(s.x)}"

    def s_Raise(self, s):
        if s.x is None:
            return "pass the error on"
        a = next((x for x in getattr(s.x, "args", []) if isinstance(x, (ir.Const, ir.Template))), None)
        kind = ir.dotted(s.x.fn) if isinstance(s.x, ir.Call) else ""
        if kind in ("todo!", "unimplemented!", "unreachable!"):
            return "stop the program: this part is not written yet" if kind != "unreachable!" else "stop the program: this should never be reached"
        if self.own and kind:
            why = re.sub(r"^.*?: ", "", self.go_text(kind, s.x, 1) or "") if self.lang == "go" else ""
            why = why or (self.phrase(s.x.args[0], 1) if s.x.args else "")
            if why.startswith("run "):
                return f"{why}; then stop the whole program and say why"
            if kind.startswith(("t.", "b.")):
                return f"fail the test{': ' + why if why else ''}"
            if kind.lower().endswith("exit"):
                return f"end the program{' (0 means all is well)' if why == '`0`' else ' with the code ' + why if why else ''}"
            return f"{'stop the whole program' if kind.startswith('log.') else 'panic, which means give up here'}{', saying ' + why if why else ''}"
        return f"stop with an error{' (' + code(kind) + ')' if kind else ''}{': ' + self.phrase(a) if a is not None else ''}"

    def s_Later(self, s):
        x = s.x
        if isinstance(x, ir.Call) and isinstance(x.fn, ir.Lambda):
            t = "run these steps"
        else:
            t = self.s_ExprStmt(ir.ExprStmt(s.span, x)) or code(self.src(x.span))
        return f"when this function is left, whichever way: {t}" if s.kind == "defer" else f"on its own, while this carries on: {t}"

    def s_Assert(self, s):
        return f"insist that {self.condition(s.test)}"

    def s_Jump(self, s):
        return {"break": "leave the loop", "continue": "skip to the next round", "pass": "do nothing", "fallthrough": "carry on with the next case"}.get(s.kind, f"jump to {code(s.label)}")

    def s_If(self, s):
        return f"is it true that {self.condition(s.test)}?"

    def s_Loop(self, s):
        if s.kind == "each":
            names = join_and([code(n.id) for n in ir.target_names(s.target) if n.id != "_"] if s.target is not None else [])
            if s.over:
                return self.each(s, self.phrase(s.iter), names)
            if isinstance(s.iter, ir.Binary) and s.iter.op in ("..", "..="):
                how = f"from {self.phrase(s.iter.left)} up to {'and including' if s.iter.op == '..=' else '(not including)'} {self.phrase(s.iter.right)}"
                return f"count {names} {how}" if names else f"do this for every number {how}"
            if isinstance(s.iter, ir.Call) and ir.dotted(s.iter.fn) == "range":
                a = s.iter.args
                top = self.phrase(a[-1] if len(a) < 3 else a[1])
                if not names and len(a) == 1:
                    return f"do this {top} times"
                how = f"from {self.phrase(a[0]) if len(a) > 1 else '`0`'} up to (not including) {top}"
                return f"count {names} {how}" if names else f"do this for every number {how}"
            return f"go through {self.phrase(s.iter)}" + (f", calling each one {names}" if names else "")
        if s.kind == "count":
            return f"keep going while {self.condition(s.test)}" if s.test is not None else "loop forever"
        if isinstance(s.test, ir.Const) and s.test.value:
            return "loop until something breaks out"
        return f"keep going while {self.condition(s.test)}" if s.kind == "while" else f"repeat this while {self.condition(s.test)}"

    def each(self, s, xs, names):
        if s.over == "times":
            return f"count {names} from `0` up to (not including) {xs}" if names else f"do this {xs} times"
        if s.over == "channel":
            return f"take values out of {xs} until it is closed" + (f", calling each one {names}" if names else "")
        if not names:
            return f"go through {xs}"
        if s.over in ("numbered", "pairs") and isinstance(s.target, ir.TupleLit) and len(s.target.items) == 2 and not any(isinstance(x, ir.Name) and x.id == "_" for x in s.target.items):
            a, b = (join_and([code(n.id) for n in ir.target_names(x)]) for x in s.target.items)
            return f"go through {xs}, with the position as {a} and the item as {b}" if s.over == "numbered" else f"go through {xs}, with each key as {a} and its value as {b}"
        return f"go through {'the positions in ' if s.over == 'places' else ''}{xs}, calling each one {names}" + (" (key)" if s.over == "keys" else "")

    def s_Switch(self, s):
        if s.subject is None:
            return "wait for whichever of these comes first" if all(c.tests for c in s.cases) else "is one of these ready right now?"
        if isinstance(s.subject, ir.Const) and s.subject.value is True:
            return "which of these is true first?"
        return f"which case is {self.phrase(s.subject)}?"

    def s_With(self, s):
        e, t = s.items[0]
        name = ir.dotted(e.fn) if isinstance(e, ir.Call) else ir.dotted(e)
        short = name.split(".")[-1]
        as_ = f" as {self.phrase(t)}" if t is not None else ""
        if name in ("open", "io.open", "codecs.open") or short == "open" and isinstance(e, ir.Call) and isinstance(e.fn, ir.Attr) and not e.args:
            what = f"the file {self.phrase(e.args[0])}" if name != "open" or not e.args else f"the file {self.phrase(e.args[0])}"
            return f"open {what}{as_}; it is closed again at the end, even if something fails"
        if re.search(r"(^|[._])(lock|mutex|Lock|RLock|Semaphore)(\(\))?$", name or self.src(e.span)):
            return f"hold {self.phrase(e)} while doing the steps inside, so no other thread does them at the same time"
        if name in ("torch.no_grad", "torch.inference_mode"):
            return "for the steps inside, do not keep track of gradients: nothing here is trained, so this saves memory and time"
        v = self.phrase(e)
        if v.startswith(("a new ", "an empty ", "a network ", "a connection")):
            return f"make {v}" + (f" called {self.phrase(t)}" if t is not None else "") + "; it is closed again at the end, even if something fails"
        if v.startswith(("the answer from", "the file")):
            return f"get {v}{as_}; it is closed again at the end, even if something fails"
        return f"use {self.phrase(e)}" + (f" as {self.phrase(t)}" if t is not None else "") + " for the steps inside, and tidy up afterwards"

    def s_Function(self, s):
        return f"define a helper called {code(s.name)}"

    def s_Class(self, s):
        return f"define {code(s.name)}"

    def s_Import(self, s):
        return f"bring in {join_and([code(a) for _, a, _ in s.names[:4]]) or code(s.whole or s.module)} from {code(s.module)}"

    # --------------------------------------------------------------- functions

    def function(self, sym, fn) -> str:
        """One or two sentences about a whole function."""
        said = first_sentence(sym.doc, 260)
        if said:
            return said
        if not isinstance(fn, ir.Function):
            return ""
        if sym.kind == "component":
            used = []
            for n in ir.walk(fn.body):
                if isinstance(n, ir.JSX) and n.tag and n.tag not in used:
                    used.append(n.tag)
            parts = [u for u in used if u[:1].isupper()]
            return f"A React component that draws the {code(sym.name)} part of the page" + (f", using {join_and([code(p) for p in parts[:4]])}" if parts else "") + "."
        if sym.role == "constructor":
            return f"Sets up a new {code(sym.qual.split('.')[-2] if '.' in sym.qual else sym.name)}."
        if sym.name == "main":
            return "Where the program starts."
        ws = words(sym.name)
        made = re.match(r"(?:new|with)(?=_|$)_?|New(?=[A-Z]|$)", sym.name) if self.own else None
        if made and fn.returns:                          # NewServer(cfg), Point::new(x, y)
            kind = re.sub(r"^\(|[,)].*$|^\*|^&(mut )?|^(Result|Option|Box|Arc|Rc)<|>$", "", re.sub(r"^\(|,.*$", "", fn.returns)).lstrip("*") or "value"
            kind = sym.qual.split(".")[0] if kind == "Self" else kind
            ps = [p for p in sym.params if p[3] != "self"]
            return f"Makes {a_(code(kind)) if kind[:1].isupper() else 'a ' + code(kind)}" + (f" from {join_and([code(p[0]) for p in ps[:4]])}" if ps else "") + \
                (", or gives an error" if re.search(r"\berror\b|^Result\b", fn.returns) else "") + "."
        verb, _, what = ws.partition(" ")
        sent = [a for a in (self.answer(n) for n in ir.walk(fn.body) if isinstance(n, ir.Call)) if a]
        if sent:                                         # it answers the browser: say with what
            fine = [a for a in sent if not isinstance(a[1], int) or a[1] < 400]
            bad = sorted({a[1] for a in sent if isinstance(a[1], int) and a[1] >= 400})
            lead = f"{third(verb).capitalize()} {what}".strip() + " for a web request" if verb in VERBS and what and not sym.anonymous else "Answers a web request"
            return lead + (f": sends {re.sub(r' .status 200, all is well.$', '', fine[-1][0])}" if fine else "") + \
                (f"{',' if fine else ':'} {'or ' if fine else 'sends '}an error ({' or '.join(map(str, bad))}) when something is wrong" if bad else "") + "."
        if sym.kind != "hook":
            from .gist import Gist                       # here, not at the top: gist builds on this module
            said = Gist(self.p, self.d, sym, fn, self).sentence()
            if said:
                return said
        lead = f"{third(verb).capitalize()} {what}".strip() if verb in VERBS else "Takes"
        if sym.kind == "hook":
            lead = f"A React hook that provides {words(re.sub('^use', '', sym.name))}"
        ps = [p for p in sym.params if p[0] not in ("self", "cls") and p[3] != "self"]
        rets = [n for n in ir.walk(fn.body, into_functions=False) if isinstance(n, ir.Return) and n.x is not None]
        if lead == "Takes" and not ps:
            lead = f"Works out {ws}"
        t = lead + (f"{'' if lead == 'Takes' else ' using'} {join_and([code(p[0]) if p[0] != '{...}' else 'its options' for p in ps[:4]])}" if ps else "")
        if rets and sym.role != "constructor":
            t += f", and gives back {self.phrase(rets[-1].x, 1)}"
        return t + "."


def join_and(xs) -> str:
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""
