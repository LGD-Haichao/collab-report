"""Render contribution reports as Markdown, HTML, JSON, or CSV."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
from datetime import datetime, timezone
from typing import Optional, Sequence

from . import __version__
from .gitlog import AuthorStats, Report


def _fmt_int(value: int) -> str:
    return f"{value:,}"


def _created_display(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


def _share(commits: int, total: int) -> float:
    if not total:
        return 0.0
    return commits / total * 100.0


def _display_email(email: str, redact: bool) -> str:
    if email and redact:
        return "[redacted]"
    return email


def _display_identity(value: str, redact: bool) -> str:
    if redact and "@" in value:
        digest = hashlib.sha256(value.casefold().encode("utf-8")).hexdigest()[:8]
        return f"redacted-{digest}"
    return value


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


def _md_text(value: object) -> str:
    text = html.escape(str(value).replace("\n", " "), quote=False)
    text = text.replace("|", "\\|")
    return re.sub(r"([\\`*_{}\[\]()!])", r"\\\1", text)


def _md_author(author: AuthorStats, redact: bool = False) -> str:
    label = _md_text(author.display_name)
    if author.email:
        return f"{label} &lt;{_md_text(_display_email(author.email, redact))}&gt;"
    return label


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(_md_text(cell) for cell in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md_text(cell) for cell in row) + " |")
    return lines


def _notes(report: Report) -> list[str]:
    merge_note = (
        "Merge commits are included in this report."
        if report.include_merges
        else "Merge commits are excluded by default. Squash merges appear as one commit."
    )
    exclude_note = (
        "Excluded path patterns: "
        + ", ".join(report.excludes)
        + "."
        if report.excludes
        else "No paths were excluded."
    )
    notes = [
        "Author identity comes from the Git author name and email. Configured aliases can merge several emails; unconfigured identities remain separate.",
        merge_note,
        exclude_note,
        "Binary files count as changed files but add zero line counts.",
        "Directory, commit-type, hotspot, and co-change statistics describe activity. They do not measure code quality or ownership.",
        "This report describes activity. It does not grade people or replace code review, issue assignments, and design discussions.",
    ]
    if report.github is not None:
        notes.append(
            "GitHub PR and issue creation dates are filtered to the requested range. "
            "PR status is the current state, not an event log. Reviews include all "
            "reviews on selected PRs and are not filtered by review date. These "
            "counts are not directly comparable to commit counts."
        )
    if report.github_error:
        notes.append(f"GitHub data was not included: {report.github_error}")
    if report.redact_emails:
        notes.append("Git author email addresses are redacted; analytics identities use stable short hashes.")
    if report.analytics is not None:
        notes.extend(report.analytics.warnings)
    return notes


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
    if report.github is not None:
        lines.append(
            f"- GitHub: {report.github.owner}/{report.github.repo} "
            f"({report.github.open_pull_requests} open PRs, "
            f"{report.github.merged_pull_requests} merged PRs, "
            f"{report.github.reviews_submitted} reviews, "
            f"{report.github.issues_opened} issues)"
        )
    lines.append("")
    lines.append(
        "> **Read this first.** This report describes repository activity. Commit counts and line counts do not measure the value of a person's work. Authors are listed alphabetically; no ranking is implied. Use the report together with code review, issues, and task assignments."
    )
    lines.append("")

    lines.append("## Authors")
    lines.append("")
    if report.authors:
        rows = []
        for author in report.authors:
            rows.append(
                [
                    (
                        f"{author.display_name} <{_display_email(author.email, report.redact_emails)}>"
                        if author.email
                        else author.display_name
                    ),
                    _fmt_int(author.commits),
                    f"{_share(author.commits, report.total_commits):.1f}%",
                    _fmt_int(author.insertions),
                    _fmt_int(author.deletions),
                    _fmt_int(author.files_changed),
                    _fmt_int(author.active_days),
                    author.first_commit,
                    author.last_commit,
                ]
            )
        lines.extend(
            _md_table(
                [
                    "Author",
                    "Commits",
                    "Share",
                    "Insertions",
                    "Deletions",
                    "Files",
                    "Active days",
                    "First",
                    "Last",
                ],
                rows,
            )
        )
        lines.append("")
        lines.append(
            "The table is sorted by author name. The Files column counts binary files; line counts do not."
        )
    else:
        lines.append("No commits were found in this range.")
    lines.append("")

    analytics = report.analytics
    if analytics is not None:
        lines.append("## Monthly activity")
        lines.append("")
        if analytics.monthly:
            lines.extend(
                _md_table(
                    ["Month", "Commits", "Authors", "Insertions", "Deletions"],
                    [
                        [
                            item.month,
                            _fmt_int(item.commits),
                            len(item.authors),
                            _fmt_int(item.insertions),
                            _fmt_int(item.deletions),
                        ]
                        for item in analytics.monthly
                    ],
                )
            )
        else:
            lines.append("No monthly activity was found.")
        lines.append("")

        lines.append("## Commit types")
        lines.append("")
        if analytics.commit_types:
            lines.extend(
                _md_table(
                    ["Type", "Commits", "Insertions", "Deletions"],
                    [
                        [
                            item.commit_type,
                            _fmt_int(item.commits),
                            _fmt_int(item.insertions),
                            _fmt_int(item.deletions),
                        ]
                        for item in analytics.commit_types
                    ],
                )
            )
        else:
            lines.append("No commit types were found.")
        lines.append("")

        lines.append("## Directories")
        lines.append("")
        if analytics.directories:
            lines.extend(
                _md_table(
                    ["Directory", "Commits", "Authors", "Insertions", "Deletions"],
                    [
                        [
                            item.path,
                            _fmt_int(item.commits),
                            len(item.authors),
                            _fmt_int(item.insertions),
                            _fmt_int(item.deletions),
                        ]
                        for item in analytics.directories
                    ],
                )
            )
        else:
            lines.append("No directory activity was found.")
        lines.append("")

        lines.append("## File hotspots")
        lines.append("")
        if analytics.hotspots:
            lines.extend(
                _md_table(
                    ["File", "Commits", "Authors", "Insertions", "Deletions", "Last touched"],
                    [
                        [
                            item.path,
                            _fmt_int(item.commits),
                            len(item.authors),
                            _fmt_int(item.insertions),
                            _fmt_int(item.deletions),
                            item.last_touched,
                        ]
                        for item in analytics.hotspots
                    ],
                )
            )
        else:
            lines.append("No file hotspots were found.")
        lines.append("")

        lines.append("## Co-change pairs")
        lines.append("")
        if analytics.co_changes:
            lines.extend(
                _md_table(
                    ["File A", "File B", "Commits together"],
                    [
                        [item.file_a, item.file_b, _fmt_int(item.commits)]
                        for item in analytics.co_changes
                    ],
                )
            )
        else:
            lines.append("No co-change pairs were found.")
        lines.append("")

    if report.github is not None:
        github = report.github
        lines.append("## GitHub collaboration")
        lines.append("")
        lines.append(
            f"Repository: {github.owner}/{github.repo}. "
            f"Open PRs: {github.open_pull_requests}; merged PRs: {github.merged_pull_requests}; "
            f"closed PRs: {github.closed_pull_requests}; reviews: {github.reviews_submitted}; "
            f"issues opened: {github.issues_opened}."
        )
        lines.append("")
        if github.users:
            lines.extend(
                _md_table(
                    [
                        "User",
                        "PRs opened",
                        "PRs merged",
                        "Reviews",
                        "Approvals",
                        "Changes requested",
                        "Issues opened",
                    ],
                    [
                        [
                            user.login,
                            user.pull_requests_opened,
                            user.pull_requests_merged,
                            user.reviews_submitted,
                            user.approvals,
                            user.changes_requested,
                            user.issues_opened,
                        ]
                        for user in github.users
                    ],
                )
            )
        else:
            lines.append("No GitHub users were found in this range.")
        for warning in github.warnings:
            lines.append("")
            lines.append(f"> Warning: {_md_text(warning)}")
        lines.append("")

    lines.append("## Notes")
    lines.append("")
    for note in _notes(report):
        lines.append(f"- {_md_text(note)}")
    lines.append("")
    lines.append(f"Generated by Collab Report {__version__}.")
    return "\n".join(lines).rstrip() + "\n"


def _html_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
    numeric: Optional[set[int]] = None,
) -> str:
    numeric = numeric or set()
    head = "".join(
        f'<th class="{"num" if index in numeric else ""}">{html.escape(str(header))}</th>'
        for index, header in enumerate(headers)
    )
    body_rows = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            klass = "num" if index in numeric else ""
            cells.append(f'<td class="{klass}">{html.escape(str(cell))}</td>')
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    if not body_rows:
        body_rows.append(f'<tr><td colspan="{len(headers)}" class="empty">No data</td></tr>')
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + head
        + "</tr></thead><tbody>"
        + "".join(body_rows)
        + "</tbody></table></div>"
    )


def _html_author(author: AuthorStats, redact: bool = False) -> str:
    if author.email:
        return f"{author.display_name} <{_display_email(author.email, redact)}>"
    return author.display_name


def _monthly_chart(report: Report) -> str:
    analytics = report.analytics
    if analytics is None or not analytics.monthly:
        return '<p class="empty">No monthly activity.</p>'
    items = analytics.monthly
    width = max(520, len(items) * 42 + 70)
    height = 240
    baseline = 190
    chart_height = 150
    max_value = max(item.commits for item in items) or 1
    gap = 18
    bar_width = 24
    parts = [
        f'<svg class="monthly-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Monthly commit activity">',
        '<g class="grid">',
        f'<line x1="40" y1="{baseline}" x2="{width - 20}" y2="{baseline}" />',
        f'<line x1="40" y1="{baseline - chart_height / 2}" x2="{width - 20}" y2="{baseline - chart_height / 2}" />',
        f'<line x1="40" y1="{baseline - chart_height}" x2="{width - 20}" y2="{baseline - chart_height}" />',
        "</g>",
    ]
    for index, item in enumerate(items):
        bar_height = max(2, round(item.commits / max_value * chart_height))
        x = 50 + index * (bar_width + gap)
        y = baseline - bar_height
        parts.append(
            f'<g><title>{html.escape(item.month)}: {item.commits} commits</title>'
            f'<rect x="{x}" y="{y}" width="{bar_width}" height="{bar_height}" rx="4" />'
            f'<text class="bar-value" x="{x + bar_width / 2}" y="{y - 6}" text-anchor="middle">{item.commits}</text>'
            f'<text class="axis-label" x="{x + bar_width / 2}" y="{baseline + 20}" text-anchor="middle">{html.escape(item.month)}</text></g>'
        )
    parts.append("</svg>")
    return '<div class="chart-scroll">' + "".join(parts) + "</div>"


def _type_bars(report: Report) -> str:
    analytics = report.analytics
    if analytics is None or not analytics.commit_types:
        return '<p class="empty">No commit types.</p>'
    max_value = max(item.commits for item in analytics.commit_types) or 1
    rows = []
    for item in analytics.commit_types:
        width = item.commits / max_value * 100
        rows.append(
            '<div class="type-row">'
            f'<span class="type-label">{html.escape(item.commit_type)}</span>'
            f'<span class="type-track"><span class="type-fill" style="width:{width:.1f}%"></span></span>'
            f'<span class="type-value">{item.commits}</span>'
            "</div>"
        )
    return '<div class="type-bars">' + "".join(rows) + "</div>"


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
    if report.github is not None:
        metadata.append(
            (
                "GitHub",
                f"{report.github.open_pull_requests} open PRs / "
                f"{report.github.merged_pull_requests} merged / "
                f"{report.github.reviews_submitted} reviews",
            )
        )
    meta_html = "\n".join(
        f"<div><dt>{html.escape(label)}</dt><dd>{html.escape(value)}</dd></div>"
        for label, value in metadata
    )

    author_rows = [
        [
            _html_author(author, report.redact_emails),
            _fmt_int(author.commits),
            f"{_share(author.commits, report.total_commits):.1f}%",
            _fmt_int(author.insertions),
            _fmt_int(author.deletions),
            _fmt_int(author.files_changed),
            _fmt_int(author.active_days),
            author.first_commit,
            author.last_commit,
        ]
        for author in report.authors
    ]
    author_table = _html_table(
        [
            "Author",
            "Commits",
            "Share",
            "Insertions",
            "Deletions",
            "Files",
            "Active days",
            "First",
            "Last",
        ],
        author_rows,
        {1, 2, 3, 4, 5, 6},
    )

    analytics_html = ""
    analytics = report.analytics
    if analytics is not None:
        monthly_rows = [
            [item.month, item.commits, len(item.authors), item.insertions, item.deletions]
            for item in analytics.monthly
        ]
        type_rows = [
            [item.commit_type, item.commits, item.insertions, item.deletions]
            for item in analytics.commit_types
        ]
        directory_rows = [
            [item.path, item.commits, len(item.authors), item.insertions, item.deletions]
            for item in analytics.directories
        ]
        hotspot_rows = [
            [
                item.path,
                item.commits,
                len(item.authors),
                item.insertions,
                item.deletions,
                item.last_touched,
            ]
            for item in analytics.hotspots
        ]
        cochange_rows = [
            [item.file_a, item.file_b, item.commits] for item in analytics.co_changes
        ]
        analytics_html = f"""
