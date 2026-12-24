// The shell: which repository and which view are open, kept in the address so Back, Forward and bookmarks work.
// A view is an object with an element (el) and show(now). To add one, write a file in blocks/ and a line in VIEWS.
import { h, fill, icon, button, engine, Project, known, pref, textSpan, spanText, notice, waiting, $ } from "./lib.js";
import { home } from "./blocks/home.js";
import { Tree } from "./blocks/tree.js";
import { Reader } from "./blocks/code.js";
import { Search } from "./blocks/search.js";
import { StartView, guide } from "./blocks/start.js";
import { OrderView } from "./blocks/order.js";
import { MapView } from "./blocks/map.js";
import { FunctionView } from "./blocks/func.js";
import { TraceView } from "./blocks/trace.js";
import { ScreensView } from "./blocks/screens.js";
import { RoutesView } from "./blocks/routes.js";
import { ModelsView } from "./blocks/models.js";
import { LayersView } from "./blocks/layers.js";
import { JourneyView } from "./blocks/journey.js";
import { PracticeView } from "./blocks/practice.js";
import { ChangeView } from "./blocks/change.js";
import { EntitiesView } from "./blocks/entities.js";
import { CourseView } from "./blocks/course.js";
import { FeaturesView } from "./blocks/features.js";
import { FocusView } from "./blocks/focus.js";

const VIEWS = {
  start: ["Start here", StartView],
  focus: ["Focus", FocusView],
  course: ["Course", CourseView],
  features: ["Features", FeaturesView, i => i.overview.has.requests],
  order: ["In order", OrderView],
  layers: ["Layers", LayersView],
  map: ["Map", MapView],
  journey: ["Actions", JourneyView],
  entities: ["Data & State", EntitiesView, i => i.overview.has.entities],
  function: ["Function", FunctionView],
  variable: ["Variable", TraceView],
  practice: ["Practice", PracticeView],
  change: ["Check a change", ChangeView],
  screens: ["Screens", ScreensView, i => i.overview.has.screens],
  models: ["Networks", ModelsView, i => i.overview.has.models],
  routes: ["Addresses", RoutesView, i => i.overview.has.routes],
};

const app = $("#app");
let cx = null;

// --------------------------------------------------------------------- the address

