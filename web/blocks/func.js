// One function (or class), explained from several sides: its steps, its data, who it works with, and how Python would say it.
import { h, fill, icon, tile, button, choices, into, known, bus, prose, plural, base, clip, KIND, notice, points, still, pref } from "../lib.js";
import { Graph, tip } from "./graph.js";

const HOW = { call: "calls", new: "creates", render: "draws", ref: "mentions", http: "by web request", base: "builds on", shape: "has this shape" };
const HEAD = { decision: ["A choice", "config"], loop: ["Goes around", "again"], return: ["The answer", "check"], raise: ["Gives up with an error", "warn"], try: ["Careful", "warn"] };
const GROUP_ICON = { net: "outside", db: "shapes", files: "file", env: "config", procs: "script", services: "outside", storage: "page", handed: "hand", logs: "book", lib: "folder" };
const STUB_OPEN = "\u27e8", STUB_CLOSE = "\u27e9";

/** A value as Walk it shows it. A stand-in is written \u27e8like this\u27e9 and drawn as a chip; one can hold others. */
function val(text) {
  const root = h("code.wk-v"), stack = [root];
  let buf = "";
  const flush = () => { if (buf) { stack[stack.length - 1].append(buf); buf = ""; } };
  for (const ch of String(text ?? "")) {
    if (ch === STUB_OPEN) { flush(); const s = h("span.stub"); stack[stack.length - 1].append(s); stack.push(s); }
    else if (ch === STUB_CLOSE && stack.length > 1) { flush(); stack.pop(); }
    else buf += ch;
  }
  flush();
  return root;
}

export class FunctionView {
  constructor(cx) {
    this.cx = cx;
    this.who = h("div.who");
    this.bar = h("div.bar");
    this.main = h("div.wrap");
    this.foot = h("div.foot", { hidden: true });
    this.el = h("div.view");
    this.graph = new Graph({ dir: "TB", gap: [24, 26] });
    this.words = pref.get("steps", "words");
    bus.on("at", p => this.nearPython(p));
  }

  show(now) {
    if (!now.s) { fill(this.el, this.ask()); this.sid = null; return; }
    const want = now.tab || "";
    if (now.s === this.sid) {
      if (want !== this.want) { this.want = want; this.tab(want); } else this.graph.shown();
      return;
    }
    this.sid = now.s; this.want = want;
    into(this.el, async mine => {
      const s = await this.cx.p.get("symbol", { sid: now.s });
      if (!mine()) return;
      this.s = s;
      fill(this.el, this.who, this.bar, this.main, this.foot);
      this.head();
      if (!this.cx.now.f) this.cx.show(s.path, s.span, true);
      const kinds = this.tabs();
      this.seg = choices(kinds, kinds.some(k => k[0] === want) ? want : kinds[0][0], k => this.cx.go({ tab: k }, true), "Ways to look at it");
      fill(this.bar, this.seg, h("span.gap"), this.side = h("span", { style: { display: "flex", gap: "8px" } }));
      this.tab(want);
    }, "Reading the function…");
  }

  ask() {
    const reading = this.cx.info.reading.filter(r => r.names.length).slice(0, 12);
    return h("div.scroll", notice("Pick a function", "Click the small mark beside a function in the code, choose one from Ctrl+K, or start with one of these. They are the files the rest of the repository leans on most."),
      h("div.notice", { style: { "margin-top": "0" } }, h("ul.rows", reading.map(r => h("li", h("button.row", { type: "button", onclick: () => this.cx.show(r.path, null) }, tile(r.role), h("b", base(r.path)), h("span.where", r.names.slice(0, 3).join(", "))))))));
  }

  tabs() {
    const s = this.s, has = !!(s.fields?.length || s.members?.length || s.bases?.length || s.children?.length);
    if (s.kind === "class" || s.members?.length && !s.params) return [has && ["parts", "Parts"], ["calls", "Links"], ["python", "In Python"], s.concepts.length && ["ideas", "Ideas in it"]].filter(Boolean);
    if (["interface", "type", "enum", "struct", "trait"].includes(s.kind)) return [has && ["parts", "Parts"], ["calls", "Links", "Who uses it and what it uses"]].filter(Boolean);
    if (s.kind === "variable" || s.kind === "constant") return [["calls", "Links", "Who uses it and what it uses"]];
    return [["gist", "In short", "What it does, what it needs, what it changes and what it gives back"], ["steps", "Steps", "A flowchart of every step, which you can walk through"], ["walkit", "Walk it", "Follow it with example inputs: what it would call, the data it reads, which way each choice goes. Nothing from the repository runs."], ["data", "Data", "Which step's values feed which other step"], ["calls", "Links", "Who calls it and what it calls, drawn as a graph"], ["python", "In Python", "The same steps written the way Python would"], s.concepts.length && ["ideas", "Ideas in it", "The programming ideas it uses, each explained"]].filter(Boolean);
  }

