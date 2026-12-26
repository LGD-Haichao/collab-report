"""Read a Git repository and build a contribution report."""

from __future__ import annotations

import fnmatch
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

RECORD_SEPARATOR = "\x1e"
FIELD_SEPARATOR = "\x1f"

# Generated files make line counts noisy and push the report toward whoever
# touched the dependency lockfile last. Exclude the usual suspects by default.
DEFAULT_EXCLUDES: tuple[str, ...] = (
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "*.lock",
    "*.min.js",
    "*.min.css",
    "*.map",
    "dist/*",
    "build/*",
    "vendor/*",
    "node_modules/*",
)


class ReportError(RuntimeError):
    """Raised when git is unavailable or the path is not a repository."""


@dataclass
class Commit:
    sha: str
    author_name: str
    author_email: str
    date: str
    subject: str
    insertions: int = 0
    deletions: int = 0
    files: list[str] = field(default_factory=list)
    binary_files: list[str] = field(default_factory=list)


@dataclass
class AuthorStats:
    name: str
    email: str
    commits: int = 0
    insertions: int = 0
    deletions: int = 0
    files: set[str] = field(default_factory=set)
    binary_files: set[str] = field(default_factory=set)
    dates: set[str] = field(default_factory=set)
    names: dict[str, int] = field(default_factory=dict)
    first_commit: str = ""
    last_commit: str = ""

    @property
    def active_days(self) -> int:
        return len(self.dates)

    @property
    def files_changed(self) -> int:
        return len(self.files)

    @property
    def display_name(self) -> str:
        if self.names:
            return max(self.names.items(), key=lambda item: item[1])[0] or self.email
        return self.email or "Unknown author"


@dataclass
class Report:
    repository: str
    since: Optional[str]
    until: Optional[str]
    generated_at: str
    commits_analyzed: int
    include_merges: bool
    excludes: list[str]
    authors: list[AuthorStats]
    first_commit: Optional[str]
    last_commit: Optional[str]

    @property
    def total_insertions(self) -> int:
        return sum(author.insertions for author in self.authors)

    @property
    def total_deletions(self) -> int:
        return sum(author.deletions for author in self.authors)

    @property
    def total_commits(self) -> int:
        return sum(author.commits for author in self.authors)


def _run_git(repo: Path, args: Sequence[str]) -> str:
    if shutil.which("git") is None:
        raise ReportError("git executable was not found on PATH")
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise ReportError(f"could not run git: {exc}") from exc
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip()
        raise ReportError(message or f"git exited with code {result.returncode}")
    return result.stdout


def _has_head(repo: Path) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return result.returncode == 0


def ensure_repository(repo: Path) -> None:
    if not repo.exists():
        raise ReportError(f"repository path does not exist: {repo}")
    if not repo.is_dir():
        raise ReportError(f"repository path is not a directory: {repo}")
    _run_git(repo, ["rev-parse", "--git-dir"])


def _parse_numstat(line: str) -> tuple[int, int, str, bool]:
    parts = line.split("\t", 2)
    if len(parts) != 3 or not parts[2]:
        return 0, 0, "", False
    additions, deletions, path = parts
    if additions == "-" and deletions == "-":
        return 0, 0, path, True
    try:
        return int(additions), int(deletions), path, False
    except ValueError:
        return 0, 0, path, False


def _is_excluded(path: str, patterns: Sequence[str]) -> bool:
    normalized = path.replace("\\", "/")
    return any(fnmatch.fnmatch(normalized, pattern) for pattern in patterns)


def read_commits(
    repo: Path,
    *,
    since: Optional[str] = None,
    until: Optional[str] = None,
    include_merges: bool = False,
    excludes: Sequence[str] = DEFAULT_EXCLUDES,
) -> list[Commit]:
    ensure_repository(repo)
    if not _has_head(repo):
        return []

    args = [
        "log",
        "--no-color",
        "--date=short",
        (
            f"--pretty=format:{RECORD_SEPARATOR}%H{FIELD_SEPARATOR}%an"
            f"{FIELD_SEPARATOR}%ae{FIELD_SEPARATOR}%as{FIELD_SEPARATOR}%s"
        ),
        "--numstat",
    ]
    if not include_merges:
        args.append("--no-merges")
    if since:
        args.append(f"--since={since}")
    if until:
        args.append(f"--until={until}")

    output = _run_git(repo, args)
    if not output.strip():
        return []

    commits: list[Commit] = []
    for raw in output.split(RECORD_SEPARATOR):
        raw = raw.lstrip("\n")
        if not raw.strip():
            continue
        lines = raw.splitlines()
        fields = lines[0].split(FIELD_SEPARATOR)
        if len(fields) < 5:
            continue
        sha, name, email, date, subject = fields[:5]
        commit = Commit(
            sha=sha.strip(),
            author_name=name.strip(),
            author_email=email.strip().lower(),
            date=date.strip(),
            subject=subject,
        )
        for line in lines[1:]:
            if not line.strip():
                continue
            additions, deletions, path, is_binary = _parse_numstat(line)
            if not path or _is_excluded(path, excludes):
                continue
            commit.files.append(path)
            if is_binary:
                commit.binary_files.append(path)
            commit.insertions += additions
            commit.deletions += deletions
        commits.append(commit)
    return commits


def build_report(
    repo: Path,
    *,
    since: Optional[str] = None,
    until: Optional[str] = None,
    include_merges: bool = False,
    excludes: Sequence[str] = DEFAULT_EXCLUDES,
) -> Report:
    commits = read_commits(
        repo,
        since=since,
        until=until,
        include_merges=include_merges,
        excludes=excludes,
    )

    buckets: dict[str, AuthorStats] = {}
    for commit in commits:
        key = commit.author_email or commit.author_name.casefold()
        stats = buckets.setdefault(
            key,
            AuthorStats(name=commit.author_name, email=commit.author_email),
        )
        stats.commits += 1
        stats.insertions += commit.insertions
        stats.deletions += commit.deletions
        stats.files.update(commit.files)
        stats.binary_files.update(commit.binary_files)
        stats.dates.add(commit.date)
        stats.names[commit.author_name] = stats.names.get(commit.author_name, 0) + 1
        if not stats.first_commit or commit.date < stats.first_commit:
            stats.first_commit = commit.date
        if not stats.last_commit or commit.date > stats.last_commit:
            stats.last_commit = commit.date

    authors = sorted(buckets.values(), key=lambda item: item.display_name.casefold())
    dates = [commit.date for commit in commits if commit.date]
    return Report(
        repository=repo.resolve().name or str(repo),
        since=since,
        until=until,
        generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        commits_analyzed=len(commits),
        include_merges=include_merges,
        excludes=list(excludes),
        authors=authors,
        first_commit=min(dates) if dates else None,
        last_commit=max(dates) if dates else None,
    )
