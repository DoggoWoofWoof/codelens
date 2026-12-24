"""Reading a repository's .git folder without running git: for the browser, which cannot run programs, and for a computer
where git is missing or refuses the folder. Only reading: nothing here writes to .git.

It knows loose objects, packs (index versions 1 and 2, both kinds of delta), refs and packed refs, a shallow clone's cut, and
the index git keeps of the working tree. From those come the recent history, as `git log --name-only` gives it, and diffs, as
`git show` and `git diff HEAD` give them. Diffs use Myers' algorithm, the one git uses, so the lines counted as added and
removed match git's in nearly every case. A file that moved is called a rename only when its content did not change.

What it reads goes through a store: `Folder` for a folder on this computer; in the browser, the page's worker hands over the
files of the folder the reader picked (codelens/inbrowser.py). The store never offers .git/config, where a remote's address can
hold a password, and files that look like secrets are left out of every diff.
"""
from __future__ import annotations

import hashlib
import heapq
import os
import re
import zlib
from pathlib import Path
from array import array
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

TYPES = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}
SHA = re.compile(r"[0-9a-f]{40}")
CACHE = 24 << 20                 # bytes of unpacked objects kept: deltas and trees are read again and again
BIG = 16 << 20                   # a file bigger than this is not compared line by line
EDITS = 500                      # Myers' search stops here; a bigger change is matched by difflib instead
CONTEXT = 3
DIR, LINK, SUB = "40000", "120000", "160000"


class Missing(Exception):
    """An object the repository does not have (a shallow or partial clone)."""


class Folder:
    """A .git folder on this computer, and the working tree around it."""

    def __init__(self, root, git=None):
        self.root = str(root)
        self.git = git or os.path.join(self.root, ".git")
        self.common = ""
        try:
            common = Path(self.git, "commondir").read_text("utf-8", "replace").strip()
            if common:
                c = os.path.normpath(os.path.join(self.git, common))
                if os.path.isdir(c):
                    self.common = c
        except OSError:
            pass

    def _path(self, rel):
        p = os.path.join(self.git, rel)
        if self.common and not os.path.exists(p):
            c = os.path.join(self.common, rel)
            if os.path.exists(c):
                return c
        return p

    def read(self, rel):
        try:
            with open(self._path(rel), "rb") as f:
                return f.read()
        except OSError:
            return None

    def read_at(self, rel, start, n):
        try:
            with open(self._path(rel), "rb") as f:
                f.seek(start)
                return f.read(n)
        except OSError:
            return None

    def names(self, rel):
        out = set()
        for base in (self.git, self.common):
            if base:
                try:
                    out.update(os.listdir(os.path.join(base, rel)))
                except OSError:
                    pass
        return sorted(out)

    def stat(self, path):
        """(size, modified in ms) of a working-tree file, or None."""
        try:
            st = os.stat(os.path.join(self.root, path))
        except OSError:
            return None
        return st.st_size, st.st_mtime_ns // 1_000_000

    def work(self, path):
        try:
            with open(os.path.join(self.root, path), "rb") as f:
                return f.read()
        except OSError:
            return None

    def seen(self, path):
        """Whether a missing working-tree file is really gone (and not just in a folder nobody looked in)."""
        return True


def _git_dir(root: Path):
    dot = root / ".git"
    if dot.is_dir():
        return str(dot)
    if dot.is_file():
        try:
            line = dot.read_text("utf-8", "replace").strip()
            if line.startswith("gitdir:"):
                p = Path(line[7:].strip())
                if not p.is_absolute():
                    p = (root / p).resolve()
                if p.is_dir():
                    return str(p)
        except OSError:
            pass
    return None


def repo_of(project):
    """The repository a project's folder holds, or None."""
    store = getattr(project, "git_store", None)
    if store is None:
        git = _git_dir(project.root)
        if git:
            store = Folder(project.root, git)
    if store is None or not store.read("HEAD"):
        return None
    return project.once("gitread", lambda: Repo(store))


def secret(path):
    from ..ingest import SECRET
    return bool(SECRET.search(path))


# ------------------------------------------------------------------------------------------------ objects

