"""History: commits are read as fixes, features or refinements, fix counts go to the memory file and order levers."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

GIT = shutil.which("git")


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
        run(r, "commit", "-qam", "fix report hang: give the read a time limit")
        body = "".join(f"def part{i}(x):\n    return x + {i}\n\n" for i in range(12))
        (r / "extra.py").write_text(body)
        run(r, "add", ".")
        run(r, "commit", "-qm", "Charts draw a second series")

    def tearDown(self):
        os.environ.pop("CODELENS_HOME", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_kinds_targets_and_levers(self):
        from codelens.passes.history import kind_of, mine_git
        rows = {r["subject"]: r for r in mine_git(self.root, 50)}
        fix = rows["fix report hang: give the read a time limit"]
        self.assertEqual(fix["kind"], "fix")
        self.assertIn("hangs", fix["symptoms"])
        self.assertIn("timeout", fix["lenses"])
        self.assertTrue(any(t.endswith("::load") for t in fix["targets"]))
        self.assertEqual(rows["Charts draw a second series"]["kind"], "feature")     # from the diff's shape
        self.assertEqual(kind_of("feat(ui): dark mode"), "feature")
        self.assertEqual(kind_of("refactor: split the router"), "refine")
        self.assertEqual(kind_of("admin: add a person by email"), "feature")
        self.assertEqual(kind_of("Charts: a drag no longer resets the map"), "fix")       # said as the behaviour now
        self.assertEqual(kind_of("Report cost tiers with soft caps"), "change")            # cost alone is not a fix

    def test_question_page_reads_few_and_marks_forms(self):
        from codelens.passes.explainback import load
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
        self.assertEqual(got[0]["subject"], "fix report hang: give the read a time limit")
        self.assertIn("timeout", got[0]["lenses"])                            # read whole once chosen
        self.assertEqual(hot(P(), ["report.py"]), [])                         # one fix is not a pattern yet
        bare = self.tmp / "bare.git"                                         # an organization's repositories are read as bare clones
        run(self.tmp, "clone", "-q", "--bare", str(self.root), str(bare))
        learn_dir(bare, "org/repo", 50, relative=False)
        d = load()
        self.assertIn("org/repo", d["history"]["repos"])
        from codelens.passes.explainback import shape
        f = "network|" + shape("return requests.get('http://y')")
        self.assertEqual(d["history"]["forms"].get(f), None)                 # `return x('')` is too plain to keep
        self.assertEqual(removed_by(d, "network", "return requests.get('http://y')"), 0)

    def test_learn_counts_once_and_orders_levers(self):
        from codelens.passes.explainback import load
        from codelens.passes.history import learn, prior
        learn([self.root], 50)
        learn([self.root], 50)                       # read again: replaced, never counted twice
        d = load()
        self.assertEqual(d["history"]["sym_lens"]["hangs"]["timeout"], 1)
        self.assertEqual(prior(d, ["hangs"], "timeout"), 1.0)               # one fix is too little to order anything
        many = {"history": {"sym_lens": {"hangs": {"timeout": 8, "loading": 10}, "fails": {"loading": 30, "errors": 10}}}}
        self.assertGreater(prior(many, ["hangs"], "timeout"), 2)            # particular to hangs
        self.assertLess(prior(many, ["hangs"], "loading"), 1)               # common everywhere, so not first

    def test_specific_forms(self):
        from codelens.passes.history import specific
        self.assertTrue(specific("swallow|x.catch(() => null)"))
        self.assertTrue(specific("swallow|except x x x:"))
        self.assertFalse(specific("errors|x('')"))
        self.assertFalse(specific("measure|await x(x=0, x=x(x), x=x)"))


if __name__ == "__main__":
    unittest.main()
