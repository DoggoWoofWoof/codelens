"""What each neural-network building block does to a tensor's shape, and how many weights it has.

This is a table on purpose: to teach CodeLens a new layer, add its signature to SIG and, if it changes
the shape, a small function to SHAPES. The same blocks are then drawn for every model that uses them.
"""
from __future__ import annotations

from math import ceil, prod


class Dim(int):
    """A number that remembers its name, so a batch of 8 is shown as B."""
    def __new__(cls, value, label):
        o = int.__new__(cls, value)
        o.label = label
        return o

    def __mul__(self, o):
        r = int.__mul__(self, o)
        return r if r is NotImplemented else self if o == 1 else Dim(r, f"{self.label}·{getattr(o, 'label', o)}")

    def __rmul__(self, o):
        r = int.__rmul__(self, o)
        return r if r is NotImplemented else self if o == 1 else Dim(r, f"{o}·{self.label}")

    def __repr__(self):
        return self.label


def show(d):
    return d.label if isinstance(d, Dim) else str(d) if d is not None else "?"


CONV = "in_channels out_channels kernel_size stride=1 padding=0 dilation=1 groups=1 bias=True padding_mode"
NORM = "num_features eps momentum affine=True"
RNN = "input_size hidden_size num_layers=1 bias=True batch_first=False dropout=0 bidirectional=False"
SIG = {
    # PyTorch
    "Linear": "in_features out_features bias=True", "LazyLinear": "out_features bias=True", "Bilinear": "in1_features in2_features out_features bias=True",
    "Conv1d": CONV, "Conv2d": CONV, "Conv3d": CONV,
    "ConvTranspose1d": "in_channels out_channels kernel_size stride=1 padding=0 output_padding=0 groups=1 bias=True dilation=1",
    "ConvTranspose2d": "in_channels out_channels kernel_size stride=1 padding=0 output_padding=0 groups=1 bias=True dilation=1",
    "BatchNorm1d": NORM, "BatchNorm2d": NORM, "BatchNorm3d": NORM, "SyncBatchNorm": NORM, "InstanceNorm1d": "num_features eps momentum affine=False", "InstanceNorm2d": "num_features eps momentum affine=False",
    "LayerNorm": "normalized_shape eps elementwise_affine=True", "RMSNorm": "normalized_shape eps", "GroupNorm": "num_groups num_channels eps affine=True",
    "Embedding": "num_embeddings embedding_dim padding_idx", "EmbeddingBag": "num_embeddings embedding_dim",
    "MaxPool1d": "kernel_size stride=None padding=0 dilation=1 return_indices ceil_mode", "MaxPool2d": "kernel_size stride=None padding=0 dilation=1 return_indices ceil_mode",
    "AvgPool1d": "kernel_size stride=None padding=0", "AvgPool2d": "kernel_size stride=None padding=0",
    "AdaptiveAvgPool1d": "output_size", "AdaptiveAvgPool2d": "output_size", "AdaptiveMaxPool2d": "output_size", "AdaptiveMaxPool1d": "output_size",
    "Flatten": "start_dim=1 end_dim=-1", "Unflatten": "dim unflattened_size", "Upsample": "size=None scale_factor=None mode", "UpsamplingBilinear2d": "size=None scale_factor=None",
    "PixelShuffle": "upscale_factor", "ZeroPad2d": "padding", "ReflectionPad2d": "padding", "ReplicationPad2d": "padding",
    "LSTM": RNN, "GRU": RNN, "RNN": RNN, "LSTMCell": "input_size hidden_size bias=True", "GRUCell": "input_size hidden_size bias=True",
    "MultiheadAttention": "embed_dim num_heads dropout=0 bias=True add_bias_kv add_zero_attn kdim vdim batch_first=False",
    "TransformerEncoderLayer": "d_model nhead dim_feedforward=2048 dropout=0.1 activation layer_norm_eps batch_first=False norm_first",
    "TransformerDecoderLayer": "d_model nhead dim_feedforward=2048 dropout=0.1 activation layer_norm_eps batch_first=False norm_first",
    "TransformerEncoder": "encoder_layer num_layers norm", "TransformerDecoder": "decoder_layer num_layers norm",
    "Transformer": "d_model=512 nhead=8 num_encoder_layers=6 num_decoder_layers=6 dim_feedforward=2048 dropout=0.1",
    "Dropout": "p=0.5", "Dropout1d": "p=0.5", "Dropout2d": "p=0.5", "AlphaDropout": "p=0.5", "Identity": "", "Softmax": "dim", "LogSoftmax": "dim",
    "ReLU": "inplace", "LeakyReLU": "negative_slope=0.01 inplace", "GELU": "approximate", "ELU": "alpha", "SiLU": "", "Mish": "", "Sigmoid": "", "Tanh": "", "PReLU": "num_parameters=1", "Softplus": "", "Hardswish": "", "ReLU6": "", "SELU": "", "GLU": "dim=-1",
    # graph networks
    "GCNConv": "in_channels out_channels", "SAGEConv": "in_channels out_channels", "GraphConv": "in_channels out_channels", "TAGConv": "in_channels out_channels K=3", "ChebConv": "in_channels out_channels K",
    "GATConv": "in_channels out_channels heads=1 concat=True", "GATv2Conv": "in_channels out_channels heads=1 concat=True", "TransformerConv": "in_channels out_channels heads=1 concat=True",
    "GINConv": "nn eps train_eps", "GINEConv": "nn eps train_eps edge_dim", "RGCNConv": "in_channels out_channels num_relations num_bases", "FastRGCNConv": "in_channels out_channels num_relations num_bases",
}
KERAS = {
    "Dense": "units activation use_bias=True", "Conv2D": "filters kernel_size strides=1 padding='valid' data_format dilation_rate groups activation use_bias=True", "Conv1D": "filters kernel_size strides=1 padding='valid'",
    "Conv2DTranspose": "filters kernel_size strides=1 padding='valid'", "SeparableConv2D": "filters kernel_size strides=1 padding='valid'", "DepthwiseConv2D": "kernel_size strides=1 padding='valid'",
    "MaxPooling2D": "pool_size=2 strides=None padding='valid'", "MaxPool2D": "pool_size=2 strides=None padding='valid'", "AveragePooling2D": "pool_size=2 strides=None padding='valid'", "MaxPooling1D": "pool_size=2 strides=None padding='valid'",
    "GlobalAveragePooling2D": "", "GlobalMaxPooling2D": "", "GlobalAveragePooling1D": "", "GlobalMaxPooling1D": "", "UpSampling2D": "size=2 data_format interpolation", "ZeroPadding2D": "padding=1", "Cropping2D": "cropping=0",
    "Flatten": "", "Reshape": "target_shape", "Permute": "dims", "RepeatVector": "n", "BatchNormalization": "", "LayerNormalization": "", "InstanceNormalization": "", "GroupNormalization": "groups", "SpectralNormalization": "layer",
    "Dropout": "rate", "SpatialDropout2D": "rate", "GaussianNoise": "stddev", "Activation": "activation", "LeakyReLU": "alpha", "ReLU": "", "PReLU": "", "ELU": "", "Softmax": "", "Rescaling": "scale offset",
    "Embedding": "input_dim output_dim", "LSTM": "units", "GRU": "units", "SimpleRNN": "units", "Bidirectional": "layer", "TimeDistributed": "layer", "MultiHeadAttention": "num_heads key_dim",
    "Concatenate": "axis=-1", "Add": "", "Multiply": "", "Subtract": "", "Average": "", "Dot": "axes", "Lambda": "function", "Attention": "", "InputLayer": "input_shape",
}
KIND = {}
for kind, names in {
    "conv": "Conv1d Conv2d Conv3d ConvTranspose1d ConvTranspose2d Conv1D Conv2D Conv2DTranspose SeparableConv2D DepthwiseConv2D PixelShuffle Upsample UpsamplingBilinear2d UpSampling2D",
    "linear": "Linear LazyLinear Bilinear Dense", "embed": "Embedding EmbeddingBag",
    "norm": "BatchNorm1d BatchNorm2d BatchNorm3d SyncBatchNorm InstanceNorm1d InstanceNorm2d LayerNorm RMSNorm GroupNorm BatchNormalization LayerNormalization InstanceNormalization GroupNormalization",
    "act": "ReLU LeakyReLU GELU ELU SiLU Mish Sigmoid Tanh PReLU Softplus Hardswish ReLU6 SELU GLU Softmax LogSoftmax Activation",
    "pool": "MaxPool1d MaxPool2d AvgPool1d AvgPool2d AdaptiveAvgPool1d AdaptiveAvgPool2d AdaptiveMaxPool1d AdaptiveMaxPool2d MaxPooling2D MaxPool2D AveragePooling2D MaxPooling1D GlobalAveragePooling2D GlobalMaxPooling2D GlobalAveragePooling1D GlobalMaxPooling1D",
    "drop": "Dropout Dropout1d Dropout2d AlphaDropout SpatialDropout2D GaussianNoise Identity",
    "attention": "MultiheadAttention TransformerEncoderLayer TransformerDecoderLayer TransformerEncoder TransformerDecoder Transformer MultiHeadAttention Attention",
    "recurrent": "LSTM GRU RNN LSTMCell GRUCell SimpleRNN Bidirectional", "graph": "GCNConv SAGEConv GraphConv TAGConv ChebConv GATConv GATv2Conv TransformerConv GINConv GINEConv RGCNConv FastRGCNConv",
    "shape": "Flatten Unflatten Reshape Permute RepeatVector ZeroPad2d ReflectionPad2d ReplicationPad2d ZeroPadding2D Cropping2D", "merge": "Concatenate Add Multiply Subtract Average Dot",
}.items():
    for n in names.split():
        KIND[n] = kind

