"""python -m codelens site: refresh the list of Python files the website loads into the browser tab.

There is no build step besides this. GitHub Pages serves the repository as it is, so run it after adding, renaming or changing a Python file.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
LEFT_OUT = {"codelens/server.py", "codelens/__main__.py", "codelens/site.py"}


def write() -> str:
    files = sorted(f.relative_to(HERE).as_posix() for f in (HERE / "codelens").rglob("*.py"))
    files = [f for f in files if f not in LEFT_OUT]
    h = hashlib.blake2b(digest_size=6)
    for f in files:
        h.update(f.encode() + b"\0" + (HERE / f).read_bytes().replace(b"\r\n", b"\n"))
    out = json.dumps({"version": h.hexdigest(), "files": files}, indent=1) + "\n"
    (HERE / "web" / "engine" / "files.json").write_text(out, "utf-8", newline="\n")
    return f"{len(files)} files, version {h.hexdigest()}"
