"""python -m codelens [repo]            open CodeLens in the browser, with that repository if given
python -m codelens check <repo>      read a repository and print what was and was not understood
python -m codelens site              refresh the list of files the website loads (after changing Python code)
"""
from __future__ import annotations

import argparse
import json
import os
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
    """codelens learn: read repositories' commit history, check it, and keep what passes in your memory file (counts and
    line forms only)."""
    from .passes.explainback import load
    from .passes import history
    from .passes.history import decide, finish_batch, learn as read_folders, learn_repos, line, review
    a = argparse.ArgumentParser(prog="codelens learn", description="Read what past fixes and features did, from git history, into "
                                "~/.codelens/learned.json, after checking it. Only counts and line forms are kept; no code and no "
                                "commit messages.")
    a.add_argument("folders", nargs="*", help="repository folders on this machine")
    a.add_argument("--repo", nargs="+", metavar="OWNER/NAME", help="GitHub repositories to clone shallow, read and delete, each named "
                   "(needs the gh CLI, signed in); for one with no copy on this machine")
    a.add_argument("--commits", type=int, default=3000, help="the last this many commits of each repository")
    a.add_argument("--again", action="store_true", help="read repositories again even if nothing was pushed since the last read")
    a.add_argument("--stale", action="store_true", help="read again every GitHub repository in the memory read with other moves than "
                   "this version sees (stopped part way, run it again: what was read since is not read twice)")
    a.add_argument("--dry", action="store_true", help="read and check, but write nothing: see what would be added")
    a.add_argument("--review", action="store_true", help="show what the memory holds, what was held back and why, and the held-out test")
    a.add_argument("--accept", nargs="+", metavar="NAME", help="let held repositories in (owner/name, as --review lists them)")
    a.add_argument("--drop", nargs="+", metavar="NAME", help="take repositories out of the memory and never read them again")
    args = a.parse_args(argv)
    if args.accept or args.drop:
        for nm, what in {**(decide(args.accept, "in") if args.accept else {}), **(decide(args.drop, "dropped") if args.drop else {})}.items():
            print(f"{nm}: {what}")
        return show_review(review(load()))
    if args.review:
        return show_review(review(load()))
    say = (lambda m: print(m, flush=True))
    if args.stale:
        from .passes.history import reader
        rs = (load().get("history") or {}).get("repos") or {}
        old = [k for k, r in rs.items() if r.get("status") in ("in", "held") and r.get("read") != reader()]
        args.repo = list(dict.fromkeys((args.repo or []) + [k for k in old if rs[k].get("pushed")]))
        if len(old) > len([k for k in old if rs[k].get("pushed")]):
            say(f"{len(old) - len([k for k in old if rs[k].get('pushed')])} read from folders on this machine: give their folders to read them again")
        if not args.repo and not args.folders:
            say("Every repository in the memory was read the way this version reads.")
            return 0
    if not args.folders and not args.repo:
        a.error("give folders, --repo OWNER/NAME, --stale, --review, --accept or --drop")
    real, tmp = os.environ.get("CODELENS_HOME"), None
    if args.dry:                       # a copy of the memory, so each repository is checked against the ones before it
        import shutil
        import tempfile
        from .passes.explainback import home
        tmp = tempfile.mkdtemp(prefix="codelens-dry-")
        if (home() / "learned.json").exists():
            shutil.copy(home() / "learned.json", tmp)
        os.environ["CODELENS_HOME"] = tmp
    try:
        history.BATCH = len(args.folders) + len(args.repo or []) > 1
        if args.folders:
            read_folders(args.folders, args.commits, say=lambda row: say(f"{row['repo']}: {line(row)}"))
        if args.repo:
            learn_repos(args.repo, args.commits, args.again, say=say)
        if history.BATCH:
            say("Testing the move links against shuffled symptoms…")
            finish_batch()
        show_review(review(load()), repos=args.dry)
    except RuntimeError as e:
        print(e)
        return 1
    finally:
        history.BATCH = False
        if tmp:
            os.environ.pop("CODELENS_HOME", None)
            if real is not None:
                os.environ["CODELENS_HOME"] = real
            shutil.rmtree(tmp, ignore_errors=True)
            print("Dry run: your memory file was not changed.")


