// "Course": the repository taught as a course over days (passes/course.py): modules in order, each with what you will be able to
// do, the time it takes, the places to look (each opens its view), questions to answer from memory, and a check to run on
// yourself. It ends in a first contribution picked from the authors' own to-do notes. Progress is kept in this browser.
import { h, fill, icon, button, prose, plural, pref } from "../lib.js";

const hours = m => m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
const LEVEL = { "good first": "Good first change", "needs context": "Needs some context", hard: "Hard: leave for later" };

export class CourseView {
  constructor(cx) {
    this.cx = cx;
    this.key = `course:${cx.p.id}`;
    this.main = h("div.sheet-text.course");
    this.el = h("div.view", h("div.scroll", this.main));
    fill(this.main, h("h1", "Course"), h("p.soft", "Laying out the course…"));
    this.load();
  }

  show() {}

  state() { return pref.get(this.key, { done: {}, notes: {} }); }
  save(s) { pref.set(this.key, s); }

  async load() {
    try {
      this.c = await this.cx.p.get("course");
      this.draw();
    } catch (e) {
      fill(this.main, h("h1", "Course"), h("p.soft", `The course could not be laid out: ${e.message || e}`));
    }
  }

  /** One place to look: opens the view, the file, the function or the command it names. */
  look(x) {
    const cx = this.cx;
    const act = x.go ? () => cx.go(Object.fromEntries(Object.entries(x.go).map(([k, v]) => [k, v ?? null])))
      : x.fn ? () => cx.fn(x.fn, x.path, null)
      : x.open ? () => cx.show(x.open, null)
      : x.group || x.risk ? () => cx.go({ v: "start" })
      : null;
    const body = [x.cmd ? icon("script", 12) : x.go ? icon("next", 12) : icon("file", 12), " ", h("span", prose(x.text))];
    return h("li", act ? h("button.c-look", { type: "button", onclick: act }, body) : h("span.c-look", body, " ", x.cmd && h("button.link", { type: "button", title: "Copy the command", onclick: () => navigator.clipboard?.writeText(x.cmd) }, "copy")));
  }

  draw() {
    const c = this.c, s = this.state(), mods = c.modules;
    const done = mods.filter(m => s.done[m.id]).length;
    const next = mods.find(m => !s.done[m.id]);
    fill(this.main,
      h("h1", "Course"),
      h("p.lead", `This repository as a course: ${plural(mods.length, "module")}, about ${hours(c.minutes)} of focused work, ${plural(c.days, "day")} at ninety minutes a day.`),
      h("p", "In order: rules, ways in, data, architecture, flows, features, edges, how it changes, then a real contribution. Answer each module's questions from memory before you tick it."),
      h("p.small.soft", button("Copy tutor brief", e => this.copyBrief(e.currentTarget), { icon: "script" }), " Facts with file and line for a Socratic tutor (paste into Claude with skills/repo-tutor/SKILL.md): it starts each idea from its smallest version, quizzes you, then asks \u201cwhat if\u201d."),
      h("div.small.soft.num", `${done} of ${mods.length} modules done`), h("div.meter", h("i", { style: { width: 100 * done / mods.length + "%" } })),
      next && h("p", button(`Continue: ${next.title.split(":")[0]}`, () => document.getElementById(`m-${next.id}`)?.scrollIntoView({ behavior: "smooth" }), { icon: "next", cls: "main" })),
      c.generated.length > 0 && this.generated(c.generated),
      h("ol.c-mods", mods.map((m, i) => this.module(m, i, s))));
  }

  async copyBrief(btn) {
    const label = btn.querySelector("span") || btn, was = label.textContent;
    try {
      const { markdown } = await this.cx.p.get("tutor");
      await navigator.clipboard.writeText(markdown);
      label.textContent = "Copied";
    } catch (e) {
      label.textContent = "Could not copy";
    }
    setTimeout(() => { label.textContent = was; }, 1800);
  }

