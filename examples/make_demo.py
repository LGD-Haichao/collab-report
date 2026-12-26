"""Regenerate the example reports from the synthetic test repository."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from collab_report.analytics import analyze_commits
from collab_report.gitlog import build_report
from collab_report.github import RepoStats, UserStats
from collab_report.render import to_csv, to_html, to_json, to_markdown
from tests.git_fixture import sample_repo


def main() -> int:
    with sample_repo() as repo:
        report = build_report(repo.path)
    report.analytics = analyze_commits(report.commits)
    report.github = RepoStats(
        owner="example",
        repo="sample-repo",
        fetched_at="2024-02-06T00:00:00+00:00",
        open_pull_requests=1,
        merged_pull_requests=1,
        reviews_submitted=2,
        issues_opened=1,
        users=[
            UserStats(
                login="alice",
                pull_requests_opened=1,
                pull_requests_merged=1,
                reviews_submitted=1,
                approvals=1,
            ),
            UserStats(
                login="bob",
                pull_requests_opened=1,
                reviews_submitted=1,
                issues_opened=1,
            ),
        ],
        warnings=["Synthetic example data; no GitHub request was made."],
    )

    output_dir = Path(__file__).resolve().parent
    (output_dir / "sample-report.md").write_text(
        to_markdown(report), encoding="utf-8"
    )
    (output_dir / "sample-report.html").write_text(
        to_html(report), encoding="utf-8"
    )
    (output_dir / "sample-report.json").write_text(
        to_json(report), encoding="utf-8"
    )
    (output_dir / "sample-report.csv").write_text(
        to_csv(report), encoding="utf-8"
    )
    print(f"Wrote example reports to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
