"""The ideas a program is built from, and the signs that give each one away.

concepts.py names the language features one function uses (a closure, `await`). This names what a part of the program
*is*: automatic differentiation, self-attention, a hash table, an append-only log, a B-tree. There are only so many such
ideas, and each one leaves signs in the code that do not depend on who wrote it: backpropagation walks a graph in reverse
and calls each node's backward step; a hash table masks a hash to pick a bucket and follows `next` along a chain. So each
idea is written down once, here, with what it is and why it works, and found again in any repository. The text is written
once and shipped as it is; nothing is generated while the page runs.

An idea is a call to `idea()`: a title, what it is, why it works, then one or more ways to spot it, and the ideas to
know first. A way is a list of groups that must all be met by one function, or, for an idea marked `wide`, by one class or file
taken together. A group is a list of signs, any of which will do; a number in front ("2+ ...") asks for that many
different ones. A sign is one token of the code (see `tokens`), and `*` in it stands for anything. Adding an idea is
one more call.
"""
from __future__ import annotations

import re

from .. import ir

IDEAS: dict = {}
SYSTEMS = ("c", "go", "rust", "java", "cpp")       # languages where a program builds its own data structures


def idea(key, title, what, why, *ways, after=(), wide=False, langs=None, hides=(), no=(), scope="unit", minor=False):
    def group(g):
        if not isinstance(g, str) and len(g) == 1:
            g = g[0]
        signs = g.split() if isinstance(g, str) else list(g)          # several strings: signs with spaces in them
        need = 1
        if signs and re.fullmatch(r"\d+\+", signs[0]):
            need, signs = int(signs[0][:-1]), signs[1:]
        exact = {s for s in signs if "*" not in s}
        pats = [re.compile("^" + re.escape(s).replace(r"\*", "[^\n]*") + "$", re.M) for s in signs if "*" in s]
        return need, exact, pats
    compiled = [sorted((group(g) for g in way), key=lambda x: len(x[2])) for way in ways]   # cheap groups first
    IDEAS[key] = {"id": key, "title": title, "what": what, "why": why, "ways": compiled, "after": tuple(after), "general": False,
                  "wide": wide, "langs": set(langs) if langs else None, "hides": tuple(hides), "no": group(" ".join(no)) if no else None,
                  "scope": scope, "minor": minor}


# ---------------------------------------------------------------- learning from gradients (micrograd and the like)

idea("operator_overloading", "Operator overloading",
     "Methods with special names (`__add__`, `__mul__`, ...) make `a + b` and `a * b` work on the class's own objects: "
     "Python turns `a + b` into `a.__add__(b)`.",
     "This is how a library makes its objects feel like numbers. The `__r...__` versions (`__radd__`) handle `2 + a`, "
     "where the left side is a plain number that knows nothing about the class.",
     [["2+ dunder:__add__ dunder:__mul__ dunder:__sub__ dunder:__truediv__ dunder:__pow__ dunder:__matmul__ dunder:__neg__ "
       "dunder:__radd__ dunder:__rmul__ dunder:__and__ dunder:__or__ dunder:__invert__ dunder:__xor__"]], wide=True, langs=("python",))
idea("expression_graph", "A graph of the computation",
     "Every result remembers the values it was made from and the operation that made it. Doing the maths quietly builds "
     "a graph, from the inputs to the final answer.",
     "Nothing is planned in advance: the graph is recorded as the code runs, the way PyTorch's autograd does it. Walking "
     "that graph backwards is what lets the program work out how much each input affected the answer.",
     [["field:_prev field:_children field:children field:_parents field:parents field:inputs field:_inputs field:_ctx field:prev"],
      ["field:_op field:op field:grad_fn field:_backward field:backward_fn"], ["field:grad field:_grad"]],
     after=("operator_overloading",), wide=True)
idea("chain_rule", "Local derivatives and the chain rule",
     "Each operation leaves behind a small function that knows only its own derivative: for `a * b`, the share of the "
     "gradient that goes to `a` is `b` times the gradient arriving from the result.",
     "The chain rule says an input's effect on the final answer is the product of the local effects along the way. So "
     "every operation needs only its own tiny rule, and chaining them gives the whole derivative. It is `+=`, not `=`, "
     "because a value used twice must collect gradient from both uses.",
     [["aug:grad aug:_grad"], ["set:_backward set:backward set:grad_fn set:_backward_fn def:_backward def:backward"]],
     after=("expression_graph",))
idea("topological_sort", "Topological order",
     "Putting the nodes of a graph in an order where each comes after everything it depends on. Here it is a depth-first "
     "search that adds a node only once all of its children have been added.",
     "Read front to back, the list never shows a node before what it needs; read back to front, never before what uses "
     "it. The `visited` set stops a node that is reached twice from being added twice.",
     [["postorder"], ["name:visited name:seen attr:visited attr:seen name:done name:marked name:visiting"]], [["name:indegree name:in_degree name:indeg name:indegrees name:in_degrees attr:indegree"], ["loop"]],
     hides=("depth_first",))
idea("backpropagation", "Backpropagation",
     "Start at the answer with gradient 1, then visit every value from the last one made to the first and run its "
     "backward step, which hands gradient on to the values it was made from.",
     "Going in reverse topological order means a value has collected gradient from all of its users before it passes any "
     "on. One backward sweep gives the derivative of the answer with respect to every value at once, which is why "
     "training a network with millions of weights is affordable.",
     [["call:reversed call:reverse"], ["call:_backward call:backward call:_backward_fn"], ["attr:grad name:grad attr:*grad*"]],
     after=("chain_rule", "topological_sort"))
idea("neuron", "An artificial neuron",
     "Multiply each input by its own weight, add them up together with a bias, and pass the total through a non-linear "
     "function such as ReLU or tanh.",
     "The weights and the bias are the only things learning changes. The non-linear function is what lets many neurons "
     "together draw curved boundaries; without it, any stack of layers would collapse into one straight-line function.",
     [["field:w field:weights field:weight field:_w"], ["field:b field:bias field:_b"], ["call:zip op:@ call:dot call:matmul"],
      ["call:relu call:tanh call:sigmoid call:gelu call:*activation*"]], wide=True)
idea("stack_of_layers", "Layers stacked into a network",
     "A layer is many neurons that all see the same inputs; the network feeds each layer's outputs into the next one, "
     "`x = layer(x)`, layer after layer.",
     "Stacking is the trick behind deep learning: each layer works on what the one before it found, so later layers can "
     "build more abstract features out of simpler ones.",
     [["field:layers field:neurons field:blocks"], ["pipe"]], after=("neuron",), wide=True)
idea("zero_grad", "Clearing old gradients",
     "Before each backward pass, every parameter's gradient is set back to zero.",
     "Gradients are added up with `+=`, so without this each step would also carry the gradients of every step before it, "
     "a classic training bug.",
     [["fn:zero_grad"]], after=("chain_rule",))
idea("gradient_descent", "Gradient descent",
     "Nudge every parameter a little against its gradient: `p -= learning_rate * p.grad`.",
     "The gradient points the way that makes the loss grow fastest, so a small step the other way makes it shrink. The "
     "learning rate is the step size: too big and the loss jumps around, too small and learning crawls.",
     [["aug-=:data aug-=:weight aug-=:w aug-=:weights aug-=:params aug-=:param aug-=:theta aug-=:p"],
      ["attr:grad name:grad name:grads name:gradient name:gradients name:dw"]])
idea("loss", "The loss: one number for how wrong it is",
     "All of the model's mistakes on a batch are boiled down into a single number.",
     "Because that number is built out of differentiable steps, backpropagation can say how every parameter should move "
     "to make it smaller. Training is nothing more than pushing this number down.",
     [["set:loss set:total_loss"], ["call:cross_entropy call:mse_loss call:nll_loss call:log call:mean call:sum call:relu "
                                     "call:binary_cross_entropy call:l1_loss op:**"]])
idea("training_loop", "The training loop",
     "Over and over: run a batch through the model, measure the loss, backpropagate to get the gradients, and let the "
     "optimizer update the weights.",
     "Each pass moves every weight a little in the direction that lowers the loss on that batch; thousands of small, noisy "
     "steps add up to a model that fits the data.",
     [["call:backward"], ["call:step"], ["loop"]], after=("loss",))

# ---------------------------------------------------------------- transformers (nanoGPT and the like)

idea("layer_norm", "Layer normalization",
     "Each vector is rescaled so its numbers have mean 0 and spread 1, then a learned `weight` and `bias` stretch and shift "
     "it as much as helps.",
     "It keeps the numbers flowing through a deep network in a steady range, so no layer's output explodes or fades after "
     "dozens of layers. That is a large part of what makes deep transformers trainable.",
     [["call:layer_norm call:rms_norm call:f.layer_norm"]], [["call:mean"], ["call:var call:std call:rsqrt"], ["name:eps attr:eps field:eps"]])
idea("self_attention", "Self-attention",
     "Each position makes a query (what am I looking for?), a key (what do I hold?) and a value (what do I pass on?). A "
     "query's dot product with every key scores how relevant each position is; softmax turns the scores into weights, and "
     "the output is the weighted mix of the values.",
     "Every token can look at every other token in one step, however far apart, and what to look at is computed from the "
     "data itself, so it is learned. The scores are divided by the square root of the head size so they do not grow with "
     "it and push the softmax to all-or-nothing.",
     [["call:softmax call:scaled_dot_product_attention"], ["op:@ call:matmul call:bmm call:einsum call:scaled_dot_product_attention"],
      ["name:q name:k name:v name:query name:key name:queries name:keys attr:query attr:key"]])
idea("causal_mask", "The causal mask: no peeking ahead",
     "Before the softmax, every score for a later position is set to minus infinity, so its weight comes out as exactly zero.",
     "When training on a whole text at once, each position must predict the next token from only the ones before it; "
     "otherwise it could simply read the answer. The mask turns one text into as many training examples as it has tokens, "
     "all in a single pass.",
     [["call:tril call:triu kw:is_causal"], ["call:masked_fill call:masked_fill_ str:-inf kw:is_causal"]], after=("self_attention",), wide=True)
