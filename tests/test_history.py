"""History: commits are read as fixes, features or refinements, checked, and only what passes goes to the memory file."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

GIT = shutil.which("git")
FIX = "fix: report hang, give the read a time limit"


def run(root, *a):
    subprocess.run([GIT, "-C", str(root), *a], check=True, capture_output=True)


@unittest.skipUnless(GIT, "git is not installed")
class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        os.environ["CODELENS_HOME"] = str(self.home)
        r = self.root = self.tmp / "repo"
        r.mkdir()
        run(r, "init", "-q")
        run(r, "config", "user.email", "t@example.com")
        run(r, "config", "user.name", "t")
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x')\n")
        run(r, "add", ".")
        run(r, "commit", "-qm", "first")
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x', timeout=10)\n")
        run(r, "commit", "-qam", FIX)
        body = "".join(f"def part{i}(x):\n    return x + {i}\n\n" for i in range(12))
        (r / "extra.py").write_text(body)
        run(r, "add", ".")
        run(r, "commit", "-qm", "Charts draw a second series")

    def tearDown(self):
        os.environ.pop("CODELENS_HOME", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def noise(self):
        """Commits that must teach nothing: a bot's, a version bump, a fix and its revert, a lockfile."""
        r = self.root
        (r / "a.py").write_text("def a():\n    return 1\n")
        run(r, "add", ".")
        run(r, "commit", "-qm", "fix crash in a", "--author", "dependabot[bot] <bot@example.com>")
        (r / "a.py").write_text("def a():\n    return 2\n")
        run(r, "commit", "-qam", "Bump requests from 2.31 to 2.32")
        (r / "a.py").write_text("def a():\n    try:\n        return 3\n    except Exception:\n        pass\n")
        run(r, "commit", "-qam", "fix the a crash for good")
        run(r, "revert", "--no-edit", "HEAD")
        (r / "package-lock.json").write_text("{}\n")
        (r / "b.py").write_text("def b():\n    return 1\n")
        run(r, "add", ".")
        run(r, "commit", "-qm", "fix: b returns one")

    def test_kinds_targets_and_levers(self):
        from codelens.passes.history import guess_of, kind_of, label_of, mine_git
        rows = {r["subject"]: r for r in mine_git(self.root, 50)}
        fix = rows[FIX]
        self.assertEqual((fix["kind"], fix["label"]), ("fix", "fix"))
        self.assertIn("hangs", fix["symptoms"])
        self.assertIn("timeout", fix["lenses"])
        self.assertTrue(any(t.endswith("::load") for t in fix["targets"]))
        feat = rows["Charts draw a second series"]
        self.assertEqual((feat["kind"], feat["label"]), ("feature", None))           # a guess, from the diff's shape
        self.assertEqual(kind_of("feat(ui): dark mode"), "feature")
        self.assertEqual(label_of("feat(ui): dark mode"), "feature")
        self.assertEqual(guess_of("feat(ui): dark mode"), "change")                  # the words alone do not say
        self.assertEqual(kind_of("refactor: split the router"), "refine")
        self.assertEqual(kind_of("admin: add a person by email"), "feature")
        self.assertEqual(label_of("admin: add a person by email"), None)
        self.assertEqual(kind_of("Charts: a drag no longer resets the map"), "fix")       # said as the behaviour now
        self.assertEqual(kind_of("Report cost tiers with soft caps"), "change")            # cost alone is not a fix

    def test_noise_is_left_out(self):
        from codelens.passes.history import mine_git, names
        self.noise()
        for rows in (mine_git(self.root, 50), names(self.root, 50)):
            why = {r["subject"]: r.get("why") for r in rows if r["kind"] == "noise"}
            self.assertEqual(why.get("fix crash in a"), "bot")
            self.assertEqual(why.get("Bump requests from 2.31 to 2.32"), "chore")
            self.assertEqual(why.get("fix the a crash for good"), "reverted")           # it was not the fix after all
            self.assertEqual(why.get('Revert "fix the a crash for good"'), "revert")
            last = next(r for r in rows if r["subject"] == "fix: b returns one")
            self.assertEqual(last["kind"], "fix")
            self.assertNotIn("package-lock.json", last.get("status") or {})            # generated, not written by hand
        last = next(r for r in mine_git(self.root, 50) if r["subject"] == "fix: b returns one")
        self.assertNotIn("other", last["roles"])

    def test_question_page_reads_few_and_marks_forms(self):
        from codelens.passes import history
        from codelens.passes.explainback import load, shape
        from codelens.passes.history import hot, learn_dir, names, past, removed_by

        class P:                                  # the part of a project history needs
            root = self.root
            def __init__(self):
                self.lazy = {}
            def once(self, k, make):
                if k not in self.lazy:
                    self.lazy[k] = make()
                return self.lazy[k]
        rows = names(self.root, 50, ["report.py"])
        self.assertEqual([r["kind"] for r in rows], ["fix", "change"])        # no diffs read for the list
        self.assertNotIn("lines", rows[0])
        got = past(P(), ["report.py"], ("fix",), ["hangs"], ["timeout"])
        self.assertEqual(got[0]["subject"], FIX)
        self.assertIn("timeout", got[0]["lenses"])                            # read whole once chosen
        self.assertEqual(hot(P(), ["report.py"]), [])                         # one fix is not a pattern yet
        bare = self.tmp / "bare.git"                                         # an organization's repositories are read as bare clones
        run(self.tmp, "clone", "-q", "--bare", str(self.root), str(bare))
        self.assertEqual(learn_dir(bare, "org/repo", 50, relative=False)["status"], "skipped")    # three commits: too little
        with mock.patch.object(history, "MIN_COMMITS", 1):
            self.assertEqual(learn_dir(bare, "org/repo", 50, relative=False)["status"], "in")
        d = load()
        self.assertEqual(d["history"]["repos"]["org/repo"]["status"], "in")
        f = "network|" + shape("return requests.get('http://y')")
        self.assertEqual(d["history"]["forms"].get(f), None)                 # `return x('')` is too plain to keep
        self.assertEqual(removed_by(d, "network", "return requests.get('http://y')"), 0)

    def test_learn_counts_once_dry_writes_nothing(self):
        from codelens.passes import history
        from codelens.passes.explainback import load
        from codelens.passes.history import learn, prior
        with mock.patch.object(history, "MIN_COMMITS", 1):
            learn([self.root], 50, dry=True)
            self.assertNotIn("history", load())                              # a dry run writes nothing
            learn([self.root], 50)
            learn([self.root], 50)                       # read again: replaced, never counted twice
        d = load()
        self.assertEqual(d["history"]["sym_lens"]["hangs"]["timeout"], 1)    # the labelled fix
        self.assertEqual(d["history"]["recipes"], {})                         # the guessed feature: no labels confirm guesses yet
        self.assertEqual(prior(d, ["hangs"], "timeout"), 1.0)               # one repository: nothing held out to test on

    def test_moves_of_a_fix_and_no_size_cap(self):
        from codelens.passes.history import attach_moves, mine_git
        r = self.root
        for i in range(30):                                     # a sweep of 30 files is still read, once
            (r / f"m{i}.py").write_text(f"def m{i}():\n    try:\n        return {i}\n    except Exception:\n        pass\n")
        run(r, "add", ".")
        run(r, "commit", "-qm", "Add thirty modules")
        rows = mine_git(self.root, 50)
        big = next(x for x in rows if x["subject"] == "Add thirty modules")
        self.assertEqual(len(big["status"]), 30)
        self.assertEqual(set(big["status"].values()), {"A"})
        attach_moves(self.root, rows)
        fix = next(x for x in rows if x["subject"] == FIX)
        self.assertIn("added option timeout to get()", fix["moves"])
        self.assertIn("moves", big)                              # others are read too, to compare against

    def test_a_fix_picked_onto_another_branch_counts_once(self):
        from codelens.passes.history import mine_git
        r = self.root
        main = subprocess.run([GIT, "-C", str(r), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip()
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x', timeout=30)\n")
        run(r, "commit", "-qam", "Fix the report read giving up too soon (#41)")
        run(r, "checkout", "-q", "-b", "rel", "HEAD~2")           # a release branch: the fix picked onto it as it is
        run(r, "cherry-pick", "-x", "--allow-empty", "@{-1}")
        run(r, "checkout", "-q", "-b", "old", "HEAD~2")           # an older one: picked by hand, other lines, tagged
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x', timeout=30)\n")
        run(r, "commit", "-qam", "[1.x] Fix the report read giving up too soon (#43)")
        run(r, "checkout", "-q", main)
        (r / "extra.py").write_text((r / "extra.py").read_text().replace("return x + 3\n", "return x + 30\n", 1))
        run(r, "commit", "-qam", "Fix the report read giving up too soon")     # the same words on another function: its own fix
        for s in ("Docs: how to run", "Docs: how to test"):                    # no code lines: never a copy of each other
            (r / "README.md").write_text(s + "\n")
            run(r, "add", ".")
            run(r, "commit", "-qm", s)
        rows = mine_git(r, 50, branches=True)
        fix = [x for x in rows if "report read" in x["subject"]]
        self.assertEqual(len(fix), 4)
        self.assertEqual(sorted(x["why"] or "" for x in fix), ["", "", "copy", "copy"])
        from codelens.passes.history import COPY_TAGS
        for s in ("Auto-port 4.1: Fix the read (#7)", "Backport to 1.x: Fix the read", "[3.13] Fix the read (GH-5) (#9)", "cherry-pick: Fix the read"):
            self.assertEqual(COPY_TAGS.sub("", s), "Fix the read", s)
        self.assertEqual(COPY_TAGS.sub("", "Port the reader to Go: a rewrite"), "Port the reader to Go: a rewrite")
        self.assertEqual({tuple(x["targets"]) for x in fix if x["why"] != "copy"}, {("report.py::load",), ("extra.py::part3",)})
        self.assertTrue(all(x["why"] != "copy" for x in rows if x["subject"].startswith("Docs")))
        self.assertEqual(len({x["same"] for x in fix if x["targets"] == ["report.py::load"]}), 2)   # picked as is, and by hand

    def test_a_history_is_read_a_line_at_a_time_and_reads_the_same(self):
        from codelens.passes import history as H
        r = self.root
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x', timeout=30)\n")
        run(r, "commit", "-qam", "Fix the report read giving up too soon\n\nIt hung forever.\n\x1d is not the end")
        how, args = ["-U0", "--no-ext-diff", "-p"], ["-n50", "--no-merges"]
        lines = H._git_lines(r, how, args, True)
        self.assertFalse(isinstance(lines, (str, list)))            # a generator: nothing is read until it is used
        whole = H._git_log(r, how, args, True)
        self.assertEqual(H._parse(lines), H._parse(whole))
        self.assertIsNone(H.mine_git(r / "nowhere", 50))           # git failed: no rows, as before
        self.assertEqual(H.patches(r / "nowhere", ["abc"]), [])

    def test_a_commit_body_is_read_kept_and_labelled(self):
        from codelens.passes.history import mine_git
        r = self.root
        (r / "report.py").write_text("import requests\n\ndef load():\n    return requests.get('http://x', timeout=10).json()\n")
        run(r, "commit", "-qam", "Fix report totals", "-m", "The report showed the wrong total when a row was empty.\n\nSigned-off-by: t <t@example.com>")
        got = next(x for x in mine_git(self.root, 10) if x["subject"] == "Fix report totals")
        self.assertEqual(got["symptoms"], [])                    # bodies are kept, not yet trusted for a symptom
        self.assertEqual(got["body"], "The report showed the wrong total when a row was empty.")
        from codelens.passes import bodies
        with mock.patch.object(bodies, "TRUSTED", ("wrong",)):
            got = next(x for x in mine_git(self.root, 10) if x["subject"] == "Fix report totals")
        self.assertEqual(got["symptoms"], ["wrong"])

    def test_specific_forms(self):
        from codelens.passes.history import specific
        self.assertTrue(specific("swallow|x.catch(() => null)"))
        self.assertTrue(specific("swallow|except x x x:"))
        self.assertFalse(specific("errors|x('')"))
        self.assertFalse(specific("measure|await x(x=0, x=x(x), x=x)"))


def row(sha, kind, label=None, guess=None, lenses=(), symptoms=(), gone=(), roles=(), moves=None, funcs=4):
    out = {"sha": hashlib.sha1(sha.encode()).hexdigest(), "kind": kind, "label": label, "guess": guess or kind, "why": None,
           "lenses": {l: 1 for l in lenses}, "symptoms": list(symptoms), "gone": list(gone), "roles": list(roles)}
    if moves is not None:                       # read for moves (possibly none found): each made by one of `funcs` functions
        out["moves"], out["funcs"] = {m: 1 for m in moves}, funcs
    return out


def rep(name, rows):
    from codelens.passes.history import summarize
    return {"status": "in", "why": [], **summarize(rows)}


def hangs_repo(name, n=12, extra=()):
    """A repository whose hang fixes add time limits and whose other fixes touch loading, all labelled."""
    rows = [row(f"{name}h{i}", "fix", "fix", "fix", ["timeout"], ["hangs"]) for i in range(n)]
    rows += [row(f"{name}f{i}", "fix", "fix", "fix", ["loading"], ["fails"]) for i in range(n)]
    rows += [row(f"{name}o{i}", "refine", "refine", "change") for i in range(n)]
    return rep(name, rows + list(extra))


class ChecksTest(unittest.TestCase):
    """The checks between reading a repository and adding it, on made-up counts (no git needed)."""

    def test_copy_and_small_are_held_out(self):
        from codelens.passes.history import judge
        h = {"repos": {"a/one": hangs_repo("a")}}
        self.assertEqual(judge(h, "a/two", hangs_repo("a"))[0], "held")             # the same commits: a copy
        self.assertEqual(judge(h, "a/one", hangs_repo("a"))[0], "in")               # itself, read again
        self.assertEqual(judge(h, "b/x", hangs_repo("b"))[0], "in")
        self.assertEqual(judge(h, "c/x", rep("c", [row("c1", "fix", "fix")]))[0], "skipped")

    def test_guesses_count_only_when_labels_confirm_them(self):
        from codelens.passes.history import rebuild
        good = [row(f"g{i}", "fix", "fix", "fix", ["timeout"], ["hangs"]) for i in range(12)]   # words said fix, label agrees
        bad = [row(f"b{i}", "feature", "feature", "fix", ["model"]) for i in range(12)]          # words said fix, label says feature
        unl = [row(f"u{i}", "fix", None, "fix", ["cache"], ["slow"]) for i in range(10)]          # unlabelled: rests on the guess
        h = {"repos": {"x/good": rep("x", good + unl)}}
        rebuild(h)
        self.assertTrue(h["repos"]["x/good"]["uses"]["fix"][0])
        self.assertIn("slow", h["sym_lens"])
        h = {"repos": {"x/bad": rep("x", good + bad + bad + unl)}}               # labels confirm 12 of 36 fix guesses
        rebuild(h)
        self.assertFalse(h["repos"]["x/bad"]["uses"]["fix"][0])
        self.assertNotIn("slow", h["sym_lens"])                                   # its unlabelled fixes left out
        self.assertIn("hangs", h["sym_lens"])                                     # its labelled ones kept

    def test_one_long_history_is_weighed_down(self):
        from codelens.passes import history
        from codelens.passes.history import rebuild
        h = {"repos": {"big/x": hangs_repo("big", n=1000), "small/x": hangs_repo("small", n=50)}}
        with mock.patch.object(history, "CAP", 400):
            rebuild(h)
        self.assertEqual(h["repos"]["big/x"]["weight"]["fix"], 0.2)
        self.assertEqual(h["repos"]["small/x"]["weight"]["fix"], 1.0)
        self.assertEqual(h["sym_lens"]["hangs"]["timeout"], 250)                  # 1000 x 0.2 + 50

    def test_symptoms_used_only_when_they_hold_on_other_repositories(self):
        from codelens.passes.history import prior, rebuild
        h = {"repos": {f"r/{i}": hangs_repo(f"r{i}") for i in range(4)}}
        rebuild(h)
        v = h["validation"]["symptoms"]
        self.assertTrue(v["hangs"]["ok"])
        self.assertEqual(v["hangs"]["won"], 4)
        self.assertGreater(prior({"history": h}, ["hangs"], "timeout"), 1.5)
        # a symptom whose levers differ in every repository teaches nothing that carries over
        mixed = {f"m/{i}": rep(f"m{i}", [row(f"m{i}w{j}", "fix", "fix", "fix", [lv], ["wrong"]) for j in range(12)]
                               + [row(f"m{i}h{j}", "fix", "fix", "fix", ["timeout"], ["hangs"]) for j in range(6)])
                 for i, lv in enumerate(["cache", "model", "network", "errors"])}
        h = {"repos": mixed}
        rebuild(h)
        self.assertFalse(h["validation"]["symptoms"]["wrong"]["ok"])
        self.assertEqual(prior({"history": h}, ["wrong"], "cache"), 1.0)

    def test_removed_forms_need_two_repositories_and_more_than_churn(self):
        from codelens.passes.explainback import shape
        from codelens.passes.history import rebuild, removed_by
        f = "swallow|" + shape("except Exception: pass")
        one = {"repos": {"a/x": hangs_repo("a", extra=[row(f"ag{i}", "fix", "fix", "fix", ["swallow"], gone=[f]) for i in range(5)])}}
        rebuild(one)
        self.assertEqual(removed_by({"history": one}, "swallow", "except Exception: pass"), 0)      # one repository's habit
        two = {"repos": {k: hangs_repo(k[0], extra=[row(f"{k}g{i}", "fix", "fix", "fix", ["swallow"], gone=[f]) for i in range(5)])
                         for k in ("a/x", "b/x")}}
        rebuild(two)
        self.assertEqual(removed_by({"history": two}, "swallow", "except Exception: pass"), 10)
        churn = {"repos": {k: hangs_repo(k[0], extra=[row(f"{k}g{i}", "fix", "fix", "fix", ["swallow"], gone=[f]) for i in range(2)]
                                         + [row(f"{k}c{i}", "refine", "refine", "change", gone=[f]) for i in range(12)])
                           for k in ("a/x", "b/x")}}
        rebuild(churn)                                                              # tidy-ups take it out as often: churn
        self.assertEqual(removed_by({"history": churn}, "swallow", "except Exception: pass"), 0)

    def test_accept_and_drop(self):
        from codelens.passes.explainback import load, save
        from codelens.passes.history import decide
        tmp = tempfile.mkdtemp()
        try:
            with mock.patch.dict(os.environ, {"CODELENS_HOME": tmp}):
                d = load()
                d["history"] = {"repos": {"a/one": hangs_repo("a"), "a/two": {**hangs_repo("a"), "status": "held", "why": ["copy"]}}}
                save(d)
                self.assertEqual(decide(["A/Two"], "in"), {"a/two": "accepted"})
                self.assertEqual(load()["history"]["repos"]["a/two"]["status"], "in")
                self.assertEqual(decide(["a/one"], "dropped"), {"a/one": "dropped"})
                h = load()["history"]
                self.assertEqual(h["repos"]["a/one"]["status"], "dropped")
                self.assertNotIn("fix", h["repos"]["a/one"])                        # its counts are gone
                self.assertEqual(h["sym_lens"]["hangs"]["timeout"], 12)              # only a/two's left
                import contextlib
                import io
                from codelens.__main__ import learn as cli
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    cli(["--review"])
                    cli(["--accept", "nobody/none"])
                self.assertIn("dropped  a/one", out.getvalue())
                self.assertIn("nobody/none: not in the memory", out.getvalue())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class MovesTest(unittest.TestCase):
    def test_families_read_the_same_across_languages(self):
        from codelens.passes.moves import of_files
        ts = of_files(b"async function f(us){ const o=[]; for (const u of us){ o.push(await get(u)) } return o.filter(x => ids.includes(x.id)) }",
                      b"async function f(us){ const s = new Set(ids); return (await Promise.all(us.map(u => get(u, { timeout: 5000 })))).filter(x => s.has(x.id)) }", ".ts")
        py = of_files(b"def f(us):\n    return [get(u) for u in us]\n",
                      b"async def f(us):\n    return await asyncio.wait_for(asyncio.gather(*[get(u) for u in us]), 10)\n", ".py")
        go = of_files(b"func f(us []string) { for _, u := range us { get(u) } }",
                      b"func f(us []string) { for _, u := range us { go get(u) }; mu.Lock(); defer mu.Unlock() }", ".go")
        for got in (ts, py, go):
            self.assertIn("added concurrency", got)
        self.assertTrue({"added a time limit", "replaced a list search with a lookup", "added a lookup table"} <= ts)
        self.assertIn("added a time limit", py)
        self.assertTrue({"added a lock", "added a finally, with or defer"} <= go)

    def test_python(self):
        from codelens.passes.moves import of_files
        a = b"def load():\n    try:\n        return get(u)\n    except Exception:\n        pass\n\ndef keep():\n    return 1\n"
        b = b"def load():\n    try:\n        return get(u, timeout=10)\n    except Exception as e:\n        log(e)\n        raise\n\ndef keep():\n    return 1\n"
        m = of_files(a, b, ".py")
        self.assertIn("added option timeout to get()", m)
        self.assertIn("gave an empty catch a body", m)
        self.assertNotIn("added function", m)
        self.assertEqual(of_files(b"def f():\n    return call(retries=3)\n", b"def f():\n    return call(retries=5)\n", ".py"),
                         {"changed option retries (raised)"})

    def test_tsx(self):
        from codelens.passes.moves import of_files
        a = b"function A({id}){ useEffect(() => { fetch(u) }, []); for (const x of xs) { save(x) } return x.y }"
        b = b"function A({id}){ useEffect(() => { if (!id) return; fetch(u, { signal }) }, [id]); save(xs); return x?.y }"
        m = of_files(a, b, ".tsx")
        for want in ("added a hook dependency", "added guard", "added null check", "added option signal to fetch()",
                     "moved a call out of a loop"):
            self.assertIn(want, m)
        self.assertEqual(of_files(a, a, ".tsx"), set())          # the same code makes no move
        self.assertEqual(of_files(b"x", b"y", ".txt"), set())    # a language without a grammar makes none either

    def test_bounds_one_offs_and_a_pointer_cleared_after_a_free_are_moves(self):
        from codelens.passes.moves import grammar, of_files
        if grammar(".c") is None:
            self.skipTest("tree_sitter_c is not installed")
        self.assertEqual(of_files(b"void f(char *b, int n){ for (int i = 0; i < n; i++) b[i] = 0; }",
                                  b"void f(char *b, int n){ for (int i = 0; i <= n; i++) b[i] = 0; }", ".c"), {"made a bound inclusive (< to <=)"})
        self.assertEqual(of_files(b"int f(int n){ return n >= 0; }", b"int f(int n){ return n > 0; }", ".c"), {"made a bound strict (<= to <)"})
        self.assertEqual(of_files(b"void f(char *b, int n){ b[n] = 0; }", b"void f(char *b, int n){ b[n - 1] = 0; }", ".c"), {"added a + 1 or - 1"})
        self.assertEqual(of_files(b"void f(int n){ x = n << 1; }", b"void f(int n){ x = n << 2; }", ".c"), set())     # a shift is no bound
        self.assertIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ free(t->b); use(t); }",
                                                                    b"void f(T *t){ free(t->b); t->b = NULL; use(t); }", ".c"))
        self.assertIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ free(t->b); }", b"void f(T *t){ FREE_AND_NULL(t->b); }", ".c"))
        self.assertNotIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ use(t); }", b"void f(T *t){ use(t); t->b = NULL; }", ".c"))
        self.assertNotIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ free(t->b); lock(); t->b = NULL; }",
                                                                       b"void f(T *t){ free(t->b); t->b = NULL; }", ".c"))   # cleared before too
        self.assertNotIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ free(t->a); }",
                                                                       b"void f(T *t){ free(t->a); t->b = NULL; }", ".c"))   # another pointer
        self.assertIn("cleared a pointer after freeing it", of_files(b"void f(T *t){ free(t->b); t->n = 0; }",
                                                                    b"void f(T *t){ free(t->b); t->n = 0; t->b = NULL; }", ".c"))
        self.assertIn("cleared a pointer after freeing it", of_files(b"class A { void f(){ buf.release(); g(); } }",
                                                                    b"class A { void f(){ buf.release(); buf = null; g(); } }", ".java"))
        self.assertEqual(of_files(b"function f(a){ return a.length > 0 ? a[a.length] : null }",
                                  b"function f(a){ return a.length >= 1 ? a[a.length - 1] : null }", ".ts"),
                         {"added a + 1 or - 1", "made a bound inclusive (< to <=)"})

    def test_sites(self):
        from codelens.passes.moves import sites
        src = b"async function a(){\n  for (const x of xs) { await save(x) }\n  fetch(u);\n  fetch(v, { signal });\n  try { g() } catch (e) {}\n}"
        got = {(s["move"], s["line"]) for s in sites(src, ".ts", ["added option signal to fetch()", "gave an empty catch a body",
                                                               "moved a call out of a loop", "added guard"])}
        self.assertEqual(got, {("moved a call out of a loop", 2), ("added option signal to fetch()", 3), ("gave an empty catch a body", 5)})


