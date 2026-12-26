import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.git_fixture import PROJECT_ROOT, sample_repo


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
        self.assertIn("0.1.0", result.stdout)