idea("multi_head", "Several heads",
     "The vectors are split into smaller pieces, the heads, and attention runs on each piece separately; the results are "
     "joined back together.",
     "Each head can learn to look for something different (the previous word, the subject of the sentence, a matching "
     "bracket) for the price of one big attention.",
     [["call:view call:reshape call:rearrange"], ["call:transpose call:permute call:rearrange"],
      ["attr:n_head name:n_head attr:num_heads name:num_heads attr:n_heads name:n_heads attr:heads name:heads"]], after=("self_attention",))
idea("flash_attention", "Fused attention",
     "One library call does the whole of attention (scores, mask, softmax, mix) without ever building the full table of "
     "scores in memory.",
     "The answer is the same as the step-by-step version, but much faster and lighter on long texts, because memory traffic, "
     "not arithmetic, is what limits attention on a GPU.",
     [["call:scaled_dot_product_attention call:flash_attn_func call:flash_attn_qkvpacked_func"]], after=("self_attention",))
idea("feed_forward", "The feed-forward layer",
     "Each position's vector is widened (usually four times), passed through a non-linear function such as GELU, and "
     "narrowed back.",
     "Attention moves information between positions; this layer then works on each position by itself. Most of a "
     "transformer's weights live here.",
     [["call:gelu call:relu call:silu call:new_gelu"], ["call:linear"], ["num:4"]], wide=True, no=("call:softmax",))
idea("residual", "Residual connections",
     "`x = x + f(x)`: each sub-layer's output is added to its input instead of replacing it.",
     "The layers only have to learn a correction to what is already there, and during backpropagation the gradient flows "
     "straight through the `+` to the early layers. Without it, networks this deep barely train.",
     [["residual"]], langs=("python",))
idea("transformer_block", "A transformer block",
     "Normalize, attend, add back; normalize, feed forward, add back.",
     "Communication (attention) followed by computation (the feed-forward layer): the whole model is mostly this one block, "
     "stacked a dozen or more times.",
     [["field:attn field:attention field:self_attn"], ["field:mlp field:ffn field:feed_forward field:ff"],
      ["field:ln_1 field:ln1 field:norm1 field:ln_2 field:ln2 field:norm2 field:input_layernorm field:attention_norm field:ffn_norm"]],
     after=("self_attention", "feed_forward", "layer_norm"), wide=True)
idea("embedding", "Embeddings: a learned vector for each token",
     "A table holds one learned vector per token (and, for positions, one per place in the text); looking a token up gives "
     "its vector.",
     "A token id like 4231 means nothing to a network. Learning a vector for each lets similar tokens end up with similar "
     "vectors. The position vectors tell the model where each token is, because attention by itself ignores order.",
     [["call:embedding"]])
idea("weight_tying", "Weight tying",
     "The table that turns tokens into vectors and the last layer that turns vectors back into token scores share one matrix.",
     "Both answer the same question (which vector goes with which token), so sharing saves a large share of the "
     "parameters and usually does not hurt, often helps.",
     [["tie:weight"]], after=("embedding",))
idea("sampling", "Writing one token at a time",
     "Run the model, take the scores for the last position, turn them into probabilities, draw one token, append it, and "
     "go round again.",
     "The model only ever predicts the next token; a whole text comes from feeding each guess back in. A temperature "
     "below 1 sharpens the probabilities and above 1 flattens them; top-k keeps only the k likeliest tokens, trading "
     "surprise for sense.",
     [["call:multinomial call:categorical"], ["call:softmax"], ["loop"]])
idea("weight_init", "Choosing the starting weights",
     "Weights start as small random numbers drawn from a chosen spread, and biases start at zero.",
     "If every weight started the same, every neuron would learn the same thing; if they started too large, the signal "
     "would blow up as it passes through the layers.",
     [["call:normal_ call:zeros_ call:xavier_uniform_ call:xavier_normal_ call:kaiming_normal_ call:kaiming_uniform_ call:trunc_normal_"]], minor=True)
idea("optimizer", "The optimizer",
     "The optimizer turns gradients into weight updates. Plain SGD steps by the gradient times the learning rate; Adam(W) "
     "also keeps a running average of each weight's gradient and of its square, and steps by their ratio.",
     "Weights whose gradients are noisy or tiny still get sensible step sizes without hand-tuning. The W in AdamW is weight "
     "decay, a gentle pull of the weights toward zero that usually helps the model generalise.",
     [["call:adamw call:adam call:rmsprop call:adagrad call:optim.sgd"]], after=("gradient_descent",))
idea("lr_schedule", "Learning-rate warm-up and decay",
     "The learning rate starts small, climbs over the first steps, and then slowly falls, often along a cosine curve, "
     "to a floor.",
     "At the start the weights are random and big steps can wreck them; at the end, small steps let the model settle into a "
     "good spot instead of bouncing around it.",
     [["name:warmup_iters name:warmup_steps name:num_warmup_steps attr:warmup_steps name:warmup_ratio call:cosineannealinglr "
       "call:onecyclelr call:lambdalr call:get_cosine_schedule_with_warmup"]])
idea("grad_accumulation", "Gradient accumulation",
     "Several small batches are run backward one after another before the optimizer takes a step, and their gradients add up.",
     "It gives the effect of a big batch on a GPU that cannot hold one. The loss is divided by the number of small batches "
     "so that the sum is an average.",
     [["name:gradient_accumulation_steps name:grad_accum_steps name:accumulation_steps name:accum_steps name:gradient_accumulation"]])
idea("mixed_precision", "Mixed precision",
     "Most of the maths runs in 16-bit numbers, which are faster and take half the memory, while the steps that need it "
     "stay in 32-bit.",
     "16-bit numbers can round tiny gradients down to zero; a gradient scaler multiplies the loss up before "
     "backpropagation and divides the gradients back down afterwards to avoid that.",
     [["call:autocast call:gradscaler"]])
idea("grad_clip", "Gradient clipping",
     "If the gradients' total size is above a limit, they are all scaled down to fit under it.",
     "One unlucky batch can produce enormous gradients; capping them keeps a single step from undoing hours of training.",
     [["call:clip_grad_norm_ call:clip_grad_norm call:clip_grad_value_ call:clip_by_global_norm"]])
idea("checkpoint", "Checkpoints",
     "Now and then, the model's weights, the optimizer's state and the step number are saved to a file.",
     "Training can take days; a checkpoint turns a crash into a short delay and lets the model be used elsewhere. The "
     "optimizer's state matters too: Adam's running averages are part of where training had got to.",
     [["call:torch.save call:save"], ["name:checkpoint name:ckpt str:model str:optimizer call:state_dict"]],
     [["call:load_state_dict"], ["call:torch.load call:load"]])
idea("distributed", "Training on many GPUs at once",
     "Each GPU runs its own copy of the model on its own slice of the data; after the backward pass, the gradients are "
     "averaged across all the copies.",
     "Every copy then takes the same step and stays identical, so more data is learned from in the same time. Usually one "
     "process, the first, does the logging and saving.",
     [["call:distributeddataparallel call:init_process_group call:all_reduce call:fullyshardeddataparallel"]])
idea("eval_mode", "Measuring without learning",
     "To check progress, the model is switched to evaluation mode, run on data it does not train on with gradients turned "
     "off, and switched back.",
     "Evaluation mode turns off randomness like dropout so the numbers are steady; gradients off saves memory and time; "
     "held-out data shows whether the model learned the task or just memorised its examples.",
     [["call:eval"], ["call:train"], ["call:no_grad deco:no_grad call:inference_mode deco:inference_mode"]], minor=True)
idea("dropout", "Dropout",
     "During training, a random share of the numbers is set to zero at every step; at evaluation time nothing is dropped.",
     "The network cannot lean on any single unit, because it may vanish at any step, so it learns more robust features and "
     "memorises less.",
     [["call:dropout"]], minor=True)
idea("train_val_split", "Keeping data back to test on",
     "The data is split: most of it for training, a slice held back for checking.",
     "A model can memorise what it has seen; only its score on data it never trained on says whether it learned anything "
     "that carries over.",
     [["name:train_data name:train_ids name:train_set name:x_train name:train_dataset name:train_split"],
      ["name:val_data name:val_ids name:val_set name:x_val name:x_test name:test_data name:val_dataset name:test_set"]], wide=True)
idea("char_tokens", "Characters as tokens",
     "Every distinct character in the text gets a number (string to integer, `stoi`) and back (`itos`).",
     "The simplest tokenizer there is: a tiny vocabulary and no unknown words, at the cost of long sequences, since every "
     "letter is a step.",
     [["name:stoi name:itos name:char_to_idx name:idx_to_char name:char2idx name:idx2char"]], wide=True)
idea("bpe", "Byte-pair encoding",
     "Text is split into frequent chunks rather than single letters: common words become one token, rare ones a few.",
     "It sits between the two extremes: far fewer steps than characters, yet any text can still be written, because it can "
     "always fall back to single bytes.",
     [["call:get_encoding call:encode_ordinary import:tiktoken import:sentencepiece import:tokenizers ext:tiktoken* ext:sentencepiece*"]], wide=True)
idea("random_windows", "Batches of random windows",
     "Random places in the text are picked and a window of tokens cut out at each; the target is the same window moved one "
     "token to the right.",
     "Every position in a window is a training example (given the tokens so far, guess the next), and random windows keep "
     "the batches varied.",
     [["call:randint"], ["call:stack"]])
idea("pretrained", "Starting from trained weights",
     "The weights of a model someone already trained are copied, tensor by tensor, into this model's matching parameters.",
     "Starting from a model that already knows a language is far cheaper than training from scratch; fine-tuning builds on "
     "exactly this.",
     [["call:from_pretrained"], ["call:state_dict call:load_state_dict call:copy_"]])
