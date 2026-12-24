// Node ES-module DOM + live-server integration harness executed by tests/test_ui_browser.py.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const [, , baseUrl, pid, repoRoot, checkoutSid, saveSid] = process.argv;

class FakeStyle {
  constructor() { this.map = new Map(); }
  setProperty(k, v) { this.map.set(k, String(v)); }
  getPropertyValue(k) { return this.map.get(k) || ""; }
}
const styleProxy = () => new Proxy(new FakeStyle(), {
  get(t, k) { return k in t ? t[k].bind?.(t) ?? t[k] : t.map.get(String(k)) || ""; },
  set(t, k, v) { t.map.set(String(k), String(v)); return true; },
});

class FakeClassList {
  constructor(el) { this.el = el; }
  _set() { return new Set((this.el.className || "").split(/\s+/).filter(Boolean)); }
  _save(s) { this.el.className = [...s].join(" "); }
  add(...xs) { const s = this._set(); xs.forEach(x => s.add(x)); this._save(s); }
  remove(...xs) { const s = this._set(); xs.forEach(x => s.delete(x)); this._save(s); }
  toggle(x, force) {
    const s = this._set();
    const on = force !== undefined ? !!force : !s.has(x);
    on ? s.add(x) : s.delete(x);
    this._save(s);
    return on;
  }
  contains(x) { return this._set().has(x); }
}

class FakeNode {
  constructor() { this.childNodes = []; this.parentNode = null; }
  get textContent() {
    return this.nodeType === 3 ? this.nodeValue : this.childNodes.map(c => c.textContent).join("");
  }
  set textContent(v) {
    this.childNodes = [];
    if (v !== "" && v != null) this.append(new FakeText(String(v)));
  }
  append(...nodes) {
    for (const n of nodes) {
      const node = n instanceof FakeNode ? n : new FakeText(String(n));
      node.parentNode = this;
      this.childNodes.push(node);
    }
  }
  prepend(...nodes) {
    const wrapped = nodes.map(n => {
      const node = n instanceof FakeNode ? n : new FakeText(String(n));
      node.parentNode = this;
      return node;
    });
    this.childNodes.unshift(...wrapped);
  }
  replaceChildren(...nodes) { this.childNodes = []; this.append(...nodes); }
  replaceWith(...nodes) {
    if (!this.parentNode) return;
    const p = this.parentNode, i = p.childNodes.indexOf(this);
    if (i < 0) return;
    const wrapped = nodes.map(n => {
      const node = n instanceof FakeNode ? n : new FakeText(String(n));
      node.parentNode = p;
      return node;
    });
    p.childNodes.splice(i, 1, ...wrapped);
  }
  remove() {
    if (!this.parentNode) return;
    const i = this.parentNode.childNodes.indexOf(this);
    if (i >= 0) this.parentNode.childNodes.splice(i, 1);
  }
}

class FakeText extends FakeNode {
  constructor(v) { super(); this.nodeType = 3; this.nodeValue = v; }
}

