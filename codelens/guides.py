"""Hand-written guides for a few well-known repositories: what it is for, how it is used, and the order to learn it in.

They were written once, by reading the code (and the lectures some of these repositories were made for), and ship as plain
text: the page only shows them, nothing is generated while it runs. A guide is used only when the repository's name matches
and the files it talks about are all there; each part it points to is looked up again, and a part that has moved is left out.
Every other repository gets the engine's own walk, which is always shown as well."""

ZERO_TO_HERO = {"text": "Andrej Karpathy's lectures, Neural Networks: Zero to Hero", "url": "https://karpathy.ai/zero-to-hero.html"}

GUIDES = [
    {
        "repo": "karpathy/micrograd",
        "needs": ["micrograd/engine.py", "micrograd/nn.py"],
        "what": "A tiny automatic-differentiation engine (an autograd) with a small neural-network library on top of it, about 150 lines in all. "
                "It works on single numbers rather than arrays, so every step of backpropagation can be seen and followed by hand.",
        "idea": "Every number the network computes is wrapped in a `Value`. A `Value` remembers which values it was made from and by what operation, "
                "so a calculation leaves behind a graph of how its answer was reached. `backward()` walks that graph from the answer back to the inputs "
                "and, with the chain rule, works out how much each number moved the answer: its gradient. Training a network is then only this, repeated: "
                "compute the loss, find every weight's gradient, nudge each weight a little the other way.",
        "source": ZERO_TO_HERO,
        "run": [
            {"cmd": "pip install micrograd", "say": "Installs it, to use from your own code. To read and change it, work in this folder instead."},
            {"cmd": "open demo.ipynb in Jupyter and run its cells", "say": "Trains a small network to tell apart two half-moon shapes of points, then draws the line it learned between them."},
            {"cmd": "python -m pytest", "say": "Runs the tests. They do the same sums in PyTorch and check the gradients agree, so PyTorch must be installed."},
        ],
        "chapters": [
            {"title": "A number that remembers where it came from",
             "say": "`Value` keeps the number (`data`), its gradient (`grad`, 0 to begin with), the values it was made from (`_prev`) and the operation that made it (`_op`). "
                    "`_backward` starts as a function that does nothing; each operation puts in its own.",
             "parts": ["micrograd/engine.py::Value", "micrograd/engine.py::Value.__init__"]},
            {"title": "Operations that build the graph",
             "say": "Each operation makes a new `Value` out of its inputs and, beside it, a small `_backward` that passes the new value's gradient back to them. "
                    "For `+` the gradient goes back unchanged; for `*` each input gets the other input's value times it: that is the chain rule, one step at a time. "
                    "The gradient is added with `+=` rather than set, because a value used in two places must collect a share from each.",
             "parts": ["micrograd/engine.py::Value.__add__", "micrograd/engine.py::Value.__mul__", "micrograd/engine.py::Value.__pow__", "micrograd/engine.py::Value.relu"]},
            {"title": "The rest of the arithmetic, for free",
             "say": "Minus, divide and the turned-round forms (so `2 * x` works as well as `x * 2`) are written with `+`, `*` and `**`, so they need no `_backward` of their own. "
                    "Python calls these methods itself whenever the code uses the operator.",
             "parts": ["micrograd/engine.py::Value.__neg__", "micrograd/engine.py::Value.__sub__", "micrograd/engine.py::Value.__truediv__",
                       "micrograd/engine.py::Value.__radd__", "micrograd/engine.py::Value.__rmul__"]},
            {"title": "Backpropagation",
             "say": "`backward()` first lists every value in the graph so that each comes after all the values it was made from (a topological order; `build_topo` finds it "
                    "with a depth-first search). It sets the answer's own gradient to 1, then goes through the list backwards calling each `_backward`. "
                    "Going backwards means a value's gradient is complete before it is passed on.",
             "parts": ["micrograd/engine.py::Value.backward", "micrograd/engine.py::Value.backward.build_topo"]},
            {"title": "Seeing the graph",
             "say": "`trace` collects every value and link reachable from an answer, and `draw_dot` hands them to Graphviz to draw, each value with its number and its gradient. "
                    "It is the quickest way to check gradients by eye.",
             "parts": ["trace_graph.ipynb::trace", {"path": "trace_graph.ipynb", "find": "def draw_dot", "name": "draw_dot"}]},
            {"title": "A neuron, a layer, a network",
             "say": "A `Neuron` has one weight for each input and a bias, all of them `Value`s, so their gradients come for free. Calling it adds up weight times input, "
                    "adds the bias and, except in the last layer, applies ReLU. A `Layer` is a row of neurons that all see the same inputs; an `MLP` chains layers, "
                    "each one's outputs being the inputs of the next. `parameters()` gathers every weight and bias so training can reach them.",
             "parts": ["micrograd/nn.py::Module", "micrograd/nn.py::Neuron", "micrograd/nn.py::Neuron.__call__", "micrograd/nn.py::Layer", "micrograd/nn.py::MLP"]},
            {"title": "Training it",
             "say": "The demo builds `MLP(2, [16, 16, 1])`: two inputs, two hidden layers of 16, one output. `loss` scores it with a max-margin (SVM) loss plus a small "
                    "penalty on large weights. Each of the 100 steps runs the network, clears the old gradients with `zero_grad()`, calls `backward()`, and moves every "
                    "parameter against its gradient, by a step that shrinks from 1.0 towards 0.1.",
             "parts": ["demo.ipynb::loss", {"path": "demo.ipynb", "find": "learning_rate = 1.0", "name": "the training loop"}, "micrograd/nn.py::Module.zero_grad"]},
            {"title": "Checking it against PyTorch",
             "say": "The tests do the same calculation twice, in micrograd and in PyTorch, and check that both the answers and the gradients match.",
             "parts": ["test/test_engine.py::test_sanity_check", "test/test_engine.py::test_more_ops"]},
        ],
        "notes": {
            "micrograd/engine.py::Value.backward": "Call it once, on the final answer (in training, the loss). It fills in `.grad` on every value that led to it.",
            "micrograd/engine.py::Value.__add__": "Its `_backward` uses `+=`: a value used twice gets a share of the gradient from each use.",
            "micrograd/nn.py::Neuron.__call__": "`sum(..., self.b)` begins the sum at the bias, so the bias is added exactly once.",
            "micrograd/nn.py::Module.zero_grad": "Gradients add up over calls to `backward()`, so they are set back to 0 before each training step.",
        },
    },
    {
        "repo": "karpathy/nanoGPT",
        "needs": ["model.py", "train.py", "sample.py"],
        "what": "The simplest, fastest code for training and fine-tuning medium-sized GPT models. `model.py` is the GPT itself and `train.py` the training loop, "
                "about 300 lines each; the rest prepares data, writes text with a trained model, and holds settings.",
        "idea": "A GPT reads a run of tokens and, at every position, guesses the token that comes next. Training shows it chunks of real text and changes its weights "
                "so the token that really came next gets a higher probability. To write, it guesses one token, adds it to the end, and guesses again.",
        "source": ZERO_TO_HERO,
        "run": [
            {"cmd": "pip install torch numpy transformers datasets tiktoken wandb tqdm", "say": "The libraries it needs."},
            {"cmd": "python data/shakespeare_char/prepare.py", "say": "Downloads the works of Shakespeare (about 1 MB) and turns every character into a number, saved as `train.bin` and `val.bin`."},
            {"cmd": "python train.py config/train_shakespeare_char.py", "say": "Trains a small GPT on it, a character at a time. The config file changes only a few settings; the rest keep the values at the top of `train.py`. "
                    "Without a GPU, the README gives a smaller version of this command for the CPU."},
            {"cmd": "python sample.py --out_dir=out-shakespeare-char", "say": "Loads the trained model and writes new text in Shakespeare's style."},
        ],
        "chapters": [
            {"title": "Text becomes numbers",
             "say": "Every different character gets a number (65 of them in Shakespeare). The text becomes one long list of numbers, split 90% for training and 10% "
                    "for checking, and is written to disk as 16-bit integers. `meta.pkl` keeps the table, so numbers can be turned back into text later.",
             "parts": ["data/shakespeare_char/prepare.py::", "data/shakespeare_char/prepare.py::encode", "data/shakespeare_char/prepare.py::decode"]},
            {"title": "Batches of examples",
             "say": "`get_batch` picks `batch_size` random places in the data and cuts `block_size` tokens out of each (`x`). The answers (`y`) are the same pieces moved "
                    "on by one token, so at every position the right answer is simply the token after it. `np.memmap` reads from the file without loading all of it.",
             "parts": ["train.py::get_batch"]},
            {"title": "Settings, and how to change them",
             "say": "The top of `train.py` sets every setting as a plain variable. Then `configurator.py` runs inside `train.py` (through `exec`) and replaces them with "
                    "those in a config file and any `--name=value` given on the command line.",
             "parts": [{"path": "train.py", "find": "# default config values", "name": "the default settings"}, "configurator.py::"]},
            {"title": "The model, from the smallest piece up",
             "say": "`CausalSelfAttention` lets each position look back at the positions before it (never ahead: that is what causal means) and gather what matters "
                    "from them, in several heads at once. `MLP` then works on each position by itself. A `Block` is the two together, each with a LayerNorm in front "
                    "and a residual connection around it (`x = x + ...`), which keeps the signal and the gradients flowing through many layers.",
             "parts": ["model.py::GPTConfig", "model.py::LayerNorm", "model.py::CausalSelfAttention", "model.py::MLP", "model.py::Block"]},
            {"title": "The whole GPT",
             "say": "`GPT` turns each token into a vector (`wte`), adds a vector for its position (`wpe`), passes them through `n_layer` blocks and a last LayerNorm, and turns "
                    "each vector back into a score for every token there is (`lm_head`, which shares its weights with `wte`). Given the answers, `forward` also returns "
                    "the cross-entropy loss; without them it scores only the last position, which is all that writing needs.",
             "parts": ["model.py::GPT", "model.py::GPT.__init__", "model.py::GPT._init_weights", "model.py::GPT.forward"]},
            {"title": "Training",
             "say": "AdamW, with weight decay only on the matrices. A learning rate that warms up, then falls along a cosine curve to `min_lr`. Every `eval_interval` "
                    "steps it measures the loss on both training and checking data and saves a checkpoint when the checking loss improves. Each step adds up the "
                    "gradients of `gradient_accumulation_steps` small batches before changing the weights once, to act like a bigger batch.",
             "parts": ["model.py::GPT.configure_optimizers", "train.py::get_lr", "train.py::estimate_loss", {"path": "train.py", "find": "# training loop", "name": "the training loop"}]},
            {"title": "Writing text",
             "say": "`generate` repeats: keep only the last `block_size` tokens, run the model, take the scores at the last position, divide them by `temperature`, "
                    "keep the `top_k` best, turn them into probabilities, draw one token at random and add it to the end. `sample.py` loads a checkpoint (or OpenAI's GPT-2), "
                    "turns the starting text into tokens, and prints what comes out.",
             "parts": ["model.py::GPT.generate", "sample.py::"]},
            {"title": "Starting from GPT-2",
             "say": "`from_pretrained` builds a GPT of the right size and copies in OpenAI's GPT-2 weights from Hugging Face. A few of them are stored the other way round "
                    "there, so they are transposed on the way in. That is what `init_from='gpt2'` and fine-tuning use.",
             "parts": ["model.py::GPT.from_pretrained", "model.py::GPT.crop_block_size"]},
        ],
        "notes": {
            "train.py::get_batch": "`y` is `x` moved on by one token: the model learns to guess what comes next.",
            "model.py::CausalSelfAttention.forward": "The mask (or `is_causal=True` in the fast path) stops a position from seeing the tokens after it.",
            "model.py::GPT.forward": "With answers: the loss over every position. Without: only the last position, for writing.",
            "model.py::GPT.generate": "`@torch.no_grad()`: writing needs no gradients, so none are kept.",
            "train.py::get_lr": "Warm up for `warmup_iters` steps, then a cosine fall to `min_lr` by `lr_decay_iters`.",
        },
    },
    {
        "repo": "DoggoWoofWoof/codelens",
        "needs": ["codelens/ir.py", "codelens/api.py", "web/app.js"],
        "what": "CodeLens shows how a codebase works and teaches it: a map of its files, every function as steps in plain words, and an order to learn it in. "
                "No AI runs while it works; everything is worked out from the code. The same Python runs as a small local server or, on the website, inside the browser (Pyodide).",
        "idea": "Each language is read with tree-sitter and lowered into one shared tree (`ir.py`). Passes work only on that tree: they name things, link each call to "
                "what it calls, and put each step into words. `api.py` answers the page's questions with JSON, and the page draws the answers.",
        "run": [
            {"cmd": ".\\codelens", "say": "Opens the start page at http://127.0.0.1:8321 (after setting up `.venv` as the README says)."},
            {"cmd": ".\\codelens check C:\\a\\folder", "say": "Reads a folder and reports what it found, without the interface."},
            {"cmd": "python -m codelens site", "say": "After changing Python code: refreshes the list of files the website loads."},
        ],
        "chapters": [
            {"title": "The page opens",
             "say": "`index.html` loads `web/app.js`. `route` reads the part of the address after `#` and shows the start page or an open repository; "
                    "a `Desk` holds one open repository and switches between its views.",
             "parts": ["index.html::", "web/app.js::route", "web/app.js::Desk"]},
            {"title": "Getting the files",
             "say": "On the website, `home` hands a link or a folder to a background worker: `sources.js` fetches the files (from GitHub, or the folder you picked) "
                    "and the worker runs CodeLens's own Python in Pyodide. Run locally, `open_project` does the same on the server.",
             "parts": ["web/blocks/home.js::home", "web/engine/sources.js::github", "web/engine/worker.js::", "codelens/project.py::open_project"]},
            {"title": "From source to one tree",
             "say": "A frontend for each language walks tree-sitter's tree and lowers it into `ir.py`'s nodes (`Call`, `Assign`, `If`, `Function`…), so nothing after it "
                    "needs to know which language it is reading.",
             "parts": ["codelens/frontends/base.py::Lowering", "codelens/ir.py::"]},
            {"title": "Names and links",
             "say": "`NamePass` records every name each file defines and uses. `Linker` connects each call to the function it means, and says how sure it is (`conf`).",
             "parts": ["codelens/passes/names.py::NamePass", "codelens/passes/link.py::Linker"]},
            {"title": "Questions and answers",
             "say": "`Project.analyse` reads every file once and keeps the facts. `answer` turns each question the page asks (`walk`, `file`, `calls`…) into JSON.",
             "parts": ["codelens/project.py::Project.analyse", "codelens/api.py::answer"]},
            {"title": "Putting it into words",
             "say": "`Explainer` says each statement and function in plain words; `Context` finds where a function is used and why; `Walk` and `Usage` build this page: "
                    "how the program is run, where it begins, and every part in the order the program reaches it.",
             "parts": ["codelens/passes/explain.py::Explainer", "codelens/passes/context.py::Context", "codelens/passes/walk.py::Walk", "codelens/passes/usage.py::Usage"]},
        ],
        "notes": {},
    },
]


