// The map: folders, then files, then the functions in one file, and who uses whom at each level.
import { h, fill, icon, tile, button, into, plural, base, ROLES, KIND, notice, points, prose } from "../lib.js";
import { Graph } from "./graph.js";

const VERB = { call: "calls", new: "creates", render: "draws", ref: "mentions", http: "sends a request to", base: "builds on" };

export class MapView {
  constructor(cx) {
    this.cx = cx;
    this.way = h("nav.path", { "aria-label": "Where on the map" });
    this.tests = h("label.badge", h("input", { type: "checkbox", onchange: e => cx.go({ tests: e.target.checked ? "1" : null }) }), "Tests too");
    this.main = h("div.wrap");
    this.foot = h("div.foot", { hidden: true });
    this.el = h("div.view", h("div.bar", this.way, h("span.gap"), this.tests), this.main, this.foot);
    this.graph = new Graph({ dir: "best", fit: "all", gap: [22, 56], floor: .6, grid: true });
  }

  show(now) {
    const key = `${now.at ?? "?"}|${now.tests || ""}`;
    this.tests.firstChild.checked = !!now.tests;
    if (key === this.key) { this.graph.shown(); return; }
    this.key = key;
    this.foot.hidden = true;
    into(this.main, async mine => {
      const first = now.at == null, m = await this.cx.p.get("map", { at: now.at || "", first: first ? 1 : 0, tests: now.tests ? 1 : 0 });
      if (!mine()) return;
      this.m = m;
      this.trail(m);
      if (!m.nodes.length) return notice("Nothing to draw here", "No file in this place holds code that CodeLens can read. The file list on the left still opens everything.");
      const joined = new Set(m.edges.flatMap(e => [e.from, e.to])), lone = m.nodes.filter(n => !joined.has(n.id)), on = m.nodes.filter(n => joined.has(n.id));
      const few = !on.length && lone.length <= 12, ns = few ? lone : on;
      if (ns.length) fill(this.main, this.graph.el, !few && lone.length > 0 && this.strip(lone, m)); else fill(this.main, h("div.scroll", this.strip(lone, m)));
      if (ns.length) this.graph.draw({ nodes: ns.map(n => ({ id: n.id, el: this.boxOf(n), group: n.group || null, path: n.span ? n.path : null, span: n.span })), edges: m.edges.map(e => this.edge(e)), groups: this.frames(m, ns) });
      fill(this.foot, this.legend(m));
      this.foot.hidden = false;
    }, "Drawing the map…");
  }

  /** Folders drawn open: a frame around their boxes, named at the top. Only frames with a box in them are drawn. */
  frames(m, ns) {
    const fs = m.frames || [], live = new Set();
    for (const n of ns) for (let f = fs.find(x => x.id === n.group); f && !live.has(f.id); f = fs.find(x => x.id === f.parent)) live.add(f.id);
    return fs.filter(f => live.has(f.id)).map(f => ({ id: f.id, parent: f.parent || null, label: f.name + "/", icon: "folder",
      title: `${f.path}: ${plural(f.files, "file")}, ${plural(f.lines, "line")}.${f.about ? " " + f.about : ""} Click to see only this folder.`, act: () => this.cx.go({ v: "map", at: f.path }) }));
  }

  trail(m) {
    const parts = m.folder ? m.folder.split("/") : [], go = at => this.cx.go({ v: "map", at });
    fill(this.way, h("button", { type: "button", onclick: () => go("") }, this.cx.info.overview.name), parts.map((p, i) => [icon("next", 10), h("button", { type: "button", onclick: () => go(parts.slice(0, i + 1).join("/")) }, p)]));
  }

