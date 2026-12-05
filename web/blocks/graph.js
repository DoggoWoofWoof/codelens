// The one block that draws boxes joined by lines. The map, the steps of a function, calls, data, variables and networks all use it.
// A caller hands over ready-made elements for the boxes; this block only measures, places, joins, zooms and lights them up.
import { h, svg, fill, icon, bus, covers } from "../lib.js";

const popup = h("div.pop", { hidden: true, role: "tooltip" });

/** A small explanation next to the pointer (and on keyboard focus). */
export function tip(el, what) {
  const show = (x, y) => {
    const t = typeof what === "function" ? what() : what;
    if (!t) return;
    if (!popup.isConnected) document.body.append(popup);
    fill(popup, t);
    popup.hidden = false;
    const b = popup.getBoundingClientRect();
    popup.style.left = Math.max(6, Math.min(x + 12, innerWidth - b.width - 8)) + "px";
    popup.style.top = (y + 18 + b.height > innerHeight ? y - b.height - 10 : y + 18) + "px";
  };
  el.addEventListener("pointermove", e => show(e.clientX, e.clientY));
  el.addEventListener("focus", () => { const b = el.getBoundingClientRect(); show(b.left, b.bottom - 14); });
  for (const k of ["pointerleave", "blur", "click"]) el.addEventListener(k, () => { popup.hidden = true; });
  return el;
}

/** A line through the points, with its corners rounded off. */
function curve(ps) {
  const f = n => n.toFixed(1), m = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  let d = `M${f(ps[0][0])} ${f(ps[0][1])}`;
  for (let i = 1; i < ps.length - 1; i++) { const q = i === ps.length - 2 ? ps[i + 1] : m(ps[i], ps[i + 1]); d += `Q${f(ps[i][0])} ${f(ps[i][1])} ${f(q[0])} ${f(q[1])}`; }
  if (ps.length === 2) d += `L${f(ps[1][0])} ${f(ps[1][1])}`;
  return d;
}

export class Graph {
  /** dir: "TB" downwards, "LR" to the right, "best" whichever fits the space better. fit: "width" or "all". */
  constructor(opt = {}) {
    this.opt = { dir: "TB", fit: "width", gap: [26, 34], ...opt };
    this.scale = 1;
    this.plane = h("div.plane");
    this.sheet = h("div.sheet", this.plane);
    this.box = h("div.graph", { tabindex: "-1" }, this.sheet);
    this.el = h("div.wrap", this.box, h("div.zoomer", this.knob("minus", "Smaller", () => this.zoom(this.scale / 1.2)), this.knob("fit", "Fit", () => this.fit(true)), this.knob("plus", "Bigger", () => this.zoom(this.scale * 1.2))));
    this.sized = new ResizeObserver(() => { if (!this.box.clientWidth || this.size === this.measure()) return; this.late || !this.held ? this.fit() : this.zoom(this.scale); });
    this.sized.observe(this.box);
    this.box.addEventListener("wheel", e => { this.held = true; if (e.ctrlKey || e.metaKey) { e.preventDefault(); this.zoom(this.scale * Math.exp(-e.deltaY / 400), e); } }, { passive: false });
    this.box.addEventListener("pointerdown", e => this.drag(e));
    this.off = bus.on("at", p => this.light(p));
    this.nodes = []; this.edges = [];
  }

  knob(ic, title, act) { return h("button", { type: "button", title, "aria-label": title, onclick: () => { act(); this.held = ic !== "fit"; } }, icon(ic)); }

  destroy() { this.off(); this.sized.disconnect(); this.el.remove(); }

  measure() { return this.box.offsetWidth + "x" + this.box.offsetHeight; }

  /** nodes [{id, el, group?, path?, span?, spans?}]  edges [{from, to, label?, mono?, guess?, back?, w?, tip?, act?}]  groups [{id, label, parent, act?, title?}] */
  draw({ nodes, edges, groups = [], keep = false }) {
    const old = keep ? { s: this.scale, x: this.box.scrollLeft, y: this.box.scrollTop } : null;
    this.nodes = nodes; this.edges = edges; this.held = keep;          // held: the reader has moved or zoomed, so do not fit it again by ourselves
    this.plane.replaceChildren(...nodes.map(n => n.el));
    this.plane.style.transform = "none";
    for (const n of nodes) { n.el.classList.add("node"); n.w = n.el.offsetWidth; n.h = n.el.offsetHeight; }
    const packed = !!(this.opt.grid && groups.length);
    this.plane.classList.toggle("packed", packed);
    if (packed) { this.dir = "TB"; this.paint(this.pack(groups), groups); }
    else {
      const dirs = this.opt.dir === "best" ? ["TB", "LR"] : [this.opt.dir];
      let best = null;
      for (const dir of dirs) {
        const g = this.place(dir, groups), a = g.graph(), wide = Math.min(1, (this.box.clientWidth - 40 || 600) / a.width), high = Math.min(1, (this.box.clientHeight - 40 || 500) / a.height), room = this.opt.fit === "all" ? Math.min(wide, high) : wide * (.6 + .4 * high);
        if (!best || room > best.room * 1.05) best = { g, dir, room };
      }
      this.dir = best.dir;
      this.paint(best.g, groups);
    }
    this.sel = null;
    if (old) { this.zoom(old.s); this.box.scrollLeft = old.x; this.box.scrollTop = old.y; } else this.fit();
  }

