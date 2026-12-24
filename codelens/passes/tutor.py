"""Tutor brief: the facts a Socratic tutor needs to teach this repository, with every claim tied to a file and line.

A tutor prompt alone (skills/repo-tutor/SKILL.md) teaches well but has to discover the repository as it goes, and invents what
it has not read. CodeLens has already read it. This writes what it found as one Markdown brief: the subskills to track, the
facts for each (ways in, shapes, layers, every feature from screen to request, the edges, how it changes, the tasks), and for
each feature a ladder that starts from the smallest version that would work and adds the constraints this code really deals
with, one at a time, then "what if" questions whose answers are in the code.

The ladder and the questions are made from what the code shows (a write that goes through a queue, a function reached by a
name on an object, a file a tool writes), never from a model, so a tutor can check every answer against the lines cited.
"""
from __future__ import annotations

from .course import course, generated_groups, rules, tasks
from .features import features
from .glance import glance


def ladder(f) -> list:
    """From the naive version to this one: each rung a constraint the code shows it meets."""
    eps = f["endpoints"]
    first = eps[0] if eps else None
    rungs = [f"Smallest version: a button that calls `{first['method']} {first['url']}` with fetch and shows the answer." if first else "Smallest version: one function that does the job inline."]
    if f["writes"]:
        rungs.append(f"It changes data ({f['writes']} of its addresses do). What happens when the request fails halfway, or the user taps twice? Find how `{f['main']}` handles it.")
    if f["via"]:
        v = f["via"][0]
        rungs.append(f"The screen does not import the sender: it calls `{v['via']}`, a name set at {v['set']}. Why put a name in between? (Hint: who else calls it, and what does a test swap in?)")
        if v.get("source"):
            rungs.append(f"The code that calls it lives in a file a tool writes; the real line is {v['source']}. What breaks if you edit the written file instead?")
    if f["tests"]:
        rungs.append(f"Prove it still works: `{f['tests'][0]}`. Predict which test fails if the address changes.")
    if f["nendpoints"] > 3:
        rungs.append(f"It grew to {f['nendpoints']} addresses. Which ones belong together, and which one would you add a new action next to?")
    return rungs


def what_ifs(f) -> list:
    out = []
    if f["endpoints"]:
        e = f["endpoints"][0]
        out.append(f"What if `{e['method']} {e['url']}` takes 30 seconds, or answers 500? Trace `{e['fn']}` ({e['path']}:{e['line']}) and say what the person sees.")
    if f["writes"]:
        out.append("What if the phone is offline when the write is sent? Is it kept, retried, or lost? Show the line.")
        out.append("What if two writes to the same item race? Which wins, and is that what the person expects?")
    if f["via"]:
        out.append(f"What if `{f['via'][0]['via']}` is not set yet when the screen calls it (the account is still loading)? What guards the call?")
    if not f["tests"]:
        out.append("Nothing tests this. What is the smallest test that would catch a wrong address?")
    return out


def brief(p) -> str:
    g, c, F, r, t = glance(p), course(p), features(p), rules(p), tasks(p)
    o = p.once("overview_json", lambda: None)
    name = p.name
    L = []
    w = L.append
    w(f"# Tutor brief: {name}")
    w("")
    w("Facts found in the code by CodeLens. Every `path:line` can be opened and checked; nothing here is guessed by a model.")
    w("Use it with the repo-tutor skill: teach by asking, start each idea from its smallest version, check answers against these lines.")
    w("")
    w("## Subskills to track (levels 0-5)")
    for m in c["modules"]:
        w(f"- {m['title'].split(':')[0]}")
    for f in F["features"][:8]:
        if not f["outside"]:
            w(f"- Feature: {f['name']}")
    w("")
    w("## Run and test")
    for s in g["run"]["steps"]:
        w(f"- {s['kind']}: `{s['cmd']}`" + (f" ({s['from']}:{s['line']})" if s.get("from") and s.get("line") else ""))
    if r["rules"]:
        w("")
        w("## House rules (from the authors' guide files)")
        for x in r["rules"][:15]:
            w(f"- {x['text']} ({x['path']}:{x['line']})")
    gg = generated_groups(p)
    if gg:
        w("")
        w("## Files a tool writes: never edit by hand")
        for x in gg:
            w(f"- `{x['folder']}/` ({x['files']} files): edit {', '.join(x['sources']) or 'its source'}" + (f", then run `{x['remake']}`" if x["remake"] else "") + f". Header: \"{x['said']}\"")
    w("")
    w("## Ways in")
    for s in g["starts"][:6]:
        w(f"- {s['name']}: {s.get('why', '')} ({s.get('path', '')})")
    w("")
    w("## Data shapes everything passes around")
    for x in g["shapes"]["rows"][:8]:
        w(f"- `{x['name']}` ({x.get('path', '')}), in {x.get('files', 0)} files" + (f": {', '.join(x['fields'][:8])}" if x.get("fields") else ""))
    lay = next((m for m in c["modules"] if m["id"] == "layers"), None)
    if lay and lay.get("layers"):
        w("")
        w("## Layers, top to base")
        for x in lay["layers"]:
            w(f"- {x['title']}: {', '.join(x['parts'])}")
        for n in lay.get("notes", [])[:3]:
            w(f"- Note: {n}")
    w("")
    w("## Features, screen to request")
    for f in F["features"]:
        w("")
        w(f"### {f['name']}" + (" (outside service)" if f["outside"] else ""))
        shown = f["screens"] and [s["path"] for s in f["screens"]] or sorted({p for v in f["via"] for p in v["shown"]}) or f["loose"]
        w(f"- Shown on: {', '.join(shown) if shown else 'not found (script, server handler, or a call that could not be followed)'}")
        for v in f["via"]:
            w(f"- Set going by `{v['fn'] or '?'}` ({v.get('source') or v['path'] + ':' + str(v['line'])}) calling `{v['via']}` -> `{v['to']}` (name set at {v['set']})")
        for e in f["endpoints"][:10]:
            w(f"- Sends `{e['method']} {e['url']}` from `{e['fn']}` ({e['path']}:{e['line']})")
        w(f"- Start a change at: {f['main']}; tests: {', '.join(f['tests']) or 'none'}")
        w("- Build it up:")
        for i, x in enumerate(ladder(f), 1):
            w(f"  {i}. {x}")
        w("- What if:")
        for x in what_ifs(f):
            w(f"  - {x}")
    w("")
    w("## Places to read line by line in any change")
    for x in g["risks"][:5]:
        rows = x.get("rows", [])[:4]
        w(f"- {x['title']}: " + ", ".join(f"`{y.get('name', '')}` ({y.get('path', '')})" for y in rows))
    if t["code"] or t["notes"]:
        w("")
        w("## Capstone candidates")
        for x in t["code"][:6]:
            w(f"- [{x['level']}] {x['text']} ({x['path']}:{x['line']}; used by {x['users']} files; tests: {', '.join(x['tests'][:2]) or 'none'})")
        for x in t["notes"][:6]:
            w(f"- [to-do file] {x['text']} ({x['path']}:{x['line']})")
    return "\n".join(L) + "\n"


def tutor(p) -> dict:
    return {"markdown": p.once("tutor_brief", lambda: brief(p))}
