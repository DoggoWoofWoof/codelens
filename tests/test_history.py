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

    def test_specific_forms(self):
        from codelens.passes.history import specific
        self.assertTrue(specific("swallow|x.catch(() => null)"))
        self.assertTrue(specific("swallow|except x x x:"))
        self.assertFalse(specific("errors|x('')"))
        self.assertFalse(specific("measure|await x(x=0, x=x(x), x=x)"))


def row(sha, kind, label=None, guess=None, lenses=(), symptoms=(), gone=(), roles=()):
    return {"sha": hashlib.sha1(sha.encode()).hexdigest(), "kind": kind, "label": label, "guess": guess or kind, "why": None,
            "lenses": {l: 1 for l in lenses}, "symptoms": list(symptoms), "gone": list(gone), "roles": list(roles)}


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


if __name__ == "__main__":
    unittest.main()
