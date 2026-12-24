"""A small React: components, hooks, context and effects, run by walking the repository's code.

It follows React's own rules (state lives at a position in the tree, effects run after drawing, children first), so
what you see happen here is what happens in the real app, minus the answers only a server could give.
Libraries around React (routers, data fetching, dialogs) are in weblibs.py.
"""
from __future__ import annotations

import re

from .. import ir
from ..evaluator import MISSING, Budget, Cls, Env, Ext, Fn, Native, Obj, Sym, Thrown, singular
from .browser import Browser
from .dom import N

BOOLEAN = {"disabled", "checked", "hidden", "open", "required", "readOnly", "multiple", "selected", "defaultChecked"}
EVENTS = {"doubleclick": "dblclick"}
PASSES, SAMPLES = 8, 3


class Elem:
    """<Tag a={1}>...</Tag>, before it is drawn."""
    __slots__ = ("type", "props", "key", "span", "path", "rep", "name")

    def __init__(self, type, props, key=None, span=None, path="", name="", rep=None):
        self.type, self.props, self.key, self.span, self.path, self.name, self.rep = type, props, key, span, path, name, rep

    def copy(self, **props):
        return Elem(self.type, {**self.props, **props}, self.key, self.span, self.path, self.name, self.rep)


class Inst:
    """One component on the screen, with its state. It lives as long as something keeps drawing it there."""
    __slots__ = ("key", "hooks", "cursor", "name", "sid", "path", "span", "up", "depth", "props", "effects", "gen", "order", "error", "lib")

    def __init__(self, key):
        self.key, self.hooks, self.cursor, self.effects, self.gen, self.error, self.lib = key, [], 0, [], 0, None, False


