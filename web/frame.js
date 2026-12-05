// Runs inside the sealed preview. It draws the markup it is given and reports what the reader does with it. It has no network and no
// access to the main page; the two only exchange messages.
(() => {
  const given = new Map();                                                    // pictures and fonts handed over by the page, when there is no server to ask
  const real = t => t && t.replace(/cl-asset:[\w.~%/-]+/g, m => given.get(m) || "data:,");
  let last = null;
  const root = document.getElementById("root"), css = document.getElementById("css"), more = document.getElementById("more"), BODY = document.body, HTML = document.documentElement;
  let picking = false, names = [], hot = new Set(), seq = 0, rings = [], typing = 0, ring = null, label = null, chosen = null;
  const tell = m => parent.postMessage({ cl: 1, ...m }, "*");
  const at = el => { const n = el && el.closest && el.closest("[data-i]"); return n ? +n.dataset.i : null; };
  const chain = el => { const out = []; for (let n = el; n && n !== root; n = n.parentElement) if (n.dataset?.i) out.push(+n.dataset.i); return out; };
  const find = i => root.querySelector(`[data-i="${i}"]`);

  // ------------------------------------------------------------------------ drawing

  /** Change `a` into `b` while keeping what is the same, so focus, the caret and scroll positions survive a redraw. */
  function morph(a, b) {
    const old = [...a.childNodes], now = [...b.childNodes];
    now.forEach((n, i) => {
      const o = old[i];
      if (!o) { a.append(n); return; }
      if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName || o.nodeType === 1 && o.type !== n.type) { o.replaceWith(n); return; }
      if (n.nodeType !== 1) { if (o.data !== n.data) o.data = n.data; return; }
      for (const t of [...o.attributes]) if (!n.hasAttribute(t.name)) o.removeAttribute(t.name);
      for (const t of n.attributes) if (o.getAttribute(t.name) !== t.value) o.setAttribute(t.name, t.value);
      field(o, n);
      morph(o, n);
    });
    for (const o of old.slice(now.length)) o.remove();
  }

  function field(o, n) {
    const busy = o === document.activeElement && typing > seq;                // the answer is older than what was typed since
    if (o.tagName === "INPUT" && (o.type === "checkbox" || o.type === "radio")) { if (n.hasAttribute("checked") || hot.has(+n.dataset.i)) o.checked = n.hasAttribute("checked"); }
    else if (o.tagName === "INPUT" && o.type !== "file") { if (!busy && (n.hasAttribute("value") || hot.has(+n.dataset.i)) && o.value !== n.value) o.value = n.value; }
    else if (o.tagName === "TEXTAREA") { if (!busy && hot.has(+n.dataset.i) && o.value !== n.value) o.value = n.value; }
    else if (o.tagName === "SELECT" && !busy) { const v = n.value; queueMicrotask(() => { if (hot.has(+o.dataset.i)) o.value = v; }); }
  }

  function draw(m) {
    if (m.css == null && last) m.css = last.css;
    last = m;
    seq = m.seq; hot = new Set(m.hot); names = m.names;
    const sheet = real(m.css || ""), extra = real(m.more);
    if (css.textContent !== sheet) css.textContent = sheet;
    if (more.textContent !== extra) more.textContent = extra;
    for (const [el, d] of [[HTML, m.doc.html], [BODY, m.doc.body]]) {
      el.className = d.class || "";
      el.setAttribute("style", real(d.style) || "");
      if (d.theme) el.dataset.theme = d.theme; else delete el.dataset.theme;
    }
    HTML.classList.toggle("cl-pick", picking);
    const t = document.createElement("template");
    t.innerHTML = real(m.html);
    if (m.fresh) { root.replaceChildren(t.content); scrollTo(0, 0); } else morph(root, t.content);
    for (const s of root.querySelectorAll("cl-img[data-size]")) { const [w, h] = s.dataset.size.split("x"); if (!s.style.width) s.style.width = w + "px"; if (!s.style.height) s.style.height = h + "px"; }
    light([]);
    mark(null);
    if (m.fresh) root.querySelector("[autofocus]")?.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------- light and labels

  function box(el, r) {
    let b = el.getBoundingClientRect();
    if (!b.width && !b.height && el.firstElementChild) b = el.firstElementChild.getBoundingClientRect();
    r.style.left = b.left + "px"; r.style.top = b.top + "px"; r.style.width = b.width + "px"; r.style.height = b.height + "px";
    return b;
  }

  function mark(i) {
    ring?.remove(); label?.remove(); ring = label = null;
    const el = i == null ? null : find(i);
    if (!el) return;
    ring = document.createElement("div"); ring.id = "cl-ring"; ring.className = "cl-ring";
    label = document.createElement("div"); label.id = "cl-name"; label.textContent = names[i] || el.localName;
    HTML.append(ring, label);
    const b = box(el, ring), w = label.offsetWidth;
    label.style.left = Math.max(2, Math.min(b.left, innerWidth - w - 4)) + "px";
    label.style.top = (b.top > 24 ? b.top - 23 : Math.min(b.bottom + 4, innerHeight - 24)) + "px";
  }

  function light(list, scroll) {
    for (const r of rings) r.remove();
    rings = [];
    list.slice(0, 40).forEach((i, k) => {
      const el = find(i);
      if (!el) return;
      if (!k && scroll) el.scrollIntoView({ block: "nearest" });
      const r = document.createElement("div");
      r.className = "cl-ring";
      HTML.append(r);
      box(el, r);
      rings.push(r);
    });
  }

  // ------------------------------------------------------------------ what the reader does

  const value = el => el.type === "checkbox" || el.type === "radio" ? el.checked : el.value;
  /** Everything filled in so far, so a handler that reads a form finds it. */
  const form = () => [...root.querySelectorAll("input, textarea, select")].filter(e => e.type !== "file" && e.dataset.i && (value(e) || hot.has(+e.dataset.i) || e.type === "checkbox")).slice(0, 200).map(e => [+e.dataset.i, value(e)]);
  const send = (kind, el, data) => tell({ t: "event", kind, i: at(el), up: chain(el), data: { form: form(), ...data }, seq: ++typing });

  addEventListener("click", e => {
    const el = e.target;
    if (picking) { e.preventDefault(); e.stopPropagation(); chosen = at(el); if (chosen != null) tell({ t: "pick", i: chosen }); return; }
    const field = el.closest("input, select, textarea, option"), box = field && (field.type === "checkbox" || field.type === "radio");
    if (el.closest("a, button, form") && !box && !(field && field.type !== "submit" && field.type !== "button") || el.closest('input[type="file"]')) e.preventDefault();
    if (el.closest("label") && !field) return;                               // the browser clicks its field next, and that one counts
    send("click", el);
  }, true);
  addEventListener("dblclick", e => { if (!picking) send("dblclick", e.target); }, true);
  addEventListener("submit", e => e.preventDefault(), true);
  let wait = 0;
  addEventListener("input", e => {
    const el = e.target;
    if (el.type === "checkbox" || el.type === "radio" || el.tagName === "SELECT") return;
    typing++;
    clearTimeout(wait);
    wait = setTimeout(() => send("input", el, { value: value(el) }), 140);
  }, true);
  addEventListener("change", e => { const el = e.target; if (el.type === "checkbox" || el.type === "radio" || el.tagName === "SELECT") send("input", el, { value: value(el) }); }, true);
  addEventListener("keydown", e => {
    if (picking) { if (e.key === "Escape") tell({ t: "leave" }); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); tell({ t: "search" }); return; }
    if (["Shift", "Control", "Alt", "Meta", "Tab"].includes(e.key)) return;
    const el = e.target, text = /^(INPUT|TEXTAREA)$/.test(el.tagName);
    if (e.key === "Enter" && el.tagName === "INPUT") { e.preventDefault(); clearTimeout(wait); send("input", el, { value: value(el) }); }
    if (!text || ["Enter", "Escape", "ArrowUp", "ArrowDown", "Backspace"].includes(e.key)) send("keydown", el, { key: e.key, ctrl: e.ctrlKey || e.metaKey, shift: e.shiftKey });
  }, true);
  for (const k of ["focusin", "focusout"]) addEventListener(k, e => { if (!picking) send(k === "focusin" ? "focus" : "blur", e.target); }, true);
  let over = null, overUp = [];
  addEventListener("pointerover", e => {
    const i = at(e.target);
    if (i === over) return;
    const was = overUp;
    over = i; overUp = chain(e.target);
    if (picking) { mark(i); tell({ t: "hover", i }); return; }
    tell({ t: "over", up: overUp, was });
  }, true);
  document.addEventListener("pointerleave", () => { if (picking) { mark(null); tell({ t: "hover", i: null }); } else if (overUp.length) tell({ t: "over", up: [], was: overUp }); over = null; overUp = []; });
  addEventListener("scroll", () => { light([]); mark(null); tell({ t: "scroll" }); }, { capture: true, passive: true });

  addEventListener("message", e => {
    if (e.source !== parent) return;
    const m = e.data;
    if (m.t === "draw") draw(m);
    else if (m.t === "files") { for (const [k, b] of m.files) if (!given.has(k)) given.set(k, URL.createObjectURL(b)); if (last) draw({ ...last, fresh: false }); }
    else if (m.t === "mode") { picking = m.pick; HTML.classList.toggle("cl-pick", picking); mark(null); }
    else if (m.t === "light") light(m.list, m.scroll);
  });
  tell({ t: "ready" });
})();