  boxOf(n) {
    const out = n.kind === "outside", real = this.m.level === "file" ? n.path : n.id.replace(/^\.\.\//, "");
    const sub = out ? (this.m.level === "file" ? n.about : n.role ? ROLES[n.role] : "Elsewhere") : n.kind === "folder" ? plural(n.files, "file") : this.m.level === "file" ? KIND[n.kind] || n.kind : ROLES[n.role] || "File";
    const el = h("button.place-box" + (out ? ".outside.small" : "") + (this.m.level === "file" && !out ? ".small" : ""), { type: "button", "data-role": n.role || "config", title: real, onclick: () => this.pick(n, real) },
      h("header", tile(n.role, n.kind === "folder" ? "folder" : n.kind === "class" ? "class" : null), h("b", out ? base(n.name) : n.name), n.kind === "folder" && [h("span.gap"), icon("next", 11)]),
      n.about && !out && h("div.about", n.about),
      h("footer", h("span", sub), n.lines > 0 && h("span.num", plural(n.lines, "line"))));
    if (n.span) points(el, n.path, n.span);
    el.addEventListener("dblclick", () => { if (n.kind === "file") this.cx.go({ v: "map", at: n.id }); });
    return el;
  }

  edge(e) {
    const a = this.name(e.from), b = this.name(e.to), names = e.names || [];
    const words = this.m.level === "file" ? `${a} ${VERB[e.kind] || "uses"} ${b}` : `${a} uses ${b}: ${names.filter(x => x !== "default").slice(0, 8).join(", ") || plural(e.n, "link")}${e.more ? ` and ${e.more} more` : ""}`;
    return { from: e.from, to: e.to, guess: e.conf === 0, w: Math.min(4, 1.2 + Math.log2(e.n || 1) * .5), tip: words, act: () => { if (e.span) this.cx.show(e.path, e.span); this.say(h("p", { style: { color: "var(--ink)" } }, words + ".")); } };
  }

  name(id) { const n = this.m.nodes.find(x => x.id === id); return n ? base(n.name) : base(id); }

  pick(n, real) {
    const m = this.m;
    if (n.kind === "folder") { this.cx.go({ v: "map", at: n.id }); return; }
    this.graph.here(n.id, false);
    this.cx.show(real, n.span || null);
    const uses = m.edges.filter(e => e.from === n.id).map(e => e.to), by = m.edges.filter(e => e.to === n.id).map(e => e.from);
    const list = (word, ids) => ids.length > 0 && h("p", word, ids.slice(0, 8).map((id, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => { const x = m.nodes.find(y => y.id === id); x.kind === "folder" ? this.graph.here(id) : this.pick(x, m.level === "file" ? x.path : x.id.replace(/^\.\.\//, "")); } }, this.name(id))]), ids.length > 8 && ` and ${ids.length - 8} more`);
    const deep = m.level === "folder" && this.cx.parsed.has(real), fn = m.level === "file" && n.sid;
    this.say(h("h3", tile(n.role, n.kind), base(n.name), h("span.soft.small", { style: { "font-weight": 400 } }, m.level === "file" && n.kind !== "outside" ? KIND[n.kind] || n.kind : real), h("span.gap"),
      deep && button("Look inside", () => this.cx.go({ v: "map", at: real }), { cls: "main", icon: "flow" }), fn && button("See inside", () => this.cx.fn(n.sid, n.path, n.span), { cls: "main", icon: n.kind === "class" ? "class" : "function" }),
      m.level === "file" && n.kind === "outside" && button("Show that file on the map", () => this.cx.go({ v: "map", at: real }), { cls: "btn" })),
      n.about && h("p", prose(n.about)), list("Uses ", uses), list("Used by ", by));
  }

  say(...x) { this.foot.hidden = false; fill(this.foot, x); }

  legend(m) {
    const roles = [...new Set(m.nodes.map(n => n.role).filter(Boolean))].sort((a, b) => Object.keys(ROLES).indexOf(a) - Object.keys(ROLES).indexOf(b));
    return h("div.legend", roles.map(r => h("span", tile(r), ROLES[r] || r)), m.edges.length > 0 && h("span", h("i.dash"), "an arrow points at what is used"), m.edges.some(e => e.conf === 0) && h("span", h("i.dash.guess"), "a guess"), h("span.gap"), (m.frames || []).length > 0 && h("span", "A frame is a folder drawn open, with its files inside."), h("span", m.level === "folder" ? "Click a folder or a frame's name to go in, a file to read it." : "Click a function to read it."));
  }

  strip(list, m) {
    return h("div.strip", h("h3", m.level === "file" ? "Not linked to the others" : "Not linked to anything here"), h("ul", list.slice(0, 80).map(n => {
      const real = m.level === "file" ? n.path : n.id, b = h("button.chip", { type: "button", title: n.about || real, onclick: () => this.pick(n, real) }, tile(n.role, n.kind), h("span", n.name), h("span.n", n.kind === "folder" ? plural(n.files, "file") : plural(n.lines, "line")));
      return h("li", n.span ? points(b, n.path, n.span) : b);
    })), list.length > 80 && h("p.soft", `and ${list.length - 80} more`));
  }
}
