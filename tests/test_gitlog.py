import tempfile
import unittest
from pathlib import Path

from collab_report.gitlog import ReportError, build_report, read_commits
from tests.git_fixture import empty_repo, merge_repo, sample_repo


class GitLogTests(unittest.TestCase):
    def test_read_commits_skips_lockfiles_by_default(self):
        with sample_repo() as repo:
            commits = read_commits(repo.path)
            self.assertEqual(len(commits), 4)
            for commit in commits:
                self.assertNotIn("package-lock.json", commit.files)

    def test_build_report_totals_and_authors(self):
        with sample_repo() as repo:
            report = build_report(repo.path)

        self.assertEqual(report.commits_analyzed, 4)
        self.assertEqual(report.total_commits, 4)
        self.assertEqual(report.total_insertions, 8)
        self.assertEqual(report.total_deletions, 0)
        self.assertEqual(report.first_commit, "2024-01-02")
        self.assertEqual(report.last_commit, "2024-02-05")
        self.assertEqual(
            [author.email for author in report.authors],
            ["alice@example.com", "bob@example.com"],
        )

        by_email = {author.email: author for author in report.authors}
        alice = by_email["alice@example.com"]
        bob = by_email["bob@example.com"]

        self.assertEqual(alice.commits, 2)
        self.assertEqual(alice.insertions, 5)
        self.assertEqual(alice.deletions, 0)
        self.assertEqual(alice.files_changed, 2)
        self.assertEqual(alice.active_days, 2)
        self.assertEqual(alice.first_commit, "2024-01-02")
        self.assertEqual(alice.last_commit, "2024-02-01")

        self.assertEqual(bob.commits, 2)
        self.assertEqual(bob.insertions, 3)
        self.assertEqual(bob.deletions, 0)
        self.assertEqual(bob.files_changed, 3)
        self.assertEqual(bob.active_days, 2)
        self.assertEqual(bob.first_commit, "2024-01-10")
        self.assertEqual(bob.last_commit, "2024-02-05")
        self.assertEqual(len(bob.binary_files), 1)

    def test_since_filter(self):
        with sample_repo() as repo:
            report = build_report(repo.path, since="2024-01-15")

        self.assertEqual(report.commits_analyzed, 2)
        self.assertEqual(report.total_insertions, 2)
        self.assertEqual(report.total_deletions, 0)
        self.assertEqual(
            [author.email for author in report.authors],
            ["alice@example.com", "bob@example.com"],
        )

    def test_until_filter(self):
        with sample_repo() as repo:
            report = build_report(repo.path, until="2024-01-31")

        self.assertEqual(report.commits_analyzed, 2)
        self.assertEqual(report.total_insertions, 6)

    def test_custom_excludes_replace_defaults(self):
        with sample_repo() as repo:
            report = build_report(
                repo.path,
                excludes=("package-lock.json", "src/*"),
            )

        by_email = {author.email: author for author in report.authors}
        alice = by_email["alice@example.com"]
        bob = by_email["bob@example.com"]

        self.assertEqual(alice.commits, 2)
        self.assertEqual(alice.files_changed, 0)
        self.assertEqual(alice.insertions, 0)
        self.assertEqual(bob.files_changed, 2)
        self.assertEqual(report.total_insertions, 1)

    def test_merge_commits_are_excluded_by_default(self):
        with merge_repo() as repo:
            self.assertEqual(len(read_commits(repo.path)), 3)
            self.assertEqual(len(read_commits(repo.path, include_merges=True)), 4)

    def test_empty_repository(self):
        with empty_repo() as repo:
            self.assertEqual(read_commits(repo.path), [])
            report = build_report(repo.path)
            self.assertEqual(report.commits_analyzed, 0)
            self.assertEqual(report.authors, [])
            self.assertIsNone(report.first_commit)
            self.assertIsNone(report.last_commit)

    def test_missing_repository_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            with self.assertRaises(ReportError):
                build_report(missing)
