"""Shared helpers for CodeLens hermetic tests."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from codelens import project as cl_project
from codelens.project import Project


class TempProject:
    """Builds a temporary directory of files, analyses it with CodeLens, and cleans up."""

    def __init__(self, files: dict[str, str | bytes], name: str = "sample"):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel, content in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                p.write_bytes(content)
            else:
                p.write_text(content, encoding="utf-8", newline="\n")
        self.project = Project(str(self.root), self.root, name, str(self.root))
        self.project.analyse()
        cl_project._projects[self.project.id] = self.project

    def sid_of(self, name: str, path: str | None = None) -> str:
        matches = [
            s.id
            for s in self.project.linker.symbols.values()
            if s.name == name and (path is None or s.path == path)
        ]
        if not matches:
            raise LookupError(f"No symbol {name!r} (path={path!r})")
        return matches[0]

    def close(self):
        cl_project._projects.pop(self.project.id, None)
        self.tmp.cleanup()


def git_run(cwd: Path, *args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run git in a temporary repo without reading or altering global user git config."""
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "CodeLens Test",
        "GIT_AUTHOR_EMAIL": "test@codelens.invalid",
        "GIT_COMMITTER_NAME": "CodeLens Test",
        "GIT_COMMITTER_EMAIL": "test@codelens.invalid",
    }
    if env_extra:
        env.update(env_extra)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=True,
        creationflags=flags,
    )
