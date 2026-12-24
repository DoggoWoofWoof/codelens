// "Check a change": a diff laid over the open code (passes/change.py). For an agent's work, a pull request, or a past
// change read guess-first: what it touches, what needs a line-by-line read, who depends on it, which tests reach it.
// A pasted diff is read in this tab and goes nowhere else.
import { h, fill, icon, button, prose, plural, base, pref } from "../lib.js";
import { rows } from "./glance.js";

const KINDS = { code: "Code", test: "Tests", deps: "Packages", lock: "Package locks", schema: "Saved data shapes", build: "Build and deploy", settings: "Settings",
  docs: "Writing", style: "Looks", data: "Data", other: "Other files" };
const NOTE = {
  deps: "Check every package it adds: who makes it, and whether the code really needs it.",
  pins: "These force the version of a package that others bring in (overrides). Usually a security fix: check which warning it answers.",
  lock: "Usually follows the package list. A lock change on its own is worth asking about.",
  schema: "Rows already saved keep their old shape: check that old and new rows both still read.",
  build: "Changes how it is built or deployed: read every line.",
  settings: "Look for secrets: they belong in the environment, not in files.",
  test: "Read what the tests now expect: they are the change's own claim about what it does.",
};
const STATE = {
  after: "The code open here already holds this change.",
  before: "The code open here is from before this change: each part is shown where it would go.",
};
const hash = t => { let x = 5381; for (let i = 0; i < t.length; i++) x = (x * 33 + t.charCodeAt(i)) | 0; return (x >>> 0).toString(36); };
const name = x => x.kind === "module" ? base(x.path) : x.kind === "method" && x.qual ? x.qual : x.name;

