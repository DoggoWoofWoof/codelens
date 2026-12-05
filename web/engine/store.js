// What this browser keeps between visits, in its own database: the list of repositories opened before, the files of the last few, and what
// was found in them. Nothing here leaves the computer. A browser that refuses (a private window, a full disk) only costs the memory.
let opening = null;
const open = () => opening ||= new Promise((ok, no) => {
  const r = indexedDB.open("codelens", 1);
  r.onupgradeneeded = () => { for (const s of ["repos", "files", "facts"]) r.result.createObjectStore(s); };
  r.onsuccess = () => ok(r.result);
  r.onerror = () => no(r.error);
});

async function run(store, mode, what) {
  try {
    const db = await open();
    return await new Promise((ok, no) => {
      const t = db.transaction(store, mode), r = what(t.objectStore(store));
      t.oncomplete = () => ok(r.result);
      t.onerror = t.onabort = () => no(t.error);
    });
  } catch (e) { console.warn("CodeLens could not use this browser's storage:", e); return undefined; }
}

export const get = (store, key) => run(store, "readonly", s => s.get(key));
export const put = (store, key, value) => run(store, "readwrite", s => s.put(value, key));
export const drop = (store, key) => run(store, "readwrite", s => s.delete(key));
export const keys = store => run(store, "readonly", s => s.getAllKeys());

const ROWS = 12, KEPT = 6;                                     // repositories listed, and how many of them keep their files

export const repos = async () => (await run("repos", "readonly", s => s.getAll()) || []).sort((a, b) => b.when - a.when);

export async function forget(id) { for (const s of ["repos", "files", "facts"]) await drop(s, id); }

export async function remember(row) {
  await put("repos", row.id, row);
  const rows = await repos();
  for (const r of rows.slice(ROWS)) await forget(r.id);
  for (const r of rows.slice(KEPT, ROWS)) { await drop("files", r.id); await drop("facts", r.id); }
}
