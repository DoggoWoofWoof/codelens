// "Data & State": core domain models/classes/structs, where each is created, and which functions mutate or read its state.
import { h, fill, tile, icon, button, points, base, plural, prose } from "../lib.js";

const KIND = {
  class: "Class",
  struct: "Struct",
  interface: "Interface",
  enum: "Enum",
  type: "Type",
};

const HOW = {
  call: "calls",
  new: "creates",
  inherit: "inherits",
  read: "reads",
  write: "writes",
  import: "imports",
  type: "uses type",
  component: "renders",
  route: "serves",
};

export class EntitiesView {
  constructor(cx) {
    this.cx = cx;
    this.data = null;
    this.filter = "";
    this.main = h("div.sheet-text.ent-text");
    this.el = h("div.view", h("div.scroll", this.main));
  }

  async show(now) {
    if (!this.data) {
      fill(this.main, h("h1", "Data & State"), h("p.soft", "Mapping models, creators, and state changes across files…"));
      try {
        this.data = await this.cx.p.get("entities");
      } catch (e) {
        fill(this.main, h("h1", "Data & State"), h("p.wrong", `Could not build the Data & State map: ${e.message || e}`));
        return;
      }
    }
    this.draw(now);
  }

  draw(now) {
    const cx = this.cx, d = this.data, all = d.entities || [], tables = d.tables || [];
    const header = [
      h("h1", "Data & State"),
      h("p.lead", "The classes, structs and data models that hold the repository's state: what fields they keep, where instances are made, and every method or function that changes them."),
    ];
    if (!all.length) {
      fill(this.main, ...header,
        tables.length > 0 ? this.tablesSection(tables) : null,
        h("p.soft", { style: { marginTop: "16px" } }, "No classes, structs or data models with tracked state were found in the analysed source files."));
      return;
    }

    const q = this.filter.trim().toLowerCase();
    const visible = q ? all.filter(e =>
      e.name.toLowerCase().includes(q) ||
      (e.qual || "").toLowerCase().includes(q) ||
      e.path.toLowerCase().includes(q) ||
      e.fields.some(f => f.name.toLowerCase().includes(q))
    ) : all;

    const current = all.find(e => e.sid === now.ent) || visible[0] || all[0];

    const searchInput = h("input.ent-find", {
      type: "search",
      value: this.filter,
      placeholder: `Filter ${all.length} models by name, file, or field…`,
      "aria-label": "Filter entities",
      oninput: e => {
        this.filter = e.target.value;
        const caret = e.target.selectionStart;
        this.draw(now);
        const again = this.main.querySelector(".ent-find");
        if (again) { again.focus(); again.setSelectionRange(caret, caret); }
      },
    });

    const seen = new Map();
    for (const e of visible) seen.set(e.name, (seen.get(e.name) || 0) + 1);
    const picker = h("div.j-acts.ent-pick", visible.map(e =>
      h("button.chip" + (e.db ? ".ent-db" : ""), {
        type: "button",
        "aria-pressed": e.sid === current.sid ? "true" : "false",
        title: `${e.qual || e.name} (${e.path}) — ${plural(e.fields.length, "field")}, ${plural(e.mutators.length, "state change")}`,
        onclick: () => cx.go({ v: "entities", ent: e.sid, f: e.path, l: e.span.join(".") }),
      },
      tile(e.role, e.kind),
      h("span", e.name, seen.get(e.name) > 1 && h("span.place", " ", base(e.path))),
      (e.fields.length > 0 || e.mutators.length > 0) && h("span.n", `${e.fields.length}f · ${e.mutators.length}m`),
      e.db && h("span.ent-badge", "DB"))));

    const listBox = h("div.ent-bar",
      h("div.ent-head-row", searchInput, h("span.soft.small", `${visible.length} of ${plural(d.count || all.length, "entity")} shown`)),
      visible.length ? picker : h("p.soft.small", "No matching models."));

    const detail = this.renderEntity(current);

    fill(this.main, ...header,
      tables.length > 0 && this.tablesSection(tables),
      listBox,
      detail);
  }

  tablesSection(tables) {
    const cx = this.cx;
    return h("section.ent-tables",
      h("h2", "Database tables & schemas"),
      h("p", "Schema definitions found in SQL or Prisma files. Click one to jump to its definition."),
      h("div.j-acts", tables.slice(0, 24).map(t =>
        h("button.chip", {
          type: "button",
          title: `${t.path}, line ${t.line}`,
          onclick: () => cx.show(t.path, [t.line, 0, t.line, 0]),
        }, icon("shapes", 13), h("span", t.name), h("span.n", `L${t.line}`)))));
  }

