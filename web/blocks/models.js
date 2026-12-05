// Neural networks, built from the code as blocks. The small solid on each block is the tensor that comes out of it,
// drawn to a log scale: the face is the picture (or the sequence), the depth is the number of channels or features.
import { h, svg, fill, icon, button, into, prose, plural, short, notice, points, debounce, pref } from "../lib.js";
import { Graph, tip } from "./graph.js";

const LIMIT = 46;                                             // more boxes than this on first sight is a wall, so inner blocks start closed

const KINDS = { conv: "Convolution", linear: "Linear", embed: "Embedding", param: "Learned numbers", norm: "Normalise", act: "Activation", attention: "Attention", recurrent: "Memory", graph: "Graph step", pool: "Pooling", drop: "Dropout", shape: "Reshape", merge: "Join", other: "Other", input: "Input", output: "Output" };
const num = d => { const n = parseInt(d, 10); return Number.isFinite(n) && String(n) === String(d) ? n : null; };

/** A tensor without its batch dimension, as a solid. */
export function solid(shape, lastIsChannel) {
  const W = 62, H = 52, dims = (shape || []).slice(shape?.length > 1 ? 1 : 0), el = svg("svg", { class: "vol", viewBox: `0 0 ${W} ${H}`, width: W, height: H, "aria-hidden": "true" });
  const face = d => { const n = num(d); return n == null ? 20 : Math.min(38, 5 + 4.1 * Math.log2(n + 1)); }, deep = d => { const n = num(d); return n == null ? 9 : Math.min(20, 1.5 + 1.75 * Math.log2(n + 1)); };
  let w, v, d;
  if (dims.length >= 3) { const c = lastIsChannel ? dims.at(-1) : dims[dims.length - 3], [a, b] = lastIsChannel ? dims.slice(-3, -1) : dims.slice(-2); w = face(b); v = face(a); d = deep(c); }
  else if (dims.length === 2) { w = face(dims[0]); v = 5; d = deep(dims[1]) * 1.2; }
  else if (dims.length === 1) { w = 5; v = face(dims[0]); d = 3; }
  else { w = v = 6; d = 3; }
  const dx = d * .8, dy = d * .55, k = Math.min(1, (W - 6) / (w + dx), (H - 6) / (v + dy));
  w *= k; v *= k;
  const ex = dx * k, ey = dy * k, x = (W - w - ex) / 2, y = (H - v - ey) / 2 + ey, f = n => n.toFixed(1);
  el.append(svg("path", { class: "a1", d: `M${f(x)} ${f(y)}h${f(w)}v${f(v)}h${f(-w)}z` }), svg("path", { class: "a2", d: `M${f(x)} ${f(y)}l${f(ex)} ${f(-ey)}h${f(w)}l${f(-ex)} ${f(ey)}z` }), svg("path", { class: "a3", d: `M${f(x + w)} ${f(y)}l${f(ex)} ${f(-ey)}v${f(v)}l${f(-ex)} ${f(ey)}z` }));
  return el;
}

const shapeText = s => s?.length ? s.join(" × ") : "one number";

export class ModelsView {
  constructor(cx) {
    this.cx = cx;
    this.menu = h("select.nets", { "aria-label": "Which network", onchange: () => cx.go({ v: "models", m: this.menu.value }) });
    this.side = button("Numbers and settings", () => this.sides(!pref.get("knobs", true)), { cls: "btn", icon: "model" });
    this.right = h("div.wrap");
    this.el = h("div.view", h("div.bar", this.menu, h("span.gap"), this.side), this.right);
    this.graph = new Graph({ dir: "TB", gap: [26, 22], floor: .62 });
    this.canvas = h("div.wrap");
    this.knobs = h("div.knobs");
    this.foot = h("div.foot", { hidden: true });
    this.sides(pref.get("knobs", true));
  }

  sides(on) { pref.set("knobs", on); this.knobs.hidden = !on; this.side.setAttribute("aria-pressed", String(on)); }