class Pack:
    """A pack and its index: which objects it holds, and where."""

    def __init__(self, path, idx):
        self.path = path
        if idx[:4] == b"\xfftOc":                            # version 2
            if int.from_bytes(idx[4:8], "big") != 2:
                raise ValueError("unknown pack index")
            self.fan = [int.from_bytes(idx[8 + 4 * i:12 + 4 * i], "big") for i in range(256)]
            n = self.fan[255]
            self.shas = idx[1032:1032 + 20 * n]
            at = 1032 + 24 * n                               # after the names and their checksums
            self.offs, self.large = idx[at:at + 4 * n], idx[at + 4 * n:]
        else:                                                # version 1: offset and name side by side
            self.fan = [int.from_bytes(idx[4 * i:4 * i + 4], "big") for i in range(256)]
            n = self.fan[255]
            rows = idx[1024:1024 + 24 * n]
            self.shas = b"".join(rows[24 * i + 4:24 * i + 24] for i in range(n))
            self.offs, self.large = b"".join(rows[24 * i:24 * i + 4] for i in range(n)), b""

    def offset(self, i):
        o = int.from_bytes(self.offs[4 * i:4 * i + 4], "big")
        if o & 0x80000000:
            k = o & 0x7FFFFFFF
            o = int.from_bytes(self.large[8 * k:8 * k + 8], "big")
        return o

    def find(self, raw):
        lo, hi = (self.fan[raw[0] - 1] if raw[0] else 0), self.fan[raw[0]]
        while lo < hi:
            mid = (lo + hi) // 2
            s = self.shas[20 * mid:20 * mid + 20]
            if s < raw:
                lo = mid + 1
            elif s > raw:
                hi = mid
            else:
                return self.offset(mid)
        return None

    def starting(self, prefix):
        b = int(prefix[:2], 16)
        lo, hi = (self.fan[b - 1] if b else 0), self.fan[b]
        return [h for h in (self.shas[20 * i:20 * i + 20].hex() for i in range(lo, hi)) if h.startswith(prefix)]


