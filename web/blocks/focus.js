// "Focus": one thing a person names, explained as a short path with a finish line (passes/focus.py).
// Type a word ("atlas", "notes", a folder). The page answers in the order you would ask: what its authors say it is, where
// it lives, how it is entered, what it talks to, which files to read, then a check made only from this part. Finishing the
// check records what you got right, so coming back shows where you stopped and what you can already say.
import { h, fill, icon, button, prose, plural, pref } from "../lib.js";

// the same symptom words passes/ask.py knows; the server decides, this only saves a call for a plain word
const QUESTION = /\b(slow|snapp|fast|quick|latenc|lag|speed|perf|cost|cheap|expensive|spend|token|budget|hang|stuck|indefinite|forever|never|freez|spin|infinite|long|load|blank|empty|broken|break|error|fail|crash|missing|show|appear|work|wrong|stale|duplicate|reset|jump|flicker|lose|lost|disappear|revert|vanish|add|intermediate|progress)/i;

export class FocusView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.focus");
    this.el = h("div.view", h("div.scroll", this.main));
    this.q = null;
  }

  show(now) {
    const q = (now.q || "").trim();
    if (q === this.q && (this.o || this.a)) return;
    this.q = q;
    q ? this.load(q) : this.empty();
  }

  box(value = "") {
    const input = h("input.f-q", { type: "search", value, placeholder: "a word (atlas, auth) or a question (why is the report slow?)", "aria-label": "What to understand" });
    const go = () => input.value.trim() && this.cx.go({ v: "focus", q: input.value.trim() });
    input.addEventListener("keydown", e => e.key === "Enter" && go());
    return h("div.f-box", input, button("Explain", go, { icon: "next", cls: "main" }));
  }

  async empty() {
    fill(this.main, h("h1", "Understand one thing"), h("p.lead", "Name it and get a short path through just that part, ending with a check."), this.box());
    try {
      const o = await this.cx.p.get("focus", { q: "" });
      this.main.append(h("p.small.soft", "Try one of its parts: "), h("div.f-chips", o.suggest.map(w => h("button.chip", { type: "button", onclick: () => this.cx.go({ v: "focus", q: w }) }, w))));
    } catch (e) { /* the box alone still works */ }
  }

  async load(q) {
    fill(this.main, h("h1", q), this.box(q), h("p.soft", "Gathering everything about it…"));
    if (QUESTION.test(q) && q.trim().includes(" ")) {
      let a = null;
      for (let i = 0; i < 20 && this.main.isConnected; i++) {   // still reading the repository (409): wait for it, never fall back early
        try { a = await this.cx.p.get("ask", { q }); break; } catch (e) {
          if (e.status !== 409) break;
          await new Promise(r => setTimeout(r, 1500));
        }
      }
      if (a && a.question) {
        try { this.a = a; this.o = { q, steps: [] }; return this.drawAsk(); } catch (e) { console.error(e); /* a drawing fault: logged, then the plain explanation */ }
      }
    }
    this.a = null;
    try {
      this.o = await this.cx.p.get("focus", { q });
    } catch (e) {
      fill(this.main, h("h1", q), this.box(q), h("p.soft", `Could not look it up: ${e.message || e}`));
      return;
    }
    this.draw();
  }

  at(path, line) {
    return h("button.link", { type: "button", onclick: () => this.cx.show(path, line ? [line, 0, line, 999] : null) }, line ? `${path}:${line}` : path);
  }

  state() { return pref.get(`focus:${this.o.q.toLowerCase()}`, { done: {}, score: null }); }
  save(s) { pref.set(`focus:${this.o.q.toLowerCase()}`, s); }

  draw() {
    const o = this.o, cx = this.cx;
    if (!o.found) {
      fill(this.main, h("h1", o.q), this.box(o.q), h("p", `Nothing here is named \u201c${o.q}\u201d.`),
        h("div.f-chips", o.suggest.map(w => h("button.chip", { type: "button", onclick: () => cx.go({ v: "focus", q: w }) }, w))));
      return;
    }
    const s = this.state();
    const step = (i, title, body) => {
      const st = o.steps[i];
      return h("section.f-step" + (s.done[i] ? ".done" : ""), { id: `fs-${i}` },
        h("h2", h("span.f-no", i + 1), " ", title),
        body,
        st && st.ask && h("p.f-ask", icon("help", 12), " ", st.ask),
        st && st.ask && h("label.f-tick", h("input", { type: "checkbox", checked: !!s.done[i], onchange: e => { const n = this.state(); n.done[i] = e.target.checked; this.save(n); e.target.closest(".f-step").classList.toggle("done", e.target.checked); this.meter(); } }), " I can answer that without looking"));
    };
    const sections = [];
    let i = 0;
    if (o.said.length) sections.push(step(i++, "What its authors say it is", h("ul.f-said", o.said.map(x => h("li", h("q", x.text), " ", h("span.soft.small", this.at(x.path)))))));
    if (o.routes.length || o.pages.length || o.mains.length) sections.push(step(i++, "How it is entered", [
      o.parts.length > 0 && h("p", "It lives in ", o.parts.map((p, k) => [k ? ", " : "", h("code", p.path + "/"), h("span.soft.small", ` ${plural(p.files, "file")}, ${p.side}`)]), "."),
      o.routes.length > 0 && [h("p", `${plural(o.nroutes, "address", "addresses")} it answers, most asked first:`),
        h("ul.f-routes", o.routes.slice(0, 10).map(r => h("li", h("code", r.method), " ", h("code", r.path), " ", r.handler ? h("button.link.small", { type: "button", onclick: () => cx.fn(r.handler, r.file, r.line ? [r.line, 0, r.line, 999] : null) }, r.handler.split("::").pop()) : this.at(r.file, r.line), r.callers ? h("span.soft.small", ` asked from ${plural(r.callers, "place")}`) : null)))],
      o.pages.length > 0 && h("p", "Screens: ", o.pages.map((p, k) => [k ? ", " : "", h("button.link", { type: "button", onclick: () => cx.fn(p.sid, p.file, null) }, p.path)])),
      o.mains.length > 0 && h("p", "Run on its own: ", o.mains.map((m, k) => [k ? ", " : "", this.at(m)]))]));
    const talk = [["Its screens ask its server", o.between.map(x => [`${x.from}/ → ${x.to}/`, x.n])], ["Asked by", o.asks_in], ["Asks", o.asks_out], ["Imported by", o.used_by], ["Imports", o.uses], ["Packages", o.packages]].filter(([, v]) => v.length);
    if (talk.length) sections.push(step(i++, "What it talks to", h("dl.f-talk", talk.map(([k, v]) => [h("dt", k), h("dd", v.map(([a, n], j) => [j ? ", " : "", h("code", a), h("span.soft.small", ` ${n}`)]))]))));
    if (o.key.length) sections.push(step(i++, "Where to read", [
      h("ol.f-key", o.key.slice(0, 6).map(x => h("li", this.at(x.path), h("span.soft.small", ` used by ${x.users}, ${x.lines} lines`), x.doc && h("div.small", prose(x.doc))))),
      o.shapes.length > 0 && h("p", "Its data: ", o.shapes.slice(0, 6).map((x, k) => [k ? ", " : "", h("button.link", { type: "button", onclick: () => cx.fn(x.sid, x.path, null) }, x.name)])),
      o.features.length > 0 && h("p", "Features that use it: ", o.features.map((f, k) => [k ? ", " : "", h("button.link", { type: "button", onclick: () => cx.go({ v: "features", ft: f.id }) }, f.name)])),
      h("p.small.soft", o.ntests ? ["Tests: ", o.tests.slice(0, 4).map((t, k) => [k ? ", " : "", this.at(t)]), o.ntests > 4 ? ` and ${o.ntests - 4} more` : ""] : "No tests reach it."),
      o.docs.length > 0 && h("p.small.soft", "Docs that mention it: ", o.docs.slice(0, 4).map((d, k) => [k ? ", " : "", this.at(d.path)]))]));
    this.check = h("section.f-step.f-check", { id: "fs-check" }, h("h2", h("span.f-no", i + 1), " Check yourself"), h("p", "Six questions made only from this part. Pick before you look; the answer shows the line that proves it."),
      button(s.score ? `Again (last time ${s.score.right} of ${s.score.of})` : "Start the check", () => this.quiz(), { icon: "next", cls: "main" }));
    fill(this.main,
      h("h1", o.q),
      this.box(o.q),
      h("p.lead", `${plural(o.nfiles, "file")}, ${o.lines.toLocaleString()} lines` + (o.parts.length > 1 ? ` in ${o.parts.length} places` : "") + `. ${sections.length + 1} steps, about ${Math.max(15, 8 * sections.length + 10)} minutes.`),
      this.bar = h("div"),
      h("p.small.soft", button("Copy tutor brief for this", e => this.copy(e.currentTarget), { icon: "script" }), " paste into Claude with skills/repo-tutor to be taught it by questions."),
      sections, this.check);
    this.meter();
  }

  // a question: the code that decides it, in the order an engineer works the problem (passes/ask.py)
  drawAsk() {
    const a = this.a, cx = this.cx, key = `ask:${a.q.toLowerCase()}`;
    const st = () => pref.get(key, {});
    const gone = x => x.removed ? h("span.f-gone.small", { title: "From the history of every repository you have read with codelens learn" }, ` past fixes took out lines like this ${x.removed}×`) : null;
    const code = (x, lens) => h("li", this.at(x.path, x.line), " ", h("code.small", x.text), gone(x), this.judge(lens, x.text));
    const sections = [];
    const step = (title, body, ask) => {
      const i = sections.length, done = !!st()[i];
      sections.push(h("section.f-step" + (done ? ".done" : ""), h("h2", h("span.f-no", i + 1), " ", title), body,
        ask && h("p.f-ask", icon("help", 12), " ", ask),
        h("label.f-tick", h("input", { type: "checkbox", checked: done, onchange: e => { const n = st(); n[i] = e.target.checked; pref.set(key, n); e.target.closest(".f-step").classList.toggle("done", e.target.checked); this.askMeter(); } }), " I can point to this in the code and say what it does")));
    };
    if (a.enter.length) step("Where one run starts", [h("p", "Follow one real run from here before changing anything."),
      h("ul.f-routes", a.enter.map(e => h("li", h("span.soft.small", e.kind + " "), e.sid ? h("button.link", { type: "button", onclick: () => cx.fn(e.sid, e.path, e.line ? [e.line, 0, e.line, 999] : null) }, e.text) : this.at(e.path, e.line), e.sid ? h("span.soft.small", ` ${e.path}:${e.line}`) : e.kind === "screen" ? h("span.soft.small", ` ${e.text}`) : null)))],
      "Which function runs first, and which one sends the work away?");
    for (const lib of a.libs.filter(l => l.knobs.length)) {
      const by = {};
      for (const k of lib.knobs) (by[k.on] = by[k.on] || []).push(k);
      step(`What you need to know of ${lib.pkg}`, [h("p", "Not the whole library: the options this code actually sets. Look each one up in its docs; those are the knobs you can turn."),
        h("dl.f-talk", Object.entries(by).map(([on, ks]) => [h("dt", h("code", on)), h("dd", ks.map((k, j) => [j ? ", " : "", h("button.link", { type: "button", onclick: () => cx.show(k.path, [k.line, 0, k.line, 999]) }, k.name)]))]))],
        `For each option above: what happens if it doubles, or is removed?`);
    }
    for (const lv of a.levers) step(lv.title, [h("p", lv.why), h("ul.f-routes", lv.hits.map(x => code(x, lv.id))),
      lv.hidden > 0 && h("p.small.soft", `${plural(lv.hidden, "line")} of a form you ruled out before ${lv.hidden === 1 ? "is" : "are"} hidden.`),
      lv.n > lv.hits.length && h("p.small.soft", `${lv.n} such lines in ${plural(lv.files, "file")}; these are the ones in the most used code.`)], lv.ask);
    if (a.suspects.length) step("Suspects", [h("p", "Lines that look like the symptom itself. Check each one."),
      h("ul.f-routes", a.suspects.map(x => h("li", this.at(x.path, x.line), " ", h("span.soft.small", x.why), gone(x), h("div", h("code.small", x.text)), this.judge(x.lens, x.text))))],
      "Which of these could cause what you were asked about, and how would you prove it?");
    const mv = a.moves || [], general = new Set(mv.map(m => m.move));
    // moves: what fixes did to the code's structure, learned across repositories (passes/moves.py, history.fix_moves)
    const across = mv.filter(m => m.scope !== "repo"), own = mv.filter(m => m.scope === "repo");
    const syms = list => [...new Set(list.map(m => m.for))].join(" and ");
    const move = m => h("li", h("b", m.move),
      h("span.soft.small", ` fixes for ${m.for}: ${m.made} of ${plural(m.funcs, "function")}, ${m.lift}× as often as other fixes` +
        (m.scope === "repo" ? " here, in both halves of this repository's history" :
          `; more often in ${m.repos} of the ${plural(m.of, "repository", "repositories")} with enough fixes to tell, less often in ${m.against || 0}`) +
        (m.here ? `; ${m.here} of the past fixes below made it` : "")),
      m.sites.length ? h("ul.small", m.sites.map(x => h("li", this.at(x.path, x.line), " ", h("code.small", x.text)))) : null);
    if (mv.length) step("What fixes do", [
      across.length ? [h("p", `What past fixes for ${syms(across)} did to the code, more often than other fixes, in at least two of the ${plural(a.learned.repos, "repository", "repositories")} you have read.` +
        " Counted over the functions they changed" + (mv.some(m => m.sites.length) ? ". Under a move that can be looked for, the places here where it could be made:" : ":")),
        h("ul.f-routes", across.map(move))] : null,
      own.length ? [h("p", `What this repository's own fixes for ${syms(own)} did, more often than its other fixes, in both the older and the newer half of its history:`),
        h("ul.f-routes", own.map(move))] : null],
      "Which of these moves would fix what you were asked about, and where would you make it?");
    const commit = c => h("li", h("span.soft.small", `${c.date} ${c.sha.slice(0, 8)} `), c.subject,
      c.targets && c.targets.length ? h("div.small.soft", "Targeted: ", c.targets.slice(0, 4).map((t, j) => [j ? ", " : "", h("code", t.split("::")[1]), ` in ${t.split("::")[0].split("/").pop()}`])) : null,
      h("details.f-peek", h("summary.small", "What it changed"),
        c.moves && c.moves.length ? h("p.small", "Moves: ", c.moves.slice(0, 8).map((m, j) => [j ? ", " : "", general.has(m) ? h("b", { title: "A move fixes make in many repositories" }, m) : m])) : null,
        c.lines.length ? h("ul.f-diff", c.lines.slice(0, 4).map(l => h("li", h("code.small" + (l.sign === "+" ? ".f-add" : ".f-del"), `${l.sign} ${l.text}`), h("span.soft.small", ` ${l.path.split("/").pop()}`)))) : null,
        h("p.small", button("Read the whole diff, guess first", () => cx.go({ v: "change", c: c.sha, q: null }), { cls: "quiet", icon: "eye" }))));
    const hot = a.hot || [];
    if ((a.fixed && a.fixed.length) || hot.length) step("How it broke before", [
      hot.length ? [h("p", "The files here that needed the most fixes. Code that broke before is where it breaks again:"),
        h("ul.f-routes", hot.map(x => h("li", this.at(x.path, 1), h("span.soft.small", ` ${plural(x.fixes, "fix", "fixes")}` + (x.refines ? `, tidied ${x.refines}×` : "")))))] : null,
      a.fixed && a.fixed.length ? [h("p", "Past fixes in these files, from git history. Guess what each one changed and why that fixed it, then open it."),
        h("ul.f-routes.f-past", a.fixed.map(commit))] : null],
      "Could the problem you were asked about be one of these coming back? What would tell you?");
    const ad = a.added;
    if (ad && ad.recipe && (ad.commits.length || ad.recipe.length)) step("How features were added", [
      h("p", ad.from === "here" ? "Past features in these files. Most of them changed these kinds of file together:" : "No past feature here; across the repositories you have read, features changed these kinds of file together:"),
      h("ul.small", ad.recipe.map(r => h("li", `${r.roles} (${Math.round(r.share * 100)}% of ${plural(r.n, "feature")})`))),
      ad.commits.length ? h("ul.f-routes.f-past", ad.commits.map(commit)) : null],
      "For the feature you were asked to add: which files will you change, and in what order?");
    this.o = { q: a.q, steps: sections.map(() => ({})), parts: a.parts, files: a.files };
    this.check = a.parts.length || a.files.length ? h("section.f-step.f-check", { id: "fs-check" }, h("h2", h("span.f-no", sections.length + 1), " Check yourself"),
      h("p", "Questions made only from this part, to show you know your way around it."), button("Start the check", () => this.quiz(), { icon: "next", cls: "main" })) : null;
    fill(this.main,
      h("h1", a.q), this.box(a.q),
      h("p.lead", (a.topic ? [`About `, h("code", a.topic), ` (${plural(a.nfiles, "file")})`] : `Across the whole repository`), a.symptoms.length ? `, read for: ${a.symptoms.join(", ")}.` : "."),
      h("div.f-said", h("p", h("b", "How to work it")), h("ol", a.order.map(x => h("li", x)))),
      this.abar = h("div"),
      h("p.small.soft", button("Copy tutor brief for this", e => this.copyAsk(e.currentTarget), { icon: "script" }), " paste into Claude with skills/repo-tutor to be taught it by questions."),
      sections, this.gate(), this.check, this.teachBox());
    this.askMeter();
  }

  // "Real cause" / "Not it": kept in ~/.codelens/learned.json and used on every project after (passes/explainback.py)
  judge(lens, text) {
    const out = h("span.f-judge");
    const send = async v => {
      try { await this.cx.p.post("verdict", { lens, text, verdict: v }); fill(out, h("span.soft.small", v === "real" ? " kept as a real cause" : " kept as not it")); }
      catch (e) { fill(out, h("span.soft.small", " could not keep it")); }
    };
    fill(out, h("button.link.small", { type: "button", title: "This turned out to cause it. Levers like it will rank higher in every project.", onclick: () => send("real") }, "Real cause"),
      h("span.soft.small", " · "), h("button.link.small", { type: "button", title: "Checked, and this was not it. After three, lines of this form stop showing.", onclick: () => send("not") }, "Not it"));
    return out;
  }

  // the finish line: your own cause chain, checked line by line against the code; no model involved
  gate() {
    const a = this.a, key = `ask:${a.q.toLowerCase()}`, saved = pref.get(key + ":chain", {});
    const chain = h("textarea.f-chain", { rows: 5, placeholder: "One step a line: path:line, then what happens there in the names on that line. For example:\nsrc/screens/Report.tsx:42 onPress calls startReport with the filters\nsrc/api/reports.ts:17 startReport posts to /api/reports and awaits the reply\nbackend/routers/reports.py:88 create_report waits for the model with no timeout" }, saved.chain || "");
    const exp = h("input.f-q", { placeholder: "The experiment: what you would log, time or test, and at which file:line", value: saved.experiment || "" });
    const wi = h("input.f-q", { placeholder: "What if your cause were wrong: what else would you expect to see?", value: saved.whatif || "" });
    const res = h("div.f-result");
    const run = async () => {
      const body = { q: a.q, chain: chain.value, experiment: exp.value, whatif: wi.value, start: a.enter.map(e => e.path) };
      pref.set(key + ":chain", body);
      fill(res, h("p.soft", "Checking against the code…"));
      let R;
      try { R = await this.cx.p.post("explain", body); } catch (e) { fill(res, h("p.soft", `Could not check: ${e.message || e}`)); return; }
      fill(res, h("ol.f-steps", R.steps.map(st => h("li" + (st.ok ? ".ok" : ".bad"), st.ok ? "✓ " : "✗ ", st.path ? this.at(st.path, st.line) : h("span", st.raw.slice(0, 60)),
          st.link && h("span.soft.small", ` (${st.link})`), st.text && h("div", h("code.small", st.text)),
          st.why.map(w => h("div.small", w)), st.note && h("div.small.soft", st.note)))),
        R.gaps.length > 0 && h("ul.f-gaps", R.gaps.map(g => h("li.small", g))),
        R.done && h("p", h("b", "Every step holds in the code. "), "Now run the experiment: until it agrees, this is a well-founded guess, not a finding."));
      const n = pref.get(key, {}); n.explained = !!R.done; pref.set(key, n); this.askMeter();
    };
    return h("section.f-step.f-gate", h("h2", h("span.f-no", "✎"), " Explain it back"),
      h("p", "Write the cause in your own words as a chain from what starts it to what you see. Each step is checked against the code: the line exists, your words are on it or in its function, and the run can really get from one step to the next. A suspect is not a finding until this holds and the experiment agrees."),
      chain, exp, wi, h("p", button("Check my explanation", run, { icon: "next", cls: "main" })), res);
  }

  // patterns of your own: a house retry helper, a client this codebase spells its own way; found in every project after
  teachBox() {
    const lens = h("input.f-q", { placeholder: "kind, e.g. retry or network (or a new one)" });
    const pat = h("input.f-q", { placeholder: "pattern, e.g. withRetry\\(|callWarehouse\\(" });
    const note = h("input.f-q", { placeholder: "why it matters (optional)" });
    const out = h("p.small.soft");
    const send = async () => {
      try {
        const R = await this.cx.p.post("teach", { lens: lens.value.trim(), pattern: pat.value, note: note.value });
        out.textContent = R.ok ? `Kept. ${plural(R.added.length, "pattern")} of yours are now looked for in every project; ask again to see them.` : R.error;
      } catch (e) { out.textContent = `Could not keep it: ${e.message || e}`; }
    };
    const box = h("details.f-teach", h("summary", "Teach it a pattern"), h("p.small", "When you find a lever CodeLens missed, add its pattern once."), lens, pat, note, h("p", button("Keep", send, {})), out);
    this.cx.p.get("memory", {}).then(m => box.append(h("p.small.soft", `Learned so far: ${Object.values(m.lenses).reduce((t, v) => t + (v.real || 0) + (v.not || 0), 0)} verdicts, ${plural(m.added.length, "pattern")} you added, ${plural(m.chains, "explanation")} that held. Kept in ${m.where}; it is a plain file you can read, edit and carry.`))).catch(() => {});
    return box;
  }

  askMeter() {
    const n = this.main.querySelectorAll(".f-step:not(.f-check):not(.f-gate)").length + 1, explained = !!pref.get(`ask:${this.a.q.toLowerCase()}`, {}).explained;
    const done = this.main.querySelectorAll(".f-step.done").length + (explained ? 1 : 0);
    fill(this.abar, h("div.small.soft.num", done >= n ? "Finished: you explained the cause and every step holds in the code. Now prove it with the experiment." : explained ? `${done} of ${n} steps` : `${done} of ${n} steps; it finishes when your explanation holds`), h("div.meter", h("i", { style: { width: 100 * done / Math.max(1, n) + "%" } })));
  }

  async copyAsk(btn) {
    try {
      const { markdown } = await this.cx.p.get("ask_brief", { q: this.a.q });
      await navigator.clipboard.writeText(markdown);
      btn.lastChild.textContent = "Copied";
    } catch (e) { btn.lastChild.textContent = "Could not copy"; }
  }

  meter() {
    if (this.a) return this.askMeter();
    const s = this.state(), n = this.o.steps.length, done = Object.values(s.done).filter(Boolean).length + (s.score && s.score.right >= Math.ceil(s.score.of * 0.66) ? 1 : 0);
    fill(this.bar, h("div.small.soft.num", done >= n ? "Finished: you can explain this part." : `${done} of ${n} steps`), h("div.meter", h("i", { style: { width: 100 * Math.min(done, n) / n + "%" } })));
  }

  async quiz() {
    const o = this.o;
    const scope = o.parts.map(p => p.path).concat(o.files).join(",");
    fill(this.check, h("h2", "Check yourself"), h("p.soft", "Making questions…"));
    let R;
    try { R = await this.cx.p.get("practice", { scope, seed: Date.now() % 100000 }); } catch (e) { fill(this.check, h("h2", "Check yourself"), h("p.soft", `Could not make questions: ${e.message || e}`)); return; }
    const qs = R.questions;
    if (!qs.length) { fill(this.check, h("h2", "Check yourself"), h("p.soft", "This part is too small to make questions from.")); return; }
    const got = [];
    const ask = k => {
      if (k >= qs.length) return finish();
      const q = qs[k];
      let said = null;
      const card = h("div.p-card");
      const draw = () => fill(card,
        h("div.small.soft", `${k + 1} of ${qs.length}`), h("p.p-ask", prose(q.ask)),
        h("ol.p-opts", q.choices.map((c, j) => h("li", h("button.p-opt" + (said != null && j === q.answer ? ".p-right" : said != null && j === said ? ".p-wrong" : ""), { type: "button", disabled: said != null, onclick: () => { said = j; got[k] = j === q.answer; draw(); } }, prose(c.text), c.note && h("span.soft.small", ` ${c.note}`))))),
        said != null && h("div.p-why", h("b", said === q.answer ? "Right. " : "Not that one. "), prose(q.why), " ", q.show && q.show.path ? this.at(q.show.path, q.show.span ? q.show.span[0] : 0) : null),
        said != null && button(k + 1 < qs.length ? "Next" : "See the result", () => ask(k + 1), { icon: "next", cls: "main" }));
      draw();
      fill(this.check, h("h2", "Check yourself"), card);
    };
    const finish = () => {
      const right = got.filter(Boolean).length, s = this.state();
      s.score = { right, of: qs.length, at: Date.now() };
      this.save(s);
      const pass = right >= Math.ceil(qs.length * 0.66);
      fill(this.check, h("h2", pass ? "You learned it" : "Nearly"),
        h("p.lead", `${right} of ${qs.length} right.`),
        pass ? h("p", "You can now say what it is for, how it is entered, what it talks to and where to start reading. Come back in a few days and take the check again: remembering later is what makes it stick.")
          : h("p", "Read the steps you missed again (each wrong answer showed its line), then take the check once more."),
        h("ul.p-list", qs.map((q, k) => h("li" + (got[k] ? ".ok" : ".no"), icon(got[k] ? "check" : "close", 12), " ", prose(q.ask), h("span.soft", prose(" " + q.choices[q.answer].text))))),
        h("p", button("Again", () => this.quiz(), { icon: "next" }), " ", button("Understand something else", () => this.cx.go({ v: "focus", q: "" }), {})));
      this.meter();
    };
    ask(0);
  }

  async copy(btn) {
    const label = btn.querySelector("span") || btn, was = label.textContent;
    try {
      const { markdown } = await this.cx.p.get("focus_brief", { q: this.o.q });
      await navigator.clipboard.writeText(markdown);
      label.textContent = "Copied";
    } catch (e) { label.textContent = "Could not copy"; }
    setTimeout(() => { label.textContent = was; }, 1800);
  }
}
