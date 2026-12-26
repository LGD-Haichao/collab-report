import unittest
from typing import Optional

from collab_report.analytics import analyze_commits
from collab_report.gitlog import Commit, FileChange


def commit(
    sha: str,
    subject: str,
    date: str,
    *,
    author: str = "Alice",
    email: str = "alice@example.com",
    insertions: int = 0,
    deletions: int = 0,
    files: tuple[str, ...] = (),
    binary_files: tuple[str, ...] = (),
    file_changes: Optional[dict[str, FileChange]] = None,
) -> Commit:
    return Commit(
        sha=sha,
        author_name=author,
        author_email=email,
        date=date,
        subject=subject,
        insertions=insertions,
        deletions=deletions,
        files=list(files),
        binary_files=list(binary_files),
        file_changes=dict(file_changes or {}),
    )


class AnalyticsTests(unittest.TestCase):
    def test_empty_input(self):
        analytics = analyze_commits([])

        self.assertEqual(analytics.directories, [])
        self.assertEqual(analytics.commit_types, [])
        self.assertEqual(analytics.monthly, [])
        self.assertEqual(analytics.hotspots, [])
        self.assertEqual(analytics.co_changes, [])

    def test_large_commit_skips_co_change_pairs_with_warning(self):
        files = tuple(f"src/file-{index}.py" for index in range(201))
        analytics = analyze_commits(
            [commit("big", "chore: generated update", "2024-01-01", files=files)]
        )

        self.assertEqual(analytics.co_changes, [])
        self.assertEqual(len(analytics.warnings), 1)
        self.assertIn("skipped commit big", analytics.warnings[0])

    def test_root_directory_and_directory_commit_deduplication(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: add files",
                    "2024-01-02",
                    insertions=5,
                    deletions=2,
                    files=("README.md", "src/a.py", "src/b.py"),
                ),
                commit(
                    "two",
                    "fix: update readme",
                    "2024-01-03",
                    author="Bob",
                    email="bob@example.com",
                    insertions=1,
                    files=("README.md",),
                ),
            ]
        )

        self.assertEqual(
            [(item.path, item.commits) for item in analytics.directories],
            [("(root)", 2), ("src", 1)],
        )
        root = analytics.directories[0]
        self.assertEqual(root.insertions, 6)
        self.assertEqual(root.deletions, 2)
        self.assertEqual(root.authors, {"alice@example.com", "bob@example.com"})
        src = analytics.directories[1]
        self.assertEqual(src.insertions, 10)
        self.assertEqual(src.deletions, 4)
        self.assertEqual(src.authors, {"alice@example.com"})

    def test_conventional_commit_types_scopes_and_breaking_marker(self):
        subjects = [
            "feat: add a feature",
            "fix(core): repair a bug",
            "docs!: change documentation",
            "style(ui): format code",
            "refactor(api)!: change an API",
            "perf: speed up parsing",
            "test(unit): add coverage",
            "build(deps): update dependencies",
            "ci(pipeline): adjust automation",
            "chore(release): prepare a release",
            "revert: undo a change",
            "Feat: uppercase is unknown",
            "feature: longer type is unknown",
            "plain subject",
        ]
        analytics = analyze_commits(
            [
                commit(str(index), subject, "2024-01-01", files=("file.txt",))
                for index, subject in enumerate(subjects)
            ],
            top=100,
        )

        counts = {item.commit_type: item.commits for item in analytics.commit_types}
        self.assertEqual(
            counts,
            {
                "feat": 1,
                "fix": 1,
                "docs": 1,
                "style": 1,
                "refactor": 1,
                "perf": 1,
                "test": 1,
                "build": 1,
                "ci": 1,
                "chore": 1,
                "revert": 1,
                "other": 3,
            },
        )
        self.assertEqual(
            [item.commit_type for item in analytics.commit_types],
            sorted(counts, key=lambda item: (-counts[item], item)),
        )

    def test_monthly_aggregation_is_chronological(self):
        analytics = analyze_commits(
            [
                commit(
                    "feb",
                    "feat: February work",
                    "2024-02-01",
                    insertions=3,
                    deletions=1,
                    files=("src/feb.py",),
                ),
                commit(
                    "jan-late",
                    "fix: later January work",
                    "2024-01-20",
                    author="Bob",
                    email="bob@example.com",
                    insertions=4,
                    deletions=2,
                    files=("src/jan.py",),
                ),
                commit(
                    "jan-early",
                    "docs: earlier January work",
                    "2024-01-05",
                    insertions=2,
                    files=("README.md",),
                ),
            ]
        )

        self.assertEqual([item.month for item in analytics.monthly], ["2024-01", "2024-02"])
        january, february = analytics.monthly
        self.assertEqual(january.commits, 2)
        self.assertEqual(january.authors, {"alice@example.com", "bob@example.com"})
        self.assertEqual(january.insertions, 6)
        self.assertEqual(january.deletions, 2)
        self.assertEqual(february.commits, 1)
        self.assertEqual(february.authors, {"alice@example.com"})
        self.assertEqual(february.insertions, 3)
        self.assertEqual(february.deletions, 1)

    def test_hotspots_sort_by_commits_churn_then_path_and_respect_top(self):
        analytics = analyze_commits(
            [
                commit("a1", "feat: a1", "2024-01-01", insertions=2, files=("a.py",)),
                commit("a2", "fix: a2", "2024-01-02", deletions=1, files=("a.py",)),
                commit("b1", "feat: b1", "2024-01-01", insertions=6, files=("b.py",)),
                commit("b2", "fix: b2", "2024-01-02", deletions=2, files=("b.py",)),
                commit("c1", "feat: c1", "2024-01-01", deletions=3, files=("c.py",)),
                commit("c2", "fix: c2", "2024-01-02", insertions=5, files=("c.py",)),
                commit("d1", "feat: d1", "2024-01-01", insertions=50, files=("d.py",)),
            ],
            top=3,
        )

        self.assertEqual(
            [item.path for item in analytics.hotspots],
            ["b.py", "c.py", "a.py"],
        )
        self.assertEqual(
            [(item.commits, item.insertions, item.deletions) for item in analytics.hotspots],
            [(2, 6, 2), (2, 5, 3), (2, 2, 1)],
        )

    def test_hotspots_aggregate_authors_and_latest_date(self):
        analytics = analyze_commits(
            [
                commit(
                    "late",
                    "fix: later change",
                    "2024-03-04",
                    author="Bob",
                    email="bob@example.com",
                    insertions=3,
                    deletions=1,
                    files=("src/app.py",),
                ),
                commit(
                    "early",
                    "feat: first change",
                    "2024-01-02",
                    insertions=2,
                    files=("src/app.py",),
                ),
            ]
        )

        self.assertEqual(len(analytics.hotspots), 1)
        hotspot = analytics.hotspots[0]
        self.assertEqual(hotspot.path, "src/app.py")
        self.assertEqual(hotspot.commits, 2)
        self.assertEqual(hotspot.insertions, 5)
        self.assertEqual(hotspot.deletions, 1)
        self.assertEqual(hotspot.authors, {"alice@example.com", "bob@example.com"})
        self.assertEqual(hotspot.last_touched, "2024-03-04")

    def test_author_name_is_used_when_email_is_missing(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: named author",
                    "2024-01-01",
                    author="Alice",
                    email="",
                    files=("README.md",),
                )
            ]
        )

        self.assertEqual(analytics.directories[0].authors, {"Alice"})
        self.assertEqual(analytics.monthly[0].authors, {"Alice"})
        self.assertEqual(analytics.hotspots[0].authors, {"Alice"})

    def test_co_changes_deduplicate_pairs_and_respect_limit(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: first pair",
                    "2024-01-01",
                    files=("b.py", "a.py", "a.py", "solo.py"),
                ),
                commit(
                    "two",
                    "fix: second pair",
                    "2024-01-02",
                    files=("a.py", "b.py"),
                ),
                commit(
                    "three",
                    "feat: a and c",
                    "2024-01-03",
                    files=("a.py", "c.py"),
                ),
                commit(
                    "four",
                    "fix: b and c",
                    "2024-01-04",
                    files=("b.py", "c.py"),
                ),
            ],
            co_change_limit=2,
        )

        self.assertEqual(
            [
                (item.file_a, item.file_b, item.commits)
                for item in analytics.co_changes
            ],
            [("a.py", "b.py", 2), ("a.py", "c.py", 1)],
        )

    def test_binary_files_are_counted_without_lines(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: add image and code",
                    "2024-01-01",
                    insertions=7,
                    deletions=3,
                    files=("assets/logo.png", "src/app.py"),
                    binary_files=("assets/logo.png",),
                )
            ]
        )

        files = {item.path: item for item in analytics.hotspots}
        self.assertEqual(files["assets/logo.png"].commits, 1)
        self.assertEqual(files["assets/logo.png"].insertions, 0)
        self.assertEqual(files["assets/logo.png"].deletions, 0)
        self.assertEqual(files["src/app.py"].insertions, 7)
        self.assertEqual(files["src/app.py"].deletions, 3)
        directories = {item.path: item for item in analytics.directories}
        self.assertEqual(directories["assets"].commits, 1)
        self.assertEqual(directories["assets"].insertions, 0)
        self.assertEqual(directories["assets"].deletions, 0)

    def test_exact_file_changes_are_summed_without_multiplying_totals(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: exact numstat",
                    "2024-01-01",
                    insertions=5,
                    deletions=1,
                    files=("src/a.py", "src/b.py", "assets/logo.png"),
                    file_changes={
                        "src/a.py": FileChange(insertions=2, deletions=1),
                        "src/b.py": FileChange(insertions=3),
                        "assets/logo.png": FileChange(binary=True),
                    },
                )
            ]
        )

        files = {item.path: item for item in analytics.hotspots}
        self.assertEqual(files["src/a.py"].insertions, 2)
        self.assertEqual(files["src/a.py"].deletions, 1)
        self.assertEqual(files["src/b.py"].insertions, 3)
        self.assertEqual(files["src/b.py"].deletions, 0)
        self.assertEqual(files["assets/logo.png"].insertions, 0)
        directories = {item.path: item for item in analytics.directories}
        self.assertEqual(directories["src"].insertions, 5)
        self.assertEqual(directories["src"].deletions, 1)
        self.assertEqual(directories["assets"].insertions, 0)

    def test_top_limits_directories_and_hotspots_only(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: three directories",
                    "2024-01-01",
                    files=("src/a.py", "docs/b.md", "tests/c.py"),
                )
            ],
            top=1,
        )

        self.assertEqual([item.path for item in analytics.directories], ["docs"])
        self.assertEqual([item.path for item in analytics.hotspots], ["docs/b.md"])
        self.assertEqual(len(analytics.commit_types), 1)
        self.assertEqual(len(analytics.monthly), 1)

    def test_zero_limits_return_no_hotspots_or_co_changes(self):
        analytics = analyze_commits(
            [
                commit(
                    "one",
                    "feat: two files",
                    "2024-01-01",
                    files=("a.py", "b.py"),
                )
            ],
            top=0,
            co_change_limit=0,
        )

        self.assertEqual(analytics.hotspots, [])
        self.assertEqual(analytics.co_changes, [])
        self.assertEqual(analytics.directories, [])
        self.assertEqual(len(analytics.commit_types), 1)
        self.assertEqual(len(analytics.monthly), 1)

    def test_results_do_not_depend_on_commit_order(self):
        commits = [
            commit(
                "one",
                "feat: first",
                "2024-02-01",
                insertions=2,
                files=("b.py", "a.py"),
            ),
            commit(
                "two",
                "fix: second",
                "2024-01-01",
                author="Bob",
                email="bob@example.com",
                deletions=1,
                files=("a.py", "c.py"),
            ),
        ]

        self.assertEqual(analyze_commits(commits), analyze_commits(list(reversed(commits))))


if __name__ == "__main__":
    unittest.main()
