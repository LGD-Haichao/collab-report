import json
import csv
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from collab_report.cli import main
from collab_report.github import GitHubError, RepoStats, UserStats
from tests.git_fixture import PROJECT_ROOT, GitRepo, sample_repo


class CliTests(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "collab_report", *args],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )

    def test_json_output(self):
        with sample_repo() as repo:
            result = self.run_cli(str(repo.path), "--format", "json")

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["totals"]["commits"], 4)
        self.assertEqual(payload["totals"]["authors"], 2)

    def test_since_filter(self):
        with sample_repo() as repo:
            result = self.run_cli(
                str(repo.path),
                "--since",
                "2024-01-15",
                "--format",
                "json",
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["totals"]["commits"], 2)
        self.assertEqual(payload["totals"]["insertions"], 2)

    def test_markdown_to_file(self):
        with sample_repo() as repo, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "nested" / "report.md"
            result = self.run_cli(str(repo.path), "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.exists())
            text = output.read_text(encoding="utf-8")
            self.assertIn("# Contribution Report", text)
            self.assertIn("Wrote", result.stderr)

    def test_invalid_repository_returns_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_cli(str(Path(tmp) / "missing"), "--format", "json")

        self.assertEqual(result.returncode, 2)
        self.assertIn("error", result.stderr)

    def test_version(self):
        result = self.run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn("0.2.0", result.stdout)

    def test_csv_output_contains_analytics_sections(self):
        with sample_repo() as repo:
            result = self.run_cli(str(repo.path), "--format", "csv")

        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        sections = {row["section"] for row in rows}
        self.assertTrue({"author", "directory", "commit_type", "month", "file", "co_change"}.issubset(sections))

    def test_config_aliases_merge_authors(self):
        with sample_repo() as repo:
            config = repo.path / "collab-report.json"
            config.write_text(
                json.dumps(
                    {
                        "authors": [
                            {
                                "name": "Team Member",
                                "emails": ["alice@example.com", "bob@example.com"],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            result = self.run_cli(str(repo.path), "--format", "json")

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["totals"]["authors"], 1)
        self.assertEqual(payload["authors"][0]["name"], "Team Member")
        self.assertEqual(payload["authors"][0]["commits"], 4)
        self.assertEqual(
            payload["analytics"]["monthly"][0]["authors"], ["alice@example.com"]
        )

    def test_github_data_is_included(self):
        stats = RepoStats(
            owner="owner",
            repo="repo",
            fetched_at="2024-01-01T00:00:00+00:00",
            merged_pull_requests=1,
            reviews_submitted=1,
            users=[UserStats(login="alice", pull_requests_opened=1, reviews_submitted=1)],
        )
        with sample_repo() as repo, patch(
            "collab_report.cli.fetch_github_stats", return_value=stats
        ) as fetch:
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main([str(repo.path), "--github", "owner/repo", "--format", "json"])

        self.assertEqual(code, 0, stderr.getvalue())
        fetch.assert_called_once()
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["github"]["totals"]["merged_pull_requests"], 1)
        self.assertEqual(payload["github"]["users"][0]["login"], "alice")

    def test_strict_github_failure_returns_three(self):
        with sample_repo() as repo, patch(
            "collab_report.cli.fetch_github_stats",
            side_effect=GitHubError("rate limited"),
        ):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(
                    [
                        str(repo.path),
                        "--github",
                        "owner/repo",
                        "--strict-github",
                    ]
                )

        self.assertEqual(code, 3)
        self.assertIn("rate limited", stderr.getvalue())

    def test_invalid_github_repo_returns_two(self):
        with sample_repo() as repo:
            result = self.run_cli(str(repo.path), "--github", "invalid")

        self.assertEqual(result.returncode, 2)
        self.assertIn("OWNER/REPO", result.stderr)

    def test_github_failure_is_recorded_in_partial_report(self):
        with sample_repo() as repo, patch(
            "collab_report.cli.fetch_github_stats",
            side_effect=GitHubError("network unavailable"),
        ):
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main([str(repo.path), "--github", "owner/repo", "--format", "json"])

        self.assertEqual(code, 0, stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["github_error"], "network unavailable")
        self.assertIsNone(payload["github"])

    def test_output_cannot_overwrite_config(self):
        with sample_repo() as repo:
            config = repo.path / "collab-report.json"
            config.write_text("{}", encoding="utf-8")
            result = self.run_cli(
                str(repo.path), "--output", str(config), "--format", "json"
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("overwrite a configuration file", result.stderr)
            self.assertEqual(config.read_text(encoding="utf-8"), "{}")

    def test_output_cannot_use_default_config_filename(self):
        with sample_repo() as repo, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "collab-report.json"
            result = self.run_cli(str(repo.path), "--output", str(output))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(output.exists())

    def test_output_config_filename_check_is_case_insensitive(self):
        with sample_repo() as repo, tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "COLLAB-REPORT.JSON"
            result = self.run_cli(str(repo.path), "--output", str(output))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(output.exists())

    def test_invalid_calendar_date_returns_two(self):
        with sample_repo() as repo:
            result = self.run_cli(str(repo.path), "--since", "2024-02-30")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid calendar date", result.stderr)

    def test_pure_date_covers_full_utc_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = GitRepo(Path(tmp) / "repo")
            for index, time in enumerate(
                ("00:00:00", "12:00:00", "23:59:59"), start=1
            ):
                repo.commit(
                    "Alice",
                    "alice@example.com",
                    "2024-01-20",
                    f"feat: commit {index}",
                    {"app.txt": f"{index}\n"},
                    time=time,
                )
            result = self.run_cli(
                str(repo.path),
                "--since",
                "2024-01-20",
                "--until",
                "2024-01-20",
                "--format",
                "json",
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["totals"]["commits"], 3)

    def test_timestamp_bound_is_not_expanded_to_full_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = GitRepo(Path(tmp) / "repo")
            repo.commit(
                "Alice",
                "alice@example.com",
                "2024-01-20",
                "feat: midnight",
                {"app.txt": "1\n"},
                time="00:00:00",
            )
            repo.commit(
                "Alice",
                "alice@example.com",
                "2024-01-20",
                "feat: noon",
                {"app.txt": "2\n"},
                time="12:00:00",
            )
            result = self.run_cli(
                str(repo.path),
                "--since",
                "2024-01-20T12:00:00Z",
                "--format",
                "json",
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["totals"]["commits"], 1)

    def test_github_rejects_relative_git_date(self):
        with sample_repo() as repo:
            result = self.run_cli(
                str(repo.path), "--github", "owner/repo", "--since", "last week"
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires YYYY-MM-DD", result.stderr)

    def test_strict_github_rejects_truncated_results(self):
        stats = RepoStats(
            owner="owner",
            repo="repo",
            fetched_at="2024-01-01T00:00:00+00:00",
            warnings=["truncated"],
        )
        with sample_repo() as repo, patch(
            "collab_report.cli.fetch_github_stats", return_value=stats
        ):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(
                    [str(repo.path), "--github", "owner/repo", "--strict-github"]
                )
        self.assertEqual(code, 3)
        self.assertIn("incomplete", stderr.getvalue())
