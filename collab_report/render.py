"""Render a contribution report as Markdown, HTML, or JSON."""

from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Optional

from . import __version__
from .gitlog import AuthorStats, Report


def _fmt_int(value: int) -> str:
    return f"{value:,}"


def _created_display(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


def _share(commits: int, total: int) -> float:
    if not total:
        return 0.0
    return commits / total * 100.0


def _range_display(since: Optional[str], until: Optional[str]) -> str:
    if since and until:
        return f"{since} to {until}"
    if since:
        return f"since {since}"
    if until:
        return f"until {until}"
    return "all history"


def _md_code(value: str) -> str:
    text = str(value).replace("\n", " ")
    fence = "`"
    while fence in text:
        fence += "`"
    if text.startswith("`") or text.endswith("`"):
        return f"{fence} {text} {fence}"
    return f"{fence}{text}{fence}"


def _md_text(value: str) -> str:
    text = html.escape(str(value).replace("\n", " "), quote=False)
    return text.replace("|", "\\|")


def _md_author(author: AuthorStats) -> str:
    label = _md_text(author.display_name)
    if author.email:
        return f"{label} &lt;{_md_text(author.email)}&gt;"
    return label


def _notes(report: Report) -> list[str]:
    merge_note = (
        "Merge commits are included in this report."
        if report.include_merges
        else "Merge commits are excluded by default. Squash merges appear as one commit."
    )
    exclude_note = (
        "Lockfiles and build output are excluded by default: "
        + ", ".join(report.excludes)
        + "."
        if report.excludes
        else "No paths were excluded."
    )
    return [
        "Author identity comes from the Git author name and email. One person using several emails appears as several authors.",
        merge_note,
        exclude_note,
        "Binary files count as changed files but add zero line counts.",
        "This report describes activity. It does not grade people or replace code review, issue assignments, and design discussions.",
    ]


def to_markdown(report: Report) -> str:
    lines: list[str] = []
    lines.append("# Contribution Report")
    lines.append("")
    lines.append(f"- Repository: {_md_code(report.repository)}")
    lines.append(f"- Requested range: {_md_text(_range_display(report.since, report.until))}")
    lines.append(
        "- Author dates in report: "
        + (
            f"{_md_text(report.first_commit)} to {_md_text(report.last_commit)}"
            if report.first_commit and report.last_commit
            else "none"
        )
    )
    lines.append(f"- Generated: {_created_display(report.generated_at)}")
    lines.append(f"- Commits analyzed: {_fmt_int(report.commits_analyzed)}")
    lines.append(f"- Authors: {len(report.authors)}")
    lines.append(f"- Insertions: {_fmt_int(report.total_insertions)}")
    lines.append(f"- Deletions: {_fmt_int(report.total_deletions)}")
    lines.append(
        f"- Merge commits: {'included' if report.include_merges else 'excluded'}"
    )
    lines.append(
        "- Excluded patterns: "
        + (", ".join(_md_code(pattern) for pattern in report.excludes) if report.excludes else "none")
    )
    lines.append("")
    lines.append(
        "> **Read this first.** This report describes repository activity. Commit counts and line counts do not measure the value of a person's work. Authors are listed alphabetically; no ranking is implied. Use the report together with code review, issues, and task assignments."
    )
    lines.append("")

    if report.authors:
        lines.append(
            "| Author | Commits | Share | Insertions | Deletions | Files | Active days | First | Last |"
        )
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |")
        for author in report.authors:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_author(author),
                        _fmt_int(author.commits),
                        f"{_share(author.commits, report.total_commits):.1f}%",
                        _fmt_int(author.insertions),
                        _fmt_int(author.deletions),
                        _fmt_int(author.files_changed),
                        _fmt_int(author.active_days),
                        _md_text(author.first_commit),
                        _md_text(author.last_commit),
                    ]
                )
                + " |"
            )
        lines.append("")
        lines.append(
            "The table is sorted by author name. The Files column counts binary files; line counts do not."
        )
    else:
        lines.append("No commits were found in this range.")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    for note in _notes(report):
        lines.append(f"- {note}")
    lines.append("")
    lines.append(f"Generated by Collab Report {__version__}.")
    return "\n".join(lines).rstrip() + "\n"


def _html_author(author: AuthorStats) -> str:
    name = html.escape(author.display_name, quote=True)
    if author.email:
        email = html.escape(author.email, quote=True)
        return f"<strong>{name}</strong><br><span class=\"muted\">{email}</span>"
    return f"<strong>{name}</strong>"


