"""Small temporary Git repositories used by the test suite."""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator, Mapping, Union

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FileContent = Union[str, bytes]


class GitRepo:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self._run("init", "-q", "-b", "master")
        self._run("config", "core.autocrlf", "false")
        self._run("config", "commit.gpgsign", "false")

    def _run(self, *args: str, env: Mapping[str, str] | None = None) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=dict(env) if env is not None else None,
            check=False,
        )
        if result.returncode != 0:
            raise AssertionError(
                f"git {' '.join(args)} failed: {result.stderr or result.stdout}"
            )
        return result.stdout

    def write(self, name: str, content: FileContent) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    def _commit_env(
        self, name: str, email: str, date: str, time: str = "12:00:00"
    ) -> dict[str, str]:
        env = os.environ.copy()
        env.update(
            {
                "GIT_AUTHOR_NAME": name,
                "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": name,
                "GIT_COMMITTER_EMAIL": email,
                "GIT_AUTHOR_DATE": f"{date}T{time}+0000",
                "GIT_COMMITTER_DATE": f"{date}T{time}+0000",
            }
        )
        return env

    def commit(
        self,
        name: str,
        email: str,
        date: str,
        message: str,
        files: Mapping[str, FileContent],
        time: str = "12:00:00",
    ) -> None:
        for path, content in files.items():
            self.write(path, content)
        self._run("add", "-A")
        self._run(
            "commit",
            "-q",
            "-m",
            message,
            env=self._commit_env(name, email, date, time),
        )

    def merge(
        self,
        branch: str,
        name: str,
        email: str,
        date: str,
        message: str,
    ) -> None:
        self._run(
            "merge",
            "--no-ff",
            branch,
            "-m",
            message,
            env=self._commit_env(name, email, date),
        )

    def checkout(self, branch: str) -> None:
        self._run("checkout", "-q", branch)

    def branch(self, name: str) -> None:
        self._run("checkout", "-q", "-b", name)


@contextmanager
def sample_repo() -> Iterator[GitRepo]:
    with TemporaryDirectory() as tmp:
        repo = GitRepo(Path(tmp) / "sample-repo")
        repo.commit(
            "Alice",
            "alice@example.com",
            "2024-01-02",
            "feat: add app and lockfile",
            {
                "src/app.py": "line1\nline2\nline3\n",
                "package-lock.json": "lock1\nlock2\n",
            },
        )
        repo.commit(
            "Bob",
            "bob@example.com",
            "2024-01-10",
            "fix: update app",
            {
                "src/app.py": "line1\nline2\nline3\nline4\nline5\n",
                "README.md": "hello\n",
            },
        )
        repo.commit(
            "Alice",
            "alice@example.com",
            "2024-02-01",
            "docs: add util",
            {"src/util.py": "util1\nutil2\n"},
        )
        repo.commit(
            "Bob",
            "bob@example.com",
            "2024-02-05",
            "chore: add logo",
            {"logo.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"},
        )
        yield repo


@contextmanager
def empty_repo() -> Iterator[GitRepo]:
    with TemporaryDirectory() as tmp:
        yield GitRepo(Path(tmp))


@contextmanager
def merge_repo() -> Iterator[GitRepo]:
    with TemporaryDirectory() as tmp:
        repo = GitRepo(Path(tmp))
        repo.commit(
            "Alice",
            "alice@example.com",
            "2024-01-01",
            "Add app",
            {"app.txt": "one\n"},
        )
        repo.branch("feature")
        repo.commit(
            "Alice",
            "alice@example.com",
            "2024-01-02",
            "Change app on feature",
            {"app.txt": "one\ntwo\n"},
        )
        repo.checkout("master")
        repo.commit(
            "Bob",
            "bob@example.com",
            "2024-01-03",
            "Add notes",
            {"notes.txt": "note\n"},
        )
        repo.merge(
            "feature",
            "Bob",
            "bob@example.com",
            "2024-01-04",
            "Merge feature",
        )
        yield repo
