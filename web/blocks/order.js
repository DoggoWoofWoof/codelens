// Learn it in order: what the repository is for, where it starts, then every part in the order the program uses it.
// Reading file by file shows parts without their purpose; this follows the program, so each function is met
// at the moment something needs it, with the line that needs it. A new file gets a card saying why its functions live together.
import { h, fill, icon, button, into, prose, plural, base, points } from "../lib.js";

export class OrderView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.order-text");
    this.el = h("div.view", h("div.scroll", this.main));
  }

  show(now) {
    const from = now.from || "";
    if (this.w && this.from === from) return;
    this.from = from;
    into(this.main, async () => {
      this.w = await this.cx.p.get("walk", from ? { from } : {});
      this.draw();
    }, "Finding the order to read it in…");
  }

  draw() {
    const cx = this.cx, w = this.w;
    const doors = w.starts || [];
    const at = (p, sp) => () => cx.show(p, sp || null);
    fill(this.main,
      h("h1", "Learn it in order"),
      h("p.lead", prose(w.purpose)), w.about && h("p.about", prose(w.about)),
      h("p.order-how", "Reading one file after another shows the parts but not what they are for. This follows the program instead: it starts where the program starts, " +
        "and meets each function at the moment something needs it, with the line that needs it. When the road enters a new file, a card says what the file is for and why its functions sit together."),
      doors.length > 1 && h("section", h("h2", "Ways in"), h("p", "A program can be entered in more than one place. The walk below takes them in this order; pick one to follow only that road."),
        h("div.doors", this.from && h("button.door", { type: "button", onclick: () => cx.go({ v: "order", from: null }) }, icon("back", 11), " All of them, in order"),
          doors.map(d => h("button.door", { type: "button", "aria-pressed": String(this.from === d.sid), onclick: () => cx.go({ v: "order", from: d.sid }), title: d.path },
            h("b", d.name), h("span", prose(d.why)))))),
      h("p.order-count.soft", `This walk meets ${plural(w.reached, "function")} of ${w.total.toLocaleString()}, in ${plural(w.files, "file")}.`,
        w.left.length > 0 ? " The road goes on past where it stops; the next parts are listed at the end." : ""),
      h("ol.order", w.steps.map(s => this.step(s, at))),
      w.left.length > 0 && h("section", h("h2", "Where the walk stopped"), h("p", "These are used by what came before, but the walk stops at a few dozen steps so that it stays readable. Open any of them to carry on."),
        h("div.chips", w.left.map(l => points(h("button.chip", { type: "button", onclick: () => cx.fn(l.sid, l.path, null), title: l.path }, h("code", l.name)), l.path, null)))),
      !w.steps.length && h("p", "No place where the program starts was found, so there is no road to follow. The map and the start page still show every part."));
  }

  step(s, at) {
    const cx = this.cx;
    const pad = { "--d": String(Math.min(s.depth || 0, 6)) };
    const note = (n, p) => points(h("button.note." + n.kind, { type: "button", onclick: at(p, [n.line, 0, n.line, 999]), title: `Comment on line ${n.line}` },
      h("b", n.say === "Note" ? "The author: " : n.say + ", says the author: "), h("span", n.text)), p, [n.line, 0, n.line, 999]);
    const here = s.here?.text && h("div.here",
      points(h("button.why-line", { type: "button", onclick: at(s.here.path, s.here.span) }, h("span.soft", s.from ? ["Needed by ", h("code", s.from), ": "] : "Why: "), h("span", prose(s.here.text))), s.here.path, s.here.span),
      s.here.notes?.length > 0 && h("div.notes", s.here.notes.map(n => note(n, s.here.path))));
    if (s.kind === "door")
      return h("li.o-door", h("span.o-no", `Way in ${s.n} of ${s.of}`), h("h2", s.name), h("p", prose(`${s.path}: ${s.why}.`)));
    if (s.kind === "file")
      return h("li.o-file", points(h("button.o-path", { type: "button", onclick: at(s.path, null) }, icon("file", 13), h("b", s.path), s.role && h("span.soft", ` ${s.role}`)), s.path, null),
        s.about && h("p", prose(s.about)),
        s.together?.length > 0 && h("div.o-together", h("p.soft.small", "Why these live together in one file"), h("ul", s.together.map(t => h("li", prose(t))))),
        (s.count > 0 || s.types?.length > 0) && h("p.soft.small", [s.count > 0 && plural(s.count, "function"), s.types?.length > 0 && ["; its types: ", s.types.map((t, i) => [i ? ", " : "", h("code", t)])]]),
        s.users?.length > 0 && h("p.soft.small", "Used by ", s.users.map((u, i) => [i ? ", " : "", h("button.inl", { type: "button", onclick: at(u, null) }, base(u))])));
    if (s.kind === "class")
      return h("li.o-step.o-class", { style: pad },
        h("div.o-head", points(h("button.o-name", { type: "button", onclick: at(s.path, s.span) }, h("span.o-kind", "class"), h("b", s.name)), s.path, s.span), h("span.o-where", base(s.path))),
        h("p", prose(s.say)),
        s.fields?.length > 0 && h("p.soft.small", "Each one keeps ", s.fields.map((f, i) => [i ? ", " : "", h("code", f)]), "."),
        here,
        s.members?.length > 0 && h("div.o-members", h("p.soft.small", s.auto > 0 ? `What it can do. ${s.auto === s.members.length ? "Python runs these" : plural(s.auto, "of these is", "of these are")} by itself, when code uses an operator or calls on a ${s.name}:` : "What it can do:"),
          h("ul", s.members.map(m => h("li", points(h("button.o-mem", { type: "button", onclick: () => cx.fn(m.sid, s.path, m.span) }, h("code", m.name), h("span", prose(m.say))), s.path, m.span))))),
        s.init && button("See how one is set up", () => cx.fn(s.init, s.path, null), { cls: "btn small", icon: "function" }));
    return h("li.o-step", { style: pad },
      h("div.o-head", points(h("button.o-name", { type: "button", onclick: at(s.path, s.span) }, s.what === "module" ? h("span.o-kind", "file") : null, h("b", s.name)), s.path, s.span),
        h("span.o-where", base(s.path)), s.sid && button("Open", () => cx.fn(s.sid, s.path, s.span), { cls: "btn small", icon: "function", title: "Read this function step by step" })),
      s.say && h("p", prose(s.say)),
      here,
      s.tools?.length > 0 && h("p.o-tools.soft.small", "Along the way it uses the shared helpers ", s.tools.map((t, i) => [i ? ", " : "", points(h("button.inl", { type: "button", onclick: () => cx.fn(t.sid, t.path, null), title: t.say }, h("code", t.name)), t.path, null)]), "."),
      s.also > 0 && h("p.soft.small", `${plural(s.also, "other place")} use${s.also === 1 ? "s" : ""} it too.`));
  }
}
