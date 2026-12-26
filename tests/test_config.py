import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from collab_report.config import (
    AuthorAlias,
    Config,
    ConfigError,
    find_config,
    load_config,
    save_config,
)


class ConfigTests(unittest.TestCase):
    def write_json(self, path: Path, payload) -> None:
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_defaults(self):
        config = Config()

        self.assertEqual(config.excludes, [])
        self.assertFalse(config.include_merges)
        self.assertEqual(config.authors, [])
        self.assertIsNone(config.github_repo)
        self.assertEqual(config.github_token_env, "GITHUB_TOKEN")
        self.assertEqual(config.max_pulls, 50)

    def test_default_lists_are_independent(self):
        first = Config()
        second = Config()
        first.excludes.append("generated/*")
        first.authors.append(AuthorAlias("Alice", ("alice@example.com",)))

        self.assertEqual(second.excludes, [])
        self.assertEqual(second.authors, [])

    def test_load_config_none_returns_defaults(self):
        self.assertEqual(load_config(), Config())
        self.assertEqual(load_config(None), Config())

    def test_load_config_uses_defaults_for_missing_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            self.write_json(path, {"include_merges": True})

            config = load_config(path)

        self.assertEqual(
            config,
            Config(excludes=[], include_merges=True, authors=[]),
        )

    def test_find_config_searches_nearest_directory_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            start = root / "one" / "two"
            start.mkdir(parents=True)
            parent_config = root / "one" / "collab-report.json"
            nearest_config = start / ".collab-report.json"
            parent_config.write_text("{}", encoding="utf-8")
            nearest_config.write_text("{}", encoding="utf-8")

            self.assertEqual(find_config(start), nearest_config)

    def test_find_config_prefers_public_name_in_same_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public_config = root / "collab-report.json"
            hidden_config = root / ".collab-report.json"
            public_config.write_text("{}", encoding="utf-8")
            hidden_config.write_text("{}", encoding="utf-8")

            self.assertEqual(find_config(root), public_config)

    def test_find_config_searches_parents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            start = root / "one" / "two"
            start.mkdir(parents=True)
            config_path = root / ".collab-report.json"
            config_path.write_text("{}", encoding="utf-8")

            self.assertEqual(find_config(start), config_path)

    def test_find_config_returns_none_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(find_config(Path(tmp)))

    def test_resolve_author_matches_email_case_insensitively(self):
        config = Config(
            authors=[
                AuthorAlias(
                    "Alice",
                    ("Alice@Example.com", "alice@work.example"),
                )
            ]
        )

        self.assertEqual(
            config.resolve_author("Alice Old", "ALICE@EXAMPLE.COM"),
            ("Alice", "Alice@Example.com"),
        )
        self.assertEqual(
            config.resolve_author("A. Worker", "alice@WORK.example"),
            ("Alice", "Alice@Example.com"),
        )

    def test_resolve_author_returns_originals_when_unmatched(self):
        config = Config(authors=[AuthorAlias("Alice", ("alice@example.com",))])

        self.assertEqual(
            config.resolve_author("Bob", "bob@example.com"),
            ("Bob", "bob@example.com"),
        )

    def test_github_token_uses_default_environment(self):
        with patch.dict(os.environ, {"GITHUB_TOKEN": "default-token"}, clear=True):
            self.assertEqual(Config().github_token(), "default-token")
            self.assertIsNone(
                Config(github_token_env="OTHER_TOKEN").github_token()
            )

    def test_github_token_uses_supplied_mapping(self):
        config = Config(github_token_env="CUSTOM_TOKEN")

        self.assertEqual(
            config.github_token({"CUSTOM_TOKEN": "custom-token"}),
            "custom-token",
        )
        self.assertIsNone(config.github_token({}))
        self.assertIsNone(config.github_token({"CUSTOM_TOKEN": ""}))

    def test_to_dict_and_save_config_round_trip(self):
        config = Config(
            excludes=["generated/*", "vendor/*"],
            include_merges=True,
            authors=[
                AuthorAlias(
                    "Alice",
                    ("alice@example.com", "alice@work.example"),
                )
            ],
            github_repo="owner/repo",
            github_token_env="CUSTOM_TOKEN",
            max_pulls=75,
        )
        expected = {
            "excludes": ["generated/*", "vendor/*"],
            "include_merges": True,
            "authors": [
                {
                    "name": "Alice",
                    "emails": ["alice@example.com", "alice@work.example"],
                }
            ],
            "github_repo": "owner/repo",
            "github_token_env": "CUSTOM_TOKEN",
            "max_pulls": 75,
        }

        self.assertEqual(config.to_dict(), expected)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            save_config(config, path)
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                expected,
            )
            loaded = load_config(path)

        self.assertEqual(loaded, config)

    def test_missing_file_raises_config_error_with_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.json"
            with self.assertRaises(ConfigError) as caught:
                load_config(path)

        self.assertIn(str(path), str(caught.exception))

    def test_invalid_json_raises_config_error_with_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            path.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ConfigError) as caught:
                load_config(path)

        self.assertIn(str(path), str(caught.exception))
        self.assertIn("invalid JSON", str(caught.exception))

    def test_invalid_schema_raises_config_error(self):
        invalid_payloads = [
            [],
            None,
            {"excludes": "generated/*"},
            {"excludes": ["generated/*", 3]},
            {"include_merges": 1},
            {"authors": {}},
            {"authors": ["Alice"]},
            {"authors": [{"emails": ["alice@example.com"]}]},
            {"authors": [{"name": "", "emails": ["alice@example.com"]}]},
            {"authors": [{"name": "   ", "emails": ["alice@example.com"]}]},
            {"authors": [{"name": "Alice"}]},
            {"authors": [{"name": "Alice", "emails": []}]},
            {"authors": [{"name": "Alice", "emails": "alice@example.com"}]},
            {"authors": [{"name": "Alice", "emails": [""]}]},
            {"authors": [{"name": "Alice", "emails": [3]}]},
            {"github_repo": 3},
            {"github_token_env": 3},
            {"github_token_env": ""},
            {"max_pulls": 0},
            {"max_pulls": -1},
            {"max_pulls": "50"},
            {"max_pulls": True},
            {"max_pulls": 1.5},
            {"include_merge": True},
            {"authors": [{"name": "Alice", "emails": ["a@example.com"], "extra": 1}]},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            for payload in invalid_payloads:
                with self.subTest(payload=payload):
                    self.write_json(path, payload)
                    with self.assertRaises(ConfigError):
                        load_config(path)

    def test_duplicate_emails_are_rejected_case_insensitively(self):
        payloads = [
            {
                "authors": [
                    {"name": "Alice", "emails": ["alice@example.com"]},
                    {"name": "Bob", "emails": ["ALICE@EXAMPLE.COM"]},
                ]
            },
            {
                "authors": [
                    {
                        "name": "Alice",
                        "emails": ["alice@example.com", "ALICE@EXAMPLE.COM"],
                    }
                ]
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            for payload in payloads:
                with self.subTest(payload=payload):
                    self.write_json(path, payload)
                    with self.assertRaisesRegex(ConfigError, "duplicate author email"):
                        load_config(path)

    def test_github_repo_accepts_owner_repo_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            for repo in ("owner/repo", "my-org/my.repo_name"):
                with self.subTest(repo=repo):
                    self.write_json(path, {"github_repo": repo})
                    self.assertEqual(load_config(path).github_repo, repo)

    def test_github_repo_rejects_invalid_values(self):
        invalid_repos = [
            "",
            "owner",
            "/repo",
            "owner/",
            "owner/repo/extra",
            " owner/repo",
            "owner/repo name",
            "owner/..",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-report.json"
            for repo in invalid_repos:
                with self.subTest(repo=repo):
                    self.write_json(path, {"github_repo": repo})
                    with self.assertRaisesRegex(ConfigError, "owner/repo"):
                        load_config(path)


if __name__ == "__main__":
    unittest.main()
