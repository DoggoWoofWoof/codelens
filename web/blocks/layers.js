// Layers: the parts of the repository stacked so that each uses only the parts below it, the base at the bottom and
// the ways in on top. The Map shows where code is kept; this shows how it is built, the drawing a project's author has
// in their head and a newcomer lacks. Arrows point down, at what is used; click a part to light up what it uses and what uses it.
import { h, fill, icon, tile, button, into, plural, prose, notice, svg, points, ROLES, base } from "../lib.js";

const LANG = { python: "Python", javascript: "JavaScript", typescript: "TypeScript", java: "Java", c: "C", go: "Go", rust: "Rust", html: "HTML" };

export class LayersView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.layers-text");
    this.foot = h("div.foot", { hidden: true });
    this.el = h("div.view", h("div.scroll", this.main), this.foot);
    this.seen = new ResizeObserver(() => this.wire());
  }

  show(now) {
    if (this.L) { this.wire(); if ((now.lp || null) !== this.at) this.pick(now.lp || null); return; }
    into(this.main, async () => {
      this.L = await this.cx.p.get("layers");
      this.draw();
      this.pick(now.lp || null);
    }, "Stacking the parts…");
  }

  draw() {
    const L = this.L, cx = this.cx;
    this.parts = new Map(L.parts.map(p => [p.id, p]));
    this.boxes = new Map();
    const by = L.by === "symbol", n = L.layers.reduce((a, l) => a + l.parts.length, 0);
    const alone = L.parts.filter(p => p.alone);
    const apart = alone.length > 0 && h("section", h("h2", n ? "Not tied to the rest" : "The parts, each on its own"),
      h("p", "These use nothing here and nothing here uses them, as far as the code shows: settings, examples, files run on their own, or code reached in ways CodeLens cannot see (a framework, a message, a name built at run time)."),
      h("div.chips", alone.map(p => points(h("button.chip", { type: "button", title: p.path || p.id, onclick: () => this.open(p) }, tile(p.role, p.kind === "folder" ? "folder" : null), h("code", p.name)), p.path || p.id, p.span))));
    if (!n) { this.stack = null; fill(this.main, h("h1", "Layers"), notice("Nothing to stack", L.notes[0] || ""), apart); return; }
    let order = 0;
    const rank = new Map([...L.layers].reverse().flatMap(l => l.parts).map(id => [id, ++order]));     // the order to learn them in: the base first
    this.wires = svg("svg", { class: "wires", "aria-hidden": "true" },
      svg("defs", null, ["dim", "use", "user"].map(k => svg("marker", { id: "lay-" + k, viewBox: "0 0 8 8", refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, svg("path", { d: "M0 0L8 4L0 8z", class: "head-" + k })))));
    this.stack = h("div.lay-stack", this.wires, L.layers.map((l, i) => h("section.band" + (l.title === "Ways in" ? ".band-in" : l.title === "The base" ? ".band-base" : ""),
      h("div.band-head", h("b", l.title), h("span", prose(l.say))),
      h("div.band-parts", l.parts.map(id => this.box(this.parts.get(id), rank.get(id)))))));
    fill(this.main,
      h("h1", "Layers"),
      h("p.lead", by ? "How the functions and classes are built on each other: each one sits above everything it uses, so the ones at the bottom use nothing else here."
        : "How the parts of this repository are built on each other: each part sits above everything it uses, so the ones at the bottom use nothing else here."),
      h("p.about", "Arrows point down, at what is used. To learn the code, begin at the base (the numbers give an order) and go up: each part then only uses things you have already seen. To see what it does, begin at the top, where the program is entered. Click a part to light up what it uses and what uses it."),
      L.notes.length > 1 && h("ul.lay-notes", L.notes.slice(1).map(t => h("li", prose(t)))),
      this.stack,
      apart);
    this.seen.disconnect();
    this.seen.observe(this.stack);
    requestAnimationFrame(() => this.wire());
  }

  box(p, n) {
    const real = p.path || p.id, langs = p.langs.map(l => LANG[l] || l).join(", ");
    const cut = p.name.lastIndexOf("/"), folder = cut > 0 ? p.name.slice(0, cut + 1) : "", leaf = p.name.slice(cut + 1);     // the folder on its own small line: a name must not break mid-word
    const sub = p.kind === "folder" ? plural(p.files, "file") : p.lines > 0 ? plural(p.lines, "line") : ROLES[p.role] || "";
    const el = h("button.place-box.lay-box", { type: "button", "data-role": p.role || "logic", "aria-pressed": "false", title: `${real}${p.about ? "\n" + p.about : ""}`, onclick: () => this.cx.go({ v: "layers", lp: this.at === p.id ? null : p.id }, true) },
      h("header", tile(p.role, p.kind === "folder" ? "folder" : p.kind === "class" ? "class" : null), h("b", folder && h("span.lay-dir", folder), leaf), h("span.gap"), h("span.lay-n", { title: "The order to learn it in: the base first" }, n)),
      p.about && h("div.about", prose(p.about)),
      h("footer", h("span", sub), p.doors.length > 0 ? h("span.lay-door", icon("play", 10), "way in") : h("span", langs)));
    el.addEventListener("pointerenter", () => { if (!this.at) this.light(p.id, true); });
    el.addEventListener("pointerleave", () => { if (!this.at) this.light(null); });
    if (p.span) points(el, p.path, p.span);
    this.boxes.set(p.id, el);
    return el;
  }

  /** Draws the arrows again: boxes wrap differently at every width. */
  wire() {
    if (!this.stack || !this.stack.isConnected || !this.stack.offsetParent) return;
    const r0 = this.stack.getBoundingClientRect(), W = this.stack.scrollWidth, H = this.stack.scrollHeight;
    this.wires.setAttribute("width", W);
    this.wires.setAttribute("height", H);
    this.wires.setAttribute("viewBox", `0 0 ${W} ${H}`);
    for (const old of [...this.wires.querySelectorAll("path.wire")]) old.remove();
    this.paths = [];
    for (const e of this.L.edges) {
      const a = this.boxes.get(e.from), b = this.boxes.get(e.to);
      if (!a || !b) continue;
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      const x1 = ra.left + ra.width / 2 - r0.left, x2 = rb.left + rb.width / 2 - r0.left;
      let d;
      if (Math.abs(ra.top - rb.top) < 4) {                       // the same row: parts that use each other, an arc above them
        const y = ra.top - r0.top, lift = Math.min(46, 14 + Math.abs(x2 - x1) / 6);
        d = `M${x1} ${y}C${x1} ${y - lift} ${x2} ${y - lift} ${x2} ${y}`;
      } else {
        const down = rb.top > ra.top, y1 = (down ? ra.bottom : ra.top) - r0.top, y2 = (down ? rb.top : rb.bottom) - r0.top, k = Math.max(18, Math.abs(y2 - y1) / 2);
        d = `M${x1} ${y1}C${x1} ${y1 + (down ? k : -k)} ${x2} ${y2 - (down ? k : -k)} ${x2} ${y2}`;
      }
      const path = svg("path", { d, class: "wire" + (e.loop ? " loop" : ""), "stroke-width": Math.min(3.2, 1 + Math.log2(e.n || 1) * .35), "marker-end": "url(#lay-dim)" });
      path.e = e;
      this.wires.append(path);
      this.paths.push(path);
    }
    this.light(this.at || null, !this.at);
  }

  light(id, hover) {
    for (const [k, el] of this.boxes) {
      const near = id && (k === id || this.L.edges.some(e => (e.from === id && e.to === k) || (e.to === id && e.from === k)));
      el.classList.toggle("dim", !!id && !near);
      el.setAttribute("aria-pressed", String(!hover && k === id));
    }
    for (const p of this.paths || []) {
      const use = id && p.e.from === id, user = id && p.e.to === id;
      p.setAttribute("class", "wire" + (p.e.loop ? " loop" : "") + (use ? " use" : user ? " user" : id ? " off" : ""));
      p.setAttribute("marker-end", `url(#lay-${use ? "use" : user ? "user" : "dim"})`);
      if (use || user) this.wires.append(p);                   // drawn last, so on top
    }
  }

  pick(id) {
    this.at = id && this.parts?.has(id) ? id : null;
    this.light(this.at);
    if (!this.at) { this.foot.hidden = true; return; }
    const p = this.parts.get(this.at), L = this.L, cx = this.cx;
    const uses = L.edges.filter(e => e.from === p.id), by = L.edges.filter(e => e.to === p.id);
    const name = id => this.parts.get(id)?.name || id;
    const row = (e, other) => h("li", h("button.link", { type: "button", onclick: () => cx.go({ v: "layers", lp: other }, true) }, h("code", name(other))),
      e.names.length > 0 && [": ", h("span.soft", e.names.slice(0, 6).join(", ") + (e.more || e.names.length > 6 ? " and more" : ""))], e.loop && h("span.badge", "both ways"));
    const real = p.path || p.id, folder = p.kind === "folder";
    this.foot.hidden = false;
    fill(this.foot, h("div.lay-say",
      h("h3", tile(p.role, folder ? "folder" : p.kind === "class" ? "class" : null), h("span", p.name), h("span.soft.small", { style: { "font-weight": 400 } }, folder ? plural(p.files, "file") : p.lines > 0 ? plural(p.lines, "line") : ""), h("span.gap"),
        folder || cx.parsed.has(real) ? button(folder ? "Open it on the Map" : "Its functions on the Map", () => cx.go({ v: "map", at: real }), { cls: "btn", icon: "folder" }) : null,
        p.span ? button("Read it", () => cx.fn(p.id, p.path, p.span), { cls: "main", icon: "function" }) : !folder && button("Read it", () => cx.show(real, null), { cls: "main", icon: "file" }),
        button("", () => cx.go({ v: "layers", lp: null }, true), { cls: "quiet", icon: "close", title: "Close" })),
      p.about && h("p", prose(p.about)),
      p.doors.length > 0 && h("p", h("b", "A way in. "), p.doors.map((d, i) => [i ? "; " : "", h("button.link", { type: "button", onclick: () => cx.go({ v: "journey", act: d.sid }) }, d.name), " ", h("span.soft", prose(d.why))]), h("span.soft", ". Click one to follow what it does.")),
      h("div.lay-cols", h("div", h("b", uses.length ? `Uses ${plural(uses.length, "part")}` : "Uses nothing else here"), uses.length > 0 && h("ul", uses.map(e => row(e, e.to)))),
        h("div", h("b", by.length ? `Used by ${plural(by.length, "part")}` : "Nothing here uses it"), by.length > 0 && h("ul", by.map(e => row(e, e.from)))))));
  }

  open(p) { p.span ? this.cx.fn(p.id, p.path, p.span) : this.cx.show(p.path || p.id, null); }
}
