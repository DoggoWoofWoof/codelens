"""Check that the made guides still teach the ideas they should, and none they should not.

    python checks/check_ideas.py <folder of clones> [name ...]

`ideas.json` lists public repositories, each with the ideas its guide must teach (`want`) and must not (`never`). The
repositories are not part of CodeLens: clone each into the folder first, under its own name (`git clone --depth 1`).
CodeLens only reads them; nothing in them is run. Run this after changing the idea catalog (codelens/passes/patterns.py)
or the guide (codelens/passes/learn.py), so a fix for one repository does not quietly break another.

A repository listed with `folders` is too big to clone whole: check out only those folders (`git clone --depth 1
--filter=blob:none --sparse`, then `git sparse-checkout set` with the folders). Its guide was judged that way."""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from codelens.passes.learn import Learn            # noqa: E402
from codelens.passes.patterns import IDEAS          # noqa: E402
from codelens.passes.tour import overview           # noqa: E402
from codelens.passes.walk import Walk               # noqa: E402
from codelens.project import Project                # noqa: E402


def taught(root: Path) -> set:
    p = Project("check", root, root.name, str(root))
    p.analyse()
    w = Walk(p)
    g = Learn(w, w.doors).to_json(overview(p)["summary"]) or {"chapters": []}
    return {i["id"] for c in g["chapters"] for i in c.get("ideas") or ()} | {i["id"] for i in g.get("big") or ()}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    clones, only = Path(sys.argv[1]), set(sys.argv[2:])
    record = json.loads((HERE / "ideas.json").read_text("utf-8"))
    unknown = {i for r in record for i in r["want"] + r.get("never", []) if i not in IDEAS}
    if unknown:
        sys.exit(f"ideas.json names ideas the catalog does not have: {sorted(unknown)}")
    bad = 0
    for r in record:
        name = r["repo"].rsplit("/", 1)[-1]
        if only and name not in only:
            continue
        root = clones / name
        if not root.is_dir():
            print(f"skip  {r['repo']}: no clone at {root}")
            continue
        t0 = time.time()
        got = taught(root)
        missing, wrong = [i for i in r["want"] if i not in got], [i for i in r.get("never", []) if i in got]
        bad += bool(missing or wrong)
        print(f"{'FAIL' if missing or wrong else 'ok  '}  {r['repo']} "
              f"({time.time() - t0:.0f}s, {len(got)} ideas)"
              + (f"\n      missing: {missing}" if missing else "") + (f"\n      should not teach: {wrong}" if wrong else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
