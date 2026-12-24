// Actions: follow one thing the program does, end to end. Pick a way in (a page opening, a web address, a command) and see
// every function it passes through, in the order the code does it, across files and languages, each under the step that sets
// it to work. A function handed to a button or a timer runs later, so it is its own action, one click away.
// "Guess as you go" hides each step until the reader has guessed it: predicting, then checking, is what makes a road stay.
import { h, fill, icon, tile, button, into, plural, prose, points, base } from "../lib.js";

const HOW = { call: "called", new: "made with `new`", http: "asked for over the network", render: "drawn", ref: "handed over", script: "loaded by the page", mount: "run by React" };
const FEW = 28;                 // rows shown at first: enough for the shape of the action, few enough to read

export class JourneyView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.journey-text");
    this.el = h("div.view", h("div.scroll", this.main));
  }

  show(now) {
    const act = now.act || "";
    if (this.J && this.act === act) return;
    this.act = act;
    into(this.main, async () => {
      this.J = await this.cx.p.get("journey", act ? { from: act } : {});
      this.layers = await this.cx.p.get("layers").catch(() => null);
      this.shape();
      this.some = !!this.J.journey && this.visible().length < this.J.journey.steps.length;     // a button to open every step only when some are closed at first
      this.guess = null;
      this.draw();
    }, "Following it through the code…");
  }

  /** Which rows hold others, and how deep to open at first. */
  shape() {
    const st = this.J.journey?.steps || [];
    this.end = st.map((s, i) => { let j = i + 1; while (j < st.length && st[j].depth > s.depth) j++; return j; });
    let level = 1;
    for (let l = 1; l <= 12; l++) if (st.filter(s => s.depth <= l).length <= FEW) level = l;
    this.opened = new Set(st.map((s, i) => i).filter(i => st[i].depth < level && this.end[i] > i + 1));
  }

  visible() {
    const st = this.J.journey.steps, out = [];
    for (let i = 0; i < st.length;) {
      out.push(i);
      i = this.opened.has(i) ? i + 1 : this.end[i];
    }
    return out;
  }

  draw() {
    const cx = this.cx, J = this.J, j = J.journey;
    const acts = J.actions || [];
    const parts = new Map((this.layers?.parts || []).map(p => [p.id, p]));
    fill(this.main,
      h("h1", "Follow one action"),
      h("p.lead", "Pick one thing the program does and see every function it passes through, in the order the code does it, across files and languages."),
      h("p.about", "Each step is indented under the step that sets it to work. A step set to run later, by a click, a timer or a message, is not part of this action: it is an action of its own, and you can follow it from there."),
      [["Ways in:", "The way in:", acts.filter(a => a.kind !== "use")], ["What it hands out:", "What it hands out:", acts.filter(a => a.kind === "use")]].map(([many, one, list]) => list.length > 0 && h("div.j-acts", h("span.soft", list.length > 1 ? many : one),
        list.map(a => h("button.chip", { type: "button", "aria-pressed": String(!!j && a.sid === j.sid), title: `${a.path}: ${(a.why || "").replace(/`/g, "")}`, onclick: () => cx.go({ v: "journey", act: a.sid }) }, h("code", this.label(a, acts)))))),
      j && !acts.some(a => a.sid === j.sid) && h("div.j-acts", h("span.soft", "From:"), h("button.chip", { type: "button", "aria-pressed": "true", title: j.path }, h("code", j.name))),
      !j ? h("p", "No place where the program begins was found, so there is no action to follow. The Map and the Function view still show every part.")
        : [h("section.j-head", h("h2", "What happens: ", h("code", j.name)),
            h("p.j-why", prose(this.why(acts.find(a => a.sid === j.sid), j))),
            j.through.length > 1 && h("div.j-through", h("span.soft", "It passes through "), j.through.map((id, i) => {
              const p = parts.get(id);
              return [i ? icon("next", 10) : null, h("button.chip", { type: "button", title: "Show this part in Layers", onclick: () => cx.go({ v: "layers", lp: id }) }, p && tile(p.role, p.kind === "folder" ? "folder" : null), h("code", p?.name || id))];
            })),
            h("p.soft.small", `${plural(j.steps.length, "step")} in ${j.langs.join(" and ") || "this code"}` + (j.later ? `; ${plural(j.later, "step")} set to run later, each its own action.` : ".")),
            j.steps.length === 1 && j.sid.endsWith("::") && h("p.j-why", acts.some(a => a.kind === "use")
              ? "This file only brings in the rest of the library, so nothing more runs from here. A program that uses the library starts at one of the things it hands out: pick one above."
              : "Its own lines only bring other code in or set things up, so nothing more runs from here. Pick another way in above, or open the file to read it."),
            h("div.j-tools", button(this.guess ? "Stop guessing" : "Guess as you go", () => this.toggleGuess(), { cls: this.guess ? "main" : "btn", icon: "eye", on: !!this.guess, title: "Hide each step until you have guessed what runs" }),
              !this.guess && this.some && button(this.opened.size >= this.end.filter((e, i) => e > i + 1).length ? "Fewer steps" : "Show every step", () => this.all(), { cls: "btn", icon: "tree" }))),
          this.guess ? this.guessing() : h("ol.j-trail", this.visible().map(i => this.row(i, parts))),
          (j.left > 0 || j.steps.some(s => s.deeper)) && h("p.soft.small.j-more", "The action goes on deeper than shown here. A step marked “goes deeper” can be followed from where it is: open it with its button."),
          h("p.soft.small.j-more", "A journey stops where the code picks what to run only while it runs (a table of functions, a name made from text, a plugin, a message to another program): CodeLens follows the code as written and does not guess past that point.")]);
  }

  /** Two ways in with one name (`prepare.py` in two folders) are told apart by their folder. */
  label(a, acts) {
    return acts.filter(b => b.name === a.name).length > 1 ? a.path.split("/").slice(-2).join("/") + (a.kind === "route" || a.kind === "use" ? " " + a.name : "") : a.name;
  }

  /** One line on where the action begins: "`server.py` creates the FastAPI server", "`index.html` is the web page: …". */
  why(a, j) {
    if (!a?.why) return `It begins at \`${j.name}\`, in \`${j.path}\`.`;
    return `\`${a.name}\` ${/^(the|a|an) /i.test(a.why) || a.kind === "use" ? "is " : ""}${a.why}.`;
  }

  row(i, parts, plain) {
    const cx = this.cx, s = this.J.journey.steps[i], kids = this.end[i] > i + 1, open = this.opened.has(i), p = parts.get(s.part);
    return h("li.j-row" + (s.later ? ".later" : "") + (s.again ? ".again" : ""), { style: { "--d": s.depth } },
      kids && !plain ? h("button.j-caret", { type: "button", "aria-expanded": String(open), title: open ? "Hide the steps under it" : "Show the steps under it", onclick: () => { open ? this.opened.delete(i) : this.opened.add(i); this.draw(); } }, icon(open ? "down" : "next", 11))
        : h("span.j-caret"),
      h("div.j-body",
        h("div.j-top", h("span.j-no", i + 1),
          points(h("button.j-name", { type: "button", title: `${s.path}: open this function`, onclick: () => s.kind === "module" ? cx.show(s.path, null) : cx.fn(s.run || s.sid, s.path, s.span) }, h("code", s.name)), s.path, s.span),
          p && h("span.j-part", { title: p.about || p.name }, tile(p.role, p.kind === "folder" ? "folder" : null), base(p.name)),
          s.cross && h("span.badge.warn", { title: "The code changes language here" }, prose(s.cross)),
          s.later && h("span.badge", icon("clock", 10), "later"),
          s.again && h("span.badge", { title: "This ran earlier in the same action; what it does is shown there" }, icon("again", 10), "again"),
          !kids && s.deeper > 0 && h("span.badge", `goes deeper: ${s.deeper} more`)),
        h("p.j-say", prose(s.later ? `Runs ${s.later}. ${s.say || ""}` : s.say)),
        h("div.j-how",
          s.line && [h("span.soft", prose(`${HOW[s.how] || "used"} by \`${s.from}\` at `)), h("button.link", { type: "button", onclick: () => cx.show(s.line.path, s.line.span) }, `${base(s.line.path)}:${s.line.span[0]}`)],
          !s.line && s.how === "script" && h("span.soft", prose(`loaded by \`${s.from}\``)),
          !s.line && s.how === "mount" && h("span.soft", prose(`run by React, which draws \`${s.from}\``)),
          s.tools?.length > 0 && h("span.soft", prose(` · uses ${s.tools.map(t => "`" + t + "`").join(", ")} along the way`)),
          s.later && button("Follow this action", () => cx.go({ v: "journey", act: s.run || s.sid }), { cls: "btn", icon: "next" }),
          !kids && s.deeper > 0 && button("Follow from here", () => cx.go({ v: "journey", act: s.run || s.sid }), { cls: "btn", icon: "next" })),
        s.candidates?.length > 0 && h("div.j-cands", h("span.soft.small", "Could go into: "),
          s.candidates.map(c => points(h("button.chip", { type: "button", title: `${c.path}${c.span ? `, line ${c.span[0]}` : ""}: follow this implementation`, onclick: () => cx.go({ v: "journey", act: c.sid }) }, h("code", c.name)), c.path, c.span)))));
  }

  all() {
    const st = this.J.journey.steps, every = st.map((s, i) => i).filter(i => this.end[i] > i + 1);
    if (this.opened.size >= every.length) this.shape(); else this.opened = new Set(every);
    this.draw();
  }

  // ------------------------------------------------------------------ guessing

  toggleGuess() {
    this.guess = this.guess ? null : { rows: this.visible(), at: 1, right: 0, asked: 0, said: null };
    this.draw();
  }

  guessing() {
    const g = this.guess, st = this.J.journey.steps, parts = new Map((this.layers?.parts || []).map(p => [p.id, p]));
    while (g.at < g.rows.length && !g.said && !(st[g.rows[g.at]].decoys || []).length) g.at++;     // nothing to guess at a step a page loads, or one set to run later
    const shown = g.rows.slice(0, g.at + (g.said ? 1 : 0));
    const list = h("ol.j-trail", shown.map(i => this.row(i, parts, true)));
    const score = h("p.j-score", g.asked ? `${g.right} of ${g.asked} guessed right` : "Before each step is shown, guess which function runs. Wrong choices are functions nearby that this step does not set to work.");
    if (g.at >= g.rows.length) return [list, score, h("div.j-quiz", h("b", "That is the whole action as far as it is shown."), " ", button("Show it all again", () => this.toggleGuess(), { cls: "btn" }))];
    const s = st[g.rows[g.at]];
    if (g.said) {
      const ok = g.said === s.name;
      return [list, score, h("div.j-quiz" + (ok ? ".ok" : ".no"), h("b", ok ? "Right." : prose(`It was \`${s.name}\`.`)), " ", h("span", prose(s.say)), " ",
        button("Keep going", () => { g.said = null; g.at++; this.draw(); }, { cls: "main", icon: "next" }))];
    }
    const seed = [...s.sid].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
    const opts = [...new Set([s.name, ...s.decoys.map(d => d.name)])].map((n, k) => [n, (seed * (k + 3)) % 97]).sort((a, b) => a[1] - b[1]).map(x => x[0]);
    return [list, score, h("div.j-quiz", h("p", prose(`\`${s.from}\` runs. What does it set to work next?`)),
      h("div.j-opts", opts.map(n => h("button.btn", { type: "button", onclick: () => { g.said = n; g.asked++; if (n === s.name) g.right++; this.draw(); } }, h("code", n))),
        button("Show me", () => { g.said = "\u0000"; g.asked++; this.draw(); }, { cls: "quiet" })))];
  }
}
