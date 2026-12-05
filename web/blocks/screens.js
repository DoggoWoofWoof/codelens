// The screens of a web or phone app, drawn from its code and usable: a click runs the real handler in CodeLens's own evaluator,
// and everything that happens is listed with the line that did it.
import { h, fill, button, engine, choices, base, notice, points, bus, covers, pref, clip } from "../lib.js";
import { tip } from "./graph.js";

const WORD = { handler: "Runs", state: "State", request: "Request", goto: "Goes to", store: "Remembers", alert: "Message", timer: "Timer", error: "Error", warn: "Note", prop: "Calls up", server: "Server" };
const SIZES = { wide: [1280, "Laptop", "screen"], tablet: [820, "Tablet", "page"], phone: [390, "Phone", "phone"] };
const STATE = { state: "state", ref: "ref", form: "form field", store: "shared store", global: "global", localStorage: "browser storage" };

export class ScreensView {
  constructor(cx) {
    this.cx = cx;
    this.pages = h("select", { "aria-label": "Which screen", style: { "max-width": "230px" }, onchange: e => cx.go({ pg: e.target.value }) });
    this.url = h("input", { type: "text", "aria-label": "Address", spellcheck: "false", onkeydown: e => { if (e.key === "Enter") this.do({ do: "visit", url: this.url.value }); } });
    this.pick = choices([["use", "Use it", "Click and type: the code behind it runs", "hand"], ["point", "Point at it", "Click anything to see the code that draws it", "eye"]], "use", k => this.mode(k), "What a click does");
    this.size = choices(Object.entries(SIZES).map(([k, [, n, ic]]) => [k, "", n, ic]), "wide", k => { this.wide = k; pref.set("size:" + cx.p.id, k); this.fit(); }, "Screen size");
    this.frame = h("iframe", { sandbox: "allow-scripts", title: "Preview of the screen", src: "web/frame.html" });
    this.pane = h("div.pane", this.frame);
    this.busy = h("div.busy", { hidden: true }, "Working…");
    this.toasts = h("div.toasts");
    this.glass = h("div.glass", this.pane, this.busy, this.toasts);
    this.tabs = h("div.tabs", { role: "group", "aria-label": "Details" });
    this.box = h("div.scroll");
    this.drawer = h("div.drawer", this.tabs, this.box);
    this.grip = h("div.hgrip", { title: "Drag to resize", onpointerdown: e => this.drag(e) });
    this.over = h("div.view", { hidden: true });
    this.el = h("div.view", h("div.bar", this.pages, h("div.address", this.url, button("", () => this.do({ do: "restart" }), { icon: "again", title: "Start this screen again", cls: "btn" })), this.pick, this.size), this.glass, this.grip, this.drawer);
    this.drawer.style.setProperty("--drawer", pref.get("drawer", 240) + "px");
    this.tab = "log";
    this.how = "use";
    this.queue = Promise.resolve();
    this.seq = 0;
    this.ready = new Promise(ok => { this.isReady = ok; });
    addEventListener("message", e => { if (e.source === this.frame.contentWindow && e.data?.cl) this.hear(e.data); });
    new ResizeObserver(() => this.fit()).observe(this.glass);
    bus.on("at", p => this.light(p));
  }

  tell(m) { this.frame.contentWindow?.postMessage(m, "*"); }

  async show(now) {
    if (!this.r) {
      this.r = await this.cx.p.get("screens").catch(e => ({ pages: [], parts: [], error: e.message }));
      const { pages, parts } = this.r;
      const loose = pages.filter(p => p.kind === "html").map(p => p.path), top = loose.length > 1 ? loose.reduce((a, b) => { while (!b.startsWith(a)) a = a.slice(0, a.lastIndexOf("/", a.length - 2) + 1); return a; }, loose[0].slice(0, loose[0].lastIndexOf("/") + 1)) : "/";
      const label = p => p.kind === "html" ? p.path.slice(top.length) : `${p.path}  (${p.name || base(p.file)})`;
      fill(this.pages, pages.length > 0 && h("optgroup", { label: "Screens" }, pages.map(p => h("option", { value: String(p.id) }, label(p)))), parts.length > 0 && h("optgroup", { label: "One component alone" }, parts.map(p => h("option", { value: p.sid }, p.name))));
      const phone = pages.length > 0 && pages.every(p => p.kind === "expo");
      this.wide = pref.get("size:" + this.cx.p.id, phone ? "phone" : "wide");
      this.size.set(this.wide);
      this.fit();
    }
    const { pages, parts } = this.r, want = now.pg ?? (pages.length ? String(pages[0].id) : parts[0]?.sid);
    if (want == null) { this.say(notice("No screens here", this.r.error || "CodeLens found no web pages or React components in this repository.")); return; }
    if (now.pg == null) { this.cx.go({ pg: want }, true); return; }
    const page = pages.find(p => p.sid && p.sid === want);      // a component that is a page is shown as that page, with its layout
    if (page) { this.cx.go({ pg: String(page.id) }, true); return; }
    if (want === this.now) return;
    this.now = want;
    this.pages.value = want;
    await this.open(want);
  }