idea("config_object", "All the settings in one object",
     "One small class lists every setting with its default value.",
     "Passing one object instead of a dozen arguments keeps every part agreeing on sizes, and saving it next to the "
     "results means the same thing can be rebuilt later.",
     [["deco:dataclass"], ["cname:*config cname:*settings cname:*options"]], minor=True)
idea("convolution", "Convolution",
     "A small grid of weights slides over the input (an image, a sound) and gives one number at each place: how strongly "
     "that patch matches the pattern.",
     "The same few weights are used everywhere, so a pattern is recognised wherever it appears and the layer needs far "
     "fewer weights than a fully connected one.",
     [["call:conv2d call:conv1d call:conv3d call:convolve call:convolve2d"]])
idea("batch_norm", "Batch normalization",
     "Each feature is rescaled by the mean and spread it has across the current batch, then stretched and shifted by "
     "learned amounts.",
     "It keeps the layers' inputs in a steady range while training, so higher learning rates work; at evaluation time "
     "running averages are used instead of the batch's own.",
     [["call:batchnorm1d call:batchnorm2d call:batch_norm call:batchnormalization"]])
idea("cross_entropy", "Cross-entropy loss",
     "The model gives every possible answer a probability; the loss is minus the log of the probability it gave the right one.",
     "Being confidently wrong costs a lot and being confidently right costs almost nothing. Paired with softmax, its "
     "gradient is simply the predicted probabilities minus the true ones, which is smooth to learn from.",
     [["call:cross_entropy call:crossentropyloss call:nll_loss call:log_softmax call:binary_cross_entropy call:binary_cross_entropy_with_logits"]])
idea("kv_cache", "Remembering past keys and values",
     "While writing text, the keys and values of the tokens already written are kept, so each new token only computes its own.",
     "Without it, every new token would redo the attention work for the whole text so far; with it, writing gets much faster "
     "for the cost of memory.",
     [["name:past_key_values name:kv_cache attr:kv_cache name:layer_past attr:cache_k attr:cache_v name:past_kv"]], after=("self_attention",))
idea("rotary", "Rotary positions",
     "Instead of adding a position vector, each query and key is rotated by an angle that depends on its position.",
     "The dot product of two rotated vectors depends only on how far apart they are, so attention sees relative distance "
     "directly, which carries over to longer texts.",
     [["call:apply_rotary_emb call:apply_rotary_pos_emb call:precompute_freqs_cis name:freqs_cis call:rotate_half"]], after=("self_attention",))
idea("lora", "LoRA: training a small add-on",
     "The big weight matrices stay frozen; next to each, two thin matrices are trained whose product is added to it.",
     "Only a tiny fraction of the numbers is trained and saved, so one base model can carry many cheap adaptations.",
     [["name:lora_a name:lora_b field:lora_a field:lora_b attr:lora_a attr:lora_b"]])
idea("torch_compile", "Compiling the model",
     "`torch.compile` traces the model once and turns it into fused, faster GPU code.",
     "Same results, fewer trips to memory; the first step is slow while it compiles.",
     [["call:torch.compile"]], minor=True)

# ---------------------------------------------------------------- searching and classic structures

idea("depth_first", "Depth-first search",
     "From a node, go as deep as possible along one branch before backing up to try the next; a `visited` set remembers "
     "where it has been.",
     "Recursion makes it a few lines long, and the `visited` set is what keeps it from going round in circles when the "
     "graph has cycles.",
     [["recurse"], ["name:visited name:seen attr:visited attr:seen name:marked"]])
idea("breadth_first", "Breadth-first search",
     "Visit the start, then everything one step away, then everything two steps away, keeping a queue of places still to visit.",
     "It reaches each place by the fewest steps, so it finds shortest paths in unweighted graphs; the seen set keeps it "
     "from visiting anything twice.",
     [["call:popleft call:shift call:pop_front pop0"], ["name:queue name:q name:frontier name:todo name:fifo"],
      ["name:visited name:seen name:dist name:distance name:depth name:parents"]])
idea("binary_search", "Binary search",
     "Look at the middle of a sorted list; the answer must be in one half, so throw the other half away and repeat.",
     "A million items take about twenty looks instead of a million. It only works because the list is kept sorted, which "
     "is why so many structures keep their keys in order.",
     [["midpoint"], ["while loop"]], [["call:bisect call:bisect_left call:bisect_right call:binary_search call:binarysearch call:sort.search"]])
idea("priority_queue", "A priority queue",
     "A heap always hands out the smallest item next, quickly, even while items keep being added.",
     "Each push or pop costs a few steps (log n) instead of sorting everything again, which is what schedulers, shortest-path "
     "searches and merge steps need.",
     [["call:heappush call:heappop call:heapify call:heap.push call:heap.pop call:binaryheap"]])
idea("hash_table", "A hash table",
     "A key's hash picks a bucket in an array; keys that land in the same bucket are chained in a short linked list. "
     "Finding a key is one hash and a look along one chain.",
     "Lookups stay fast however many keys there are, as long as the table grows when it fills up, so that chains stay short.",
     [["fn:*hash* call:*hash*"], ["attr:sizemask attr:mask name:mask op:% op:&"], ["attr:next name:next"], ["fn:*rehash* fn:*expand* fn:*resize* fn:*grow*"],
      ["fn:*find* fn:*lookup* fn:*get*"]], wide=True, langs=SYSTEMS)
idea("incremental_rehash", "Growing the table a little at a time",
     "When the table must grow, a second, bigger table is made and the keys move over a few buckets at a time, on each "
     "operation and in spare moments; meanwhile lookups check both tables.",
     "Moving millions of keys in one go would freeze everything for that long; spreading the move keeps every single "
     "operation quick.",
     [["fn:*rehash*"], ["attr:rehashidx name:rehashidx attr:rehash_idx attr:rehashing name:rehashing"]], after=("hash_table",))
idea("linked_list", "A doubly linked list",
     "Each item points to the one before and the one after it, and the list remembers its first and last items.",
     "Adding or removing at either end, or in the middle given the item, needs no moving of other items. Finding the "
     "n-th item, though, means walking.",
     [["attr:next"], ["attr:prev"], ["attr:head field:head"], ["attr:tail field:tail"]], wide=True, langs=SYSTEMS)
idea("skip_list", "A skip list",
     "A sorted linked list where each node also gets a random number of extra 'express lane' pointers that skip ahead. A "
     "search runs along the top lane and drops a lane whenever it would overshoot.",
     "It gives the quick search of a balanced tree with much simpler code: no rebalancing, just a coin flip for each new "
     "node's height.",
     [["fn:*randomlevel* fn:*random_level*"]], [["attr:level"], ["attr:forward"], ["call:random call:rand"]], wide=True)
idea("radix_tree", "A radix tree",
     "A tree of keys where each edge holds a run of characters and keys that share a beginning share a path.",
     "Shared prefixes are stored once, which saves memory for keys like `user:1001:name`, and it can list every key that "
     "starts with something.",
     [["fn:rax* fn:*radix* cname:*radix*"], ["attr:iscompr attr:*prefix* field:*prefix* attr:*compr*"]], wide=True)
idea("trie", "A trie",
     "A tree where each step down spells one more letter, so every word is a path from the root.",
     "Looking up a word takes as many steps as it has letters, however many words are stored, and finding every word with "
     "a given start is a walk below one node.",
     [["cname:trie cname:trienode cname:trie_* fn:trie_* fn:*_trie fn:*_trie_*"]])
idea("bloom_filter", "A Bloom filter",
     "A row of bits; adding an item sets the bits at a few hashed places, and checking an item looks at those same places.",
     "If any bit is unset the item was never added, for certain; if all are set it probably was. A few bits per item "
     "answer 'definitely not here' without touching the disk.",
     [["cname:*bloom* fn:*bloom*"]])
idea("hyperloglog", "HyperLogLog: counting without remembering",
     "It estimates how many different items it has seen by keeping, for each of many buckets, the longest run of leading "
     "zero bits among the hashes that fell in it.",
     "Exact counting needs memory for every item; this needs a few kilobytes whatever the count, for an error of around "
     "one percent.",
     [["2+ fn:hll* fn:*hyperloglog*"]])
idea("geohash", "Geohash",
     "Latitude and longitude are interleaved bit by bit into one number, so places close together usually get numbers "
     "close together.",
     "Any sorted index can then answer 'what is near here' with a few range lookups.",
     [["fn:geohash* fn:*geohash*"]])
idea("sds", "Strings that know their length",
     "Each string keeps a small header, just before its characters, with its length and how much room is allocated.",
     "Unlike a plain C string, finding the length is instant, the text may contain zero bytes, and appending can reuse "
     "spare room instead of allocating every time.",
     [["attr:len"], ["attr:alloc"], ["fn:*makeroomfor* fn:*grow* fn:*reserve*"]], wide=True, langs=("c",))
idea("ref_counting", "Reference counting",
     "An object counts how many places hold it; each new holder adds one, each one that lets go takes one away, and at "
     "zero the object is freed.",
     "Memory is freed the moment nothing uses it, with no garbage-collector pauses, and one object can be shared safely by "
     "many holders. Two objects that point at each other, though, are never freed.",
     [["attr:refcount attr:refcnt attr:ref_count"], ["fn:*decr*ref* fn:*unref* fn:*decref* aug-=:refcount aug-=:refcnt aug-=:ref_count"]], wide=True)
idea("allocator", "One door for all memory",
     "Every allocation goes through the program's own small functions, which call the real allocator and keep count of "
     "the bytes in use.",
     "The program always knows its own memory use (needed to enforce a memory limit), and the allocator underneath can be "
     "swapped in one place.",
     [["fn:*malloc*"], ["call:malloc call:je_malloc call:tc_malloc call:calloc"], ["name:*used_memory* attr:*used_memory* call:*used_memory*"]],
     wide=True, langs=("c",))
