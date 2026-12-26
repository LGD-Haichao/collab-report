"""Aggregate commit activity into deterministic report sections."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Sequence

from .gitlog import Commit


@dataclass
class DirectoryStat:
    path: str
    commits: int = 0
    insertions: int = 0
    deletions: int = 0
    authors: set[str] = field(default_factory=set)


@dataclass
class CommitTypeStat:
    commit_type: str
    commits: int = 0
    insertions: int = 0
    deletions: int = 0


@dataclass
class MonthlyStat:
    month: str
    commits: int = 0
    authors: set[str] = field(default_factory=set)
    insertions: int = 0
    deletions: int = 0


@dataclass
class FileStat:
    path: str
    commits: int = 0
    insertions: int = 0
    deletions: int = 0
    authors: set[str] = field(default_factory=set)
    last_touched: str = ""


@dataclass
class CoChangeStat:
    file_a: str
    file_b: str
    commits: int = 0


@dataclass
class Analytics:
    directories: list[DirectoryStat] = field(default_factory=list)
    commit_types: list[CommitTypeStat] = field(default_factory=list)
    monthly: list[MonthlyStat] = field(default_factory=list)
    hotspots: list[FileStat] = field(default_factory=list)
    co_changes: list[CoChangeStat] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


MAX_CO_CHANGE_FILES = 200


_COMMIT_TYPE_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(?:\([^)]+\))?!?:"
)


def _commit_type(subject: str) -> str:
    match = _COMMIT_TYPE_RE.match(subject)
    return match.group(1) if match else "other"


def _directory(path: str) -> str:
    normalized = path.replace("\\", "/")
    if "/" not in normalized:
        return "(root)"
    return normalized.partition("/")[0] or "(root)"


def _author(commit: Commit) -> str:
    return commit.author_email or commit.author_name


def _touched_files(commit: Commit) -> list[str]:
    """Return each changed path once, including binary-only entries."""

    paths = (*commit.files, *commit.binary_files, *commit.file_changes)
    return list(dict.fromkeys(path for path in paths if path))


def _file_lines(
    commit: Commit,
    path: str,
    binary_files: set[str],
) -> tuple[int, int]:
    change = commit.file_changes.get(path)
    if change is not None:
        if change.binary or path in binary_files:
            return 0, 0
        return change.insertions, change.deletions
    if path in binary_files:
        return 0, 0
    return commit.insertions, commit.deletions


def analyze_commits(
    commits: Sequence[Commit],
    *,
    top: int = 10,
    co_change_limit: int = 10,
) -> Analytics:
    """Build directory, type, monthly, file, and co-change statistics.

    When per-file numstat is available, its line counts are summed into the
    directory and file statistics. Manually constructed commits without that
    detail fall back to the commit totals for each touched non-binary file.
    Binary files keep their commit and author activity but contribute no lines.
    """

    directories: dict[str, DirectoryStat] = {}
    commit_types: dict[str, CommitTypeStat] = {}
    monthly: dict[str, MonthlyStat] = {}
    files: dict[str, FileStat] = {}
    co_change_counts: dict[tuple[str, str], int] = {}
    warnings: list[str] = []

    for commit in commits:
        author = _author(commit)
        touched_files = _touched_files(commit)
        binary_files = set(commit.binary_files)
        file_lines = {
            path: _file_lines(commit, path, binary_files) for path in touched_files
        }

        commit_type = _commit_type(commit.subject)
        type_stat = commit_types.setdefault(commit_type, CommitTypeStat(commit_type))
        type_stat.commits += 1
        type_stat.insertions += commit.insertions
        type_stat.deletions += commit.deletions

        month = commit.date[:7]
        month_stat = monthly.setdefault(month, MonthlyStat(month))
        month_stat.commits += 1
        month_stat.authors.add(author)
        month_stat.insertions += commit.insertions
        month_stat.deletions += commit.deletions

        touched_directories = {_directory(path) for path in touched_files}
        directory_lines: dict[str, list[int]] = {}
        for path in touched_files:
            directory = _directory(path)
            totals = directory_lines.setdefault(directory, [0, 0])
            totals[0] += file_lines[path][0]
            totals[1] += file_lines[path][1]
        for directory in touched_directories:
            directory_stat = directories.setdefault(directory, DirectoryStat(directory))
            directory_stat.commits += 1
            directory_stat.authors.add(author)
            directory_stat.insertions += directory_lines[directory][0]
            directory_stat.deletions += directory_lines[directory][1]

        for path in touched_files:
            file_stat = files.setdefault(path, FileStat(path))
            file_stat.commits += 1
            file_stat.authors.add(author)
            file_stat.insertions += file_lines[path][0]
            file_stat.deletions += file_lines[path][1]
            if not file_stat.last_touched or commit.date > file_stat.last_touched:
                file_stat.last_touched = commit.date

        if len(touched_files) <= MAX_CO_CHANGE_FILES:
            for file_a, file_b in combinations(sorted(touched_files), 2):
                pair = (file_a, file_b)
                co_change_counts[pair] = co_change_counts.get(pair, 0) + 1
        else:
            warnings.append(
                f"Co-change analysis skipped commit {commit.sha[:12]} because it "
                f"touched {len(touched_files)} files (limit {MAX_CO_CHANGE_FILES})."
            )

    directory_stats = sorted(
        directories.values(),
        key=lambda stat: (-stat.commits, stat.path),
    )[: max(0, top)]
    type_stats = sorted(
        commit_types.values(),
        key=lambda stat: (-stat.commits, stat.commit_type),
    )
    monthly_stats = sorted(monthly.values(), key=lambda stat: stat.month)
    hotspot_stats = sorted(
        files.values(),
        key=lambda stat: (
            -stat.commits,
            -(stat.insertions + stat.deletions),
            stat.path,
        ),
    )[: max(0, top)]
    co_change_stats = [
        CoChangeStat(file_a, file_b, count)
        for (file_a, file_b), count in sorted(
            co_change_counts.items(),
            key=lambda item: (-item[1], item[0][0], item[0][1]),
        )[: max(0, co_change_limit)]
    ]

    return Analytics(
        directories=directory_stats,
        commit_types=type_stats,
        monthly=monthly_stats,
        hotspots=hotspot_stats,
        co_changes=co_change_stats,
        warnings=warnings,
    )