  say(x) { fill(this.box, x); }

  async open(want) {
    this.snap = null; this.session = null; this.sel = null; this.fresh = true; this.lastUrl = null;
    this.tab = this.tab === "sel" ? "log" : this.tab;
    this.busyFor(async () => {
      const page = /^\d+$/.test(want) ? { page: +want } : { sid: want }, r = await this.cx.p.post("screen", page);
      if (this.now !== want) return;
      this.session = r.session;
      this.page = r.page;
      this.first = true;
      await this.ready;
      this.draw(r);
      if (r.page.sid || r.page.file) this.cx.show(r.page.file, r.page.span, true);
    });
  }

  /** One action at a time, in order: a fast typist must not overtake the evaluator. */
  busyFor(job) {
    const t = setTimeout(() => { this.busy.hidden = false; }, 250);
    return this.queue = this.queue.then(job).catch(e => { console.error(e); if (e.status === 410 && this.now) { const w = this.now; this.now = null; this.show({ pg: w }); } else this.say(notice("That did not work", e.message)); }).finally(() => { clearTimeout(t); this.busy.hidden = true; });
  }

  do(body, seq) {
    if (!this.session) return;
    const s = this.session;
    return this.busyFor(async () => {
      if (s !== this.session) return;
      const r = await this.cx.p.post(`screen/${s}`, body);
      if (s !== this.session) return;
      if (body.do === "restart") this.fresh = true;
      this.done = Math.max(this.done || 0, seq || 0);
      this.draw(r, body.do);
    });
  }

  draw(r, why) {
    this.snap = r;
    if (r.css == null) r.css = this.css; else this.css = r.css;
    const moved = this.fresh || r.url !== this.lastUrl;
    const hot = [];
    r.els.forEach((e, i) => { if (e.on?.some(k => k === "input" || k === "change") || r.kind === "html" && e.tag === "input") hot.push(i); });
    const name = e => { const c = e.comp != null ? r.comps[e.comp] : null; return `<${e.tag}>${c ? " in " + c.name : ""}${e.path ? `, line ${e.span?.[0] ?? "?"}` : ""}`; };
    this.tell({ t: "draw", html: r.html, css: moved || this.cssSent !== r.css ? r.css : null, more: r.more, doc: r.doc, seq: this.done || 0, hot, names: r.els.map(name), fresh: moved });
    if (!engine.local) this.pictures([r.html, r.css, r.more, JSON.stringify(r.doc)].join(" "), moved);
    this.cssSent = r.css;
    this.lastUrl = r.url;
    this.fresh = false;
    const spot = this.r.pages[r.here], mine = this.r.pages[this.now];
    if (spot && mine && spot.path !== mine.path && /^\d+$/.test(this.now)) {       // a link or a redirect was followed: the list and the address follow too
      this.now = this.pages.value = String(r.here);
      if (this.cx.now.v === "screens") this.cx.go({ pg: this.now }, true);
    }
    if (document.activeElement !== this.url) this.url.value = r.url;
    fill(this.toasts, r.toasts.slice(-3).map(t => h("div", t.text)));
    clearTimeout(this.hush);
    this.hush = setTimeout(() => fill(this.toasts), 5000);
    if (why === "event" && this.tab === "sel") this.tab = "log";
    this.details();
    const went = why === "event" && r.log.find(l => l.kind === "handler" && l.span && l.path) || why === "event" && r.log.find(l => l.span && l.path);
    if (went) this.cx.show(went.path, went.span, true);
  }

