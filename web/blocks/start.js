// "Start here": what this repository is, a walk through it in a good order, and a reading list that remembers what you understood.
import { h, fill, icon, tile, button, prose, plural, known, bus, base, dir, ROLES, pref } from "../lib.js";
import { drawGlance, drawRisks, drawPlan } from "./glance.js";

const LANG = { python: "Python", javascript: "JavaScript", typescript: "TypeScript", java: "Java", c: "C" };
const HUES = ["--page", "--route", "--component", "--shapes", "--script", "--logic"];
const GLANCE = "The questions every repository comes down to, answered from its code. Each answer opens the place that shows it.";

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

  /** One question with three answers: a first visit needs a direction, not every picture at once. */
  choose() {
    const cx = this.cx, o = cx.info.overview;
    const input = h("input.f-q", { type: "search", placeholder: "a word, a folder or an address", "aria-label": "What to understand" });
    const go = () => cx.go({ v: "focus", q: input.value.trim() });
    input.addEventListener("keydown", e => e.key === "Enter" && go());
    const started = Object.keys(localStorage).some(k => k.startsWith("cl:course:"));
    return h("section.s-choose", h("h2", "What do you want to do?"),
      h("div.s-ways",
        h("div.s-way", h("h3", icon("search", 14), " Understand one thing"), h("p", "Heard a name and want to know what it is? A short path through just that part, ending with a check."),
          h("div.f-box", input, button("Explain", go, { icon: "next", cls: "main" }))),
        h("div.s-way", h("h3", icon("book", 14), " Learn the whole repository"), h("p", "A course over a few days, in the order a system design course goes, ending with your first contribution."),
          button(started ? "Continue the course" : "Start the course", () => cx.go({ v: "course" }), { icon: "next", cls: "main" })),
        o.has && o.has.requests && h("div.s-way", h("h3", icon("next", 14), " Change a feature"), h("p", "Find the feature: the screen, the code it sets going, the request, the tests, and where to start."),
          button("Pick a feature", () => cx.go({ v: "features" }), { icon: "next", cls: "main" }))));
  }

  show(now) {
    if (this.plan) fill(this.plan, drawPlan(this.cx));          // Practice may have changed what is due since it was drawn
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
      this.choose(),
      h("details.s-more", { open: pref.get("start:more", false), ontoggle: e => pref.set("start:more", e.target.open) }, h("summary", "Everything else about it: answers at a glance, a walk, where it starts, what it is built with"),
      this.glance = h("section.glance", h("h2", "At a glance"), h("p", GLANCE), h("p.soft", "Working out the answers…")),
      this.risks = h("section.g-risks"),
      h("section.g-plan", h("h2", "A good 45 minutes with it"), h("p", "Fluency comes from guessing before you look, following real code, and coming back on later days."), this.plan = h("div", drawPlan(cx))),
      h("section", h("h2", "A walk through it"), h("p", "The stops are in the order that makes the rest easiest to follow. Each one opens the picture that suits it, with its code on the right."),
        this.walk = h("ol.walk", tour.map((t, i) => h("li", h("button.stop", { type: "button", onclick: () => visit(cx, i) }, h("span.no", i + 1), h("b", t.title), h("span.step", t.step), h("span.why", prose(t.why))))))),
      this.ways(),
      o.entries.length > 0 && h("section", h("h2", "Where it starts"), h("p", "Programs run from somewhere. These files are run directly, by a person, a server or a browser."),
        h("ul.rows", o.entries.slice(0, 8).map(e => h("li", h("button.row", { type: "button", onclick: () => cx.show(e.path, null) }, icon("play", 12), h("b", { title: e.path }, e.path), h("span.where", e.why)))))),
      this.list = h("section"),
      o.packages.length > 0 && h("section", h("h2", "What it is built with"), h("p", "Packages it brings in from outside, most used first."), h("ul.packs", o.packages.slice(0, 18).map(p => h("li", h("b", p.name), h("span", [p.about && p.about[0].toUpperCase() + p.about.slice(1) + ". ", `In ${plural(p.files, "file")}.`]))))),
      skipped.length > 0 && h("section", h("h2", "Left out"), h("p", `${plural(skipped.length, "file")} not analysed: `, [...new Set(skipped.map(s => s[1]))].join(", "), ". The file list still opens them."))));
    this.reading();
    this.risks.hidden = true;
    this.answers();
  }

  /** The glance takes longer than the rest of the page on a big repository, so it fills in when it is ready. */
  async answers() {
    const cx = this.cx;
    try {
      const g = await cx.p.get("glance");
      fill(this.glance, h("h2", "At a glance"), h("p", GLANCE), drawGlance(cx, g));
      fill(this.risks, h("h2", "Read these line by line"), h("p", "When code changes here, read every line of the change, yours or an agent's: a mistake costs most in these places. Elsewhere, the tests and how it behaves are enough."), drawRisks(cx, g));
      this.risks.hidden = false;
    } catch (e) {
      fill(this.glance, h("h2", "At a glance"), h("p.soft", `These answers could not be worked out: ${e.message || e}`));
    }
  }

  /** Where each kind of picture lives, so nobody has to find the tabs by chance. Each card opens its view. */
  ways() {
    const cx = this.cx, { overview: o, tour } = cx.info, has = o.has || {};
    const fn = tour.find(t => t.view === "function" && t.sid && t.step !== "Browser to server") || tour.find(t => t.view === "function" && t.sid);
    const card = (ic, title, text, act, label) => h("li", h("button.way", { type: "button", onclick: act }, h("span.way-top", icon(ic, 14), h("b", title)), h("span.way-text", prose(text)), h("span.way-go", label, " ", icon("next", 10))));
    return h("section", h("h2", "Ways to look at it"), h("p", "The same code, drawn in different ways. Every picture is linked to the code: click a box, a step or a line and the code on the right shows the exact place."),
      h("ul.ways",
        card("next", "Learn it in order", "Begin where the program begins and follow it: each function is met at the moment something needs it, with the line that needs it, and each new file says why its functions sit together. The best first read.", () => cx.go({ v: "order", from: null }), "Follow the program"),
        card("flow", "Layers", "How it is built: the parts stacked so each uses only the parts below it, the base at the bottom and the ways in on top. Begin at the base to learn it, at the top to see what it does.", () => cx.go({ v: "layers" }), "See the layers"),
        card("play", "Follow one action", "Pick something the program does, a page opening, a web address, a command, and see every function it passes through, in order, across files and languages.", () => cx.go({ v: "journey" }), "Follow an action"),
        has.entities && card("class", "Data & State", "The models, structs and classes that hold state: their fields, where they are made, and every method or caller that changes or reads them.", () => cx.go({ v: "entities" }), "Explore state"),
        card("folder", "Map", "The folders and files as boxes, with arrows from each to what it uses. Click a box to step inside it; inside a file, the boxes are its functions.", () => cx.go({ v: "map", at: null }), "Open the map"),
        fn && card("function", "One function", "Six ways to read one function. `In short`: what it does, in order, and what it needs and changes. `Steps`: a flowchart you can walk through one step at a time. `Walk it`: follow it line by line with example inputs you type, stand-ins for what comes from outside, and guesses you can flip. `Data`: which value feeds which step. `Links`: a graph of who calls it and what it calls. `In Python`: the same steps written in Python.", () => cx.fn(fn.sid, fn.path, fn.span), `Try it on ${fn.title}`),
        card("search", "Follow a name", "Pick a variable and see every place it is set and read, across files.", () => cx.go({ v: "variable" }), "Follow a variable"),
        has.screens && card("screen", "Screens", "The pages this code draws, shown from the code itself, which is never run. Click a part of the page to see the code that makes it.", () => cx.go({ v: "screens" }), "See the screens"),
        has.models && card("model", "Networks", "Machine-learning models drawn layer by layer, with the shape of the data between layers.", () => cx.go({ v: "models" }), "See the networks"),
        has.routes && card("route", "Addresses", "Every web address the server answers, and the function that answers it.", () => cx.go({ v: "routes" }), "See the addresses"),
        card("check", "Practice", "Guess first, then look: ten questions at a time about who calls what, where things live and how the parts fit, each answer with the line that proves it.", () => cx.go({ v: "practice" }), "Practise"),
        card("eye", "Check a change", "Paste a patch, pull request `.diff`, or check local git history guess-first: which parts it touches, which need a line-by-line read, who depends on them, and which tests reach them.", () => cx.go({ v: "change" }), "Check a change"),
        card("search", "Find anything", "Press Ctrl K (or Search at the top) to jump to any function, file or piece of text.", () => cx.search(), "Search")));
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
