"""python -m codelens [repo]            open CodeLens in the browser, with that repository if given
python -m codelens check <repo>      read a repository and print what was and was not understood
python -m codelens site              refresh the list of files the website loads (after changing Python code)
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
import webbrowser
from collections import Counter
from urllib.parse import quote
from urllib.request import urlopen


def check(source: str):
    from .project import open_project
    p = open_project(source, background=False)
    langs = ", ".join(f"{k} {v:,} lines" for k, v in p.languages().most_common())
    edges = Counter((e.kind, e.conf) for es in p.linker.out.values() for e in es)
    raws, errors = Counter(), Counter()
    for path, f in p.facts.items():
        for k, n in f.raws.items():
            raws[f"{f.lang}: {k}"] += n
        if f.errors:
            errors[path] = f.errors
    print(f"{p.name}: {len(p.facts)} files read in {p.seconds:.1f}s ({langs})")
    print(f"{len(p.linker.symbols):,} symbols, {sum(edges.values()):,} links")
    for conf, word in ((2, "certain"), (1, "inferred"), (0, "guessed")):
        print(f"  {sum(n for (k, c), n in edges.items() if c == conf):>7,} {word}")
    print(f"{len(p.web.routes)} routes, {len(p.web.pages)} pages, {len(p.web.calls)} requests ({sum(1 for c in p.web.calls if c['route'] is not None)} matched to a route)")
    if p.skipped:
        print("Skipped:", ", ".join(f"{n} {why}" for why, n in Counter(p.skipped.values()).most_common()))
    if errors:
        print("Files with places that did not parse:", ", ".join(f"{q} ({n})" for q, n in errors.most_common(8)))
    if raws:
        print("Syntax without its own rule yet (kept as text):")
        for k, n in raws.most_common(12):
            print(f"  {n:>6} {k}")


def free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.25)                                    # Windows takes two seconds to say no by itself
        return s.connect_ex(("127.0.0.1", port)) != 0


def running(port: int) -> bool:
    """Is this CodeLens already, left open in another terminal?"""
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/home", timeout=2) as r:
            return "recent" in json.load(r)
    except (OSError, ValueError):
        return False


def learn(argv):
    """codelens learn: read repositories' commit history into your memory file (counts and line forms only)."""
    from .passes.history import learn as read_folders, learn_org
    a = argparse.ArgumentParser(prog="codelens learn", description="Read what past fixes and features did, from git history, into "
                                "~/.codelens/learned.json. Only counts and line forms are kept; no code and no commit messages.")
    a.add_argument("folders", nargs="*", help="repository folders on this machine")
    a.add_argument("--org", help="every repository of a GitHub organization or user you can read (needs the gh CLI, signed in)")
    a.add_argument("--limit", type=int, default=5000, help="at most this many repositories of the organization")
    a.add_argument("--commits", type=int, default=3000, help="the last this many commits of each repository")
    a.add_argument("--again", action="store_true", help="read repositories again even if nothing was pushed since the last read")
    args = a.parse_args(argv)
    if not args.folders and not args.org:
        a.error("give folders, or --org NAME")

    def show(row):
        print(row.get("repo"), row.get("error") or f"{row['kinds']}; fixes touched most: {row['top']}")
        for rc in row.get("recipes") or []:
            print(f"  features change {rc['roles']} ({rc['share']:.0%})")
        for sym, top in (row.get("by_symptom") or {}).items():
            print(f"  {sym}: {top}")
    for row in read_folders(args.folders, args.commits) if args.folders else []:
        show(row)
    if args.org:
        try:
            learn_org(args.org, args.commits, args.limit, args.again, say=lambda m: print(m, flush=True))
        except RuntimeError as e:
            print(e)
            return 1


def main():
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, "reconfigure"):
            out.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 2 and sys.argv[1] == "check":
        return check(sys.argv[2])
    if len(sys.argv) > 1 and sys.argv[1] == "learn":                    # read commit history into ~/.codelens/learned.json
        return learn(sys.argv[2:])
    if sys.argv[1:] == ["site"]:
        from . import site
        return print(site.write())
    a = argparse.ArgumentParser(prog="codelens", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("repo", nargs="?", help="a GitHub link, owner/repo, or a folder")
    a.add_argument("--port", type=int, default=8321)
    a.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = a.parse_args()
    where = f"#open={quote(args.repo, safe='')}" if args.repo else ""
    if not free(args.port) and running(args.port):            # one is enough: what you marked as understood is kept per address
        url = f"http://127.0.0.1:{args.port}/{where}"
        print(f"CodeLens is already running at {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    port = next((p for p in range(args.port, args.port + 20) if free(p)), args.port)
    url = f"http://127.0.0.1:{port}/{where}"
    print(f"CodeLens is at {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        def show():
            for _ in range(240):                              # the first start of the day can take a while
                time.sleep(0.25)
                if not free(port):
                    webbrowser.open(url)
                    return
        threading.Thread(target=show, daemon=True).start()
    from .server import serve
    serve(port)


if __name__ == "__main__":
    main()