  /** The sealed frame cannot ask anyone for a picture, so it is handed the ones it mentions. */
  async pictures(text, moved) {
    if (moved) this.given = new Set();
    const files = (await engine.files(text.replace(/cl-asset:[\w.~%/-]+/g, m => this.given.has(m) ? "" : m))).filter(f => f[1]);
    for (const [m] of files) this.given.add(m);
    if (files.length) this.tell({ t: "files", files });
  }

  // ----------------------------------------------------------------- what the frame reports

  hear(m) {
    if (m.t === "ready") { this.given = new Set(); this.isReady(); this.tell({ t: "mode", pick: this.how === "point" }); if (this.snap) { this.fresh = true; this.draw(this.snap); } return; }
    const r = this.snap;
    if (!r) return;
    if (m.t === "search") this.cx.search();
    else if (m.t === "leave") { this.pick.set("use"); this.mode("use"); }
    else if (m.t === "hover") { const e = r.els[m.i]; bus.emit("mark", e?.span ? { path: e.path, spans: [e.span] } : null); }
    else if (m.t === "pick") this.choose(m.i);
    else if (m.t === "over") this.enter(m);
    else if (m.t === "event") this.event(m);
  }

  event(m) {
    const r = this.snap, up = m.up.map(i => r.els[i]).filter(Boolean), has = (...k) => up.some(e => e.on?.some(x => k.includes(x))) || r.watch.some(w => k.includes(w));
    let kind = m.kind, send = has(kind);
    if (kind === "click") {
      if (!send) { const other = ["pointerdown", "mousedown", "pointerup", "mouseup"].find(k => has(k)); if (other) { kind = other; send = true; } }
      send ||= up.some(e => e.tag === "a" && e.href || e.tag === "button" || e.tag === "input") && up.some(e => e.form || e.href) || r.kind === "html" && up.some(e => e.href);
    } else if (kind === "input") send ||= has("change", "keyup");
    else if (kind === "keydown") { if (!send && has("keyup", "keypress")) { kind = has("keyup") ? "keyup" : "keypress"; send = true; } send ||= m.data.key === "Enter" && up.some(e => e.form); }
    if (!send) { this.done = Math.max(this.done || 0, m.seq); return; }
    this.do({ do: "event", i: m.i, kind, data: m.data }, m.seq);
  }

  enter(m) {
    const r = this.snap, on = (list, ...k) => list.filter(i => r.els[i]?.on?.some(x => k.includes(x))), came = m.up.filter(i => !m.was.includes(i)), left = m.was.filter(i => !m.up.includes(i));
    for (const i of on(left, "mouseleave", "pointerleave", "mouseout")) this.do({ do: "event", i, kind: r.els[i].on.find(k => /leave|out$/.test(k)), data: {} });
    for (const i of on(came, "mouseenter", "pointerenter", "mouseover").reverse()) this.do({ do: "event", i, kind: r.els[i].on.find(k => /enter|over$/.test(k)), data: {} });
  }

  mode(k) { this.how = k; this.tell({ t: "mode", pick: k === "point" }); if (k === "use") { this.tell({ t: "light", list: [] }); if (this.tab === "sel") { this.tab = "log"; this.sel = null; this.details(); } } }

  choose(i) {
    const e = this.snap.els[i];
    if (!e) return;
    this.sel = i;
    this.tab = "sel";
    this.tell({ t: "light", list: [i] });
    if (e.span && e.path) this.cx.show(e.path, e.span);
    this.details();
  }

  /** Code to screen: the elements drawn by the line under the pointer. */
  light(p) {
    if (!this.snap || !this.el.isConnected) return;
    let list = [], size = 1e9;
    if (p) this.snap.els.forEach((e, i) => { if (e.path !== p.path || !covers(e.span, p.line)) return; const z = e.span[2] - e.span[0]; if (z < size) { size = z; list = []; } if (z === size) list.push(i); });
    const key = list.join();
    if (key === this.lit) return;
    this.lit = key;
    this.tell({ t: "light", list, scroll: !!p?.pick });
  }