<section class="panel">
  <div class="section-head"><h2>Activity over time</h2><p>Commits by author-date month.</p></div>
  {_monthly_chart(report)}
  {_html_table(["Month", "Commits", "Authors", "Insertions", "Deletions"], monthly_rows, {1, 2, 3, 4})}
</section>
<section class="panel">
  <div class="section-head"><h2>Commit types</h2><p>Conventional Commit prefixes; unmatched subjects are grouped as other.</p></div>
  {_type_bars(report)}
  {_html_table(["Type", "Commits", "Insertions", "Deletions"], type_rows, {1, 2, 3})}
</section>
<section class="panel">
  <div class="section-head"><h2>Directories</h2><p>Top-level directory activity. Root files are grouped separately.</p></div>
  {_html_table(["Directory", "Commits", "Authors", "Insertions", "Deletions"], directory_rows, {1, 2, 3, 4})}
</section>
<div class="two-col">
  <section class="panel">
    <div class="section-head"><h2>File hotspots</h2><p>Files changed most often. Frequency is not a defect score.</p></div>
    {_html_table(["File", "Commits", "Authors", "Insertions", "Deletions", "Last touched"], hotspot_rows, {1, 2, 3, 4})}
  </section>
  <section class="panel">
    <div class="section-head"><h2>Co-change pairs</h2><p>Files frequently touched in the same commit.</p></div>
    {_html_table(["File A", "File B", "Commits together"], cochange_rows, {2})}
  </section>
