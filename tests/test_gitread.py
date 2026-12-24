"""Tests for pure-Python .git reader (loose objects, packs/deltas, packed-refs, index, diffs, worktrees)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from codelens.passes.gitread import Repo, repo_of
from tests.helpers import TempProject, git_run


class GitReadTests(unittest.TestCase):
    def _init_repo(self) -> Path:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        git_run(root, "init")
        return root

    def _repo(self, root: Path) -> Repo:
        from codelens.passes.gitread import Folder
        return Repo(Folder(root))

    def test_loose_commits_branches_packed_objects_and_packed_refs(self):
        root = self._init_repo()
        base = "\n".join(f"line_{i} = {i}" for i in range(60)) + "\n"
        (root / "mod.py").write_text(base, encoding="utf-8", newline="\n")
        (root / "extra.py").write_text("VALUE = 1\n", encoding="utf-8", newline="\n")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "initial commit")

        # Edit across commits to exercise delta compression when repacked
        (root / "mod.py").write_text(base.replace("line_10 = 10", "line_10 = 999"), encoding="utf-8", newline="\n")
        (root / "added.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8", newline="\n")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "second change")
        git_run(root, "tag", "v0.1")

        # Parity before packing
        cli_log = git_run(root, "log", "--format=%H|%ad|%s", "--date=short").stdout.strip().splitlines()
        log_loose = self._repo(root).log(10)
        self.assertEqual([(c["sha"], c["date"], c["subject"]) for c in log_loose], [tuple(x.split("|")) for x in cli_log])

        diff_loose = self._repo(root).show("HEAD")
        self.assertIn("+line_10 = 999", diff_loose)
        self.assertIn("-line_10 = 10", diff_loose)
        self.assertIn("added.py", diff_loose)

        # Now pack objects (v2 pack/idx + deltas) AND pack refs
        git_run(root, "gc", "--prune=now")
        git_run(root, "pack-refs", "--all")

        packed = self._repo(root)
        log_packed = packed.log(10)
        self.assertEqual([(c["sha"], c["date"], c["subject"]) for c in log_packed], [tuple(x.split("|")) for x in cli_log])
        self.assertEqual(packed.show("HEAD"), diff_loose)
        self.assertIsNotNone(packed.ref("refs/tags/v0.1"))

    def test_working_diff_secrets_renames_and_binary(self):
        root = self._init_repo()
        (root / "old_name.py").write_text("def keep():\n    return 1\n\ndef drop():\n    return 2\n", encoding="utf-8", newline="\n")
        (root / "mod.py").write_text("x = 1\ny = 2\n", encoding="utf-8", newline="\n")
        (root / ".env").write_text("SECRET=old\n", encoding="utf-8", newline="\n")
        (root / "img.bin").write_bytes(b"\x00\x01\x02\x03")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "base")

        # Staged rename, working modification, staged binary update, secret edit
        git_run(root, "mv", "old_name.py", "new_name.py")
        (root / "mod.py").write_text("x = 1\ny = 42\n", encoding="utf-8", newline="\n")
        (root / ".env").write_text("SECRET=leaked\n", encoding="utf-8", newline="\n")
        (root / "img.bin").write_bytes(b"\x00\x01\xff\xfe")
        (root / "untracked_staged.py").write_text("z = 3\n", encoding="utf-8", newline="\n")
        git_run(root, "add", "untracked_staged.py", "img.bin")

        diff = self._repo(root).work_diff()
        self.assertIn("new_name.py", diff)
        self.assertIn("rename from old_name.py", diff)
        self.assertIn("+y = 42", diff)
        self.assertIn("+z = 3", diff)
        self.assertIn("Binary files", diff)
        self.assertNotIn("SECRET=leaked", diff)
        self.assertNotIn(".env", diff)

    def test_tree_filenames_with_digits_and_spaces_and_worktree(self):
        root = self._init_repo()
        (root / "100644 weird name.py").write_text("a = 1\n", encoding="utf-8", newline="\n")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "weird filename")
        git_run(root, "branch", "wt-branch")

        repo = self._repo(root)
        tree = repo.files(repo.commit(repo.ref())["tree"])
        self.assertIn("100644 weird name.py", tree)

        wt_parent = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(wt_parent, ignore_errors=True))
        wt = wt_parent / "tree1"
        git_run(root, "worktree", "add", str(wt), "wt-branch")
        self.assertTrue((wt / ".git").is_file())

        tp = TempProject.__new__(TempProject)
        from codelens import project as cl_project
        from codelens.project import Project
        p = Project(str(wt), wt, "wt", str(wt))
        p.analyse()
        cl_project._projects[p.id] = p
        self.addCleanup(lambda: cl_project._projects.pop(p.id, None))

        wt_repo = repo_of(p)
        self.assertIsNotNone(wt_repo)
        self.assertEqual(wt_repo.log(5)[0]["subject"], "weird filename")

    def test_change_from_git_refreshes_cached_refs_after_new_commit(self):
        from codelens import project as cl_project
        from codelens.passes.change import check as check_change
        from codelens.project import Project

        root = self._init_repo()
        (root / "app.py").write_text("def step():\n    return 1\n", encoding="utf-8", newline="\n")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "first commit")

        p = Project(str(root), root, "live", str(root))
        p.analyse()
        cl_project._projects[p.id] = p
        self.addCleanup(lambda: cl_project._projects.pop(p.id, None))

        first = check_change(p, {"git": "last"}, "")
        self.assertIn("first commit", first.get("message", ""))

        # New commit happens mid-session while Project keeps the same Repo instance cached
        (root / "app.py").write_text("def step():\n    return 99\n", encoding="utf-8", newline="\n")
        git_run(root, "add", ".")
        git_run(root, "commit", "-m", "second mid-session commit")

        second = check_change(p, {"git": "last"}, "")
        self.assertIn("second mid-session commit", second.get("message", ""))
        self.assertFalse(second.get("error"))


if __name__ == "__main__":
    unittest.main()
