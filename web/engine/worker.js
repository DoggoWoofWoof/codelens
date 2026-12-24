// The background worker that is CodeLens's engine on the website: Python (Pyodide) running the same code the local server runs.
// It does one thing at a time. Pages talk to it through browser.js.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";
import * as trees from "./trees.js";
import * as store from "./store.js";
import { github, folder, picked, zip, parse, Wrong, gitFiles } from "./sources.js";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/", COMPILED = "~compiled";
const ROOT = new URL("../../", import.meta.url), AT_ONCE = 24;
const open = new Map();                                        // id -> the repository, with what has been fetched so far
let python = null, lens = null, say = () => {};

async function start() {
  const { version, files } = await fetch(new URL("web/engine/files.json", ROOT), { cache: "no-cache" }).then(r => r.json());
  const [py, kept, texts] = await Promise.all([
    loadPyodide({ indexURL: PYODIDE }),
    store.get("facts", COMPILED),
    Promise.all(files.map(f => fetch(new URL(`${f}?v=${version}`, ROOT)).then(r => { if (!r.ok) throw new Error(`${f} did not load`); return r.text(); }))),
  ]);
  files.forEach((f, i) => { write(py, "/app/" + f, texts[i]); py.FS.utime("/app/" + f, 1, 1); });
  const fresh = kept?.version !== version + PYODIDE;           // compiling CodeLens takes Python some seconds, so the result is kept for the next visit
  if (!fresh) for (const [f, b] of kept.files) write(py, f, b);
  py.registerJsModule("_codelens_page", { tree: trees.tree, words: trees.words, say: (stage, done, total) => say({ stage, done, total }), ...gitPages });
  py.runPython("import sys; sys.dont_write_bytecode = False; sys.path.insert(0, '/app'); from codelens import inbrowser; inbrowser.stand_in()");
  python = py;
  lens = py.pyimport("codelens.inbrowser");
  lens.warm();
  if (fresh) store.put("facts", COMPILED, { version: version + PYODIDE, files: JSON.parse(lens.compiled()).map(f => [f, py.FS.readFile(f)]) });
}

// A local folder's .git and working tree, read a slice at a time while Python waits (codelens/inbrowser.py, Bridge).
// A worker may read a file without waiting for it: FileReaderSync.
const reader = new FileReaderSync();
const slice = (f, a, b) => { try { return new Uint8Array(reader.readAsArrayBuffer(b < 0 ? f.slice(a) : f.slice(a, b))); } catch { return null; } };
const gitPages = {
  git_read: (id, rel, a, b) => { const f = open.get(id)?.git?.get(rel); return f ? slice(f, a, b) : null; },
  git_names(id, rel) {
    const out = new Set(), under = rel + "/";
    for (const k of open.get(id)?.git?.keys() || []) if (k.startsWith(under)) out.add(k.slice(under.length).split("/")[0]);
    return JSON.stringify([...out].sort());
  },
  work_stat: (id, p) => { const f = open.get(id)?.work?.get(p); return f ? JSON.stringify([f.size, f.lastModified]) : null; },
  work_read: (id, p) => { const f = open.get(id)?.work?.get(p); return f ? slice(f, 0, -1) : null; },
};

async function resolveFile(r, p) {
  if (r.has(p)) return await r.file(p);
  if (!r.handle) return null;
  const parts = p.split("/");
  let dir = r.handle;
  for (let i = 0; i < parts.length - 1; i++) dir = await dir.getDirectoryHandle(parts[i]);
  return await (await dir.getFileHandle(parts[parts.length - 1])).getFile();
}

/** Before `git diff HEAD`: .git and the tracked files as they are now. */
async function working(r) {
  if (r.gitDir) r.git = await gitFiles(r.gitDir).catch(() => r.git);
  const work = new Map();
  await many(ask("git_tracked", r.id), async p => {
    try { const f = await resolveFile(r, p); if (f) work.set(p, f); } catch {}
  });
  r.work = work;
}

function write(py, file, data) {
  py.FS.mkdirTree(file.slice(0, file.lastIndexOf("/")));
  py.FS.writeFile(file, data);
}

/** A Python answer that is JSON text. */
const ask = (f, ...a) => JSON.parse(lens[f](...a));

// ------------------------------------------------------------------------ opening

