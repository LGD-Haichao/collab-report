"""Command line interface for Collab Report."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .gitlog import DEFAULT_EXCLUDES, ReportError, build_report
from .render import to_html, to_json, to_markdown


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="collab-report",
        description="Generate a readable contribution report from a Git repository.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  collab-report . > report.md\n"
            "  collab-report /path/to/repo --format html -o report.html\n"
            "  collab-report . --format json --exclude \"*.snap\"\n"
        ),
    )
    parser.add_argument(
        "repo",
        nargs="?",
        default=".",
        help="Path to a Git repository (default: current directory).",
    )
    parser.add_argument(
        "--since",
        help="Passed to git log --since (Git uses the commit date for this filter).",
    )
    parser.add_argument(
        "--until",
        help="Passed to git log --until (Git uses the commit date for this filter).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "html", "json"),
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
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    excludes: list[str] = []
    if not args.no_default_excludes:
        excludes.extend(DEFAULT_EXCLUDES)
    excludes.extend(args.exclude)
    excludes = list(dict.fromkeys(excludes))

    try:
        report = build_report(
            Path(args.repo),
            since=args.since,
            until=args.until,
            include_merges=args.include_merges,
            excludes=excludes,
        )
    except ReportError as exc:
        print(f"collab-report: error: {exc}", file=sys.stderr)
        return 2

    if args.format == "html":
        text = to_html(report)
    elif args.format == "json":
        text = to_json(report)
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
