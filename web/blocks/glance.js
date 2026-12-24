// "At a glance": the questions every repository comes down to, answered from its code (passes/glance.py), and the code to
// read line by line when it changes. Start here shows these first; the deeper pictures stay below them.
import { h, fill, icon, tile, button, prose, plural, base, points, pref } from "../lib.js";
import { due } from "./practice.js";

const VERB = /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|ALL|USE|WS)$/;
const STEP = { setup: "Set up", run: "Run", test: "Test" };
const ICON = { in: "route", pages: "screen", net: "outside", db: "shapes", files: "file", env: "config", procs: "script", services: "outside", storage: "page" };
const and = xs => xs.length < 2 ? xs.join("") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];

/** The name a person looks for: a way in by its own name, a method with its class, a file by its name, a route handler by its address. */
const label = x => x.door != null ? x.name : VERB.test(x.name) && x.why?.startsWith("answers ") ? x.why.slice(8) : x.kind === "module" ? base(x.path) : x.kind === "method" && x.qual ? x.qual : x.name;
const at = x => x.line ? [x.line, 0, x.line, 999] : x.span;

/** Rows that open the function, a few at first and the rest on asking. A name shown twice says where each one is. */
export function rows(cx, list, shown = 5, where = x => x.users ? `${plural(x.users, "user")}` : "") {
  const seen = new Map();
  list.forEach(x => seen.set(label(x), (seen.get(label(x)) || 0) + 1));
  const one = x => h("li", points(h("button.row", { type: "button", title: `${x.path}, line ${at(x)[0]}`, onclick: () => cx.fn(x.sid, x.path, at(x)) },
    tile(x.role, x.kind), h("b", label(x), seen.get(label(x)) > 1 && h("span.place", " ", x.path.split("/").slice(-2).join("/"))), h("span.where", where(x)),
    x.why && !(VERB.test(x.name) && x.why.startsWith("answers ")) && h("span.why", prose(x.why))), x.path, at(x)));
  const ul = h("ul.rows", list.slice(0, shown).map(one));
  const more = list.length > shown && h("button.link", { type: "button", onclick: () => { fill(ul, list.map(one)); more.remove(); } }, `Show all ${list.length}`);
  return [ul, more];
}

