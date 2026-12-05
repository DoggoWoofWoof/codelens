// The first page: paste a GitHub address or pick a folder, or go back to something opened before.
import { h, fill, engine, button, plural } from "../lib.js";

const ago = t => { const d = (Date.now() / 1000 - t) / 86400; return d < 1 ? "today" : d < 2 ? "yesterday" : d < 31 ? `${Math.floor(d)} days ago` : new Date(t * 1000).toLocaleDateString(); };
const size = n => n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.ceil(n / 1e3)} KB`;

const TRY = [
  ["karpathy/nanoGPT", "a small language model, drawn layer by layer"],
  ["pallets/click", "a well-known Python library"],
  ["spring-projects/spring-petclinic", "a web app in Java, with its addresses"],
  ["tokio-rs/mini-redis", "a small Redis server and client in Rust"],
  ["gin-gonic/examples", "short web servers in Go"],
];

export function home(done, first) {
  const input = h("input", { type: "text", placeholder: engine.local ? "owner/repo, a GitHub link, or C:\\a\\folder" : "owner/repo or a GitHub link", "aria-label": "Repository", spellcheck: "false", autocomplete: "off" });
  const go = h("button.main", { type: "submit" }, "Open"), status = h("div", { "aria-live": "polite" }), recent = h("section.recent", { hidden: true });
  const wrong = text => fill(status, h("div.wrong", { role: "alert" }, text));
  let busy = false;

  async function open(what, all) {
    if (busy) return;
    if (what.source != null && !(what.source = what.source.trim())) { input.focus(); return; }
    input.value = !what.kind || what.kind === "github" ? what.source || "" : "";
    busy = go.disabled = true;
    const label = h("div.small", engine.local ? "Getting ready…" : "Getting ready… The first visit downloads the engine (about 12 MB); later visits reuse it."), bar = h("i", { style: { width: "0" } });
    fill(status, h("div.progress", label, h("div.meter", bar), !engine.local && h("div.small.soft", "Keep this tab in front until it is done: browsers pause tabs that are in the background.")));
    try {
      const r = await engine.open(what, s => {
        label.textContent = s.total ? `${s.stage}: ${s.done.toLocaleString()} of ${plural(s.total, "file")}` : `${s.stage}…`;
        bar.style.width = (s.total ? 100 * s.done / s.total : 4) + "%";
      }, all);
      if (r.big) fill(status, tooBig(what, r)); else done(r.id);
    } catch (e) {
      if (e.click) fill(status, h("div.ask", h("p", e.message), button(`Open ${what.name}`, () => open(what), { cls: "btn" })));
      else wrong(e.message);
    } finally { busy = go.disabled = false; }
  }

  /** A repository that would keep a browser tab busy for minutes: offer its parts. */
  function tooBig(what, { big, name, id, github }) {
    const [owner, repo, ref, ...at] = id.split("~"), part = p => ({ source: `${owner}/${repo}/tree/${[ref || "HEAD", ...at, p].join("/")}` });
    return h("div.ask", h("p", `${name} has ${plural(big.files, "code file")}, ${size(big.bytes)} of text. That is a lot for one browser tab, and for one sitting.${github ? " Pick the part you want to understand first:" : ""}`),
      github && h("ul", big.parts.map(([p, n, b]) => h("li", h("button.go", { type: "button", onclick: () => open(part(p)) }, h("b", p), h("span.num", `${plural(n, "file")}, ${size(b)}`))))),
      button("Open all of it anyway", () => open(what, true), { cls: "btn", title: "This can take some minutes and a lot of memory" }));
  }

  async function list() {
    const rows = await engine.recent().catch(() => []);
    recent.hidden = !rows.length && engine.local;
    if (rows.length) fill(recent, h("h2", "Opened before"), h("ul", rows.map(r => h("li", h("button.go", { type: "button", onclick: () => open(r) }, h("b", r.name), h("span", ago(r.when)), h("span", r.source), h("span.num", plural(r.lines, "line"))), button("", async () => { await engine.forget(r); list(); }, { icon: "close", title: `Take ${r.name} off this list (the code stays where it is)`, cls: "quiet" })))));
    else if (!engine.local) fill(recent, h("h2", "Or try one of these"), h("ul", TRY.map(([source, say]) => h("li", h("button.go", { type: "button", onclick: () => open({ source }) }, h("b", source), h("span"), h("span", say))))));
  }

  // ------------------------------------------------------- a folder or a zip on this computer

  const chooser = h("input", { type: "file", webkitdirectory: "", hidden: true, onchange: () => { if (chooser.files.length) open({ list: [...chooser.files] }); chooser.value = ""; } });
  async function pick() {
    if (!engine.folders) { chooser.click(); return; }
    let handle;
    try { handle = await showDirectoryPicker({ id: "codelens", mode: "read" }); } catch (e) { if (e.name !== "AbortError") wrong(e.message); return; }
    open({ handle, name: handle.name });
  }
  async function drop(e) {
    e.preventDefault();
    el.classList.remove("over");
    const item = [...e.dataTransfer.items].find(i => i.kind === "file"), file = item?.getAsFile(), handle = await item?.getAsFileSystemHandle?.();
    if (handle?.kind === "directory") open({ handle, name: handle.name });
    else if (file && /\.zip$/i.test(file.name)) open({ zip: file });
    else if (file) wrong("Drop a folder or a .zip here. For a repository on GitHub, paste its address above.");
  }

  const el = h("main.home", h("div",
    h("h1", "See how a repository ", h("em", "works"), ", then read it."),
    h("p.lead", "CodeLens reads the code the way a compiler does and draws it: the map, the steps of a function, where a variable goes, the screens, the network. Every picture points at the lines it came from. No AI draws anything, and none of the code is ever run."),
    h("form.open-form", { onsubmit: e => { e.preventDefault(); open({ source: input.value }); } }, input, go),
    !engine.local && h("div.mine", button("Choose a folder", pick, { cls: "btn", icon: "folder" }), h("span", "or drop a folder or a zip on this page. Your code stays in this tab: it is read here and sent nowhere."), chooser),
    h("p.langs", "Python, JavaScript, TypeScript, Java, C, Go, Rust and notebooks are read in full. Other files can still be opened."), status, recent));
  if (!engine.local) {
    engine.wake();                                               // the engine takes a few seconds to load: let it, while the address is being typed
    el.addEventListener("dragover", e => { e.preventDefault(); el.classList.add("over"); });
    el.addEventListener("dragleave", e => { if (e.target === el) el.classList.remove("over"); });
    el.addEventListener("drop", drop);
  }
  list();
  if (first) open(first); else setTimeout(() => input.focus(), 0);
  return el;
}