  lightComp(n) {
    const r = this.snap, mine = new Set([n]);
    r.comps.forEach((c, i) => { if (mine.has(c.up)) mine.add(i); });
    const out = [];
    let last = -1;
    r.els.forEach((e, i) => { if (mine.has(e.comp) && (out.length === 0 || e.comp === n) && out.length < 12) { out.push(i); last = i; } });
    this.tell({ t: "light", list: n == null ? [] : out.slice(0, 1), scroll: true });
    this.lit = "comp" + last;
  }

  // ------------------------------------------------------------------------ the drawer

  details() {
    const r = this.snap, tabs = [["log", "What just happened", r.log.length], ["comps", "Components", r.comps.length], ["state", "State", r.state.length], ["ask", "Decided for you", r.assumptions.length], this.sel != null && ["sel", "This element"]].filter(Boolean);
    if (!tabs.some(t => t[0] === this.tab)) this.tab = "log";
    fill(this.tabs, tabs.map(([k, name, n]) => h("button", { type: "button", "aria-pressed": String(k === this.tab), onclick: () => { this.tab = k; this.details(); } }, name, n != null && h("span.n", n))), h("span.gap"),
      r.timers.length > 0 && tip(button(`Let time pass (${r.timers.length})`, () => this.do({ do: "time" }), { cls: "quiet", icon: "clock" }), "Runs the timers that are waiting: " + r.timers.slice(0, 4).map(t => `${t.every ? "every" : "after"} ${t.ms} ms`).join(", ")));
    const top = this.box.scrollTop;
    fill(this.box, { log: () => this.log(), comps: () => this.comps(), state: () => this.state(), ask: () => this.ask(), sel: () => this.about() }[this.tab]());
    this.box.scrollTop = top;
  }

  link(x) { return x.path && x.span ? `${base(x.path)}:${x.span[0]}` : ""; }

  log() {
    const r = this.snap;
    if (!r.log.length) return h("p.hintline", this.first ? "Nothing has run yet besides drawing the screen. Click something in it, and every step shows up here with its line of code." : "Nothing in the code reacts to that.");
    const order = r.log.slice(0, 120);
    return [order.map(l => points(h("button.ev." + l.kind + (["state", "request", "goto", "store", "alert", "server"].includes(l.kind) ? ".deep" : ""), { type: "button", onclick: () => l.path && this.cx.show(l.path, l.span) }, h("span.what", WORD[l.kind] || l.kind), h("span.text", l.text), h("span.where", this.link(l))), l.path, l.span)), r.matched?.length > 0 && !r.log.some(l => l.kind === "server") && r.matched.map(m => h("p.hintline", `Shown by the route ${m.path}`))];
  }

  comps() {
    return this.snap.comps.map((c, i) => {
      const b = points(h("button.comp" + (c.error ? ".bad" : c.lib ? ".lib" : ""), { type: "button", style: { "--d": c.depth }, title: c.error || c.path, onclick: () => c.path && this.cx.show(c.path, c.span), ondblclick: () => c.sid && this.cx.fn(c.sid, c.path, c.span) }, h("b", c.name), h("span.pr", c.error ? clip(c.error, 100) : c.props.map(([k, v]) => `${k}=${v}`).join("  "))), c.path, c.span ? [c.span[0], 0, c.span[0], 999] : null);
      b.addEventListener("pointerenter", () => this.lightComp(i));
      b.addEventListener("pointerleave", () => this.tell({ t: "light", list: [] }));
      return b;
    });
  }

  state() {
    const r = this.snap;
    if (!r.state.length) return h("p.hintline", "This screen remembers nothing: it always looks the same.");
    return [h("p.hintline", "What the screen remembers right now. Change a value and it is drawn again."), r.state.map(x => {
      const poke = v => this.do({ do: "poke", comp: x.comp, at: x.at, value: v }), raw = x.value.replace(/^"(.*)"$/s, "$1");
      const some = () => button("Try with data", () => poke({ some: true }), { cls: "quiet", title: "Fill it with made-up data, to see how the screen looks then" });
      const field = x.at == null ? h("span.val", x.value) : x.type === "bool" ? h("input", { type: "checkbox", checked: x.value === "true" || x.value === "True", "aria-label": x.name, onchange: e => poke(e.target.checked) })
        : x.type === "text" || x.type === "number" ? h("input", { value: raw, "aria-label": x.name, onchange: e => poke(x.type === "number" && e.target.value.trim() !== "" && !Number.isNaN(+e.target.value) ? +e.target.value : e.target.value) })
        : h("span.val", x.value, " ", (x.type === "empty" || /^(\[\]|\{\}|null|None)$/.test(x.value)) && some());
      return points(h("div.st", h("button.nm", { type: "button", title: x.name, onclick: () => x.path && x.span && this.cx.show(x.path, x.span) }, x.name), field, h("span.of", x.comp != null ? r.comps[x.comp]?.name : "", ` ${STATE[x.kind] || x.kind}`)), x.path, x.span);
    })];
  }

