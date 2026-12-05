// The code panel. Every picture points here, and every line here can point back at a picture.
import { h, add, fill, icon, tile, button, engine, bus, known, base, dir, plural, into, prose, KIND, covers, notice, points } from "../lib.js";

const CHUNK = 80, ROW = 20, TAB = 4, TOP = 8;
const PROSE = /\.(md|mdx|markdown|txt|rst)$|(^|\/)(readme|license|changelog)$/i;                     // read like a page, so long lines wrap
const len = t => /[\ud800-\udfff]/.test(t) ? [...t].length : t.length;          // the server counts characters, the browser counts halves of emoji

const HOW = { call: "calls", new: "creates", render: "draws", ref: "mentions", http: "sends a request to", base: "builds on", import: "brings in" };
const NAME_KIND = { param: "A parameter: the caller decides its value.", local: "A variable of its own function.", global: "A variable of the whole file.", import: "Brought in from another place.", function: "The name of a function.", class: "The name of a class.", external: "Comes from the language or the surroundings." };

export class Reader {
  constructor(cx) {
    this.cx = cx;
    this.path = null;
    this.data = null;
    this.crumb = h("div.crumb");
    this.outline = h("select.outline", { title: "Jump to a function in this file", "aria-label": "Jump to a function in this file", onchange: () => this.jump() });
    this.over = button("", () => cx.go({ v: "map", at: this.path }), { cls: "quiet", icon: "flow", title: "Show this file on the map" });
    this.note = h("div.page-note", { hidden: true });
    this.lines = h("div.lines");
    this.ink = h("div.ink");
    this.css = h("style");
    this.body = h("div.body", this.ink, this.lines);
    this.box = h("div.code", { tabindex: "0", "aria-label": "Code" }, this.body);
    this.card = h("div.card", { hidden: true, "aria-live": "polite" });
    this.el = h("aside.reader", { "aria-label": "Code" }, h("div.bar", this.crumb, this.outline, this.over), this.note, this.box, this.css, this.card);
    this.see = new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting) this.draw(e.target); }, { root: this.box, rootMargin: "900px 0px" });
    this.box.addEventListener("click", e => this.click(e));
    this.box.addEventListener("pointermove", e => this.hover(e));
    this.box.addEventListener("pointerleave", () => { this.last = 0; bus.emit("at", null); });
    this.box.addEventListener("keydown", e => { if (e.key === "Escape") this.forget(); });
    bus.on("mark", m => this.tint(m));
    bus.on("known", () => this.marks());
  }

  /** Show a file; with a span, sweep the highlighter over it. */
  async open(path, span, opt = {}) {
    this.want = { path, span };
    if (path !== this.path) {
      const turn = this.turn = (this.turn || 0) + 1;
      let d;
      try { d = await this.cx.p.get("file", { path }); } catch (e) {
        if (turn === this.turn) { this.reset(path); fill(this.lines, notice("This file could not be opened", e.message)); }
        return;
      }
      if (turn !== this.turn) return;
      this.reset(path);
      this.data = d;
      this.fillIn(d);
      this.box.scrollTop = 0;
      this.box.scrollLeft = 0;
    }
    if (span) this.spot(span, opt); else this.clearSpot();
  }

  reset(path) {
    this.path = path; this.data = null; this.texts = [];
    this.see.disconnect();
    this.forget();
    this.clearSpot();
    fill(this.lines); fill(this.outline); this.ink.replaceChildren();
    this.outline.hidden = this.over.hidden = true;
    const d = dir(path);
    fill(this.crumb, d && h("span.dirs", { title: path }, "⁦" + d + "/⁩"), h("b", base(path)));
    this.note.hidden = true;
  }

  fillIn(d) {
    const role = this.cx.roles.get(d.path);
    if (role) this.crumb.prepend(tile(role), " ");
    if (d.note) { this.note.hidden = false; fill(this.note, d.note); }
    if (d.kind === "picture") {
      const img = h("img", { alt: d.path });
      fill(this.lines, h("div.picture", img));
      engine.picture(this.cx.p.id, d.path).then(u => { img.src = u; }, e => fill(this.note, e.message));
      return;
    }
    if (!d.lines.length) return;
    this.defs = new Map();
    for (const s of d.symbols) this.defs.set(s.at[0], s);
    if (d.symbols.length) {
      const byId = new Map(d.symbols.map(s => [s.sid, s]));
      const depth = s => { let n = 0; while ((s = byId.get(s.up))) n++; return n; };
      fill(this.outline, h("option", { value: "" }, plural(d.symbols.length, "function") + " here"), d.symbols.map((s, i) => h("option", { value: String(i) }, "  ".repeat(depth(s)) + s.name)));
      this.outline.hidden = false;
    }
    this.over.hidden = !this.cx.parsed.has(d.path);
    this.page = PROSE.test(d.path) && d.lines.length < 3000;
    this.box.classList.toggle("text", this.page);
    for (let i = 0; i < d.lines.length; i += CHUNK) {
      const n = Math.min(CHUNK, d.lines.length - i), c = h("div.chunk", this.page ? {} : { style: { height: n * ROW + "px" } });
      c.from = i;
      this.lines.append(c);
      this.page ? this.draw(c) : this.see.observe(c);
    }
  }

  jump() {
    const s = this.data.symbols[+this.outline.value];
    this.outline.value = "";
    if (s) this.cx.show(this.path, s.span);
  }

  text(i) {                                                   // line i, counting from 0, as plain text
    return this.texts[i] ??= (this.data.lines[i] || []).map(t => typeof t === "string" ? t : t[0]).join("");
  }

  draw(chunk) {
    this.see.unobserve(chunk);
    if (chunk.done || !this.data) return;
    chunk.done = true;
    const { lines, links } = this.data, frag = document.createDocumentFragment();
    for (let i = chunk.from; i < Math.min(chunk.from + CHUNK, lines.length); i++) {
      const row = h("span.ln", { "data-n": String(i + 1) });
      let col = 0;
      for (const t of lines[i]) {
        if (typeof t === "string") { row.append(t); col += len(t); continue; }
        const e = document.createElement("span"), l = links[`${i + 1}:${col}`];
        e.className = t[1];
        e.textContent = t[0];
        if (t[2] != null) e.dataset.b = t[2];
        if (l) { e.dataset.l = l[1]; e.dataset.at = `${i + 1}:${col}`; }
        row.append(e);
        col += len(t[0]);
      }
      const s = this.defs?.get(i + 1);
      if (s) row.append(this.defMark(s));
      frag.append(row);
    }
    chunk.append(frag);
  }

  defMark(s) {
    const b = button("", e => { e.stopPropagation(); this.cx.fn(s.sid, this.path, s.span); }, { icon: known.has(s.hash) ? "check" : s.kind === "class" ? "class" : s.kind === "component" ? "component" : "function", title: `See inside ${s.name}`, cls: "def" });
    if (known.has(s.hash)) b.classList.add("done");
    b.sym = s;
    return b;
  }

  marks() { for (const b of this.lines.querySelectorAll("button.def")) b.replaceWith(this.defMark(b.sym)); }

  // ---------------------------------------------------------------- the highlighter

  wide() {                                                    // how wide one character is; asked again when the zoom changes
    if (this.cw && this.ratio === devicePixelRatio) return this.cw;
    const m = h("span", { style: { position: "absolute", visibility: "hidden", "white-space": "pre" } }, "0".repeat(200));
    this.body.append(m);
    this.cw = m.getBoundingClientRect().width / 200;
    this.ratio = devicePixelRatio;
    m.remove();
    return this.cw;
  }

  x(line, col) {                                              // where a column is drawn, with tabs as wide as they look
    const t = this.text(line - 1);
    if (!t.includes("\t")) return Math.min(col, t.length);
    let x = 0;
    for (let i = 0; i < Math.min(col, t.length); i++) x = t[i] === "\t" ? x + TAB - x % TAB : x + 1;
    return x;
  }

  strokes(span) {
    const [a, c0, b, c1] = span, w = this.wide(), out = [], last = Math.min(b, this.data.lines.length);
    const one = (l, x0, x1) => { if (x1 > x0) out.push(h("i", { style: { top: (l - 1) * ROW + "px", left: x0 * w - 1 + "px", width: (x1 - x0) * w + 2 + "px", "animation-delay": Math.min(out.length, 8) * 22 + "ms" } })); };
    if (last - a > 60) {                                      // a whole long function: its first line, and a margin line down its side
      one(a, this.x(a, c0), this.x(a, 1e9));
      out.push(h("i", { style: { top: (a - 1) * ROW + "px", left: "-8px", width: "3px", height: (last - a + 1) * ROW + "px", animation: "none", background: "var(--mark-edge)" } }));
      return out;
    }
    for (let l = a; l <= last; l++) {
      const t = this.text(l - 1), lead = t.length - t.trimStart().length;
      one(l, this.x(l, l === a ? c0 : lead), this.x(l, l === b ? c1 : 1e9));
    }
    return out;
  }

  spot(span, { quiet } = {}) {
    if (!this.data?.lines.length) return;
    this.clearSpot();
    this.span = span;
    if (this.page) {                                         // a page of text wraps, so its lines have no fixed place: mark the lines themselves
      const rows = [...this.lines.querySelectorAll(".ln")].slice(span[0] - 1, span[2]);
      for (const r of rows) r.classList.add("lit");
      if (!quiet) rows[0]?.scrollIntoView({ block: "nearest" });
      return;
    }
    const el = h("div.spot", this.strokes(span));
    this.ink.append(el);
    const top = (span[0] - 1) * ROW + TOP, bottom = span[2] * ROW + TOP, box = this.box;
    if (quiet || top >= box.scrollTop && Math.min(bottom, top + box.clientHeight * .6) <= box.scrollTop + box.clientHeight - 10) return;
    box.scrollTop = Math.max(0, top - (bottom - top > box.clientHeight * .7 ? 50 : box.clientHeight * .28));
    const right = this.x(span[0], span[3]) * this.wide() + 90;
    if (right < box.clientWidth) box.scrollLeft = 0;
  }

  clearSpot() { this.ink.querySelector(".spot")?.remove(); for (const r of this.lines.querySelectorAll(".ln.lit")) r.classList.remove("lit"); this.span = null; }

  tint(m) {
    this.ink.querySelector(".tint")?.remove();
    if (!m || m.path !== this.path || !this.data?.lines.length || this.page) return;
    this.ink.prepend(h("div.tint", m.spans.filter(Boolean).slice(0, 40).map(s => this.strokes(s))));
  }

  // ------------------------------------------------------------------ pointing at it

  place(e) {
    const row = e.target.closest?.(".ln");
    return row ? { path: this.path, line: +row.dataset.n, row } : null;
  }

  hover(e) {
    const p = this.place(e);
    if (!p || p.line === this.last) return;
    this.last = p.line;
    bus.emit("at", p);
  }

  click(e) {
    if (String(getSelection()) && !getSelection().isCollapsed) return;       // selecting text to copy it is not a question
    const p = this.place(e);
    if (!p) return;
    const el = e.target, b = el.dataset?.b, at = el.dataset?.at;
    bus.emit("at", { ...p, pick: true });
    if (at && (e.ctrlKey || e.metaKey)) { this.follow(this.data.links[at][0]); return; }
    if (b == null && !at) { this.forget(); return; }
    let col = 0;
    for (let n = el.previousSibling; n; n = n.previousSibling) col += len(n.textContent);
    this.about(b, at, p.line, col, el.textContent);
  }

  async follow(sid) {
    const s = await this.cx.p.get("symbol", { sid });
    this.cx.show(s.path, s.at);
  }

  forget() { this.css.textContent = ""; this.card.hidden = true; this.card.replaceChildren(); }

  uses(b) {
    const out = [];
    this.data.lines.forEach((ts, i) => { if (ts.some(t => t[2] === b && typeof t !== "string")) out.push(i + 1); });
    return out;
  }

  about(b, at, line, col, word) {
    this.forget();
    if (b != null) this.css.textContent = `.code [data-b="${+b}"]{background:var(--mark);color:var(--ink)}`;
    this.card.hidden = false;
    const link = at && this.data.links[at], parts = h("div");
    const x = button("", () => this.forget(), { icon: "close", title: "Close", cls: "quiet" });
    fill(this.card, parts);
    if (b != null) parts.append(this.variable(+b, line, col, word, !link && x));
    if (link) {
      const slot = h("div");
      if (b != null) slot.style.marginBottom = "10px";
      parts.prepend(slot);
      into(slot, async () => this.target(await this.cx.p.get("symbol", { sid: link[0] }), link, x), "Looking it up…");
    }
  }

  target(s, [sid, conf, kind], close) {
    const where = s.path === this.path ? `on line ${s.span[0]} of this file` : `in ${s.path}, line ${s.span[0]}`;
    return [
      h("header", tile(s.role, s.kind), h("h3", s.name), h("span.soft", `${KIND[s.kind] || s.kind} ${where}`), h("span.gap"), close),
      h("p", prose(s.say || s.doc)),
      conf === 0 && h("p.soft", "A guess: the name fits, but nothing in the code proves it is this one."),
      conf === 1 && h("p.soft", "Worked out from how it is used, not written down in the code."),
      h("div.acts", button("Go to its code", () => this.cx.show(s.path, s.at), { cls: "btn", icon: "next" }),
        s.kind === "variable" && [button("Where does it go?", () => this.cx.go({ v: "variable", t: `${s.at[0]}.${s.at[1]}.0`, tf: s.path }), { cls: "btn", icon: "next" }), button("Where does it come from?", () => this.cx.go({ v: "variable", t: `${s.at[0]}.${s.at[1]}.1`, tf: s.path }), { cls: "btn", icon: "back" })],
        s.kind !== "variable" && button("See inside", () => this.cx.fn(s.sid, s.path, s.span), { cls: "btn", icon: s.kind === "class" ? "class" : "function" }),
        h("span.soft.small", { style: { "align-self": "center" } }, `This place ${HOW[kind] || "uses"} it. Ctrl+click jumps straight there.`)),
    ];
  }

  variable(b, line, col, word, close) {
    const [name, kind, , , from] = this.data.names[b] || [word, "local", 0, 0, ""], at = this.uses(b);
    const spanOf = l => { let c = 0; for (const t of this.data.lines[l - 1]) { const n = len(typeof t === "string" ? t : t[0]); if (typeof t !== "string" && t[2] === b) return [l, c, l, c + n]; c += n; } return [l, 0, l, 999]; };
    const can = !["function", "class", "external"].includes(kind) && this.cx.parsed.has(this.path);
    const go = back => this.cx.go({ v: "variable", t: `${line}.${col}.${back}`, tf: this.path });
    return h("div",
      h("header", icon("flow"), h("h3", name), h("span.soft", from ? `Comes from the package ${from}.` : NAME_KIND[kind] || ""), h("span.gap"), close),
      h("div.places", h("span.soft.small", `In this file on ${at.length === 1 ? "line" : plural(at.length, "line") + ":"}`), at.slice(0, 40).map(l => points(h("button.place", { type: "button", onclick: () => this.cx.show(this.path, spanOf(l)) }, l), this.path, spanOf(l))), at.length > 40 && h("span.soft.small", `and ${at.length - 40} more`)),
      can && kind !== "import" && h("div.acts", button("Where does it go?", () => go(0), { cls: "btn", icon: "next" }), button("Where does it come from?", () => go(1), { cls: "btn", icon: "back" })));
  }

  /** The innermost function around a line, for "what am I looking at". */
  around(line) {
    let best = null;
    for (const s of this.data?.symbols || []) if (covers(s.span, line) && (!best || s.span[2] - s.span[0] <= best.span[2] - best.span[0])) best = s;
    return best;
  }
}
