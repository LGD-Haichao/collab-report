"""Command line interface for Collab Report."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .analytics import analyze_commits
from .config import ConfigError, find_config, load_config
from .gitlog import DEFAULT_EXCLUDES, ReportError, build_report
from .github import GitHubError, fetch_github_stats
from .render import to_csv, to_html, to_json, to_markdown


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_CONFIG_FILENAMES = {"collab-report.json", ".collab-report.json"}


def _github_date_bound(value: Optional[str]) -> Optional[str]:
    if value and _ISO_DATE.match(value):
        day = value[:10]
        try:
            date.fromisoformat(day)
        except ValueError as exc:
            raise ValueError(f"invalid calendar date: {day}") from exc
        return day
    return None


def _git_date_bound(value: Optional[str], *, until: bool = False) -> Optional[str]:
    if value and len(value) == 10 and _ISO_DATE.fullmatch(value):
        suffix = "T23:59:59+00:00" if until else "T00:00:00+00:00"
        return value[:10] + suffix
    return value

def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="collab-report",
        description="Generate a collaboration report from Git history and optional GitHub data.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  collab-report . > report.md\n"
            "  collab-report . --format html -o report.html\n"
            "  collab-report . --github owner/repo --format json -o report.json\n"
            "  collab-report . --config collab-report.json --format csv -o report.csv\n"
        ),
    )
    parser.add_argument(
        "repo",
        nargs="?",
        default=".",
        help="Path to a Git repository (default: current directory).",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="JSON config path. By default collab-report.json is discovered near the repo.",
    )
    parser.add_argument(
        "--since",
        help="Git date filter. Pure YYYY-MM-DD covers the full UTC day; --github requires YYYY-MM-DD.",
    )
    parser.add_argument(
        "--until",
        help="Git date filter. Pure YYYY-MM-DD covers the full UTC day; --github requires YYYY-MM-DD.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "html", "json", "csv"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--output",
        "-o",
        metavar="PATH",
        help="Write the report to PATH instead of stdout. Use - for stdout.",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="Additional path glob to exclude. Can be repeated.",
    )
    parser.add_argument(
        "--no-default-excludes",
        action="store_true",
        help="Do not apply the built-in lockfile and build-output exclusions.",
    )
    parser.add_argument(
        "--include-merges",
        action="store_true",
        help="Include merge commits (excluded by default).",
    )
    parser.add_argument(
        "--github",
        metavar="OWNER/REPO",
        help="Fetch public pull requests, reviews, and issues from GitHub.",
    )
    parser.add_argument(
        "--no-github",
        action="store_true",
        help="Disable GitHub fetching even when the config names a repository.",
    )
    parser.add_argument(
        "--top",
        type=_positive_int,
        default=10,
        help="Maximum directories and file hotspots to show (default: 10).",
    )
    parser.add_argument(
        "--co-change-limit",
        type=_positive_int,
        default=10,
        help="Maximum co-change pairs to show (default: 10).",
    )
    parser.add_argument(
        "--max-pulls",
        type=_positive_int,
        help="Maximum GitHub pull requests to inspect (default: config value or 50).",
    )
    parser.add_argument(
        "--strict-github",
        action="store_true",
        help="Exit with an error instead of writing a partial report if GitHub fails or truncates results.",
    )
    parser.add_argument(
        "--redact-emails",
        action="store_true",
        help="Replace Git author email addresses with redacted display values.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo = Path(args.repo)
    try:
        github_since = _github_date_bound(args.since)
        github_until = _github_date_bound(args.until)
        git_since = _git_date_bound(args.since)
        git_until = _git_date_bound(args.until, until=True)
    except ValueError as exc:
        print(f"collab-report: error: {exc}", file=sys.stderr)
        return 2

    try:
        config_path = Path(args.config) if args.config else find_config(repo)
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"collab-report: config error: {exc}", file=sys.stderr)
        return 2

    if args.output and args.output != "-":
        output_path = Path(args.output)
        if output_path.name.casefold() in _CONFIG_FILENAMES or (
            config_path is not None
            and output_path.resolve() == config_path.resolve()
        ):
            print(
                "collab-report: error: output path would overwrite a configuration file",
                file=sys.stderr,
            )
            return 2

    excludes: list[str] = []
    if not args.no_default_excludes:
        excludes.extend(DEFAULT_EXCLUDES)
    excludes.extend(config.excludes)
    excludes.extend(args.exclude)
    excludes = list(dict.fromkeys(excludes))

    try:
        report = build_report(
            repo,
            since=git_since,
            until=git_until,
            include_merges=args.include_merges or config.include_merges,
            excludes=excludes,
            author_resolver=config.resolve_author,
        )
        report.since = args.since
        report.until = args.until
        report.redact_emails = args.redact_emails
        report.analytics = analyze_commits(
            report.commits,
            top=args.top,
            co_change_limit=args.co_change_limit,
        )
    except ReportError as exc:
        print(f"collab-report: error: {exc}", file=sys.stderr)
        return 2

    github_repo = None if args.no_github else (args.github or config.github_repo)
    if github_repo:
        if (args.since and github_since is None) or (
            args.until and github_until is None
        ):
            print(
                "collab-report: error: GitHub filtering requires YYYY-MM-DD "
                "date bounds; use --no-github for relative Git dates",
                file=sys.stderr,
            )
            return 2
        if github_repo.count("/") != 1 or not all(github_repo.split("/", 1)):
            print(
                "collab-report: error: --github must use OWNER/REPO format",
                file=sys.stderr,
            )
            return 2
        owner, repo_name = github_repo.split("/", 1)
        try:
            report.github = fetch_github_stats(
                owner,
                repo_name,
                token=config.github_token(),
                since=github_since,
                until=github_until,
                max_pulls=args.max_pulls or config.max_pulls,
            )
            if args.strict_github and report.github.warnings:
                print(
                    "collab-report: GitHub results are incomplete: "
                    + "; ".join(report.github.warnings),
                    file=sys.stderr,
                )
                return 3
        except GitHubError as exc:
            if args.strict_github:
                print(f"collab-report: GitHub error: {exc}", file=sys.stderr)
                return 3
            report.github_error = str(exc)

    if args.format == "html":
        text = to_html(report)
    elif args.format == "json":
        text = to_json(report)
    elif args.format == "csv":
        text = to_csv(report)
    else:
        text = to_markdown(report)

    if not text.endswith("\n"):
        text += "\n"

    if args.output and args.output != "-":
        path = Path(args.output)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            print(f"collab-report: error: could not write {path}: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote {path}", file=sys.stderr)
        return 0

    sys.stdout.write(text)
    return 0
