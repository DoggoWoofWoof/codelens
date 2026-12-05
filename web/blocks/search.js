// Ctrl+K: functions, files, and the text of the code itself.
import { h, fill, icon, tile, debounce, KIND, base, dir } from "../lib.js";

export class Search {
  constructor(cx) {
    this.cx = cx;
    this.input = h("input", { type: "text", placeholder: "A function, a file, or any words in the code", "aria-label": "Search", spellcheck: "false", autocomplete: "off", oninput: debounce(() => this.run(), 110), onkeydown: e => this.keys(e) });
    this.out = h("div.scroll");
    this.el = h("dialog.seek", { "aria-label": "Search", onclick: e => { if (e.target === this.el) this.el.close(); } }, this.input, this.out, h("footer", h("span", h("kbd", "↑"), " ", h("kbd", "↓"), " choose"), h("span", h("kbd", "Enter"), " see inside"), h("span", h("kbd", "Shift"), " ", h("kbd", "Enter"), " only show its code"), h("span", h("kbd", "Esc"), " close")));
    this.rows = []; this.at = 0;
  }

  open() { if (this.el.open) return; this.el.showModal(); this.input.select(); this.run(); }

  async run() {
    const q = this.input.value.trim(), turn = this.turn = (this.turn || 0) + 1;
    if (!q) { this.rows = []; fill(this.out, h("h3", "Try a name, or a message you saw on the screen")); return; }
    const [a, b] = await Promise.all([this.cx.p.get("search", { q }), q.length > 2 ? this.cx.p.get("grep", { q }) : []]).catch(e => [{ symbols: [], files: [], error: e.message }, []]);
    if (turn !== this.turn) return;
    this.rows = [];
    const row = (act, code, ...kids) => { const i = this.rows.length, el = h("button.hit", { type: "button", tabindex: "-1", onclick: e => { this.el.close(); (e.shiftKey ? code : act)(); }, onpointermove: () => { if (this.at !== i) { this.at = i; this.mark(); } } }, kids); this.rows.push(el); return el; };
    const syms = a.symbols.slice(0, 14).map(s => { const code = () => this.cx.show(s.path, s.span); return row(s.kind === "variable" ? code : () => this.cx.fn(s.sid, s.path, s.span), code, tile(s.role, s.kind), h("b", s.name, " ", h("span.soft", { style: { "font-weight": 400 } }, KIND[s.kind] || s.kind)), h("span.where", "⁦" + s.path + "⁩")); });
    const files = a.files.slice(0, 6).map(f => row(() => this.cx.parsed.has(f.path) ? this.cx.go({ v: "map", at: f.path, f: f.path, l: null }) : this.cx.show(f.path, null), () => this.cx.show(f.path, null), f.role ? tile(f.role) : icon("file"), h("b", base(f.path)), h("span.where", "⁦" + dir(f.path) + "⁩")));
    const text = b.slice(0, 30).map(g => { const go = () => this.cx.show(g.path, [g.line, g.col, g.line, g.col + q.length]); return row(go, go, icon("search", 12), h("span.tx", g.text.trim()), h("span.where", `⁦${base(g.path)}:${g.line}⁩`)); });
    fill(this.out, a.error && h("h3", a.error), syms.length > 0 && h("h3", "Functions and classes"), syms, files.length > 0 && h("h3", "Files"), files, text.length > 0 && h("h3", "In the code"), text, !this.rows.length && !a.error && h("h3", "Nothing has that in it. Try fewer letters."));
    this.at = 0;
    this.mark();
  }

  mark() { this.rows.forEach((r, i) => r.setAttribute("aria-selected", String(i === this.at))); this.rows[this.at]?.scrollIntoView({ block: "nearest" }); }

  keys(e) {
    const n = this.rows.length;
    if (e.key === "ArrowDown") this.at = (this.at + 1) % (n || 1);
    else if (e.key === "ArrowUp") this.at = (this.at + n - 1) % (n || 1);
    else if (e.key === "Enter") { this.rows[this.at]?.dispatchEvent(new MouseEvent("click", { bubbles: true, shiftKey: e.shiftKey })); e.preventDefault(); return; }
    else return;
    e.preventDefault();
    this.mark();
  }
}