  head() {
    const s = this.s, cx = this.cx, up = s.owner;
    const got = button(known.has(s.hash) ? "Understood" : "I understand this", () => { const on = known.toggle(s.hash); got.setAttribute("aria-pressed", String(on)); got.querySelector("span").textContent = on ? "Understood" : "I understand this"; }, { cls: "btn", icon: "check", on: known.has(s.hash), title: "Keeps track of your progress. If this code changes later, the mark goes away." });
    fill(this.who,
      h("header", tile(s.role, s.kind), h("h2", s.name, h("span", s.signature || "")),
        s.screen && button("See it on screen", () => cx.go({ v: "screens", pg: s.sid }), { cls: "btn", icon: "screen" }),
        s.model && button("See the network", () => cx.go({ v: "models", m: s.sid }), { cls: "btn", icon: "model" }), got),
      h("p.soft.small", KIND[s.kind] || s.kind, up && [" of ", h("button.link", { type: "button", onclick: () => cx.fn(up.sid, up.path, up.span) }, up.name)], " in ", h("button.link", { type: "button", title: s.path, onclick: () => cx.show(s.path, s.span) }, `${s.path.split("/").slice(-2).join("/")}, line ${s.span[0]}`), `, ${plural(s.lines, "line")}`, s.async && ", runs while other work goes on (async)", s.decorators?.length > 0 && [", marked ", s.decorators.map((d, i) => [i ? ", " : "", h("code", d)])]),
      h("p.say", prose(s.say)),
      s.doc && !s.say.includes(s.doc.split("\n")[0]) && h("p.doc", { tabindex: "0" }, s.doc),
      s.routes?.length > 0 && h("p.small", "Answers ", s.routes.map((r, i) => [i ? ", " : "", h("button.link.mono", { type: "button", onclick: () => cx.go({ v: "routes", r: r.id ?? null }) }, `${r.method} ${r.path}`)])));
  }

  tab(want) {
    const kinds = this.tabs(), t = kinds.some(k => k[0] === want) ? want : kinds[0][0];
    this.seg?.set(t);
    this.foot.hidden = true;
    this.walking = null; this.py = null;
    fill(this.side);
    this[t]();
  }

  // --------------------------------------------------------------------------- in short