idea("memory_mapped", "Memory-mapped files",
     "The file is mapped into the program's memory: reading a byte of the array reads that byte of the file, and the "
     "operating system loads pages as they are touched.",
     "No read calls or buffers to manage, and the operating system's cache does the caching. The data can be far bigger "
     "than memory, since only the touched pages are loaded.",
     [["call:mmap call:memmap call:mapviewoffile"]])

# ---------------------------------------------------------------- databases and servers (Redis, bbolt, SQLite-like)

idea("event_loop", "An event loop",
     "One thread asks the operating system which connections have something to read or room to write (`epoll`, `kqueue`, "
     "`select`), handles exactly those, runs any timers that are due, and asks again.",
     "One thread can serve thousands of clients because it never waits on any one of them. The catch: every handler must "
     "be quick, since a slow one holds up everybody.",
     [["call:epoll_wait call:epoll_pwait call:kevent call:*apipoll*"]], [["fn:*processevents*"], ["loop"]])
idea("wire_protocol", "Reading requests off the wire",
     "Bytes from a client arrive in whatever pieces the network delivers; the server keeps them in a buffer and acts only "
     "once a whole request is there. Redis's protocol says up front how many parts follow (`*3`) and how long each is (`$5`).",
     "Length prefixes mean the parser never has to guess where a value ends, so values may hold any bytes, newlines "
     "included, and a half-arrived request simply waits for more.",
     [["fn:processmultibulkbuffer fn:processinlinebuffer fn:*multibulk* fn:*readquery*"]],
     [["fn:*parse*request*"], ["call:*recv* call:*socket* attr:*socket* name:*socket* name:conn attr:conn param:conn "
                                 "call:*read_exact* name:*buffer* attr:*buffer* param:*buffer* attr:querybuf"]])
idea("command_table", "A table of commands",
     "Every command name maps to the function that runs it, together with facts about it: how many arguments it takes, "
     "whether it writes.",
     "Adding a command is one more entry. Because the facts are data, checks like 'wrong number of arguments' or 'no writes "
     "on a read-only copy' are made in one place for all commands.",
     [["fn:lookupcommand fn:lookup_command fn:lookupcommandbysds name:*commandtable* name:*command_table* attr:*commandtable*"], ["attr:arity name:arity attr:proc"]],
     wide=True)
idea("fork_snapshot", "Saving a snapshot with fork()",
     "To write all the data to disk without stopping, the server calls `fork()`: the child process gets a frozen copy of "
     "memory and writes it out while the parent keeps serving.",
     "The operating system shares memory pages between the two and copies a page only when the parent changes it "
     "(copy-on-write), so the snapshot is consistent and nearly free until many writes pile up.",
     [["call:fork call:*fork*"], ["fn:*save* fn:*dump* fn:*snapshot* fn:*background*"]], langs=("c", "cpp"))
idea("append_only_log", "An append-only log",
     "Every change is written to the end of a log file as it happens; after a crash, replaying the log rebuilds the data.",
     "Appending is the fastest way to write to a disk, and a log never overwrites good data with half-written data. "
     "`fsync` is the promise that the bytes really reached the disk, so how often to call it is the classic speed-versus-"
     "safety setting.",
     [["call:fsync call:fdatasync call:*fsync* call:sync_all call:sync_data"], ["fn:*append* fn:*_log fn:log_* fn:*wal* fn:*aof* fn:*flush* fn:*journal*"],
      ["call:write call:write_all call:fwrite call:*write*"]],
     [["cname:wal cname:*writeaheadlog* cname:*write_ahead_log*"]])
idea("log_structured", "A log-structured store",
     "Every write, even an update or a delete, is added to the end of one file. A table in memory, the key directory, "
     "remembers where each key's latest value starts in the file, so a read is a single seek.",
     "Writing only at the end is the fastest thing a disk does, and a crash can only cut off the last entry. The price is "
     "dead space: old values stay in the file until compaction copies the live ones into a new file.",
     [["attr:keydir field:keydir name:keydir fn:*keydir* name:key_dir attr:key_dir"]], wide=True)
idea("containers", "Containers: a process with its own view of the machine",
     "A container is an ordinary process that the kernel gives its own view of the machine: its own list of processes, "
     "network, host name and folders (namespaces), and a cap on the CPU and memory it may use (control groups).",
     "It keeps programs apart almost as well as a virtual machine, yet starts in a blink and costs little, because nothing "
     "is emulated: every container shares the one kernel.",
     [["str:*clone_new* name:clone_new* attr:clone_new* call:unshare call:setns call:*.unshare call:*.setns "
       "attr:linuxnamespace attr:pidnamespace attr:networknamespace attr:mountnamespace attr:utsnamespace attr:ipcnamespace "
       "str:/proc/*/ns/*"],
      ["str:*/cgroup* attr:cgroups attr:cgroupparent field:cgroupparent attr:cgroupspath field:cgroupspath "
       "attr:cgroupnsmode field:cgroupnsmode attr:cgroupnamespace name:*cgroupmanager* attr:*cgroupdriver*"]], wide=True)
idea("union_fs", "Layers seen as one folder",
     "An image is a stack of read-only layers, each holding only the files that changed. The kernel shows the stack as one "
     "folder, and each container writes into a thin layer of its own on top: a file is copied up only when it is first changed.",
     "Many containers made from one image share its layers on disk, and starting one copies nothing.",
     [["str:*lowerdir*"], ["str:*upperdir* str:*workdir* name:*upperdir* attr:*upperdir*"]], wide=True)
idea("filter_score", "Placing work: filter, then score",
     "To place a piece of work, first rule out every machine that cannot take it (the filters), then give each machine left "
     "a score and pick the best one.",
     "Hard rules and preferences stay apart, so a new rule is one more filter or one more scorer instead of a change to the "
     "whole decision.",
     [["fn:*filterplugin* fn:*filter_plugin* fn:*findnodesthatfit* fn:*find_nodes_that_fit* fn:*feasible*"],
      ["fn:*scoreplugin* fn:*score_plugin* fn:*prioritize*"], ["fn:*selecthost* fn:*select_host* fn:*bindplugin* fn:*bind_plugin*"]],
     wide=True, langs=SYSTEMS + ("python",))
idea("watch", "Watching for changes",
     "Instead of asking again and again whether something changed, a client opens a watch, and the server sends it each "
     "change as it happens, numbered so the client can pick up where it left off after a break.",
     "Clients hear of a change at once, and the server is not flooded with questions whose answer is mostly 'nothing new'.",
     [["fn:*watch* cname:*watch*"], ["name:rev name:startrev name:minrev field:minrev attr:minrev attr:currentrev "
       "name:*revision* attr:*revision* field:*revision* name:*resourceversion* attr:*resourceversion*"]], wide=True)
idea("leases", "Leases: a promise that runs out",
     "A lease is granted for a while, its time to live. Whatever hangs on it (a key, a lock, a leader's term) goes away "
     "when the lease runs out, unless its holder keeps renewing it.",
     "A holder that crashes cannot say goodbye; with a lease the system notices anyway, because the renewals stop and the "
     "lease ends by itself.",
     [["cname:*lease* fn:*lease* name:*lease* attr:*lease*"], ["fn:*renew* fn:*keepalive* fn:*keep_alive* fn:*revoke*"],
      ["name:ttl attr:ttl field:ttl name:*ttl attr:*ttl field:*ttl"]], wide=True)
idea("log_rewrite", "Compacting the log",
     "A log only ever grows, so now and then it is rewritten as the shortest list of operations that rebuilds the current "
     "data, and the old log is thrown away.",
     "Replaying a log after a crash takes as long as the log is long; compacting keeps both disk use and recovery time in check.",
     [["fn:*rewriteappendonly* fn:*aofrewrite* fn:*rewriteaof* fn:*compact*log* fn:*log*compact*"]], after=("append_only_log",))
idea("expiry", "Keys that expire",
     "A key can carry a time of death. Dead keys are removed lazily, when someone touches them, and by a regular sweep "
     "that looks at keys with a deadline.",
     "Lazy removal costs nothing extra but leaves untouched dead keys in memory, so it is paired with the sweep; checking "
     "only a sample each time keeps the sweep cheap.",
     [["fn:*expire* fn:*ttl*"], ["call:*mstime* call:*ustime* call:time.time call:now call:time.now call:monotonic"]])
idea("eviction", "Making room: evicting keys",
     "When memory is full, keys are thrown out by a policy: least recently used, least frequently used, or soonest to expire.",
     "An exact least-recently-used order would need every key kept in order of use; sampling a few keys and evicting the "
     "best of them gets close for a fraction of the cost.",
     [["fn:*evict*"], ["name:lru* name:*lru name:*_lru* attr:lru* attr:*lru attr:*_lru* fn:lru* fn:*lru fn:*_lru* fn:*lruorlfu* "
                       "name:lfu* name:*lfu name:*_lfu* attr:lfu* attr:*lfu fn:lfu* fn:*lfu fn:*_lfu* name:maxmemory attr:maxmemory"]])
idea("lru_cache", "A cache that forgets the oldest",
     "Recent results are kept in an ordered table; each use moves an entry to the end, and when the table is full the "
     "entry at the front, the least recently used, is dropped.",
     "Memory stays bounded while whatever is in use stays fast.",
     [["call:move_to_end"], ["call:popitem"]])
idea("replication", "Copies on other servers",
     "A primary sends every write to its replicas, which apply them in the same order. A replica that falls behind catches "
     "up from a backlog of recent writes, or from a full copy.",
     "Copies spread the reading load and survive the loss of a machine. The offset (how far along the stream a replica "
     "has got) is what lets it resume instead of starting over.",
     [["fn:*replica* fn:*slave* fn:*replication* fn:*follower*"], ["name:*offset* attr:*offset* attr:*backlog* name:*backlog*"]])
