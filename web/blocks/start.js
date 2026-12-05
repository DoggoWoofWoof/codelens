// "Start here": what this repository is, a walk through it in a good order, and a reading list that remembers what you understood.
import { h, fill, icon, tile, button, prose, plural, known, bus, base, dir, ROLES } from "../lib.js";

const LANG = { python: "Python", javascript: "JavaScript", typescript: "TypeScript", java: "Java", c: "C" };
const HUES = ["--page", "--route", "--component", "--shapes", "--script", "--logic"];

/** Opens one stop of the tour in the view that shows it best. */
export function visit(cx, i) {
  const t = cx.info.tour[i];
  if (!t) return;
  const place = { g: String(i), f: t.path || null, l: t.span ? t.span.join(".") : null };
  if (t.view === "function" && t.sid) cx.go({ ...place, v: "function", s: t.sid, tab: null });
  else if (t.view === "models" && t.sid) cx.go({ ...place, v: "models", m: t.sid });
  else if (t.view === "screens") cx.go({ ...place, v: "screens", pg: t.sid || null });
  else if (t.path && cx.parsed.has(t.path)) cx.go({ ...place, v: "map", at: t.path });
  else cx.go({ ...place, v: "start" });
}

export class StartView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text");
    this.el = h("div.view", h("div.scroll", this.main));
    bus.on("known", () => this.reading());
    this.draw();
  }

  show(now) {
    const g = now.g != null ? +now.g : -1;
    [...this.walk.children].forEach((li, i) => li.classList.toggle("now", i === g));
  }

  draw() {
    const cx = this.cx, { overview: o, tour } = cx.info, c = o.counts;
    const many = o.languages.slice(0, 6), rest = o.languages.slice(6).reduce((a, l) => a + l.share, 0), hue = i => `var(${HUES[i]})`;
    const bar = many.length > 1 && [h("div.langs", { "aria-hidden": "true" }, many.map((l, i) => h("i", { style: { flex: l.share, background: hue(i) }, title: l.name })), rest > 0 && h("i", { style: { flex: rest, background: "var(--config)" } })),
      h("div.lang-key", many.map((l, i) => h("span", h("i", { style: { background: hue(i) } }), `${LANG[l.name] || l.name} ${l.share >= .995 ? 100 : Math.max(1, Math.round(l.share * 100))}%`)), rest > 0 && h("span", h("i", { style: { background: "var(--config)" } }), "Others"))];
    const skipped = Object.entries(o.skipped || {});
    fill(this.main,
      h("h1", o.name), h("p.lead", prose(o.summary)), o.about && o.about !== o.summary && h("p.about", prose(o.about)),
      h("div.facts", h("span", h("b", c.parsed.toLocaleString()), ` of ${plural(c.files, "file")} read as code`), h("span", h("b", c.lines.toLocaleString()), " lines"), h("span", h("b", c.functions.toLocaleString()), " functions"), c.classes > 0 && h("span", h("b", c.classes.toLocaleString()), " classes"), h("span", h("b", c.links.toLocaleString()), " links between them", c.guesses > 0 && `, ${c.guesses.toLocaleString()} of them guesses`)),
      bar,
      h("section", h("h2", "A walk through it"), h("p", "The stops are in the order that makes the rest easiest to follow. Each one opens the picture that suits it, with its code on the right."),
        this.walk = h("ol.walk", tour.map((t, i) => h("li", h("button.stop", { type: "button", onclick: () => visit(cx, i) }, h("span.no", i + 1), h("b", t.title), h("span.step", t.step), h("span.why", prose(t.why))))))),
      o.entries.length > 0 && h("section", h("h2", "Where it starts"), h("p", "Programs run from somewhere. These files are run directly, by a person, a server or a browser."),
        h("ul.rows", o.entries.slice(0, 8).map(e => h("li", h("button.row", { type: "button", onclick: () => cx.show(e.path, null) }, icon("play", 12), h("b", { title: e.path }, e.path), h("span.where", e.why)))))),
      this.list = h("section"),
      o.packages.length > 0 && h("section", h("h2", "What it is built with"), h("p", "Packages it brings in from outside, most used first."), h("ul.packs", o.packages.slice(0, 18).map(p => h("li", h("b", p.name), h("span", [p.about && p.about[0].toUpperCase() + p.about.slice(1) + ". ", `In ${plural(p.files, "file")}.`]))))),
      skipped.length > 0 && h("section", h("h2", "Left out"), h("p", `${plural(skipped.length, "file")} not analysed: `, [...new Set(skipped.map(s => s[1]))].join(", "), ". The file list still opens them.")));
    this.reading();
  }

  reading() {
    const cx = this.cx, rows = cx.info.reading, done = rows.filter(r => known.has(r.hash)).length;
    if (!rows.length) return;
    fill(this.list, h("h2", "What to read, and in which order"), h("p", "Files that others lean on come first, so each one only uses things you have already seen. Tick a file once you could explain it to somebody."),
      h("div.small.soft.num", `${done} of ${rows.length} understood`), h("div.meter", h("i", { style: { width: 100 * done / rows.length + "%" } })),
      h("ul.read-list", rows.map(r => h("li" + (known.has(r.hash) ? ".done" : ""), h("input", { type: "checkbox", checked: known.has(r.hash), "aria-label": `I understand ${r.path}`, onchange: () => known.toggle(r.hash) }), tile(r.role),
        h("button.what", { type: "button", title: `${ROLES[r.role] || ""}: ${r.path}`, onclick: () => cx.go({ v: "map", at: r.path, f: r.path, l: null }) }, h("b", base(r.path)), " ", h("span.soft.small", r.names.length ? r.names.slice(0, 4).join(", ") + (r.more ? ` and ${r.more} more` : "") : dir(r.path))), h("span.n", plural(r.lines, "line"), r.uses > 0 && `, used by ${r.uses}`)))));
  }
}

/** The bar that stays on top while walking the tour. */
export function guide(cx, i) {
  const tour = cx.info.tour, t = tour[i];
  if (!t) return null;
  return h("div.guide", button("", () => visit(cx, i - 1), { icon: "back", title: "The stop before", cls: "btn", off: i === 0 }), h("div", h("b", `${i + 1} of ${tour.length}: ${t.title}`), h("p", prose(t.why))),
    i + 1 < tour.length ? button("Next stop", () => visit(cx, i + 1), { icon: "next", cls: "main" }) : button("To the reading list", () => cx.go({ v: "start", g: null }), { icon: "book", cls: "main" }), button("", () => cx.go({ g: null }, true), { icon: "close", title: "Leave the walk", cls: "quiet" }));
}