ABOUT = {
    "conv": "Slides small learned filters over the input and reports where each pattern shows up. Stride shrinks the map, padding keeps the edges.",
    "linear": "Every output is a weighted sum of all inputs plus a bias. This is where most of the mixing between features happens.",
    "embed": "A lookup table: each word or id number gets its own learned vector.", "norm": "Rescales activations to a steady range, which keeps training stable. It barely adds weights.",
    "act": "A fixed bend applied to every number. Without it, stacked layers would collapse into one linear layer.", "pool": "Summarises neighbouring values into one, so the map gets smaller. It has no weights.",
    "drop": "Randomly zeroes values while training so the network cannot lean on any single one. Does nothing when testing.", "attention": "Every position looks at every other position and takes a weighted mix of what it finds relevant.",
    "recurrent": "Reads a sequence step by step, carrying a memory along.", "graph": "Each node gathers messages from its neighbours and updates its own vector.", "shape": "Only rearranges the numbers. Nothing is learned or lost.",
    "merge": "Joins branches. Adding keeps the shape (a skip connection); concatenating stacks them side by side.", "input": "What you feed in. Click the shape to change it.", "param": "Learned numbers that are not inside a layer, such as a position embedding.",
    "other": "An operation CodeLens does not have a block for yet.", "output": "What comes out.", "group": "A module made of other modules. Open it to look inside.",
}