idea("raft", "Raft: agreeing on one log",
     "Several servers keep copies of one log. One is elected leader for a numbered term; writes go to it, and an entry "
     "counts as committed once a majority of the servers have stored it.",
     "Any two majorities share at least one server, so even when some crash or the network splits, two leaders can never "
     "both commit conflicting entries.",
     [["name:term attr:term field:term"], ["fn:*vote* cname:*vote* name:*vote*"], ["fn:*heartbeat* name:*heartbeat* attr:commit_index name:commit_index fn:*append*"]],
     after=("append_only_log",), wide=True)
idea("hash_slots", "Sharing keys between servers",
     "Each key is hashed to one of a fixed number of slots, and each server owns some of the slots.",
     "Adding a server means moving whole slots, not rehashing every key, and a client can work out by itself which server "
     "holds a key.",
     [["fn:*hashslot* fn:*key_slot* fn:*getslot*"], ["call:crc16 call:*crc16* call:crc32 call:*crc*"]])
idea("checksum", "Checksums",
     "A short number computed from the bytes is stored next to them and computed again when they are read back.",
     "If the two differ, the data was damaged (a torn write, a bad disk). It detects damage; it does not repair it.",
     [["fn:*checksum* fn:crc* fn:*_crc* fn:*crc16* fn:*crc32* fn:*crc64* fn:sum64 fn:*fnv*"],
      ["call:crc* call:*_crc* call:*crc16* call:*crc32* call:*crc64* call:*checksum* call:*fnv* call:xxh* call:*_xxh* call:new64a call:sum64"]])
idea("pubsub", "Publish / subscribe",
     "Parts of the program register for a message name or channel; anyone can then send a message to it, and every "
     "subscriber gets it.",
     "The sender does not need to know who listens, so parts can be added or removed without touching each other. The "
     "price: to follow who reacts to what, search for the message name.",
     [["fn:*subscribe* method:subscribe"], ["fn:*publish* method:publish"]], wide=True)
idea("transactions", "Transactions: all or nothing",
     "A group of changes that happens completely or not at all: begin, make the changes, then commit to keep them or roll "
     "back to undo them.",
     "Without it, a crash or an error halfway through leaves the data half-changed; with it, everyone else only ever sees "
     "the before or the after.",
     [["fn:commit fn:*_commit fn:*commit method:commit"], ["fn:*rollback* method:rollback fn:*abort* fn:*discard*"]], [["fn:multicommand"], ["fn:execcommand"]], wide=True,
     no=("fn:*parse*commit* fn:*parse*rollback*",))          # reading the word COMMIT in a query is the parser's job
idea("mvcc", "Many versions at once (MVCC)",
     "A write adds a new version of a value, tagged with the transaction that wrote it, instead of overwriting it. A "
     "transaction reads the newest version that was committed when it began.",
     "Readers never wait for writers and writers never wait for readers, and each transaction sees one consistent snapshot "
     "even while others change the data.",
     [["fn:*visible*"], ["name:*version* attr:*version* name:txid attr:txid"], ["name:*txn* attr:*txn* attr:active name:active"]],
     [["attr:generations"], ["fn:*compact*"], ["attr:revs name:atrev attr:modified"]], after=("transactions",))
idea("btree", "A B-tree",
     "Keys are kept sorted in pages that each hold many keys. Inner pages hold keys that say which child to go down to; "
     "leaf pages hold the data. A full page splits in two and passes a key up to its parent.",
     "Each page is one read from disk, and with hundreds of keys per page a tree three or four levels deep holds millions "
     "of rows, so any key is a handful of reads away. Splitting upward keeps every leaf at the same depth.",
     [["fn:*leaf* name:*leaf* attr:*leaf*"], ["fn:*split* call:*split*"], ["fn:*find* fn:*search* fn:*seek* fn:*lookup* call:*search"]],
     after=("binary_search",), wide=True, langs=SYSTEMS)
idea("pager", "Pages: the file in fixed-size blocks",
     "The database file is cut into pages of one size (often 4 KB). A page is read into memory the first time it is needed "
     "and kept there; changed pages are written back.",
     "Disks and the operating system move data in blocks anyway. Fixed-size pages make 'page 7' a simple offset (7 times "
     "the page size) and make it cheap to keep only the pages in use.",
     [["fn:*pager* name:pager attr:pager fn:get_page fn:*page*"], ["name:page_size name:pagesize attr:pagesize attr:page_size"],
      ["call:lseek call:read call:pread call:mmap call:seek call:readat"]], wide=True)
idea("cursor", "A cursor",
     "An object that points at one place in a table or tree and can move to the next row; code that reads rows asks the "
     "cursor, not the tree.",
     "It hides how rows are stored (which page, which slot), so scanning, seeking to a key and inserting in the right spot "
     "all share one way of moving around.",
     [["cname:cursor cname:*cursor fn:*cursor*"], ["fn:*advance* method:next fn:*next* method:seek fn:*seek* method:first"]], wide=True)
idea("serialize", "Turning records into bytes",
     "Each record is written into a fixed layout of bytes (this field at offset 0, that one at offset 4) and read back the "
     "same way.",
     "Disk pages hold bytes, not objects. A fixed layout means a record's place in a page can be computed, and the layout "
     "is the contract that every page on disk keeps.",
     [["fn:serialize* fn:*_serialize* fn:marshal* fn:*_marshal*"], ["fn:deserialize* fn:*_deserialize* fn:unmarshal* fn:*_unmarshal*"],
      ["call:memcpy call:to_bytes call:from_bytes call:struct.pack call:struct.unpack call:putuint* call:to_be_bytes call:to_le_bytes"]], wide=True)
idea("varint", "Variable-length integers",
     "Small numbers take one byte and bigger ones more: each byte holds seven bits of the number, and the eighth says "
     "whether another byte follows.",
     "Most stored numbers are small, so this saves most of the space that a fixed eight bytes would waste.",
     [["fn:*varint* fn:*uvarint* fn:*zigzag* fn:*backlen*"]])
idea("freelist", "Reusing freed pages",
     "Pages that no longer hold data are remembered in a list, and new data goes into those before the file is made bigger.",
     "Without it, the file would only ever grow; with it, the space of deleted data is used again.",
     [["cname:freelist cname:*freelist name:freelist attr:freelist name:free_list attr:free_list"]])
idea("repl", "A read-eval-print loop",
     "Show a prompt, read one line, run it, print the answer, and go round again.",
     "It is the simplest front door for a database or a language: every feature can be tried by typing it.",
     [["call:getline call:readline call:read_line call:fgets call:linenoise call:input call:*read_input*"], ["while"],
      ["call:*prompt* attr:*prompt* name:*prompt* call:linenoise call:input"]])
idea("prepare_execute", "First understand the statement, then run it",
     "A command is first turned into a small structure (which statement, which values), and only then executed.",
     "Mistakes in the command are caught before anything changes, and the code that executes works on clean data instead "
     "of text.",
     [["fn:prepare_* fn:*_prepare* fn:prepare"], ["fn:execute_* fn:*_execute* fn:execute"],
      ["cname:*statement* cname:*stmt* name:*statement* attr:*statement* param:*statement* name:stmt attr:stmt param:stmt "
       "name:sql attr:sql param:sql fn:*statement*"]], wide=True)
idea("sql_pipeline", "From SQL text to rows: parse, plan, execute",
     "A query passes through stages: the parser turns the text into a tree, the planner decides how to get the rows "
     "(which index, which join order), and the executor walks the plan and produces them.",
     "Separating what is asked (the tree) from how to get it (the plan) is what lets a database pick a fast way without "
     "the query changing.",
     [["dir:parser file:parser file:parse"], ["dir:planner file:planner file:plan file:optimizer dir:optimizer"],
      ["dir:execution dir:executor file:executor file:execute"]], scope="repo")
idea("sql_strings", "Talking to the database in SQL",
     "The program sends the database queries written in SQL: what to fetch or change, not how.",
     "Values belong in placeholders (`?`, `%s`, `$1`), never pasted into the text: then the database keeps code and data "
     "apart, which is what stops SQL injection.",
     [["str:select * from*", "str:insert into*", "str:update * set*", "str:create table*", "str:delete from*"]])

idea("query_builder", "Queries written as Python expressions",
     "`Query().age > 18` does not compare anything when it runs. Reading `.age` records a path, and `>` returns a small "
     "test that is applied to each document later, when the search runs.",
     "Queries read like ordinary Python and can be combined with `&`, `|` and `~`, yet nothing is evaluated until there "
     "is data to test. Because a query is an object, it can also be hashed and used as the key of a cache.",
     [["dunder:__getattr__ dunder:__getitem__"], ["3+ dunder:__eq__ dunder:__ne__ dunder:__lt__ dunder:__le__ dunder:__gt__ dunder:__ge__ method:matches method:search"]],
     wide=True, langs=("python",))
idea("pluggable_storage", "A storage layer you can swap",
     "Everything the database knows about disks is behind two methods, `read` and `write`, declared once in an abstract "
     "class. Each kind of storage (a JSON file, plain memory) fills them in its own way.",
     "The rest of the code never touches a file, so a new place to keep data is one new class, and tests can use the "
     "in-memory one to run fast and leave nothing behind.",
     [["base:abc base:*storage* cname:*storage* deco:abstractmethod"], ["method:read method:load"], ["method:write method:save"]], wide=True)
idea("middleware", "Middleware: a wrapper with the same face",
     "A middleware takes a storage, keeps it inside, and offers the same methods; each call can do something extra "
     "(cache, log, check) before passing it on to the storage within.",
     "Behaviour is added by wrapping, not by editing the storage, and wrappers can be stacked. `__getattr__` forwards "
     "whatever the wrapper does not handle itself, so it looks exactly like what it wraps.",
     [["cname:*middleware* base:*middleware*"]], [["dunder:__getattr__"], ["call:getattr"], ["method:read"], ["method:write"], ["field:storage field:_storage field:wrapped field:_wrapped field:inner field:_inner"]],
     wide=True)
