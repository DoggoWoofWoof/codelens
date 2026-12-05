"""Neural network -> architecture diagram, without importing torch.

`__init__` is interpreted to find the layers, then `forward` is interpreted with a pretend tensor that only
knows its shape. Every layer it meets becomes a block; skip connections, loops over layers and concatenations
appear by themselves, because the code is really being followed rather than pattern-matched.
"""
from __future__ import annotations

import re

from .. import ir
from ..passes.tour import is_test
from ..evaluator import MISSING, Budget, Cls, Env, Ext, Fn, Interp, Native, Obj, ReturnX, Sym, Thrown
from . import layers as L
from .layers import Dim, ShapeError, show

SIZES = [32, 28, 64, 224, 128, 256, 96, 48, 227, 299, 512, 16]
BACKBONES = {"resnet18": 512, "resnet34": 512, "resnet50": 2048, "resnet101": 2048, "resnet152": 2048, "vgg16": 4096, "vgg19": 4096, "mobilenet_v2": 1280, "efficientnet_b0": 1280,
             "densenet121": 1024, "vit_b_16": 768, "convnext_tiny": 768, "googlenet": 1024, "inception_v3": 2048, "resnext50_32x4d": 2048, "wide_resnet50_2": 2048}
TORCH = re.compile(r"^(torch\.nn\.(modules\.\w+\.)?|nn\.|torch_geometric\.nn\.([\w.]+\.)?|torch\.nn\.utils\.(parametrizations\.)?)(\w+)$")
KERAS = re.compile(r"(^|\.)(layers\.([\w.]+\.)?|tensorflow_addons\.layers\.|keras_contrib\.[\w.]+\.)(\w+)$")
MODEL_BASES = ("nn.Module", "LightningModule", "keras.Model", "keras.models.Model", "layers.Layer", "MessagePassing", "tf.Module", "PreTrainedModel", "ModelMixin", "keras.Sequential")
ELEMENTWISE = {"relu": "ReLU", "gelu": "GELU", "leaky_relu": "LeakyReLU", "elu": "ELU", "silu": "SiLU", "sigmoid": "Sigmoid", "tanh": "Tanh", "softmax": "Softmax", "log_softmax": "LogSoftmax", "dropout": "Dropout",
               "softplus": "Softplus", "normalize": "normalize", "layer_norm": "LayerNorm", "batch_norm": "BatchNorm", "mish": "Mish", "hardswish": "Hardswish", "selu": "SELU", "relu6": "ReLU6", "logsigmoid": "LogSigmoid", "dropout2d": "Dropout"}
QUIET = {"to", "cuda", "cpu", "float", "double", "half", "type", "type_as", "contiguous", "clone", "detach", "requires_grad_", "bool", "long", "int", "clamp", "clip", "abs", "sqrt", "exp", "log", "pow", "neg", "add_", "mul_", "clamp_min", "clamp_max", "masked_fill",
         "masked_fill_", "round", "sign", "square", "nan_to_num", "roll", "flip", "cumsum", "triu", "tril", "zero_", "fill_", "data", "sin", "cos", "rsqrt", "log1p", "expm1", "reciprocal", "floor", "ceil", "relu_", "cast", "fill_diagonal_"}


class Restart(Exception):
    """We learned something about the inputs: run again from the start."""


class Shape(tuple):
    """x.shape, remembering how many dimensions x was guessed to have."""


class Tensor:
    __slots__ = ("shape", "node", "origin", "param", "label")

    def __init__(self, shape, node=None, origin=None, param=None, label=""):
        self.shape, self.node, self.origin, self.param, self.label = shape, node, origin, param, label


class Layer:
    __slots__ = ("name", "args", "span", "path", "keras", "inner", "params", "counted", "text")

    def __init__(self, name, args, span, path, keras=False, inner=None):
        self.name, self.args, self.span, self.path, self.keras, self.inner = name, args, span, path, keras, inner
        self.params, self.counted, self.text = None, False, ""


