"""Regenerate the example reports from the synthetic test repository."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from collab_report.gitlog import build_report
from collab_report.render import to_html, to_json, to_markdown
from tests.git_fixture import sample_repo


def main() -> int:
    with sample_repo() as repo:
        report = build_report(repo.path)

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
    print(f"Wrote example reports to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