  generated(groups) {
    return h("section.c-warn", h("h2", icon("alert", 14), " Never edit these by hand"),
      h("p", "A tool writes these files. A change made in them is lost the next time the tool runs. Change the source instead, then run the command that remakes them."),
      h("ul", groups.map(g => h("li", h("b", `${g.folder}/`), ` ${plural(g.files, "file")}. `,
        g.sources.length ? ["Edit ", g.sources.map((f, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => this.cx.show(f, null) }, f)]), ". "] : "",
        g.remake ? ["Then run ", h("code", g.remake), "."] : g.tools.length ? ["Remade by ", h("code", g.tools.join(", ")), "."] : "",
        h("div.soft.small", `The header says: “${g.said}”`)))));
  }

  module(m, i, s) {
    const done = !!s.done[m.id];
    const toggle = () => { const st = this.state(); st.done[m.id] = !st.done[m.id]; this.save(st); this.draw(); };
    const note = h("textarea.c-note", { rows: 3, placeholder: "Your answers, in your own words. Kept in this browser.", oninput: e => { const st = this.state(); st.notes[m.id] = e.target.value; this.save(st); } });
    note.value = s.notes[m.id] || "";
    return h("li.c-mod" + (done ? ".done" : ""), { id: `m-${m.id}` },
      h("details", { open: !done && i === Object.keys(s.done).filter(k => s.done[k]).length },
        h("summary", h("span.c-no", i), h("b", m.title), h("span.c-time", `Day ${m.day} · ${hours(m.minutes)}`)),
        h("p.c-why", prose(m.why)),
        h("h3", "By the end you can"), h("ul.c-goal", m.goal.map(g => h("li", g))),
        m.look?.length > 0 && [h("h3", "Work through"), h("ol.c-looks", m.look.map(x => this.look(x)))],
        this.extra(m),
        h("h3", "From memory, before you tick it"), h("ol.c-recall", m.recall.map(q => h("li", prose(q)))), note,
        h("p.c-check", h("b", "Check yourself: "), prose(m.check)),
        h("label.c-done", h("input", { type: "checkbox", checked: done, onchange: toggle }), " I can do everything under “By the end you can”")));
  }

  /** What only some modules carry: the rules, the layers, the hot files, the tasks. */
  extra(m) {
    const cx = this.cx, at = (path, line) => h("button.link.small", { type: "button", onclick: () => cx.show(path, [line, 0, line, 999]) }, `${path}:${line}`);
    if (m.id === "rules" && m.rules.length) return [h("h3", `The house rules (${m.nrules} found in the guide files)`),
      h("ul.c-rules", m.rules.map(r => h("li", prose(r.text), " ", at(r.path, r.line)))),
      m.docs.length > 0 && h("p.small.soft", "More reading: ", m.docs.map((d, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => cx.show(d, null) }, d)]))];
    if (m.id === "layers" && m.layers.length) return [h("h3", "The layers, top to base"),
      h("ol.c-layers", m.layers.map(l => h("li", h("b", l.title), ": ", l.parts.map(x => h("code", x)).reduce((a, b) => [a, ", ", b])))),
      m.notes.map(n => h("p.small", prose(n)))];
    if (m.id === "change") return [m.hot.length > 0 && [h("h3", "Where the work happens (tool-written files left out)"), h("ul.c-rules", m.hot.map(x => h("li", h("button.link", { type: "button", onclick: () => cx.show(x.path, null) }, x.path), ` changed ${x.n} times`)))],
      m.recent.length > 0 && [h("h3", "The last changes"), h("ul.c-rules", m.recent.map(x => h("li", h("code", x.sha), " ", x.subject, h("span.soft.small", ` ${x.date}, ${plural(x.nfiles, "file")}`))))]];
    if (m.id === "capstone") return [h("ol.c-recall", m.steps.map(x => h("li", x))),
      h("h3", `Tasks the authors left in the code (${m.ncode})`),
      m.tasks.length ? h("ul.c-tasks", m.tasks.map(t => h("li", h("span.c-lvl." + t.level.replace(" ", "-"), LEVEL[t.level]), " ", h("b", prose(t.text)),
        h("div.small.soft", at(t.path, t.line), t.fn && [" in ", h("button.link", { type: "button", onclick: () => cx.fn(t.sid, t.path, [t.line, 0, t.line, 999]) }, t.fn)],
          `, used by ${plural(t.users, "file")}`, t.tests.length ? `, reached by ${plural(t.tests.length, "test file")}: ${t.tests.join(", ")}` : ", no test reaches it: write one first", t.risky ? ", in a place to read line by line" : ""))))
        : h("p.soft", "No TODO or FIXME notes in the code."),
      m.notes.length > 0 && [h("h3", "Open items in the to-do files"), h("p.small.soft", "Bigger pieces of work the authors listed. Ask before starting one: they often need decisions only the authors can make."),
        h("ul.c-rules", m.notes.map(n => h("li", n.under && h("span.soft.small", `${n.under}: `), prose(n.text), " ", at(n.path, n.line))))]];
    return null;
  }
}