  place(dir, groups) {
    const g = new window.dagre.graphlib.Graph({ compound: groups.length > 0, multigraph: true });
    const [side, rank] = this.opt.gap;
    g.setGraph({ rankdir: dir, nodesep: side, ranksep: rank, edgesep: 14, marginx: 10, marginy: 10, ranker: this.nodes.length > 160 ? "longest-path" : "network-simplex" });
    g.setDefaultEdgeLabel(() => ({}));
    for (const r of groups) g.setNode(r.id, { cluster: true });
    for (const r of groups) if (r.parent) g.setParent(r.id, r.parent);
    for (const n of this.nodes) { g.setNode(String(n.id), { width: n.w, height: n.h }); if (n.group) g.setParent(String(n.id), n.group); }
    this.edges.forEach((e, i) => {
      const t = e.label || "", w = t ? Math.min(220, t.length * (e.mono ? 6.8 : 6.1) + 12) : 0;
      g.setEdge(String(e.from), String(e.to), { width: w, height: t ? 18 : 0, labelpos: "c", weight: e.back ? 0 : e.weight || 1 }, String(i));
    });
    window.dagre.layout(g);
    return g;
  }

  /** Frames (groups) packed in rows with their boxes inside, so a whole folder tree is readable at once.
   *  Returns the few parts of a laid-out dagre graph that paint() reads. Lines run in a slight curve from box to box. */
  pack(groups) {
    const GAP = 16, PAD = 12, HEAD = 28, at = new Map(), ids = new Set(groups.map(r => r.id)), kids = new Map([[null, []]]);
    for (const r of groups) kids.set(r.id, []);
    for (const r of groups) kids.get(ids.has(r.parent) ? r.parent : null).push({ frame: r });
    for (const n of this.nodes) kids.get(ids.has(n.group) ? n.group : null).push({ node: n });
    const aspect = Math.max(.7, Math.min(2.4, (this.box.clientWidth || 800) / (this.box.clientHeight || 600)));
    const rows = (list, aim) => {
      let x = 0, y = 0, row = 0, w = 0;
      for (const it of list) {
        if (x > 0 && x + it.w > aim) { x = 0; y += row + GAP; row = 0; }
        it.x = x; it.y = y; x += it.w + GAP; row = Math.max(row, it.h); w = Math.max(w, x - GAP);
      }
      return [w, y + row];
    };
    const size = id => {                                   // a frame is as big as what it holds, laid out about as wide as it is tall
      const list = kids.get(id);
      for (const it of list) if (it.frame) [it.w, it.h] = size(it.frame.id); else [it.w, it.h] = [it.node.w, it.node.h];
      list.sort((a, b) => !!a.frame - !!b.frame);          // its own files first, then the folders opened inside it
      const area = list.reduce((a, it) => a + (it.w + GAP) * (it.h + GAP), 0), widest = Math.max(0, ...list.map(it => it.w));
      const [w, h] = rows(list, Math.max(widest, Math.sqrt(area * (id ? 1.5 : aspect))));
      return id ? [Math.max(w, 120) + 2 * PAD, h + HEAD + PAD] : [w, h];
    };
    const [W, H] = size(null);
    const put = (id, ox, oy) => {
      for (const it of kids.get(id)) {
        const b = { x: ox + it.x + it.w / 2, y: oy + it.y + it.h / 2, width: it.w, height: it.h };
        if (it.frame) { at.set(it.frame.id, b); put(it.frame.id, ox + it.x + PAD, oy + it.y + HEAD); } else at.set(String(it.node.id), b);
      }
    };
    put(null, 10, 10);
    const rim = (b, tx, ty) => { const dx = tx - b.x, dy = ty - b.y, s = Math.min(Math.abs((b.width / 2 + 4) / (dx || 1e-9)), Math.abs((b.height / 2 + 4) / (dy || 1e-9))); return [b.x + dx * s, b.y + dy * s]; };
    const line = (a, b) => {
      if (!a || !b) return null;
      const p = rim(a, b.x, b.y), q = rim(b, a.x, a.y), len = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, bend = Math.min(36, len * .12);
      const mx = (p[0] + q[0]) / 2 - (q[1] - p[1]) / len * bend, my = (p[1] + q[1]) / 2 + (q[0] - p[0]) / len * bend;
      return { x: mx, y: my, points: [{ x: p[0], y: p[1] }, { x: mx, y: my }, { x: q[0], y: q[1] }] };
    };
    return { graph: () => ({ width: W + 20, height: H + 20 }), node: id => at.get(String(id)), parent: id => { const r = groups.find(x => x.id === id); return r && ids.has(r.parent) ? r.parent : undefined; },
      edge: (from, to) => line(at.get(String(from)), at.get(String(to))) };
  }

