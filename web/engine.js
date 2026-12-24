// Who does the thinking. On your own computer that is the local server; on the website it is a worker inside this very tab. Both answer the
// same questions, so nothing outside this folder needs to know which one it is:
//   ask(path, params, body)   a question about an open repository, as JSON
//   recent() forget(row)      what was opened before
//   open(what, say)           read a repository; say({stage, done, total}) follows along; gives { id } or { big }
//   again(id)                 what to open when an address names a repository that is not open: something for open(), or null
//   picture(id, path)         an address for <img>
//   files(text)               the pictures and fonts a preview mentions, as [[mark, Blob]]
import { ApiError } from "./engine/error.js";

const server = {
  local: true,

  async ask(path, params, body) {
    const q = params ? "?" + new URLSearchParams(Object.entries(params).filter(e => e[1] != null && e[1] !== "")) : "";
    let r;
    try {
      r = await fetch("api/" + path + q, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : undefined);
    } catch (e) {
      throw new ApiError(-1, "CodeLens is not answering. Is it still running in the terminal?");
    }
    if (!r.ok) {
      let t = "";
      try { t = (await r.json()).detail; } catch (e) { /* not JSON: use the general words below */ }
      throw new ApiError(r.status, typeof t === "string" && t ? t : `CodeLens could not do that (error ${r.status}). The terminal it runs in shows the details.`);
    }
    return r.json();
  },

  recent: async () => (await server.ask("home")).recent,
  forget: row => server.ask("forget", null, { source: row.source }),

  async open(what, say) {
    const { job } = await server.ask("open", null, { source: what.source, refresh: !!what.refresh });
    for (let wait = 120; ; wait = Math.min(700, wait * 1.25)) {
      const s = await server.ask(`job/${job}`);
      if (s.error) throw new Error(s.error);
      if (s.ready) return { id: s.id };
      say(s);
      await new Promise(ok => setTimeout(ok, wait));
    }
  },

  async reload(id, source, say) {
    return server.open({ source: source || (await server.again(id))?.source || id, refresh: true }, say);
  },

  async again(id) {
    const name = id.replace(/-[0-9a-f]{6}$/, "");
    return (await server.recent().catch(() => [])).find(r => r.name.toLowerCase().replace(/[^\w.-]+/g, "-") === name) || null;
  },

  picture: async (id, path) => `asset/${id}/${path.split("/").map(encodeURIComponent).join("/")}`,
  files: async () => [],
};

export const engine = document.documentElement.dataset.server ? server : (await import("./engine/browser.js")).browser;
