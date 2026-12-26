import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from collab_report.analytics import analyze_commits
from collab_report.gitlog import Commit, ReportError, build_report, read_commits
from tests.git_fixture import GitRepo, empty_repo, merge_repo, sample_repo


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

    def test_author_resolver_merges_identities(self):
        with sample_repo() as repo:
            report = build_report(
                repo.path,
                author_resolver=lambda name, email: ("Team Member", "team@example.com"),
            )

        self.assertEqual(len(report.authors), 1)
        self.assertEqual(report.authors[0].display_name, "Team Member")
        self.assertEqual(report.authors[0].email, "team@example.com")
        self.assertEqual(report.authors[0].commits, 4)
        self.assertEqual(
            {commit.author_email for commit in report.commits}, {"team@example.com"}
        )

    def test_per_file_changes_are_recorded(self):
        with sample_repo() as repo:
            commits = read_commits(repo.path)

        app_changes = {
            commit.file_changes["src/app.py"].insertions
            for commit in commits
            if "src/app.py" in commit.file_changes
        }
        self.assertEqual(app_changes, {2, 3})
        binary = next(commit for commit in commits if "logo.png" in commit.files)
        self.assertTrue(binary.file_changes["logo.png"].binary)

    def test_case_variant_names_without_email_share_analytics_identity(self):
        commits = [
            Commit("1", "Alice", "", "2024-01-01", "feat: first"),
            Commit("2", "Alice", "", "2024-01-02", "fix: second"),
            Commit("3", "alice", "", "2024-01-03", "docs: third"),
        ]
        with patch("collab_report.gitlog.read_commits", return_value=commits):
            report = build_report(Path("."))

        self.assertEqual(len(report.authors), 1)
        self.assertEqual(report.authors[0].display_name, "Alice")
        analytics = analyze_commits(report.commits)
        self.assertEqual(len(analytics.monthly[0].authors), 1)

    def test_unmatched_resolver_identity_keeps_most_frequent_name(self):
        commits = [
            Commit("1", "Rare", "same@example.com", "2024-01-03", "docs: third"),
            Commit("2", "Frequent", "same@example.com", "2024-01-02", "fix: second"),
            Commit("3", "Frequent", "same@example.com", "2024-01-01", "feat: first"),
        ]
        with patch("collab_report.gitlog.read_commits", return_value=commits):
            report = build_report(
                Path("."),
                author_resolver=lambda name, email: (name, email),
            )

        self.assertEqual(report.authors[0].display_name, "Frequent")

    def test_renames_use_new_path_without_fake_churn(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = GitRepo(Path(tmp) / "repo")
            repo.commit(
                "Alice",
                "alice@example.com",
                "2024-01-01",
                "feat: add old file",
                {"old.txt": "one\n"},
            )
            repo._run("mv", "old.txt", "new.txt")
            repo.commit(
                "Alice",
                "alice@example.com",
                "2024-01-02",
                "refactor: rename file",
                {},
            )
            commits = read_commits(repo.path)

        self.assertEqual(commits[0].files, ["new.txt"])
        self.assertEqual(commits[0].insertions, 0)
        self.assertEqual(commits[0].deletions, 0)

    def test_control_character_in_subject_does_not_split_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = GitRepo(Path(tmp) / "repo")
            subject = "feat: keep \x1e subject intact"
            repo.commit(
                "Alice",
                "alice@example.com",
                "2024-01-01",
                subject,
                {"src/app.py": "one\n"},
            )
            commits = read_commits(repo.path)

        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0].subject, subject)
        self.assertEqual(commits[0].files, ["src/app.py"])