  paint(g, groups) {
    const a = g.graph();
    this.w = Math.ceil(a.width); this.hgt = Math.ceil(a.height);
    const lines = svg("svg", { class: "lines", width: this.w, height: this.hgt });
    const labels = [], boxes = [];
    for (const r of groups) {
      const b = g.node(r.id);
      if (!b || !(b.width > 0)) continue;
      r.el = h("div.cluster", { style: { left: b.x - b.width / 2 + "px", top: b.y - b.height / 2 + "px", width: b.width + "px", height: b.height + "px" } }, r.label && h("button", { type: "button", title: r.title || null, onclick: r.act }, icon(r.icon || "minus", 10), r.label));
      boxes.push([g.parent(r.id) ? 1 : 0, r.el]);
    }
    for (const n of this.nodes) { const p = g.node(String(n.id)); n.x = p.x; n.y = p.y; n.el.style.left = p.x - n.w / 2 + "px"; n.el.style.top = p.y - n.h / 2 + "px"; }
    this.edges.forEach((e, i) => {
      const p = g.edge(String(e.from), String(e.to), String(i));
      if (!p?.points) return;
      const ps = p.points.map(q => [q.x, q.y]), n = ps.length, [tx, ty] = ps[n - 1];
      let k = n - 2;
      while (k > 0 && Math.hypot(tx - ps[k][0], ty - ps[k][1]) < 6) k--;
      const ang = Math.atan2(ty - ps[k][1], tx - ps[k][0]), d = curve(ps);
      const group = svg("g", {}, svg("path", { d, class: "e" + (e.guess ? " guess" : "") + (e.back ? " back" : ""), style: e.w ? `--w:${e.w}` : null }), svg("path", { class: "tip", d: "M0 0L-8 -3.8L-8 3.8Z", transform: `translate(${tx.toFixed(1)} ${ty.toFixed(1)}) rotate(${(ang * 180 / Math.PI).toFixed(1)})` }));
      if (e.tip || e.act) {
        const hit = svg("path", { d, class: "hit" });
        if (e.tip) tip(hit, e.tip);
        if (e.act) hit.addEventListener("click", e.act);
        hit.addEventListener("pointerenter", () => { group.classList.add("lit"); e.lab?.classList.add("lit"); });
        hit.addEventListener("pointerleave", () => { group.classList.remove("lit"); e.lab?.classList.remove("lit"); });
        group.append(hit);
      }
      e.g = group;
      lines.append(group);
      if (e.label) { e.lab = h("span.lab" + (e.mono ? ".mono" : ""), { title: e.label, style: { left: p.x + "px", top: p.y + "px" } }, e.label); labels.push(e.lab); }
    });
    this.plane.prepend(...boxes.sort((x, y) => x[0] - y[0]).map(b => b[1]), lines);
    this.plane.append(...labels);
    for (const n of this.nodes) {
      n.el.onpointerenter = () => this.focus(n);
      n.el.onpointerleave = () => this.focus(this.sel);
    }
  }

  /** While a box is under the pointer, its own lines come forward and the rest steps back. */
  focus(n) {
    const many = this.nodes.length > 7, near = new Set(n ? [n.id] : []);
    for (const e of this.edges) {
      const on = n && (e.from === n.id || e.to === n.id);
      if (on) { near.add(e.from); near.add(e.to); }
      e.g?.classList.toggle("lit", !!on); e.lab?.classList.toggle("lit", !!on);
      e.g?.classList.toggle("dim", !!n && many && !on); e.lab?.classList.toggle("dim", !!n && many && !on);
    }
    for (const m of this.nodes) m.el.classList.toggle("dim", !!n && many && !near.has(m.id) && this.opt.dim !== false);
  }

