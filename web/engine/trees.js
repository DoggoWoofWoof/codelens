// The parsers, for when CodeLens runs inside the browser. The Python side asks for the syntax tree of a text and gets it as one block of
// whole numbers, eleven per node in reading order; codelens/inbrowser.py turns those into the nodes the rest of CodeLens expects.
import { Parser, Language } from "https://cdn.jsdelivr.net/npm/web-tree-sitter@0.27.0/web-tree-sitter.js";

const NPM = "https://cdn.jsdelivr.net/npm/";
const FILES = {
  python: "tree-sitter-python@0.25.0/tree-sitter-python.wasm",
  javascript: "tree-sitter-javascript@0.25.0/tree-sitter-javascript.wasm",
  typescript: "tree-sitter-typescript@0.23.2/tree-sitter-typescript.wasm",
  tsx: "tree-sitter-typescript@0.23.2/tree-sitter-tsx.wasm",
  java: "tree-sitter-java@0.23.5/tree-sitter-java.wasm",
  c: "tree-sitter-c@0.24.1/tree-sitter-c.wasm",
  go: "tree-sitter-go@0.25.0/tree-sitter-go.wasm",
  rust: "tree-sitter-rust@0.24.0/tree-sitter-rust.wasm",
};
export const WIDTH = 11;
const NAMED = 1, MISSING = 2, BROKEN = 4;

let parser = null, ready = null;
const loaded = new Map();

/** Fetch the grammars that are needed and not here yet. */
export async function grammars(names) {
  await (ready ||= Parser.init({ locateFile: f => `${NPM}web-tree-sitter@0.27.0/${f}` }).then(() => { parser = new Parser(); }));
  await Promise.all(names.filter(n => FILES[n] && !loaded.has(n)).map(async n => {
    const language = await Language.load(NPM + FILES[n]), types = [], named = [];
    for (let i = 0; i < language.nodeTypeCount; i++) { types.push(language.nodeTypeForId(i) || ""); named.push(language.nodeTypeIsNamed(i) ? NAMED : 0); }
    types.push("ERROR"); named.push(NAMED);                                // the parser's own number for this one is 65535
    loaded.set(n, { language, types, named, fields: language.fields });
  }));
}

/** The names behind the numbers: node types and fields. */
export const words = name => { const g = loaded.get(name); return [g.types, Array.from(g.fields, f => f || "")]; };

/** Where each position of the text is in its UTF-8 bytes; null when that is the same number. */
function bytesAt(text) {
  let i = 0;
  while (i < text.length && text.charCodeAt(i) < 128) i++;
  if (i === text.length) return null;
  const at = new Uint32Array(text.length + 1);
  let b = 0;
  for (i = 0; i < text.length; i++) {
    at[i] = b;
    const c = text.charCodeAt(i);
    if (c < 0x80) b += 1; else if (c < 0x800) b += 2;
    else if (c >= 0xd800 && c < 0xdc00 && i + 1 < text.length) { at[++i] = b + 2; b += 4; }
    else b += 3;
  }
  at[text.length] = b;
  return at;
}

/** type, start, end, start line, start column, end line, end column, field, flags, next node after this one's inside, parent */
export function tree(name, text) {
  const g = loaded.get(name), at = bytesAt(text), error = g.types.length - 1;
  parser.setLanguage(g.language);
  const t = parser.parse(text), c = t.walk();
  const lines = [0];
  for (let i = text.indexOf("\n"); i >= 0; i = text.indexOf("\n", i + 1)) lines.push(at ? at[i + 1] : i + 1);
  let out = new Int32Array(4096 * WIDTH), n = 0, row = 0;
  const up = [];                                                           // the nodes we are inside of
  const rowOf = b => { let lo = row, hi = lines.length - 1; while (lo < hi) { const m = lo + hi + 1 >> 1; lines[m] <= b ? lo = m : hi = m - 1; } return lo; };
  const visit = () => {
    const k = n++ * WIDTH;
    if (k + WIDTH > out.length) { const more = new Int32Array(out.length * 2); more.set(out); out = more; }
    let type = c.nodeTypeId, a = c.startIndex, b = c.endIndex;
    if (type >= error) type = error;
    if (at) { a = at[a]; b = at[b]; }
    while (row + 1 < lines.length && lines[row + 1] <= a) row++;
    const last = rowOf(b);
    let flags = g.named[type];
    if (type === error) flags |= BROKEN;
    else if (a === b && c.nodeIsMissing) flags |= MISSING | BROKEN;
    if (flags & BROKEN) for (let i = up.length - 1; i >= 0 && !(out[up[i] * WIDTH + 8] & BROKEN); i--) out[up[i] * WIDTH + 8] |= BROKEN;
    out[k] = type; out[k + 1] = a; out[k + 2] = b; out[k + 3] = row; out[k + 4] = a - lines[row]; out[k + 5] = last; out[k + 6] = b - lines[last];
    out[k + 7] = c.currentFieldId; out[k + 8] = flags; out[k + 10] = up.length ? up[up.length - 1] : -1;
    return n - 1;
  };
  let here = visit();
  for (;;) {
    if (c.gotoFirstChild()) { up.push(here); here = visit(); continue; }
    for (;;) {
      out[here * WIDTH + 9] = n;
      if (c.gotoNextSibling()) { here = visit(); break; }
      if (!up.length) { c.delete(); t.delete(); return out.subarray(0, n * WIDTH); }
      c.gotoParent();
      here = up.pop();
    }
  }
}
