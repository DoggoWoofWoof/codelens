// Where code comes from when there is no server: GitHub, a folder the reader picked, or a zip.
// Each gives the same thing: { id, name, origin, list: [[path, bytes]], read(path) -> bytes }, plus hashes when files can be told apart by them.
const API = "https://api.github.com/repos/", RAW = "https://raw.githubusercontent.com/", CDN = "https://cdn.jsdelivr.net/gh/", LIST = "https://data.jsdelivr.com/v1/packages/gh/";

export class Wrong extends Error {}

// ------------------------------------------------------------------------------ GitHub

/** "owner/repo", a link to a repository, or a link to a branch or a folder in it. The id can be turned back into the address, so a copied link works for anyone. */
export function parse(text) {
  text = text.trim().replace(/^["']|["']$/g, "");
  const m = text.match(/^(?:https?:\/\/)?(?:www\.)?github\.com\/([\w.-]+)\/([\w.-]+?)(?:\.git)?(?:\/(?:tree\/([^?#]+)|blob\/([^\/?#]+)[^?#]*))?\/?(?:[?#].*)?$/i) || text.match(/^git@github\.com:([\w.-]+)\/([\w.-]+?)(?:\.git)?$/i) || text.match(/^([\w.-]+)\/([\w.-]+?)(?:\.git)?(?:\/tree\/([^?#]+))?\/?$/);
  if (!m) return null;
  const at = (m[3] || m[4] || "").split("/").filter(Boolean).map(decodeURIComponent);
  return { owner: m[1], repo: m[2], at, id: [m[1], m[2], ...at].join("~") };
}

export const address = id => { const [o, r, ...at] = id.split("~"); return r ? `${o}/${r}${at.length ? "/tree/" + at.join("/") : ""}` : null; };

const path = p => p.split("/").map(encodeURIComponent).join("/");

async function ask(url, opt) {
  try { return await fetch(url, opt); } catch (e) { return { ok: false, status: 0 }; }
}

/** Which commit a branch, tag or HEAD stands for. GitHub answers sixty such questions an hour; after that the answer is "unknown". */
async function commit(where, ref) {
  const r = await ask(`${API}${where}/commits/${path(ref)}`, { headers: { Accept: "application/vnd.github.sha" } });
  return r.ok ? { sha: (await r.text()).trim() } : { missing: r.status === 404 || r.status === 422, status: r.status };
}

export async function github(want, old) {
  const where = `${want.owner}/${want.repo}`, shown = where + (want.at.length ? "/" + want.at.join("/") : "");
  let ref = want.at[0] || "HEAD", rest = want.at.slice(1), c = await commit(where, ref);
  while (c.missing && rest.length) { ref += "/" + rest.shift(); c = await commit(where, ref); }          // a branch can have slashes in its name
  if (c.missing) throw new Wrong(`GitHub has no public repository or branch called ${shown}. Is it private? Then clone it or download its zip, and open that with the folder button.`);
  const dir = rest.join("/"), read = reader(where, c.sha || ref, dir), same = { id: want.id, name: shown, origin: `https://github.com/${where}`, kind: "github", dir, read };
  if (old && old.dir === dir && (c.sha ? c.sha === old.sha : c.status !== 404)) return { ...same, sha: old.sha, list: old.list, hash: old.hash, cut: old.cut, read: reader(where, old.sha, dir) };
  let list = null, hash = null, cut = false;
  if (c.sha) {
    const r = await ask(`${API}${where}/git/trees/${c.sha}?recursive=1`);
    if (r.ok) {
      const t = await r.json(), files = t.tree.filter(f => f.type === "blob" && f.mode !== "120000");
      list = files.map(f => [f.path, f.size]); hash = Object.fromEntries(files.map(f => [f.path, f.sha])); cut = t.truncated;
    }
  }
  if (!list) {                                                             // GitHub has heard enough from this address for an hour: jsDelivr keeps copies of public repositories
    const r = await ask(`${LIST}${where}@${encodeURIComponent(c.sha || ref)}?structure=flat`);
    if (!r.ok) throw new Wrong(r.status === 404 ? `There is no public repository called ${shown}.` : r.status ? `GitHub lets one address ask it 60 questions an hour, and those are used up. ${where} is also too big for the place CodeLens asks instead, so please try again later, or open a folder from your computer.` : "There is no answer from GitHub. Are you online?");
    const files = (await r.json()).files.map(f => [f.name.slice(1), f.size, f.hash]);
    list = files.map(f => f.slice(0, 2)); hash = Object.fromEntries(files.map(f => [f[0], f[2]]));
  }
  if (dir) {
    const inside = list.filter(f => f[0].startsWith(dir + "/"));
    if (!inside.length) throw new Wrong(`${where} has no folder called ${dir}.`);
    list = inside.map(f => [f[0].slice(dir.length + 1), f[1]]);
    hash = Object.fromEntries(inside.map(f => [f[0].slice(dir.length + 1), hash[f[0]]]));
  }
  return { ...same, sha: c.sha || ref, list, hash, cut };
}

const reader = (where, sha, dir) => async p => {
  const file = path(dir ? `${dir}/${p}` : p);
  for (const [url, wait] of [[`${RAW}${where}/${sha}/${file}`, 0], [`${CDN}${where}@${sha}/${file}`, 0], [`${RAW}${where}/${sha}/${file}`, 1500]]) {
    if (wait) await new Promise(ok => setTimeout(ok, wait));
    const r = await ask(url);
    if (r.ok) return new Uint8Array(await r.arrayBuffer());
    if (r.status === 404) return null;
  }
  throw new Wrong(`The download stopped at ${p}. Please try again.`);
};

// ----------------------------------------------------------------- a folder or a zip on this computer

// What CodeLens reads of a .git folder (codelens/passes/gitread.py). Not its config, where a remote's address can hold a password.
const GIT_TOP = new Set(["HEAD", "packed-refs", "shallow", "index"]), GIT_DIRS = new Set(["objects", "refs"]);
const gitKeeps = parts => parts.length === 1 ? GIT_TOP.has(parts[0]) : GIT_DIRS.has(parts[0]) && !(parts[0] === "objects" && parts[1] === "info");

/** The files of a .git folder that CodeLens reads, found but not yet read. */
export async function gitFiles(dir) {
  const at = new Map();
  async function walk(d, under) {
    for await (const [name, h] of d.entries()) {
      const parts = (under + name).split("/");
      if (h.kind === "directory") { if (parts.length === 1 ? GIT_DIRS.has(name) : parts.join("/") !== "objects/info") await walk(h, `${under}${name}/`); }
      else if (gitKeeps(parts)) at.set(under + name, await h.getFile());
      if (at.size > 200_000) throw new Wrong("That .git folder is too big to read here.");
    }
  }
  await walk(dir, "");
  return at;
}

/** A folder picked with the browser's own window. `skip` names folders nobody wants to read, like node_modules. */
export async function folder(handle, skip, say) {
  const at = new Map();
  let gitDir = null;
  async function walk(dir, under) {
    for await (const [name, h] of dir.entries()) {
      if (h.kind === "directory") { if (!under && name === ".git") gitDir = h; else if (!skip.has(name) && !name.startsWith(".git")) await walk(h, `${under}${name}/`); }
      else { at.set(under + name, h); if (at.size % 500 === 0) say(at.size); }
      if (at.size > 300_000) return;
    }
  }
  await walk(handle, "");
  return { name: handle.name, origin: `the folder ${handle.name} on this computer`, kind: "folder", handle, gitDir, names: [...at.keys()], has: p => at.has(p), file: async p => at.get(p).getFile() };
}

/** [path, File] pairs from a plain file window, for browsers without the one above. */
export function picked(files, skip) {
  const at = new Map(), git = new Map(), name = files[0]?.[0].split("/")[0] || "folder";
  for (const [path, f] of files) {
    const p = path.split("/").slice(1);
    if (p[0] === ".git" && p.length > 1) { if (gitKeeps(p.slice(1))) git.set(p.slice(1).join("/"), f); }
    else if (p.length && !p.slice(0, -1).some(d => skip.has(d) || d.startsWith(".git"))) at.set(p.join("/"), f);
  }
  return { name, origin: `the folder ${name} on this computer`, kind: "files", git: git.size ? git : null, names: [...at.keys()], has: p => at.has(p), file: async p => at.get(p) };
}

/** A zip, such as the one GitHub's "Download ZIP" gives. Only the list at its end is read; files are unpacked when they are needed. */
export async function zip(file) {
  const bytes = async (a, b) => new DataView(await file.slice(a, b).arrayBuffer());
  const from = Math.max(0, file.size - 65_600), tail = await bytes(from, file.size);
  let e = tail.byteLength - 22;
  while (e >= 0 && tail.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw new Wrong(`${file.name} is not a zip CodeLens can read.`);
  const size = tail.getUint32(e + 12, true), start = tail.getUint32(e + 16, true);
  if (start === 0xffffffff) throw new Wrong(`${file.name} is too big for CodeLens to unpack here. Unpack it and choose the folder.`);
  const dir = await bytes(start, start + size), at = new Map(), text = new TextDecoder();
  for (let i = 0; i + 46 <= dir.byteLength && dir.getUint32(i, true) === 0x02014b50;) {
    const n = dir.getUint16(i + 28, true), name = text.decode(new Uint8Array(dir.buffer, i + 46, n));
    const parts = name.split("/");
    if (!name.endsWith("/") && !parts.includes("..") && parts[0]) at.set(name, { how: dir.getUint16(i + 10, true), packed: dir.getUint32(i + 20, true), size: dir.getUint32(i + 24, true), head: dir.getUint32(i + 42, true) });
    i += 46 + n + dir.getUint16(i + 30, true) + dir.getUint16(i + 32, true);
  }
  const tops = new Set([...at.keys()].map(k => k.split("/")[0])), top = tops.size === 1 && [...at.keys()].every(k => k.includes("/")) ? [...tops][0] + "/" : "";
  const name = file.name.replace(/\.zip$/i, "");
  return {
    name, origin: `${file.name} on this computer`, kind: "zip", names: [...at.keys()].map(k => k.slice(top.length)), size: p => at.get(top + p).size,
    async read(p) {
      const f = at.get(top + p);
      if (!f) return null;
      const h = await bytes(f.head, f.head + 30), a = f.head + 30 + h.getUint16(26, true) + h.getUint16(28, true), part = file.slice(a, a + f.packed);
      if (f.how !== 0 && f.how !== 8) throw new Wrong(`${p} is packed in a way this browser cannot undo.`);
      return new Uint8Array(await (f.how === 8 ? new Response(part.stream().pipeThrough(new DecompressionStream("deflate-raw"))) : part).arrayBuffer());
    },
  };
}