def pair(v, n=2):
    if isinstance(v, (list, tuple)):
        return tuple(v) if len(v) == n else tuple(v[:1]) * n
    return (v,) * n


def num(v, default=1):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def conv_out(size, k, s, p, d=1):
    if size is None or not all(isinstance(x, int) for x in (k, s, d)) or s < 1:
        return None
    if p == "same":
        return ceil(size / s)
    return (size + 2 * (p if isinstance(p, int) else 0) - d * (k - 1) - 1) // s + 1


def bind(sig: str, args, kw) -> dict:
    """Positional arguments -> names, using a signature string like "kernel_size stride=1"."""
    out = {}
    for i, part in enumerate(sig.split()):
        name, _, default = part.partition("=")
        if i < len(args):
            out[name] = args[i]
        elif name in kw:
            out[name] = kw[name]
        elif default:
            out[name] = {"None": None, "True": True, "False": False}.get(default, default.strip("'") if not default.lstrip("-").replace(".", "").isdigit() else float(default) if "." in default else int(default))
    out.update({k: v for k, v in kw.items() if k not in out})
    return out


class ShapeError(Exception):
    pass


def torch_shape(name, a, s):
    """New shape for one PyTorch layer. `a` = its arguments, `s` = input shape."""
    nd = {"1d": 1, "2d": 2, "3d": 3}.get(name[-2:])
    if name in ("Linear", "Bilinear"):
        want = a.get("in_features", a.get("in1_features"))
        if isinstance(want, int) and s[-1] is not None and s[-1] != want:
            raise ShapeError(f"expects {want} features, gets {show(s[-1])}", [*s[:-1], a.get("out_features")])
        return [*s[:-1], a.get("out_features")]
    if name == "LazyLinear":
        return [*s[:-1], a.get("out_features")]
    if name.startswith("Conv") and nd:
        rest = s[-nd:]
        k, st, d = pair(a.get("kernel_size"), nd), pair(a.get("stride", 1), nd), pair(a.get("dilation", 1), nd)
        p = a.get("padding", 0)
        p = (p,) * nd if isinstance(p, str) else pair(p, nd)
        if name.startswith("ConvTranspose"):
            op = pair(a.get("output_padding", 0), nd)
            out = [(r - 1) * st[i] - 2 * p[i] + d[i] * (k[i] - 1) + op[i] + 1 if r is not None and all(isinstance(x, int) for x in (st[i], p[i], k[i], op[i])) else None for i, r in enumerate(rest)]
        else:
            out = [conv_out(r, k[i], st[i], p[i], d[i]) for i, r in enumerate(rest)]
        new = [*s[:-nd - 1], a.get("out_channels"), *out]
        want = a.get("in_channels")
        if len(s) < nd + 1:
            raise ShapeError(f"needs {nd + 2} dimensions, gets {len(s)}", new)
        if isinstance(want, int) and s[-nd - 1] is not None and s[-nd - 1] != want:
            raise ShapeError(f"expects {want} channels, gets {show(s[-nd - 1])}", new)
        if any(isinstance(x, int) and x < 1 for x in out):
            raise ShapeError("the input is too small for this layer", new)
        return new
    if "Pool" in name and nd:
        if name.startswith("Adaptive"):
            o = pair(a.get("output_size", 1), nd)
            return [*s[:-nd], *(o[i] if o[i] is not None else s[-nd + i] for i in range(nd))]
        k = pair(a.get("kernel_size"), nd)
        st = pair(a.get("stride") if a.get("stride") is not None else a.get("kernel_size"), nd)
        p = pair(a.get("padding", 0), nd)
        out = [conv_out(r, k[i], st[i], p[i]) for i, r in enumerate(s[-nd:])]
        if any(isinstance(x, int) and x < 1 for x in out):
            raise ShapeError("the input is too small for this layer", [*s[:-nd], *out])
        return [*s[:-nd], *out]
    if name in ("Embedding",):
        return [*s, a.get("embedding_dim")]
    if name == "EmbeddingBag":
        return [s[0], a.get("embedding_dim")]
    if name == "Flatten":
        return flatten(s, num(a.get("start_dim"), 1), num(a.get("end_dim"), -1))
    if name == "Unflatten":
        d = num(a.get("dim"), 1) % len(s)
        return [*s[:d], *infer(list(a.get("unflattened_size") or []), [s[d]]), *s[d + 1:]]
    if name.startswith("Upsampl"):
        if a.get("size") is not None:
            return [*s[:2], *pair(a["size"], len(s) - 2)]
        f = pair(a.get("scale_factor", 1), len(s) - 2)
        return [*s[:2], *(int(x * f[i]) if x is not None and isinstance(f[i], (int, float)) else None for i, x in enumerate(s[2:]))]
    if name == "PixelShuffle":
        r = num(a.get("upscale_factor"))
        return [s[0], s[1] // (r * r), *(x * r for x in s[2:])]
    if "Pad2d" in name:
        p = a.get("padding", 0)
        l, r, t, b = p if isinstance(p, (list, tuple)) and len(p) == 4 else (num(p, 0),) * 4
        return [*s[:-2], s[-2] + t + b, s[-1] + l + r]
    if name in ("LSTM", "GRU", "RNN"):
        return [*s[:-1], num(a.get("hidden_size"), None) and a["hidden_size"] * (2 if a.get("bidirectional") is True else 1)]
    if name in ("LSTMCell", "GRUCell"):
        return [*s[:-1], a.get("hidden_size")]
    if KIND.get(name) == "graph":
        if name in ("GINConv", "GINEConv"):
            return s
        heads = num(a.get("heads"), 1) if a.get("concat", True) else 1
        o = a.get("out_channels")
        return [*s[:-1], o * heads if isinstance(o, int) else None]
    if name == "GLU":
        return [*s[:-1], s[-1] // 2]
    if name.startswith("BatchNorm") and isinstance(a.get("num_features"), int) and len(s) > 1 and s[1] is not None and s[1] != a["num_features"] and s[-1] != a["num_features"]:
        raise ShapeError(f"expects {a['num_features']} channels, gets {show(s[1])}", s)
    return list(s)


def torch_params(name, a) -> int | None:
    b = 0 if a.get("bias") is False else 1
    g = lambda k: a.get(k) if isinstance(a.get(k), int) else None
    try:
        if name == "Linear":
            return (g("in_features") + b) * g("out_features")
        if name == "Bilinear":
            return (g("in1_features") * g("in2_features") + b) * g("out_features")
        if name.startswith("Conv") and name[-2:] in ("1d", "2d", "3d"):
            k = prod(pair(a["kernel_size"], int(name[-2])))
            gr = num(a.get("groups"))
            if name.startswith("ConvTranspose"):
                return g("in_channels") * g("out_channels") // gr * k + b * g("out_channels")
            return g("out_channels") * (g("in_channels") // gr * k + b)
        if "BatchNorm" in name:
            return 2 * g("num_features") if a.get("affine", True) else 0
        if "InstanceNorm" in name:
            return 2 * g("num_features") if a.get("affine") is True else 0
        if name == "LayerNorm":
            return 2 * prod(pair(a["normalized_shape"], 1) if isinstance(a["normalized_shape"], int) else a["normalized_shape"])
        if name == "RMSNorm":
            return prod(pair(a["normalized_shape"], 1) if isinstance(a["normalized_shape"], int) else a["normalized_shape"])
        if name == "GroupNorm":
            return 2 * g("num_channels")
        if name.startswith("Embedding"):
            return g("num_embeddings") * g("embedding_dim")
        if name in ("LSTM", "GRU", "RNN", "LSTMCell", "GRUCell"):
            gates = {"L": 4, "G": 3, "R": 1}[name[0]]
            i, h, dirs, total = g("input_size"), g("hidden_size"), 2 if a.get("bidirectional") is True else 1, 0
            for layer in range(num(a.get("num_layers"))):
                total += dirs * gates * (h * (i if layer == 0 else h * dirs) + h * h + 2 * h * b)
            return total
        if name == "MultiheadAttention":
            d = g("embed_dim")
            return 4 * d * d + 4 * d * b
        if name in ("TransformerEncoderLayer", "TransformerDecoderLayer"):
            d, f = g("d_model"), g("dim_feedforward")
            att, ff = 4 * d * d + 4 * d, (d + 1) * f + (f + 1) * d
            return att + ff + 4 * d if "Enc" in name else 2 * att + ff + 6 * d
        if name == "Transformer":
            one = {"d_model": a["d_model"], "dim_feedforward": a["dim_feedforward"]}
            return g("num_encoder_layers") * torch_params("TransformerEncoderLayer", one) + g("num_decoder_layers") * torch_params("TransformerDecoderLayer", one) + 4 * a["d_model"]
        if name == "PReLU":
            return num(a.get("num_parameters"))
        if name in ("GCNConv",):
            return (g("in_channels") + 1) * g("out_channels")
        if name in ("SAGEConv", "GraphConv"):
            return (2 * g("in_channels") + 1) * g("out_channels")
        if name in ("GATConv", "GATv2Conv"):
            h, o = num(a.get("heads")), g("out_channels")
            return g("in_channels") * o * h + 2 * h * o + (o * h if a.get("concat", True) else o)
        if name in ("RGCNConv", "FastRGCNConv"):
            i, o, r, nb = g("in_channels"), g("out_channels"), g("num_relations"), a.get("num_bases")
            return ((nb * i * o + r * nb) if isinstance(nb, int) else r * i * o) + (i + 1) * o
        if name in SIG:
            return 0 if KIND.get(name) != "graph" else None
    except (TypeError, KeyError, ValueError):
        return None
    return None


def keras_shape(name, a, shapes):
    """Keras puts channels last: (batch, height, width, channels). -> (shape, weights)"""
    s = shapes[0]
    same = str(a.get("padding", "valid")).lower() == "same"
    bias = 0 if a.get("use_bias") is False else 1

    def spatial(size, k, st):
        return None if size is None or not isinstance(k, int) or not isinstance(st, int) else ceil(size / st) if same else (size - k) // st + 1
    if name == "Dense":
        u = a.get("units")
        return [*s[:-1], u], (s[-1] + bias) * u if isinstance(s[-1], int) and isinstance(u, int) else None
    if name in ("Conv2D", "Conv1D", "SeparableConv2D", "DepthwiseConv2D", "Conv2DTranspose"):
        n = 1 if name == "Conv1D" else 2
        k, st, f = pair(a.get("kernel_size", 1), n), pair(a.get("strides", 1), n), a.get("filters")
        if name == "Conv2DTranspose":
            sp = [x * st[i] if same else x * st[i] + max(k[i] - st[i], 0) if isinstance(x, int) else None for i, x in enumerate(s[1:1 + n])]
        else:
            sp = [spatial(x, k[i], st[i]) for i, x in enumerate(s[1:1 + n])]
        if any(isinstance(x, int) and x < 1 for x in sp):
            raise ShapeError("the input is too small for this layer", [s[0], *sp, f])
        c = s[-1]
        if name == "DepthwiseConv2D":
            return [s[0], *sp, c], (prod(k) + bias) * c if c else None
        if not isinstance(f, int) or not isinstance(c, int):
            return [s[0], *sp, f], None
        return [s[0], *sp, f], prod(k) * c + (c + bias) * f if name == "SeparableConv2D" else (prod(k) * c + bias) * f
    if "Pool" in name:
        if name.startswith("Global"):
            return [s[0], s[-1]], 0
        n = 1 if "1D" in name else 2
        k = pair(a.get("pool_size", 2), n)
        st = pair(a.get("strides") if a.get("strides") is not None else a.get("pool_size", 2), n)
        return [s[0], *(spatial(x, k[i], st[i]) for i, x in enumerate(s[1:1 + n])), s[-1]], 0
    if name == "UpSampling2D":
        k = pair(a.get("size", 2))
        return [s[0], *(x * k[i] if x else None for i, x in enumerate(s[1:3])), s[-1]], 0
    if name in ("ZeroPadding2D", "Cropping2D"):
        p = a.get("padding", a.get("cropping", 1))
        sides = [sum(pair(x)) for x in p] if isinstance(p, (list, tuple)) and p and isinstance(p[0], (list, tuple)) else [2 * x for x in pair(p)]
        sign = 1 if name[0] == "Z" else -1
        return [s[0], *(x + sign * sides[i] if x else None for i, x in enumerate(s[1:3])), s[-1]], 0
    if name == "Flatten":
        return flatten(s, 1, -1), 0
    if name == "Reshape":
        return [s[0], *infer(list(a.get("target_shape") or []), s[1:])], 0
    if name == "Permute":
        return [s[0], *(s[i] for i in a.get("dims", ()))], 0
    if name == "RepeatVector":
        return [s[0], a.get("n"), s[-1]], 0
    if name == "Embedding":
        return [*s, a.get("output_dim")], num(a.get("input_dim"), 0) * num(a.get("output_dim"), 0)
    if name in ("LSTM", "GRU", "SimpleRNN"):
        u, i = a.get("units"), s[-1]
        w = {"L": 4, "G": 3, "S": 1}[name[0]] * (u * (u + i) + u) if isinstance(u, int) and isinstance(i, int) else None
        return ([*s[:-1], u] if a.get("return_sequences") is True else [s[0], u]), w
    if name == "Concatenate":
        return cat(shapes, num(a.get("axis"), -1)), 0
    if name in ("Add", "Multiply", "Subtract", "Average"):
        return broadcast(*shapes), 0
    if name in ("BatchNormalization",):
        return list(s), 4 * s[-1] if isinstance(s[-1], int) else None
    if name in ("LayerNormalization", "InstanceNormalization", "GroupNormalization"):
        return list(s), 2 * s[-1] if isinstance(s[-1], int) else None
    return list(s), 0


# ------------------------------------------------------------ shape arithmetic

def flatten(s, a, b):
    a, b = a % len(s), b % len(s)
    mid = s[a:b + 1]
    if len(mid) == 1:
        return list(s)
    return [*s[:a], mul(mid), *s[b + 1:]]


def mul(xs):
    if any(x is None for x in xs):
        return None
    out = 1
    for x in xs:
        out = x * out if isinstance(x, Dim) else out * x
    return out


def infer(new, old):
    """Fill in the -1 of a reshape."""
    new = [x if isinstance(x, int) else None for x in new]
    if -1 in [x for x in new if x is not None]:
        i = new.index(-1)
        total, known = mul(old), mul([x for j, x in enumerate(new) if j != i])
        if total is None or not known:
            new[i] = None
        else:
            v = int(total) // int(known)
            same = next((d for d in old if isinstance(d, Dim) and int(d) == v), None)
            new[i] = same if same is not None and not any(isinstance(x, Dim) and x.label == same.label for x in new) else v
            if v * int(known) != int(total):
                raise ShapeError(f"cannot reshape {' × '.join(map(show, old))} like that", new)
    return new


def broadcast(*shapes):
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return None
    n = max(len(s) for s in shapes)
    out, bad = [], False
    for i in range(n):
        dims = [s[i - n + len(s)] for s in shapes if i - n + len(s) >= 0]
        known = [d for d in dims if d is not None and d != 1]
        bad = bad or len({int(d) for d in known}) > 1
        out.append(next((d for d in known if isinstance(d, Dim)), known[0] if known else (None if None in dims else 1)))
    if bad:
        raise ShapeError("shapes do not fit: " + " and ".join("(" + ", ".join(map(show, s)) + ")" for s in shapes), out)
    return out


def cat(shapes, axis):
    if any(s is None for s in shapes) or not shapes:
        return None
    n = len(shapes[0])
    if any(len(s) != n for s in shapes):
        raise ShapeError("cannot join tensors with a different number of dimensions", list(shapes[0]))
    axis %= n
    out = list(shapes[0])
    out[axis] = None if any(s[axis] is None for s in shapes) else sum(int(s[axis]) for s in shapes)
    if any(s[i] is not None and out[i] is not None and s[i] != out[i] for s in shapes for i in range(n) if i != axis):
        raise ShapeError("sizes differ: " + " and ".join("(" + ", ".join(map(show, s)) + ")" for s in shapes), out)
    return out


def matmul(a, b):
    if a is None or b is None:
        return None
    if len(a) == 1 or len(b) == 1:
        return [*a[:-1]] if len(b) == 1 else [*b[:-2], b[-1]]
    if a[-1] is not None and b[-2] is not None and a[-1] != b[-2]:
        raise ShapeError(f"matrix sizes do not fit: {show(a[-1])} and {show(b[-2])}", [*a[:-1], b[-1]])
    head = broadcast(a[:-2], b[:-2]) if len(a) > 2 or len(b) > 2 else []
    return [*head, a[-2], b[-1]]


def einsum(eq, shapes):
    if "->" not in eq or any(s is None for s in shapes):
        return None
    ins, out = eq.replace(" ", "").split("->")
    size = {}
    for letters, s in zip(ins.split(","), shapes):
        if "." in letters or len(letters) != len(s):
            return None
        size.update(dict(zip(letters, s)))
    return [size.get(c) for c in out]
