// "Features": what the program does, each traced from the screen a person uses to the request it sends (passes/features.py).
// One card per feature, read top to bottom the way a change travels: screen, the code it sets going, the function that
// sends, the address, the tests. Where a step could not be followed, the card says so instead of guessing.
import { h, fill, icon, plural } from "../lib.js";

const words = f => [f.name, f.main, ...f.endpoints.map(e => `${e.url} ${e.path} ${e.fn} ${e.route || ""} ${e.hpath || ""}`), ...f.screens.map(x => x.path), ...f.via.map(v => v.path)].join(" ").toLowerCase();

export class FeaturesView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.features");
    this.el = h("div.view", h("div.scroll", this.main));
    fill(this.main, h("h1", "Features"), h("p.soft", "Tracing each request back to its screen…"));
    this.load();
  }

  show(now) {
    if (now.ft) document.getElementById(`ft-${now.ft}`)?.scrollIntoView({ block: "start" });
  }

  async load() {
    try {
      this.f = await this.cx.p.get("features");
      this.draw();
    } catch (e) {
      fill(this.main, h("h1", "Features"), h("p.soft", `Could not trace the features: ${e.message || e}`));
    }
  }

  at(path, line, label) {
    return h("button.link", { type: "button", title: `${path}${line ? `, line ${line}` : ""}`, onclick: () => this.cx.show(path, line ? [line, 0, line, 999] : null) }, label || (line ? `${path}:${line}` : path));
  }

  spot(s) {  // "path:line" to a link
    const m = /^(.*):(\d+)$/.exec(s || "");
    return m ? this.at(m[1], +m[2]) : s;
  }

  draw() {
    const { features, count, requests } = this.f;
    const own = features.filter(f => !f.outside), outside = features.filter(f => f.outside);
    fill(this.main,
      h("h1", "Features"),
      h("p.lead", `${plural(requests, "request")} in ${plural(count, "feature")}, each traced the way a change travels: screen, code, request, tests.`),
      this.filterBox(),
      h("nav.ft-index", features.map(f => h("button.link", { type: "button", "data-words": words(f), onclick: () => document.getElementById(`ft-${f.id}`)?.scrollIntoView({ behavior: "smooth" }) }, f.name))),
      own.map(f => this.card(f)),
      outside.length > 0 && [h("h2", "Outside services it calls"), outside.map(f => this.card(f))]);
  }

  filterBox() {
    // type a word: only the features whose name, addresses, files or screens hold it stay
    const input = h("input.f-q", { type: "search", placeholder: "Find a feature: a word, an address, a file", "aria-label": "Find a feature" });
    input.addEventListener("input", () => {
      const w = input.value.trim().toLowerCase();
      for (const sec of this.main.querySelectorAll(".ft")) sec.hidden = !!w && !sec.dataset.words.includes(w);
      for (const b of this.main.querySelectorAll(".ft-index button")) b.hidden = !!w && !b.dataset.words.includes(w);
    });
    return h("div.f-box", input);
  }

  card(f) {
    const cx = this.cx;
    const reads = f.nendpoints - f.writes;
    return h("section.ft", { id: `ft-${f.id}`, "data-words": words(f) },
      h("h2", f.name, h("span.soft.small", ` ${plural(f.nendpoints, "address", "addresses")}${f.writes ? `, ${f.writes} change data` : ""}${reads > 0 && f.writes ? `, ${reads} only read` : ""}`)),
      h("ol.ft-road",
        h("li", h("b", "Shown on"), " ",
          f.screens.length ? f.screens.map((s, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => cx.fn(s.sid, s.path, null) }, s.name), h("span.soft.small", ` ${s.path}`)])
            : f.via.some(v => v.shown.length) ? [...new Set(f.via.flatMap(v => v.shown))].map((p, i) => [i ? ", " : "", this.at(p)])
            : f.loose.length ? [f.loose.map((p, i) => [i ? ", " : "", this.at(p)]), h("span.soft.small", " (found through imports, not calls: less exact)")]
            : h("span.soft", "no screen found: a script, a server handler, or code set going in a way that could not be followed")),
        f.via.length > 0 && h("li", h("b", "Set going by"), h("ul", f.via.map(v => h("li",
          v.fn ? h("button.link", { type: "button", onclick: () => cx.fn(v.sid, v.path, [v.line, 0, v.line, 999]) }, v.fn) : this.at(v.path, v.line), " calls ", h("code", v.via), " → ", h("code", v.to),
          h("div.soft.small", this.at(v.path, v.line), v.source && [" · a tool writes this file: edit ", this.spot(v.source)], " · the name is set at ", this.spot(v.set)))))),
        h("li", h("b", "Sends"), h("ul.ft-eps", f.endpoints.map(e => h("li", h("code.ft-m." + e.method.toLowerCase(), e.method), " ", h("code", e.url), " ",
          e.sid ? h("button.link.small", { type: "button", onclick: () => cx.fn(e.sid, e.path, e.line ? [e.line, 0, e.line, 999] : null) }, e.fn || "(top of file)") : null,
          h("span.soft.small", " ", e.path.split("/").pop(), e.line ? `:${e.line}` : ""),
          e.hpath && h("div.small", "answered by ", e.hsid ? h("button.link", { type: "button", onclick: () => this.cx.fn(e.hsid, e.hpath, e.hline ? [e.hline, 0, e.hline, 999] : null) }, e.handler || e.route) : this.at(e.hpath, e.hline), h("span.soft", ` ${e.hpath}:${e.hline}`))))),
          f.nendpoints > f.endpoints.length && h("p.soft.small", `and ${f.nendpoints - f.endpoints.length} more`)),
        h("li", h("b", "Tests"), " ", f.tests.length ? f.tests.map((t, i) => [i ? ", " : "", this.at(t, 0, t.split("/").pop())]) : h("span.warn", "none reach it: write one before changing it"))),
      h("p.ft-start", icon("next", 11), " To change it, start at ", this.at(f.main, 0), ", read who uses the function you change, and run ", f.tests[0] ? h("code", f.tests[0].split("/").pop()) : "the program", " before and after."));
  }
}