export function drawGlance(cx, g) {
  const o = cx.info.overview, num = (n, q, body, foot) => h("li.g-card", h("h3", h("span.g-no", n), q), body, foot && h("div.g-foot", foot));
  const go = (label, act) => h("button.link", { type: "button", onclick: act }, label, " ", icon("next", 10));

  // 1. run and test
  const t = g.run.tests;
  const step = s => h("li", h("span.g-tag", STEP[s.kind] || s.kind),
    h(s.from && s.line ? "button.g-cmd" : "span.g-cmd", s.from && s.line ? { type: "button", title: `${s.from}, line ${s.line}`, onclick: () => cx.show(s.from, [s.line, 0, s.line, 999]) } : {}, h("code", s.cmd)),
    h("span.g-note", s.guess ? prose(`Not written down: ${s.note}.`) : s.from && s.line ? `${s.from}, line ${s.line}` : s.from ? `${s.from}${s.note ? ": " + s.note.replace(/^runs /, "runs ") : ""}` : s.note || ""));
  const run = num(1, "How do I run it and test it?",
    [g.run.steps.length ? h("ul.g-steps", g.run.steps.map(step)) : h("p.soft", "Neither the README nor the package files say how to run it, and no way in shows it."),
      h("p.g-line", t.files ? `${plural(t.files, "test file")}${t.tools.length ? `, written for ${and(t.tools)}` : ""}${t.where ? `, most in ${t.where}` : ""}. Run them before and after a change.`
        : "No test files. To check a change, run it and look at what it does.")]);

  // 2. where it starts
  const starts = num(2, "Where does it start?", g.starts.length ? rows(cx, g.starts, 4, () => "") : h("p.soft", "No way in was found: nothing runs on its own, and nothing is handed out."),
    go("Learn it in order from the start", () => cx.go({ v: "order", from: null })));

  // 3. data shapes
  const sh = g.shapes;
  const shapeRows = sh.rows.map(x => ({ ...x, why: x.nfields ? `holds ${x.fields.join(", ")}${x.nfields > x.fields.length ? ` and ${x.nfields - x.fields.length} more` : ""}` : "" }));
  const shapes = num(3, "What are its main data shapes?",
    [h("p.g-line", "Most functions take these in, change them and hand them on. Learn them first."),
      sh.rows.length ? rows(cx, shapeRows, 5, x => x.files ? `in ${plural(x.files, "file")}` : "") : h("p.soft", "No classes, types or structs that other files use."),
      sh.ntables > 0 && h("p.g-line", `It keeps ${plural(sh.ntables, "table")}: `, sh.tables.slice(0, 12).map((x, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => cx.show(x.path, [x.line, 0, x.line, 999]) }, x.name)]), sh.ntables > 12 ? " and more." : ".")]);

  // 4. the outside world
  const said = x => x.key === "in" ? `${plural(x.total, "address", "addresses")}${x.changing ? `, ${x.changing} change things` : ""}` : x.key === "pages" ? plural(x.count, "page")
    : x.key === "env" ? `${plural(x.nnames || 0, "setting")}` : `${plural(x.count, "function")} in ${plural(x.files, "file")}`;
  const group = x => h("details.g-group", h("summary", icon(ICON[x.key] || "outside", 13), h("b", x.title), h("span", said(x))), h("p", x.about),
    x.names?.length > 0 && h("div.g-chips", x.names.map(n => h("code", n)), x.nnames > x.names.length && h("span.soft.small", `and ${x.nnames - x.names.length} more`)),
    x.rows.length > 0 && rows(cx, x.rows, 6),
    x.view && go(x.key === "in" ? "See every address" : "See the pages", () => cx.go({ v: x.view })));
  const outside = num(4, "Where does it touch the outside world?",
    g.outside.length ? [h("p.g-line", "Bugs and surprises cluster where code meets something it does not control. Open one to see the code."), h("div.g-groups", g.outside.map(group))]
      : h("p.soft", "Nothing: it reads no files, settings or network, as far as the code shows. It works on what it is given."));

  // 5. one action end to end
  const a = g.action;
  const action = num(5, "Which action should I follow end to end?",
    a ? [h("button.g-act", { type: "button", onclick: () => cx.go({ v: "journey", act: a.sid }) }, h("span.way-top", icon("play", 13), h("b", a.name)), h("span.way-text", prose(a.why)), h("span.way-go", "Follow it, function by function ", icon("next", 10))),
      h("p.g-line", "Guess each next step before you open it. Then run it with a breakpoint on the first line and step through.")]
      : h("p.soft", "No action to follow: no way in was found."),
    go("Pick another action", () => cx.go({ v: "journey" })));

  // 6. why it is like this
  const hi = g.history, gh = /^https:\/\/github\.com\//.test(o.origin || "");
  const why = num(6, "Why is it like this?",
    hi ? [h("p.g-line", `${plural(hi.count, "change")} kept${hi.count >= 300 ? " (the last 300 are read)" : ""}, from ${hi.first} to ${hi.last}. The files that change most are where the work is, and where to look first.`),
      hi.hot.length > 0 && h("ul.rows", hi.hot.slice(0, 5).map(f => h("li", h("button.row", { type: "button", onclick: () => cx.go({ v: "map", at: f.path, f: f.path, l: null }) }, tile("logic", "file"), h("b", base(f.path), " ", h("span.place", f.path.split("/").slice(-3, -1).join("/"))), h("span.where", `changed ${plural(f.n, "time")}`))))),
      hi.recent.length > 0 && h("details.g-group", h("summary", icon("clock", 13), h("b", "Lately"), h("span", plural(hi.recent.length, "change"))),
        h("ul.g-log", hi.recent.map(c => h("li", h("span.soft.num", c.date), " ", c.subject, h("span.soft.small", ` (${plural(c.nfiles, "file")})`)))))]
      : [h("p.g-line", "Git keeps the reasons: each change says what it did, and blame says which change wrote a line. " + (gh ? "A copy from GitHub comes without them." : "No .git folder was found here to read them from.")),
        h("p.g-line", gh ? "Its history is on GitHub. To see what a past change touched here, open it there, add .diff to its address, and paste that into Check a change."
          : ["In the repository, ", h("code", "git log --stat -n 20"), " lists the last changes, and ", h("code", "git show <id>"), " shows one. Paste one into Check a change to see what it touched here."]),
        gh && h("a.link", { href: `${o.origin}/commits`, target: "_blank", rel: "noopener" }, "Its history on GitHub ", icon("next", 10))],
    go("Check a change", () => cx.go({ v: "change" })));

  return h("ul.g-grid", run, starts, shapes, outside, action, why);
}

export function drawRisks(cx, g) {
  if (!g.risks.length)
    return h("p", "Nothing here signs anyone in, moves money, deletes saved data or runs work at the same time, as far as the code shows. The tests and how it behaves are enough to check a change.");
  return h("ul", g.risks.map((x, i) => h("li", h("details.g-risk", { open: i === 0 }, h("summary", h("b", x.title), h("span.badge", x.count ? plural(x.count, "place") : plural(x.npaths, "file")), h("span.g-why", x.about)),
    x.rows.length > 0 && rows(cx, x.rows, 8),
    x.paths?.length > 0 && [h("p.g-line", "Files that describe saved data:"), h("ul.rows", x.paths.slice(0, 12).map(p => h("li", h("button.row", { type: "button", onclick: () => cx.show(p, null) }, tile("shapes", "file"), h("b", base(p), " ", h("span.place", p.split("/").slice(-3, -1).join("/"))), h("span.where", ""))))) ]))));
}

/** What to do with 45 minutes, each step one click away. */
export function drawPlan(cx) {
  const step = (min, text, label, act) => h("li", h("span.g-min", min), h("span", prose(text)), button(label, act, { cls: "quiet" }));
  const waiting = due(pref.get("practice:" + cx.p.id, {})).length;
  return h("ol",
    step("10 min", `Practice: guess first, then look. The ones you miss come back on later days until they stick.${waiting ? ` ${plural(waiting, "question")} ${waiting === 1 ? "is" : "are"} due today.` : ""}`, "Practise", () => cx.go({ v: "practice" })),
    step("30 min", "Follow one action, guessing each step. Then change one line by hand, run it, and see what changed.", "Follow an action", () => cx.go({ v: "journey" })),
    step("5 min", "Tick the files you could explain to somebody, in the reading list below. Tomorrow, sketch one flow from memory before you look.", "To the list", () => document.querySelector(".read-list")?.scrollIntoView({ behavior: "smooth", block: "start" })));
}
