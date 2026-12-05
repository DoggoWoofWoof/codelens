"""The author's own words in the code: its comments, kept with the lines they talk about.

A comment is often the only place a program says *why*: why 0.25 seconds, why this order, what would go wrong
otherwise. The steps of a function show what it does; its comments, set next to those steps, show why. Every
comment inside a function ends up somewhere on the page: next to its step, or in a list of the rest.
"""
from __future__ import annotations

import bisect
import re

HASH = {"python", "ruby", "shell", "r", "perl", "yaml", "toml"}
# tool switches, licence lines and rulers: not something the author is telling a reader
SKIP = re.compile(r"^(!|-\*-|type:|noqa|pragma|pylint|fmt:|isort|eslint|prettier|@ts-|tslint|jshint|istanbul|c8 |go:|nolint|#?region\b|#?endregion\b|SPDX|Copyright|\(c\)|<reference"
                  r"|[=*#~_-]{3,}$|@(param|return|throws|author|since|see)\b)", re.I)
CODE = re.compile(r"^(\w[\w.\[\]'\"]*\s*(=|\+=|-=|\()|return\b|import\b|from \w+ import|(if|for|while)\b.*[:{]$|def |class |print\(|console\.|let |const |var |[{}]|#include)")

KINDS = (
    ("warning", re.compile(r"\b(NOTE|N\.B\.|XXX|HACK|FIXME|WARNING|CAREFUL|IMPORTANT|BEWARE)\b|!\s*$")),
    ("todo", re.compile(r"\bTODO\b")),
    ("shape", re.compile(r"\(\s*[A-Za-z]{1,3}\s*(,\s*[A-Za-z]{1,3}\s*)+\)")),                 # (B, T, C): the shape of a tensor
    ("why", re.compile(r"\b(because|since|so that|so it|so we|so the|otherwise|or else|to avoid|to keep|to make sure|in order to|without (this|it)|else (it|we)|instead of|"
                       r"rather than|needs? to|has to|must|takes? .{0,30}\b(seconds?|minutes?|ms|long|while|time)|can take|is enough|faster|slower|cheaper|safer|in case)\b", re.I)),
)
SAY = {"warning": "Watch out", "todo": "Still to do", "shape": "Shape", "why": "Why", "note": "Note"}


def comments(text: str, lang: str) -> list:
    """[(start offset, end offset, text)] for every comment in a file. Strings are stepped over, so a # or // inside one is not a comment."""
    out, i, n = [], 0, len(text)
    hashy = lang in HASH
    while i < n:
        c = text[i]
        if hashy and c == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append((i, j, text[i + 1:j]))
            i = j
            continue
        if not hashy and c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append((i, j, text[i + 2:j].lstrip("/!")))
            i = j
            continue
        if not hashy and c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            body = text[i + 2:j - 2].lstrip("*!")
            out.append((i, j, "\n".join(re.sub(r"^\s*\*?", "", x) for x in body.split("\n"))))
            i = j
            continue
        if c in "\"'`":
            if hashy and text.startswith(c * 3, i):       # """docstring""" or '''text'''
                j = text.find(c * 3, i + 3)
                i = n if j < 0 else j + 3
                continue
            if c == "'" and lang == "rust" and not re.match(r"'(\\.[^']{0,8}|[^'\\])'", text[i:i + 12]):
                i += 1                                    # a lifetime such as 'a, not a character
                continue
            if c == "`" and hashy:
                i += 1
                continue
            j = i + 1
            while j < n and text[j] != c and (text[j] != "\n" or c == "`"):
                j += 2 if text[j] == "\\" and c != "`" or text[j] == "\\" and lang != "go" else 1
            i = j + 1
            continue
        i += 1
    return out


def clean(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^%%\s*(\[(markdown|cell|code)[^\]]*\])?\s*", "", t)                 # notebook cell markers
    return t[:1].upper() + t[1:] if t[:1].islower() and not re.match(r"[a-z_]+[\(.\[]|[a-z]+_[a-z_]+\b", t) else t


def kind_of(t: str) -> str:
    return next((k for k, rx in KINDS if rx.search(t)), "note")


class Notes:
    """Comments of one file, each filed under the line of code it talks about:
    a comment at the end of a line talks about that line; comments on lines of their own talk about the code just below."""

    def __init__(self, text: str, lang: str):
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        lines = text.split("\n")
        self.by_line: dict = {}
        pending, last = [], -5
        for a, b, raw in comments(text, lang):
            t = clean(raw)
            line = bisect.bisect_right(starts, a)                     # 1-based
            own = not lines[line - 1][:a - starts[line - 1]].strip()
            if not t or SKIP.match(t) or len(t) < 3 or CODE.match(t) and not re.search(r"[a-z]{3,} [a-z]{2,} [a-z]{3,}", t):
                continue
            end = bisect.bisect_right(starts, max(a, b - 1))
            if own:
                if pending and line == last + 1:                       # one thought written over several lines
                    pending[-1]["text"] += " " + t
                    pending[-1]["upto"] = end
                else:
                    pending.append({"text": t, "line": line, "upto": end})
                last = end
            else:
                self.by_line.setdefault(line, []).append({"text": t, "line": line, "end": True})
        # comments on lines of their own: file them under the next line that has code
        for p in pending:
            k = p["upto"] + 1
            while k <= len(lines) and (not lines[k - 1].strip() or k in self.owned_by_comment(p, lines)):
                k += 1
            self.by_line.setdefault(k, []).insert(0, {"text": p["text"], "line": p["line"], "end": False, "gap": k - p["upto"] > 1})
        for xs in self.by_line.values():
            for x in xs:
                x["kind"] = kind_of(x["text"])
                x["say"] = SAY[x["kind"]]

    @staticmethod
    def owned_by_comment(p, lines):
        return ()

    def view(self):
        return View(self)


class View:
    """One reader's walk through a file's notes: each note is handed out once."""

    def __init__(self, notes: Notes):
        self.n, self.taken = notes, set()

    def take(self, first: int, last: int, limit=4) -> list:
        out = []
        for line in range(first, last + 1):
            for x in self.n.by_line.get(line, ()):
                if id(x) not in self.taken and len(out) < limit:
                    self.taken.add(id(x))
                    out.append({k: x[k] for k in ("text", "line", "kind", "say")})
        return out

    def left(self, first: int, last: int) -> list:
        """Notes between these lines nobody has taken yet."""
        out = []
        for line in sorted(k for k in self.n.by_line if first <= k <= last + 1):
            for x in self.n.by_line[line]:
                if id(x) not in self.taken and first <= x["line"] <= last:
                    self.taken.add(id(x))
                    out.append({k: x[k] for k in ("text", "line", "kind", "say")})
        return out

    def peek(self, first: int, last: int) -> list:
        return [{k: x[k] for k in ("text", "line", "kind", "say")} for line in range(first, last + 1) for x in self.n.by_line.get(line, ())]


def notes_of(project, detail) -> Notes:
    return project.once("notes:" + detail.path, lambda: Notes(detail.text, detail.file.lang))