  /** The reader points at a line of code: show which box that is. */
  light(p) {
    let hit = null, size = 1e9;
    if (p && this.el.isConnected) for (const n of this.nodes) {
      if ((n.path || this.opt.path) !== p.path) continue;
      for (const sp of n.spans || [n.span]) if (covers(sp, p.line)) { const z = (sp[2] - sp[0]) * 1000 + (sp[2] === sp[0] ? sp[3] - sp[1] : 0); if (z < size) { size = z; hit = n; } }
    }
    for (const n of this.nodes) n.el.classList.toggle("near", n === hit);
    if (hit && p.pick) this.here(hit.id);
  }

  /** Mark one box as the current one and bring it into sight. */
  here(id, scroll = true) {
    for (const n of this.nodes) n.el.classList.toggle("here", n.id === id);
    const n = this.nodes.find(x => x.id === id);
    if (this.plane.classList.contains("packed")) { this.sel = n || null; this.focus(this.sel); }   // a picked box keeps its lines lit
    if (!n || !scroll) return;
    this.held = true;
    const b = this.box, x = this.plane.offsetLeft + n.x * this.scale, y = n.y * this.scale + 16, mh = n.h * this.scale / 2 + 12, mw = n.w * this.scale / 2 + 12;
    if (y - mh < b.scrollTop || y + mh > b.scrollTop + b.clientHeight) b.scrollTop = y - b.clientHeight * .4;
    if (n.w * this.scale < b.clientWidth && x - mw < b.scrollLeft || x + mw > b.scrollLeft + b.clientWidth) b.scrollLeft = x - b.clientWidth / 2;
  }

  fit(all) {
    this.sheet.style.width = this.sheet.style.height = "0";                  // measure without the scroll bars of the last picture
    const W = this.box.clientWidth - 36, H = this.box.clientHeight - 36;
    if (W <= 0 || !this.w) { this.late = !!this.w; return; }
    this.late = false; this.size = this.measure();
    const w = W / this.w, hh = H / this.hgt, floor = this.opt.floor || .55;
    this.zoom(all || this.opt.fit === "all" ? Math.max(all ? .2 : floor, Math.min(1, w, hh)) : Math.max(floor, Math.min(1, w)));
    // too big to see at once: start where reading starts, at the left or at the topmost box
    const b = this.box, across = this.dir === "LR", first = this.nodes.length ? this.nodes.reduce((a, n) => (across ? n.x - n.w / 2 < a.x - a.w / 2 - 1 : n.y < a.y - 1) ? n : a) : null;
    b.scrollTop = first && across && this.hgt * this.scale > H ? first.y * this.scale - b.clientHeight / 2 : 0;
    b.scrollLeft = !first || this.w * this.scale <= W ? (b.scrollWidth - b.clientWidth) / 2 : across ? 0 : this.plane.offsetLeft + first.x * this.scale - b.clientWidth / 2;
  }

  /** Call when a hidden view is shown again: it may have been drawn without any room to measure. */
  shown() { if (this.late) this.fit(); }

  zoom(z, e) {
    z = Math.max(.15, Math.min(2.5, z));
    const b = this.box, r = b.getBoundingClientRect(), px = e ? e.clientX - r.left : b.clientWidth / 2, py = e ? e.clientY - r.top : b.clientHeight / 2;
    const ox = (b.scrollLeft + px - this.plane.offsetLeft) / this.scale, oy = (b.scrollTop + py - 16) / this.scale;
    this.scale = z; this.size = this.measure();
    this.plane.style.width = this.w + "px"; this.plane.style.height = this.hgt + "px";
    this.plane.style.transform = `scale(${z})`;
    const w = this.w * z, h2 = this.hgt * z;
    this.sheet.style.width = Math.max(w + 32, b.clientWidth - 1) + "px";
    this.sheet.style.height = Math.max(h2 + (h2 + 32 > b.clientHeight ? 70 : 0), b.clientHeight - 1) + "px";
    this.plane.style.left = Math.max(16, (b.clientWidth - 1 - w) / 2) + "px";
    this.plane.style.top = (this.opt.fit === "all" ? Math.max(16, (b.clientHeight - h2) / 2.4) : 16) + "px";
    if (e) { b.scrollLeft = ox * z + this.plane.offsetLeft - px; b.scrollTop = oy * z + 16 - py; }
  }

  drag(e) {
    if (e.button || e.target.closest("button, input, a, .node")) return;
    this.held = true;
    const b = this.box, x = e.clientX, y = e.clientY, sx = b.scrollLeft, sy = b.scrollTop;
    const move = m => { if (Math.hypot(m.clientX - x, m.clientY - y) > 3) b.classList.add("drag"); b.scrollLeft = sx - (m.clientX - x); b.scrollTop = sy - (m.clientY - y); };
    const up = () => { b.classList.remove("drag"); removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
  }
}
