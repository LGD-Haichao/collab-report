"""Read a Git repository and build a contribution report."""

from __future__ import annotations

import fnmatch
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Sequence

if TYPE_CHECKING:
    from .analytics import Analytics
    from .github import RepoStats

FIELD_SEPARATOR = "\0"
GIT_FIELD_SEPARATOR = "%x00"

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
class FileChange:
    insertions: int = 0
    deletions: int = 0
    binary: bool = False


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
    file_changes: dict[str, FileChange] = field(default_factory=dict)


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
    canonical_name: str = ""
    canonical_names: dict[str, int] = field(default_factory=dict)

    @property
    def active_days(self) -> int:
        return len(self.dates)

    @property
    def files_changed(self) -> int:
        return len(self.files)

    @property
    def display_name(self) -> str:
        if self.canonical_name:
            return self.canonical_name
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
    commits: list[Commit] = field(default_factory=list)
    analytics: Optional["Analytics"] = None
    github: Optional["RepoStats"] = None
    github_error: Optional[str] = None
    redact_emails: bool = False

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


def _is_sha(token: str) -> bool:
    return re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", token) is not None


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
            f"--pretty=format:%H{GIT_FIELD_SEPARATOR}%an"
            f"{GIT_FIELD_SEPARATOR}%ae{GIT_FIELD_SEPARATOR}%as"
            f"{GIT_FIELD_SEPARATOR}%s{GIT_FIELD_SEPARATOR}"
        ),
        "--numstat",
        "-z",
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
    tokens = output.split(FIELD_SEPARATOR)
    index = 0
    while index < len(tokens):
        while index < len(tokens) and not tokens[index].strip():
            index += 1
        if index + 4 >= len(tokens) or not _is_sha(tokens[index].strip()):
            break

        sha, name, email, date, subject = tokens[index : index + 5]
        index += 5
        commit = Commit(
            sha=sha.strip(),
            author_name=name.strip(),
            author_email=email.strip().lower(),
            date=date.strip(),
            subject=subject,
        )

        while index < len(tokens):
            token = tokens[index]
            if _is_sha(token.strip()):
                break
            index += 1
            if token.startswith("\n"):
                token = token[1:]
            if not token:
                continue
            parts = token.split("\t", 2)
            if len(parts) != 3:
                continue
            additions, deletions, path = parts
            if not path:
                # With -z, a rename is emitted as an empty path followed by
                # the old and new NUL-terminated paths.
                if index + 1 >= len(tokens):
                    break
                path = tokens[index + 1]
                index += 2
            if not path or _is_excluded(path, excludes):
                continue
            if additions == "-" and deletions == "-":
                addition_count = 0
                deletion_count = 0
                is_binary = True
            else:
                try:
                    addition_count = int(additions)
                    deletion_count = int(deletions)
                except ValueError:
                    addition_count = 0
                    deletion_count = 0
                is_binary = False
            commit.files.append(path)
            if is_binary:
                commit.binary_files.append(path)
            commit.insertions += addition_count
            commit.deletions += deletion_count
            commit.file_changes[path] = FileChange(
                insertions=addition_count,
                deletions=deletion_count,
                binary=is_binary,
            )
        commits.append(commit)
    return commits


def build_report(
    repo: Path,
    *,
    since: Optional[str] = None,
    until: Optional[str] = None,
    include_merges: bool = False,
    excludes: Sequence[str] = DEFAULT_EXCLUDES,
    author_resolver: Optional[Callable[[str, str], tuple[str, str]]] = None,
) -> Report:
    commits = read_commits(
        repo,
        since=since,
        until=until,
        include_merges=include_merges,
        excludes=excludes,
    )

    buckets: dict[str, AuthorStats] = {}
    commit_keys: list[str] = []
    for commit in commits:
        if author_resolver is None:
            display_name = commit.author_name
            canonical_email = commit.author_email
        else:
            display_name, canonical_email = author_resolver(
                commit.author_name, commit.author_email
            )
        key = canonical_email.casefold() or display_name.casefold()
        stats = buckets.setdefault(
            key,
            AuthorStats(
                name=commit.author_name,
                email=canonical_email,
                canonical_name=display_name if author_resolver is not None else "",
            ),
        )
        commit_keys.append(key)
        stats.commits += 1
        stats.insertions += commit.insertions
        stats.deletions += commit.deletions
        stats.files.update(commit.files)
        stats.binary_files.update(commit.binary_files)
        stats.dates.add(commit.date)
        stats.names[commit.author_name] = stats.names.get(commit.author_name, 0) + 1
        stats.canonical_names[display_name] = (
            stats.canonical_names.get(display_name, 0) + 1
        )
        if not stats.first_commit or commit.date < stats.first_commit:
            stats.first_commit = commit.date
        if not stats.last_commit or commit.date > stats.last_commit:
            stats.last_commit = commit.date

    if author_resolver is not None:
        for stats in buckets.values():
            stats.canonical_name = max(
                stats.canonical_names.items(),
                key=lambda item: (item[1], item[0]),
            )[0]

    # AuthorStats keeps raw names for alias documentation. The commit stream
    # uses the final bucket identity so every analytics section agrees.
    for commit, key in zip(commits, commit_keys):
        stats = buckets[key]
        commit.author_name = stats.display_name
        commit.author_email = stats.email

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
        commits=commits,
    )