async function openRepo({ what, all }) {
  say({ stage: "Starting", done: 0, total: 0 });
  await running;
  const skip = new Set(ask("skipped_folders"));
  let r, old;
  if (what.github) {
    const want = parse(what.github);
    if (!want) throw new Wrong(`“${what.github}” is not a GitHub link or owner/repo.`);
    say({ stage: "Asking GitHub for the list of files", done: 0, total: 0 });
    old = await store.get("files", want.id);
    r = await github(want, old);
  } else {
    say({ stage: "Looking at the files", done: 0, total: 0 });
    r = what.handle ? await folder(what.handle, skip, n => say({ stage: `Looking at the files: ${n.toLocaleString()} so far`, done: 0, total: 0 })) : what.zip ? await zip(what.zip) : picked(what.files, skip);
    r.id = what.id;
    if (r.gitDir) r.git = await gitFiles(r.gitDir).catch(() => null);   // its history, read when it is asked for
    // What its .gitignore files leave out (other people's code cloned beside it, outputs) stays out, as git would show it.
    const rules = r.names.filter(n => n === ".gitignore" || n.endsWith("/.gitignore")), texts = {};
    if (rules.length) {
      await many(rules, async p => { texts[p] = r.file ? await (await r.file(p)).text() : new TextDecoder().decode(await r.read(p) || new Uint8Array()); });
      r.names = ask("unignored", JSON.stringify(r.names), JSON.stringify(texts));
    }
  }
  // Which of them matter, and which of those are needed before the code can be read.
  const pick = ask("choose", JSON.stringify(r.list || r.names), r.names ? "names" : "pairs");
  if (r.file) {                                                // a folder on this computer: sizes are asked only for the files that will be listed
    const sizes = [];
    await many(pick.files, async ([p], i) => { sizes[i] = (await r.file(p)).size; });
    pick.files.forEach((f, i) => { f[1] = sizes[i]; });
    r.read = async p => new Uint8Array(await (await r.file(p)).arrayBuffer());
  } else if (r.size) for (const f of pick.files) f[1] = r.size(f[0]);
  const plan = ask("plan", JSON.stringify(pick.files));
  if (plan.big && !all) return { big: plan.big, name: r.name, id: r.id, github: !!what.github };
  if (!plan.first.length) throw new Wrong(`There is no code in ${r.name} that CodeLens can show.`);

  close(r.id);
  while (open.size >= 2) close(open.keys().next().value);
  const root = `/repos/${r.id}/`, have = new Map();
  if (old) old.paths.forEach((p, i) => { if (old.hash[p] && old.hash[p] === r.hash[p]) have.set(p, old.bytes.subarray(i ? old.ends[i - 1] : 0, old.ends[i])); });
  let done = 0;
  const wait = what.github ? "Downloading from GitHub" : "Reading files", fresh = plan.first.filter(p => !have.has(p));
  const grammar = trees.grammars(plan.grammars);
  await many(fresh, async p => { const b = await r.read(p); if (b) have.set(p, b); if (++done % 5 === 0 || done === fresh.length) say({ stage: wait, done, total: fresh.length }); });
  await grammar;
  for (const p of plan.first) if (have.has(p)) write(python, root + p, have.get(p));
  if (what.github && (fresh.length || !old || old.sha !== r.sha)) await keep(r, plan.first.filter(p => have.has(p)), have);
  have.clear();

  const facts = await store.get("facts", r.id), info = ask("read", r.id, r.name, r.origin, JSON.stringify(pick), facts);
  if (info.facts) { const b = lens.take_facts(); await store.put("facts", r.id, b.toJs()); b.destroy(); }
  open.set(r.id, { ...r, root, list: null, hash: null, there: new Set(plan.first) });
  await store.remember({ id: r.id, name: r.name, kind: r.kind, origin: r.origin, when: Date.now() / 1000, lines: info.lines, files: info.files, handle: what.handle });
  return { id: r.id, cut: r.cut };
}

function close(id) {
  if (open.delete(id) || python.FS.analyzePath("/repos/" + id).exists) lens.close(id);
}

/** Keep a copy of what was downloaded, as one block, so opening it again asks GitHub only for what changed. */
async function keep(r, paths, have) {
  const ends = [];
  let n = 0;
  for (const p of paths) ends.push(n += have.get(p).length);
  if (n > 60e6) return;
  const bytes = new Uint8Array(n);
  paths.forEach((p, i) => bytes.set(have.get(p), ends[i] - have.get(p).length));
  await store.put("files", r.id, { sha: r.sha, dir: r.dir, list: r.list, hash: r.hash, cut: r.cut, paths, ends, bytes });
}

/** Do a job for every item, a few at a time. */
async function many(items, job) {
  let i = 0;
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, items.length) }, async () => { while (i < items.length) { const k = i++; await job(items[k], k); } }));
}

// --------------------------------------------------------------------- an open repository

/** Files that were not worth fetching up front arrive when somebody opens them. */
async function fetchFile(r, p) {
  if (!p || r.there.has(p) || !lens.listed(r.id, p)) return;
  const b = await r.read(p);
  if (b) write(python, r.root + p, b);
  r.there.add(p);
}

const JOBS = {
  open: openRepo,
  async ask({ id, what, q, body }) {
    const r = open.get(id);
    if (!r) return { status: 404, text: JSON.stringify({ detail: "That repository is not open any more. Open it again from the start page." }) };
    if (what === "file") await fetchFile(r, q.path);
    if (what === "change" && body?.git) {
      if (body.git === "work" && r.git) await working(r);
      else if (r.gitDir) r.git = await gitFiles(r.gitDir).catch(() => r.git);
    }
    const a = lens.answer(id, what, JSON.stringify(q || {}), body ? JSON.stringify(body) : undefined), [status, text] = a.toJs();
    a.destroy();
    return { status, text };
  },
  /** The bytes of a picture or font, for a preview. */
  async picture({ id, path }) {
    const r = open.get(id);
    return r && lens.is_picture(id, path) ? r.read(path) : null;
  },
};

let running = start(), line = running.then(() => postMessage({ ready: true }), e => { console.error(e); postMessage({ broken: String(e.message || e) }); });
onmessage = ({ data: { id, job, args } }) => {
  const work = async () => {
    say = m => postMessage({ id, say: m });
    try { postMessage({ id, ok: await JOBS[job](args) }); }
    catch (e) { if (!(e instanceof Wrong)) console.error(e); postMessage({ id, wrong: e instanceof Wrong ? e.message : `CodeLens hit a problem: ${String(e.message || e).trim().split("\n").pop()}` }); }
  };
  if (job === "picture") running.then(work); else line = line.then(work);
};