def moves_repo(name, timeout_in_fails=0, n=200):
    """Hang fixes add a time limit to get(); failure fixes add a guard, and some add time limits too; tidy-ups add guards."""
    rows = [row(f"{name}h{i}", "fix", "fix", "fix", ["timeout"], ["hangs"], moves=["added option timeout to get()"]) for i in range(n)]
    rows += [row(f"{name}f{i}", "fix", "fix", "fix", ["loading"], ["fails"],
                 moves=["added guard"] + (["added option timeout to get()"] if i < timeout_in_fails else [])) for i in range(n)]
    rows += [row(f"{name}o{i}", "refine", "refine", "change", moves=["added guard"]) for i in range(n)]
    return rep(name, rows)


class FixMovesTest(unittest.TestCase):
    def test_a_dropped_connection_is_tried_again_and_a_missing_repository_is_not(self):
        from codelens.passes import history
        drop = subprocess.CompletedProcess([], 128, b"", b"error: RPC failed; curl 56 Recv failure: Connection was reset")
        gone = subprocess.CompletedProcess([], 1, b"", b"GraphQL: Could not resolve to a Repository with the name 'a/x'.")
        ok = subprocess.CompletedProcess([], 0, b"{}", b"")
        cleared = []
        with mock.patch.object(history.subprocess, "run", side_effect=[drop, drop, ok]) as run:
            r = history._retry(["gh"], 10, wait=0, before=lambda: cleared.append(1))
        self.assertEqual((r.returncode, run.call_count, len(cleared)), (0, 3, 3))   # what a failed try left is cleared each time
        with mock.patch.object(history.subprocess, "run", side_effect=[gone, ok]) as run:
            self.assertEqual((history._retry(["gh"], 10, wait=0).returncode, run.call_count), (1, 1))
        with mock.patch.object(history.subprocess, "run", side_effect=[drop] * 3) as run:
            self.assertEqual((history._retry(["gh"], 10, wait=0).returncode, run.call_count), (128, 3))
        with mock.patch.object(history.subprocess, "run", side_effect=[drop, ok]) as run:   # a later try may ask differently
            history._retry(lambda k: ["gh"] + (["-c", "http.version=HTTP/1.1"] if k else []), 10, wait=0)
        self.assertEqual([c.args[0] for c in run.call_args_list], [["gh"], ["gh", "-c", "http.version=HTTP/1.1"]])

    def test_a_clone_is_fetched_a_step_at_a_time_and_a_dropped_step_alone_is_tried_again(self):
        from pathlib import Path
        from codelens.passes import history
        ok = subprocess.CompletedProcess([], 0, b"", b"")
        drop = subprocess.CompletedProcess([], 128, b"", b"error: RPC failed; curl 18 transfer closed with outstanding read data remaining")
        shallow = subprocess.CompletedProcess([], 0, b"true\n", b"")
        whole = subprocess.CompletedProcess([], 0, b"false\n", b"")
        with mock.patch.object(history.subprocess, "run", side_effect=[ok, shallow, drop, ok, shallow, ok]) as run, \
                mock.patch.object(history, "remove"):
            self.assertEqual(history._clone("gh", "a/x", Path("d"), 3000, wait=0).returncode, 0)
        cmds = [c.args[0] for c in run.call_args_list]
        self.assertIn("--depth=1000", cmds[0])                                        # the clone brings the first step
        self.assertEqual([next(a for a in c if a.startswith("--depth=")) for c in cmds if "fetch" in c],
                         ["--depth=2000", "--depth=2000", "--depth=3000"])           # each step from every tip; the dropped one again
        self.assertIn("http.version=HTTP/1.1", cmds[3])                              # its second try over HTTP/1.1
        with mock.patch.object(history.subprocess, "run", side_effect=[ok, whole]) as run, mock.patch.object(history, "remove"):
            history._clone("gh", "a/x", Path("d"), 3000, wait=0)
        self.assertEqual(run.call_count, 2)                                           # a short history is whole after one step

    def test_a_repository_read_another_way_is_read_again_even_if_nothing_was_pushed(self):
        import json
        from codelens.passes import explainback, history
        self.assertRegex(history.reader(), r"^\d+\.[0-9a-f]{8}$")
        view = subprocess.CompletedProcess([], 0, json.dumps({"nameWithOwner": "a/x", "pushedAt": "t1"}).encode(), b"")
        for was, read in (({"moves": history.reader().split(".")[1]}, True), ({"read": "1." + history.reader().split(".")[1]}, True),
                          ({"read": history.reader()}, False)):
            mem = {"history": {"repos": {"a/x": {"status": "in", "pushed": "t1", **was}}}}
            with mock.patch.object(explainback, "load", return_value=mem), mock.patch.object(history, "_retry", return_value=view), \
                    mock.patch.object(history, "_clone", return_value=subprocess.CompletedProcess([], 0, b"", b"")), \
                    mock.patch.object(history, "learn_dir", return_value={"status": "in", "kinds": {}}) as ld:
                said = []
                history.learn_repos(["a/x"], wait=0, say=said.append)     # its folder is removed, as after a real read
            self.assertEqual(ld.called, read, said)

    def test_a_fork_and_its_parent_are_one_codebase_and_a_port_counts_once(self):
        from codelens.passes import history as H

        def repo(calls, rows):
            names = [f"added call {c}()" for c in calls]
            return {"fix": {"label": {"commits": {"moves": names, "rows": rows}, "moves": {}}}, "uses": {}, "other": {}}
        own = [f"own{i}()" for i in range(12)]
        row = lambda subject: [[], 1, [[0, 1]], subject, ""]
        inn = {"x/parent": repo(own + ["a()", "b()"], [row("patch 9.1.0001: use-after-free in the window list")]),
               "y/fork": repo(own + ["c()"], [row("vim-patch:9.1.0001: use-after-free in the window list"),
                                               row("Fix a crash when the list is empty")]),
               "z/other": repo([f"z{i}()" for i in range(30)] + own[:1], [row("Fix a crash when the list is empty")])}
        self.assertEqual(H.families(inn), [["x/parent", "y/fork"], ["z/other"]])   # 11 calls theirs alone; one all three make
        per = H._codebases(inn, lambda syms, sub: [sub[0]])
        self.assertEqual([len(u[2]) for u in per], [2, 1])                         # the port is one fix; another codebase's own
        inn["y/fork"] = repo(own[:9] + ["c()"], inn["y/fork"]["fix"]["label"]["commits"]["rows"])
        self.assertEqual(len(H.families(inn)), 3)                                  # fewer than ten shared: two codebases

    def test_a_cause_names_no_symptom_and_stale_only_what_is_seen(self):
        from codelens.passes.history import fix_words, subject_symptoms
        for s in ("Fix race in the event loop", "Avoid race condition in the backend", "Fix off-by-one in the length encoding"):
            self.assertEqual(subject_symptoms(s), [], s)                     # a cause: what the user saw is not said
            self.assertTrue(fix_words(s), s)                                 # but it was a fix
        self.assertEqual(subject_symptoms("fix: race causing a crash on close"), ["fails"])   # the result, where it is said
        self.assertFalse(fix_words("fix flaky test caused by a race"))
        for s in ("stop stale effects on unmount", "cancel stale timers", "ignore stale frame callback IDs"):
            self.assertEqual(subject_symptoms(s), [], s)                     # code that went stale
        for s in ("answer a new question from stale rows", "don't let a stale cache mask the layout", "fix stale read index",
                  "the list shows outdated prices", "keep the totals in sync, not out of sync"):
            self.assertEqual(subject_symptoms(s), ["wrong"], s)              # what someone sees or reads

    def test_duplicate_code_wrong_types_and_thrown_mismatches_name_no_symptom(self):
        from codelens.passes.history import subject_symptoms
        for s in ("remove duplicate createRequire in optimizer", "avoid duplicate onScopeDispose registrations",
                  "fixing wrong link", "fix: wrong types during rebase", "Fix wrong error message in loadKeyValueOperations",
                  "fix incorrect stream ID comparison", "raise ValueError for mismatched-length arithmetic",
                  "fix(hydration): continue from the node after a static vnode mismatch", "type promotion mismatch"):
            self.assertNotIn("wrong", subject_symptoms(s), s)
        for s in ("stop each row rendering twice", "the reminder email was sent twice", "BUG: idxmin returned wrong results",
                  "fix: wrong types and wrong results in idxmin", "DataFrame.unstack mislabels columns",
                  "tsdb: fix unit mismatch in retention duration"):
            self.assertEqual(subject_symptoms(s), ["wrong"], s)
        for s in ("Fix use-after-free in handleClientsBlockedOnKey", "Fix NULL deref in usUntilEarliestTimer", "prevent stack overflow on malformed headers"):
            self.assertEqual(subject_symptoms(s), ["fails"], s)              # a memory error is a crash
        self.assertEqual(subject_symptoms("Avoid leak in PemReader on OutOfDirectMemoryError"), ["leaks"])   # an error's name: no crash

    def test_error_fail_lag_cost_timeout_and_slow_count_only_what_someone_ran_into(self):
        from codelens.passes.history import subject_symptoms
        none = ("fix: make error symbols non enumerable", "fix(server): load errors were missing the module id",
                "fix: stream error timings", "fix(worker): add hub.reset() to synloop on connection error",
                "views admin keeps cached data on a failed refetch", "fix: retry failed reads in the current batch",
                "Quic: Correctly handle SSL_CTX_new failures", "once watcher should stop when its callback throws",
                "Fix consumer group lag after XTRIM", "show the latest value early at the cost of one more read",
                "count every read a halved chunk costs", "raise the radius cap to 500 mi", "export counts, not the first 500",
                "destroy socket when negotiation times out", "Add missing timeout=... to the top-level stream() function",
                "fix: honor slow animations on the CSS transition paths", "Exercise slow initial files independently",
                "Keep simple powers tight across line breaks", "Update broken pipe handling", "Breaking up complexity of the main file",
                "runtime: use Park::Error: Debug for better panic messages", "Add aiofastnet to speedups extra",
                "fix(compat): don't leak listeners into $props", "comparisons leak pyarrow errors for unconvertible operands",
                "stop leaking raw provider errors to users", "sync: revert `Box::leak` usage", "Fix log leaking broker credentials",
                "Avoid leak presence detector in leak profile", "remove experimentalDts to prevent solid-js type leak")
        for s in none:
            self.assertEqual(subject_symptoms(s), [], s)
        for s, want in (("fix: avoid recursion error when tagging circular references", ["fails"]),
                        ("fix: don't error on {type} in declaration tags", ["fails"]),
                        ("BUG: Fix DatetimeIndex.snap() raising error when no argument passed", ["fails"]),
                        ("Fix file uploads failing with HTTP 422 on 307/308 redirects", ["fails"]),
                        ("FIX estimator_html_repr fails on Windows locales", ["fails"]),
                        ("fix: don't throw when server-rendering a svelte:element", ["fails"]),
                        ("the settings page returned a 500 on an empty profile", ["fails"]),
                        ("Fix the broken celery upgrade settings command", ["fails"]), ("rt: fix panic in task abort", ["fails"]),
                        ("OpenSSL: Don't leak OpenSslKeyManagerProvider on exception", ["leaks"]),
                        ("Fix possible fd leak when fcntl fails", ["leaks"]),
                        ("xdsclient: fix LRS stream leaks when errors are encountered", ["leaks"]),
                        ("Fix fd leak causing deleted files to remain open and eat disk space", ["leaks"]),
                        ("Fix memory leak in exception handling", ["leaks"]),
                        ("fix(xhr): avoid main-thread jank from cookie reads", ["slow"]),
                        ("Fix slow RDB compression of small values", ["slow"]), ("Cache the context as load_verify_locations() is slow", ["slow"]),
                        ("drop the session-wide tool list; it cost 20% more", ["cost"]),
                        ("fix(http): honor timeout during connect without redirects", ["hangs"]),
                        ("add a timeout to pool acquisition to prevent indefinite blocking", ["hangs"])):
            self.assertEqual(subject_symptoms(s), want, s)

    def test_a_link_counts_when_it_holds_in_two_repositories(self):
        from codelens.passes.history import moves_for, rebuild
        one = {"repos": {"a/x": moves_repo("a")}}
        rebuild(one)
        self.assertNotIn("hangs", one["move_links"])                   # one repository's habit: not even kept for review
        self.assertEqual(moves_for({"history": one}, ["hangs"]), [])
        many = {"repos": {k: moves_repo(k[0]) for k in ("a/x", "b/x", "c/x")}}
        rebuild(many)
        link = many["move_links"]["hangs"]["added option timeout to get()"]
        self.assertTrue(link["ok"])
        self.assertEqual((link["up"], link["down"], link["k"], link["n"]), (3, 0, 600, 2400))
        self.assertGreater(link["zc"], 3)                              # far above its spread with symptoms shuffled
        sh = many["move_links"]["~shuffled"]
        self.assertEqual((sh["rounds"], sh["runs"], sh["chance"], sh["used"]), (40, 10, 0, 2))   # and luck passes none
        again = many["move_links"]
        rebuild(many)
        self.assertIs(many["move_links"], again)                       # unchanged repositories: the test is not run again
        self.assertTrue(many["move_links"]["fails"]["added guard"]["ok"])
        got = moves_for({"history": many}, ["hangs"])
        self.assertEqual([(x["move"], x["for"], x["repos"], x["of"]) for x in got], [("added option timeout to get()", "hangs", 3, 3)])
        self.assertNotIn("added function", str(many["move_links"]))
        self.assertFalse(many["moves"]["added guard"]["ok"])     # tidy-ups add guards as often: no fix shape, only a link

    def test_a_cause_is_read_from_what_a_fix_says_and_linked_to_what_its_fixes_did(self):
        from codelens.passes.history import causes_of, moves_for, rebuild
        for s, ev, want in (("Fix null pointer dereference in the reply parser", "", ["null"]),
                            ("Fix data race in the dropped-targets counter", "", ["race"]),
                            ("incrRefCount off-by-one error", "", ["off by one"]),
                            ("Guard against out-of-bounds reads when parsing the hello", "", ["bounds"]),
                            ("Fix signed integer overflow in the timeout sum", "", ["overflow"]),
                            ("fix: normalize parsed protocols to lowercase", "", ["case"]),
                            ("Fix crash in the reader", "The reply was freed and then read again, a use-after-free.", ["use after free"]),
                            ("Fix grid overflow bleeding into the inspector", "", []),          # a layout's overflow
                            ("Fix admin page scroll with an overflow-y-auto container", "", []),
                            ("Fix HTTP/3 decoding of frames", "", []),                         # a protocol's frames, not text
                            ("Fix error message for the read command with wrong parameter", "", []),   # the caller's input
                            ("fix: don't revert source to UNINITIALIZED state", "", []),       # a state's name
                            ("Fix unchecked cast", "A cast past the range is undefined behaviour.", []),
                            ("docs: explain the race in the scheduler", "", [])):
            self.assertEqual(causes_of(s, ev), want, s)

        def repo(name, n=200):        # null fixes add null checks; other fixes and tidy-ups add guards
            rows = [{**row(f"{name}n{i}", "fix", "fix", "fix", moves=["added null check"]), "subject": f"Fix null pointer in reader {i}"} for i in range(n)]
            rows += [{**row(f"{name}f{i}", "fix", "fix", "fix", moves=["added guard"]), "subject": f"Fix the reader {i}"} for i in range(n)]
            rows += [row(f"{name}o{i}", "refine", "refine", "change", moves=["added guard"]) for i in range(n)]
            return rep(name, rows)
        h = {"repos": {k: repo(k[0]) for k in ("a/x", "b/x", "c/x")}}
        rebuild(h)
        link = h["cause_links"]["null"]["added null check"]
        self.assertTrue(link["ok"])
        self.assertEqual((link["up"], link["down"]), (3, 0))
        self.assertEqual(h["cause_links"]["~shuffled"]["chance"], 0)
        got = moves_for({"history": h}, [], causes=["null"])
        self.assertEqual([(x["move"], x["for"], x["repos"]) for x in got], [("added null check", "a null value", 3)])
        self.assertEqual(moves_for({"history": h}, [], causes=["race"]), [])      # no link learned for it

    def test_a_link_from_few_functions_or_luck_is_not_used(self):
        from codelens.passes.history import rebuild
        few = {"repos": {k: moves_repo(k[0], n=3) for k in ("a/x", "b/x", "c/x")}}
        rebuild(few)                                                  # 3 fixes a repository: too few functions to vote
        link = ((few["move_links"].get("hangs") or {}).get("added option timeout to get()") or {})
        self.assertFalse(link.get("ok", False))

    def test_a_link_within_one_repository_holds_in_both_halves(self):
        from codelens.passes.history import moves_for, rebuild

        def repo(name, newer_only=False, n=60):          # newest first: the first half of the rows is the newer half
            rows = []
            for i in range(n):
                t = not newer_only or i < n // 2
                rows += [row(f"{name}h{i}", "fix", "fix", "fix", ["timeout"], ["hangs"], moves=["added option timeout to get()"] if t else ["added await"]),
                         row(f"{name}f{i}", "fix", "fix", "fix", ["loading"], ["fails"], moves=["added guard"]),
                         row(f"{name}o{i}", "refine", "refine", "change", moves=["added guard"])]
            return rep(name, rows)
        h = {"repos": {"a/x": repo("a"), "b/x": repo("b", newer_only=True)}}
        rebuild(h)
        self.assertIn("added option timeout to get()", h["era_links"]["a/x"]["hangs"])       # in both halves of a/x
        self.assertNotIn("hangs", h["era_links"].get("b/x", {}))                              # only lately in b/x: not yet a habit
        self.assertIn("added guard", h["era_links"]["b/x"]["fails"])                         # its guard for fails held in both halves
        self.assertEqual(h["era_links"]["~shuffled"]["repos"], 2)
        got = moves_for({"history": h}, ["hangs"], repo="a/x")      # it held across repositories too: shown once, as that
        self.assertEqual([(x["move"], x["scope"]) for x in got], [("added option timeout to get()", "all")])
        own = {"history": {"era_links": h["era_links"]}}             # held only within a/x: shown for a/x alone
        self.assertEqual([(x["move"], x["scope"]) for x in moves_for(own, ["hangs"], repo="a/x")], [("added option timeout to get()", "repo")])
        self.assertEqual(moves_for(own, ["hangs"], repo="b/x"), [])

    def test_a_removal_is_shown_only_where_the_code_has_the_name(self):
        import tempfile
        from pathlib import Path
        from codelens.passes.ask import general_moves

        def link(up):
            return {"ok": True, "up": up, "down": 0, "of": up, "k": 20, "n": 400, "lift": 3.0, "zc": 4.0}
        d = {"history": {"move_links": {"slow": {"removed loop": link(9), "removed call len()": link(4), "removed option dtype": link(2)}}}}

        class P:
            def __init__(self, root):
                self.root, self.kept = Path(root), {}

            def once(self, key, make):
                return self.kept.setdefault(key, make())
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "a.ts").write_text("export function total(xs) { let t = 0; for (const x of xs) t += x.length; return t }\n")
            (Path(root) / "b.py").write_text("def total(xs):\n    return len(xs)\n")
            ts = general_moves(P(root), d, {"symptoms": ["slow"], "read": ["a.ts"], "fixed": []})
            self.assertEqual([m["move"] for m in ts], ["removed loop"])                         # no len() in TypeScript to remove
            both = general_moves(P(root), d, {"symptoms": ["slow"], "read": ["a.ts", "b.py"], "fixed": []})
            self.assertEqual([m["move"] for m in both], ["removed loop", "removed call len()"])  # dtype is nowhere

    def test_a_subject_names_a_symptom_only_where_it_went_wrong_at_run_time(self):
        from codelens.passes.history import subject_symptoms as sy
        cases = {
            "perf: avoid unnecessary clone": ["slow"],
            "fix(fetch): hangs on a stream response": ["hangs"],
            "fix: prevent infinite loop when HMRing a component": ["hangs"],
            "promise never resolves when aborted": ["hangs"],
            "rt: fix panic in task abort": ["fails"],
            "fix: search filters were not working": ["fails"],
            "BUG: Fix DatetimeIndex.snap() raising error when no argument passed": ["fails"],
            "QUIC: Don't throw NullPointerException from close": ["fails"],
            "fix(list): stop each row rendering twice": ["wrong"],
            "Fix event-loop freeze in the tokenizer": ["hangs"],
            # not about the program at run time, or an error it now gives on purpose
            "Fix race in http2 test": [], "fix flaky test caused by a race": [], "docs: fix broken link": [],
            "github: update stale bot to github actions": [], "mark wpt as failing": [],
            "fix(1270): throw descriptive error when opts dispatcher passed instance methods": [],
            "xds: Fail Serve() if called after Stop()": [], "transport: fix log spam from handshake errors": [],
            "fix(settings): surface real save error in toast": [], "Settings: freeze the theme codes while editing": [],
            "Add missing timeout to the stream function": [], "Correctly encode result even if no timeout is used": [],
            "stats: added client api latency metrics": [], "fix: break instead of return": [],
        }
        for subject, want in cases.items():
            self.assertEqual(sy(subject), want, subject)

    def test_benchmarks_and_examples_make_no_moves(self):
        from codelens.passes.moves import SHOWCASE
        for f in ["asv_bench/benchmarks/frame_methods.py", "crates/ruff_benchmark/src/lib.rs", "microbench/src/main/java/A.java",
                  "codec/src/main/java/FooBenchmark.java", "benchmark/http.js", "examples/react/basic/src/index.tsx"]:
            self.assertTrue(SHOWCASE.search(f), f)
        for f in ["src/workbench/a.ts", "pandas/core/frame.py", "tokio/src/runtime/task.rs", "packages/svelte/src/index.js"]:
            self.assertFalse(SHOWCASE.search(f), f)

    def test_rows_keep_their_subject_and_are_counted_under_todays_labels(self):
        from codelens.passes import history as h
        c = h._compact([{"subject": "fix: request hangs on retry", "symptoms": ["wrong"], "funcs": 3, "moves": {"added timeout": 2}},
                        {"subject": "fix: crash on empty body", "symptoms": [], "funcs": 2, "moves": {"added timeout": 1}}])
        self.assertEqual([len(x) for x in c["rows"]], [5, 5])
        r = {"fix": {"label": {"commits": c}}, "uses": {}}
        self.assertEqual([x[0] for x in h._fix_rows(r)], [["hangs"], ["fails"]])
        c["rows"][1][3] = "Fix header parsing"                                  # the subject names nothing: the body is read
        c["rows"][1][4] = "The parser returned the wrong value when the header had a trailing space."
        self.assertEqual([x[0] for x in h._fix_rows(r)], [["hangs"], []])      # nothing trusted from bodies yet
        from codelens.passes import bodies
        with mock.patch.object(bodies, "TRUSTED", ("wrong",)):                 # once a labeler is: counted again, no re-read
            self.assertEqual([x[0] for x in h._fix_rows(r)], [["hangs"], ["wrong"]])
            c["rows"][1][4] = "The request fails when the header has a trailing space."   # only what is trusted
            self.assertEqual([x[0] for x in h._fix_rows(r)], [["hangs"], []])
        c["rows"] = [x[:3] for x in c["rows"]]   # read before subjects were kept: its own labels stand
        self.assertEqual([x[0] for x in h._fix_rows(r)], [["wrong"], []])

    def test_a_body_says_what_went_wrong_where_the_subject_does_not(self):
        from codelens.passes import bodies
        from codelens.passes.bodies import body_symptoms, evidence
        self.assertEqual(bodies.TRUSTED, ())                                        # read and kept, not yet counted
        patcher = mock.patch.object(bodies, "TRUSTED", ("wrong",))
        patcher.start()
        self.addCleanup(patcher.stop)
        netty = ("Motivation:\n\nWhen the header had a trailing space the parser returned the wrong value.\n\nModifications:\n\n"
                 "- the result was wrong before; trim the header first\n\nResult:\n\nFixes #123\n\nSigned-off-by: A Person <a@example.com>")
        ev = evidence(netty)
        self.assertNotIn("Modifications", ev)
        self.assertNotIn("Signed-off-by", ev)
        self.assertEqual(body_symptoms(ev, "Fix header parsing"), ["wrong"])
        for subject in ("docs: fix header parsing", "Fixes a javadoc for the header parser", "Fix HeaderParserTest"):
            self.assertEqual(body_symptoms(ev, subject), [], subject)                # not the program: the body is not read
        for body in ("The new test returns the wrong value without the fix.",       # a test's verdict
                     "Does it return the wrong value here?",                          # a question
                     "```\nassert parse(h) == wrong\n```"):                           # code
            self.assertEqual(body_symptoms(evidence(body), "Fix header parsing"), [], body)

    def test_a_body_adds_a_symptom_only_by_the_words_trusted_for_it(self):
        from codelens.passes.bodies import body_symptoms
        for body, want in (("The worker crashed with a segfault when the queue was empty.", ["fails"]),
                           ("A late zlib error could become an uncaught exception.", ["fails"]),
                           ("The caller's promise hung forever.", ["hangs"]), ("Two boots at once deadlock on the lock.", ["hangs"]),
                           ("Every chunk was counted twice.", ["wrong"]), ("The next frame is lost silently.", ["wrong"]),
                           ("Serialization got faster too.", []),                    # a side remark, not what went wrong
                           ("This also improves performance in such situations.", []),
                           ("The handler called the wrong method for the reader index.", []),   # a cause
                           ("It fixes a race condition on stream.read.", []), ("The status leaked pool membership.", []),
                           ("The request fails when the header has a trailing space.", [])):   # "fails" is not trusted
            self.assertEqual(body_symptoms(body, "Fix header parsing"), want, body)

    def test_a_move_every_fix_makes_is_no_link(self):
        from codelens.passes.history import rebuild
        h = {"repos": {k: moves_repo(k[0], timeout_in_fails=200) for k in ("a/x", "b/x", "c/x")}}
        rebuild(h)
        self.assertFalse(((h["move_links"].get("hangs") or {}).get("added option timeout to get()") or {}).get("ok", False))


    def test_a_fix_is_guessed_from_words_only_where_it_fixed_the_program(self):
        from codelens.passes.history import guess_of
        fixes = ["rt: fix panic when a task is aborted twice (#123)", "Fix race in the event loop", "a drag no longer resets the map",
                 "handle empty address lists correctly", "Don't leak pool slots on an unrelated error", "Speed up base64 encoding"]
        not_fixes = ["xds: Fix TestClientBackoffAfterRecvError (#3815)", "binarylog: fix racy TestClientCancel", "Fix typos (#12336)",
                     "net: fix docs for recv_buffer_size", "Fix deprecated circleci image", "Fix compilation on Mac OS",
                     "Update to log4j 2.15.0 to fix security issue", "[ty] Revert the intersection optimization",
                     "Report cost tiers with soft caps", "benchmark: fix segfault in benchmark code"]
        self.assertEqual([s for s in fixes if guess_of(s) != "fix"], [])
        self.assertEqual([s for s in not_fixes if guess_of(s) == "fix"], [])

    def test_a_history_labelled_only_with_chores_does_not_veto_its_fix_guesses(self):
        from codelens.passes.history import trusted
        pool = {"fix": [88, 100], "feature": [0, 0]}
        self.assertTrue(trusted({"guesses": {"fix": [0, 11]}, "labels": {"refine": 40}}, pool)["fix"][0])     # chores only: the pool decides
        self.assertFalse(trusted({"guesses": {"fix": [11, 11]}, "labels": {"fix": 40}}, {"fix": [1, 100]})["fix"][0])  # fixes only: so does it
        self.assertFalse(trusted({"guesses": {"fix": [2, 11]}, "labels": {"fix": 30, "refine": 40}}, pool)["fix"][0])  # its own labels say no

    def test_c_files_are_code_and_functions_returning_pointers_are_read(self):
        from codelens.passes.history import CODE
        from codelens.passes.moves import functions, grammar, per_function
        self.assertTrue(CODE.search("src/t_list.c") and CODE.search("src/server.h"))
        if grammar(".c") is None:
            self.skipTest("tree_sitter_c is not installed")
        a = b"static char *dup(const char *s) { return strdup(s); }\nvoid **grow(void **p, int n) { return realloc(p, n); }\n"
        b = b"static char *dup(const char *s) { if (!s) return NULL; return strdup(s); }\nvoid **grow(void **p, int n) { return realloc(p, n); }\n"
        self.assertLessEqual({"dup", "grow"}, set(functions(a, ".c")))
        self.assertIn("added null check", per_function(a, b, ".c")[0])


if __name__ == "__main__":
    unittest.main()
