// Small helpers every block shares: making elements, asking the engine, remembering things, passing messages.
import { engine } from "./engine.js";

export { engine };

export const $ = (q, el = document) => el.querySelector(q);

/** h("div.card.big", {onclick, title}, "text", otherElement, [more, elements]) */
export function h(tag, props, ...kids) {
  if (props instanceof Node || typeof props === "string" || typeof props === "number" || Array.isArray(props)) { kids.unshift(props); props = null; }
  const [name, ...cls] = tag.split(".");
  const el = document.createElement(name || "div");
  if (cls.length) el.className = cls.join(" ");
  for (const k in props || {}) {
    const v = props[k];
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += (el.className ? " " : "") + v;
    else if (k === "style" && typeof v === "object") for (const p in v) el.style.setProperty(p, v[p]);
    else if (k in el && typeof v !== "string" && k !== "list") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  return add(el, kids);
}

export function add(el, kids) {
  for (const k of [kids].flat(Infinity)) if (k != null && k !== false && k !== "") el.append(k instanceof Node ? k : String(k));
  return el;
}

export function fill(el, ...kids) { el.replaceChildren(); return add(el, kids); }

const NS = "http://www.w3.org/2000/svg";
export function svg(tag, props, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const k in props || {}) if (props[k] != null) el.setAttribute(k, props[k]);
  for (const k of kids.flat(Infinity)) if (k != null) el.append(k);
  return el;
}

/** Text from the server marks code with `backticks`. */
export function prose(text) {
  return String(text || "").split("`").map((t, i) => i % 2 ? h("code", t) : t);
}