  /** The function in a few lines: its main moves in order, then the facts around it. Every line shows its code when pointed at. */
  gist() {
    const s = this.s, cx = this.cx, path = s.path;
    into(this.main, async mine => {
      const [g, c] = await Promise.all([cx.p.get("gist", { sid: this.sid }), cx.p.get("context", { sid: this.sid }).catch(() => ({}))]);
      if (!mine()) return;
      if (!g.moves) return notice("Nothing to sum up here", "This one only describes something. The code on the right is all there is.");
      if (!g.moves.length) return notice("Its body is empty", s.owner
        ? `It does nothing when run. Often that is on purpose: a class built on ${s.owner.name} fills it in, or doing nothing is the point. Its name and what it takes are the outline.`
        : "It does nothing when run. Often that is on purpose: something else fills it in, or doing nothing is the point.");
      const at = (p, sp) => () => sp && cx.show(p, sp);
      // what the author wrote next to the code: shown as theirs, with the line it came from
      const note = (n, p = path) => points(h("button.note." + n.kind, { type: "button", onclick: at(p, [n.line, 0, n.line, 999]), title: `Comment on line ${n.line}` },
        h("b", n.say === "Note" ? "The author: " : n.say + ", says the author: "), h("span", n.text)), p, [n.line, 0, n.line, 999]);
      const line = (x, n) => [points(h("button.mv", { type: "button", onclick: at(path, x.span) }, n != null && h("span.n", String(n)), h("span", prose(x.text))), path, x.span),
        x.notes?.length > 0 && h("div.notes", x.notes.map(k => note(k)))];
      const list = (ms, top) => h(top ? "ol.moves" : "ul.sub", ms.map((m, i) => h("li", line(m, top ? i + 1 : null), m.sub && list(m.sub, false))));
      const row = (name, why, act, sp, p = path) => h("li", points(h("button.row", { type: "button", onclick: act }, icon("next", 11), h("b", name), h("span.where"), why && h("span.why", prose(why))), p, sp));
      const fact = (title, items, draw, empty) => h("div", h("h3", title, " ", h("span", items.length || "")), items.length ? h("ul.rows", items.map(draw)) : empty && h("p.soft.small", empty));
      const plain = x => row("", x.text, at(path, x.span), x.span);
      const go = x => x.sid ? () => this.into(x.sid) : at(x.path, x.span);

      // why it is needed: how the program gets here, and what every caller does with it
      const why = c.why && h("section.why-needed", h("h3", "Why it is needed"), h("p", prose(c.why)),
        c.road?.length > 1 && h("div.road", h("span.soft.small", "How the program gets here: "), c.road.map((r, i) => [i ? h("span.arrow", "→") : null,
          points(h("button.chip" + (i === c.road.length - 1 ? ".here" : ""), { type: "button", onclick: go(r), title: r.say || r.path }, r.name), r.path, r.span)])),
        c.used?.length > 0 && [h("p.soft.small", c.used.length === 1 ? "The place that uses it:" : `The ${c.used.length} places that use it, and what each does with it:`),
          h("ul.used", c.used.map(u => h("li", points(h("button.use", { type: "button", onclick: at(u.path, u.span) }, h("b", prose(u.where)), h("span", prose(u.text))), u.path, u.span),
            u.notes?.length > 0 && h("div.notes", u.notes.map(k => note(k, u.path))))))],
        c.kept?.runs?.length > 0 && h("div.road", h("span.soft.small", "Run later by: "), c.kept.runs.map(r => h("button.chip", { type: "button", onclick: go(r) }, r.name))),
        c.starts?.length > 0 && c.road?.length > 1 && h("p.soft.small", "It is reached from ", c.starts.map((x, i) => [i ? ", " : "", h("b", x.name), ` (${x.why})`]), "."),
        c.tests?.length > 0 && h("p.soft.small", "Tests that check it: ", c.tests.map((x, i) => [i ? ", " : "", h("code", x)]), "."));

      // every input: where callers get it from, and what this function does with it
      const inputs = c.inputs?.length > 0 && h("section", h("h3", "Its inputs"), h("ul.inputs", c.inputs.map(i => h("li",
        h("div.in-head", h("code", i.name), i.type && h("span.soft", " : " + i.type), i.default && h("span.soft", ` (if not given: ${i.default})`)),
        i.used.length > 0 && h("p", h("span.soft", "Here: "), i.used.map((u, k) => [k ? "; " : "", u.span ? points(h("a.inl", { href: "#", onclick: e => { e.preventDefault(); cx.show(path, u.span); } }, prose(u.text)), path, u.span) : prose(u.text)])),
        i.from.length > 0 && h("div.from", h("span.soft", "Callers pass: "), h("ul", i.from.map(f => h("li", points(h("button.use", { type: "button", onclick: at(f.path, f.span) }, h("b", f.caller), h("code", f.text), f.origin && h("span", prose("— " + f.origin))), f.path, f.span)))))))));

      // data it shares with other functions: the quiet connections
      const shared = c.shared?.length > 0 && h("section", h("h3", "Data it shares with other functions"),
        h("p.soft.small", "Functions are tied together by what they call, and just as much by the data they keep in common."),
        h("ul.shared", c.shared.map(x => h("li", h("p", prose(`It ${x.here}: ${x.what}.`)),
          x.writers.length > 0 && h("div.road", h("span.soft.small", "Also set by: "), x.writers.map(w => h("button.chip", { type: "button", onclick: go(w), title: w.say || "" }, w.name))),
          x.readers.length > 0 && h("div.road", h("span.soft.small", "Read by: "), x.readers.map(w => h("button.chip", { type: "button", onclick: go(w), title: w.say || "" }, w.name)))))));

      fill(this.main, h("div.scroll.gist",
        why,
        h("section", h("h3", "What it does, in order"), list(g.moves, true),
          g.notes?.length > 0 && h("div.more-notes", h("p.soft.small", "More comments the author left in this function:"), h("div.notes", g.notes.map(k => note(k)))),
          h("p.soft.small", "Click a step to see its code on the right. The ", h("b", "Steps"), " tab draws all of them as a flowchart you can walk through.")),
        inputs, shared,
        h("div.lists",
          g.reads.length > 0 && fact("It looks at", g.reads, r => h("li", h("span.row", icon("eye", 11), h("b", "this." + r), h("span.where")))),
          fact("It changes", g.changes, plain, "Nothing outside itself. It only works things out."),
          fact("It gives back", g.gives, plain, s.kind === "component" ? "" : "Nothing. It is used for what it does, not for an answer."),
          g.fails.length > 0 && fact("It can stop with an error", g.fails, plain),
          g.outside.length > 0 && fact("Outside the program, it", g.outside, o => h("li", h("span.row", icon("outside", 11), h("b", o.text), h("span.where", clip(o.with.join(", "), 40))))),
          fact("It relies on", g.uses, u => row(u.name, u.say || (u.makes ? "" : "One of this repository's functions."), () => this.into(u.sid), u.span, u.path), "None of this repository's other functions: only the language and its libraries."))));
    }, "Reading it, and where it is used…");
  }

  // --------------------------------------------------------------------------- steps

  steps() {
    fill(this.side, button("Walk through it", () => this.walk(0), { cls: "btn", icon: "play", title: "One step at a time, choosing the way at every fork" }),
      choices([["words", "Words", "What each step does, in plain English"], ["code", "Code", "The code of each step"]], this.words, k => { this.words = k; pref.set("steps", k); this.steps(); }, "Show steps as"));
    into(this.main, async mine => {
      const c = await this.cx.p.get("chart", { sid: this.sid });
      if (!mine()) return;
      if (c.nodes.length < 2) return notice("Nothing happens step by step here", "This one only describes something. The code on the right is all there is.");
      this.chart = c;
      fill(this.main, this.graph.el);
      this.graph.opt = { ...this.graph.opt, dir: "TB", fit: "width", gap: [20, 26], floor: .72, path: this.s.path };
      const order = new Map(c.nodes.map((n, i) => [n.id, i]));
      this.graph.draw({
        nodes: c.nodes.map(n => ({ id: n.id, el: this.step(n), path: this.s.path, span: n.kind === "start" ? null : n.span, spans: n.lines.length ? n.lines.map(l => l.span) : null })),
        edges: c.edges.map(e => ({ from: e.from, to: e.to, label: e.label, back: order.get(e.to) <= order.get(e.from), weight: e.label === "yes" || e.label === "each" ? 3 : 1 })),
      });
    }, "Working out the steps…");
  }

