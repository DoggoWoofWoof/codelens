// One variable, followed from function to function: every step that touches it, and how it crosses over.
import { h, fill, tile, choices, into, notice, points, pref, base } from "../lib.js";
import { Graph } from "./graph.js";

const VERB = { argument: "passed along", return: "handed back", http: "sent over the network", request: "sent over the network", store: "kept for later", prop: "given as a prop", field: "kept on the object" };

export class TraceView {
  constructor(cx) {
    this.cx = cx;
    this.bar = h("div.bar");
    this.main = h("div.wrap");
    this.el = h("div.view");
    this.graph = new Graph({ dir: "LR", fit: "all", gap: [22, 90], floor: .62 });
  }

  show(now) {
    if (!now.t || !now.tf) {
      this.key = null;
      fill(this.el, notice("Follow a variable", "Click any variable in the code on the right, then choose Where does it go? or Where does it come from? CodeLens follows it through assignments, into the functions it is passed to, and across web requests."));
      return;
    }
    const key = `${now.tf}|${now.t}|${now.deep || ""}`;
    if (key === this.key) { this.graph.shown(); return; }
    this.key = key;
    const [line, col, back] = now.t.split(".").map(Number), depth = now.deep || pref.get("deep", "3");
    this.full = new Set();
    fill(this.el, this.bar, this.main);
    into(this.main, async mine => {
      const r = await this.cx.p.get("trace", { path: now.tf, line, col, back, depth });
      if (!mine()) return;
      this.r = r;
      if (!this.cx.now.f) this.cx.show(now.tf, [line, col, line, col + r.variable.length], true);
      fill(this.bar, h("h2", { style: { "font-size": "15px" } }, h("code", r.variable)), choices([["0", "Where does it go?"], ["1", "Where does it come from?"]], String(back), k => this.cx.go({ t: `${line}.${col}.${k}` }), "Direction"), h("span.gap"),
        h("label.deep", h("select", { title: "How many functions to follow it through", onchange: e => { pref.set("deep", e.target.value); this.cx.go({ deep: e.target.value }, true); } }, ["1", "2", "3", "5"].map(k => h("option", { value: k, selected: k === String(depth) }, `${k} function${k === "1" ? "" : "s"} deep`)))));
      if (!r.stations.length || r.stations.length === 1 && r.stations[0].steps.length < 2) return notice("It stays where it is", back ? `Nothing before this line decides \`${r.variable}\` as far as CodeLens can tell.` : `Nothing after this line uses \`${r.variable}\` as far as CodeLens can tell.`);
      this.paint();
    }, "Following it…");
  }

  paint(keep) {
    const r = this.r;
    if (!keep) fill(this.main, this.graph.el, h("div.foot", h("div.legend", h("span", "Each box is one function, with only the lines that touch the variable."), h("span", "Read from left to right. Click a line to see it in the code."), r.cut && h("span", `It goes further than this: these are the ${r.stations.length} nearest.`))));
    const label = x => x.label || VERB[x.kind] || x.kind;
    this.graph.draw({
      keep,
      nodes: r.stations.map(st => ({ id: st.id, el: this.station(st), path: st.path, spans: st.steps.map(x => x.span) })),
      edges: r.hops.map(x => ({ from: x.from, to: x.to, label: label(x), tip: `${label(x)}. Click to see where.`, act: x.span ? () => this.cx.show(x.path, x.span) : null })),
    });
  }

  station(st) {
    const all = this.full.has(st.id) || st.steps.length <= 9, steps = all ? st.steps : st.steps.slice(0, 8);
    return h("div.stop-box", h("header", tile(this.cx.roles.get(st.path)), h("b", { title: st.path }, h("button", { type: "button", onclick: () => st.sid ? this.cx.fn(st.sid, st.path, st.steps[0]?.span) : this.cx.show(st.path, st.steps[0]?.span) }, st.sid.endsWith("::") ? base(st.path) : st.name)), h("span", { title: `Here it is called ${st.var}` }, st.var)),
      steps.map(x => points(h("button.tstep" + (x.start ? ".from" : ""), { type: "button", title: x.text, onclick: () => { this.cx.show(st.path, x.span); this.graph.here(st.id, false); } }, h("i", x.span[0]), h("span", x.text)), st.path, x.span)),
      !all && h("button.tmore", { type: "button", onclick: () => { this.full.add(st.id); this.paint(true); } }, `${st.steps.length - 8} more lines`));
  }
}