</div>
"""

    github_html = ""
    if report.github is not None:
        github = report.github
        github_rows = [
            [
                user.login,
                user.pull_requests_opened,
                user.pull_requests_merged,
                user.reviews_submitted,
                user.approvals,
                user.changes_requested,
                user.issues_opened,
            ]
            for user in github.users
        ]
        warning_html = "".join(
            f'<p class="warning">{html.escape(warning)}</p>' for warning in github.warnings
        )
        github_html = f"""
<section class="panel">
  <div class="section-head"><h2>GitHub collaboration</h2><p>{html.escape(github.owner + '/' + github.repo)} · public REST API data</p></div>
  <p class="muted">Open PRs: {github.open_pull_requests} · Merged PRs: {github.merged_pull_requests} · Closed PRs: {github.closed_pull_requests} · Reviews: {github.reviews_submitted} · Issues opened: {github.issues_opened}</p>
  {warning_html}
  {_html_table(["User", "PRs opened", "PRs merged", "Reviews", "Approvals", "Changes requested", "Issues opened"], github_rows, {1, 2, 3, 4, 5, 6})}
</section>
"""
    elif report.github_error:
        github_html = (
            '<section class="panel"><h2>GitHub collaboration</h2>'
            f'<p class="warning">{html.escape(report.github_error)}</p></section>'
        )

    notes = "".join(f"<li>{html.escape(note)}</li>" for note in _notes(report))
    escaped_title = html.escape(title, quote=True)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escaped_title}</title>
<style>
:root {{ color-scheme: light; --ink: #1d2433; --muted: #667085; --line: #e4e7ec; --accent: #2563eb; --accent-2: #0ea5e9; --bg: #f6f7f9; --card: #ffffff; --warn: #b45309; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 32px 16px; background: var(--bg); color: var(--ink); font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans SC", sans-serif; }}
main {{ max-width: 1180px; margin: 0 auto; }}
h1 {{ margin: 0 0 6px; font-size: 30px; letter-spacing: -0.02em; }}
.lede {{ margin: 0 0 24px; color: var(--muted); }}
.caveat {{ margin: 0 0 24px; padding: 14px 16px; border-left: 4px solid var(--accent); background: #eff6ff; border-radius: 0 8px 8px 0; }}
.panel {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 24px; margin: 0 0 20px; }}
.section-head {{ margin-bottom: 16px; }}
.section-head h2 {{ margin: 0; font-size: 19px; }}
.section-head p {{ margin: 4px 0 0; color: var(--muted); font-size: 13px; }}
dl {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px 24px; margin: 0 0 24px; }}
dl div {{ border-top: 1px solid var(--line); padding-top: 10px; }}
dt {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }}
dd {{ margin: 3px 0 0; font-weight: 600; overflow-wrap: anywhere; }}
.table-wrap {{ overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; margin: 0; font-size: 14px; }}
th {{ text-align: left; color: var(--muted); font-weight: 600; border-bottom: 2px solid var(--line); padding: 10px 12px; white-space: nowrap; }}
td {{ border-bottom: 1px solid var(--line); padding: 11px 12px; vertical-align: middle; }}
th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
td.num {{ white-space: nowrap; }}
.muted {{ color: var(--muted); font-size: 12px; }}
.empty {{ padding: 24px; border: 1px dashed var(--line); border-radius: 8px; color: var(--muted); }}
.warning {{ padding: 10px 12px; border-radius: 8px; background: #fff7ed; color: var(--warn); }}
ul {{ margin: 0; padding-left: 20px; color: #344054; }}
li + li {{ margin-top: 8px; }}
footer {{ margin: 8px 0 24px; color: var(--muted); font-size: 12px; }}
.two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
.chart-scroll {{ overflow-x: auto; margin-bottom: 16px; }}
.monthly-chart {{ width: 100%; min-width: 520px; height: auto; display: block; }}
.monthly-chart .grid line {{ stroke: var(--line); stroke-width: 1; }}
.monthly-chart rect {{ fill: var(--accent); }}
.monthly-chart .bar-value {{ fill: var(--ink); font-size: 11px; }}
.monthly-chart .axis-label {{ fill: var(--muted); font-size: 10px; }}
.type-bars {{ display: grid; gap: 8px; margin-bottom: 18px; }}
.type-row {{ display: grid; grid-template-columns: 90px 1fr 40px; align-items: center; gap: 10px; }}
.type-label {{ font-size: 13px; color: #344054; }}
.type-track {{ height: 10px; background: #e9edf5; border-radius: 99px; overflow: hidden; }}
.type-fill {{ display: block; height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent-2)); border-radius: 99px; }}
.type-value {{ text-align: right; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }}
@media (max-width: 820px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
@media (max-width: 720px) {{ body {{ padding: 16px 10px; }} .panel {{ padding: 18px; }} }}
@media print {{ body {{ background: #fff; padding: 0; }} .panel {{ break-inside: avoid; border-color: #ccc; }} }}
</style>
</head>
<body>
<main>
<h1>Contribution Report</h1>
<p class="lede">{html.escape(report.repository)} · {html.escape(_range_display(report.since, report.until))}</p>
<div class="caveat"><strong>Read this first.</strong> This report describes repository activity. Commit counts and line counts do not measure the value of a person's work. Authors are listed alphabetically; no ranking is implied. Use the report together with code review, issues, and task assignments.</div>
<dl>{meta_html}</dl>
<section class="panel">
  <div class="section-head"><h2>Authors</h2><p>Alphabetical by display name. Share is the share of analyzed commits, not a contribution score.</p></div>
  {author_table}
</section>
{analytics_html}
{github_html}
<section class="panel">
  <h2>Notes</h2>
  <ul>{notes}</ul>
</section>
<footer>Generated by Collab Report {html.escape(__version__)}.</footer>
</main>
</body>
</html>
"""


