// The page's side of the engine that runs in this tab. The engine itself is worker.js.
import { ApiError } from "./error.js";
import * as store from "./store.js";
import { parse, address } from "./sources.js";

let worker = null, broken = "", n = 0;
const waiting = new Map(), opened = new Set();

function wake() {
  if (worker) return;
  // Started from a tiny script of the page itself, the worker falls under the page's own rules about which addresses it may talk to
  // (see index.html), so a private folder has nowhere to go.
  const boot = URL.createObjectURL(new Blob([`import ${JSON.stringify(new URL("worker.js", import.meta.url).href)};`], { type: "text/javascript" }));
  worker = new Worker(boot, { type: "module", name: "CodeLens" });
  const fail = text => { broken = text; for (const w of waiting.values()) w.no(new ApiError(-1, text)); waiting.clear(); };
  worker.onerror = e => { console.error(e); fail("CodeLens could not start in this browser. It needs a recent version of Chrome, Edge, Firefox or Safari, and it loads its engine from cdn.jsdelivr.net, which something may be blocking."); };
  worker.onmessage = ({ data }) => {
    if (data.broken) { fail(`CodeLens could not start: ${data.broken}. Reload the page to try again.`); return; }
    const w = waiting.get(data.id);
    if (!w) return;
    if (data.say) { w.say?.(data.say); return; }
    waiting.delete(data.id);
    data.wrong ? w.no(new Error(data.wrong)) : w.ok(data.ok);
  };
}

function tell(job, args, say) {
  wake();
  if (broken) return Promise.reject(new ApiError(-1, broken));
  return new Promise((ok, no) => { waiting.set(++n, { ok, no, say }); worker.postMessage({ id: n, job, args }); });
}

const seen = new Map();                                        // pictures already turned into an address, the last forty

export const browser = {
  local: false,
  folders: "showDirectoryPicker" in self,
  wake,

  async ask(path, params, body) {
    const [, id, what] = path.match(/^p\/([^/]+)\/(.+)$/), q = {};
    if (!opened.has(id)) throw new ApiError(404, "That repository is not open any more. Open it again from the first page.");
    for (const k in params || {}) if (params[k] != null && params[k] !== "") q[k] = String(params[k]);
    const { status, text } = await tell("ask", { id, what, q, body }), x = JSON.parse(text);
    if (status !== 200) throw new ApiError(status, x.detail);
    return x;
  },

  recent: async () => (await store.repos()).map(r => ({ ...r, source: r.kind === "github" ? address(r.id) : r.origin })),
  forget: row => store.forget(row.id),

  /** what: { source } a GitHub address, { handle } a picked folder, { list } from a file window, { zip }, or a row of recent(). */
  async open(what, say, all) {
    const job = {};
    if (what.handle) {
      const row = (await store.repos()).find(r => r.id === what.id) || await same(what.handle);
      if (await what.handle.queryPermission({ mode: "read" }) !== "granted" && await what.handle.requestPermission({ mode: "read" }).catch(() => "prompt") !== "granted") throw Object.assign(new Error(`This browser wants a click before CodeLens may read ${what.handle.name} again.`), { click: true });
      job.handle = what.handle;
      job.id = row?.id || name(what.handle.name);
    } else if (what.list || what.zip) {
      Object.assign(job, { files: what.list?.map(f => [f.webkitRelativePath, f]), zip: what.zip });
      const title = what.zip ? what.zip.name.replace(/\.zip$/i, "") : job.files[0][0].split("/")[0], row = (await store.repos()).find(r => r.name === title && r.kind === (what.zip ? "zip" : "files"));
      job.id = row?.id || name(title);
    } else if (what.kind && what.kind !== "github") throw new Error(`Choose ${what.name} once more: this browser does not let a page keep hold of ${what.kind === "zip" ? "a zip" : "a folder"}.`);
    else job.github = what.source;
    seen.forEach(u => URL.revokeObjectURL(u));
    seen.clear();
    const r = await tell("open", { what: job, all }, say);
    if (r.id && !r.big) opened.add(r.id);
    return r;
  },

  async again(id) {
    const row = (await browser.recent()).find(r => r.id === id);
    return row || (address(id) ? { source: address(id) } : null);
  },

  async reload(id, _, say, all) {
    const row = (await browser.recent()).find(r => r.id === id) || await browser.again(id);
    if (!row || (row.kind && row.kind !== "github" && !row.handle)) {
      throw new Error("Choose that folder or zip from the home page again so CodeLens can re-read it.");
    }
    return browser.open(row, say, all);
  },

  async picture(id, path) {
    const key = id + "/" + path;
    if (!seen.has(key)) {
      const b = await tell("picture", { id, path });
      if (!b) return "";
      seen.set(key, URL.createObjectURL(new Blob([b], { type: TYPES[path.split(".").pop().toLowerCase()] || "" })));
      if (seen.size > 40) { const [k, u] = seen.entries().next().value; URL.revokeObjectURL(u); seen.delete(k); }
    }
    return seen.get(key);
  },

  files(text) {
    return Promise.all([...new Set(text.match(MARK))].slice(0, 300).map(async m => {
      const [, id, path] = m.match(/^cl-asset:([^/]+)\/(.*)$/), b = await tell("picture", { id, path: decodeURIComponent(path) }).catch(() => null);
      return [m, b && new Blob([b], { type: TYPES[path.split(".").pop().toLowerCase()] || "" })];
    }));
  },
};

const MARK = /cl-asset:[\w.~%/-]+/g;
const TYPES = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", svg: "image/svg+xml", webp: "image/webp", avif: "image/avif", ico: "image/x-icon", bmp: "image/bmp", woff: "font/woff", woff2: "font/woff2", ttf: "font/ttf", otf: "font/otf", mp4: "video/mp4", webm: "video/webm", mp3: "audio/mpeg", wav: "audio/wav" };

/** A new id for something on this computer. No "~" in it, so it is never mistaken for a GitHub address. */
const name = t => `${t.toLowerCase().replace(/[^\w.-]+/g, "-").replace(/^-+|-+$/g, "") || "folder"}-${crypto.getRandomValues(new Uint32Array(1))[0].toString(16).padStart(8, "0").slice(0, 6)}`;

async function same(handle) {
  for (const r of await store.repos()) if (r.handle && await r.handle.isSameEntry(handle).catch(() => false)) return r;
  return null;
}