class ModelInterp(Interp):
    MAX_STEPS = 250_000

    def __init__(self, project, hyper, inputs, size):
        super().__init__(project)
        self.hyper, self.inputs, self.size = hyper, inputs, size
        self.nodes, self.edges, self.groups = [], [], []
        self.stack: list = []                 # open groups
        self.recording = False
        self.problems: list = []
        self.input_nodes: dict = {}
        self.ranks: dict = {}
        self.fixed: set = set()               # inputs whose shape came from the user
        self.asked: dict = {}                 # hyper-parameters we had to find a value for
        self.notes: set = set()
        self.B, self.N, self.E = Dim(8, "B"), Dim(24, "N"), Dim(60, "E")
        self.graph = False                    # the model takes a graph, so rows are nodes and not a batch

    # ------------------------------------------------------------ graph building

    def add(self, kind, label, shape, inputs, span, path, params=0, detail="", title=""):
        n = {"id": len(self.nodes), "kind": kind, "label": label, "title": title, "shape": None if shape is None else [show(d) for d in shape], "in": [None if t.shape is None else [show(d) for d in t.shape] for t in inputs[:3]],
             "params": params, "detail": detail, "span": span, "path": path, "group": self.stack[-1] if self.stack else None, "problem": ""}
        self.nodes.append(n)
        for t in inputs:
            self.source(t, span, path)
            if t.node is not None and not any(e["from"] == t.node and e["to"] == n["id"] for e in self.edges):
                self.edges.append({"from": t.node, "to": n["id"], "shape": None if t.shape is None else [show(d) for d in t.shape]})
        return n

    def source(self, t, span, path):
        """Inputs and learned parameters get their block the first time they are used."""
        if t.node is None and t.origin in self.input_nodes:
            t.node = self.input_nodes[t.origin]
        elif t.node is None and (t.origin or t.param is not None):
            keep, self.stack = self.stack, [] if t.origin else self.stack
            if t.param is not None:
                n = self.add("param", t.label or "learned values", t.shape, [], t.param[0], t.param[1], L.mul(t.shape) if t.shape else None, "learned")
            else:
                n = self.add("input", t.origin, t.shape, [], span, path, 0, "input")
                self.input_nodes[t.origin] = n["id"]
            self.stack = keep
            t.node = n["id"]

    def group(self, label, cls, span, path):
        g = {"id": f"g{len(self.groups)}", "label": label, "cls": cls, "span": span, "path": path, "parent": self.stack[-1] if self.stack else None, "repeat": 1}
        self.groups.append(g)
        self.stack.append(g["id"])
        return g

    def problem(self, node, text):
        node["problem"] = text
        self.problems.append(text)

    def known(self, t, guess, why=""):
        """This tensor's shape is needed. If it is a model input we have not pinned down yet, take the hint."""
        if t.shape is None and t.origin and t.origin not in self.inputs:
            self.inputs[t.origin] = guess
            raise Restart()
        if t.shape is None and t.node is not None:           # the same, but the input went through a few + and relu first
            seen, todo, found = set(), [t.node], set()
            while todo:
                n = self.nodes[todo.pop()]
                if n["id"] in seen:
                    continue
                seen.add(n["id"])
                if n["kind"] == "input":
                    found.add(n["label"])
                elif n["kind"] in ("act", "norm", "drop", "merge", "other") and n["label"] != "concatenate":
                    todo += [e["from"] for e in self.edges if e["to"] == n["id"] and e["shape"] is None]
            if len(found) == 1 and not found & self.inputs.keys():
                self.inputs[found.pop()] = guess
                raise Restart()
        return t.shape

    # -------------------------------------------------------------------- layers

    def call_ext(self, name, args, kw, node, env):
        leaf = name.split(".")[-1]
        base = name.replace("()", "")
        m = TORCH.match(name)
        if m and (leaf in L.SIG or leaf in ("Sequential", "ModuleList", "ModuleDict", "Parameter", "ParameterList", "Module", "spectral_norm", "weight_norm") or "geometric" in name and leaf[:1].isupper()):
            return self.torch_layer(leaf, args, kw, node, env)
        if KERAS.search(name) and leaf[:1].isupper():
            return self.keras_layer(leaf, args, kw, node, env)
        if leaf == "Input" and not self.is_js(env.path) and ("keras" in name or "layers" in name or name == "Input"):
            shape = kw.get("shape") or kw.get("batch_shape") or (args[0] if args else None)
            shape = [x if isinstance(x, int) else None for x in (shape if isinstance(shape, (list, tuple)) else [shape])]
            label = kw.get("name") if isinstance(kw.get("name"), str) else "input"
            t = Tensor([self.B, *shape] if "batch_shape" not in kw else shape)
            if self.recording:
                t.node = self.add("input", label, t.shape, [], node.span, env.path, 0, "input")["id"]
            return t
        if leaf in ("Model", "Functional") and ("keras" in name or "models" in name) and (args or kw):
            ins, outs = kw.get("inputs", args[0] if args else None), kw.get("outputs", args[1] if len(args) > 1 else None)
            return Obj("", {"out": outs, "in": ins, "label": kw.get("name") if isinstance(kw.get("name"), str) else "model"}, "kmodel")
        if leaf == "Sequential":                            # keras.Sequential / unresolved
            items = args[0] if args and isinstance(args[0], list) else list(args)
            o = Obj("", {"*items": [], "cur": None, "where": (node.span, env.path)}, "ksequential")
            for x in items:
                self.keras_add(o, x, node, env)
            return o
        if leaf in BACKBONES and ("torchvision" in name or "models" in name or "timm" in name):
            return self.backbone(leaf, BACKBONES[leaf], node, env)
        if leaf == "create_model" and args and isinstance(args[0], str):
            return self.backbone(args[0], BACKBONES.get(args[0].split(".")[0]), node, env)
        if leaf == "from_pretrained":
            nm = args[0] if args and isinstance(args[0], str) else self.label(args[0]) if args else "pretrained"
            h = 1024 if "large" in nm else 384 if "MiniLM" in nm or "small" in nm else 768
            o = Obj("", {"label": nm.split("/")[-1], "hidden": h, "where": (node.span, env.path), "config": Obj("", {"hidden_size": h, "d_model": h, "n_embd": h}, "cfg")}, "transformer_hub")
            return o
        if leaf == "OrderedDict" and args:
            return args[0] if isinstance(args[0], (list, dict)) else {}
        if leaf == "deepcopy" or leaf == "copy":
            return self.clone(args[0]) if args else None
        ts = [x for x in [*args, *kw.values()] if isinstance(x, Tensor)]
        if any(isinstance(x, (list, tuple)) and any(isinstance(y, Tensor) for y in x) for x in args):
            ts += [y for x in args if isinstance(x, (list, tuple)) for y in x if isinstance(y, Tensor)]
        if ts:
            return self.op(leaf, ts, args, kw, node, env)
        return self.make(base, leaf, args, kw, node, env)

    def clone(self, x):
        if isinstance(x, Layer):
            return Layer(x.name, dict(x.args), x.span, x.path, x.keras, x.inner)
        if isinstance(x, Obj):
            return Obj(x.cls, {k: self.clone(v) if isinstance(v, (Layer, Obj, list)) else v for k, v in x.fields.items()}, x.tag)
        if isinstance(x, list):
            return [self.clone(y) for y in x]
        return x

    def make(self, name, leaf, args, kw, node, env):
        """Functions that create a tensor from nothing, plus a little maths."""
        if name.startswith(("torch.", "numpy.", "tensorflow.", "np.", "tf.")) or name in ("zeros", "ones"):
            if leaf in ("zeros", "ones", "randn", "rand", "empty", "full", "normal", "truncated_normal"):
                s = kw.get("size") or kw.get("shape") or (args[0] if args and isinstance(args[0], (list, tuple)) else [a for a in args if isinstance(a, int) or isinstance(a, Sym)])
                s = [x if isinstance(x, int) else None for x in s] if isinstance(s, (list, tuple)) else None
                return Tensor(s, label=leaf)
            if leaf == "arange" or leaf == "linspace":
                n = args[2] if leaf == "linspace" and len(args) > 2 else args[0] if len(args) == 1 else (args[1] - args[0]) // (args[2] if len(args) > 2 and isinstance(args[2], int) and args[2] else 1) if len(args) > 1 and all(isinstance(a, int) for a in args[:2]) else None
                return Tensor([n if isinstance(n, int) else None], label=leaf)
            if leaf in ("eye",):
                return Tensor([args[0] if args and isinstance(args[0], int) else None] * 2, label=leaf)
            if leaf in ("tensor", "as_tensor", "array", "FloatTensor", "LongTensor", "Tensor") and args:
                s, x = [], args[0]
                while isinstance(x, (list, tuple)):
                    s.append(len(x))
                    x = x[0] if x else None
                return Tensor(s, label=leaf)
            if leaf in ("sqrt", "floor", "ceil", "log", "log2", "prod", "exp") and args and isinstance(args[0], (int, float, list, tuple)):
                return self.maths(leaf, args[0])
        if name.startswith("math.") and args:
            return self.maths(leaf, args[0]) if isinstance(args[0], (int, float)) else Sym(leaf)
        if leaf in ("int", "float", "str", "len", "range", "super", "print", "zip"):
            r = self.builtin(leaf, args, kw, node, env)
            return Sym(leaf) if r is MISSING else r
        return Ext(name + "()") if name[:1].islower() and "." in name else Sym(f"{leaf}()")

    @staticmethod
    def maths(leaf, x):
        import math
        try:
            return {"sqrt": math.sqrt, "floor": math.floor, "ceil": math.ceil, "log": math.log, "log2": math.log2, "exp": math.exp, "prod": lambda v: L.mul(list(v))}[leaf](x)
        except (KeyError, ValueError, TypeError, OverflowError):
            return Sym(leaf)

    def torch_layer(self, leaf, args, kw, node, env):
        if leaf in ("Sequential",):
            items = args
            if len(args) == 1 and isinstance(args[0], (dict, list)):
                items = list(args[0].values()) if isinstance(args[0], dict) else [x[1] if isinstance(x, (tuple, list)) and len(x) == 2 and isinstance(x[0], str) else x for x in args[0]]
            return Obj("", {"*items": list(items), "where": (node.span, env.path)}, "sequential")
        if leaf in ("ModuleList", "ParameterList"):
            return Obj("", {"*items": list(self.items(args[0])) if args else []}, "modulelist")
        if leaf == "ModuleDict":
            return dict(args[0]) if args and isinstance(args[0], dict) else {}
        if leaf == "Module":
            return Obj("", {}, "module")
        if leaf == "Parameter":
            t = args[0] if args else None
            return Tensor(t.shape if isinstance(t, Tensor) else None, param=(node.span, env.path), label="")
        if leaf in ("spectral_norm", "weight_norm"):
            return args[0] if args else Sym(leaf)
        a = L.bind(L.SIG.get(leaf, "in_channels out_channels"), args, kw)
        inner = next((x for x in (a.get("nn"), a.get("encoder_layer"), a.get("decoder_layer")) if isinstance(x, (Layer, Obj))), None)
        ly = Layer(leaf, a, node.span, env.path, False, inner)
        ly.params = L.torch_params(leaf, a)
        if leaf in ("TransformerEncoder", "TransformerDecoder") and isinstance(inner, Layer) and isinstance(a.get("num_layers"), int) and inner.params is not None:
            ly.params = inner.params * a["num_layers"]
        ly.text = self.arg_text(leaf, a)
        return ly

    def keras_layer(self, leaf, args, kw, node, env):
        if leaf == "Input" or leaf == "InputLayer":
            shape = kw.get("input_shape") or kw.get("shape") or (args[0] if args else ())
            ly = Layer("InputLayer", {"input_shape": shape}, node.span, env.path, True)
            return ly if leaf == "InputLayer" else self.call_ext("keras.Input", args, kw, node, env)
        a = L.bind(L.KERAS.get(leaf, ""), args, kw)
        inner = a.get("layer") if isinstance(a.get("layer"), Layer) else None
        ly = Layer(leaf, a, node.span, env.path, True, inner)
        ly.text = self.arg_text(leaf, a)
        return ly

    def arg_text(self, leaf, a):
        kind = L.KIND.get(leaf, "other")
        g = lambda k: self.short(a.get(k))
        if kind == "conv" and "kernel_size" in a:
            k = a.get("kernel_size")
            k = "×".join(map(str, k)) if isinstance(k, (list, tuple)) else f"{self.short(k)}×{self.short(k)}" if "1" not in leaf[-2:] else self.short(k)
            st = a.get("stride", a.get("strides", 1))
            io = f"{g('in_channels')} → {g('out_channels')}" if "in_channels" in a else f"{g('filters')} filters" if "filters" in a else ""
            extra = f", stride {self.short(st)}" if st not in (1, (1, 1), None) else ""
            extra += f", padding {self.short(a.get('padding'))}" if a.get("padding") not in (0, None, "valid", (0, 0)) else ""
            extra += f", {self.short(a['groups'])} groups" if a.get("groups") not in (1, None) else ""
            act = a.get("activation")
            return f"{io}, {k}{extra}" + (f", {self.short(act)}" if isinstance(act, (str, Ext)) else "")
        if leaf in ("Linear", "Dense"):
            return f"{g('in_features')} → {g('out_features')}" if leaf == "Linear" else f"{g('units')} units" + (f", {self.short(a['activation'])}" if isinstance(a.get("activation"), (str, Ext)) else "")
        if kind == "embed":
            return f"{g('num_embeddings') if 'num_embeddings' in a else g('input_dim')} entries × {g('embedding_dim') if 'embedding_dim' in a else g('output_dim')}"
        if kind == "graph" and "in_channels" in a:
            return f"{g('in_channels')} → {g('out_channels')}" + (f", {g('heads')} heads" if a.get("heads") not in (None, 1) else "")
        if kind == "recurrent" and "input_size" in a:
            return f"{g('input_size')} → {g('hidden_size')}" + (f", {g('num_layers')} layers" if a.get("num_layers") not in (1, None) else "") + (", both directions" if a.get("bidirectional") is True else "")
        if leaf == "MultiheadAttention":
            return f"{g('embed_dim')} wide, {g('num_heads')} heads"
        if leaf.startswith("Transformer") and "d_model" in a:
            return f"{g('d_model')} wide, {g('nhead')} heads, feed-forward {g('dim_feedforward')}"
        if leaf in ("TransformerEncoder", "TransformerDecoder"):
            return f"{g('num_layers')} × ({a['encoder_layer'].text if isinstance(a.get('encoder_layer'), Layer) else 'layer'})"
        if kind == "pool" and ("kernel_size" in a or "pool_size" in a):
            return f"{self.short(a.get('kernel_size', a.get('pool_size')))} at a time"
        if kind == "pool" and "output_size" in a:
            return f"to {g('output_size')}"
        if leaf.startswith(("Dropout", "Spatial")):
            p = a.get("p", a.get("rate"))
            return f"{p:.0%} off" if isinstance(p, (int, float)) else ""
        if leaf == "Activation":
            return g("activation")
        if kind == "norm":
            return next((self.short(a[k]) for k in ("num_features", "normalized_shape", "num_channels") if k in a), "")
        return ", ".join(f"{k}={self.short(v)}" for k, v in list(a.items())[:3] if isinstance(v, (int, float, str, tuple)) and v is not None and v != "")

    def short(self, v):
        if isinstance(v, Dim):
            return v.label
        if isinstance(v, (list, tuple)):
            return "(" + ", ".join(self.short(x) for x in v) + ")"
        return "?" if v is None else v.name.split(".")[-1] if isinstance(v, Ext) else self.label(v)

    def guess_input(self, t, ly):
        a, n = ly.args, ly.name
        rank = self.ranks.get(t.origin)
        S, B = self.size, self.B
        f = lambda k, d=None: a[k] if isinstance(a.get(k), int) else d
        if ly.keras:
            return [B, S, S, 3] if n.startswith(("Conv2D", "Max", "Aver", "Sepa", "Zero", "Resc")) else [B, 64] if n == "Embedding" else [B, 64, 32] if n in ("LSTM", "GRU", "Conv1D", "Bidirectional") else [B, 100]
        if n in ("Conv2d", "ConvTranspose2d"):
            side = S if n == "Conv2d" else 1 if (f("in_channels", 0) or 0) >= 64 and num1(a.get("stride")) == 1 else max(S // 8, 1)
            return [B, f("in_channels", 3), side, side]
        if n in ("Conv1d", "ConvTranspose1d"):
            return [B, f("in_channels", 1), 128]
        if n == "Conv3d":
            return [B, f("in_channels", 1), 16, S, S]
        if n in ("Linear", "LazyLinear", "LayerNorm", "BatchNorm1d", "Dropout"):
            w = f("in_features") or f("num_features") or (a.get("normalized_shape") if isinstance(a.get("normalized_shape"), int) else None) or 64
            return [self.N, w] if self.graph else [B, *[Dim(64, "T")] * ((rank or 2) - 2), w] if rank != 4 else [B, 3, S, S]
        if n == "Embedding":
            return [B, Dim(64, "T")] if rank != 1 else [B]
        if n in ("LSTM", "GRU", "RNN"):
            T = Dim(64, "T")
            return [B, T, f("input_size", 32)] if a.get("batch_first") is True else [T, B, f("input_size", 32)]
        if n in ("MultiheadAttention", "TransformerEncoderLayer", "TransformerEncoder", "Transformer", "TransformerDecoder", "TransformerDecoderLayer"):
            src = a if "d_model" in a or "embed_dim" in a else ly.inner.args if isinstance(ly.inner, Layer) else {}
            d = src.get("d_model") or src.get("embed_dim") or 64
            T = Dim(64, "T")
            return [B, T, d] if src.get("batch_first") is True else [T, B, d]
        if L.KIND.get(n) == "graph":
            w = f("in_channels")
            if w is None and isinstance(ly.inner, Obj):
                first = next((x for x in ly.inner.fields.get("*items", ()) if isinstance(x, Layer) and x.name == "Linear"), None)
                w = first.args.get("in_features") if first else None
            return [self.N, w or 32]
        if n == "BatchNorm2d" or "Pool2d" in n or "2d" in n:
            return [B, f("num_features", 3), S, S]
        if n == "Flatten":
            return [B, 1, 28, 28]
        return [B, 64]

    def apply(self, ly, args, kw, node, env, label):
        ts = [x for x in args if isinstance(x, Tensor)]
        if ly.keras and args and isinstance(args[0], (list, tuple)):
            ts = [x for x in args[0] if isinstance(x, Tensor)]
        if not ts:
            return Tensor(None)
        x = ts[0]
        self.known(x, self.guess_input(x, ly))
        kind, err = L.KIND.get(ly.name, "graph" if ly.name.endswith("Conv") else "other"), ""
        params = ly.params
        if ly.keras:
            params = 0
            if ly.name in ("Bidirectional", "TimeDistributed") and ly.inner is not None:
                shape, params = L.keras_shape(ly.inner.name, ly.inner.args, [x.shape]) if x.shape else (None, None)
                if ly.name == "Bidirectional" and shape:
                    shape, params = [*shape[:-1], shape[-1] * 2], params * 2 if params else params
            else:
                try:
                    shape, params = L.keras_shape(ly.name, ly.args, [t.shape for t in ts]) if all(t.shape for t in ts) and ly.name in L.KERAS else (x.shape if ly.name in L.KERAS else None, None)
                except ShapeError as e:
                    err, shape, params = e.args[0], e.args[1], None
                except (TypeError, IndexError, ValueError):
                    shape, params = None, None
        elif x.shape is None:
            shape = None
            for key in ("out_features", "out_channels", "embedding_dim", "hidden_size"):
                if key in ly.args and kind in ("linear", "graph"):
                    shape = None
        else:
            try:
                if ly.name in L.SIG:
                    shape = L.torch_shape(ly.name, ly.args, x.shape)
                else:
                    shape = [*x.shape[:-1], ly.args.get("out_channels")]
            except ShapeError as e:
                err, shape = e.args[0], e.args[1]
            except (TypeError, IndexError, ValueError, ZeroDivisionError):
                shape = None
            if ly.name in ("GINConv", "GINEConv") and ly.inner is not None:
                shape = self.inner_shape(ly.inner, x.shape)
                params = self.count(ly.inner)
            if ly.name == "MultiheadAttention" and ts:
                shape = list(ts[0].shape)
        if not self.recording:
            return Tensor(shape)
        if ly.counted:
            params = 0
        ly.counted = True
        n = self.add(kind, ly.name, shape, ts if kind in ("merge", "attention", "graph", "other") else ts[:1], ly.span, ly.path, params, ly.text, label if label != ly.name else "")
        n["use"] = {"span": node.span, "path": env.path}
        if err:
            self.problem(n, err)
        out = Tensor(shape, n["id"])
        if ly.name in ("LSTM", "RNN", "GRU") and not ly.keras:
            D = 2 if ly.args.get("bidirectional") is True else 1
            h = Tensor([num1(ly.args.get("num_layers")) * D, self.B, ly.args.get("hidden_size")], n["id"])
            return (out, (h, h)) if ly.name == "LSTM" else (out, h)
        if ly.name == "LSTMCell":
            return (out, out)
        if ly.name == "MultiheadAttention":
            return (out, Tensor(None, n["id"]))
        return out

    def inner_shape(self, m, shape):
        items = m.fields.get("*items", []) if isinstance(m, Obj) else [m]
        for x in items:
            if isinstance(x, Layer) and x.name == "Linear":
                shape = [*shape[:-1], x.args.get("out_features")]
        return shape

    def count(self, m):
        total = 0
        for x in m.fields.get("*items", []) if isinstance(m, Obj) else [m]:
            p = x.params if isinstance(x, Layer) else self.count(x) if isinstance(x, Obj) else 0
            if p is None:
                return None
            total += p
        return total

    # ------------------------------------------------------- calling modules

    def module_label(self, node):
        f = node.fn if isinstance(node, ir.Call) else node
        if isinstance(f, ir.Attr):
            return f.name
        if isinstance(f, ir.Name):
            return f.id
        if isinstance(f, ir.Index):
            b = f.obj
            return f"{b.name if isinstance(b, ir.Attr) else getattr(b, 'id', '')}[{f.index.value if isinstance(f.index, ir.Const) else 'i'}]"
        return ""

    def call(self, fn, args, kw, node, env):
        if isinstance(fn, Layer):
            lb = self.module_label(node)
            return self.apply(fn, args, kw, node, env, lb)
        if isinstance(fn, Tensor):
            return fn
        return super().call(fn, args, kw, node, env)

    def call_fn(self, fn, args, kw, node, env):
        if self.recording and any(isinstance(a, Tensor) and (a.node is not None or a.origin) for a in args) and fn.node.name not in ("forward", "call", "=>", "lambda") and isinstance(node, ir.Call):
            s = self.p.symbol(fn.sid) if fn.sid else None
            self.group(fn.node.name, s.qual if s else fn.node.name, fn.node.name_span if fn.node.name_span[0] else fn.node.span, fn.path)
            try:
                return super().call_fn(fn, args, kw, node, env)
            finally:
                self.stack.pop()
        return super().call_fn(fn, args, kw, node, env)

    def call_obj(self, o, args, kw, node, env):
        if o.tag in ("sequential", "modulelist", "ksequential"):
            return self.run_sequence(o, args, node, env)
        if o.tag == "kmodel":
            return self.opaque(o.fields.get("label", "model"), o.fields.get("out"), args, node, env)
        if o.tag == "backbone":
            t = next((a for a in args if isinstance(a, Tensor)), None)
            if t is None:
                return Tensor(None)
            self.known(t, [self.B, 3, 224, 224])
            head = next((v for k, v in o.fields.items() if k in ("fc", "classifier", "head", "heads")), None)
            width = o.fields.get("width")
            out = [self.B, width] if isinstance(head, Layer) and head.name == "Identity" else [self.B, 1000]
            n = self.add("other", o.fields["label"], out if not isinstance(head, Layer) or head.name == "Identity" or "out_features" not in head.args else [self.B, width], [t], *o.fields["where"], None, "ready-made backbone")
            r = Tensor([self.B, width] if isinstance(head, (Layer, Obj)) else out, n["id"])
            if isinstance(head, Layer) and head.name == "Linear" or isinstance(head, Obj) and head.tag == "sequential":
                return self.call(head, [r], {}, node, env)
            return r
        if o.tag == "transformer_hub":
            t = next((a for a in [*args, *kw.values()] if isinstance(a, Tensor)), None)
            if t is None:
                return Sym("output")
            self.known(t, [self.B, Dim(64, "T")])
            h = o.fields["hidden"]
            s = [*(t.shape or [self.B, None])[:2], h]
            n = self.add("other", o.fields["label"], s, [t], *o.fields["where"], None, "ready-made transformer")
            x = Tensor(s, n["id"])
            return Obj("", {"last_hidden_state": x, "pooler_output": Tensor([s[0], h], n["id"]), "logits": Tensor([*s[:2], None], n["id"]), "*items": [x, Tensor([s[0], h], n["id"])], "hidden_states": [x] * 13}, "hubout")
        if not o.cls:
            return next((a for a in args if isinstance(a, Tensor)), Sym("result"))
        s = self.p.symbol(o.cls)
        m = self.method(o.cls, "forward") or self.method(o.cls, "call") or self.method(o.cls, "__call__")
        if m is None:
            return next((a for a in args if isinstance(a, Tensor)), Sym("result"))
        ms = self.p.symbol(m)
        d, fn = self.p.function(m)
        lb = self.module_label(node)
        if self.recording:
            self.group(lb if lb not in ("", "super") else s.name, s.name, s.name_span, s.path)
        try:
            return Interp.call_fn(self, Fn(fn, Env(None, ms.path), ms.path, o, m, ms.cls), args, kw, node, env)
        finally:
            if self.recording:
                self.stack.pop()

    def run_sequence(self, o, args, node, env):
        x = args[0] if args else None
        items = o.fields.get("*items", [])
        many = len(items) > 1 and self.recording
        if many:
            span, path = o.fields.get("where") or (node.span, env.path)
            self.group(self.module_label(node) or "Sequential", "Sequential", span, path)
        try:
            for i, m in enumerate(items):
                x = self.call(m, [x], {}, ir.Call(node.span, ir.Name(node.span, f"{i}" if not isinstance(m, Layer) else m.name), [], []), env)
                if isinstance(x, tuple) and x and i < len(items) - 1 and isinstance(m, Layer):
                    x = x[0]
        finally:
            if many:
                self.stack.pop()
        return x

    def opaque(self, label, out, args, node, env):
        ts = [a for x in args for a in (x if isinstance(x, (list, tuple)) else [x]) if isinstance(a, Tensor)]
        outs = out if isinstance(out, (list, tuple)) else [out]
        res = []
        n = self.add("other", label, outs[0].shape if outs and isinstance(outs[0], Tensor) else None, ts, node.span, env.path, 0, "a model built above")
        for t in outs:
            res.append(Tensor(t.shape if isinstance(t, Tensor) else None, n["id"]))
        return res if isinstance(out, (list, tuple)) else res[0]

    def keras_add(self, o, ly, node, env):
        o.fields["*items"].append(ly)
        cur = o.fields.get("cur")
        if isinstance(ly, Tensor):
            o.fields["cur"] = ly
            return
        if isinstance(ly, Obj) and ly.tag in ("ksequential", "kmodel"):
            o.fields["cur"] = self.opaque(ly.fields.get("label", "model"), ly.fields.get("cur") or ly.fields.get("out"), [cur] if cur is not None else [], node, env) if self.recording else cur
            return
        if not isinstance(ly, Layer):
            return
        if cur is None:
            s = ly.args.get("input_shape") or ly.args.get("batch_input_shape")
            if s is None and isinstance(ly.args.get("input_dim"), int) and ly.name != "Embedding":
                s = (ly.args["input_dim"],)
            shape = [self.B, *[x if isinstance(x, int) else None for x in s]] if isinstance(s, (list, tuple)) else self.inputs.get("input") or self.guess_input(Tensor(None, origin="input"), ly)
            cur = Tensor(shape)
            if self.recording:
                cur.node = self.add("input", "input", shape, [], ly.span, ly.path, 0, "input")["id"]
            if ly.name == "InputLayer":
                o.fields["cur"] = cur
                return
        o.fields["cur"] = self.apply(ly, [cur], {}, node, env, ly.name)

    def backbone(self, name, width, node, env):
        o = Obj("", {"label": name, "width": width, "where": (node.span, env.path)}, "backbone")
        return o

    # ------------------------------------------------------------ tensor maths

    def attr_hook(self, o, name, node, env):
        if isinstance(o, Tensor):
            if name == "shape":
                return Shape(o.shape) if o.shape is not None else Sym("shape", "shape", o)
            if name in ("T", "mT"):
                return self.op("t", [o], [o], {}, node, env)
            if name in ("device", "dtype", "requires_grad", "is_cuda", "grad_fn", "layout"):
                return Sym(name)
            if name in ("ndim",):
                return len(o.shape) if o.shape else Sym("ndim")
            if name in ("data", "grad"):
                return o
            if o.origin and o.shape is None and o.node is None and name in ("x", "edge_index", "batch", "edge_attr", "edge_weight", "pos", "y", "edge_type", "x_dict", "input_ids", "attention_mask", "num_graphs", "num_nodes"):
                if name.startswith("num_"):
                    return self.N if name == "num_nodes" else self.B
                return self.input_tensor(f"{o.origin}.{name}", name)
            if name in ("size", "dim", "numel"):
                return Native(lambda a, k: self.size_of(o, name, a, k))
            return Native(lambda a, k: self.op(name, [o, *[x for x in a if isinstance(x, Tensor)]], [o, *a], k, node, env))
        if isinstance(o, Layer):
            if name in ("weight", "bias", "kernel"):
                a = o.args
                return Tensor([a.get("out_features", a.get("num_embeddings")), a.get("in_features", a.get("embedding_dim"))], param=(o.span, o.path), label=f"{o.name}.{name}")
            return o.args.get(name, Native(lambda a, k: o)) if name not in ("output", "input") else Tensor(None)
        if isinstance(o, Obj):
            if o.tag in ("sequential", "modulelist", "ksequential") and name in ("append", "add", "add_module", "extend", "insert"):
                def grow(a, k):
                    for x in (self.items(a[0]) if name == "extend" else [a[-1]] if a else []):
                        if o.tag == "ksequential":
                            self.keras_add(o, x, node, env)
                        else:
                            o.fields["*items"].append(x)
                return Native(grow)
            if o.tag == "backbone" and name not in o.fields:
                w = o.fields.get("width")
                if name in ("fc", "head", "heads"):
                    return Layer("Linear", {"in_features": w, "out_features": 1000}, *o.fields["where"])
                if name == "classifier":
                    ly = Layer("Linear", {"in_features": w, "out_features": 1000}, *o.fields["where"])
                    return Obj("", {"*items": [ly] * 8, "in_features": w}, "sequential")
                if name in ("num_features", "in_features"):
                    return w
                return Native(lambda a, k: Sym(name) if name in ("parameters", "children") else o)
            if o.cls and name not in o.fields or o.tag in ("module", "sequential", "modulelist", "ksequential", "kmodel"):
                if name == "register_buffer":
                    return Native(lambda a, k: self.setattr(o, a[0], a[1] if len(a) > 1 else None) if a and isinstance(a[0], str) else None)
                if name == "register_parameter" or name == "add_module":
                    return Native(lambda a, k: self.setattr(o, a[0], a[1]) if len(a) > 1 and isinstance(a[0], str) else None)
                if name == "add_weight":
                    return Native(lambda a, k: Tensor([x if isinstance(x, int) else None for x in (k.get("shape") or (a[0] if a else ())) or ()], param=(node.span, env.path), label=k.get("name") if isinstance(k.get("name"), str) else "weight"))
                if name == "training":
                    return False
                if name in ("parameters", "apply", "modules", "children", "named_parameters", "to", "cuda", "eval", "train", "compile", "summary", "save_hyperparameters", "post_init", "build", "requires_grad_", "half", "float") and self.method(o.cls, name) is None:
                    return Native(lambda a, k: o if name in ("to", "cuda", "eval", "train", "half", "float", "requires_grad_") else Sym(name))
                if name == "output" and o.tag in ("ksequential", "kmodel"):
                    return o.fields.get("cur") or o.fields.get("out")
                if o.tag == "kmodel" and name in ("output_shape", "input_shape"):
                    t = o.fields["out" if name[0] == "o" else "in"]
                    return tuple(t.shape) if isinstance(t, Tensor) and t.shape else Sym(name)
        if isinstance(o, Sym) and o.tag == "config" or isinstance(o, (Sym, Ext)) and re.search(r"(^|\.)(args|opts?|cfg|config|hparams|params|flags|conf|hp)$|parse_args\(\)$", o.label if isinstance(o, Sym) else o.name, re.I) and name not in ("to", "get"):
            return self.ask(name, env.path, node.span, o.label if isinstance(o, Sym) else o.name.split(".")[-1])
        if isinstance(o, dict) and name in o and not isinstance(node, ir.DictPat):
            return o[name]
        return MISSING

    def iteration(self, s, env):
        if not self.recording:
            return super().iteration(s, env)
        lb = "loop"
        if s.target is not None:
            lb = "for " + ", ".join(n.id for n in ir.target_names(s.target) if isinstance(n, ir.Name))
        g = self.group(lb, "loop", s.span, env.path)
        g["loop"] = f"{env.path}:{s.span[0]}"
        try:
            super().iteration(s, env)
        finally:
            self.stack.pop()

    def setattr(self, o, name, v):
        if isinstance(o, Layer) and isinstance(v, Tensor) and name == "weight":
            if v.param is not None and v.param != (o.span, o.path) and o.name in ("Embedding", "Linear"):
                o.params = o.args.get("out_features", 0) if o.name == "Linear" and o.args.get("bias") is True else 0
                o.text += ", weights shared"
            return
        if isinstance(v, Tensor) and v.param is not None and not v.label:
            v.label = name
        super().setattr(o, name, v)

    def index_hook(self, o, i, node, env):
        if isinstance(o, Tensor):
            return self.tensor_index(o, i, node, env)
        if isinstance(o, Sym) and o.tag == "shape":
            if isinstance(i, int):
                return Sym(f"size {i}", "dim")
            return Sym("shape", "shape", o.data)
        if isinstance(o, Obj) and isinstance(o.fields.get("*items"), list) and isinstance(i, slice):
            try:
                return Obj("", {"*items": o.fields["*items"][i], "where": o.fields.get("where")}, o.tag)
            except (TypeError, ValueError):
                return o
        return MISSING

    def unpack(self, v, n, star=False):
        if isinstance(v, Sym) and v.tag == "shape" and v.data is not None and v.data.origin:
            if self.ranks.get(v.data.origin) != n:
                self.ranks[v.data.origin] = n
            return [Sym(f"size {i}", "dim") for i in range(n)]
        if isinstance(v, Shape) and len(v) != n and not star:    # b, t, c = x.shape: so the input has three dimensions
            for o, s in self.inputs.items():
                if len(s) == len(v) and o not in self.fixed and self.ranks.get(o) != n:
                    self.ranks[o] = n
                    del self.inputs[o]
                    raise Restart()
        if isinstance(v, Tensor):
            if v.shape and isinstance(v.shape[0], int):
                return [Tensor(v.shape[1:], v.node, None if v.node is not None else v.origin) for _ in range(n)]
            return [Tensor(None, v.node, v.origin) for _ in range(n)]
        if isinstance(v, Obj) and isinstance(v.fields.get("*items"), list):
            return v.fields["*items"]
        return super().unpack(v, n, star)

    def items(self, v, keys=False):
        if isinstance(v, Tensor):
            return [Tensor(v.shape[1:] if v.shape else None, v.node, v.origin)]
        return super().items(v, keys)

    def truthy(self, v, node=None, env=None, js=True):
        if isinstance(v, (Tensor, Layer)):
            return True
        return super().truthy(v, node, env, js)

    def size_of(self, t, name, a, k):
        if name == "dim":
            return len(t.shape) if t.shape is not None else Sym("dim")
        if name == "numel":
            return L.mul(t.shape) if t.shape else Sym("numel")
        if t.shape is None:
            return Sym("shape", "shape", t) if not a else Sym(f"size {a[0]}", "dim")
        if a and isinstance(a[0], int):
            return t.shape[a[0]] if -len(t.shape) <= a[0] < len(t.shape) else Sym("size")
        return Shape(t.shape)

    def tensor_index(self, t, i, node, env):
        if t.shape is None:
            return Tensor(None, t.node, t.origin if t.node is None else None, t.param, t.label)
        idx = list(i) if isinstance(i, tuple) else [i]
        n_real = sum(1 for x in idx if x is not None and x is not Ellipsis and x is not ...)
        out, s = [], list(t.shape)
        for j, x in enumerate(idx):
            if x is Ellipsis or isinstance(x, Sym) and x.label == "…":
                rest = len(idx) - j - 1
                while len(s) > rest:
                    out.append(s.pop(0))
            elif x is None:
                out.append(1)
            elif isinstance(x, slice):
                d = s.pop(0) if s else None
                try:
                    out.append(len(range(d)[x]) if isinstance(d, int) and not (x.start is None and x.stop is None and x.step is None) else d)
                except TypeError:
                    out.append(None)
            elif isinstance(x, int):
                if s:
                    s.pop(0)
            elif isinstance(x, Tensor):
                if s:
                    s.pop(0)
                out += x.shape if x.shape and len(x.shape) <= 2 else [None]
            else:
                if s:
                    s.pop(0)
        new = [*out, *s]
        if n_real and new != t.shape and self.recording and (t.node is not None or t.origin):
            n = self.add("shape", "select", new, [t], node.span, env.path, 0, self.p_src(env.path, node.index.span) if isinstance(node, ir.Index) else "")
            return Tensor(new, n["id"])
        return Tensor(new, t.node, t.origin, t.param, t.label)

    def p_src(self, path, span):
        ls = self.p.detail(path).lines
        return ls[span[0] - 1][span[1]:span[3]][:30] if span[0] == span[2] and span[0] else ""

    def e_Index(self, e, env):
        if isinstance(e.index, ir.TupleLit) and any(isinstance(x, ir.Slice) for x in e.index.items):
            o = self.eval(e.obj, env)
            ix = tuple(slice(*(self.eval(y, env) if y is not None else None for y in (x.lo, x.hi, x.step))) if isinstance(x, ir.Slice) else self.eval(x, env) for x in e.index.items)
            if isinstance(o, Tensor):
                return self.tensor_index(o, ix, e, env)
            return Sym(self.label(o))
        return super().e_Index(e, env)

    def e_Const(self, e, env):
        return Ellipsis if e.type == "ellipsis" else super().e_Const(e, env)

    def binary_hook(self, op, a, b, node, env):
        if not isinstance(a, Tensor) and not isinstance(b, Tensor):
            return MISSING
        if op == "neg" or not isinstance(a, Tensor) or not isinstance(b, Tensor):
            t = a if isinstance(a, Tensor) else b
            return Sym("test", "bool", False) if op in ("==", "is", "in") else Sym("test", "bool", True) if op in ("!=", "is not", "not in") else Tensor(t.shape, t.node, t.origin, t.param, t.label)
        if op == "is" or op == "is not":
            return a is b if op == "is" else a is not b
        if op in ("==", "!=", "<", ">", "<=", ">=", "and", "or", "&", "|"):
            return Tensor(L.broadcast(a.shape, b.shape) if a.shape and b.shape else None, a.node or b.node)
        return self.op({"+": "add", "-": "sub", "*": "mul", "/": "div", "@": "matmul"}.get(op, op), [a, b], [a, b], {}, node, env)

    def same_source(self, a, b):
        return a.node is None and b.node is None and not a.origin and not b.origin and a.param is None and b.param is None

    def op(self, name, ts, args, kw, node, env):
        """A function applied to tensors: torch.cat, x.view, F.relu, +, ..."""
        t = ts[0]
        s = t.shape
        ints = [a for a in args if isinstance(a, int) and not isinstance(a, bool)]
        dim = kw.get("dim", kw.get("axis", next(iter(ints), None)))
        err, kind, label, detail, new = "", "other", name, "", s
        if name in ("item", "tolist", "backward", "numpy"):
            return Sym(name)
        if name in QUIET or name in ("unbind",) and False:
            return Tensor(s, t.node, t.origin, t.param, t.label)
        try:
            if name in ELEMENTWISE:
                kind, label = {"dropout": "drop", "dropout2d": "drop", "normalize": "norm", "layer_norm": "norm", "batch_norm": "norm"}.get(name, "act"), ELEMENTWISE[name]
            elif name in ("view", "reshape"):
                kind, label = "shape", "reshape"
                want = args[1:] if len(args) > 1 and not isinstance(args[1], (tuple, list)) else list(args[1]) if len(args) > 1 else list(kw.get("shape", ()))
                if want and isinstance(want[0], Sym):
                    want = [None, *want[1:]]
                if s is None:
                    new = [x if isinstance(x, int) and x != -1 else None for x in want]
                    if t.origin and len(want) == 2 and t.origin not in self.inputs and t.node is None:
                        w = next((x for x in want if isinstance(x, int) and x > 1 and not isinstance(x, Dim)), None)
                        side = int(w ** .5) if w else 0
                        self.known(t, [self.B, 1, side, side] if w and side * side == w else [self.B, w or 784])
                else:
                    new = L.infer(list(want), s)
                    if all(x is not None for x in new) and int(L.mul(new)) != int(L.mul(s) or 0) and L.mul(s) is not None:
                        err = f"{' × '.join(map(show, s))} values do not fit in ({', '.join(map(show, new))})"
            elif name == "flatten":
                kind = "shape"
                new = L.flatten(s, *(ints + [0, -1][len(ints):] if ints else [kw.get("start_dim", 0), kw.get("end_dim", -1)])) if s else None
            elif name in ("permute", "transpose", "t", "swapaxes", "movedim"):
                kind = "shape"
                if s:
                    if name == "permute":
                        order = list(args[1]) if len(args) > 1 and isinstance(args[1], (list, tuple)) else ints
                        new = [s[i] for i in order] if len(order) == len(s) else None
                    else:
                        i, j = ints[:2] if len(ints) > 1 else (-2, -1)
                        new = list(s)
                        new[i], new[j] = s[j], s[i]
            elif name in ("squeeze", "unsqueeze", "expand_dims"):
                kind = "shape"
                if s:
                    if name == "squeeze":
                        new = [x for i, x in enumerate(s) if not (x == 1 and (dim is None or i == dim % len(s)))]
                    else:
                        d = (dim or 0) % (len(s) + 1)
                        new = [*s[:d], 1, *s[d:]]
                else:
                    return Tensor(None, t.node, t.origin)
            elif name in ("expand", "repeat", "tile", "expand_as", "broadcast_to"):
                kind = "shape"
                r = list(args[1]) if len(args) > 1 and isinstance(args[1], (list, tuple)) else args[1:]
                if name == "expand_as" and len(ts) > 1:
                    new = ts[1].shape
                elif s and r:
                    old = [1] * (len(r) - len(s)) + list(s)
                    new = [(old[i] if x == -1 else x) if name in ("expand", "broadcast_to") else (old[i] * x if isinstance(x, int) and old[i] is not None else None) if isinstance(x, int) else None for i, x in enumerate(r)]
            elif name in ("cat", "concat", "concatenate", "hstack", "vstack"):
                kind, label = "merge", "concatenate"
                d = dim if isinstance(dim, int) else 0 if name != "hstack" else 1
                detail = f"along dimension {d}"
                new = L.cat([x.shape for x in ts], d)
            elif name == "stack":
                kind = "merge"
                new = [*s[:dim or 0], len(ts), *s[dim or 0:]] if s else None
            elif name in ("add", "sub", "mul", "div", "subtract", "multiply"):
                label = {"add": "+", "sub": "−", "mul": "×", "div": "÷", "subtract": "−", "multiply": "×"}[name]
                kind = "merge"
                if len(ts) < 2:
                    return Tensor(s, t.node, t.origin, t.param, t.label)
                if self.same_source(*ts[:2]):
                    return Tensor(L.broadcast(*[x.shape for x in ts[:2]]) if all(x.shape for x in ts[:2]) else None)
                new = L.broadcast(ts[0].shape, ts[1].shape) if ts[0].shape and ts[1].shape else next((x.shape for x in ts[:2] if x.shape and len(x.shape) > 1 and x.param is None), None)
                if label == "+" and ts[0].node is not None and ts[1].node is not None and (self.reaches(ts[0].node, ts[1].node) or self.reaches(ts[1].node, ts[0].node)):
                    detail = "skip connection"
            elif name in ("matmul", "bmm", "mm", "dot"):
                kind, label = "attention", "matrix multiply"
                if len(ts) > 1 and ts[1].shape and len(ts[1].shape) == 2 and isinstance(ts[1].shape[0], int):
                    s = self.known(ts[0], [self.N if self.graph else self.B, ts[1].shape[0]])
                new = L.matmul(ts[0].shape, ts[1].shape) if len(ts) > 1 else s
            elif name == "einsum":
                eq = next((a for a in args if isinstance(a, str)), "")
                kind, detail = "attention", eq
                new = L.einsum(eq, [x.shape for x in ts])
            elif name == "scaled_dot_product_attention":
                kind, label = "attention", "attention"
                new = [*ts[0].shape[:-1], ts[2].shape[-1]] if len(ts) > 2 and ts[0].shape and ts[2].shape else s
            elif name in ("mean", "sum", "max", "min", "amax", "amin", "argmax", "argmin", "norm", "std", "var", "logsumexp", "reduce_mean", "reduce_sum", "prod", "any", "all"):
                kind = "pool"
                dims = dim if isinstance(dim, (list, tuple)) else next((a for a in args[1:] if isinstance(a, (list, tuple))), None) or ([dim] if isinstance(dim, int) else None)
                if s is None:
                    new = None
                elif dims is None:
                    new = []
                else:
                    ds = {d % len(s) for d in dims if isinstance(d, int)}
                    keep = kw.get("keepdim", kw.get("keepdims")) is True
                    new = [1 if i in ds else x for i, x in enumerate(s) if keep or i not in ds]
                detail = f"over dimension {', '.join(map(str, dims))}" if dims else "over everything"
                if name in ("max", "min") and dims is not None:
                    n = self.add(kind, name, new, ts[:1], node.span, env.path, 0, detail) if self.recording else {"id": None}
                    r = Tensor(new, n["id"])
                    return Obj("", {"*items": [r, r], "values": r, "indices": r}, "hubout")
            elif name in ("chunk", "split", "unbind", "tensor_split"):
                return self.split(name, t, args, kw, node, env)
            elif name.endswith(("pool2d", "pool1d")):
                kind = "pool"
                cls = "".join(w.capitalize() for w in name[:-2].split("_")) + name[-2:]
                a = L.bind(L.SIG.get(cls, "kernel_size stride=None"), args[1:], kw)
                self.known(t, [self.B, 3, self.size, self.size])
                new, label, detail = L.torch_shape(cls, a, t.shape) if t.shape else None, cls, self.arg_text(cls, a)
            elif name in ("interpolate", "upsample"):
                kind = "conv"
                sz = kw.get("size", args[1] if len(args) > 1 else None)
                if s:
                    if isinstance(sz, (list, tuple)) and all(isinstance(x, int) for x in sz):
                        new = [*s[:2], *sz]
                    else:
                        f = kw.get("scale_factor", args[2] if len(args) > 2 else None)
                        new = L.torch_shape("Upsample", {"scale_factor": f}, s) if isinstance(f, (int, float, tuple)) else [*s[:2], *[None] * (len(s) - 2)] if not isinstance(sz, int) else [*s[:2], *[sz] * (len(s) - 2)]
            elif name == "pad":
                kind = "shape"
                p = args[1] if len(args) > 1 else kw.get("pad")
                if s and isinstance(p, (list, tuple)) and all(isinstance(x, int) for x in p):
                    new = list(s)
                    for i in range(len(p) // 2):
                        new[-1 - i] = None if new[-1 - i] is None else new[-1 - i] + p[2 * i] + p[2 * i + 1]
            elif name.startswith("global_") or name in ("scatter_mean", "scatter_add", "scatter", "scatter_sum", "scatter_max"):
                kind, label, detail = "pool", name.replace("_", " "), "one vector per graph"
                new = [self.B, s[-1]] if s else None
            elif name in ("zeros_like", "ones_like", "randn_like", "rand_like", "full_like"):
                return Tensor(s, label=name)
            elif name in ("softmax",):
                kind = "act"
            elif name == "one_hot":
                kind = "embed"
                new = [*s, ints[-1] if ints else kw.get("num_classes")] if s is not None else None
            elif name in ("cross_entropy", "mse_loss", "l1_loss", "nll_loss", "binary_cross_entropy", "binary_cross_entropy_with_logits", "smooth_l1_loss"):
                kind, label, new = "output", name.replace("_", " "), []
            elif name in ("linear", "conv2d", "embedding"):
                kind = {"linear": "linear", "conv2d": "conv"}.get(name, "embed")
                w = ts[1].shape if len(ts) > 1 else None
                new = ([*s[:-1], w[0]] if name == "linear" else [*s, w[-1]] if name == "embedding" else None) if s and w else None
            elif name in ("gather", "index_select", "take_along_dim", "where", "topk", "sort", "new_zeros", "new_ones", "new_full", "new_empty", "diagonal"):
                new = ts[1].shape if name == "gather" and len(ts) > 1 else None if name not in ("where", "sort") else s
                kind = "shape"
                if name.startswith("new_"):
                    return Tensor([x if isinstance(x, int) else None for x in (args[1] if isinstance(args[1], (list, tuple)) else args[1:])])
                if name == "where":
                    new = L.broadcast(ts[-1].shape, ts[-2].shape) if len(ts) > 1 and ts[-1].shape and ts[-2].shape else ts[-1].shape
                if name in ("topk", "sort"):
                    r = Tensor(s if name == "sort" else [*s[:-1], ints[0] if ints else None] if s else None, t.node)
                    return Obj("", {"*items": [r, r], "values": r, "indices": r}, "hubout")
            else:
                if name == "bincount":
                    m = kw.get("minlength", args[1] if len(args) > 1 else None)
                    return Tensor([m if isinstance(m, int) else None], label=name)
                new = s if name.endswith("_") or name.startswith(("scatter", "index_", "is")) or name in ("square", "erf", "logical_not", "log_", "cumprod", "logit", "tan", "softsign", "bernoulli") else None
        except ShapeError as e:
            err, new = e.args[0], e.args[1]
        except (TypeError, IndexError, ValueError, ZeroDivisionError, AttributeError):
            new = None
        if not self.recording:
            return Tensor(new)
        if all(x.node is None and not x.origin and x.param is None for x in ts):
            return Tensor(new)
        n = self.add(kind, label, new, ts, node.span, env.path, 0, detail)
        if err:
            self.problem(n, err)
        return Tensor(new, n["id"])

    def split(self, name, t, args, kw, node, env):
        s = t.shape
        ints = [a for a in args[1:] if isinstance(a, (int, list, tuple))]
        dim = kw.get("dim", ints[1] if len(ints) > 1 and isinstance(ints[1], int) else 0)
        k = ints[0] if ints else 2
        if name == "unbind":
            dim = kw.get("dim", ints[0] if ints else 0)
            if not s or not isinstance(dim, int):
                return [Tensor(None, t.node)] * 3
            cnt = min(int(s[dim] or 1), 16)
            return [Tensor([x for i, x in enumerate(s) if i != dim % len(s)], t.node, t.origin) for _ in range(cnt)]
        if not s:
            return [Tensor(None, t.node, t.origin) for _ in range(k if isinstance(k, int) and name == "chunk" and k < 64 else len(k) if isinstance(k, (list, tuple)) else 3)]
        d = s[dim]
        sizes = list(k) if isinstance(k, (list, tuple)) else [d // k] * min(k, 64) if name == "chunk" and d is not None and k else [k] * min(d // k, 64) if d is not None and isinstance(k, int) and k else [None] * 2
        outs = []
        n = self.add("shape", "split", [*s[:dim % len(s)], sizes[0], *s[dim % len(s) + 1:]], [t], node.span, env.path, 0, f"into {len(sizes)} parts") if self.recording and (t.node is not None or t.origin) else {"id": t.node}
        for z in sizes:
            outs.append(Tensor([*s[:dim % len(s)], z, *s[dim % len(s) + 1:]], n["id"]))
        return outs

    def reaches(self, a, b):
        """Is b computed from a?"""
        back, todo = {}, [b]
        for e in self.edges:
            back.setdefault(e["to"], []).append(e["from"])
        seen = set()
        while todo:
            x = todo.pop()
            if x == a:
                return True
            if x not in seen:
                seen.add(x)
                todo += back.get(x, [])
        return False

    # --------------------------------------------------------- hyper-parameters

    def missing_param(self, fn, p):
        s = self.p.symbol(fn.sid) if fn.sid else None
        if s is not None and s.name in ("__init__", "__new__") or not self.recording:
            if re.search(r"(^|_)(config|cfg|args|opts?|hparams|params)$", p.name):
                t = self.config_class(p.type, fn.path)
                return Obj(t, {}) if t else Sym(p.name, "config")
            return self.ask(p.name, fn.path, p.span, "")
        return self.input_tensor(p.name, p.name) if not re.search(r"(^|_)(config|cfg)$", p.name) else Sym(p.name, "config")

    def config_class(self, text, path):
        for sid in self.p.linker.class_index.get((text or "").split(".")[-1].strip("'\""), ()):
            return sid
        return None

    def ask(self, name, path, span, holder):
        key = f"{holder}.{name}" if holder else name
        if key in self.hyper:
            v, why = self.hyper[key], "you"
        else:
            v, why = self.argparse_default(name, path) if holder else (None, "")
            if v is None and holder:
                for sid, info in self.p.linker.classes.items():
                    if name in info.fields and re.search(r"(Config|Args|Params|Hparams|Settings)$", self.p.symbol(sid).name):
                        v = self.class_field(sid, name)
                        why = self.p.symbol(sid).name
                        if v is not MISSING and not isinstance(v, Sym):
                            break
                        v = None
            if v is None:
                v, why = guess_hyper(name), "guess"
                opts = choices(self.p, path, name)
                if opts and (isinstance(v, Sym) or isinstance(v, str)):
                    v = opts[0]
        self.asked.setdefault(key, {"name": key, "value": v if isinstance(v, (int, float, str, bool, list, tuple)) or v is None else self.label(v), "why": why, "span": span, "path": path})
        return v

    def argparse_default(self, name, path):
        for p in [path, *self.p.linker.file_imports.get(path, {}), *[q for q, i in self.p.linker.file_imports.items() if path in i]][:12]:
            f = self.p.facts.get(p)
            if f is None or f.lang != "python" or not any(e.endswith("ArgumentParser") for s in f.symbols for e in self.p.linker.external.get(s.id, ())):
                continue
            for n in ir.walk(self.p.detail(p).file.body):
                if isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and n.fn.name == "add_argument" and any(isinstance(a, ir.Const) and str(a.value).lstrip("-").replace("-", "_") == name for a in n.args):
                    d = next((v for k, v in n.kwargs if k == "default"), None)
                    if d is not None:
                        v = self.eval(d, Env(None, p))
                        if isinstance(v, (int, float, str, bool, list)):
                            return v, p.split("/")[-1]
        return None, ""

    def input_tensor(self, origin, name):
        if origin in self.inputs:
            return Tensor(self.inputs[origin], origin=origin)
        if re.search(r"(^|_)edge_index$|^adj_t$", name):
            return Tensor([2, self.E], origin=origin)
        if name in ("edge_type", "edge_weight") or self.graph and name in ("src", "dst", "row", "col", "rel", "source", "target"):
            return Tensor([self.E], origin=origin)
        if name in ("batch", "batch_index", "batch_idx"):
            return Tensor([self.N], origin=origin)
        if re.fullmatch(r"(num|n)_(graphs|nodes|samples|targets?)|batch_size|size", name):
            return self.B if name in ("num_graphs", "batch_size", "n_graphs") else self.N
        if re.fullmatch(r"input_ids|token_type_ids|position_ids|(\w+_)?attention_mask|tokens|token_ids", name):
            return Tensor([self.B, Dim(64, "T")], origin=origin)
        if name in ("t", "timestep", "timesteps", "time", "noise_labels"):
            return Tensor([self.B], origin=origin)
        return Tensor(None, origin=origin)


def num1(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else 1


GUESSES = [(r"(in_?(ch|channels?)|img_channels|image_channels|channels_img|input_channels|^channels$|^nc$|c_in|n_channels|input_nc)", 3), (r"(output_nc|out_?(ch|channels?)$|c_out)", 64), (r"(num|n)_?class(es)?$|num_labels|n_out|output_(dim|size)|out_dim|num_outputs", 10),
           (r"vocab|num_tokens|num_embeddings|ntoken|num_(users|items|entities)", 10_000), (r"latent|z_dim|noise|^nz$", 100), (r"(n|num)_?(attention_)?heads?$|^heads$|nhead", 4), (r"(n|num)_?(hidden_)?(layers?|blocks?)$|depth|num_stages|n_res", 2), (r"drop|^p$|rate$", 0.1),
           (r"kernel|filter_size", 3), (r"stride", 1), (r"pad(ding)?$", 1), (r"(max|seq)_?(len|length)|block_size|context|num_patches|max_position|horizon|window", 128), (r"im(g|age)_?size|resolution|input_(h|w)", 32), (r"patch", 4), (r"^ng?f$|^nd?f$|base|features_[gd]|filters", 64),
           (r"(num|n)_?rel(ation)?s?|num_edge_types", 6), (r"num_bases", 4), (r"expan|ratio|mult|factor|scale", 4), (r"groups?$", 1), (r"d_model|embed|hidden|dim|width|units|size|feature|neurons|channels|planes|nin$|nout$|n_in$|n_out$", 64), (r"activation|^act$|nonlin", "relu"), (r"norm_layer|norm$", "batch"), (r"^(use_|is_|with_|bias|bidirectional|batch_first|causal|residual|pretrained)", True)]


def choices(project, path, name) -> list:
    """The strings the code compares this option with: if arch == "gin" ... elif arch in ("gat", "gcn")."""
    def make():
        out: dict = {}
        consts = {}
        for s in project.detail(path).file.body:
            if isinstance(s, ir.Assign) and isinstance(s.targets[0] if s.targets else None, ir.Name):
                consts[s.targets[0].id] = s.value
        for n in ir.walk(project.detail(path).file.body):
            if isinstance(n, ir.Binary) and n.op in ("==", "!=", "in", "not in", "===", "!=="):
                for a, b in ((n.left, n.right), (n.right, n.left)):
                    who = a.id if isinstance(a, ir.Name) else a.name if isinstance(a, ir.Attr) else None
                    b = consts.get(b.id, b) if isinstance(b, ir.Name) else b
                    for v in (b.items if isinstance(b, (ir.TupleLit, ir.ListLit, ir.SetLit)) else [b]):
                        if who and isinstance(v, ir.Const) and isinstance(v.value, str) and v.value not in out.setdefault(who, []):
                            out[who].append(v.value)
        return out
    return project.once(f"choices:{path}", make).get(name, [])


def guess_hyper(name):
    for pat, v in GUESSES:
        if re.search(pat, name, re.I):
            return v
    return Sym(name)


# -------------------------------------------------------------------- entry points

def is_model(project, sid):
    return any(a.endswith(MODEL_BASES) for a in project.linker.ancestors(sid))


def list_models(project) -> list:
    """Everything that can be drawn: classes, and Keras builder functions or notebook cells."""
    lk, out = project.linker, []
    for sid in lk.classes:
        s = lk.symbols[sid]
        if s.kind != "class" or not is_model(project, sid):
            continue
        uses = {e.dst.split("::")[0] + "::" + e.dst.split("::")[1].split(".")[0] for m in lk.classes[sid].members.values() if m for e in lk.out.get(m, ()) if e.kind == "new"}
        used = {e.src for m in (lk.classes[sid].members.get("__init__") or sid, sid) for e in lk.inc.get(m, ()) if e.kind == "new"}
        inside = {lk.symbols[u].cls for u in used if lk.symbols[u].cls and is_model(project, lk.symbols[u].cls)} - {sid}
        out.append({"sid": sid, "name": s.name, "path": s.path, "kind": "class", "top": not inside, "parts": len(uses), "size": s.span[2] - s.span[0], "doc": s.doc.split("\n")[0][:140]})
    for sid, ext in lk.external.items():
        s = lk.symbols.get(sid)
        if s is None or s.kind not in ("function", "module") or s.cls:
            continue
        n = sum(1 for e in ext if KERAS.search(e) and e.split(".")[-1][:1].isupper() or re.search(r"^torch\.nn\.Sequential$", e))
        if n >= (2 if s.kind == "function" else 3) or s.kind == "module" and any(e.endswith("nn.Sequential") for e in ext):
            out.append({"sid": sid, "name": s.name if s.kind == "function" else s.name + " (top level)", "path": s.path, "kind": "function" if s.kind == "function" else "script", "top": not any(e.src in lk.external and any(KERAS.search(x) for x in lk.external[e.src]) for e in lk.inc.get(sid, ())), "parts": n, "size": s.span[2] - s.span[0], "doc": ""})
    out.sort(key=lambda m: (not m["top"], -m["parts"], -m["size"]))
    return out


def call_site_values(project, sid, params):
    """How does the repo itself create this model? Look for Net(3, hidden) and read the numbers off."""
    lk = project.linker
    ctor = lk.classes[sid].members.get("__init__") if sid in lk.classes else None
    best, files = {}, set()
    for e in sorted(lk.inc.get(ctor or sid, []), key=lambda e: (is_test(lk.symbols[e.src].path), lk.symbols[e.src].path != lk.symbols[sid].path)):
        if e.kind not in ("new", "call"):
            continue
        src = lk.symbols[e.src]
        files.add(src.path)
        if len(files) > 4:                                   # enough to learn from, and every file has to be parsed
            break
        if src.cls and src.cls == sid:
            continue
        d = project.detail(src.path)
        node = next((n for n in ir.walk(d.file.body) if isinstance(n, ir.Call) and (n.fn.name_span if isinstance(n.fn, ir.Attr) else n.fn.span)[:2] == e.span[:2]), None)
        if node is None:
            continue
        it = ModelInterp(project, {}, {}, 32)
        env = Env(None, src.path)
        body = d.functions[e.src].body if e.src in d.functions and isinstance(d.functions[e.src], ir.Function) else d.file.body if e.src.endswith("::") else []
        fn = d.functions.get(e.src)
        for p in getattr(fn, "params", ()):
            if isinstance(p.target, ir.Name):
                env.vars[p.name] = it.eval(p.default, env) if p.default is not None else Sym(p.name)
        for s in body:                                       # only the simple assignments before the call
            if s.span[0] >= node.span[0]:
                break
            if isinstance(s, ir.Assign) and s.value is not None and not any(isinstance(x, (ir.Call, ir.Await)) for x in ir.walk(s.value)):
                try:
                    it.exec(s, env)
                except Exception:
                    pass
        got = {}
        try:
            args, kw = it.args(node, env)
        except (Budget, Restart, ReturnX, Thrown, RecursionError):
            continue
        names = [p.name for p in params]
        got.update({n: v for n, v in zip(names, args)})
        got.update(kw)
        got = {k: (v, f"{src.path.split('/')[-1]}:{e.span[0]}") for k, v in got.items() if isinstance(v, (int, float, str, bool)) or isinstance(v, (Cls, Ext)) or isinstance(v, (list, tuple)) and v and all(isinstance(x, (int, float, str)) for x in v)}
        if len(got) > len(best) and not (best and is_test(src.path)):
            best = got
    return best


def build(project, sid, hyper=None, inputs=None) -> dict:
    hyper = dict(hyper or {})
    given = {k: parse_shape(v) for k, v in (inputs or {}).items()}
    sym = project.symbol(sid)
    d, fn = project.function(sid)
    if sym.kind == "class":
        ctor = project.linker.class_member(sid, "__init__", 2, 0)
        c_sym, c_fn = (project.symbol(ctor[1]), project.function(ctor[1])[1]) if ctor else (None, None)
        params = [p for p in c_fn.params if p.name not in ("self",) and p.kind in ("", "kwonly")] if c_fn else []
    else:
        c_sym, params = sym, [p for p in fn.params if p.kind in ("", "kwonly")] if isinstance(fn, ir.Function) else []
    sites = call_site_values(project, sid, params) if sym.kind != "module" else {}
    best = None
    for size in SIZES:
        r = attempt(project, sym, fn, c_sym, params, sites, hyper, dict(given), size)
        if best is None or (r["failed"], len(r["problems"])) < (best["failed"], len(best["problems"])):
            best = r
        if not r["failed"] and not r["problems"] or not r["sized"]:
            break
    return best


def attempt(project, sym, fn, c_sym, params, sites, hyper, inputs, size) -> dict:
    ranks, fixed = {}, set(inputs)
    for _ in range(12):
        it = ModelInterp(project, hyper, inputs, size)
        it.ranks, it.fixed = ranks, fixed
        hypers, failed, out = [], "", None

        try:
            if sym.kind == "module":
                it.recording = True
                env = Env(None, sym.path)
                run_script(it, project.detail(sym.path).file.body, env)
                out = next((v for v in reversed(list(env.vars.values())) if isinstance(v, Obj) and v.tag in ("ksequential", "kmodel")), None)
                seq = [v for v in env.vars.values() if isinstance(v, Obj) and v.tag == "sequential"]
                if out is None and seq:
                    out = it.run_sequence(seq[-1], [it.input_tensor("input", "input")], ir.Call(sym.span, ir.Name(sym.span, "model"), [], []), env)
            else:
                kw = {}
                for p in params:
                    d = None
                    if p.name in hyper:
                        v, why = hyper[p.name], "you"
                    elif p.name in sites:
                        v, why = sites[p.name]
                    elif p.default is not None:
                        v, why = it.eval(p.default, Env(None, c_sym.path)), "default"
                        if isinstance(v, Sym):
                            v = it.missing_param(Fn(None, None, c_sym.path, sid=c_sym.id), p)
                    else:
                        v, why = it.missing_param(Fn(None, None, c_sym.path, sid=c_sym.id), p), "guess"
                    kw[p.name] = v
                    if isinstance(v, (Cls, Ext)):
                        hypers.append({"name": p.name, "value": project.symbol(v.sid).name if isinstance(v, Cls) else v.name.split(".")[-1], "why": why, "span": p.span, "path": c_sym.path, "fixed": True})
                    elif isinstance(v, (int, float, str, bool, list, tuple)) and all(isinstance(x, (int, float, str, bool)) for x in (v if isinstance(v, (list, tuple)) else [])) or isinstance(v, Sym):
                        hypers.append({"name": p.name, "value": list(v) if isinstance(v, tuple) else None if isinstance(v, Sym) else v, "why": "unknown" if isinstance(v, Sym) else why, "span": p.span, "path": c_sym.path,
                                       "choices": choices(project, c_sym.path, p.name) if isinstance(v, (str, Sym)) else []})
                at = ir.Call(sym.name_span, ir.Name(sym.name_span, sym.name), [], [])
                env = Env(None, sym.path)
                if sym.kind == "class":
                    o = it.instantiate(Cls(sym.id), [], kw, at, env)
                    it.recording = True
                    m = it.method(sym.id, "forward") or it.method(sym.id, "call")
                    if m is None:
                        raise Thrown(Sym("This class has no forward() method, so there is nothing to follow."))
                    ms = project.symbol(m)
                    f = project.function(m)[1]
                    it.graph = any(re.search(r"edge_index|^adj|^edge_|^dst$", p.name) for p in f.params)
                    out = Interp.call_fn(it, Fn(f, Env(None, ms.path), ms.path, o, m, ms.cls), [], {}, at, env)
                else:
                    it.recording = True
                    out = Interp.call_fn(it, Fn(fn, Env(None, sym.path), sym.path, sid=sym.id), [], kw, at, env)
        except Restart:
            continue
        except Budget:
            failed = "This model is too large to follow completely, so the diagram stops early."
        except Thrown as e:
            failed = it.label(e.value) if not isinstance(e.value, Sym) or " " in e.value.label else f"The code raises {it.label(e.value)} with these settings."
        except RecursionError:
            failed = "The modules are nested too deeply to follow."
        break
    outs = flatten_out(out)
    for i, t in enumerate(outs[:6]):
        if t.node is not None:
            it.stack = []
            it.add("output", "output" if len(outs) == 1 else f"output {i + 1}", t.shape, [t], sym.name_span, sym.path)
    hypers = [h for h in hypers if h["value"] is not None or not any(k.startswith(h["name"] + ".") for k in it.asked)]
    known = {h["name"] for h in hypers}
    hypers += [h for k, h in it.asked.items() if k not in known and h["value"] is not None and (not isinstance(h["value"], str) or h["why"] != "guess" or h["value"] in ("relu", "batch"))]
    # an option that was never turned into a number is not worth showing
    tidy(it)
    total = None if any(n["params"] is None for n in it.nodes) else sum(n["params"] or 0 for n in it.nodes)
    counted = sum(n["params"] or 0 for n in it.nodes)
    return {"sid": sym.id, "name": sym.name, "path": sym.path, "span": sym.name_span, "nodes": it.nodes, "edges": it.edges, "groups": it.groups, "hyper": hypers,
            "inputs": [{"name": n["label"], "shape": n["shape"], "guessed": n["label"] not in fixed} for n in it.nodes if n["kind"] == "input"],
            "params": counted, "exact": total is not None and not failed, "problems": it.problems, "failed": failed, "size": size, "about": L.ABOUT,
            "sized": any(len(s) >= 4 and o not in fixed for o, s in inputs.items()),
            "assumptions": [{"label": a["label"], "value": a["value"], "span": a["span"], "path": a["path"]} for a in it.assumptions.values()][:12]}


def run_script(it, body, env):
    """Top level of a script or notebook: run what builds models, skip what trains them."""
    for s in body:
        if isinstance(s, (ir.Loop, ir.Function, ir.Class, ir.Import)):
            continue
        try:
            if isinstance(s, ir.Assign) or isinstance(s, ir.ExprStmt):
                it.exec(s, env)
            elif isinstance(s, (ir.If, ir.Try, ir.With)):
                run_script(it, s.body, env)
        except (Thrown, ReturnX):
            pass


def flatten_out(v, depth=0):
    if isinstance(v, Tensor):
        return [v]
    if depth > 3:
        return []
    if isinstance(v, (list, tuple)):
        return [t for x in v for t in flatten_out(x, depth + 1)]
    if isinstance(v, dict):
        return [t for x in v.values() for t in flatten_out(x, depth + 1)]
    if isinstance(v, Obj):
        return flatten_out(v.fields.get("cur") or v.fields.get("out") or [x for k, x in v.fields.items() if isinstance(x, Tensor)][:3], depth + 1)
    return []


def tidy(it):
    """Drop groups that hold a single block, and fold identical blocks in a row into one with ×n."""
    while True:
        kids: dict = {}
        for n in it.nodes:
            kids.setdefault(n["group"], []).append(("n", n))
        for g in it.groups:
            kids.setdefault(g["parent"], []).append(("g", g))
        gone = next((g for g in it.groups if len(kids.get(g["id"], [])) <= 1), None)
        if gone is None:
            break
        for kind, k in kids.get(gone["id"], []):
            k["group" if kind == "n" else "parent"] = gone["parent"]
            if kind == "n" and not k["title"] and gone["label"] not in (k["label"], ""):
                k["title"] = gone["label"]
        it.groups.remove(gone)
    by_group, inside = {}, {}
    for n in it.nodes:
        g = n["group"]
        while g is not None:
            inside.setdefault(g, []).append(n)
            g = next(x for x in it.groups if x["id"] == g)["parent"]
    for g in it.groups:
        by_group.setdefault(g["parent"], []).append(g)

    def sig(g):
        base = inside.get(g["id"], [])
        first = base[0]["id"] if base else 0
        ids = {n["id"] for n in base}
        return (g["cls"], tuple((n["label"], tuple(n["shape"] or ()), n["detail"]) for n in base), tuple(sorted((e["from"] - first, e["to"] - first) for e in it.edges if e["from"] in ids and e["to"] in ids)))
    for g in it.groups:                                      # helpers such as scatter_mean(): nothing learned inside
        g["plain"] = not any(n["params"] or n["kind"] in ("conv", "linear", "embed", "norm", "recurrent", "graph", "param", "drop", "input") or n["params"] is None for n in inside.get(g["id"], []))
    drop = set()
    for parent, gs in by_group.items():
        i = 0
        while i < len(gs):
            j = i
            while j + 1 < len(gs) and sig(gs[j + 1]) == sig(gs[i]) and chained(it, inside, gs[j], gs[j + 1]):
                j += 1
            if j - i >= 2:
                keep = {n["id"] for n in inside[gs[i]["id"]]}
                last, rest = {n["id"] for n in inside[gs[j]["id"]]}, {n["id"] for g in gs[i + 1:j + 1] for n in inside[g["id"]]}
                shift = min(last) - min(keep)
                more = sum(n["params"] or 0 for n in it.nodes if n["id"] in rest)
                gs[i]["repeat"] = j - i + 1
                gs[i]["extra"] = more
                for e in list(it.edges):
                    if e["from"] in last and e["to"] not in last:
                        e["from"] -= shift
                    elif e["from"] in rest or e["to"] in rest:
                        it.edges.remove(e)
                drop |= rest
                for g in gs[i + 1:j + 1]:
                    g["dead"] = True
            i = j + 1
    if drop:
        extra = {g["id"]: g.get("extra", 0) for g in it.groups}
        for n in it.nodes:                                   # keep the total right: the folded copies still have weights
            if n["id"] not in drop and n["params"]:
                g = n["group"]
                times = 1
                while g is not None:
                    x = next(y for y in it.groups if y["id"] == g)
                    times *= x["repeat"]
                    g = x["parent"]
                if times > 1:
                    n["each"], n["params"] = n["params"], n["params"] * times
        it.nodes = [n for n in it.nodes if n["id"] not in drop]
        dead = {g["id"] for g in it.groups if g.get("dead")}
        while True:
            more = {g["id"] for g in it.groups if g["parent"] in dead} - dead
            if not more:
                break
            dead |= more
        it.groups = [g for g in it.groups if g["id"] not in dead]


def chained(it, inside, a, b):
    """Block b is fed by block a alone."""
    ia, ib = {n["id"] for n in inside.get(a["id"], [])}, {n["id"] for n in inside.get(b["id"], [])}
    into = {e["from"] for e in it.edges if e["to"] in ib and e["from"] not in ib}
    shared = {n["id"] for n in it.nodes if n["kind"] in ("input", "param")}
    return bool(into) and into - shared <= ia and bool(into & ia)


def parse_shape(v):
    out = []
    for x in v if isinstance(v, list) else str(v).strip("()[] ").split(","):
        x = str(x).strip()
        if not x:
            continue
        m = re.fullmatch(r"([A-Za-z]+)(?:=(\d+))?", x)
        out.append(Dim(int(m[2] or {"B": 8, "N": 24, "T": 64, "E": 60}.get(m[1], 8)), m[1]) if m else min(int(re.sub(r"\D", "", x) or 1), 1_000_000))
    return out
