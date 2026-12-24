// Practice: guess first, then look. Questions about this repository, made from its code (who calls what, where a thing is
// written, which part uses which, what the author's comment says), ten at a time. Every wrong choice is checked to be wrong,
// and every answer comes with the line that proves it. A missed question comes back next round, then after 1, 3, 7 and 21
// days, until it sticks: recall spread over days is what keeps it. All of it is kept in this browser.
import { h, fill, icon, button, into, prose, pref } from "../lib.js";

const KIND = { calls: "What it calls", caller: "Who calls it", where: "Where it lives", doc: "What it does", layer: "How the parts fit", method: "Which class", route: "Which function answers", door: "Where it starts", outside: "Reaches outside" };
const KEYS = ["1", "2", "3", "4"];
const GAPS = [1, 3, 7, 21];                                    // days until a question comes back, after each right answer
export const day = (d = 0) => { const t = new Date(); t.setDate(t.getDate() + d); return t.toLocaleDateString("en-CA"); };
/** The questions to ask again: due today or before, the longest waiting first. */
export const due = mem => Object.entries(mem.review || {}).filter(([, r]) => r.due <= day()).sort((a, b) => a[1].due < b[1].due ? -1 : 1).map(([id]) => id);

export class PracticeView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.practice-text");
    this.el = h("div.view", h("div.scroll", this.main));
    this.key = "practice:" + cx.p.id;
    this.mem = pref.get(this.key, { seed: 0, review: {}, asked: 0, right: 0 });
    if (!this.mem.review) this.mem.review = Object.fromEntries((this.mem.missed || []).map(id => [id, { step: 0, due: day() }]));
    delete this.mem.missed;
    this.el.addEventListener("keydown", e => this.keys(e));
  }

  show() { if (!this.R) this.load(); }

  load() {
    into(this.main, async () => {
      this.R = await this.cx.p.get("practice", { seed: this.mem.seed, again: due(this.mem).slice(0, 5).join(",") });
      this.i = 0;
      this.said = null;
      this.got = [];
      this.draw();
    }, "Making questions from the code…");
  }

  save() { pref.set(this.key, this.mem); }

  draw() {
    const R = this.R, qs = R.questions, m = this.mem;
    const head = [h("h1", "Practice"),
      h("p.lead", "Guess first, then look. Each question is made from this repository's code, and every wrong choice is checked to be wrong."),
      h("p.about", "Having to recall or predict is what makes code stay with you; reading an answer only feels like learning. Answer with a click or the keys 1 to 4. Questions you miss come back next round, then on later days, until they stick.")];
    if (!qs.length) { fill(this.main, head, h("p", "There is not enough linked code here to ask about yet: questions need functions that call each other, or files that use each other.")); return; }
    const done = this.i >= qs.length;
    const bar = h("div.p-bar", h("span", done ? `Round finished` : `Question ${this.i + 1} of ${qs.length}`), h("span.gap"),
      h("span.soft", `${this.got.filter(Boolean).length} right this round`), m.asked > 0 && h("span.soft", ` · ${m.right} of ${m.asked} in all`),
      due(m).length > 0 && h("span.badge", `${due(m).length} to ask again today`),
      Object.keys(m.review).length > due(m).length && h("span.badge", `${Object.keys(m.review).length - due(m).length} coming back on later days`));
    fill(this.main, head, bar, done ? this.summary() : this.card(qs[this.i]));
    this.main.querySelector(".p-card .main, .p-card .p-opt:not(:disabled), .p-end .main")?.focus({ preventScroll: true });
  }

  card(q) {
    const cx = this.cx, answered = this.said != null;
    const ok = answered && this.said === q.answer;
    return h("div.p-card" + (answered ? (ok ? ".ok" : ".no") : ""), { tabindex: "-1" },
      h("div.p-kind", KIND[q.kind] || q.kind, q.again && h("span.badge", icon("again", 10), "again")),
      h("p.p-ask", prose(q.ask)),
      h("ol.p-opts", q.choices.map((c, k) => h("li", h("button.p-opt" + (answered && k === q.answer ? ".p-right" : answered && k === this.said ? ".p-wrong" : ""), { type: "button", disabled: answered, onclick: () => this.answer(k) },
        h("kbd", KEYS[k]), h("span", prose(c.text)), c.note && h("span.p-note", c.note))))),
      !answered ? h("div.p-act", button("I don't know: show me", () => this.answer(-1), { cls: "quiet" }))
        : h("div.p-why", h("b", ok ? "Right. " : this.said === -1 ? "Here it is. " : "Not that one. "), h("span", prose(q.why)),
          h("div.p-act", q.show && q.show.path && button("Show the line", () => cx.show(q.show.path, q.show.span || null), { cls: "btn", icon: "eye" }),
            q.sid && !q.sid.endsWith("::") && button("Open the function", () => cx.fn(q.sid, q.sid.split("::")[0], null), { cls: "btn", icon: "function" }),     // a whole file is already one click away
            q.kind === "layer" && button("See the layers", () => cx.go({ v: "layers" }), { cls: "btn", icon: "flow" }),
            h("span.gap"), button(this.i + 1 < this.R.questions.length ? "Next question" : "See how it went", () => { this.i++; this.said = null; this.draw(); }, { cls: "main", icon: "next" }))));
  }

  answer(k) {
    if (this.said != null) return;
    const q = this.R.questions[this.i], ok = k === q.answer, m = this.mem;
    this.said = k;
    this.got[this.i] = ok;
    m.asked++;
    if (ok) m.right++;
    const r = m.review[q.id];
    if (!ok) m.review[q.id] = { step: 0, due: day() };            // missed: again next round, and the steps start over
    else if (r && r.step >= GAPS.length) delete m.review[q.id];   // right after the longest wait: it has stuck
    else if (r) m.review[q.id] = { step: r.step + 1, due: day(GAPS[r.step]) };
    const keep = Object.entries(m.review).sort((a, b) => a[1].due < b[1].due ? -1 : 1).slice(0, 60);
    m.review = Object.fromEntries(keep);
    this.save();
    this.draw();
  }

  summary() {
    const qs = this.R.questions, right = this.got.filter(Boolean).length;
    return h("div.p-end", h("h2", `${right} of ${qs.length} right`),
      h("p", right === qs.length ? "All of them. The next round asks about other parts." : "The ones you missed come back next round, then after 1, 3, 7 and 21 days, until they stick. Come back tomorrow for the ones that are due."),
      h("ol.p-list", qs.map((q, k) => h("li" + (this.got[k] ? ".ok" : ".no"), icon(this.got[k] ? "check" : "close", 12), h("span", prose(q.ask)), h("span.soft", prose(" " + q.choices[q.answer].text))))),
      h("div.p-act", button("Another round", () => { this.mem.seed++; this.save(); this.R = null; this.load(); }, { cls: "main", icon: "again" }),
        button("Start the count again", () => { this.mem = { seed: this.mem.seed, review: {}, asked: 0, right: 0 }; this.save(); this.draw(); }, { cls: "quiet" })));
  }

  keys(e) {
    if (!this.R || e.ctrlKey || e.metaKey || e.altKey || /input|textarea|select/i.test(e.target.tagName)) return;
    const k = KEYS.indexOf(e.key);
    if (k >= 0 && this.said == null && this.i < this.R.questions.length) { this.answer(k); e.preventDefault(); }
    else if (e.key === "Enter" && this.said != null && e.target.tagName !== "BUTTON") { this.i++; this.said = null; this.draw(); e.preventDefault(); }
  }
}