idea("write_buffer", "Holding writes back and saving them in batches",
     "Writes go to a copy in memory and a counter goes up; only when the counter reaches a limit, or the database is "
     "closed, is everything written out at once.",
     "Each save is slow because it rewrites the file, so batching makes many writes cost one save. The price is that a "
     "crash loses what was not flushed yet, which is why closing always flushes.",
     [["fn:flush method:flush fn:*_flush fn:flush_*"], ["aug+=:*count*", "aug+=:*modified*", "aug+=:*dirty*", "set:*dirty*"]], wide=True)
idea("json_file_db", "The whole database as one JSON file",
     "Reading loads the entire file with one `json.load`; writing turns everything back into text, writes it from the "
     "top, and cuts off whatever is left of the old text.",
     "It is about as simple as storage gets, and the file can be read by a person. Every write rewrites the whole file, "
     "though, so it suits small data. `truncate` matters: if the new text is shorter, the old file's tail would remain.",
     [["call:json.dump call:json.dumps"], ["call:seek"], ["call:truncate call:fsync call:flush"]])
idea("doc_ids", "Every record gets an id",
     "Each new document gets the next number, worked out once from the largest id in the table and then counted up; "
     "updates and removals find documents by it.",
     "An id that never changes, and is never handed out twice, means a saved id can never end up pointing at a "
     "different document.",
     [["fn:*next_id attr:_next_id name:_next_id fn:*new_id"]])
idea("query_cache", "Remembering answers until the data changes",
     "The results of recent searches are kept, keyed by the query, and every write empties that store.",
     "Asking the same question twice costs nothing the second time, and clearing on every write is the simplest rule "
     "that never serves an answer the data no longer gives.",
     [["attr:_query_cache attr:query_cache attr:_results_cache attr:results_cache attr:_result_cache"], ["call:clear call:clear_cache call:invalidate"]], wide=True)

# ---------------------------------------------------------------- languages and tools (CodeLens and the like)

idea("lexer", "A lexer: characters into words",
     "Characters are read one by one and grouped into tokens: a keyword, a number, a name, a symbol.",
     "The parser can then think in words instead of characters; skipping spaces and reading a quoted string are handled "
     "once, here.",
     [["cname:lexer cname:*lexer cname:*tokenizer fn:*lex* fn:*tokenize* fn:*next_token*"], ["name:*token* cname:token attr:tokens"],
      ["fn:*peek* call:*peek* fn:*advance* call:*advance* fn:*next_char* fn:*read_char* call:*read_char* fn:next_if* call:*next_if* "
       "attr:current_char attr:cur_char attr:curr_char call:*is_ascii_digit call:*is_alphabetic call:unicode.isdigit call:unicode.isletter"]],
     [["cname:lexer cname:*lexer cname:*tokenizer fn:*lex* fn:*tokenize*"], ["attr:lastgroup"]], wide=True)
idea("recursive_descent", "A recursive-descent parser",
     "One function per rule of the grammar (`parse_statement`, `parse_expression`, ...), each calling the others for the "
     "parts inside it.",
     "The code mirrors the grammar, so it is easy to read and extend; which function calls which decides operator "
     "precedence, lowest first.",
     [["fn:parse_expression fn:parse_expr fn:parse_statement fn:parse_term fn:parse_primary fn:parse_factor fn:parseexpression fn:parsestatement"],
      ["2+ fn:parse_* fn:parse*"]], after=("lexer",), wide=True)
idea("parse_tree", "Parsing code into a tree",
     "The source text is turned into a tree whose nodes are the program's pieces: a function holding statements holding "
     "expressions.",
     "Text is hard to reason about; a tree makes 'the arguments of this call' or 'the body of this loop' a matter of "
     "following a branch.",
     [["import:tree_sitter* import:*tree-sitter* call:ast.parse import:esprima import:acorn import:@babel/parser"]])
idea("node_types", "A tree of small node types",
     "Each kind of piece (a name, a call, an `if`) is its own small class holding just its parts, and one `walk` function "
     "visits them all.",
     "Code that studies the program can ask about kinds (is this a call?) instead of re-reading text, and a new study works "
     "for everything that was turned into these nodes.",
     [["10+ dataclass:*"], ["fn:walk fn:children fn:visit"]], after=("parse_tree",), wide=True)
idea("dispatch", "Picking the handler by name",
     "Instead of one long if/elif over every kind of node, there is one method per kind (`s_if`, `x_call`, ...), and the "
     "right one is found by building its name: `getattr(self, 's_' + kind)`.",
     "Handling a new kind is adding one method. It is the visitor pattern in its shortest form.",
     [["dispatch"]])
idea("interpreter", "An interpreter: running the tree",
     "Walk the tree and do what each node says: an addition node adds its two evaluated children; a call node evaluates "
     "its arguments and runs the body.",
     "The meaning of the whole language sits in one `eval` that calls itself on smaller pieces; many languages started "
     "out exactly like this.",
     [["fn:eval* fn:*evaluate* fn:interpret* fn:*_eval method:eval"], ["dispatch many:isinstance switch"]], after=("parse_tree",))
idea("name_resolution", "Resolving names",
     "Each name in the code is matched to the place where it was defined, looking in the innermost scope first and then "
     "outwards.",
     "Only then can a tool know that this `add` is that function in that file; following a call or renaming a variable "
     "both depend on it.",
     [["name:scope name:scopes attr:scopes attr:scope"], ["name:bindings attr:bindings name:symbols attr:symbols"], ["fn:*resolve* fn:*lookup*"]],
     after=("parse_tree",), wide=True)
idea("dfa_regex", "Regular expressions",
     "Patterns that match text are written in a small language of their own and compiled once.",
     "One line can say what would take a page of character-by-character code; the price is that it is easy to write one "
     "that matches more than meant.",
     [["3+ call:re.compile call:re.match call:re.search call:re.sub call:re.findall call:re.fullmatch"]], minor=True)

# ---------------------------------------------------------------- the web, the browser, and systems

idea("event_driven", "Code that waits for events",
     "Nothing here runs by itself: functions are registered to run when something happens, such as a click, a key or a "
     "message.",
     "The order in which things run is decided by the user, not by the file, so the question to ask of each function is "
     "'what sets this off?'.",
     [["call:addeventlistener"]], langs=("javascript", "typescript"))
idea("web_worker", "A Web Worker",
     "A script that runs in its own thread inside the browser; the page and the worker talk only by sending messages.",
     "Heavy work there does not freeze the page. Nothing is shared, so there is nothing to lock, but every message is copied.",
     [["call:worker call:postmessage"], ["attr:onmessage str:message"]], wide=True)
idea("client_routing", "Pages inside one page",
     "The address in the bar changes, but the browser does not load a new page: the code listens for the change and draws "
     "the matching view.",
     "Moving between views is instant and keeps the state in memory, while the back button and links to a view still work.",
     [["str:hashchange str:popstate call:pushstate call:replacestate"]])
idea("local_storage", "Remembering things in the browser",
     "Small settings are saved in the browser's own storage and read back the next time the page opens.",
     "No server or account is needed, but it stays in that one browser, and the user can clear it at any time, so code "
     "must cope with it being empty.",
     [["attr:localstorage name:localstorage"]])
idea("fetch_api", "Asking the server for data",
     "The page sends a request to the server's address and turns the answer, usually JSON, into objects.",
     "The page and the server can change separately as long as the shape of the answer stays the same; that shape is the "
     "contract between them.",
     [["call:fetch"], ["call:json"]], langs=("javascript", "typescript"))
idea("debounce", "Waiting for a pause",
     "Each new event cancels the pending timer and starts a new one, so the work runs only once things have been quiet for "
     "a moment.",
     "Typing a word fires an event per key; you want one search when the typing stops, not ten.",
     [["call:cleartimeout"], ["call:settimeout"]])
idea("background_work", "Work in the background",
     "Slow work runs on another thread or task, so the main one can keep answering; its result is picked up later.",
     "A server that waited for every slow job would freeze for everyone. The price is that data both sides touch needs a lock.",
     [["call:threading.thread call:thread call:pthread_create call:threadpoolexecutor call:run_in_executor call:create_task "
       "call:*thread.spawn call:tokio.spawn call:*task.spawn call:*thread.scope call:*spawn_blocking"]])
idea("locks", "Locks: one at a time",
     "Before touching shared data, a thread takes a lock; any other thread that wants it waits until it is released.",
     "Without it, two threads can interleave halfway through an update and leave the data broken in ways that happen only "
     "now and then.",
     [["call:lock call:rlock call:acquire call:pthread_mutex_lock attr:_lock attr:mu"]])
idea("signals", "Signals from the operating system",
     "The operating system can interrupt a program to tell it something (Ctrl+C sends SIGINT, `kill` sends SIGTERM), and "
     "a handler function runs then.",
     "A server uses it to shut down cleanly: finish writes, save, close files. Handlers must be tiny, since they can "
     "interrupt the program anywhere.",
     [["call:signal call:sigaction call:signal.signal call:signal.notify"]], langs=("c", "python", "go", "rust", "cpp"))
idea("subprocess", "Running another program",
     "The program starts another program, hands it arguments, and waits for its output or exit code.",
     "Reusing a tool that already does the job (git, a compiler) beats rewriting it; the output must be read as text, and "
     "an argument list is safer than one command string a shell has to split.",
     [["call:popen call:subprocess.run call:check_output call:check_call call:execvp call:execv call:exec.command"]])
idea("folder_walk", "Walking a folder tree",
     "Every file below a folder is visited, going into each sub-folder in turn.",
     "Skipping the folders that do not matter (`.git`, `node_modules`) early is what keeps it fast on real projects.",
     [["call:os.walk call:rglob call:readdir call:opendir call:scandir call:iterdir call:filepath.walk call:walkdir call:readdirsync"]])