const read = () => {
  const m = location.hash.match(/^#\/([^/?]+)(?:\/([a-z]+))?(?:\?(.*))?$/);
  if (!m) return null;
  return { ...Object.fromEntries(new URLSearchParams(m[3] || "")), id: decodeURIComponent(m[1]), v: m[2] || "start" };
};

function write(now, replace) {
  const { id, v, ...rest } = now, q = new URLSearchParams();
  for (const k in rest) if (rest[k] != null) q.set(k, rest[k]);
  const url = `#/${encodeURIComponent(id)}/${v}${[...q].length ? "?" + q : ""}`;
  if (url === location.hash) return;
  history[replace ? "replaceState" : "pushState"](null, "", url);
}

// ------------------------------------------------------------------- one repository

class Desk {
  constructor(id, info) {
    this.p = new Project(id);
    this.info = info;
    this.now = {};
    this.roles = new Map(info.files.filter(f => f[2]).map(f => [f[0], f[2]]));
    this.parsed = new Set(info.files.filter(f => f[3] > 0 && f[2]).map(f => f[0]));
    known.load(id);
    this.views = {};
    this.reader = new Reader(this);
    this.tree = new Tree(this);
    this.seek = new Search(this);
    this.guide = h("div");
    this.stage = h("main.stage", this.guide);
    // four ways in stay in view; the other pictures wait behind More until someone wants them (a first visit is not a menu)
    const MAIN = new Set(["start", "focus", "course", "features"]);
    this.nav = h("nav.views", { "aria-label": "Views" }, Object.entries(VIEWS).filter(([, v]) => !v[2] || v[2](info)).map(([k, v]) => { const b = h("button" + (MAIN.has(k) ? "" : ".more"), { type: "button", onclick: () => this.go({ v: k }) }, h("span", v[0])); b.key = k; return b; }));
    const more = h("button.more-toggle", { type: "button", "aria-expanded": "false", title: "The other views", onclick: () => { const open = this.nav.classList.toggle("open"); more.setAttribute("aria-expanded", String(open)); more.firstChild.textContent = open ? "Less" : "More"; } }, h("span", "More"));
    this.nav.append(more);
    this.desk = h("div.desk" + (pref.get("tree", true) ? "" : ".no-tree"), this.tree.el, this.grip("--tree", 150, 480, 1), this.stage, this.grip("--right", 300, 1400, -1), this.reader.el);
    for (const k of ["--tree", "--right"]) { const v = pref.get("size" + k); if (v) this.desk.style.setProperty(k, v + "px"); }
    this.reloadBtn = button("", () => this.reload(), { icon: "again", title: "Reload repository from disk or GitHub", cls: "quiet" });
    this.reloadNote = h("span.re-note.soft.small", { hidden: true });
    this.el = h("div.shell", h("header.top",
      h("a.brand", { href: "#", title: "Open another repository", "aria-label": "CodeLens" }, h("img", { src: "web/icon.svg", alt: "" }), h("span", "CodeLens")),
      h("div.repo", button("", () => this.files(), { icon: "tree", title: "Show or hide the files", cls: "quiet" }), h("span", { title: info.overview.origin }, info.overview.name), this.reloadBtn, this.reloadNote),
      this.nav,
      h("div.tools", h("button.find", { type: "button", onclick: () => this.search(), "aria-label": "Search" }, icon("search"), h("span", "Search"), h("kbd", "Ctrl K")), button("", theme, { icon: "theme", title: "Light or dark", cls: "quiet" }))), this.desk, this.seek.el);
  }

  async reload() {
    if (this.reloading) return;
    this.reloading = true;
    const b = this.reloadBtn, note = this.reloadNote;
    let failed = false;
    b.disabled = true;
    b.classList.add("spin");
    note.hidden = false;
    note.textContent = "Reloading…";
    try {
      const origin = this.info.overview.origin;
      const say = s => { if (s?.stage) note.textContent = s.stage; };
      let res = await engine.reload(this.p.id, origin, say);
      if (res?.big) res = await engine.reload(this.p.id, origin, say, true);
      const id = res?.id || this.p.id;
      const info = await new Project(id).get("overview");
      const now = { ...this.now, id };
      cx = new Desk(id, info);
      fill(app, cx.el);
      if (id !== this.p.id) write(now, true);
      cx.render(now);
    } catch (e) {
      failed = true;
      console.error(e);
      note.hidden = false;
      note.textContent = e?.message || "Could not reload";
      setTimeout(() => { if (note.isConnected && !this.reloading) note.hidden = true; }, 5000);
    } finally {
      this.reloading = false;
      if (b.isConnected) { b.disabled = false; b.classList.remove("spin"); }
      if (!failed && note.isConnected) note.hidden = true;
    }
  }

  search() { this.seek.open(); }

  files() {
    if (innerWidth <= 900) { this.desk.classList.toggle("show-tree"); return; }
    pref.set("tree", !this.desk.classList.toggle("no-tree"));
  }

  grip(name, min, max, sign) {
    const g = h("div.grip", { role: "separator", tabindex: "0", "aria-orientation": "vertical", "aria-label": "Resize" }), pane = () => sign > 0 ? this.tree.el : this.reader.el;
    const set = w => { w = Math.max(min, Math.min(max, innerWidth - 420, w)); this.desk.style.setProperty(name, w + "px"); pref.set("size" + name, Math.round(w)); };
    g.addEventListener("pointerdown", e => {
      const x = e.clientX, w = pane().offsetWidth;
      g.setPointerCapture(e.pointerId);
      g.classList.add("held");
      const move = m => set(w + sign * (m.clientX - x));
      g.addEventListener("pointermove", move);
      g.addEventListener("lostpointercapture", () => { g.removeEventListener("pointermove", move); g.classList.remove("held"); }, { once: true });
    });
    g.addEventListener("keydown", e => { const d = { ArrowLeft: -24, ArrowRight: 24 }[e.key]; if (d) { set(pane().offsetWidth + sign * d); e.preventDefault(); } });
    return g;
  }

  // ------------------------------------------------------------------ going places

  /** Change part of where we are. null takes a part out. */
  go(patch, replace) {
    const now = { ...this.now, ...patch };
    for (const k in now) if (now[k] == null) delete now[k];
    write(now, replace);
    this.render(now);
  }

  /** Show a place in the code, without changing the picture. */
  show(path, span, quiet) {
    if (path === this.now.f && spanText(span) === (this.now.l || "")) { this.reader.open(path, span); return; }
    this.desk.classList.remove("show-tree");
    this.go({ f: path, l: spanText(span) || null }, quiet || path === this.now.f);
  }

  /** Open one function in the function view. */
  fn(sid, path, span) { this.go({ v: "function", s: sid, f: path || this.now.f, l: spanText(span) || null }); }

  render(now) {
    const was = this.now;
    this.now = now;
    const key = VIEWS[now.v] && [...this.nav.children].some(b => b.key === now.v) ? now.v : "start";
    if (!this.views[key]) { const v = this.views[key] = new VIEWS[key][1](this); this.stage.append(v.el); }
    for (const k in this.views) this.views[k].el.hidden = k !== key;
    for (const b of this.nav.children) b.key === key ? (b.setAttribute("aria-current", "page"), key !== this.key && b.scrollIntoView({ block: "nearest", inline: "center" })) : b.removeAttribute("aria-current");
    this.key = key;
    if (now.g !== was.g || !this.guide.firstChild) { const g = now.g != null && guide(this, +now.g); fill(this.guide, g); }
    Promise.resolve(this.views[key].show(now)).catch(e => { console.error(e); });
    const f = now.f || this.firstFile();
    if (f && (f !== this.shownFile || now.l !== this.shownSpan)) { this.shownFile = f; this.shownSpan = now.l; this.reader.open(f, textSpan(now.l)); this.tree.select(f); }
    document.title = `${{ function: now.s?.split("::").pop() || "Function", map: now.at?.split("/").pop() || "Map", order: "Learn it in order", journey: "Follow one action", practice: "Practice" }[key] || VIEWS[key][0]} · ${this.info.overview.name}`;
  }

  firstFile() { const o = this.info.overview; return o.readme || o.entries[0]?.path || this.info.reading[0]?.path || this.info.files[0]?.[0]; }
}

// ------------------------------------------------------------------------- the start

function theme() {
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "light" : "dark";
  pref.set("theme", dark ? "light" : "dark");
}

async function route() {
  const open = location.hash.match(/^#open=(.+)$/), now = read();
  if (!now) {
    cx = null;
    document.title = "CodeLens";
    fill(app, home(id => { location.hash = `#/${encodeURIComponent(id)}/start`; }, open && { source: decodeURIComponent(open[1]) }));
    return;
  }
  if (cx?.p.id === now.id) { cx.render(now); return; }
  fill(app, waiting("Opening…"));
  try {
    const info = await new Project(now.id).get("overview");
    cx = new Desk(now.id, info);
    fill(app, cx.el);
    cx.render(now);
  } catch (e) {
    cx = null;
    if (e.status !== 404) console.error(e);
    if (e.status === 404) {                                   // the page was loaded again, or the link came from somebody else: open it, then go where the address says
      const what = await engine.again(now.id);
      if (what) { fill(app, home(id => { id === now.id ? route() : (location.hash = `#/${encodeURIComponent(id)}/start`); }, what)); return; }
    }
    fill(app, notice("This could not be opened", e.message, h("p", h("a", { href: "#" }, "Open a repository"))));
  }
}

addEventListener("hashchange", route);
addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && cx) { e.preventDefault(); cx.search(); } });
route();