  async show(now) {
    const ms = this.models ||= await this.cx.p.get("models");
    if (!now.m) { if (ms.length) this.cx.go({ m: ms[0].sid }, true); return; }
    if (!this.menu.options.length) {
      const files = new Map(), put = (k, m) => files.set(k, [...files.get(k) || [], m]);
      for (const m of ms) if (m.top) put(m.path, m);
      for (const m of ms) if (!m.top) put("Building blocks used inside them", m);
      fill(this.menu, [...files].map(([k, list]) => h("optgroup", { label: k }, list.map(m => h("option", { value: m.sid }, `${m.name}, ${plural(m.size, "layer")}`)))));
    }
    this.menu.value = now.m;
    if (now.m === this.sid) { this.graph.shown(); return; }
    this.sid = now.m;
    this.hyper = {}; this.inputs = {}; this.shut = null;
    this.build();
  }

  build() {
    const draw = async mine => {
      const r = await this.cx.p.post("model", { sid: this.sid, hyper: this.hyper, inputs: this.inputs });
      if (!mine()) return;
      const again = !!this.shut && this.r;
      this.r = r;
      if (!r.nodes.length) return [notice("This network could not be built", r.failed || "CodeLens found no layers it could follow from input to output."), h("div.notice", { style: { "margin-top": 0 } }, button("Read its code", () => this.cx.show(r.path, r.span), { cls: "btn" }))];
      this.channelsLast = r.nodes.some(n => /^(Conv[123]D|Dense|BatchNormalization|InputLayer|MaxPooling2D|Conv2DTranspose)$/.test(n.label));
      if (!again) this.start();
      if (!this.right.contains(this.knobs)) fill(this.right, h("div.net", h("div", { style: { display: "flex", "flex-direction": "column" } }, this.canvas, this.foot), this.knobs));
      this.paint(again);
      this.panel();
      if (!again) { this.legend(); this.cx.show(r.path, r.span); }
    };
    into(this.right, draw, "Building the network…");
  }

  // ------------------------------------------------------------- open and closed blocks

  start() {
    const gs = this.r.groups, up = new Map(gs.map(g => [g.id, g])), depth = g => { let n = 0; while (g?.parent) { g = up.get(g.parent); n++; } return n; };
    this.shut = new Set(gs.filter(g => g.plain).map(g => g.id));
    const deepest = Math.max(0, ...gs.map(depth));
    for (let d = deepest; d >= 0 && this.seen().size > LIMIT; d--) for (const g of gs) if (depth(g) === d) this.shut.add(g.id);
  }

  /** The box that stands for a layer: itself, or the outermost closed block around it. */
  face(id) {
    const n = this.r.nodes.find(x => x.id === id);
    let out = null;
    for (let g = n.group; g; g = this.r.groups.find(x => x.id === g)?.parent) if (this.shut.has(g)) out = g;
    return out || n.id;
  }

  seen() { return new Set(this.r.nodes.map(n => this.face(n.id))); }

  turn(id, close) { close ? this.shut.add(id) : this.shut.delete(id); this.paint(true); }

  inside(g) { const r = this.r, ids = new Set([g]); let grew = true; while (grew) { grew = false; for (const x of r.groups) if (ids.has(x.parent) && !ids.has(x.id)) { ids.add(x.id); grew = true; } } return r.nodes.filter(n => ids.has(n.group)); }

  paint(keep) {
    const r = this.r, faces = new Map(r.nodes.map(n => [n.id, this.face(n.id)])), nodes = [], done = new Set();
    for (const n of r.nodes) {
      const f = faces.get(n.id);
      if (done.has(f)) continue;
      done.add(f);
      if (f === n.id) nodes.push({ id: n.id, group: n.group, el: this.layer(n), path: n.path, span: n.use?.path === n.path ? null : n.span, spans: [n.span, n.use?.path === n.path ? n.use.span : null].filter(Boolean) });
      else { const g = r.groups.find(x => x.id === f); nodes.push({ id: f, group: g.parent, el: this.pack(g), path: g.path, span: g.span }); }
    }
    const es = new Map();
    for (const e of r.edges) { const a = faces.get(e.from), b = faces.get(e.to); if (a !== b) es.set(`${a}>${b}`, { from: a, to: b, tip: () => h("span", "Carries ", h("code", shapeText(e.shape))) }); }
    const open = r.groups.filter(g => !this.shut.has(g.id) && nodes.some(n => n.group === g.id || r.groups.some(x => x.id === n.group && this.within(x, g.id))) && !this.hidden(g));
    if (!this.graph.el.isConnected) fill(this.canvas, this.graph.el);
    this.graph.opt.gap = open.length ? [26, 20] : [26, 24];
    this.graph.draw({ nodes, edges: [...es.values()], keep, groups: open.map(g => ({ id: g.id, parent: g.parent, label: `${this.title(g)}${g.repeat > 1 ? `  ×${g.repeat}` : ""}`, title: "Close this block", act: () => this.turn(g.id, true) })) });
  }