export class ChangeView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text");
    this.el = h("div.view", h("div.scroll", this.main));
    this.draw();
  }

  show(now) {                                     // opened from a question page on one past commit: guess first, then check it
    if (!now || !now.c || now.c === this.from) return;
    this.from = now.c;
    fill(this.git, h("span.small", "A past commit, ", h("code", now.c.slice(0, 8)), ": write your guess above, then "),
      button("Check it", () => this.check({ git: now.c }), { cls: "main", icon: "check" }));
    this.guess.focus();
  }

  draw() {
    const cx = this.cx, o = cx.info.overview, gh = (o.origin || "").match(/^https:\/\/github\.com\/([\w.-]+\/[\w.-]+?)(?:\.git)?\/?$/);
    this.guess = h("textarea.ch-guess", { rows: 2, placeholder: "Which parts do you expect it to touch, and what could break?", "aria-label": "Your guess, before you look" });
    this.text = h("textarea.ch-text", { rows: 9, spellcheck: "false", placeholder: "diff --git a/src/app.ts b/src/app.ts\n@@ -12,6 +12,8 @@\n-  an old line\n+  a new line", "aria-label": "The change, as a diff" });
    this.git = h("div.ch-act");
    this.out = h("div.ch-out");
    this.past = h("div.ch-past");
    fill(this.main,
      h("h1", "Check a change"),
      h("p.lead", "Paste a change to see which parts it touches, which of them need a line-by-line read, who depends on them, and which tests reach them."),
      h("p.about", prose("Paste the output of `git diff` or `git show`, an agent's patch, or a pull request's diff (its address with `.diff` added). It is read in this tab and goes nowhere else.")),
      h("section", h("h2", "1. Guess first"), h("p", "Before you look, write what you expect. The gap between your guess and the answer is where you learn."), this.guess),
      h("section", h("h2", "2. The change"), this.text, h("div.ch-act", button("Check it", () => this.check({ diff: this.text.value }), { cls: "main", icon: "check" })), this.git),
      this.out,
      gh && h("section", h("h2", "Past changes, read guess-first"), h("p", "Read what a change says about itself, guess what it touched, then look. Merged pull requests come first; the newest is at the top."), this.past));
    cx.p.get("glance").then(g => {               // where there is history (git, or a local folder's .git read in the browser), offer its changes too
      const hi = g.history;
      if (!hi || this.from) return;             // opened on one commit: keep the guess-first prompt for it
      fill(this.git, h("span.soft.small", "From git here: "), button("The uncommitted work", () => this.check({ git: "work" }), { cls: "quiet" }), button("The last commit", () => this.check({ git: "last" }), { cls: "quiet" }),
        h("details.g-group", h("summary", icon("clock", 13), h("b", "An earlier commit"), h("span", plural(hi.recent.length, "change"))),
          h("ul.g-log", hi.recent.map(c => h("li", h("button.link", { type: "button", onclick: () => { this.about = [c.subject]; this.check({ git: c.sha }); } }, h("span.num", c.date), " ", c.subject))))));
    }).catch(() => {});
    if (gh) this.loadPast(gh[1]);
  }

  async check(body) {
    const cx = this.cx, key = hash(body.diff || body.git || ""), about = this.about;
    this.about = null;
    fill(this.out, h("p.soft", "Reading the change…"));
    let r;
    try { r = await cx.p.post("change", body); } catch (e) { fill(this.out, h("p.bad", `It could not be read: ${e.message || e}`)); return; }
    if (r.error) { fill(this.out, h("p.bad", prose(r.error))); return; }
    this.result(r, this.guess.value.trim(), key, about);
    this.out.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  result(r, guess, key, about = null) {
    const cx = this.cx, s = r.sum, code = r.parts.filter(x => !x.test), risky = code.filter(x => x.risks.length);
    const why = x => [x.new ? "new" : `+${x.added} −${x.removed}`, x.risks.map(k => `${k.title.toLowerCase()}: ${k.why}`).join("; "),
      x.kind === "module" ? "" : x.users ? `used by ${plural(x.users, "part")} in ${plural(x.user_files, "file")}` : "nothing else uses it",
      x.test ? "" : x.ntests ? `${plural(x.ntests, "test")} reach it` : x.kind === "module" ? "" : "no test reaches it",
      x.outside.length ? "reaches " + x.outside.map(k => k.title.toLowerCase()).join(", ") : ""].filter(Boolean).join(". ") + ".";
    const list = xs => xs.map(x => ({ ...x, line: x.first, why: why(x) }));
    const tests = new Map();
    code.forEach(x => x.tests.forEach(t => tests.set(t.sid, t)));
    const changedTests = r.files.filter(f => f.kind === "test");
    const adds = r.packages.filter(p => p.how !== "pins"), pins = r.packages.filter(p => p.how === "pins");
    const said = [];
    if (guess) {
      const g = guess.toLowerCase(), named = code.filter(x => x.name.length > 2 && g.includes(x.name.toLowerCase()) || base(x.path).length > 3 && g.includes(base(x.path).toLowerCase().replace(/\.\w+$/, "")));
      said.push(h("div.ch-guessed", h("b", "Your guess"), h("p", guess),
        h("p", code.length ? `You named ${named.length} of ${code.length === 1 ? "the one part" : `the ${code.length} parts`} it touches${named.length ? ": " + named.map(name).join(", ") : ""}.` : "It touches no functions."),
        risky.length > 0 && h("p", `${risky.length === 1 ? "The part" : `The ${risky.length} parts`} to read line by line: ${risky.slice(0, 8).map(name).join(", ")}${risky.length > 8 ? " and more" : ""}. Did you expect ${risky.length === 1 ? "it" : "them"}?`)));
    }
    const byKind = {};
    r.files.forEach(f => (byKind[f.kind] = byKind[f.kind] || []).push(f));
    const explain = h("textarea.ch-guess", { rows: 3, placeholder: "What it does. Why. What could break.", "aria-label": "The change in three sentences", oninput: e => pref.set("explain:" + key, e.target.value) });
    explain.value = pref.get("explain:" + key, "");
    fill(this.out,
      h("section", h("h2", "What it touches"),
        h("p.ch-sum", `${plural(s.files, "file")}, +${s.added.toLocaleString()} −${s.removed.toLocaleString()}. It touches ${plural(s.parts, "part")} of the code; `,
          h("b", `${s.risky} need${s.risky === 1 ? "s" : ""} a line-by-line read`), `; ${s.untested ? `${s.untested} have no test that reaches them` : "every part has a test that reaches it"}.`),
        h("p.soft", STATE[r.state] || "", s.lost ? ` ${plural(s.lost, "piece")} could not be found in the code open here: it has changed since.` : ""),
        (about || r.message.length > 0) && h("blockquote.ch-msg", (r.message.length ? r.message : about).slice(0, 12).map(l => h("p", l)))),
      said,
      risky.length > 0 && h("section", h("h2", "Read these line by line"), h("p", "Mistakes cost most here: sign-in, money, deleting data, inputs from outside, saved shapes, work running at the same time."), rows(cx, list(risky), 8, () => "")),
      adds.length > 0 && h("section", h("h2", "Packages it adds"), h("p", NOTE.deps), h("div.g-chips", adds.map(p => h("code", { title: p.file }, p.name)))),
      pins.length > 0 && h("section", h("h2", "Versions it pins"), h("p", NOTE.pins), h("div.g-chips", pins.map(p => h("code", { title: p.file }, p.name)))),
      code.length > 0 && h("section", h("h2", "Every part it touches"), h("p", "The riskiest first. Open one to see its code; the lines the change touches are marked there."), rows(cx, list(code), 12, () => "")),
      h("section", h("h2", "Tests to run"),
        tests.size ? [h("p", "These tests reach the parts it touches. Run them before and after."), rows(cx, [...tests.values()].map(t => ({ ...t, why: "" })), 8, () => "")]
          : h("p", code.length ? "No test reaches the parts it touches. Run it by hand and look, or write a test that shows the change working." : "It changes no code."),
        changedTests.length > 0 && h("p.g-line", `It also changes ${plural(changedTests.length, "test file")}: ${changedTests.map(f => base(f.path)).join(", ")}. ${NOTE.test}`)),
      h("section", h("h2", "Files"), h("ul.ch-files", Object.entries(byKind).map(([k, fs]) => h("li", h("b", KINDS[k] || k), " ", h("span.soft", plural(fs.length, "file")), NOTE[k] && h("p.g-line", NOTE[k]),
        h("ul", fs.map(f => h("li", f.status === "deleted" ? h("span", f.path) : h("button.link", { type: "button", onclick: () => cx.show(f.path, null) }, f.path), " ",
          h("span.soft.small", `${f.status === "added" ? "new, " : f.status === "deleted" ? "deleted, " : f.status === "renamed" ? `renamed from ${f.old}, ` : ""}+${f.added} −${f.removed}`)))))))),
      h("section", h("h2", "3. Explain it in three sentences"), h("p", "What it does, why, and what could break. If you cannot, do not merge it yet: ask for a walk-through, and check what you are told against the code."), explain));
  }

  async loadPast(repo) {
    const api = `https://api.github.com/repos/${repo}`;
    fill(this.past, h("p.soft", "Asking GitHub for its recent changes…"));
    const get = async (url, diff) => {
      const res = await fetch(url, { headers: { Accept: diff ? "application/vnd.github.diff" : "application/vnd.github+json" } });
      if (res.status === 403 || res.status === 429) throw new Error("GitHub's limit for this hour was reached. Try again later, or paste a diff above.");
      if (!res.ok) throw new Error(`GitHub answered ${res.status}.`);
      return diff ? res.text() : res.json();
    };
    try {
      let items = (await get(`${api}/pulls?state=closed&sort=updated&direction=desc&per_page=30`)).filter(p => p.merged_at).slice(0, 12)
        .map(p => ({ title: p.title, body: p.body || "", date: p.merged_at.slice(0, 10), url: p.html_url, diff: `${api}/pulls/${p.number}`, tag: `#${p.number}` }));
      if (!items.length)
        items = (await get(`${api}/commits?per_page=12`)).map(c => ({ title: c.commit.message.split("\n")[0], body: c.commit.message.split("\n").slice(1).join("\n").trim(),
          date: (c.commit.committer?.date || "").slice(0, 10), url: c.html_url, diff: `${api}/commits/${c.sha}`, tag: c.sha.slice(0, 7) }));
      fill(this.past, items.length ? h("ul.ch-pasts", items.map(x => this.pastItem(x, get))) : h("p.soft", "GitHub lists no changes for it."));
    } catch (e) {
      fill(this.past, h("p.soft", e.message || String(e)));
    }
  }

  pastItem(x, get) {
    const guess = h("textarea.ch-guess", { rows: 2, placeholder: "Your guess: which files and functions did it touch?", "aria-label": `Your guess for ${x.title}` });
    const look = button("Show what it touched", async () => {
      look.disabled = true;
      try {
        const diff = await get(x.diff, true);
        this.guess.value = guess.value;
        this.about = [x.title, ...x.body.split("\n").slice(0, 10)];
        await this.check({ diff });
      } catch (e) { look.replaceWith(h("p.soft", e.message || String(e))); }
      look.disabled = false;
    }, { cls: "quiet", icon: "eye" });
    return h("li", h("details.ch-pastx", h("summary", h("span.num.soft", x.date), " ", h("b", x.title), " ", h("span.soft.small", x.tag)),
      x.body && h("div.ch-body", x.body.split("\n").slice(0, 14).map(l => h("p", l))), guess, h("div.ch-act", look, h("a.link", { href: x.url, target: "_blank", rel: "noopener" }, "On GitHub ", icon("next", 10)))));
  }
}