def _analytics_payload(report: Report) -> Optional[dict]:
    analytics = report.analytics
    if analytics is None:
        return None
    return {
        "warnings": list(analytics.warnings),
        "directories": [
            {
                "path": item.path,
                "commits": item.commits,
                "authors": sorted(
                    _display_identity(value, report.redact_emails)
                    for value in item.authors
                ),
                "insertions": item.insertions,
                "deletions": item.deletions,
            }
            for item in analytics.directories
        ],
        "commit_types": [
            {
                "type": item.commit_type,
                "commits": item.commits,
                "insertions": item.insertions,
                "deletions": item.deletions,
            }
            for item in analytics.commit_types
        ],
        "monthly": [
            {
                "month": item.month,
                "commits": item.commits,
                "authors": sorted(
                    _display_identity(value, report.redact_emails)
                    for value in item.authors
                ),
                "insertions": item.insertions,
                "deletions": item.deletions,
            }
            for item in analytics.monthly
        ],
        "hotspots": [
            {
                "path": item.path,
                "commits": item.commits,
                "authors": sorted(
                    _display_identity(value, report.redact_emails)
                    for value in item.authors
                ),
                "insertions": item.insertions,
                "deletions": item.deletions,
                "last_touched": item.last_touched,
            }
            for item in analytics.hotspots
        ],
        "co_changes": [
            {"file_a": item.file_a, "file_b": item.file_b, "commits": item.commits}
            for item in analytics.co_changes
        ],
    }