  /** How often a layer is there: the repeats of every block around it, up to (not including) the block `stop`. */
  times(n, stop = null) { let k = 1; for (let g = n.group; g && g !== stop; g = this.r.groups.find(x => x.id === g)?.parent) k *= this.r.groups.find(x => x.id === g)?.repeat || 1; return k; }

  within(g, id) { while (g) { if (g.id === id) return true; g = this.r.groups.find(x => x.id === g.parent); } return false; }
  hidden(g) { for (let p = g.parent; p; p = this.r.groups.find(x => x.id === p)?.parent) if (this.shut.has(p)) return true; return false; }
  title(g) { return g.cls && g.cls !== g.label && g.cls !== "loop" ? `${g.label} (${g.cls})` : g.label; }

  layer(n) {
    const el = points(h("button.layer" + (n.problem ? ".bad" : ""), { type: "button", "data-k": n.kind, onclick: () => this.pick(n) }, solid(n.shape, this.channelsLast), h("span.txt", h("b", n.title || n.label), h("span.det", [n.kind === "output" ? "" : n.detail || (n.title ? n.label : ""), n.params > 0 && `${n.detail ? ", " : ""}${short(n.params)} params`]), h("span.shp", shapeText(n.shape)))), n.path, [n.span, n.use?.path === n.path ? n.use.span : null]);
    return n.problem ? tip(el, n.problem) : el;
  }

  pack(g) {
    const ns = this.inside(g.id), params = ns.reduce((a, n) => a + n.params * this.times(n, g.parent), 0), out = ns.at(-1);
    return points(h("button.layer.pack", { type: "button", "data-k": "group", title: "Open this block", onclick: () => { this.cx.show(g.path, g.span); this.turn(g.id, false); } }, h("span.txt", h("b", this.title(g)), h("span.det", `${plural(ns.length, "layer")} inside${params ? `, ${short(params)} params` : ""}`), h("span.shp", shapeText(out?.shape))), h("span.times", g.repeat > 1 ? `×${g.repeat}` : icon("plus"))), g.path, g.span);
  }

  // ---------------------------------------------------------------------------- words

  pick(n) {
    this.graph.here(n.id, false);
    this.cx.show(n.path, n.span);
    const r = this.r;
    this.foot.hidden = false;
    fill(this.foot, h("h3", { "data-k": n.kind }, n.title || n.label, n.title && n.title !== n.label && h("span.soft.small", { style: { "font-weight": 400 } }, n.label), h("span.gap"),
      button("Where it is made", () => this.cx.show(n.path, n.span), { cls: "btn" }), n.use && button("Where it is used", () => this.cx.show(n.use.path, n.use.span), { cls: "btn" })),
      n.problem && h("p", { style: { color: "var(--bad)" } }, n.problem),
      h("p", prose(r.about[n.kind] || "")),
      h("p.mono", n.in?.length ? `${n.in.map(shapeText).join("  and  ")}  →  ${shapeText(n.shape)}` : shapeText(n.shape), n.detail && `   (${n.detail})`, n.params > 0 && `   ${n.params.toLocaleString()} parameters${r.params ? `, ${(100 * n.params * this.times(n) / r.params).toFixed(1)}% of all${this.times(n) > 1 ? ` with its ${this.times(n)} copies` : ""}` : ""}`));
  }

  legend() {
    const kinds = Object.keys(KINDS).filter(k => !["input", "output"].includes(k) && this.r.nodes.some(n => n.kind === k));
    this.foot.hidden = false;
    fill(this.foot, h("div.legend", kinds.map(k => tip(h("span", h("i", { "data-k": k, style: { width: "10px", height: "10px", background: "var(--r)", display: "inline-block" } }), KINDS[k]), this.r.about[k] || "")), h("span.gap"), h("span", "The solid on each block is what comes out of it.")));
  }

