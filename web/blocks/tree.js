// The repository as folders and files. Folders are filled only when opened, so a huge repository costs nothing.
import { h, fill, icon, tile, debounce, base, dir } from "../lib.js";

export class Tree {
  constructor(cx) {
    this.cx = cx;
    this.root = { name: "", path: "", dirs: new Map(), files: [] };
    this.open = new Set();
    for (const f of cx.info.files) {
      let at = this.root;
      const parts = f[0].split("/");
      for (const p of parts.slice(0, -1)) {
        if (!at.dirs.has(p)) at.dirs.set(p, { name: p, path: at.path ? `${at.path}/${p}` : p, dirs: new Map(), files: [] });
        at = at.dirs.get(p);
      }
      at.files.push({ name: parts.at(-1), path: f[0], size: f[1], role: f[2], loc: f[3], lang: f[4] });
    }
    this.box = h("div.tree", { role: "tree", "aria-label": "Files" });
    this.input = h("input", { type: "search", placeholder: "Filter files", "aria-label": "Filter files", oninput: debounce(() => this.draw(), 120) });
    this.el = h("nav.side", { "aria-label": "Files" }, h("div.side-top", this.input), this.box);
    this.box.addEventListener("keydown", e => this.keys(e));
    if (this.root.dirs.size === 1 && !this.root.files.length) this.open.add([...this.root.dirs.values()][0].path);
    this.draw();
  }

  /** A folder that holds only one other folder is shown together with it, as a/b/c. */
  squeeze(d) {
    let name = d.name;
    while (d.dirs.size === 1 && !d.files.length) { d = [...d.dirs.values()][0]; name += "/" + d.name; }
    return [d, name];
  }

  draw() {
    const q = this.input.value.trim().toLowerCase();
    if (!q) { fill(this.box, this.rows(this.root, 0)); this.mark(); return; }
    const words = q.split(/\s+/), hits = this.cx.info.files.filter(f => { const p = f[0].toLowerCase(); return words.every(w => p.includes(w)); });
    hits.sort((a, b) => (base(b[0]).toLowerCase().includes(q) - base(a[0]).toLowerCase().includes(q)) || a[0].length - b[0].length);
    fill(this.box, hits.slice(0, 200).map(f => this.file({ name: base(f[0]), path: f[0], role: f[2], loc: f[3], lang: f[4] }, 0, dir(f[0]))), !hits.length && h("p.soft", { style: { padding: "6px 12px" } }, "No file has that in its name. Ctrl+K also searches inside the code."), hits.length > 200 && h("p.soft", { style: { padding: "6px 12px" } }, `${hits.length - 200} more. Type a little more.`));
    this.mark();
  }

  rows(d, depth) {
    const out = [];
    for (const x of [...d.dirs.values()].sort((a, b) => a.name.localeCompare(b.name))) out.push(...this.folder(x, depth));
    for (const f of d.files.sort((a, b) => a.name.localeCompare(b.name))) out.push(this.file(f, depth));
    const more = this.cx.info.more?.[d.path];
    if (more) out.push(h("button.more", { type: "button", disabled: true, style: { "--d": depth } }, `and ${more.toLocaleString()} more files`));
    return out;
  }

  folder(d0, depth) {
    const [d, name] = this.squeeze(d0), on = this.open.has(d.path);
    const b = h("button", { type: "button", role: "treeitem", "aria-expanded": String(on), "aria-level": String(depth + 1), style: { "--d": depth }, title: d.path, onclick: () => this.turn(d, b, depth) }, h("span.turn", icon("next", 10)), h("span.name", name));
    b.path = d.path;
    const kids = h("div", { role: "group" });
    b.kids = kids;
    if (on) fill(kids, this.rows(d, depth + 1));
    return [b, kids];
  }

  turn(d, b, depth) {
    const on = !this.open.has(d.path);
    on ? this.open.add(d.path) : this.open.delete(d.path);
    b.setAttribute("aria-expanded", String(on));
    fill(b.kids, on ? this.rows(d, depth + 1) : []);
    this.mark();
  }

  file(f, depth, where) {
    const b = h("button" + (f.loc ? "" : ".plain"), { type: "button", role: "treeitem", "aria-level": String(depth + 1), style: { "--d": depth }, title: f.path, onclick: () => this.cx.show(f.path, null) }, f.loc ? tile(f.role) : icon("file", 12), h("span.name", f.name), where && h("span.loc", where), !where && f.loc > 0 && h("span.loc", f.loc.toLocaleString()));
    b.path = f.path;
    return b;
  }

  /** Follow the code panel: open the folders around its file and mark it. */
  select(path) {
    if (path === this.now) return;
    this.now = path;
    if (!path) return;
    let d = dir(path), grew = false;
    while (d) { if (!this.open.has(d)) { this.open.add(d); grew = true; } d = dir(d); }
    if (grew && !this.input.value) this.draw(); else this.mark();
    this.box.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }

  mark() {
    for (const b of this.box.querySelectorAll('[aria-selected="true"]')) b.removeAttribute("aria-selected");
    if (this.now) for (const b of this.box.querySelectorAll("button")) if (b.path === this.now) b.setAttribute("aria-selected", "true");
  }

  keys(e) {
    const all = [...this.box.querySelectorAll("button:not(:disabled)")], i = all.indexOf(document.activeElement);
    if (i < 0) return;
    const b = all[i], wide = b.getAttribute("aria-expanded");
    if (e.key === "ArrowDown") all[i + 1]?.focus();
    else if (e.key === "ArrowUp") all[i - 1]?.focus();
    else if (e.key === "ArrowRight" && wide === "false" || e.key === "ArrowLeft" && wide === "true") b.click();
    else if (e.key === "ArrowLeft") all.slice(0, i).reverse().find(x => x.hasAttribute("aria-expanded") && b.path?.startsWith(x.path + "/"))?.focus();
    else return;
    e.preventDefault();
  }
}