  step(n) {
    const path = this.s.path, show = sp => this.cx.show(path, sp);
    if (n.kind === "start" || n.kind === "end") return h("button.steps-box.start", { type: "button", onclick: () => show(n.span) }, n.title || "done");
    const [word, ic] = HEAD[n.kind] || [];
    return h("div.steps-box." + n.kind, word && h("div.kindline", icon(ic, 11), word), n.lines.map(l => {
      const b = points(h("button.sline", { type: "button", onclick: () => { show(l.span); this.graph.here(n.id, false); if (this.walking != null) this.walk(n.id, false); } }, this.words === "words" ? prose(l.text) : h("span.mono", l.code)), path, l.span);
      tip(b, () => this.words === "words" ? h("code", l.code) : null);
      return [b, l.calls?.length > 0 && h("div.callrow", l.calls.map(c => h("button", { type: "button", title: `See inside ${c.name}`, onclick: () => this.into(c.sid) }, icon("function", 10), c.name)))];
    }));
  }

  async into(sid) { const s = await this.cx.p.get("symbol", { sid }); this.cx.fn(sid, s.path, s.span); }

  /** Step through the chart by hand. Nothing runs: at a fork the reader says which way it goes. */
  walk(id, move = true) {
    const c = this.chart;
    if (!c) return;
    if (id === 0 || this.walking == null) this.trail = [];
    if (move && this.walking != null && id !== 0) this.trail.push(this.walking);
    this.walking = id;
    const n = c.nodes.find(x => x.id === id), outs = c.edges.filter(e => e.from === id), shown = n.lines[0];
    this.graph.here(id);
    this.cx.show(this.s.path, n.span);
    const label = e => outs.length === 1 && !e.label ? "Next step" : e.label ? e.label[0].toUpperCase() + e.label.slice(1) : "Carry on";
    const words = n.kind === "start" ? [`${this.s.name} is called`, this.s.params?.length ? [" with ", this.s.params.map((p, i) => [i ? ", " : "", h("code", p.name)]), "."] : "."] : shown ? n.lines.map((l, i) => [i ? ". " : "", prose(l.text)]) : "The end: whoever called it carries on.";
    this.foot.hidden = false;
    const ways = outs.map((e, i) => button(label(e), () => this.walk(e.to), { cls: i ? "btn" : "main", icon: "next" }));
    fill(this.foot, h("div.walkbar", button("", () => { const b = this.trail.pop(); this.walking = null; const t = this.trail; this.walk(b, false); this.trail = t; }, { icon: "back", title: "One step back", cls: "btn", off: !this.trail.length }), h("p", words), ways, !outs.length && button("From the start", () => this.walk(0), { cls: "main", icon: "again" }), button("", () => { this.walking = null; this.foot.hidden = true; this.graph.here(null); }, { icon: "close", title: "Stop walking", cls: "quiet" })));
    ways[0]?.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------------- walk it

  /** Follow it with example inputs. CodeLens's own interpreter reads the code line by line; whatever would come from
   *  outside (an input left empty, a request, a database, a file, a setting) is a stand-in named after where it came from.
   *  Nothing from the repository runs, so nothing can be sent or written. */
  walkit() {
    const st = this.wk?.sid === this.sid ? this.wk : (this.wk = { sid: this.sid, inputs: Object.create(null), flips: Object.create(null) });
    into(this.main, async mine => {
      const r = await this.cx.p.post("walk", { sid: this.sid, inputs: st.inputs, flips: st.flips });
      if (!mine()) return;
      return this.walked(r, st);
    }, "Walking it with stand-ins\u2026");
  }

  walked(r, st) {
    const cx = this.cx, again = () => this.walkit();
    if (r.error) return notice("This one cannot be walked", r.error);
    const spot = line => line ? [line, 0, line, 999] : null;
    const go = (p, line) => () => line && cx.show(p, spot(line));
    const odd = p => p.kind === "star" || p.kind === "starstar";
    const flips = Object.keys(st.flips).length;

    // the example inputs: typed, or left as stand-ins
    const form = h("form.wk-in", { onsubmit: e => { e.preventDefault(); again(); } },
      h("h3", "Example inputs"),
      r.params.length ? h("div.wk-params", r.params.map(p => h("label.wk-param",
        h("span.wk-name", h("code", p.name), p.type && h("span.soft", " : " + clip(p.type, 48))),
        h("input", { type: "text", value: Object.hasOwn(st.inputs, p.name) ? st.inputs[p.name] : "", spellcheck: "false", autocomplete: "off", disabled: odd(p),
          placeholder: odd(p) ? "any number of them: left as stand-ins" : p.default ? `empty: ${clip(p.default, 40)}` : `empty: a stand-in called ${p.name}`,
          oninput: e => { st.inputs[p.name] = e.target.value; } }))))
        : h("p.soft.small", "It takes no inputs."),
      r.self && h("p.soft.small", "It belongs to an object, so CodeLens made one first the same way (its constructor, with stand-ins for what that needs): ", val(r.self)),
      h("div.acts", button("Walk it again", again, { cls: "main", icon: "play" }),
        flips > 0 && button(`Put back the ${plural(flips, "flipped choice")}`, () => { st.flips = Object.create(null); again(); }, { cls: "btn", icon: "again" })),
      r.params.length > 0 && h("p.soft.small", "Type an example the way the code would get it: a number, text in quotes, a list like [1, 2] or an object like {\"name\": \"Ada\"}. An empty one becomes a stand-in named after it, drawn ", val(STUB_OPEN + "like this" + STUB_CLOSE), ". What the code reads from a stand-in is listed under ", h("b", "The shape of its data"), "."));

    // how it ended
    const nothing = r.returns === (r.js ? "null" : "None");
    const end = r.stopped ? h("p.wk-end.stop", icon("warn", 13), r.stopped)
      : r.throws != null ? h("p.wk-end.bad", icon("warn", 13), "It stops with an error: ", val(r.throws))
      : h("p.wk-end", icon("check", 13), nothing ? "It gives nothing back." : ["It gives back ", val(r.returns)]);

    // what it would call
    const own = r.calls.filter(c => !c.setup), setup = r.calls.filter(c => c.setup);
    const by = list => r.groups.map(([k, t]) => [k, t, list.filter(c => c.group === k)]).filter(g => g[2].length);
    const text = c => c.read ? c.name : `${c.name}(${[...c.args, ...Object.entries(c.kw).map(([k, v]) => `${k}=${v}`)].join(", ")})`;
    const call = c => points(h("button.wk-call", { type: "button", onclick: go(c.path, c.line), title: `${c.path}, line ${c.line}` }, val(text(c)),
      h("span.wk-meta", c.n > 1 && `${c.n}\u00d7 `, c.via ? ["in ", h("b", c.via)] : `line ${c.line}`)), c.path, spot(c.line));
    const quiet = k => ["handed", "lib", "logs"].includes(k);
    const group = ([k, t, cs]) => k === "env"
      ? h("details.g-group", { open: true }, h("summary", icon("config", 13), h("b", "Settings it reads"), h("span", cs.length)),
        h("p", "Read from the environment: set where the program runs, not in the code."),
        h("div.wk-chips", cs.map(c => points(h("button.chip", { type: "button", onclick: go(c.path, c.line), title: c.via ? `read in ${c.via}` : `line ${c.line}` },
          c.read ? c.name.replace(/^(process\.env|import\.meta\.env|os\.environ)\./, "") : text(c)), c.path, spot(c.line)))))
      : h("details.g-group", { open: !quiet(k) || cs.length <= 5 }, h("summary", icon(GROUP_ICON[k] || "outside", 13), h("b", t), h("span", cs.length)),
        k === "handed" && h("p", "Methods used on an input or on something a call gave back. What they do depends on what is really passed in."),
        h("ul.wk-calls", cs.slice(0, 80).map(c => h("li", call(c)))), cs.length > 80 && h("p", `The first 80 of ${cs.length} are listed.`));
    const outside = own.filter(c => !quiet(c.group)).length;
    const calls = h("section", h("h3", "What it would call"),
      own.length ? h("div.g-groups", by(own).map(group)) : h("p.soft.small", "Nothing outside the repository: it only works things out."),
      setup.length > 0 && h("details.g-group.wk-setup", h("summary", icon("class", 13), h("b", "While making the object it belongs to"), h("span", setup.length)),
        h("p", "Calls its constructor made before this method ran."), h("ul.wk-calls", setup.slice(0, 60).map(c => h("li", call(c))))));

    // the shape of the data
    const whose = x => x.kind === "input" ? ["The input ", h("code", x.label)] : x.kind === "made" ? ["To make its object: ", h("code", x.label)] : ["What ", val(x.call || x.label), " gives back"];
    const shapes = h("section", h("h3", "The shape of its data"),
      r.shapes.length ? [h("p.soft.small", "Only the fields this walk reads, so the least the data must have, not all it may hold."),
        h("div.wk-shapes", r.shapes.map(x => h("div.wk-shape", h("p", whose(x)),
          h("ul.wk-fields", x.fields.map(f => h("li", h("code", f.at), f.is && h("span.wk-is", f.is), f.uses.length > 0 && h("span.soft", ` uses ${f.uses.join(", ")}`)))))))]
        : h("p.soft.small", "It reads no fields from its inputs or from what it gets back."));

    // line by line
    const flip = (key, v) => { st.flips[key] = !v; again(); };
    const took = x => x.kind === "loop" ? (x.took ? "goes round" : "skips it") : x.took ? "yes" : "no";
    const lines = h("section", h("h3", "Line by line"),
      r.steps.length ? h("ol.wk-lines", r.steps.map(x => h("li" + (x.guess ? ".guess" : ""),
        points(h("button.wk-ln", { type: "button", onclick: go(r.path, x.line) }, h("span.n", String(x.line)), h("code", x.text)), r.path, spot(x.line)),
        h("div.wk-what",
          "took" in x && h("span.wk-took." + (x.took ? "yes" : "no"), took(x)),
          x.guess && [h("span.soft.small", Object.hasOwn(st.flips, x.guess) ? "flipped" : "a guess"), button("Flip it", () => flip(x.guess, x.guessed), { cls: "quiet", title: "Take the other way and walk it again" })],
          (x.made || []).map(([k, v]) => h("span.wk-made", h("code", k), " = ", val(v))),
          x.returns != null && h("span.wk-made", "gives back ", val(x.returns)),
          x.throws != null && h("span.wk-made.bad", "stops with ", val(x.throws)),
          x.again > 0 && h("span.soft.small", `and ${plural(x.again, "more time")}, going round`)))))
        : h("p.soft.small", r.empty ? "Its body is empty: it does nothing when run." : "No line of it was reached."),
      r.more > 0 && h("p.soft.small", `${plural(r.more, "more line")} went by after these (a loop going round).`));

    // the guesses deeper down, and the repository's own functions it went into
    const deep = r.branches.filter(b => !b.here);
    const guesses = deep.length > 0 && h("details.g-group", h("summary", icon("config", 13), h("b", "Guesses inside the functions it calls"), h("span", deep.length)),
      h("p", "Choices that hung on a stand-in. Flip one to take the other way."),
      h("ul.wk-guesses", deep.map(b => h("li", points(h("button.link", { type: "button", onclick: go(b.path, b.line) }, val(b.label)), b.path, spot(b.line)),
        h("span.soft.small", ` ${base(b.path)}:${b.line} `), choices([["true", "Yes"], ["false", "No"]], String(b.value), v => { st.flips[b.key] = v === "true"; again(); }, b.label)))));
    const inside = r.inside.length > 0 && h("div.road", h("span.soft.small", "Into the repository's own functions: "),
      r.inside.map(x => points(h("button.chip", { type: "button", onclick: () => this.into(x.sid), title: `${x.path}, line ${x.line}` }, x.qual, x.n > 1 && h("span.soft", ` ${x.n}\u00d7`)), x.path, spot(x.line))));

    const sum = `It went through ${plural(r.steps.length + r.more, "line")}${outside ? ` and would reach outside the program ${plural(outside, "time")}` : ", without reaching outside the program"}.`;
    return h("div.scroll.gist.wk",
      h("section", h("p.wk-sum", sum), end, inside),
      h("section", form), calls, shapes, lines,
      (guesses) && h("section", guesses),
      h("section", h("p.soft.small", "Nothing from the repository ran. CodeLens's own interpreter read the code line by line, with stand-ins for what comes from outside, so a call is listed, never made. A choice that hangs on a stand-in is a guess, so this is one way through, not the only one.")));
  }

  // ---------------------------------------------------------------------------- data

  data() {
    into(this.main, async mine => {
      const f = await this.cx.p.get("flow", { sid: this.sid });
      if (!mine()) return;
      if (f.nodes.length < 2 || !f.edges.length) return notice("No data moves between steps here", "Every step of this function stands on its own.");
      const many = f.nodes.length > 90;
      fill(this.main, this.graph.el);
      this.graph.opt = { ...this.graph.opt, dir: "best", fit: "width", gap: [18, 34], floor: .7, path: this.s.path };
      const text = n => { const i = n.writes.length === 1 && n.kind === "assign" ? n.text.indexOf(n.writes[0]) : -1; return i < 0 ? clip(n.text, 130) : [n.text.slice(0, i), h("span.wr", n.writes[0]), clip(n.text.slice(i + n.writes[0].length), 120)]; };
      const ns = many ? f.nodes.slice(0, 90) : f.nodes, ids = new Set(ns.map(n => n.id));
      this.graph.draw({
        nodes: ns.map(n => ({ id: n.id, path: this.s.path, span: n.span, el: points(h("button.data-box." + n.kind, { type: "button", title: n.kind === "param" ? "Comes in from the caller" : n.kind === "outer" ? "Lives outside this function" : null, onclick: () => { this.cx.show(this.s.path, n.span); this.graph.here(n.id, false); } }, h("span", text(n))), this.s.path, n.span) })),
        edges: f.edges.filter(e => ids.has(e.from) && ids.has(e.to)).map(e => ({ from: e.from, to: e.to, label: clip(e.vars.join(", "), 30), mono: true, back: e.to <= e.from && ns.find(n => n.id === e.from)?.kind !== "outer" })),
      });
      this.foot.hidden = false;
      fill(this.foot, h("div.legend", h("span", "Each arrow is a variable: from the step that set it to the step that reads it."), h("span", { style: { color: "var(--p)" } }, "Solid orange: comes in from the caller."), h("span", { style: { color: "var(--p)" } }, "Dashed orange: lives outside."), many && h("span", `Only the first 90 of ${f.nodes.length} steps are drawn.`)));
    }, "Following the data…");
  }

  // --------------------------------------------------------------------------- links

  calls() {
    const s = this.s;
    into(this.main, async mine => {
      const depth = pref.get("reach", "1"), c = await this.cx.p.get("calls", { sid: this.sid, up: depth, down: depth });
      if (!mine()) return;
      fill(this.side, choices([["1", "One step"], ["2", "Two"], ["3", "Three"]], depth, k => { pref.set("reach", k); this.calls(); }, "How far to look"));
      const g = h("div", { style: { display: "flex", "flex-direction": "column", height: c.nodes.length > 12 ? "72%" : "58%", "flex": "none", "border-bottom": "1px solid var(--line)" } }, this.graph.el);
      const label = x => x.kind === "module" ? base(x.path) : x.kind === "method" && x.qual ? x.qual : x.name;
      const row = (x, test, twin) => h("li", points(h("button.row", { type: "button", onclick: () => x.use ? this.cx.show(x.use.path, x.use.span) : this.cx.fn(x.sid, x.path, x.span), ondblclick: () => this.cx.fn(x.sid, x.path, x.span), title: x.conf === 0 ? "A guess: only the name fits" : `${x.path}, line ${x.use?.span[0] ?? x.span[0]}` }, tile(x.role, x.kind), h("b", label(x), twin && h("span.place", " ", x.path.split("/").slice(-2).join("/"))), h("span.where", [x.how === "part" && x.part ? `uses ${x.part}` : HOW[x.how] || "", x.times > 1 && ` ${x.times}×`, (x.impls || []).length > 0 && ` (${x.impls.length} impl${x.impls.length === 1 ? "" : "s"})`, x.conf === 0 && " (guess)", test && " (test)"])), x.use?.path || x.path, x.use?.span || x.span), (x.impls || []).length > 0 && h("div.j-cands", h("span", "Could run: "), x.impls.map(m => h("button.tag", { type: "button", title: `${m.path}, line ${m.span[0]}`, onclick: () => this.cx.fn(m.sid, m.path, m.span) }, m.qual || m.name))));
      const box = (t, why, list, all = list.length) => {            // 40 rows, then a button for the rest of those sent
        const seen = new Map(); for (const x of list) seen.set(label(x), (seen.get(label(x)) || 0) + 1);
        const one = x => row(x, x.test, seen.get(label(x)) > 1);        // the same name twice: say where each is
        const ul = h("ul.rows", list.slice(0, 40).map(one));
        const cut = all > list.length && h("p.soft.small", `The first ${list.length} of ${all} are listed.`);
        const more = list.length > 40 && h("button.link", { type: "button", onclick: e => { fill(ul, list.map(one)); cut ? e.currentTarget.replaceWith(cut) : e.currentTarget.remove(); } }, `Show all ${list.length}`);
        return h("div", h("h3", t, " ", h("span", all || "")), list.length ? [ul, more || cut] : h("p.soft", why));
      };
      fill(this.main, h("div.scroll", { style: { display: "flex", "flex-direction": "column" } }, c.nodes.length > 1 && g, h("div.lists", box("Who uses it", /^use\w+ callback$/.test(s.name) ? ["React runs it, not other code: it is handed to ", h("code", s.name.split(" ")[0]), "."] : / callback$/.test(s.name) ? ["It is handed to ", h("code", s.name.slice(0, -9)), ", which runs it when the time comes. No line here calls it by name."] : /^test/i.test(s.name) && /(^|\/)(tests?|__tests__|spec)\/|(^|\/)test_[^/]*$|_test\.\w+$|\.(test|spec)\.\w+$/.test(s.path) ? "The test runner finds it by its name and runs it. No line here calls it." : (s.decorators || []).includes("Test") ? ["The test runner finds it by its ", h("code", "@Test"), " mark and runs it. No line here calls it."] : (s.decorators || []).includes("FXML") ? ["Marked ", h("code", "@FXML"), ": a JavaFX screen layout (an .fxml file) names it, to run when that part of the screen is used. No line here calls it."] : (s.decorators || []).includes("Override") ? ["Marked ", h("code", "@Override"), ": it takes the place of the method with the same name in the class it is built on, so whatever calls that one (often the framework) runs this instead."] : /^__\w+__$/.test(s.name) && s.kind === "method" ? "Python runs it by itself when the object is used that way (In short says when), so no line calls it by name." : s.name === "__all__" ? ["Python reads it: ", h("code", "from … import *"), " brings in only the names listed here."] : s.name === "__version__" ? "Packaging tools and people read it to tell which version this is. No line here needs it." : /(^|\/)docs?\/(source\/)?conf\.py$/.test(s.path) && s.kind === "variable" ? "Sphinx reads this setting by its name when it builds the documentation. No line here reads it." : ["function", "method", "component", "hook"].includes(s.kind) ? "Nothing in this repository uses it directly. It may be started by a framework, by a person, or not at all." : (s.members || []).some(m => (m.decorators || []).includes("FXML")) ? ["Its methods are marked ", h("code", "@FXML"), ": a JavaFX screen layout (an .fxml file) names it as the code behind that screen, and JavaFX makes it. No Java line here does."] : (s.members || []).some(m => m.name === "main") && /\.java$/.test(s.path) ? ["It holds ", h("code", "main"), ", where Java starts the program: it is run by name from the command line, not used by other code."] : "Nothing else in this repository says its name. Another program may use it, or nothing does any more.", s.callers, s.callers_all), box("What it uses", "It uses nothing else from this repository.", s.callees, s.callees_all),
        (s.implementations || []).length > 0 && box("Implemented or overridden by", "", s.implementations),
        (s.overrides || []).length > 0 && box("Overrides", "", s.overrides),
        c.libraries.length > 0 && h("div", h("h3", "From outside"), h("p", c.libraries.map((l, i) => [i ? " " : "", h("code", l)]))))));
      if (c.nodes.length < 2) return;
      this.graph.opt = { ...this.graph.opt, dir: "LR", fit: "all", gap: [12, 60], floor: .6, path: null };
      this.graph.draw({
        nodes: c.nodes.map(n => ({ id: n.id, path: n.path, span: n.span, el: h("button.place-box.small" + (n.id === c.root ? ".here" : ""), { type: "button", "data-role": n.role, title: `${n.path}, line ${n.span[0]}`, onclick: () => n.id === c.root ? this.cx.show(n.path, n.span) : this.cx.fn(n.id, n.path, n.span) }, h("header", tile(n.role, n.kind), h("b", n.name)), h("footer", h("span", base(n.path)), n.more > 0 && h("span", `+${n.more} more`))) })),
        edges: c.edges.map(e => ({ from: e.from, to: e.to, guess: e.conf === 0, back: e.from === e.to, tip: `${this.nameOf(c, e.from)} ${HOW[e.kind] || "uses"} ${this.nameOf(c, e.to)}. Click to see where.`, act: () => this.cx.show(e.path, e.span) })),
      });
    }, "Finding who works with it…");
  }

  nameOf(c, id) { return c.nodes.find(n => n.id === id)?.name || "it"; }

  // -------------------------------------------------------------------------- python

  python() {
    into(this.main, async mine => {
      const d = await this.cx.p.get("python", { sid: this.sid });
      if (!mine()) return;
      if (!d.lines.length) return notice("This cannot be said in Python", "Only functions and classes can be rewritten.");
      const rows = d.lines.map(([toks, a, b], i) => {
        const r = points(h("button.ln", { type: "button", "data-n": String(i + 1), tabindex: "-1", onclick: () => a && this.cx.show(d.path, [a, 0, b, 999]) }, toks.map(t => typeof t === "string" ? t : h("span." + t[1], t[0]))), d.path, a ? [a, 0, b, 999] : null);
        r.from = a; r.to = b;
        return r;
      });
      this.py = { path: d.path, rows };
      fill(this.main, h("p.hintline", { style: { background: "var(--paper)", "max-width": "none", "border-bottom": "1px solid var(--line)" } }, d.lang === "python" ? "This is already Python." : "The same steps the way Python would write them. It is for reading, not for running: names from the original language keep their own meaning. Hover a line to see where it comes from."), h("div.scroll", { style: { background: "var(--paper)" } }, h("div.py", rows)));
    }, "Saying it in Python…");
  }

  nearPython(p) {
    if (!this.py || !this.el.isConnected) return;
    let first = null;
    for (const r of this.py.rows) { const on = !!p && p.path === this.py.path && r.from <= p.line && p.line <= r.to; r.classList.toggle("near", on); if (on) first ||= r; }
    if (first && p.pick) first.scrollIntoView({ block: "center", behavior: still() ? "auto" : "smooth" });
  }

  // ------------------------------------------------------------------------ the rest

  ideas() {
    fill(this.main, h("div.scroll", this.s.concepts.map(c => h("div.idea", h("div", h("h3", c.title), h("p", prose(c.text)), h("div.acts", { style: { "margin-top": "8px" } }, points(button(`See it on line ${c.span[0]}`, () => this.cx.show(this.s.path, c.span), { cls: "btn", icon: "next" }), this.s.path, c.span))), c.python && h("pre", c.python)))));
  }

  parts() {
    const s = this.s, cx = this.cx;
    const row = m => h("li", points(h("button.row", { type: "button", onclick: () => cx.fn(m.sid, m.path, m.span) }, tile(m.role, m.kind), h("b", m.name), h("span.where", `line ${m.span[0]}`), m.say && h("span.why", prose(m.say))), m.path, m.span));
    const field = f => h("li", points(h("button.row", { type: "button", onclick: () => cx.show(s.path, f.span) }, icon("shapes", 12), h("b", f.name), h("span.where", clip(f.type || f.value || "", 60))), s.path, f.span));
    const rel = (t, list) => list?.length > 0 && h("div", h("h3", t), h("ul.rows", list.map(b => b.sid ? row(b) : h("li", h("span.row", icon("outside", 12), h("b", b.name || b), h("span.where", "from outside"))))));
    fill(this.main, h("div.scroll", h("div.lists",
      s.fields?.length > 0 && h("div", h("h3", "What it holds ", h("span", s.fields.length)), h("ul.rows", s.fields.map(field))),
      s.members?.length > 0 && h("div", h("h3", "What it can do ", h("span", s.members.length)), h("ul.rows", s.members.map(row))),
      rel("Builds on", s.bases), rel(s.kind === "interface" ? "Implemented by" : "Built on by", s.children))));
  }
}