def apply_delta(base, delta):
    def size(i):
        n = shift = 0
        while True:
            c = delta[i]
            i += 1
            n |= (c & 0x7F) << shift
            shift += 7
            if not c & 0x80:
                return n, i
    _, i = size(0)
    _, i = size(i)
    out, end = bytearray(), len(delta)
    while i < end:
        c = delta[i]
        i += 1
        if c & 0x80:                                         # copy from the base
            off = n = 0
            for k in range(4):
                if c & (1 << k):
                    off |= delta[i] << (8 * k)
                    i += 1
            for k in range(3):
                if c & (16 << k):
                    n |= delta[i] << (8 * k)
                    i += 1
            out += base[off:off + (n or 0x10000)]
        elif c:                                              # new bytes
            out += delta[i:i + c]
            i += c
        else:
            raise ValueError("bad delta")
    return bytes(out)


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Repo:
    def __init__(self, store):
        self.s = store
        self._packs = None
        self._cache, self._held = {}, 0
        self._commits, self._trees = {}, {}
        self._refs = None
        self.shallow = set((store.read("shallow") or b"").decode("ascii", "replace").split())

    # refs

    def packed(self):
        if self._refs is None:
            self._refs = {}
            for ln in (self.s.read("packed-refs") or b"").decode("utf-8", "replace").splitlines():
                if ln and ln[0] not in "#^":
                    sha, _, name = ln.partition(" ")
                    self._refs[name.strip()] = sha
        return self._refs

    def ref(self, name="HEAD"):
        for _ in range(6):
            if ".." in name or name.startswith(("/", "\\")) or ":" in name:
                return None
            raw = self.s.read(name)
            text = raw.decode("utf-8", "replace").strip() if raw is not None else self.packed().get(name, "")
            if text.startswith("ref:"):
                name = text[4:].strip()
                continue
            return text if SHA.fullmatch(text) else None
        return None

    def resolve(self, rev):
        """HEAD, a full commit id or the start of one."""
        if rev == "HEAD":
            return self.ref()
        if SHA.fullmatch(rev):
            return rev
        if not re.fullmatch(r"[0-9a-f]{4,39}", rev):
            return None
        found = set()
        for p in self.packs():
            found.update(p.starting(rev))
        found.update(rev[:2] + n for n in self.s.names(f"objects/{rev[:2]}") if (rev[:2] + n).startswith(rev))
        found = [f for f in found if self.kind(f) == "commit"]
        return found[0] if len(found) == 1 else None

    # objects

    def packs(self):
        if self._packs is None:
            names = self.s.names("objects/pack")
            self._packs = []
            for n in names:
                if n.endswith(".idx") and n[:-4] + ".pack" in names:
                    idx = self.s.read("objects/pack/" + n)
                    try:
                        self._packs.append(Pack("objects/pack/" + n[:-4] + ".pack", idx))
                    except (ValueError, IndexError, TypeError):
                        pass
        return self._packs

    def obj(self, sha):
        """(type, bytes) of an object."""
        got = self._cache.get(sha)
        if got is not None:
            return got
        raw = bytes.fromhex(sha)
        for p in self.packs():
            off = p.find(raw)
            if off is not None:
                got = self._unpack(p, off)
                break
        else:
            data = self.s.read(f"objects/{sha[:2]}/{sha[2:]}")
            if data is None:
                raise Missing(sha)
            head, _, body = zlib.decompress(data).partition(b"\0")
            got = (head.split(b" ")[0].decode("ascii"), body)
        self._keep(sha, got)
        return got

    def kind(self, sha):
        try:
            return self.obj(sha)[0]
        except Exception:
            return None

    def _keep(self, key, got):
        n = len(got[1])
        if n > CACHE // 4:
            return
        self._cache[key] = got
        self._held += n
        while self._held > CACHE:
            self._held -= len(self._cache.pop(next(iter(self._cache)))[1])

    @staticmethod
    def _head(h):
        """What a packed object's first bytes say: (type, size, base, where its data begins)."""
        c = h[0]
        typ, size, shift, i = (c >> 4) & 7, c & 15, 4, 1
        while c & 0x80:
            c = h[i]
            i += 1
            size |= (c & 0x7F) << shift
            shift += 7
        base = None
        if typ == 6:                                         # a delta on an object earlier in this pack
            c = h[i]
            i += 1
            base = c & 0x7F
            while c & 0x80:
                c = h[i]
                i += 1
                base = ((base + 1) << 7) | (c & 0x7F)
        elif typ == 7:                                       # a delta on an object named by its id
            base = h[i:i + 20]
            i += 20
        return typ, size, base, i

    def _inflate(self, path, at, first):
        """Unpack the data beginning at `at`, of which `first` is already read."""
        d, pos, step = zlib.decompressobj(), at + len(first), 1 << 16
        out = [d.decompress(first)]
        while not d.eof:
            buf = self.s.read_at(path, pos, step)
            if not buf:
                raise ValueError("a pack is cut short")
            pos += len(buf)
            out.append(d.decompress(buf))
            step = 1 << 20
        return b"".join(out)

    def _unpack(self, pack, off):
        chain = []                                           # (offset, delta), from the object down to its base
        while True:
            got = self._cache.get((pack.path, off))
            if got is not None:
                break
            buf = self.s.read_at(pack.path, off, 4096)     # most objects (trees, deltas) are smaller: one read
            typ, size, base, i = self._head(buf)
            data = self._inflate(pack.path, off + i, buf[i:])
            if typ == 6:
                chain.append((off, data))
                off -= base
            elif typ == 7:
                chain.append((off, data))
                got = self.obj(base.hex())
                break
            elif typ in TYPES:
                got = (TYPES[typ], data)
                self._keep((pack.path, off), got)
                break
            else:
                raise ValueError("unknown object in a pack")
        for at, delta in reversed(chain):
            got = (got[0], apply_delta(got[1], delta))
            self._keep((pack.path, at), got)
        return got

    # commits and trees

    def commit(self, sha):
        c = self._commits.get(sha)
        if c is not None:
            return c
        typ, data = self.obj(sha)
        while typ == "tag":                                  # a tag points at the commit
            m = re.match(rb"object ([0-9a-f]{40})", data)
            if not m:
                raise Missing(sha)
            typ, data = self.obj(m.group(1).decode())
        head, _, msg = data.partition(b"\n\n")
        c = {"sha": sha, "tree": "", "parents": [], "author": "", "when": 0, "tz": 0, "zone": "+0000", "time": 0,
             "message": msg.decode("utf-8", "replace")}
        for ln in head.split(b"\n"):
            if ln.startswith(b" "):                          # the rest of a signature
                continue
            k, _, v = ln.partition(b" ")
            v = v.decode("utf-8", "replace")
            if k == b"tree":
                c["tree"] = v
            elif k == b"parent":
                c["parents"].append(v)
            elif k in (b"author", b"committer"):
                m = re.match(r"(.*) (\d+) ([+-])(\d\d)(\d\d)$", v)
                if not m:
                    continue
                if k == b"author":
                    tz = (int(m.group(4)) * 60 + int(m.group(5))) * (-1 if m.group(3) == "-" else 1)
                    c.update(author=m.group(1), when=int(m.group(2)), tz=tz, zone=m.group(3) + m.group(4) + m.group(5))
                else:
                    c["time"] = int(m.group(2))
        if sha in self.shallow:                              # a shallow clone stops here
            c["parents"] = []
        self._commits[sha] = c
        return c

    def tree(self, sha):
        """{name: (mode, id)}"""
        if not sha:
            return {}
        t = self._trees.get(sha)
        if t is not None:
            return t
        _, data = self.obj(sha)
        t = {}
        i, n = 0, len(data)
        while i < n:
            sp = data.find(b" ", i)
            nul = data.find(b"\0", sp + 1) if sp >= 0 else -1
            if sp < 0 or nul < 0 or nul + 21 > n:
                break
            mode = data[i:sp].decode("ascii", "replace")
            name = data[sp + 1:nul].decode("utf-8", "replace")
            t[name] = (mode, data[nul + 1:nul + 21].hex())
            i = nul + 21
        if len(self._trees) > 4000:
            self._trees.clear()
        self._trees[sha] = t
        return t

    def files(self, sha, under=""):
        """{path: (mode, id)} for every file under a tree."""
        out = {}
        for name, (mode, id_) in self.tree(sha).items():
            if mode == DIR:
                out.update(self.files(id_, f"{under}{name}/"))
            else:
                out[under + name] = (mode, id_)
        return out

    def changes(self, a, b, under=""):
        """(path, old, new) for every file that differs between two trees, in git's order; old and new are (mode, id) or None."""
        ta, tb = self.tree(a), self.tree(b)
        out = []

        def key(n):
            e = tb.get(n) or ta.get(n)
            return n + "/" if e[0] == DIR else n
        for name in sorted(set(ta) | set(tb), key=key):
            x, y = ta.get(name), tb.get(name)
            if x == y:
                continue
            p = under + name
            xd, yd = x is not None and x[0] == DIR, y is not None and y[0] == DIR
            if xd and yd:
                out += self.changes(x[1], y[1], p + "/")
                continue
            if xd:
                out += self.changes(x[1], None, p + "/")
            elif x is not None and not yd:
                out.append((p, x, y))
                continue
            elif x is not None:
                out.append((p, x, None))
            if yd:
                out += self.changes(None, y[1], p + "/")
            elif y is not None:
                out.append((p, None, y))
        return out

    def _parent(self, c):
        """The first parent's commit, if the repository has it."""
        for p in c["parents"][:1]:
            try:
                return self.commit(p)
            except Missing:
                return None
        return None

    # what git log and git show say

    def log(self, n=300):
        """The last n commits from HEAD, newest first, each with the files it changed (none for a merge, as git log says)."""
        head = self.ref()
        if not head:
            return []
        first = self.commit(head)
        queue, seen, out, k = [(-first["time"], 0, head)], {head}, [], 0
        while queue and len(out) < n:
            _, _, sha = heapq.heappop(queue)
            c = self.commit(sha)
            files = []
            if len(c["parents"]) <= 1:
                base = self._parent(c)
                ch = self.changes(base["tree"] if base else None, c["tree"])
                added = {new[1] for _, old, new in ch if old is None and new is not None}
                files = [p for p, old, new in ch if not (new is None and old is not None and old[1] in added)]   # a move, once
            out.append({"sha": sha, "date": day(c["when"], c["tz"]), "subject": subject(c["message"]), "files": files})
            for p in c["parents"]:
                if p in seen:
                    continue
                seen.add(p)
                try:
                    pc = self.commit(p)
                except Missing:
                    continue
                k += 1
                heapq.heappush(queue, (-pc["time"], k, p))
        return out

    def show(self, rev):
        """`git show` of one commit: what it says about itself, then its diff from its first parent."""
        sha = self.resolve(rev)
        if not sha:
            return ""
        c = self.commit(sha)
        out = [f"commit {sha}"]
        if len(c["parents"]) > 1:
            out.append("Merge: " + " ".join(p[:7] for p in c["parents"]))
        out += [f"Author: {c['author']}", f"Date:   {medium(c['when'], c['tz'], c['zone'])}", ""]
        out += [("    " + ln).rstrip() for ln in c["message"].strip("\n").split("\n")]
        out.append("")
        base = self._parent(c)
        return "\n".join(out) + "\n" + self.patch(self.changes(base["tree"] if base else None, c["tree"]))

    def index(self):
        """{path: (mode, id, size, seconds, nanoseconds)} from .git/index, or None where it cannot be read."""
        data = self.s.read("index")
        if not data or data[:4] != b"DIRC":
            return None
        ver, n = int.from_bytes(data[4:8], "big"), int.from_bytes(data[8:12], "big")
        if ver not in (2, 3, 4):
            return None
        out, i, prev = {}, 12, b""
        try:
            for _ in range(n):
                sec, ns = int.from_bytes(data[i + 8:i + 12], "big"), int.from_bytes(data[i + 12:i + 16], "big")
                mode, size = int.from_bytes(data[i + 24:i + 28], "big"), int.from_bytes(data[i + 36:i + 40], "big")
                sha, flags = data[i + 40:i + 60].hex(), int.from_bytes(data[i + 60:i + 62], "big")
                j, more = i + 62, 0
                if ver >= 3 and flags & 0x4000:
                    more = int.from_bytes(data[j:j + 2], "big")
                    j += 2
                if ver == 4:                                 # the name shares a start with the one before
                    c = data[j]
                    j += 1
                    strip = c & 0x7F
                    while c & 0x80:
                        c = data[j]
                        j += 1
                        strip = ((strip + 1) << 7) | (c & 0x7F)
                    end = data.index(b"\0", j)
                    name = prev[:len(prev) - strip] + data[j:end]
                    i = end + 1
                else:
                    end = data.index(b"\0", j)
                    name = data[j:end]
                    i += (j - i + len(name) + 8) // 8 * 8
                prev = name
                stage, m = (flags >> 12) & 3, format(mode, "o")
                if more & 0x4000 or m == DIR:                # not checked out (sparse), or a folder of a sparse index
                    continue
                path = name.decode("utf-8", "replace")
                out[path] = (m, sha if stage == 0 else "", size, sec, ns) if stage == 0 or path not in out else out[path]
            while i + 8 <= len(data) - 20:                   # a split index keeps its entries elsewhere
                if data[i:i + 4] == b"link":
                    return None
                i += 8 + int.from_bytes(data[i + 4:i + 8], "big")
        except (IndexError, ValueError):
            return None
        return out

    def tracked(self):
        """The paths `git diff HEAD` looks at: in HEAD, or in the index."""
        head = self.ref()
        old = self.files(self.commit(head)["tree"]) if head else {}
        idx = self.index()
        paths = set(old) | set(idx or {})
        return sorted(p for p in paths if (idx or {}).get(p, old.get(p))[0] not in (LINK, SUB) and not secret(p))

    def work_diff(self):
        """`git diff HEAD`: what the working tree changes in what HEAD holds."""
        head = self.ref()
        old = self.files(self.commit(head)["tree"]) if head else {}
        idx = self.index()
        changes, newer = [], {}
        for p in sorted(set(old) | set(idx or {})):
            o, e = old.get(p), (idx or {}).get(p)
            mode = (e or o)[0]
            if mode in (LINK, SUB) or secret(p):
                continue
            if idx is not None and e is None:                # taken out of the index: gone, to git
                changes.append((p, o, None))
                continue
            st = self.s.stat(p)
            if st is None:
                if self.s.seen(p) and o is not None:
                    changes.append((p, o, None))
                continue
            if e is not None and e[1] and same_stat(e, st) and o is not None and e[1] == o[1]:
                continue                                     # untouched since git last looked
            if st[0] > 4 * BIG:
                continue
            data = self.s.work(p)
            if data is None:
                continue
            sha = blob_sha(data)
            if o is not None and sha == o[1]:
                continue
            if b"\r\n" in data:                              # checked out with Windows line ends: git compares without them
                flat = data.replace(b"\r\n", b"\n")
                if o is not None and blob_sha(flat) == o[1]:
                    continue
                try:
                    kept = o is not None and b"\r\n" in self.obj(o[1])[1]
                except Missing:
                    kept = False
                if not kept:
                    data, sha = flat, blob_sha(flat)
            newer[sha] = data
            changes.append((p, o, (o[0] if o is not None else mode, sha)))
        return self.patch(changes, newer)

    # diffs

    def _bytes(self, side, newer):
        if side is None:
            return b""
        if side[0] == SUB:
            return f"Subproject commit {side[1]}\n".encode()
        if side[1] in newer:
            return newer[side[1]]
        return self.obj(side[1])[1]

    def patch(self, changes, newer=None):
        newer = newer or {}
        changes = [c for c in changes if not secret(c[0])]
        gone = {}
        for p, o, n in changes:
            if n is None and o is not None and o[0] != SUB:
                gone.setdefault(o[1], p)
        moved = {}                                           # new path -> old path, where the content is the same
        for p, o, n in changes:
            if o is None and n is not None and gone.get(n[1]):
                moved[p] = gone.pop(n[1])
        out, left = [], set(moved.values())
        for p, o, n in changes:
            if n is None and p in left:
                continue                                     # this file moved: written once, at its new place
            if p in moved:
                old = moved[p]
                out += [f"diff --git a/{old} b/{p}", "similarity index 100%", f"rename from {old}", f"rename to {p}"]
                continue
            try:
                a, b = self._bytes(o, newer), self._bytes(n, newer)
            except Missing:
                a = b = None
            out += file_patch(p, o, n, a, b)
        return "".join(ln + "\n" for ln in out)