  ask() {
    const r = this.snap;
    if (!r.assumptions.length) return h("p.hintline", "Nothing had to be guessed to draw this.");
    return [h("p.hintline", "Data from a server is not here, so CodeLens had to pick a side at these places. Switch one to see the other side."), r.assumptions.map(a => points(h("div.asm", h("button.q", { type: "button", onclick: () => this.cx.show(a.path, a.span) }, a.label), choices([["true", "Yes"], ["false", "No"]], String(!!a.value), v => this.do({ do: "flip", key: a.key, value: v === "true" }), a.label), h("span.where.soft.small", `${base(a.path)}:${a.span[0]}`)), a.path, a.span))];
  }

  about() {
    const r = this.snap, e = r.els[this.sel];
    if (!e) return h("p.hintline", "It is not on the screen any more.");
    const up = [];
    for (let c = e.comp != null ? r.comps[e.comp] : null; c; c = c.up != null ? r.comps[c.up] : null) up.push(c);
    const here = up[0];
    return h("div", { style: { padding: "8px 14px" } },
      h("p", h("code", `<${e.tag}>`), " drawn by ", h("button.link", { type: "button", onclick: () => this.cx.show(e.path, e.span) }, `${e.path}, line ${e.span?.[0]}`), e.rep && ". It is one of a list, drawn with sample items", "."),
      e.on?.length > 0 && h("p", "Reacts to ", e.on.map((k, i) => [i ? ", " : "", h("code", k)]), ". Switch to Use it and try."), e.href && h("p", "Leads to ", h("code", e.href)),
      up.length > 0 && h("p", "Inside ", up.map((c, i) => [i ? " in " : "", h("button.link", { type: "button", onclick: () => c.path && this.cx.show(c.path, c.span) }, c.name)])),
      here?.props.length > 0 && h("p", `${here.name} was given `, here.props.map(([k, v], i) => [i ? ", " : "", h("code", `${k} = ${v}`)])),
      here?.sid && h("div", { style: { "margin-top": "8px" } }, button(`See inside ${here.name}`, () => this.cx.fn(here.sid, here.path, here.span), { cls: "btn", icon: "component" })));
  }

  // -------------------------------------------------------------------------- the pane

  fit() {
    const W = this.glass.clientWidth - 24, H = this.glass.clientHeight - 24, [w] = SIZES[this.wide || "wide"];
    if (W < 40 || H < 40) return;
    const phone = this.wide === "phone";
    this.glass.classList.toggle("phone", phone);
    const k = Math.min(1, (W - (phone ? 12 : 0)) / w), hh = phone ? Math.min((H - 12) / k, 844) : H / k, z = phone && H < 700 ? Math.max(.6, Math.min(1, (H - 12) / 780)) * k : k, tall = phone ? Math.min(844, (H - 12) / z) : hh;
    this.frame.style.width = w + "px"; this.frame.style.height = tall + "px"; this.frame.style.transform = `scale(${z})`;
    this.pane.style.width = w * z + "px"; this.pane.style.height = tall * z + "px";
  }

  drag(e) {
    const y = e.clientY, start = this.drawer.offsetHeight;
    this.grip.classList.add("held");
    this.frame.style.pointerEvents = "none";
    const move = m => this.drawer.style.setProperty("--drawer", Math.max(70, Math.min(this.el.clientHeight - 200, start + y - m.clientY)) + "px");
    const up = () => { this.grip.classList.remove("held"); this.frame.style.pointerEvents = ""; pref.set("drawer", this.drawer.offsetHeight); removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
  }
}