export const plural = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many || one + "s"}`;
export const base = p => p.split("/").pop();
export const dir = p => p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "";
export const clip = (t, n) => t.length > n ? t.slice(0, n - 1) + "…" : t;
export const short = n => n >= 1e9 ? (n / 1e9).toFixed(2) + " B" : n >= 1e6 ? (n / 1e6).toFixed(2) + " M" : n >= 1e4 ? (n / 1e3).toFixed(1) + " k" : n.toLocaleString();
export const debounce = (f, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms); }; };
export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------- the engine

/** The open project. Its answers do not change while it is open, so the last 60 are kept. */
export class Project {
  constructor(id) { this.id = id; this.kept = new Map(); }
  get(what, params) {
    const key = what + JSON.stringify(params || {});
    let v = this.kept.get(key);
    if (v) { this.kept.delete(key); this.kept.set(key, v); return v; }
    v = engine.ask(`p/${this.id}/${what}`, params);
    this.kept.set(key, v);
    v.catch(() => this.kept.delete(key));
    if (this.kept.size > 60) this.kept.delete(this.kept.keys().next().value);
    return v;
  }
  post(what, body) { return engine.ask(`p/${this.id}/${what}`, null, body); }
}

// ------------------------------------------------------- things this browser remembers

export const pref = {
  get(k, d) { try { const v = localStorage.getItem("cl:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("cl:" + k, JSON.stringify(v)); } catch (e) { /* a full or blocked store only costs the memory */ } },
};

/** What the reader marked as understood, keyed by a hash of the code: a function that changes asks to be read again. */
export const known = {
  id: "", set: new Set(),
  load(id) { this.id = id; this.set = new Set(pref.get("known:" + id, [])); },
  has(hash) { return this.set.has(hash); },
  toggle(hash, on = !this.set.has(hash)) {
    on ? this.set.add(hash) : this.set.delete(hash);
    pref.set("known:" + this.id, [...this.set]);
    bus.emit("known", hash);
    return on;
  },
};

// ------------------------------------------------------------------------ messages

/** mark {path, spans}         colour these places in the code (while hovering); null clears them
 *  at {path, line, col, pick} the reader points at (or, with pick, clicked) this place in the code
 *  known hash                 something was marked as understood                              */
export const bus = {
  fs: {},
  on(k, f) { (this.fs[k] ||= new Set()).add(f); return () => this.fs[k].delete(f); },
  emit(k, v) { for (const f of this.fs[k] || []) f(v); },
};

// -------------------------------------------------------------------------- icons

const F = "M11.5 2.5C8.5 1.5 7.7 4 7.5 6L6.7 11c-.3 2-1.5 3-3.2 2.5M4.5 7h6";
const I = {
  page: "M2 3h12v10H2zM2 6h12", component: "M8 2l6 6-6 6-6-6z", route: "M2 5h10M9 2l3 3-3 3M14 11H4M7 8l-3 3 3 3",
  model: "M3 3v10M8 5v6M13 3v10M3 3l5 2 5-2M3 13l5-2 5 2M3 8h10", shapes: "M6 2C3 2 5 7 2 8c3 1 1 6 4 6M10 2c3 0 1 5 4 6-3 1-1 6-4 6",
  script: "M4 2.5v11l9-5.5z", logic: F, function: F, test: "M2.5 8.5l3.5 3.5 7.5-8",
  config: "M3 4h10M3 8h10M3 12h10M6 2.5v3M10 6.5v3M5 10.5v3",
  folder: "M1.5 4V3h5l1.5 2h6.5v8h-13z", file: "M4 1.5h5l3.5 3.5v9.5H4zM9 1.5V5h3.5", outside: "M6 3H3v10h10v-3M9 2.5h4.5V7M13 3L7.5 8.5",
  class: "M3 2.5h10v11H3zM3 6h10M3 9h10", search: "M7 2.5a4.5 4.5 0 100 9 4.5 4.5 0 000-9zM10.5 10.5L14 14",
  back: "M10 3L5 8l5 5", next: "M6 3l5 5-5 5", down: "M3 6l5 5 5-5", close: "M3.5 3.5l9 9M12.5 3.5l-9 9", plus: "M8 3v10M3 8h10", minus: "M3 8h10",
  fit: "M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10", theme: "M8 2a6 6 0 100 12zM8 2a6 6 0 010 12",
  tree: "M2.5 3h4M2.5 3v9.5h4M2.5 8h4M9 3h5M9 8h5M9 12.5h5", play: "M4 2.5v11l9-5.5z", hand: "M3 2.5l10 5-4.5 1.5L7 13.5z",
  eye: "M1.5 8C4 4 12 4 14.5 8 12 12 4 12 1.5 8zM8 6.2a1.8 1.8 0 100 3.6 1.8 1.8 0 000-3.6z", again: "M13 8a5 5 0 11-1.5-3.5M13 2v3h-3",
  clock: "M8 2a6 6 0 100 12A6 6 0 008 2zM8 5v3.2l2.2 1.5", warn: "M8 2L14.5 13.5h-13zM8 6.5v3.5M8 11.8v.2", check: "M2.5 8.5l3.5 3.5 7.5-8",
  book: "M8 4C6 2.5 3.5 2.5 2 3v9.5c1.5-.5 4-.5 6 1 2-1.5 4.5-1.5 6-1V3c-1.5-.5-4-.5-6 1zM8 4v9.5", flow: "M2 3.5h5v3H2zM9 9.5h5v3H9zM4.5 6.5V11H9",
  phone: "M5 1.5h6v13H5zM7.3 12.5h1.4", screen: "M1.5 2.5h13v8.5h-13zM5.5 14h5M8 11v3",
};
I.hook = I.method = F; I.module = I.file; I.interface = I.type = I.struct = I.enum = I.shapes; I.handler = I.route;

export function icon(name, size = 14) {
  return svg("svg", { viewBox: "0 0 16 16", width: size, height: size, class: "ic", "aria-hidden": "true" }, svg("path", { d: I[name] || I.file }));
}

export const ROLES = { page: "Page", component: "Component", route: "Route", model: "Model", shapes: "Data shapes", script: "Script", logic: "Logic", test: "Test", config: "Setup" };

/** A coloured tile with the role's own glyph. The colour never stands alone: the glyph differs too, and the name is in the title. */
export function tile(role, kind) {
  return h("span.tile", { "data-role": role in ROLES ? role : "config", title: ROLES[role] || kind || "" }, icon(kind === "folder" ? "folder" : kind === "class" ? "class" : role in ROLES ? role : kind || "file", 12));
}

export const KIND = { function: "function", method: "method", class: "class", component: "component", hook: "inline function", interface: "data shape", type: "type", enum: "list of choices", struct: "data shape", module: "file", constant: "value", variable: "value" };

export function button(label, act, opt = {}) {
  return h("button" + (opt.cls ? "." + opt.cls : ""), { type: "button", onclick: act, title: opt.title, "aria-label": opt.icon && !label ? opt.title : null, "aria-pressed": opt.on == null ? null : String(opt.on), disabled: !!opt.off }, opt.icon && icon(opt.icon), label && h("span", label), opt.key && h("kbd", opt.key));
}

/** One row of choices where exactly one is on. */
export function choices(list, value, pick, label) {
  const el = h("div.seg", { role: "group", "aria-label": label });
  el.set = v => fill(el, list.filter(Boolean).map(([k, name, title, ic]) => h("button", { type: "button", "aria-pressed": String(k === v), title, onclick: () => { if (k !== v) { el.set(k); pick(k); } } }, ic && icon(ic), name)));
  el.set(value);
  return el;
}

export const notice = (title, text, ...more) => h("div.notice", h("h2", title), text && h("p", prose(text)), more);
export const waiting = text => h("div.waiting", { role: "status" }, text);

/** Runs an async piece of drawing inside el: a waiting line appears only if it takes a moment, and errors are said in plain words.
 *  Only the latest call for an element counts. */
export async function into(el, job, text = "Drawing…") {
  const turn = el._turn = (el._turn || 0) + 1, mine = () => el._turn === turn;
  const t = setTimeout(() => { if (mine()) fill(el, waiting(text)); }, 180);
  try {
    const kids = await job(mine);
    if (mine() && kids !== undefined) fill(el, kids);
  } catch (e) {
    if (!mine()) return;
    console.error(e);
    fill(el, notice(e.status ? "That did not work" : "Something broke while drawing this", e.message));
  } finally { clearTimeout(t); }
}

// ---------------------------------------------------------------- where things are

export const spanText = sp => sp ? sp.join(".") : "";
export const textSpan = t => t ? t.split(".").map(Number) : null;
export const covers = (sp, line) => sp && sp[0] <= line && line <= sp[2];

/** Elements that stand for a place in the code: hovering colours it there. */
export function points(el, path, spans) {
  const list = !spans ? [] : typeof spans[0] === "number" ? [spans] : spans;
  el.addEventListener("pointerenter", () => bus.emit("mark", { path, spans: list }));
  el.addEventListener("pointerleave", () => bus.emit("mark", null));
  return el;
}