  renderEntity(e) {
    const cx = this.cx;
    const row = (x, extra, kindText) => h("li",
      points(
        h("button.row", {
          type: "button",
          title: `${x.path}, line ${x.use?.span?.[0] ?? x.span?.[0] ?? 1}`,
          onclick: () => x.use ? cx.show(x.use.path, x.use.span) : cx.fn(x.sid, x.path, x.span),
          ondblclick: () => x.sid && cx.fn(x.sid, x.path, x.span),
        },
        tile(x.role, x.kind),
        h("b", x.qual || x.name, h("span.place", " ", base(x.path), x.use?.span?.[0] ? `:${x.use.span[0]}` : "")),
        h("span.where", [kindText, x.test && " (test)"]))
        , x.use?.path || x.path, x.use?.span || x.span),
      extra);

    const section = (title, emptyText, items, renderItem) => h("div.ent-sec",
      h("h3", title, " ", items.length > 0 && h("span", items.length)),
      items.length ? h("ul.rows", items.map(renderItem)) : h("p.soft", emptyText));

    const linksChip = (b, label) => b.sid
      ? h("button.chip", { type: "button", onclick: () => cx.fn(b.sid, b.path, b.span), title: `${b.path}, line ${b.span[0]}` }, h("span", b.qual || b.name))
      : h("span.chip", h("span", b.qual || b.name));

    return h("section.ent-detail",
      h("header.ent-title",
        tile(e.role, e.kind),
        h("div.ent-id",
          h("h2", h("button.link", { type: "button", onclick: () => cx.show(e.path, e.span) }, e.qual || e.name)),
          h("div.ent-meta",
            h("span.tag", KIND[e.kind] || e.kind),
            h("button.link.small", { type: "button", onclick: () => cx.show(e.path, e.span) }, `${e.path}:${e.span[0]}`),
            e.nfiles > 0 && h("span.soft.small", `· used across ${plural(e.nfiles, "file")}`),
            e.table && h("button.chip", { type: "button", onclick: () => cx.show(e.table.path, [e.table.line, 0, e.table.line, 0]) }, h("span", `table: ${e.table.name}`)),
            e.db && !e.table && h("span.ent-badge", "Reaches database"))),
        button("In Function", () => cx.fn(e.sid, e.path, e.span), { icon: "function" })),

      e.doc && h("p.soft.ent-doc", prose(e.doc)),

      (e.bases.length > 0 || e.subclasses.length > 0) && h("div.ent-rel",
        e.bases.length > 0 && h("div.j-cands", h("span", "Built on: "), e.bases.map(b => linksChip(b))),
        e.subclasses.length > 0 && h("div.j-cands", h("span", "Extended by: "), e.subclasses.map(s => linksChip(s)))),

      h("div.ent-sec",
        h("h3", "Fields & state held", " ", e.fields.length > 0 && h("span", e.fields.length)),
        e.fields.length ? h("ul.ent-fields", e.fields.map(f => h("li",
          h("code.ent-fname", f.name),
          h("span.ent-fwriters", f.writers.length
            ? ["written by ", ...f.writers.flatMap((w, i) => [i ? ", " : "", h("button.link", { type: "button", onclick: () => cx.fn(w.sid, w.path, w.span), title: `${w.path}, line ${w.span[0]}` }, w.qual || w.name)])]
            : h("span.soft", "declared / read")))))
        : h("p.soft", "No explicit fields or `self.field` writes detected directly inside its methods.")),

      h("div.ent-cols",
        section("Where it is created", "No direct construction calls found in analysed files.", e.creators, x =>
          row(x, null, x.through || "creates")),
        section("What changes its state", "No field assignments or state-changing method calls detected.", e.mutators, x =>
          row(x,
            (x.writes?.length || x.through) ? h("div.j-cands",
              x.through && h("span.ent-via", x.through === "field =" ? "direct field write" : `via ${x.through}`),
              ...(x.writes || []).map(w => h("code", w))) : null,
            x.writes?.length ? `sets ${x.writes.length}` : "mutates"))),

      section("Also reads or uses it", "No other external readers outside its creators and mutators.", e.readers, x =>
        row(x, null, HOW[x.how] || x.how || "uses")));
  }
}