def file_patch(path, old, new, a, b):
    """One file's part of a diff, as git writes it. old and new are (mode, id) or None; a and b their bytes (None: unknown)."""
    out = [f"diff --git a/{path} b/{path}"]
    z = "0" * 7
    if old is None:
        out += [f"new file mode {new[0]}", f"index {z}..{new[1][:7]}"]
    elif new is None:
        out += [f"deleted file mode {old[0]}", f"index {old[1][:7]}..{z}"]
    else:
        if old[0] != new[0]:
            out += [f"old mode {old[0]}", f"new mode {new[0]}"]
        if old[1] == new[1]:
            return out
        out.append(f"index {old[1][:7]}..{new[1][:7]}" + (f" {new[0]}" if old[0] == new[0] else ""))
    if a is None or b is None:
        return out
    left, right = ("/dev/null" if old is None else f"a/{path}"), ("/dev/null" if new is None else f"b/{path}")
    if b"\0" in a[:8000] or b"\0" in b[:8000] or len(a) > BIG or len(b) > BIG:
        return out + [f"Binary files {left} and {right} differ"]
    x, y = lines(a), lines(b)
    body = hunks(x, y)
    return out + [f"--- {left}", f"+++ {right}"] + body if body else out


def lines(data):
    parts = data.split(b"\n")
    out = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        out.append(parts[-1])
    return out