idea("cli_options", "Reading command-line options",
     "The words typed after the program's name are read into named settings, with defaults and a help text.",
     "One program serves many uses without editing its code; `--help` comes for free from the same description.",
     [["call:argumentparser call:add_argument call:getopt call:getopt_long call:parse_args"]])
idea("password_hash", "Storing passwords safely",
     "Passwords are never stored; a slow, salted hash of each is, and logging in compares hashes.",
     "If the database leaks, the passwords are still not readable, and the slowness makes guessing them one by one very "
     "expensive.",
     [["call:hashpw call:checkpw call:pbkdf2_hmac call:scrypt call:generate_password_hash call:check_password_hash call:bcrypt.hash call:bcrypt.compare"]])
idea("jwt", "Sign-in tokens",
     "After logging in, the user gets a signed token that says who they are; every later request carries it.",
     "The server can check the signature without looking anything up, so no session table is needed; the price is that a "
     "token cannot easily be taken back before it expires.",
     [["import:jsonwebtoken import:jwt call:jwt.sign call:jwt.verify call:jwt.encode call:jwt.decode"]])
idea("websocket", "A live two-way connection",
     "One connection stays open, and either side can send a message at any time.",
     "The server can push news the moment it happens instead of the page asking again and again.",
     [["call:websocket import:ws import:socket.io import:websockets import:socket.io-client"]])
idea("cors", "Letting other sites call the API",
     "The server tells browsers, in its answers' headers, which other sites may call it.",
     "Browsers block such calls by default so a random page cannot use your logged-in session; the server opens the door "
     "on purpose for the sites it trusts.",
     [["call:cors call:corsmiddleware str:access-control-allow-origin"]])
idea("git_clone", "Fetching a repository with git",
     "The program runs `git clone` (often shallow, with only the newest files) into a folder of its own.",
     "git already knows how to fetch, resume and check a repository; asking for only the latest snapshot keeps it quick.",
     [["str:clone"], ["call:run call:popen call:check_call call:check_output call:subprocess.run"]])

# ---------------------------------------------------------------- version control (git and the like)

# common ways of programming: taught where they show up, but in a big program no reason to give a part its own chapter
GENERAL = ("depth_first", "breadth_first", "binary_search", "priority_queue", "topological_sort", "checksum", "compression",
           "varint", "cursor", "serialize", "doc_ids", "config_object", "dispatch", "dfa_regex", "event_driven", "fetch_api",
           "local_storage", "debounce", "background_work", "locks", "signals", "subprocess", "folder_walk", "cli_options",
           "cors", "lru_cache", "memory_mapped", "client_routing", "web_worker")

idea("content_addressed", "Content-addressed storage",
     "Each object is stored under the hash of its own contents: the name is a fingerprint of the data.",
     "Identical content is stored once, a stored object cannot change without its name no longer matching, and two copies "
     "can be compared by name alone. Git's whole history is built on this.",
     [["call:sha1* call:*sha1* call:sha256* call:*sha256* call:hexdigest call:*digest*"], ["call:open call:fopen call:write call:rename call:write_bytes"],
      ["fn:*write* fn:*store* fn:*put* fn:*save*"]])
idea("compression", "Compression",
     "Data is squeezed with a compressor (zlib, LZF, zstd) before it is written, and expanded when it is read.",
     "Repetitive data, like text, shrinks a lot, so it trades a little processor time for much less disk and network.",
     [["call:deflate call:deflateinit call:inflate call:inflateinit call:zlib.compress call:zlib.decompress call:compress call:decompress "
       "call:lzf_compress call:lzf_decompress call:zstd_compress call:zstd_decompress call:gzip.open"]])
idea("commit_object", "A commit: a snapshot and its parents",
     "A commit is a small text object: the hash of a tree (the snapshot of every file), the hashes of the commits it "
     "follows, who made it and when, and the message. It is stored like any other object, under its own hash.",
     "Each commit names its parents by hash, so changing anything old would change every hash after it; that is what makes "
     "the history tamper-evident and cheap to compare.",
     [["str:tree %s*", "str:tree *"], ["str:parent %s*", "str:parent *"]], after=("content_addressed",), wide=True)
idea("tree_object", "A tree: one folder, named by its contents",
     "A tree object lists a folder's entries, each a mode, a name and the hash of the file or sub-folder, and is stored "
     "under its own hash.",
     "A whole folder is then named by one hash, and two snapshots share every folder that did not change.",
     [["str:%o %s*", "str:%06o*"]], after=("content_addressed",))
idea("index_file", "The index: what the next commit will hold",
     "One sorted file lists every tracked file with its size, times and the hash of its contents.",
     "Comparing this list with the files on disk is fast (sizes and times first, contents only when they differ), and the "
     "next commit is built from it, which is why it is also called the staging area.",
     [["str:*.git/index str:*dircache/index name:active_cache"]], wide=True)


# ---------------------------------------------------------------- reading the code as tokens

def _leaf(e) -> str:
    return e.name if isinstance(e, ir.Attr) else (ir.dotted(e) or "").replace("::", ".").split(".")[-1]


def _lists(f):
    """Every list of statements inside a function, its own body first."""
    yield f.body
    for n in ir.walk(f.body, into_functions=False):
        for name in ("body", "orelse"):
            v = getattr(n, name, None)
            if isinstance(v, list) and v and not isinstance(n, (ir.Function, ir.Class)):
                yield v


def fn_tokens(fn, selfs=("self", "this")) -> set:
    """The tokens of one function: what it calls, reads, writes and compares, and a few shapes (recursion, a midpoint)."""
    out = set()
    add = out.add
    if fn.name:
        add("fn:" + fn.name.lower())
    selfs = set(selfs) | {p.name for p in fn.params if p.kind == "self"}
    for p in fn.params:
        add("param:" + p.name.lower())
    for d in fn.decorators:
        name = ir.dotted(d.fn if isinstance(d, ir.Call) else d)
        if name:
            add("deco:" + name.split(".")[-1].lower())
    isinst = 0
    inners = []
    called_leafs = set()
    for n in ir.walk(fn.body):
        t = type(n)
        if t is ir.Call:
            name = (ir.dotted(n.fn) or "").replace("::", ".").lower()
            leaf = _leaf(n.fn).lower()
            if leaf:
                add("call:" + leaf)
                called_leafs.add(leaf)
            if name and name != leaf:
                add("call:" + name)
            for k, _ in n.kwargs:
                if k:
                    add("kw:" + k.lower())
            if leaf == "getattr" and len(n.args) >= 2 and isinstance(n.args[1], (ir.Binary, ir.Template)):
                add("dispatch")
            elif leaf == "isinstance":
                isinst += 1
            elif leaf == "pop" and n.args and isinstance(n.args[0], ir.Const) and n.args[0].value in (0, "0"):
                add("pop0")
        elif t is ir.Attr:
            add("attr:" + n.name.lower())
        elif t is ir.Name:
            add("name:" + n.id.lower())
        elif t is ir.Const:
            v = n.value
            if n.type in ("str", "char") and isinstance(v, str) and len(SIGNS.findall(v[:200])) < 2:   # not a list of signs
                add(("char:" if n.type == "char" else "str:") + v[:40].lower())
            elif n.type in ("int", "float"):
                add("num:" + str(v).lower())
        elif t is ir.Binary:
            add("op:" + n.op)
            r = n.right                                                   # (lo + hi) / 2, or lo + (hi - lo) / 2: the middle of a range
            if isinstance(r, ir.Const) and (n.op == ">>" and r.value in (1, "1") or n.op in ("/", "//") and r.value in (2, "2")) \
                    and isinstance(n.left, ir.Binary) and n.left.op == "+" and not isinstance(n.left.right, ir.Const):
                add("midpoint")
            elif n.op == "+" and isinstance(r, ir.Binary) and r.op in ("/", "//", ">>") and isinstance(r.left, ir.Binary) and r.left.op == "-" \
                    and isinstance(r.right, ir.Const) and r.right.value in (1, 2, "1", "2"):
                add("midpoint")
        elif t is ir.Assign or t is ir.AssignExpr:
            targets = n.targets if t is ir.Assign else [n.target]
            op = {"++": "+=", "--": "-="}.get(n.op, n.op)
            for tg in targets:
                nm = tg.id if isinstance(tg, ir.Name) else tg.name if isinstance(tg, ir.Attr) else None
                if not nm:
                    continue
                nm = nm.lower()
                add("set:" + nm)
                if isinstance(tg, ir.Attr) and isinstance(tg.obj, ir.Name) and tg.obj.id in selfs:
                    add("field:" + nm)
                if op != "=":
                    add("aug:" + nm)
                    add(f"aug{op}:" + nm)
                v = n.value
                if isinstance(tg, ir.Attr) and nm == "weight" and isinstance(v, ir.Attr) and v.name == "weight":
                    add("tie:weight")
                if isinstance(tg, ir.Name):                               # x = x + f(x): the input is added back to what f made of it
                    call = (next((s for s in (v.left, v.right) if isinstance(s, ir.Call)), None)
                            if op == "=" and isinstance(v, ir.Binary) and v.op == "+" and any(isinstance(s, ir.Name) and s.id == tg.id for s in (v.left, v.right))
                            else v if op == "+=" and isinstance(v, ir.Call) else None)
                    if call is not None and _leaf(call.fn) not in COUNTS and any(_feeds(a, tg.id) for a in call.args):
                        add("residual")
        elif t is ir.Loop:
            add("loop")
            if n.kind in ("while", "dowhile"):
                add("while")
            for s in n.body:                                              # x = layer(x), one layer after another
                if isinstance(s, ir.Assign) and s.op == "=" and len(s.targets) == 1 and isinstance(s.targets[0], ir.Name) \
                        and isinstance(s.value, ir.Call) and any(isinstance(a, ir.Name) and a.id == s.targets[0].id for a in s.value.args):
                    add("pipe")
        elif t is ir.Index:
            if isinstance(n.index, ir.Binary) and n.index.op == "+" and isinstance(n.index.left, ir.Const) and isinstance(n.obj, ir.Name) and n.obj.id in selfs:
                add("dispatch")                                           # this["s_" + kind]
        elif t is ir.Function:
            add("closure")
            inners.append(n)
            if n.name:
                add("def:" + n.name.lower())
        elif t is ir.DictLit:
            pairs = [(k, v) for k, v in n.items if k is not None]
            if len(pairs) >= 4 and all(isinstance(k, ir.Const) and isinstance(v, (ir.Name, ir.Attr)) for k, v in pairs):
                add("table-dispatch")                                     # {"get": get, "set": set, ...}
        elif t is ir.Try:
            add("try")
        elif t is ir.With:
            add("with")
        elif t is ir.Yield:
            add("yield")
        elif t is ir.Await:
            add("await")
        elif t is ir.Switch or t is ir.Match:
            add("switch")
    if isinst >= 4:
        add("many:isinstance")
    for f in (fn, *inners):
        if f.name and f.name.lower() in called_leafs:
            _recursion(f, selfs, add)
    return out