class FakeElement extends FakeNode {
  constructor(tag) {
    super();
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this.className = "";
    this.classList = new FakeClassList(this);
    this.style = styleProxy();
    this.dataset = {};
    this.attrs = {};
    this.listeners = new Map();
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.checked = false;
    this.clientWidth = 800;
    this.clientHeight = 600;
    this.offsetWidth = 176;
    this.offsetHeight = 64;
  }
  get children() { return this.childNodes.filter(c => c.nodeType === 1); }
  get firstChild() { return this.childNodes[0] || null; }
  get isConnected() { return true; }
  get innerText() { return this.textContent; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  dispatchEvent(ev) {
    ev.target ??= this;
    ev.currentTarget ??= this;
    for (const fn of this.listeners.get(ev.type) || []) fn(ev);
    return true;
  }
  click() { this.dispatchEvent({ type: "click", preventDefault() {}, stopPropagation() {} }); }
  focus() {}
  setSelectionRange() {}
  scrollIntoView() {}
  getBoundingClientRect() { return { width: 120, height: 32, left: 0, top: 0, right: 120, bottom: 32 }; }
  _matches(sel) {
    for (const part of sel.split(",")) {
      const s = part.trim();
      if (!s) continue;
      const clsMatch = s.match(/^[a-z0-9-]*((?:\.[a-z0-9_-]+)+)$/i);
      const tagOnly = /^[a-z0-9-]+$/i.test(s);
      if (tagOnly && this.tagName.toLowerCase() === s.toLowerCase()) return true;
      if (clsMatch) {
        const tagPart = s.slice(0, s.indexOf(".")).toLowerCase();
        const wantCls = clsMatch[1].slice(1).split(".");
        if ((!tagPart || this.tagName.toLowerCase() === tagPart) && wantCls.every(c => this.classList.contains(c))) return true;
      }
      const attrMatch = s.match(/^([a-z0-9-]*)\[title\*="([^"]+)"\]$/i);
      if (attrMatch && (this.title || this.attrs.title || "").includes(attrMatch[2])) return true;
    }
    return false;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = el => {
      for (const c of el.children) {
        if (c._matches(sel)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

const rootEl = new FakeElement("html");
rootEl.dataset.server = "1";
const store = new Map();
const origFetch = globalThis.fetch;

globalThis.Node = FakeNode;
globalThis.Element = FakeElement;
globalThis.HTMLElement = FakeElement;
globalThis.window = globalThis;
globalThis.self = globalThis;
globalThis.document = {
  documentElement: rootEl,
  body: new FakeElement("body"),
  createElement: t => new FakeElement(t),
  createElementNS: (_ns, t) => new FakeElement(t),
  createTextNode: t => new FakeText(t),
  querySelector: sel => rootEl.querySelector(sel),
  querySelectorAll: sel => rootEl.querySelectorAll(sel),
};
globalThis.location = { href: baseUrl + "/", hash: `#/${encodeURIComponent(pid)}/start`, origin: baseUrl };
globalThis.localStorage = {
  getItem: k => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k),
};
globalThis.matchMedia = () => ({ matches: false });
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
globalThis.MutationObserver = class { observe() {} disconnect() {} };
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "" });
globalThis.requestAnimationFrame = fn => { fn(); return 1; };
globalThis.addEventListener = () => {};
globalThis.fetch = (url, opts) => origFetch(new URL(String(url), baseUrl + "/").href, opts);

const dagreCode = fs.readFileSync(new URL("../web/vendor/dagre.min.js", import.meta.url), "utf8");
vm.runInThisContext(dagreCode);

const { Project } = await import("../web/lib.js");
const { engine } = await import("../web/engine.js");
const { StartView } = await import("../web/blocks/start.js");
const { EntitiesView } = await import("../web/blocks/entities.js");
const { JourneyView } = await import("../web/blocks/journey.js");
const { FunctionView } = await import("../web/blocks/func.js");

const info = await new Project(pid).get("overview");
assert.equal(info.overview.has.entities, true, "overview.has.entities should be true");

const navLog = [];
const cx = {
  p: new Project(pid),
  info,
  now: {},
  parsed: new Set(info.files.map(f => f[0])),
  go: patch => { Object.assign(cx.now, patch); navLog.push({ type: "go", patch }); },
  show: (p, span) => navLog.push({ type: "show", p, span }),
  fn: (sid, p, span) => navLog.push({ type: "fn", sid, p, span }),
  search: () => {},
};

// 1. StartView includes Data & State way card and triggers cx.go({ v: "entities" })
const start = new StartView(cx);
const wayButtons = start.el.querySelectorAll(".way");
const entWay = wayButtons.find(b => b.textContent.includes("Data & State"));
assert.ok(entWay, "StartView must expose Data & State way card");
entWay.click();
assert.deepEqual(navLog.at(-1), { type: "go", patch: { v: "entities" } });

// 2. EntitiesView renders twin Order pills with filename disambiguation + creators/mutators/tables
const entView = new EntitiesView(cx);
await entView.show({});
const entText = entView.el.textContent;
assert.ok(entText.includes("models.py") && entText.includes("dup.py"), "Twin Order chips should display filenames");
assert.ok(entText.includes("mark_paid") && entText.includes("run_checkout"), "Entity detail must list creators and mutators");
assert.ok(entText.includes("orders"), "Entity detail must link matching SQL table");

// 3. JourneyView renders dynamic dispatch candidates ("Could go into:")
const jrnView = new JourneyView(cx);
jrnView.show({});
for (let i = 0; i < 40 && !jrnView.J; i++) await new Promise(r => setTimeout(r, 25));
assert.ok(jrnView.J, "JourneyView failed to load journey");
assert.ok(jrnView.el.textContent.includes("Could go into:"), "JourneyView should render candidate chip prefix");
assert.ok(jrnView.el.textContent.includes("SqlStorage.save"), "JourneyView should display SqlStorage.save dispatch target");

// 4. FunctionView renders dispatch hints ("Could run:", "Implemented or overridden by") & Walk it tab
const fnView = new FunctionView(cx);
await fnView.show({ s: checkoutSid, tab: "calls" });
for (let i = 0; i < 60 && !fnView.main.textContent.includes("SqlStorage.save"); i++) await new Promise(r => setTimeout(r, 25));
assert.ok(fnView.main.textContent.includes("Could run:"), "FunctionView callee list should show dispatch candidates");
await fnView.show({ s: saveSid, tab: "calls" });
for (let i = 0; i < 60 && !fnView.main.textContent.includes("Implemented or overridden by"); i++) await new Promise(r => setTimeout(r, 25));
assert.ok(fnView.main.textContent.includes("Implemented or overridden by"), "Base Storage.save should list implementations");

// Exercise Walk it tab inside FunctionView against real POST /api/p/{pid}/walk
await fnView.show({ s: checkoutSid, tab: "walkit" });
for (let i = 0; i < 60 && !fnView.main.querySelector(".wk-lines"); i++) await new Promise(r => setTimeout(r, 25));
const wkLines = fnView.main.querySelectorAll(".wk-lines");
assert.ok(wkLines.length > 0, "Walk it tab should render step lines from /api/p/{pid}/walk");

// 5. In-place Reload picks up a newly written file on disk
fs.writeFileSync(path.join(repoRoot, "app", "after_reload.py"), "def freshly_added():\n    return 99\n", "utf8");
const reloaded = await engine.reload(pid, repoRoot, () => {});
const freshOverview = await new Project(reloaded.id).get("overview");
assert.ok(freshOverview.files.some(f => f[0] === "app/after_reload.py"), "Reload should pick up newly added files");

console.log("UI_HARNESS_OK");
process.exit(0);