def hunks(a, b):
    out = []

    def put(sign, ln):
        out.append(sign + ln.decode("utf-8", "replace").rstrip("\n").rstrip("\r"))
        if not ln.endswith(b"\n"):
            out.append("\\ No newline at end of file")
    for group in _Blocks(blocks(a, b)).get_grouped_opcodes(CONTEXT):
        i1, i2, j1, j2 = group[0][1], group[-1][2], group[0][3], group[-1][4]
        out.append(f"@@ -{span(i1, i2 - i1)} +{span(j1, j2 - j1)} @@")
        for tag, a1, a2, b1, b2 in group:
            if tag == "equal":
                for ln in a[a1:a2]:
                    put(" ", ln)
                continue
            for ln in a[a1:a2]:
                put("-", ln)
            for ln in b[b1:b2]:
                put("+", ln)
    return out


def span(start, n):
    if n == 1:
        return str(start + 1)
    return f"{start + 1 if n else start},{n}"


class _Blocks(SequenceMatcher):
    """difflib's hunk grouping, over matching blocks found here."""

    def __init__(self, found):
        super().__init__(None, "", "")
        self.matching_blocks = found


def blocks(a, b):
    """The lines a and b share, as difflib's (i, j, n) blocks ending with (len(a), len(b), 0)."""
    n, m = len(a), len(b)
    pre = 0
    while pre < n and pre < m and a[pre] == b[pre]:
        pre += 1
    post = 0
    while post < n - pre and post < m - pre and a[n - 1 - post] == b[m - 1 - post]:
        post += 1
    mid_a, mid_b = a[pre:n - post], b[pre:m - post]
    found = myers(mid_a, mid_b)
    if found is None:                                        # a change too big for the search: difflib's guess
        found = SequenceMatcher(None, mid_a, mid_b, autojunk=len(mid_a) + len(mid_b) > 20000).get_matching_blocks()[:-1]
    out = [(0, 0, pre)] + [(i + pre, j + pre, k) for i, j, k in found] + [(n - post, m - post, post)]
    merged = []
    for i, j, k in out:
        if not k:
            continue
        if merged and merged[-1][0] + merged[-1][2] == i and merged[-1][1] + merged[-1][2] == j:
            merged[-1] = (merged[-1][0], merged[-1][1], merged[-1][2] + k)
        else:
            merged.append((i, j, k))
    return merged + [(n, m, 0)]