def show_review(rv, repos=True):
    """Print what learn kept and why."""
    if repos:
        by = {}
        for nm, r in rv["repos"].items():
            by.setdefault(r.get("status") or "old (read again)", []).append(nm)
        for st in ("in", "held", "skipped", "dropped", "old (read again)"):
            for nm in by.get(st, []):
                r = rv["repos"][nm]
                k = r.get("kinds") or {}
                extra = "; ".join(r.get("why") or [])
                fit = f"; held-out fit {r['fit']:+.2f} bits" if r.get("fit") is not None else ""
                print(f"{st:8} {nm}: fix {k.get('fix', 0)}, feature {k.get('feature', 0)}{fit}{'; ' + extra if extra else ''}")
    g = rv.get("guesses") or {}
    for kind, (right, of) in g.items():
        if of:
            print(f"Words guessed {kind} on {of} labelled commits; the label agreed {right} times ({right / of:.0%}).")
    sy = (rv.get("validation") or {}).get("symptoms") or {}
    if sy:
        print(f"Held-out test, each repository against the other {max(0, (rv['validation'].get('repos') or 1) - 1)}: does knowing the symptom "
              "predict the kinds of line a fix changed?")
        for s, e in sorted(sy.items(), key=lambda kv: -kv[1]["n"]):
            print(f"  {s:8} {'used' if e['ok'] else 'not used':8} {e['gain']:+.2f} bits a lever, held in {e['won']} of {e['won'] + e['lost']} "
                  f"repositories; top 3 levers covered {e['top3']:.0%} (no symptom: {e['base3']:.0%}), {e['n']} levers tested")
    links = rv.get("links") or []

    def luck(sh):
        return (f"on {sh.get('runs', 0)} runs with symptoms shuffled, where there is nothing to find, the same test passed "
                f"{sh.get('chance')} on average ({sh.get('luck')}): about {sh.get('share') or 0:.0%} of those used may be luck")

    if links:
        sh = rv.get("shuffled") or {}
        print(f"Moves (what a fix changed in the code's structure, per changed function): {sh.get('used', 0)} symptom links used of "
              f"{sh.get('tested', 0)} tested. Each repository's z counts once; a link's score is set against its spread over "
              f"{sh.get('rounds', 0)} rounds with symptoms shuffled; the cut keeps luck under {int((sh.get('fdr') or 0) * 100)}%: "
              + (luck(sh) + "." if sh.get("used") else f"{sh.get('why')}."))
        for x in links:
            print(f"  {'used' if x['ok'] else 'not used':8} {x['for']:6} -> {x['move']}: {x['k']} of {x['n']} functions, {x['lift']}x as often "
                  f"as other fixes; for in {x['up']}, against in {x['down']} of {x.get('of', 0)} repositories; score {x.get('zc')}")
    cz = rv.get("causes") or {}
    csh = cz.get("shuffled") or {}
    if csh:
        print(f"Moves by cause (why it broke, as a fix's subject or body says): {csh.get('used', 0)} links used of {csh.get('tested', 0)} "
              "tested the same way, with each repository's causes shuffled among its own fixes: " + (luck(csh).replace("symptoms", "causes") + "." if csh.get("used") else f"{csh.get('why')}."))
        for x in cz.get("links") or []:
            print(f"  {x['for']} -> {x['move']}: for in {x['up']}, against in {x['down']} of {x.get('of', 0)} repositories; {x['lift']}x as often as other fixes")
    era = rv.get("eras") or {}
    esh = era.get("shuffled") or {}
    if esh:
        print(f"Moves within one repository: {esh.get('used', 0)} links used of {esh.get('tested', 0)} tested, in {esh.get('repos', 0)} repositories "
              "with 20 fixes read in each half of their history. Used: the repository's fixes for the symptom made the move more often "
              "than its other fixes in both its older and newer half, tested the same way: " + (luck(esh) + "." if esh.get("used") else f"{esh.get('why')}."))
        for repo, ls in (era.get("links") or {}).items():
            print(f"  {repo}: " + "; ".join(ls[:12]) + (f"; and {len(ls) - 12} more" if len(ls) > 12 else ""))
    mv = rv.get("moves") or {}
    if mv:
        print("Fixes against other commits, per changed function (information only: being a fix is not a shape):")
        for m, e in sorted(mv.items(), key=lambda kv: -kv[1]["fix"])[:12]:
            print(f"  {m}: {e['fix']} in fixes, {e['other']} in others, {e['lift']}x; more in fixes in {e['won']} of {e['won'] + e['lost']} repositories")
    smv = (rv.get("validation") or {}).get("moves") or {}
    for s, e in sorted(smv.items(), key=lambda kv: -kv[1]["n"]):
        print(f"  moves for {s:8} {'used' if e['ok'] else 'not used':8} {e['gain']:+.2f} bits, held in {e['won']} of {e['won'] + e['lost']} repositories")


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
