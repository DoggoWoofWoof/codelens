// "Focus": one thing a person names, explained as a short path with a finish line (passes/focus.py).
// Type a word ("ultra", "notes", a folder). The page answers in the order you would ask: what its authors say it is, where
// it lives, how it is entered, what it talks to, which files to read, then a check made only from this part. Finishing the
// check records what you got right, so coming back shows where you stopped and what you can already say.
import { h, fill, icon, button, prose, plural, pref } from "../lib.js";

export class FocusView {
  constructor(cx) {
    this.cx = cx;
    this.main = h("div.sheet-text.focus");
    this.el = h("div.view", h("div.scroll", this.main));
    this.q = null;
  }

  show(now) {
    const q = (now.q || "").trim();
    if (q === this.q && this.o) return;
    this.q = q;
    q ? this.load(q) : this.empty();
  }

  box(value = "") {
    const input = h("input.f-q", { type: "search", value, placeholder: "a word, a folder or an address: ultra, auth, notes…", "aria-label": "What to understand" });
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

  meter() {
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