def _github_payload(report: Report) -> Optional[dict]:
    github = report.github
    if github is None:
        return None
    return {
        "repository": f"{github.owner}/{github.repo}",
        "fetched_at": github.fetched_at,
        "totals": {
            "open_pull_requests": github.open_pull_requests,
            "merged_pull_requests": github.merged_pull_requests,
            "closed_pull_requests": github.closed_pull_requests,
            "reviews_submitted": github.reviews_submitted,
            "issues_opened": github.issues_opened,
        },
        "users": [
            {
                "login": user.login,
                "pull_requests_opened": user.pull_requests_opened,
                "pull_requests_merged": user.pull_requests_merged,
                "reviews_submitted": user.reviews_submitted,
                "approvals": user.approvals,
                "changes_requested": user.changes_requested,
                "issues_opened": user.issues_opened,
            }
            for user in github.users
        ],
        "warnings": github.warnings,
    }


def to_json(report: Report) -> str:
    payload = {
        "schema_version": "2.0",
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
                "email": _display_email(author.email, report.redact_emails),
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
        "analytics": _analytics_payload(report),
        "github": _github_payload(report),
        "github_error": report.github_error,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def to_csv(report: Report) -> str:
    output = io.StringIO(newline="")
    fields = [
        "section",
        "key",
        "commits",
        "insertions",
        "deletions",
        "files",
        "active_days",
        "first",
        "last",
        "pull_requests_opened",
        "pull_requests_merged",
        "reviews_submitted",
        "issues_opened",
        "open_pull_requests",
        "closed_pull_requests",
        "approvals",
        "changes_requested",
        "fetched_at",
        "details",
    ]
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()

    def write_row(row: dict) -> None:
        safe_row = {}
        for key, value in row.items():
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                safe_row[key] = "'" + value
            else:
                safe_row[key] = value
        writer.writerow(safe_row)

    for author in report.authors:
        write_row(
            {
                "section": "author",
                "key": (
                    f"{author.display_name} <{_display_email(author.email, report.redact_emails)}>"
                    if author.email
                    else author.display_name
                ),
                "commits": author.commits,
                "insertions": author.insertions,
                "deletions": author.deletions,
                "files": author.files_changed,
                "active_days": author.active_days,
                "first": author.first_commit,
                "last": author.last_commit,
                "details": "; ".join(sorted(author.names)),
            }
        )

    analytics = report.analytics
    if analytics is not None:
        for item in analytics.directories:
            write_row(
                {
                    "section": "directory",
                    "key": item.path,
                    "commits": item.commits,
                    "insertions": item.insertions,
                    "deletions": item.deletions,
                    "details": f"authors={len(item.authors)}",
                }
            )
        for item in analytics.commit_types:
            write_row(
                {
                    "section": "commit_type",
                    "key": item.commit_type,
                    "commits": item.commits,
                    "insertions": item.insertions,
                    "deletions": item.deletions,
                }
            )
        for item in analytics.monthly:
            write_row(
                {
                    "section": "month",
                    "key": item.month,
                    "commits": item.commits,
                    "insertions": item.insertions,
                    "deletions": item.deletions,
                    "details": f"authors={len(item.authors)}",
                }
            )
        for item in analytics.hotspots:
            write_row(
                {
                    "section": "file",
                    "key": item.path,
                    "commits": item.commits,
                    "insertions": item.insertions,
                    "deletions": item.deletions,
                    "last": item.last_touched,
                    "details": f"authors={len(item.authors)}",
                }
            )
        for item in analytics.co_changes:
            write_row(
                {
                    "section": "co_change",
                    "key": f"{item.file_a} <-> {item.file_b}",
                    "commits": item.commits,
                }
            )
        for warning in analytics.warnings:
            write_row(
                {
                    "section": "analytics_warning",
                    "key": report.repository,
                    "details": warning,
                }
            )

    if report.github is not None:
        write_row(
            {
                "section": "github_summary",
                "key": f"{report.github.owner}/{report.github.repo}",
                "pull_requests_merged": report.github.merged_pull_requests,
                "reviews_submitted": report.github.reviews_submitted,
                "issues_opened": report.github.issues_opened,
                "open_pull_requests": report.github.open_pull_requests,
                "closed_pull_requests": report.github.closed_pull_requests,
                "fetched_at": report.github.fetched_at,
                "details": f"warnings={len(report.github.warnings)}",
            }
        )
        for user in report.github.users:
            write_row(
                {
                    "section": "github_user",
                    "key": user.login,
                    "pull_requests_opened": user.pull_requests_opened,
                    "pull_requests_merged": user.pull_requests_merged,
                    "reviews_submitted": user.reviews_submitted,
                    "issues_opened": user.issues_opened,
                    "approvals": user.approvals,
                    "changes_requested": user.changes_requested,
                    "fetched_at": report.github.fetched_at,
                }
            )
        for warning in report.github.warnings:
            write_row(
                {
                    "section": "github_warning",
                    "key": f"{report.github.owner}/{report.github.repo}",
                    "fetched_at": report.github.fetched_at,
                    "details": warning,
                }
            )
    if report.github_error:
        write_row(
            {
                "section": "github_error",
                "key": report.repository,
                "details": report.github_error,
            }
        )
    return output.getvalue()