def _key(text: str) -> str:
    text = (text or "").replace("\\", "/").rstrip("/").lower()
    return text.removesuffix(".git").rsplit("/", 1)[-1]


def find(project):
    """The guide for this repository, with every part looked up in it, or None."""
    names = {_key(project.name), _key(project.origin)}
    for g in GUIDES:
        if _key(g["repo"]) in names and all(f in project.facts for f in g["needs"]):
            return resolve(project, g)
    return None


def resolve(project, g) -> dict:
    lk = project.linker
    lines = {}

    def part(x):
        if isinstance(x, str):
            s = lk.symbols.get(x)
            if s is None:
                return None
            if s.kind == "module":
                return {"sid": "", "name": s.path.rsplit("/", 1)[-1], "path": s.path, "span": None}
            return {"sid": x, "name": s.qual or s.name, "path": s.path, "span": s.span}
        path = x["path"]
        if path not in project.facts:
            return None
        if path not in lines:
            try:
                lines[path] = project.detail(path).text.split("\n")
            except Exception:
                lines[path] = []
        at = next((i + 1 for i, ln in enumerate(lines[path]) if x["find"] in ln), None)
        if at is None:
            return None
        return {"sid": "", "name": x.get("name") or x["find"], "path": path, "span": [at, 0, at, 999]}

    chapters = []
    for c in g["chapters"]:
        parts = [p for p in map(part, c["parts"]) if p]
        chapters.append({"title": c["title"], "say": c["say"], "parts": parts})
    return {"repo": g["repo"], "what": g["what"], "idea": g["idea"], "source": g.get("source"), "run": g["run"], "chapters": chapters,
            "notes": {k: v for k, v in g["notes"].items() if k in lk.symbols}}