  panel() {
    const r = this.r, redo = debounce(() => this.build(), 350);
    const value = v => Array.isArray(v) ? JSON.stringify(v) : v == null ? "" : String(v);
    const knob = k => {
      const id = "k-" + k.name.replace(/\W/g, "_"), set = v => { this.hyper[k.name] = v; redo(); };
      const read = t => { const s = t.trim(); if (s === "") return null; if (typeof k.value === "number" && !Number.isNaN(+s)) return +s; if (/^(true|false)$/i.test(s)) return /^true$/i.test(s); return s; };
      const cur = this.hyper[k.name] ?? k.value;
      const field = k.fixed ? h("input", { id, value: value(k.value), disabled: true }) : typeof k.value === "boolean" ? h("input", { id, type: "checkbox", checked: !!cur, onchange: e => set(e.target.checked) })
        : k.choices?.length ? h("select", { id, onchange: e => set(e.target.value) }, [...new Set([...k.choices.map(String), value(cur)])].map(c => h("option", { value: c, selected: c === value(cur) }, c)))
        : h("input", { id, value: value(cur), onchange: e => set(read(e.target.value)) });
      const why = k.why === "default" ? "the default in the code" : k.why === "guess" ? "a guess, since the code does not say" : `from ${k.why}`;
      return points(h("div.knob", tip(h("label", { for: id }, k.name), `${k.name} is ${why}.`), field), k.path, k.span);
    };
    const input = x => h("div.knob", h("label", { for: "in-" + x.name, title: x.guessed ? "Nobody says the size in the code, so this is a guess. Change it to your own." : "" }, x.name + (x.guessed ? " (guess)" : "")), h("input", { id: "in-" + x.name, value: x.shape.join(", "), onchange: e => { this.inputs[x.name] = e.target.value; redo(); } }));
    const all = n => n.params * this.times(n), top = r.nodes.filter(n => n.params > 0).sort((a, b) => all(b) - all(a)).slice(0, 5), most = top.length ? all(top[0]) : 1;
    fill(this.knobs,
      h("h3", r.name), h("div.big.num", r.params.toLocaleString()), h("p", r.exact ? "learned numbers (parameters)" : "learned numbers, as far as the shapes are known"),
      top.length > 1 && [h("h3", "Where most of them are"), h("ul", top.map(n => h("li", points(h("button", { type: "button", style: { width: "100%" }, onclick: () => { this.opened(n); this.graph.here(this.face(n.id)); this.pick(n); } }, h("span", { style: { display: "flex", "justify-content": "space-between", gap: "8px" } }, h("span.mono", (n.title || n.label) + (this.times(n) > 1 ? ` ×${this.times(n)}` : "")), h("span.num.soft", short(all(n)))), h("i", { "data-k": n.kind, style: { display: "block", height: "4px", background: "var(--r)", width: Math.max(2, 100 * all(n) / most) + "%" } })), n.path, n.span))))],
      r.problems.length > 0 && [h("h3", { style: { color: "var(--bad)" } }, "Shapes that do not fit"), h("ul", r.problems.slice(0, 6).map(p => h("li", typeof p === "string" ? p : p.text || p.problem || "")))],
      r.failed && [h("h3", "It stops early"), h("p", r.failed)],
      r.inputs.length > 0 && [h("h3", "What goes in"), r.inputs.map(input)],
      r.hyper.length > 0 && [h("h3", "Settings"), h("p", "Change one and the network is built again."), r.hyper.map(knob)],
      (Object.keys(this.hyper).length > 0 || Object.keys(this.inputs).length > 0) && h("div", { style: { "margin-top": "10px" } }, button("Back to how the code has it", () => { this.hyper = {}; this.inputs = {}; this.build(); }, { cls: "btn", icon: "again" })),
      r.assumptions?.length > 0 && [h("h3", "Taken for granted"), h("ul", r.assumptions.slice(0, 8).map(a => h("li", typeof a === "string" ? a : [a.label || a.text || "", a.value != null && `: ${a.value}`])))]);
  }

  opened(n) { let any = false; for (let g = n.group; g; g = this.r.groups.find(x => x.id === g)?.parent) any = this.shut.delete(g) || any; if (any) this.paint(true); }
}
