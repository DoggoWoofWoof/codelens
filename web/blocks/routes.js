// The doors of the server: every address it answers, the function behind it, and who knocks.
import { h, fill, icon, tile, button, into, prose, plural, notice, points, debounce, base } from "../lib.js";

export class RoutesView {
  constructor(cx) {
    this.cx = cx;
    this.input = h("input", { type: "search", placeholder: "Filter addresses", "aria-label": "Filter addresses", oninput: debounce(() => this.draw(), 120) });
    this.count = h("span.soft");
    this.main = h("div.scroll");
    this.open = new Set();
    this.el = h("div.view", h("div.bar", h("h2", { style: { "font-size": "15px" } }, "Addresses"), this.count, h("span.gap"), this.input), this.main);
  }

  show(now) {
    const want = now.r != null ? +now.r : null;
    if (want != null && want !== this.want) { this.open.add(want); this.input.value = ""; }
    const move = want !== this.want;
    this.want = want;
    into(this.main, async () => {
      this.r = await this.cx.p.get("routes");
      this.draw();
      if (move && want != null) this.main.querySelector(`[data-id="${want}"]`)?.scrollIntoView({ block: "center" });
    }, "Finding the addresses…");
  }

  draw() {
    const q = this.input.value.trim().toLowerCase(), { routes, loose } = this.r, hits = routes.filter(r => `${r.method} ${r.path} ${r.handler?.name || ""} ${r.file}`.toLowerCase().includes(q));
    this.count.textContent = `${plural(routes.length, "address", "addresses")}, ${routes.filter(r => r.callers.length).length} used by this repository itself`;
    const out = loose.filter(l => `${l.method} ${l.url} ${l.path}`.toLowerCase().includes(q));
    fill(this.main, !routes.length && !loose.length && notice("No addresses here", "This repository does not answer web requests in a way CodeLens recognises."), hits.map(r => this.row(r)),
      out.length > 0 && h("div.lists", h("div", h("h3", "Requests that leave this repository ", h("span", out.length)), h("p.soft", { style: { "margin-bottom": "6px" } }, "No address here answers them, so they go to another service."), h("ul.rows", out.map(l => h("li", points(h("button.row", { type: "button", onclick: () => this.cx.show(l.path, l.span) }, icon("outside", 13), h("b", `${l.method} ${l.url}`), h("span.where", `${base(l.path)}:${l.span[0]}`)), l.path, l.span)))))));
  }

  row(r) {
    const on = this.open.has(r.id), cx = this.cx, bits = r.path.split(/(:\w+\*?|\{[^}]+\}|<[^>]+>|\[[^\]]+\])/).map((t, i) => i % 2 ? h("em", t) : t);
    const head = points(h("button", { type: "button", "aria-expanded": String(on), onclick: () => { on ? this.open.delete(r.id) : this.open.add(r.id); if (!on) cx.show(r.file, r.handler?.span || r.span); this.draw(); } }, h("span.m", r.method), h("span.u", bits), h("span.w", r.callers.length ? `asked for in ${plural(r.callers.length, "place")}` : "not asked for here"), on && h("span.d", prose(r.say))), r.file, r.span);
    return h("div.rt", { "data-id": String(r.id) }, head, on && h("div.in",
      h("div.acts", r.handler && button("See inside the function that answers", () => cx.fn(r.handler.sid, r.handler.path, r.handler.span), { cls: "btn", icon: "function" }), button(`${base(r.file)}, line ${r.span[0]}`, () => cx.show(r.file, r.span), { cls: "btn" }), h("span.soft.small", { style: { "align-self": "center" } }, r.framework)),
      r.middle.length > 0 && h("p", "First passes through ", r.middle.map((m, i) => [i ? ", " : "", h("code", m)])),
      r.callers.length > 0 && h("div", h("p.soft", "Who asks for it"), h("ul.rows", r.callers.map(c => h("li", points(h("button.row", { type: "button", onclick: () => cx.show(c.use.path, c.use.span), ondblclick: () => c.sid && cx.fn(c.sid, c.path, c.span), title: c.url }, tile(c.role, c.kind), h("b", c.name || base(c.use.path)), h("span.where", `${base(c.use.path)}:${c.use.span[0]}`)), c.use.path, c.use.span)))))));
  }
}
