// Learn it in order: what the repository is for and how it is used, then each way into it, then every part in the order the program uses it.
// Reading file by file shows parts without their purpose; this follows the program, so each function is met at the moment
// something needs it, with the line that needs it and what sets it going. A new file gets a card saying why its functions live together.
import { h, fill, icon, button, into, prose, plural, base, points } from "../lib.js";

const SAY = { run: "Run it", test: "Check it", setup: "Set it up" };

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
    into(this.main, async mine => {
      const w = await this.cx.p.get("walk", from ? { from, guide: "later" } : { guide: "later" });
      if (!mine()) return;
      this.w = w;
      this.draw();
      if (w.later)                    // a guide worked out from the code takes longest: the walk is read while it is made
        this.cx.p.get("guide").catch(() => null).then(g => { w.guide = g; w.later = false; if (this.w === w) this.again(); });
    }, "Finding the order to read it in…");
  }

  /** Draw again once the guide has come, keeping what the reader is looking at where it is. */
  again() {
    const box = this.main.parentElement, top = box.getBoundingClientRect().top;
    const rows = () => [...this.main.querySelectorAll("ol.order > li")];
    const i = box.scrollTop > 0 ? rows().findIndex(r => r.getBoundingClientRect().bottom > top) : -1;
    const was = i >= 0 ? rows()[i].getBoundingClientRect().top : 0;
    this.draw();
    const r = i >= 0 && rows()[i];
    if (r) box.scrollTop += r.getBoundingClientRect().top - was;
  }

  draw() {
    const cx = this.cx, w = this.w;
    const doors = w.starts || [];
    const at = (p, sp) => () => cx.show(p, sp || null);
    const hand = w.guide && !w.guide.made;      // a guide written by hand says what the repository is better than the code can
    fill(this.main,
      h("h1", "Learn it in order"),
      h("p.lead", prose(hand ? w.guide.what : w.purpose)), hand ? h("p.about", prose(w.guide.idea)) : w.about && h("p.about", prose(w.about)),
      h("p.order-how", "Reading one file after another shows the parts but not what they are for. This goes the other way: first how the program is used, then where each use enters the code, " +
        "then every part in the order the program reaches it, with the line that needs it and what sets it going. When the road enters a new file, a card says what the file is for and why its functions sit together."),
      this.usage(w, at),
      w.later && h("p.o-later.soft", "Working out a guide to learn it in, from the code. It will appear here; the walk below is ready to read now."),
      w.guide && this.guide(w.guide, at),
      w.guide && h("p.o-then", "That was the guide. What follows is worked out from the code itself: each way into the program, then every part in the order the program reaches it."),
      doors.length > 1 && h("section", h("h2", "Ways in"), h("p", "A program can be entered in more than one place. The walk below takes them in this order; pick one to follow only that road."),
        h("div.doors", this.from && h("button.door", { type: "button", onclick: () => cx.go({ v: "order", from: null }) }, icon("back", 11), " All of them, in order"),
          doors.map(d => h("button.door", { type: "button", "aria-pressed": String(this.from === d.sid), onclick: () => cx.go({ v: "order", from: d.sid }), title: d.path },
            h("b", d.name), h("span", prose(d.why)))))),
      h("p.order-count.soft", `This walk meets ${plural(w.reached, "function")} of ${w.total.toLocaleString()}, in ${plural(w.files, "file")}.`,
        w.left.length > 0 ? " The road goes on past where it stops; the parts it would reach after are listed at the end." : ""),
      h("ol.order", w.steps.map(s => this.step(s, at))),
      w.left.length > 0 && h("section", h("h2", "Where the walk stopped"), h("p", "These are used by what came before, but the walk stops after a few dozen steps so that it stays readable. Open any of them to carry on."),
        h("div.chips", w.left.map(l => points(h("button.chip", { type: "button", onclick: () => cx.fn(l.sid, l.path, null), title: l.path }, h("code", l.name)), l.path, null)))),
      !w.steps.length && h("p", "No place where the program begins was found, so there is no road to follow. The map and the first page still show every part."));
  }

  /** How a person uses it, in the README's own words: set it up, then run it. Each command says which way in it goes through. */
  usage(w, at) {
    const cmds = w.commands || [], mine = w.guide?.run || [];
    if (!cmds.length && !mine.length) return null;
    const all = this.commands(w, cmds, at);
    if (mine.length)
      return h("section", h("h2", "How it is used"), h("p", "The commands to begin with, in the order to run them."),
        h("div.cmds", h("ul", mine.map(c => h("li.cmd", h("div.cmd-line", h("code", c.cmd)), h("p.cmd-said", prose(c.say)))))),
        cmds.length > 0 && h("details.o-more", h("summary", `Every command the README gives (${cmds.length}), each matched to the file it runs`), all));
    return h("section", h("h2", "How it is used"), h("p", "The commands the README gives, in its order, with what it says around them. Each one is matched to the file it runs, so you can follow it into the code."), all);
  }

  /** An order to learn it in, the ideas built up from the smallest piece, each chapter with the parts it is about:
   *  written by hand for a few repositories, worked out from the code for every other one. */
  guide(g, at) {
    const cx = this.cx;
    const open = p => p.sid ? () => cx.fn(p.sid, p.path, null) : at(p.path, p.span);
    return h("section.o-guide", h("h2", "Learn it in this order"),
      g.made
        ? [h("p", "This guide was worked out from the code, not written by hand. Each part comes after the parts it is built on, and the programs that put them to work come last. " +
            "Its sentences are put together from the code, its docstrings and comments, and the README, so read it as a map of where to look and in what order; the steps below say how each part works. " +
            "The boxes that explain an idea were written once, by hand, for every program that uses that idea, and appear where the code shows its signs, so take each as very likely rather than certain."),
          g.idea && h("p", prose(g.idea)),
          g.big?.length > 0 && h("div.o-ideas", g.big.map(i => this.idea(i)))]
        : h("p", "This guide was written by hand for this repository. It builds the ideas up from the smallest piece, the order that is easiest to learn in, which is not always the order the program runs in.",
          g.source && [" It follows the order of ", h("a", { href: g.source.url, target: "_blank", rel: "noopener" }, g.source.text), "."]),
      h("ol.o-chapters", g.chapters.map(c => h("li", { "data-kind": c.kind || "" }, h("h3", prose(c.title)), h("p", prose(c.say)),
        c.ideas?.length > 0 && h("div.o-ideas", c.ideas.map(i => this.idea(i))),
        c.parts.length > 0 && h("div.chips", c.parts.map(p => points(h("button.chip", { type: "button", onclick: open(p), title: p.path }, h("code", p.name)), p.path, p.span)))))));
  }

  /** One idea the code is built from: what it is, and why it works. The text is written once and shipped; the code only decides where it goes. */
  idea(i) {
    return h("div.o-idea", h("b", prose(i.title)), h("p", prose(i.what)), h("p.o-why", h("span", "Why it works: "), prose(i.why)));
  }

  /** Every command found in the README, grouped as setting up, running and checking. */
  commands(w, cmds, at) {
    const door = sid => w.steps.find(s => s.kind === "door" && s.sid === sid);
    const groups = ["setup", "run", "test"].map(k => [k, cmds.filter(c => c.kind === k)]).filter(g => g[1].length);
    return groups.map(([k, list]) => h("div.cmds", h("h3", SAY[k]), h("ul", list.map(c => {
        const d = c.sid && door(c.sid);
        return h("li.cmd",
          c.before && h("p.cmd-said", prose(c.before)),
          h("div.cmd-line", h("code", c.cmd), c.note && h("span.soft", prose(c.note))),
          c.after && h("p.cmd-said.soft", prose(c.after)),
          c.path && h("p.small", "Runs ", points(h("button.inl", { type: "button", onclick: at(c.path, null) }, c.path), c.path, null),
            c.args && [" with ", h("code", c.args)],
            d && [". It is way in ", String(d.n), " below: ", h("button.inl", { type: "button", onclick: () => this.main.querySelector(`[data-door="${CSS.escape(c.sid)}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" }) }, "go there")], "."));
      }))));
  }

  /** One way in: what sets it going, how to run it, what it reads, and its chapters in the author's words. */
  door(s, at) {
    const cx = this.cx, o = s.options || {};
    const settings = o.settings || [];
    return h("li.o-door", { "data-door": s.sid },
      h("span.o-no", `Way in ${s.n} of ${s.of}`), h("h2", s.name), h("p", prose(`${s.path}: ${s.why}.`)),
      h("p.o-when", icon("play", 11), h("span", h("b", "Set going "), prose(s.when), ".")),
      s.run?.length > 0 && h("div.o-run", h("p.soft.small", "Run it with"), s.run.map(c => h("div.cmd-line", h("code", c.cmd), c.args && h("span.soft", ["the words after the file (", h("code", c.args), ") are its options"])))),
      !s.run?.length && s.default && h("div.o-run", h("p.soft.small", "Run it with"), h("div.cmd-line", h("code", s.default))),
      (o.subcommands || o.flags || o.env || settings.length || o.override) && h("div.o-opts",
        o.subcommands && h("p", "It does different things depending on the first word after it: ", o.subcommands.map((x, i) => [i ? ", " : "", h("code", x)]), "."),
        o.flags && h("details", h("summary", `${plural(o.flags.length, "option")} it takes`),
          h("ul", o.flags.map(f => h("li", h("code", f.name), f.help && [" ", prose(f.help)], f.default && h("span.soft", [" (unless given: ", h("code", f.default), ")"]))))),
        o.env && h("p", "It reads these settings from the environment: ", o.env.map((x, i) => [i ? ", " : "", h("code", x)]), "."),
        settings.length > 0 && h("details", h("summary", `${plural(settings.length, "setting")} it begins with`),
          o.override && h("p.small", "Any of them can be changed when it is run: it reads ", h("code", o.override.path), o.override.says && [", which says: ", prose(o.override.says)], "."),
          h("ul.o-sets", settings.map(x => h("li", points(h("button.inl", { type: "button", onclick: at(s.path, [x.line, 0, x.line, 999]) }, h("code", `${x.name} = ${x.value}`)), s.path, [x.line, 0, x.line, 999]), x.note && h("span.soft", [" ", prose(x.note)])))))),
      s.outline?.length > 0 && h("div.o-outline", h("p.soft.small", "What it does, in order: the chapters, named by the author's own comments"),
        h("ol", s.outline.map(c => h("li", points(h("button.o-chap", { type: "button", onclick: at(s.path, [c.line, 0, c.end, 999]) },
          h("b", c.title), h("span.soft", ` lines ${c.line}–${c.end}`),
          (c.uses.length > 0 || c.defines.length > 0 || c.first) && h("span.o-chap-what", [
            c.uses.length > 0 && ["uses ", c.uses.map((u, i) => [i ? ", " : "", h("code", u)])],
            c.uses.length > 0 && c.defines.length > 0 && "; ",
            c.defines.length > 0 && ["defines ", c.defines.map((u, i) => [i ? ", " : "", h("code", u)])],
            !c.uses.length && !c.defines.length && prose(c.first)])), s.path, [c.line, 0, c.end, 999]))))),
      s.sid && !s.sid.endsWith("::") && button("Read it step by step", () => cx.fn(s.sid, s.path, null), { cls: "btn small", icon: "function" }));
  }

  step(s, at) {
    const cx = this.cx;
    const pad = { "--d": String(Math.min(s.depth || 0, 6)) };
    const note = (n, p) => points(h("button.note." + n.kind, { type: "button", onclick: at(p, [n.line, 0, n.line, 999]), title: `Comment on line ${n.line}` },
      h("b", n.say === "Note" ? "The author: " : n.say + ", says the author: "), h("span", n.text)), p, [n.line, 0, n.line, 999]);
    const when = s.when && h("p.o-when", icon("play", 11), h("span", h("b", "Runs "), prose(s.when), "."));
    const notes = this.w.guide?.notes || {};
    const told = sid => notes[sid] && h("p.o-told", h("b", "From the guide: "), prose(notes[sid]));
    const here = s.here?.text && h("div.here",
      points(h("button.why-line", { type: "button", onclick: at(s.here.path, s.here.span) }, h("span.soft", s.from ? ["Needed by ", h("code", s.from), ": "] : "Why: "), h("span", prose(s.here.text))), s.here.path, s.here.span),
      s.here.notes?.length > 0 && h("div.notes", s.here.notes.map(n => note(n, s.here.path))));
    if (s.kind === "door") return this.door(s, at);
    if (s.kind === "file")
      return h("li.o-file", points(h("button.o-path", { type: "button", onclick: at(s.path, null) }, icon("file", 13), h("b", s.path), s.role && h("span.soft", ` ${s.role}`)), s.path, null),
        s.about && h("p", prose(s.about)),
        s.made?.length > 0 && h("p.o-made", h("span.soft", "The files it names: "), s.made.map(m => points(h("button.chip", { type: "button", onclick: at(m, null), title: "Open " + m }, icon("file", 12), h("code", m)), m, null))),
        s.together?.length > 0 && h("div.o-together", h("p.soft.small", "Why these live together in one file"), h("ul", s.together.map(t => h("li", prose(t))))),
        (s.count > 0 || s.types?.length > 0) && h("p.soft.small", [s.count > 0 && plural(s.count, "function"), s.types?.length > 0 && ["; its types: ", s.types.map((t, i) => [i ? ", " : "", h("code", t)])]]),
        s.users?.length > 0 && h("p.soft.small", "Used by ", s.users.map((u, i) => [i ? ", " : "", h("button.inl", { type: "button", onclick: at(u, null) }, base(u))])));
    if (s.kind === "class")
      return h("li.o-step.o-class", { style: pad },
        h("div.o-head", points(h("button.o-name", { type: "button", onclick: at(s.path, s.span) }, h("span.o-kind", "class"), h("b", s.name)), s.path, s.span), h("span.o-where", base(s.path))),
        h("p", prose(s.say)),
        told(s.sid),
        s.fields?.length > 0 && h("p.soft.small", "Each one keeps ", s.fields.map((f, i) => [i ? ", " : "", h("code", f)]), "."),
        when, here,
        s.members?.length > 0 && h("div.o-members", h("p.soft.small", s.auto > 0 ? `What it can do. ${s.auto === s.members.length ? "All of these are" : plural(s.auto, "of these is", "of these are")} run by Python itself, when code uses an operator or calls on a ${s.name}:` : "What it can do:"),
          h("ul", s.members.map(m => h("li", points(h("button.o-mem", { type: "button", onclick: () => cx.fn(m.sid, s.path, m.span) }, h("code", m.name), h("span", prose(m.say))), s.path, m.span), told(m.sid)))),
          s.more > 0 && h("p.soft.small", `These are the ${s.members.length} it uses most; it has ${s.more} more. `, button(`See all ${s.members.length + s.more}`, () => cx.fn(s.sid, s.path, s.span), { cls: "btn small", icon: "function" }))),
        s.init && button("See how one is set up", () => cx.fn(s.init, s.path, null), { cls: "btn small", icon: "function" }));
    return h("li.o-step", { style: pad },
      h("div.o-head", points(h("button.o-name", { type: "button", onclick: at(s.path, s.span) }, s.what === "module" ? h("span.o-kind", "file") : null, h("b", s.name)), s.path, s.span),
        h("span.o-where", base(s.path)), s.sid && button("Open", () => cx.fn(s.sid, s.path, s.span), { cls: "btn small", icon: "function", title: "Read this function step by step" })),
      s.say && h("p", prose(s.say)),
      told(s.sid),
      when, here,
      s.tools?.length > 0 && h("p.o-tools.soft.small", "Along the way it uses the shared helpers ", s.tools.map((t, i) => [i ? ", " : "", points(h("button.inl", { type: "button", onclick: () => cx.fn(t.sid, t.path, null), title: t.say }, h("code", t.name)), t.path, null)]), "."),
      s.also > 0 && h("p.soft.small", `${plural(s.also, "other place")} use${s.also === 1 ? "s" : ""} it too.`));
  }
}