class React(Browser):
    MAX_STEPS = 1_500_000
    PER_COMPONENT = 250_000

    def __init__(self, project):
        super().__init__(project)
        self.insts: dict = {}
        self.order: list = []
        self.cur = None                      # the component whose function is running
        self.parent = None                   # the component whose output is being drawn
        self.ctx: dict = {}
        self.pending: list = []
        self.dirty = False
        self.gen = 0
        self.limit = self.MAX_STEPS
        self.here = (None, None)
        self.targets: dict = {}              # id(call) -> what it is assigned to: `const [count, setCount] = useState(0)`
        self.typed: dict = {}                # text typed into inputs that React does not control
        self.loose = False                   # drawing a component on its own: missing context becomes an unknown
        self.defaults: dict = {}
        self.start: dict = {}                # the context the page starts with: route parameters

    # ------------------------------------------------------------- the interpreter

    def tick(self):
        self.steps += 1
        if self.steps > self.limit:
            raise Budget()

    def exec(self, s, env):
        if type(s) is ir.Assign and s.value is not None and s.targets:
            v = s.value
            while isinstance(v, (ir.Cast, ir.Await)):
                v = v.x
            self.targets[id(v)] = s.targets[0]
        super().exec(s, env)

    def call(self, fn, args, kw, node, env):
        if isinstance(fn, Native):
            self.here = (node, env)
        return super().call(fn, args, kw, node, env)

    def assume(self, node, env, label, guess):
        v = super().assume(node, env, label, guess)
        if node is not None and env is not None:
            a = self.assumptions[(env.path, node.span[0], node.span[1])]
            a["gen"], a["mode"] = self.gen, self.mode
        return v

    def binary_hook(self, op, a, b, node, env):
        if op in ("==", "!=", "is", "is not") and isinstance(a, Sym) and isinstance(b, Sym) and a.label == b.label:
            return (a.data == b.data) == (op in ("==", "is"))
        if op == "instanceof":
            if isinstance(a, Obj) and isinstance(b, Cls):
                return a.cls == b.sid
            if isinstance(a, Obj) and isinstance(b, Ext) and a.tag == b.name.split(".")[-1].lower():
                return True
            dom = super().binary_hook(op, a, b, node, env)      # `k instanceof Node`: an element made with createElement is one
            return dom if dom is not MISSING else False
        return MISSING

    def items(self, v, keys=False):
        if isinstance(v, Sym) and v.tag != "text":
            base, outer = singular(v.label), isinstance(v.data, tuple)
            if v.tag == "entries":
                return [[Sym(f"{base}Key", "item", ("rep", base, i, v.data)), Sym(base, "item", ("rep", base, i, v.data))] for i in range(SAMPLES)]
            return [Sym(base, "item", ("rep", base, i, v.data)) for i in range(2 if outer else SAMPLES)]
        return super().items(v, keys)

    def sample(self, x, r):
        """This element was made from a made-up item: say so on the screen."""
        x = x[1] if isinstance(x, list) and len(x) == 2 else x
        if isinstance(x, Sym) and x.tag == "item" and isinstance(x.data, tuple) and isinstance(r, Elem) and r.rep is None:
            r.rep = (x.data[1], x.data[2])
        return r

    def sym_method(self, o, name, args, kw, node, env):
        if name in ("map", "flatMap", "forEach") and args and isinstance(args[0], (Fn, Native)):
            xs = self.items(o)
            out = [self.sample(x, self.call(args[0], [x, i, o], {}, node, env)) for i, x in enumerate(xs)]
            return [y for r in out for y in (r if isinstance(r, list) else [r])] if name == "flatMap" else None if name == "forEach" else out
        if name in ("from", "collection", "table", "doc", "ref") and args and isinstance(args[0], str):
            self.note("request", f"{name}({self.show(args[0])})", node, env, route=None)
            return Sym(args[0].strip("/").split("/")[-1] or name, "resp")
        if name == "reduce" and len(args) > 1 and isinstance(args[1], (int, float)):
            return Sym(f"total {o.label}", "count")
        if o.tag == "resp" and name not in ("then", "catch", "finally"):
            return o
        return super().sym_method(o, name, args, kw, node, env)

    def builtin_method(self, o, name, args, kw, node, env):
        if isinstance(o, (list, tuple)) and args:
            a = args[0]
            if name in ("includes", "indexOf") and not isinstance(a, (str, int, float)):
                i = next((i for i, x in enumerate(o) if self.same(x, a)), -1)
                if name == "includes" and i < 0 and isinstance(a, Sym) and o and all(isinstance(x, (str, int, float, bool)) for x in o):
                    guess = bool(self.ALLOW.search(a.label) or re.search(r"role|perm|scope|group|tier|allowed", a.label, re.I))
                    return Sym(f"{a.label} in {self.show(o, 40)}", "bool", guess)
                return i if name == "indexOf" else i >= 0
            if name in ("map", "flatMap") and isinstance(a, (Fn, Native)):
                out = [self.sample(x, self.call(a, [x, i, o], {}, node, env)) for i, x in enumerate(list(o))]
                return out if name == "map" else [y for r in out for y in (r if isinstance(r, list) else [r])]
            if name == "reduce":
                r = super().builtin_method(o, name, args, kw, node, env)
                return Sym("total", "count") if isinstance(r, Sym) and len(args) > 1 and isinstance(args[1], (int, float)) else r
        return super().builtin_method(o, name, args, kw, node, env)

    def jsx(self, n, env):
        t = None if not n.tag else n.tag if n.tag_expr is None else self.eval(n.tag_expr, env)
        props = {}
        for name, expr, _ in n.attrs:
            v = True if expr is None else self.eval(expr, env)
            if name is not None:
                props[name] = v
            elif isinstance(v, dict):
                props.update(v)
                if isinstance(v.get("…"), Sym):
                    props["…"] = Sym(v["…"].label, "props", v["…"].data)
            elif isinstance(v, Sym):
                props.setdefault("…", Sym(v.label, "props", v.data))
        kids = [self.eval(c, env) for c in n.children]
        if kids:
            props["children"] = kids[0] if len(kids) == 1 else kids
        return Elem(t, props, props.pop("key", None), n.span, env.path, n.tag)

    def text(self, v):
        if isinstance(v, Elem):
            return f"<{v.name}>"
        return super().text(v)

    def show(self, v, limit=60):
        if isinstance(v, Elem):
            return f"<{v.name or 'fragment'}>"
        return super().show(v, limit)

    # ------------------------------------------------------------------- drawing

    def page(self):
        """What to draw: an element. Subclasses answer."""
        return None

    def refresh(self):
        """Draw, run the effects that are due, and again until nothing changes."""
        self.steps, self.limit = 0, self.MAX_STEPS
        mode = self.mode
        for _ in range(PASSES):
            self.dirty = False
            self.draw_all()
            due, self.pending = self.pending, []
            self.mode = "effect"
            for inst, h, fn, node, env in due:
                self.run_effect(inst, h, fn, node, env)
            self.mode = mode
            if not self.dirty or self.steps > self.MAX_STEPS:
                return
        self.note("warn", "Still changing after 8 rounds: an effect probably sets state every time it runs.")

    def draw_all(self):
        self.gen += 1
        mode, self.mode = self.mode, "render"
        self.root, self.order, self.pending, self.parent = N("root"), [], [], None
        try:
            e = self.page()
            self.draw(e, self.root, "", self.start)
        except (Budget, RecursionError):
            self.note("warn", "This page needs more work than CodeLens allows itself, so part of it is missing.")
        finally:
            self.mode, self.parent, self.cur = mode, None, None
        for k in [k for k, i in self.insts.items() if i.gen != self.gen]:
            gone = self.insts.pop(k)
            for h in gone.hooks:
                self.clean_up(h)

    def draw(self, v, up, key, ctx):
        if v is None or isinstance(v, bool):
            return
        if isinstance(v, (str, int, float)):
            up.add(N("#", text=self.text(v), span=up.span, path=up.path))
        elif isinstance(v, Elem):
            self.element(v, up, key, ctx)
        elif isinstance(v, (list, tuple)):
            used: dict = {}
            for i, x in enumerate(v[:400]):
                k = self.text(x.key) if isinstance(x, Elem) and x.key is not None else str(i)
                used[k] = used.get(k, 0) + 1
                self.draw(x, up, f"{key}.{k}" + (f"#{used[k]}" if used[k] > 1 else ""), ctx)
        elif isinstance(v, Sym):
            if v.tag != "bool":
                for n in self.pieces(v, None, None):
                    n.span, n.path = up.span, up.path
                    up.add(n)
        elif isinstance(v, N):
            up.add(v)
        elif isinstance(v, Obj) and v.tag in ("date", "url", "params"):
            self.draw(self.text(v), up, key, ctx)

    def element(self, e, up, key, ctx):
        t = e.type
        if t is None:
            self.draw(e.props.get("children"), up, key, ctx)
        elif isinstance(t, str):
            self.host(e, t, up, key, ctx)
        elif isinstance(t, Fn):
            self.component(e, up, key, ctx, lambda: self.call_fn(t, [self.props_of(t, e.props), e.props.get("ref")], {}, self.site(e), Env(None, e.path)), t)
        elif isinstance(t, Cls):
            self.component(e, up, key, ctx, lambda: self.class_render(e, t), t)
        elif isinstance(t, Native):
            self.draw(t.fn([e.props], {}), up, key, ctx)
        elif isinstance(t, Obj):
            self.special(e, t, up, key, ctx)
        elif isinstance(t, Ext):
            self.lib_element(t.name, e, up, key, ctx)
        else:
            self.box(e, up, key, ctx, e.name or "component")

    @staticmethod
    def site(e):
        return ir.Name(e.span or (1, 0, 1, 0), e.name or "component")

    def special(self, e, t, up, key, ctx):
        k, f = t.tag, t.fields
        if k == "provider":
            self.draw(e.props.get("children"), up, key, {**ctx, id(f["of"]): e.props.get("value")})
        elif k == "context":                                    # React 19: <ThemeContext value=...>
            self.draw(e.props.get("children"), up, key, {**ctx, id(t): e.props.get("value")})
        elif k == "consumer":
            fn = e.props.get("children")
            self.draw(self.call(fn, [ctx.get(id(f["of"]), f["of"].fields["default"])], {}, self.site(e), Env(None, e.path)), up, key, ctx)
        elif k == "memo":
            self.element(Elem(f["of"], e.props, e.key, e.span, e.path, e.name, e.rep), up, key, ctx)
        elif k == "lazy":
            if "of" not in f:
                m = self.call(f["load"], [], {}, self.site(e), Env(None, e.path))
                f["of"] = m.get("default", m) if isinstance(m, dict) else m
            self.element(Elem(f["of"], e.props, e.key, e.span, e.path, e.name, e.rep), up, key, ctx)
        elif k == "asset":
            self.host(Elem("img", {**e.props, "src": t}, None, e.span, e.path, "img", e.rep), "img", up, key, ctx)
        else:
            self.lib_special(e, t, up, key, ctx)

    def component(self, e, up, key, ctx, run, t=None, name=""):
        sid = getattr(t, "sid", "") or ""
        s = self.p.symbol(sid) if sid else None
        ident = f"{key}/{sid or name or e.name}"
        i = self.insts.get(ident)
        if i is None:
            i = self.insts[ident] = Inst(ident)
        i.name = s.name if s is not None and re.match(r"[A-Z]\w", s.name) else e.name or name or (s.name if s else "Component")
        i.sid, i.path, i.span = sid, s.path if s else e.path, s.name_span if s else e.span
        i.gen, i.cursor, i.effects, i.error, i.props, i.lib = self.gen, 0, [], None, e.props, t is None
        i.up, i.depth, i.order = self.parent, self.parent.depth + 1 if self.parent else 0, len(self.order)
        self.order.append(i)
        keep = self.cur, self.ctx, self.limit
        self.cur, self.ctx, self.limit = i, ctx, min(self.steps + self.PER_COMPONENT, self.MAX_STEPS)
        out = None
        try:
            out = run()
        except Thrown as x:
            i.error = self.text(x.value) or "error"
        except (Budget, RecursionError):
            i.error = "This component does more work than CodeLens allows itself, so it is not drawn."
            self.depth = 0
        finally:
            self.cur, self.ctx, self.limit = keep
        if i.depth > 150:
            i.error = "Components inside components without end."
        if i.error:
            up.add(N("cl-error", {"data-name": i.name}, [N("#", text=i.error)], e.span, e.path)).comp = i
        else:
            above, self.parent = self.parent, i
            first = len(up.kids)
            try:
                self.draw(out, up, ident, ctx)
            finally:
                self.parent = above
            if e.rep is not None:
                for n in up.kids[first:]:
                    n.rep = n.rep or e.rep
        self.pending += i.effects

    def props_of(self, fn, props):
        """Component.defaultProps, the older way to give defaults."""
        if fn.sid not in self.defaults:
            d, found = self.p.symbol(fn.sid), {}
            if d is not None and "defaultProps" in self.p.detail(d.path).text:
                for s in self.p.detail(d.path).file.body:
                    if isinstance(s, ir.Assign) and isinstance(s.targets[0], ir.Attr) and s.targets[0].name == "defaultProps" and isinstance(s.targets[0].obj, ir.Name) and s.targets[0].obj.id == d.name:
                        v = self.eval(s.value, Env(None, d.path))
                        found = v if isinstance(v, dict) else {}
            self.defaults[fn.sid] = found
        more = {k: v for k, v in self.defaults[fn.sid].items() if props.get(k) is None}
        return {**props, **more} if more else props

    def host(self, e, tag, up, key, ctx):
        n = up.add(N(tag, {}, None, e.span, e.path))
        n.comp, n.rep = self.parent, e.rep
        for k, v in e.props.items():
            if k == "children" or k == "…" or v is None:
                continue
            m = re.match(r"on([A-Z]\w*)$", k)
            if m:
                kind = m[1].lower().removesuffix("capture") if m[1] != "GotPointerCapture" else m[1].lower()
                n.on[EVENTS.get(kind, kind)] = [v]
            elif k == "ref":
                self.set_ref(v, n, e)
            elif k in ("className", "class"):
                n.attrs["class"] = self.class_text(v)
            elif k == "style":
                n.attrs["style"] = self.style_of(v)
            elif k == "dangerouslySetInnerHTML":
                h = v.get("__html") if isinstance(v, dict) else v
                for x in self.html_nodes(h, self.site(e), Env(None, e.path)):
                    n.add(x)
            elif k in ("action", "formAction") and isinstance(v, (Fn, Native)):
                n.on["submit" if k == "action" else "click"] = [Native(lambda a, kw, f=v: self.call(f, [self.web_object("FormData", [a[0].get("form") or n], *self.here)], {}, *self.here), "action")]
            elif k in BOOLEAN:
                n.attrs[k] = bool(self.truthy(v))
            elif isinstance(v, Obj) and v.tag == "asset":
                n.attrs[k] = "asset:" + v.fields["src"]
            elif isinstance(v, (Elem, Fn, Native, N, dict, list, Obj)):
                continue
            else:
                n.attrs[k] = self.plain(v)
        if tag in ("input", "textarea", "select"):
            n.key = key
            if "value" not in e.props and "checked" not in e.props and key in self.typed:
                n.live = self.typed[key]
                n.attrs["checked" if isinstance(n.live, bool) else "value"] = n.live
        self.draw(e.props.get("children"), n, key, ctx)
        return n

    def class_text(self, v):
        s = self.text(v) if v is not None and not isinstance(v, (bool, dict, list)) else ""
        return " ".join(re.sub(r"\S*\{[^{}]*\}\S*", " ", s).split())

    def style_of(self, v):
        if isinstance(v, (list, tuple)):                          # React Native: style={[a, b && c]}
            out = {}
            for x in v:
                s = self.style_of(x)
                out.update(s if isinstance(s, dict) else {})
            return out
        if isinstance(v, dict):
            return {k: x if isinstance(x, (str, int, float)) else re.sub(r"\{[^{}]*\}", "0", x.label) if isinstance(x, Sym) and x.tag == "text" else "" for k, x in v.items() if isinstance(k, str) and x is not None and not isinstance(x, bool)}
        return v if isinstance(v, str) else {}

    def set_ref(self, ref, n, e):
        if isinstance(ref, dict):
            ref["current"] = n
        elif isinstance(ref, (Fn, Native)):
            self.run_fn(ref, [n], Env(None, e.path), self.site(e))

    def box(self, e, up, key, ctx, name, note=""):
        """Something from a library CodeLens does not know: a labelled frame, with whatever was put inside it."""
        n = up.add(N("cl-box", {"data-name": name, "data-note": note}, None, e.span, e.path))
        n.comp, n.rep = self.parent, e.rep
        for k, v in e.props.items():
            if re.match(r"on(Click|Press|Change|Select|Submit)$", k) and isinstance(v, (Fn, Native)):
                n.on[{"press": "click"}.get(k[2:].lower(), k[2:].lower())] = [v]
        self.draw(e.props.get("children"), n, key, ctx)
        for k, v in e.props.items():
            if k != "children" and isinstance(v, Elem):
                self.draw(v, n, f"{key}:{k}", ctx)

    # --------------------------------------------------------------------- hooks

    def hook(self, kind, node):
        """The next slot of the running component. React also finds state by order: that is why hooks must not be in an if."""
        i = self.cur
        if i is None:
            return {"kind": kind, "new": True}                 # a hook outside a component: forget it afterwards
        if i.cursor < len(i.hooks):
            h = i.hooks[i.cursor]
            h["new"] = False
        else:
            h = {"kind": kind, "new": True, "inst": i, "name": "", "node": node, "path": self.here_path}
            i.hooks.append(h)
        i.cursor += 1
        return h

    here_path = ""

    def name_of(self, node, second=False):
        t = self.targets.get(id(node))
        if isinstance(t, (ir.TupleLit, ir.ListLit)) and t.items:
            t = t.items[0] if isinstance(t.items[0], ir.Name) else t.items[-1]
        return t.id if isinstance(t, ir.Name) else ""

    def set_hook(self, h, new, node, env):
        old = h.get("value")
        if isinstance(new, (Fn, Native)) and h["kind"] == "state":
            new = self.call(new, [old], {}, node, env)
        if self.same_value(old, new):
            return
        h["value"] = new
        self.dirty = True
        i = h.get("inst")
        self.note("state", f"{h['name'] or 'state'} = {self.show(new)}", node, env, comp=i.name if i else "", name=h["name"], before=self.show(old))

    def same_value(self, a, b):
        return a is b or self.same(a, b)

    def changed(self, old, new):
        if not isinstance(old, list) or not isinstance(new, list) or len(old) != len(new):
            return True
        return any(not self.same_value(a, b) for a, b in zip(old, new))

    def run_effect(self, inst, h, fn, node, env):
        self.clean_up(h)
        try:
            r = self.call(fn, [], {}, node, env)
            h["clean"] = r if isinstance(r, (Fn, Native)) else None
        except Thrown as x:
            self.note("error", self.text(x.value), node, env)
        except (Budget, RecursionError):
            self.depth = 0
            self.note("warn", f"An effect of {inst.name} does more work than CodeLens allows itself.", node, env)

    def clean_up(self, h):
        fn = h.pop("clean", None)
        if isinstance(fn, Fn):
            try:
                self.call(fn, [], {}, fn.node, Env(None, fn.path))
            except (Thrown, Budget, RecursionError):
                self.depth = 0

    def add_effect(self, fn, deps, node, env):
        h = self.hook("effect", node)
        if h["new"] or self.changed(h.get("deps"), deps):
            if self.cur is not None:
                self.cur.effects.append((self.cur, h, fn, node, env))
        h["deps"] = list(deps) if isinstance(deps, (list, tuple)) else None

    def react_call(self, name, args, kw, node, env):
        a = args[0] if args else None
        b = args[1] if len(args) > 1 else None
        self.here_path = env.path
        if name == "useState":
            h = self.hook("state", node)
            if h["new"]:
                h["name"], h["value"] = self.name_of(node), self.call(a, [], {}, node, env) if isinstance(a, (Fn, Native)) else a
                h["set"] = Native(lambda x, k: self.set_hook(h, x[0] if x else None, *self.here), "set " + h["name"])
            return [h["value"], h["set"]]
        if name == "useReducer":
            h = self.hook("reducer", node)
            if h["new"]:
                h["name"] = self.name_of(node)
                h["value"] = self.call(args[2], [b], {}, node, env) if len(args) > 2 and isinstance(args[2], (Fn, Native)) else b

                def dispatch(x, k):
                    n, v = self.here
                    self.note("dispatch", self.show(x[0] if x else None), n, v)
                    self.set_hook(h, self.call(h["fn"], [h["value"], x[0] if x else None], {}, n, v), n, v)
                h["set"] = Native(dispatch, "dispatch")
            h["fn"] = a
            return [h["value"], h["set"]]
        if name in ("useEffect", "useLayoutEffect", "useInsertionEffect"):
            self.add_effect(a, b, node, env)
            return None
        if name == "useRef":
            h = self.hook("ref", node)
            if h["new"]:
                h["value"], h["name"] = {"current": a}, self.name_of(node)
            return h["value"]
        if name in ("useMemo", "useCallback"):
            h = self.hook("memo", node)
            if h["new"] or self.changed(h.get("deps"), b):
                h["value"], h["deps"] = self.call(a, [], {}, node, env) if name == "useMemo" else a, b
            return h["value"]
        if name == "useContext" or name == "use" and isinstance(a, Obj) and a.tag == "context":
            if not isinstance(a, Obj) or a.tag != "context":
                return Sym("context")
            v = self.ctx.get(id(a), a.fields["default"])
            return Sym(self.name_of(node) or "context", "prop") if v is None and self.loose else v
        if name == "use":
            return a
        if name == "useId":
            h = self.hook("id", node)
            if h["new"]:
                self.counter += 1
                h["value"] = f"r{self.counter}"
            return h["value"]
        if name in ("useTransition", "useActionState", "useFormState"):
            if name == "useTransition":
                return [False, Native(lambda x, k: self.run_fn(x[0] if x else None, [], self.here[1], self.here[0]))]
            h = self.hook("state", node)
            if h["new"]:
                h["name"], h["value"] = self.name_of(node), b
                h["set"] = Native(lambda x, k: self.set_hook(h, self.call(h["fn"], [h["value"], *x], {}, *self.here), *self.here), "action")
            h["fn"] = a
            return [h["value"], h["set"], False]
        if name in ("useDeferredValue", "useEffectEvent", "useDebugValue", "cache", "experimental_useEffectEvent"):
            return a
        if name == "useOptimistic":
            return [a, Native(lambda x, k: None)]
        if name == "useSyncExternalStore":
            return self.call(b, [], {}, node, env)
        if name == "useImperativeHandle":
            if isinstance(a, dict):
                a["current"] = self.call(b, [], {}, node, env)
            return None
        if name == "createContext":
            t = self.targets.get(id(node))
            return Obj("", {"default": a, "name": t.id if isinstance(t, ir.Name) else ""}, "context")
        if name in ("memo", "forwardRef", "observer"):
            return Obj("", {"of": a}, "memo")
        if name == "lazy":
            return Obj("", {"load": a}, "lazy")
        if name == "createRef":
            return {"current": None}
        if name == "startTransition" or name == "flushSync" or name == "act":
            return self.call(a, [], {}, node, env)
        if name in ("createElement", "jsx", "jsxs", "cloneElement"):
            if name == "cloneElement" and not isinstance(a, Elem):
                return a
            props = dict(b) if isinstance(b, dict) else {}
            kids = args[2:]
            if kids and name not in ("jsx", "jsxs"):
                props["children"] = kids[0] if len(kids) == 1 else list(kids)
            key = props.pop("key", None)
            if name == "cloneElement":
                r = a.copy(**props)
                r.key = key if key is not None else a.key
                return r
            label = a if isinstance(a, str) else a.name.split(".")[-1] if isinstance(a, Ext) else self.p.symbol(a.sid).name if getattr(a, "sid", "") and self.p.symbol(a.sid) else "component"
            return Elem(a if not (isinstance(a, Ext) and a.name.endswith("Fragment")) else None, props, key, node.span, env.path, label)
        if name == "isValidElement":
            return isinstance(a, Elem)
        if name == "createPortal":
            return a
        if name.startswith("Children."):
            leaf, xs = name[9:], [x for x in (a if isinstance(a, list) else [a]) if x is not None and not isinstance(x, bool)]
            if leaf in ("map", "forEach"):
                return [self.call(b, [x, i], {}, node, env) for i, x in enumerate(xs)]
            return len(xs) if leaf == "count" else xs[0] if leaf == "only" and xs else xs
        return MISSING

    # ---------------------------------------------------------- class components

    def class_render(self, e, cls):
        h = self.hook("class", None)
        props = self.props_of(cls, e.props)
        if h["new"]:
            o = h["value"] = Obj(cls.sid, {"props": props, "state": {}, "refs": {}, "*hook": h}, "component")
            h["name"] = "state"
            self.construct(o, cls.sid, [props], {}, self.site(e), Env(None, e.path))
        o = h["value"]
        o.fields["props"] = props
        site, env = self.site(e), Env(None, e.path)
        if h["new"] and self.method(cls.sid, "componentDidMount"):
            self.cur.effects.append((self.cur, h, Native(lambda a, k: self.call(self.getattr(o, "componentDidMount", site, env), [], {}, site, env)), site, env))
        return self.call(self.getattr(o, "render", site, env), [], {}, site, env)

    def set_class_state(self, o, args):
        v, node, env = args[0] if args else None, *self.here
        cur = o.fields.get("state")
        if isinstance(v, (Fn, Native)):
            v = self.call(v, [cur, o.fields.get("props")], {}, node, env)
        if isinstance(v, dict):
            new = {**(cur if isinstance(cur, dict) else {}), **v}
            if any(not self.same_value(cur.get(k) if isinstance(cur, dict) else MISSING, x) for k, x in v.items()):
                o.fields["state"] = new
                self.dirty = True
                h = o.fields["*hook"]
                for k, x in v.items():
                    self.note("state", f"{k} = {self.show(x)}", node, env, comp=h["inst"].name, name=k, before=self.show(cur.get(k) if isinstance(cur, dict) else None))
        if len(args) > 1:
            self.run_fn(args[1], [], env, node)
        return None

    def construct(self, o, cls, args, kw, node, env):
        """JavaScript classes: fields first (their arrow functions keep `this`), then the constructor."""
        s = self.p.symbol(cls)
        if not self.is_js(s.path):
            return super().construct(o, cls, args, kw, node, env)
        for c in [cls, *[a for a in self.p.linker.ancestors(cls) if a in self.p.linker.classes]][::-1]:
            t = self.p.symbol(c)
            _, body = self.p.function(c)
            inner = Env(None, t.path, {"this": o, "*class": c})
            for x in getattr(body, "body", ()):
                if isinstance(x, ir.Assign) and len(x.targets) == 1 and isinstance(x.targets[0], ir.Name):
                    o.fields[x.targets[0].id] = self.eval(x.value, inner) if x.value is not None else None
        ctor = self.method(cls, "constructor")
        if ctor is not None:
            d, fn = self.p.function(ctor)
            self.call_fn(Fn(fn, Env(None, self.p.symbol(ctor).path), self.p.symbol(ctor).path, o, ctor, self.p.symbol(ctor).cls), args, kw, node, env)

    # ------------------------------------------------------------ what is outside

    def attr_hook(self, o, name, node, env):
        if isinstance(o, Elem):
            return {"props": o.props, "type": o.type, "key": o.key}.get(name)
        if isinstance(o, Obj):
            if o.tag == "context":
                if name == "Provider":
                    return Obj("", {"of": o}, "provider")
                if name == "Consumer":
                    return Obj("", {"of": o}, "consumer")
                return o.fields.get(name)
            if o.tag == "component":
                if name == "setState":
                    return Native(lambda a, k: self.set_class_state(o, a), "setState")
                if name == "forceUpdate":
                    def force(a, k):
                        self.dirty = True
                    return Native(force)
        if isinstance(o, Sym) and o.tag == "prop" and o.label == "props":
            return Sym(name, "prop")
        if isinstance(o, (Fn, Native)) and name in ("bind", "call", "apply"):
            if name == "bind":
                if isinstance(o, Native) or not o.node.is_arrow and not o.this:
                    def bind(a, k):
                        if isinstance(o, Native):
                            return o
                        f = Fn(o.node, o.env, o.path, a[0] if a else None, o.sid, o.cls)
                        return f if len(a) < 2 else Native(lambda b, k2: self.call(f, [*a[1:], *b], k2, *self.here))
                    return Native(bind)
                return Native(lambda a, k: o if len(a) < 2 else Native(lambda b, k2: self.call(o, [*a[1:], *b], k2, *self.here)))
            return Native(lambda a, k: self.call(o, list(a[1:]) if name == "call" else self.items(a[1]) if len(a) > 1 else [], {}, *self.here))
        return super().attr_hook(o, name, node, env)

    def call_ext(self, name, args, kw, node, env):
        head, _, leaf = name.partition(".")
        if head in ("react", "react-dom", "react/jsx-runtime", "preact", "preact/hooks", "react-dom/client", "React", "ReactDOM", "@wordpress/element", "preact/compat"):
            r = self.react_call(leaf.removeprefix("default."), args, kw, node, env)
            if r is not MISSING:
                return r
        r = self.lib_call(name, args, kw, node, env)
        return r if r is not MISSING else self.global_call(name, args, kw, node, env)

    def lib_call(self, name, args, kw, node, env):
        return MISSING

    def lib_element(self, name, e, up, key, ctx):
        if name.split(".")[-1] in ("Fragment", "StrictMode", "Suspense", "Profiler"):
            return self.draw(e.props.get("children"), up, key, ctx)
        self.box(e, up, key, ctx, name.split(".")[-1])

    def lib_special(self, e, t, up, key, ctx):
        self.box(e, up, key, ctx, e.name)