def myers(a, b, limit=EDITS):
    """The lines a and b share on a shortest edit script, as (i, j, n) blocks; None past `limit` edits."""
    n, m = len(a), len(b)
    if not n or not m:
        return []
    off = limit + 1
    v = array("i", [0]) * (2 * limit + 3)
    trace = []
    for d in range(limit + 1):
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v[off + k - 1] < v[off + k + 1]):
                x = v[off + k + 1]
            else:
                x = v[off + k - 1] + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[off + k] = x
            if x >= n and y >= m:
                trace.append(v[off - d:off + d + 1])
                return _path(trace, n, m)
        trace.append(v[off - d:off + d + 1])
    return None


def _path(trace, x, y):
    out = []
    for d in range(len(trace) - 1, 0, -1):
        vp, k = trace[d - 1], x - y                          # vp holds k from -(d-1) to d-1
        if k == -d or (k != d and vp[k - 1 + d - 1] < vp[k + 1 + d - 1]):
            pk = k + 1
        else:
            pk = k - 1
        px = vp[pk + d - 1]
        py = px - pk
        sx, sy = (px, py + 1) if pk == k + 1 else (px + 1, py)
        if x > sx:
            out.append((sx, sy, x - sx))
        x, y = px, py
    if x > 0:
        out.append((0, 0, x))
    return out[::-1]


def same_stat(e, st):
    size, ms = st
    if (size & 0xFFFFFFFF) != e[2]:
        return False
    return ms == e[3] * 1000 + e[4] // 1_000_000 or (e[4] == 0 and ms // 1000 == e[3])


def day(ts, tz):
    return datetime.fromtimestamp(ts, timezone(timedelta(minutes=tz))).strftime("%Y-%m-%d")


def medium(ts, tz, zone):
    d = datetime.fromtimestamp(ts, timezone(timedelta(minutes=tz)))
    return f"{d:%a %b} {d.day} {d:%H:%M:%S %Y} {zone}"


def subject(msg):
    out = []
    for ln in msg.split("\n"):
        if not ln.strip():
            if out:
                break
            continue
        out.append(ln.strip())
    return " ".join(out)
