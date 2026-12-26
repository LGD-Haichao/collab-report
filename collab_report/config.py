"""Load, validate, and persist collab-report configuration."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional


class ConfigError(ValueError):
    """Raised when a configuration file cannot be read or is invalid."""


@dataclass
class AuthorAlias:
    name: str
    emails: tuple[str, ...]


@dataclass
class Config:
    excludes: list[str] = field(default_factory=list)
    include_merges: bool = False
    authors: list[AuthorAlias] = field(default_factory=list)
    github_repo: Optional[str] = None
    github_token_env: str = "GITHUB_TOKEN"
    max_pulls: int = 50

    def resolve_author(self, name: str, email: str) -> tuple[str, str]:
        """Return the configured display name and first email for a match."""
        folded_email = email.casefold()
        for author in self.authors:
            if any(candidate.casefold() == folded_email for candidate in author.emails):
                return author.name, author.emails[0]
        return name, email

    def github_token(
        self, environ: Optional[Mapping[str, str]] = None
    ) -> Optional[str]:
        """Read the token from the configured environment variable."""
        source = os.environ if environ is None else environ
        return source.get(self.github_token_env) or None

    def to_dict(self) -> dict:
        """Return a JSON-serializable representation of this configuration."""
        return {
            "excludes": list(self.excludes),
            "include_merges": self.include_merges,
            "authors": [
                {"name": author.name, "emails": list(author.emails)}
                for author in self.authors
            ],
            "github_repo": self.github_repo,
            "github_token_env": self.github_token_env,
            "max_pulls": self.max_pulls,
        }


_CONFIG_FILENAMES = ("collab-report.json", ".collab-report.json")
_CONFIG_KEYS = {
    "excludes",
    "include_merges",
    "authors",
    "github_repo",
    "github_token_env",
    "max_pulls",
}
_AUTHOR_KEYS = {"name", "emails"}
_GITHUB_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")


def find_config(start: Path) -> Optional[Path]:
    """Find the nearest config file, searching start and its parents."""
    directory = Path(start)
    if directory.is_file():
        directory = directory.parent
    directory = directory.resolve()
    for parent in (directory, *directory.parents):
        for filename in _CONFIG_FILENAMES:
            candidate = parent / filename
            if candidate.is_file():
                return candidate
    return None


def _string(value: object, label: str, path: Path, *, nonempty: bool = False) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{path}: {label} must be a string")
    if nonempty and not value.strip():
        raise ConfigError(f"{path}: {label} must not be empty")
    return value


def _string_list(
    value: object,
    label: str,
    path: Path,
    *,
    nonempty_list: bool = False,
    nonempty_items: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        raise ConfigError(f"{path}: {label} must be a list of strings")
    if nonempty_list and not value:
        raise ConfigError(f"{path}: {label} must not be empty")
    result = []
    for index, item in enumerate(value):
        result.append(
            _string(
                item,
                f"{label}[{index}]",
                path,
                nonempty=nonempty_items,
            )
        )
    return result


def _github_repo(value: object, path: Path) -> Optional[str]:
    if value is None:
        return None
    repo = _string(value, "github_repo", path)
    repo_name = repo.rsplit("/", 1)[-1]
    if not _GITHUB_REPO.fullmatch(repo) or repo_name in {".", ".."}:
        raise ConfigError(
            f"{path}: github_repo must use the owner/repo format"
        )
    return repo


def _config_from_dict(payload: object, path: Path) -> Config:
    if not isinstance(payload, dict):
        raise ConfigError(f"{path}: configuration must be a JSON object")

    unknown = sorted(set(payload) - _CONFIG_KEYS)
    if unknown:
        raise ConfigError(f"{path}: unknown configuration key: {unknown[0]}")

    excludes = _string_list(payload.get("excludes", []), "excludes", path)

    include_merges = payload.get("include_merges", False)
    if not isinstance(include_merges, bool):
        raise ConfigError(f"{path}: include_merges must be a boolean")

    raw_authors = payload.get("authors", [])
    if not isinstance(raw_authors, list):
        raise ConfigError(f"{path}: authors must be a list")

    authors = []
    seen_emails: set[str] = set()
    for index, raw_author in enumerate(raw_authors):
        label = f"authors[{index}]"
        if not isinstance(raw_author, dict):
            raise ConfigError(f"{path}: {label} must be an object")
        unknown_author_keys = sorted(set(raw_author) - _AUTHOR_KEYS)
        if unknown_author_keys:
            raise ConfigError(
                f"{path}: unknown configuration key: {label}.{unknown_author_keys[0]}"
            )

        name = _string(raw_author.get("name"), f"{label}.name", path, nonempty=True)
        emails = _string_list(
            raw_author.get("emails"),
            f"{label}.emails",
            path,
            nonempty_list=True,
            nonempty_items=True,
        )
        for email in emails:
            folded_email = email.casefold()
            if folded_email in seen_emails:
                raise ConfigError(
                    f"{path}: duplicate author email (case-insensitive): {email}"
                )
            seen_emails.add(folded_email)
        authors.append(AuthorAlias(name=name, emails=tuple(emails)))

    github_repo = _github_repo(payload.get("github_repo"), path)
    github_token_env = _string(
        payload.get("github_token_env", "GITHUB_TOKEN"),
        "github_token_env",
        path,
        nonempty=True,
    )

    max_pulls = payload.get("max_pulls", 50)
    if isinstance(max_pulls, bool) or not isinstance(max_pulls, int) or max_pulls <= 0:
        raise ConfigError(f"{path}: max_pulls must be a positive integer")

    return Config(
        excludes=excludes,
        include_merges=include_merges,
        authors=authors,
        github_repo=github_repo,
        github_token_env=github_token_env,
        max_pulls=max_pulls,
    )


def load_config(path: Optional[Path] = None) -> Config:
    """Load a JSON config file, or return defaults when path is omitted."""
    if path is None:
        return Config()

    config_path = Path(path)
    try:
        text = config_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {config_path}") from exc
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"could not read config {config_path}: {exc}") from exc

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"invalid JSON in {config_path}: {exc.msg} "
            f"at line {exc.lineno}, column {exc.colno}"
        ) from exc

    return _config_from_dict(payload, config_path)


def save_config(config: Config, path: Path) -> None:
    """Write a configuration as indented UTF-8 JSON."""
    config_path = Path(path)
    try:
        text = json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n"
        config_path.write_text(text, encoding="utf-8")
    except (OSError, TypeError, ValueError) as exc:
        raise ConfigError(f"could not save config {config_path}: {exc}") from exc