def to_html(report: Report) -> str:
    title = f"Contribution Report - {report.repository}"
    metadata = [
        ("Repository", report.repository),
        ("Requested range", _range_display(report.since, report.until)),
        (
            "Author dates in report",
            (
                f"{report.first_commit} to {report.last_commit}"
                if report.first_commit and report.last_commit
                else "none"
            ),
        ),
        ("Generated", _created_display(report.generated_at)),
        ("Commits analyzed", _fmt_int(report.commits_analyzed)),
        ("Authors", str(len(report.authors))),
        ("Insertions", _fmt_int(report.total_insertions)),
        ("Deletions", _fmt_int(report.total_deletions)),
        ("Merge commits", "included" if report.include_merges else "excluded"),
    ]

    meta_html = "\n".join(
        f"<div><dt>{html.escape(label)}</dt><dd>{html.escape(value)}</dd></div>"
        for label, value in metadata
    )

    if report.authors:
        rows: list[str] = []
        for author in report.authors:
            share = _share(author.commits, report.total_commits)
            rows.append(
                "<tr>"
                f"<td>{_html_author(author)}</td>"
                f"<td class=\"num\">{_fmt_int(author.commits)}</td>"
                f"<td class=\"share-cell\"><div class=\"share\"><span style=\"width: {share:.1f}%\"></span></div><span class=\"muted\">{share:.1f}%</span></td>"
                f"<td class=\"num\">{_fmt_int(author.insertions)}</td>"
                f"<td class=\"num\">{_fmt_int(author.deletions)}</td>"
                f"<td class=\"num\">{_fmt_int(author.files_changed)}</td>"
                f"<td class=\"num\">{_fmt_int(author.active_days)}</td>"
                f"<td>{html.escape(author.first_commit)}</td>"
                f"<td>{html.escape(author.last_commit)}</td>"
                "</tr>"
            )
        table = (
            "<table>"
            "<thead><tr>"
            "<th>Author</th><th class=\"num\">Commits</th><th>Share</th>"
            "<th class=\"num\">Insertions</th><th class=\"num\">Deletions</th>"
            "<th class=\"num\">Files</th><th class=\"num\">Active days</th>"
            "<th>First</th><th>Last</th>"
            "</tr></thead>"
            "<tbody>"
            + "".join(rows)
            + "</tbody></table>"
        )
    else:
        table = "<p class=\"empty\">No commits were found in this range.</p>"

    notes = "".join(f"<li>{html.escape(note)}</li>" for note in _notes(report))
    escaped_title = html.escape(title, quote=True)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escaped_title}</title>
<style>
:root {{ color-scheme: light; --ink: #1d2433; --muted: #667085; --line: #e4e7ec; --accent: #2563eb; --bg: #f6f7f9; --card: #ffffff; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 32px 16px; background: var(--bg); color: var(--ink); font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans SC", sans-serif; }}
main {{ max-width: 1080px; margin: 0 auto; background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 32px; }}
h1 {{ margin: 0 0 6px; font-size: 28px; letter-spacing: -0.02em; }}
.lede {{ margin: 0 0 24px; color: var(--muted); }}
.caveat {{ margin: 0 0 24px; padding: 14px 16px; border-left: 4px solid var(--accent); background: #eff6ff; border-radius: 0 8px 8px 0; }}
dl {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px 24px; margin: 0 0 28px; }}
dl div {{ border-top: 1px solid var(--line); padding-top: 10px; }}
dt {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }}
dd {{ margin: 3px 0 0; font-weight: 600; overflow-wrap: anywhere; }}
table {{ width: 100%; border-collapse: collapse; margin: 0 0 28px; font-size: 14px; }}
th {{ text-align: left; color: var(--muted); font-weight: 600; border-bottom: 2px solid var(--line); padding: 10px 12px; white-space: nowrap; }}
td {{ border-bottom: 1px solid var(--line); padding: 12px; vertical-align: middle; }}
th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
td.num {{ white-space: nowrap; }}
.muted {{ color: var(--muted); font-size: 12px; }}
.share {{ display: inline-block; width: 110px; height: 8px; margin-right: 8px; background: #e9edf5; border-radius: 99px; vertical-align: middle; overflow: hidden; }}
.share span {{ display: block; height: 100%; background: var(--accent); border-radius: 99px; }}
.share-cell {{ white-space: nowrap; }}
.empty {{ padding: 24px; border: 1px dashed var(--line); border-radius: 8px; color: var(--muted); }}
h2 {{ margin: 28px 0 10px; font-size: 18px; }}
ul {{ margin: 0; padding-left: 20px; color: #344054; }}
li + li {{ margin-top: 8px; }}
footer {{ margin-top: 28px; padding-top: 16px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }}
@media (max-width: 720px) {{ main {{ padding: 20px; }} table {{ display: block; overflow-x: auto; }} }}
@media print {{ body {{ background: #fff; padding: 0; }} main {{ border: 0; padding: 0; }} }}
</style>
</head>
<body>
<main>
<h1>Contribution Report</h1>
<p class="lede">{html.escape(report.repository)} · {html.escape(_range_display(report.since, report.until))}</p>
<div class="caveat"><strong>Read this first.</strong> This report describes repository activity. Commit counts and line counts do not measure the value of a person's work. Authors are listed alphabetically; no ranking is implied. Use the report together with code review, issues, and task assignments.</div>
<dl>{meta_html}</dl>
{table}
<h2>Notes</h2>
<ul>{notes}</ul>
<footer>Generated by Collab Report {html.escape(__version__)}.</footer>
</main>
</body>
</html>
"""


def to_json(report: Report) -> str:
    payload = {
        "schema_version": "1.0",
        "generator": {"name": "collab-report", "version": __version__},
        "generated_at": report.generated_at,
        "repository": report.repository,
        "range": {
            "since": report.since,
            "until": report.until,
            "first_author_date": report.first_commit,
            "last_author_date": report.last_commit,
        },
        "options": {
            "include_merges": report.include_merges,
            "excludes": report.excludes,
        },
        "totals": {
            "commits": report.commits_analyzed,
            "authors": len(report.authors),
            "insertions": report.total_insertions,
            "deletions": report.total_deletions,
        },
        "authors": [
            {
                "name": author.display_name,
                "aliases": sorted(author.names),
                "email": author.email,
                "commits": author.commits,
                "commit_share": round(_share(author.commits, report.total_commits), 1),
                "insertions": author.insertions,
                "deletions": author.deletions,
                "files_changed": author.files_changed,
                "binary_files": len(author.binary_files),
                "active_days": author.active_days,
                "first_commit": author.first_commit,
                "last_commit": author.last_commit,
            }
            for author in report.authors
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