def _recursion(f, selfs, add):
    name = f.name

    def me(c):
        return isinstance(c, ir.Call) and (isinstance(c.fn, ir.Name) and c.fn.id == name
                                           or isinstance(c.fn, ir.Attr) and c.fn.name == name and isinstance(c.fn.obj, ir.Name) and c.fn.obj.id in selfs)
    if not any(me(c) for c in ir.walk(f.body, into_functions=False)):
        return
    add("recurse")
    for lst in _lists(f):                     # post-order: a loop over the children, then the node itself is added
        for i, s in enumerate(lst):
            if isinstance(s, ir.Loop) and any(me(c) for c in ir.walk(s.body, into_functions=False)):
                if any(isinstance(c, ir.Call) and _leaf(c.fn) in ("append", "push", "push_back", "add", "appendleft")
                       for later in lst[i + 1:] for c in ir.walk(later, into_functions=False)):
                    add("postorder")
                    return


# a string naming two or more signs ("fn:*evict* attr:maxmemory") lists signs, as this file does; it does not use them
SIGNS = re.compile(r"(?:^|[\s\[\"'])(?:fn|param|deco|call|kw|attr|name|str|char|num|op|cname|field|base|method|dunder|ext|lang):[*\w/.]")

# calls that only measure or gather a value: `pool += list(choice(rest, len(pool)))` is not a layer fed its own input
COUNTS = {"len", "sum", "min", "max", "int", "float", "abs", "round", "range", "enumerate", "zip", "list", "tuple", "set", "dict",
          "sorted", "str", "repr", "format", "print", "isinstance", "hash", "id", "bool"}


def _feeds(e, name) -> bool:
    """Whether the variable `name` goes into `e` as a value, not only through `len(name)` and the like."""
    if isinstance(e, ir.Name):
        return e.id == name
    if isinstance(e, ir.Call) and _leaf(e.fn) in COUNTS:
        return False
    return any(_feeds(k, name) for k in ir.children(e))

class Spotter:
    """Finds the ideas in a repository's parts. One per walk: it remembers the tokens of every symbol it has read."""

    def __init__(self, project):
        self.p, self.lk = project, project.linker
        self._tok, self._text, self._hits = {}, {}, {}

    # ------------------------------------------------------------ tokens
    def tokens(self, sid) -> frozenset:
        got = self._tok.get(sid)
        if got is not None:
            return got
        out = set()
        s = self.lk.symbols.get(sid)
        try:
            if s is not None and s.kind == "module":
                d = self.p.detail(s.path)
                out = self._module(d)
            elif s is not None:
                d, node = self.p.function(sid)
                if isinstance(node, ir.Function):
                    out = fn_tokens(node)
                    if s.cls:
                        out.add("method:" + s.name.lower())
                        if s.name.startswith("__") and s.name.endswith("__"):
                            out.add("dunder:" + s.name.lower())
                elif isinstance(node, ir.Class) or s.kind in ("class", "struct"):
                    out = self._class(sid, s, node)
                out.add("lang:" + (d.file.lang if d is not None else ""))
            for x in self.lk.external.get(sid, ()):
                out.add("ext:" + str(x).replace("::", ".").lower())
        except Exception:                                                 # a part that cannot be read has no ideas
            pass
        got = self._tok[sid] = frozenset(out)
        return got

    def _class(self, sid, s, node) -> set:
        out = {"cname:" + s.name.lower()}
        info = self.lk.classes.get(sid)
        for f in getattr(info, "fields", ()) or ():
            out.add("field:" + str(f).lower())
        for a in self.lk.ancestors(sid):
            out.add("base:" + str(a).replace("::", ".").split(".")[-1].lower())
        if isinstance(node, ir.Class):
            out.add("kind:" + node.kind)
            for d in node.decorators:
                name = ir.dotted(d.fn if isinstance(d, ir.Call) else d)
                if name:
                    out.add("deco:" + name.split(".")[-1].lower())
        for d in getattr(s, "decorators", ()) or ():
            out.add("deco:" + str(d).split("(")[0].split(".")[-1].lower())
        return out

    def _module(self, d) -> set:
        top = [s for s in d.file.body if not isinstance(s, (ir.Function, ir.Class))]
        out = fn_tokens(ir.Function(ir.NOSPAN, "", [], top))
        for n in ir.walk(d.file.body, into_functions=False):
            if isinstance(n, ir.Import):
                out.add("import:" + n.module.lstrip(".").lower())
            elif isinstance(n, ir.Class) and any("dataclass" in (ir.dotted(x.fn if isinstance(x, ir.Call) else x) or "") for x in n.decorators):
                out.add("dataclass:" + n.name.lower())
        stem = d.path.rsplit("/", 1)[-1].split(".")[0].lower()
        out |= {"file:" + stem, "lang:" + d.file.lang}
        return out

    def text(self, sid, toks=None) -> str:
        got = self._text.get(sid)
        if got is None:
            got = self._text[sid] = "\n".join(sorted(toks if toks is not None else self.tokens(sid)))
        return got

    # ------------------------------------------------------------ matching
    @staticmethod
    def _group(g, toks, text) -> set:
        need, exact, pats = g
        got = exact & toks
        if len(got) >= need:
            return got
        for p in pats:
            got |= set(p.findall(text))
            if len(got) >= need:
                break
        return got

    def holds(self, key, toks, text) -> bool:
        i = IDEAS[key]
        if i["no"] is not None and self._group(i["no"], toks, text):
            return False
        return any(all(len(self._group(g, toks, text)) >= g[0] for g in way) for way in i["ways"])

    def touches(self, key, toks, text) -> int:
        """How many of the idea's groups of signs this part shows: which parts of a class or file carry the idea, and how much."""
        return max((sum(1 for g in way if self._group((1, g[1], g[2]), toks, text)) for way in IDEAS[key]["ways"]), default=0)

    def unit(self, sids, lang="") -> list:
        """The ideas in one class or file: [{id, sids, line}], in the order to learn them (what an idea needs comes first)."""
        key = tuple(sids)
        if key in self._hits:
            return self._hits[key]
        own = {s: self.tokens(s) for s in sids}
        lang = lang or next((t[5:] for ts in own.values() for t in ts if t.startswith("lang:")), "")
        found = {}
        every = frozenset().union(*own.values()) if len(sids) > 1 else frozenset()
        etext = "\n".join(sorted(every))
        for k, i in IDEAS.items():
            if i["scope"] != "unit" or i["langs"] and lang not in i["langs"]:
                continue
            hit = [s for s in sids if own[s] and self.holds(k, own[s], self.text(s))]
            if not hit and i["wide"] and len(sids) > 1:
                if self.holds(k, every, etext):
                    much = {s: self.touches(k, own[s], self.text(s)) for s in sids if own[s]}
                    top = sorted((s for s in much if much[s]), key=lambda s: -much[s])[:4]
                    hit = [s for s in sids if s in top] or list(sids[:1])
            if hit:
                found[k] = hit
        for k in list(found):
            for h in IDEAS[k]["hides"]:
                found.pop(h, None)
        line = lambda s: (getattr(self.lk.symbols.get(s), "span", None) or (0,))[0]
        out = [{"id": k, "sids": v, "line": min(line(s) for s in v)} for k, v in found.items()]
        out = self._ordered(out)
        self._hits[key] = out
        return out

    def repo(self) -> list:
        """Ideas about the shape of the whole repository (parse, plan, execute), read from its folders and file names."""
        toks = set()
        for path, _ in self.p.files:
            parts = path.lower().split("/")
            toks |= {"dir:" + x for x in parts[:-1]} | {"file:" + parts[-1].split(".")[0]}
        text = "\n".join(sorted(toks))
        return [{"id": k, "sids": [], "line": 0} for k, i in IDEAS.items() if i["scope"] == "repo" and self.holds(k, toks, text)]

    @staticmethod
    def _ordered(found) -> list:
        """What an idea builds on comes before it; otherwise, the order of the code."""
        by = {f["id"]: f for f in found}
        out, done = [], set()
        left = sorted(found, key=lambda f: f["line"])
        while left:
            ready = [f for f in left if all(a in done or a not in by for a in IDEAS[f["id"]]["after"])] or left[:1]
            f = ready[0]
            out.append(f)
            done.add(f["id"])
            left.remove(f)
        return out


def card(key) -> dict:
    i = IDEAS[key]
    return {"id": key, "title": i["title"], "what": i["what"], "why": i["why"], "minor": i["minor"]}


for _k in GENERAL:
    IDEAS[_k]["general"] = True
