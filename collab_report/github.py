"""Fetch public GitHub repository activity for contribution reports."""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Optional

from . import __version__


class GitHubError(RuntimeError):
    """Raised when a GitHub API request fails."""


@dataclass
class UserStats:
    login: str
    pull_requests_opened: int = 0
    pull_requests_merged: int = 0
    reviews_submitted: int = 0
    approvals: int = 0
    changes_requested: int = 0
    issues_opened: int = 0


@dataclass
class RepoStats:
    owner: str
    repo: str
    fetched_at: str
    open_pull_requests: int = 0
    merged_pull_requests: int = 0
    closed_pull_requests: int = 0
    reviews_submitted: int = 0
    issues_opened: int = 0
    users: list[UserStats] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def urlopen(request: urllib.request.Request, *, timeout: float) -> Any:
    """Call urllib through a wrapper so tests can patch either import path."""

    return urllib.request.urlopen(request, timeout=timeout)


class GitHubClient:
    """Small standard-library client for the GitHub REST API."""

    def __init__(
        self,
        token: Optional[str] = None,
        api_base: str = "https://api.github.com",
        timeout: float = 20,
    ) -> None:
        self.token = token
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout

    def get_json(self, path: str, params: Optional[dict] = None) -> Any:
        url = f"{self.api_base}/{path.lstrip('/')}"
        if params:
            query = urllib.parse.urlencode(
                {key: value for key, value in params.items() if value is not None},
                doseq=True,
            )
            if query:
                url = f"{url}?{query}"

        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"collab-report/{__version__}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            try:
                message = _http_error_message(exc)
                if _is_rate_limit_error(exc, message):
                    reset = ""
                    if exc.headers and exc.headers.get("X-RateLimit-Reset"):
                        reset = f"; resets at Unix timestamp {exc.headers['X-RateLimit-Reset']}"
                    raise GitHubError(
                        f"GitHub API rate limit exceeded (HTTP {exc.code}): "
                        f"{message}{reset}"
                    ) from exc
                raise GitHubError(
                    f"GitHub API request failed with HTTP {exc.code}: {message}"
                ) from exc
            finally:
                exc.close()
        except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
            raise GitHubError(f"GitHub API network error: {exc}") from exc

        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise GitHubError("GitHub API returned invalid JSON") from exc


def _http_error_message(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read()
    except (OSError, http.client.HTTPException):
        raw = b""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if raw:
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            payload = None
        if isinstance(payload, dict) and payload.get("message"):
            return str(payload["message"])
        return str(raw).strip()
    return str(exc.reason or "").strip() or "request failed"


def _is_rate_limit_error(exc: urllib.error.HTTPError, message: str) -> bool:
    if exc.code == 429:
        return True
    remaining = exc.headers.get("X-RateLimit-Remaining") if exc.headers else None
    return exc.code == 403 and (
        remaining == "0" or "rate limit" in message.casefold()
    )


def _collect_pages(
    client: GitHubClient,
    path: str,
    params: dict,
    *,
    max_pages: int,
    max_items: Optional[int] = None,
) -> tuple[list[Any], set[str]]:
    items: list[Any] = []
    truncations: set[str] = set()
    per_page = 100

    for page in range(1, max_pages + 1):
        page_params = dict(params)
        page_params.update({"page": page, "per_page": per_page})
        data = client.get_json(path, page_params)
        if not isinstance(data, list):
            raise GitHubError(f"GitHub API returned a non-list response for {path}")

        remaining = None if max_items is None else max_items - len(items)
        if remaining is not None and remaining <= 0:
            if data:
                truncations.add("max_pulls")
            break

        selected = data if remaining is None else data[:remaining]
        items.extend(selected)
        if remaining is not None and len(data) > remaining:
            truncations.add("max_pulls")

        if len(data) < per_page:
            break
        if remaining is not None and len(items) >= max_items:
            truncations.add("max_pulls")
            break
        if page == max_pages:
            probe_params = dict(params)
            probe_params.update({"page": page + 1, "per_page": per_page})
            probe = client.get_json(path, probe_params)
            if not isinstance(probe, list):
                raise GitHubError(f"GitHub API returned a non-list response for {path}")
            if probe:
                truncations.add("max_pages")
            break

    return items, truncations


def _created_day(item: dict) -> str:
    value = item.get("created_at")
    return value[:10] if isinstance(value, str) else ""


def _in_date_range(item: dict, since: Optional[str], until: Optional[str]) -> bool:
    created_day = _created_day(item)
    if not created_day:
        return True
    if since and created_day < since[:10]:
        return False
    if until and created_day > until[:10]:
        return False
    return True


def _date_day(value: Optional[str], label: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{label} must start with YYYY-MM-DD")
    day = value[:10]
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError(f"{label} must start with a valid YYYY-MM-DD date") from exc
    return day


def _login(entity: Any) -> str:
    if isinstance(entity, dict):
        login = entity.get("login")
        return login if isinstance(login, str) else ""
    return ""


def _user_bucket(users: dict[str, UserStats], login: str) -> Optional[UserStats]:
    if not login:
        return None
    key = login.casefold()
    if key not in users:
        users[key] = UserStats(login=login)
    return users[key]


def _count_pull_request(stats: RepoStats, pull: dict, users: dict[str, UserStats]) -> None:
    merged = bool(pull.get("merged_at") or pull.get("merged"))
    state = str(pull.get("state", "")).lower()
    if merged:
        stats.merged_pull_requests += 1
    elif state == "open":
        stats.open_pull_requests += 1
    elif state == "closed":
        stats.closed_pull_requests += 1

    author = _user_bucket(users, _login(pull.get("user")))
    if author is not None:
        author.pull_requests_opened += 1
        if merged:
            author.pull_requests_merged += 1


def _count_reviews(
    client: GitHubClient,
    path: str,
    stats: RepoStats,
    users: dict[str, UserStats],
    max_pages: int,
) -> list[str]:
    reviews, truncations = _collect_pages(
        client,
        path,
        {},
        max_pages=max_pages,
    )
    warnings: list[str] = []
    if "max_pages" in truncations:
        warnings.append(f"Reviews for {path} were truncated at max_pages={max_pages}.")

    seen: set[tuple[str, str, str]] = set()
    for review in reviews:
        if not isinstance(review, dict):
            continue
        state = str(review.get("state", "")).upper()
        if not state or state == "PENDING":
            continue
        reviewer = _user_bucket(users, _login(review.get("user")))
        reviewer_key = (
            reviewer.login.casefold()
            if reviewer is not None
            else f"id:{review.get('id', 'unknown')}"
        )
        key = (reviewer_key, state)
        if key in seen:
            continue
        seen.add(key)

        stats.reviews_submitted += 1
        if reviewer is not None:
            reviewer.reviews_submitted += 1
            if state == "APPROVED":
                reviewer.approvals += 1
            elif state == "CHANGES_REQUESTED":
                reviewer.changes_requested += 1

    return warnings


def fetch_github_stats(
    owner: str,
    repo: str,
    *,
    token: Optional[str] = None,
    client: Optional[GitHubClient] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    max_pulls: int = 50,
    max_pages: int = 5,
) -> RepoStats:
    """Fetch and aggregate pull requests, reviews, and issues for a repository."""

    if max_pulls < 0:
        raise ValueError("max_pulls must be non-negative")
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")
    since = _date_day(since, "since")
    until = _date_day(until, "until")

    api = client or GitHubClient(token=token)
    stats = RepoStats(
        owner=owner,
        repo=repo,
        fetched_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )
    users: dict[str, UserStats] = {}
    base_path = f"/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}"

    pulls, pull_truncations = _collect_pages(
        api,
        f"{base_path}/pulls",
        {"state": "all", "sort": "created", "direction": "desc"},
        max_pages=max_pages,
    )
    if "max_pulls" in pull_truncations:
        stats.warnings.append(
            f"Pull request results were truncated at max_pulls={max_pulls}."
        )
    if "max_pages" in pull_truncations:
        stats.warnings.append(
            f"Pull request results were truncated at max_pages={max_pages}."
        )

    pulls_in_range = [
        pull
        for pull in pulls
        if isinstance(pull, dict) and _in_date_range(pull, since, until)
    ]
    if len(pulls_in_range) > max_pulls:
        stats.warnings.append(
            f"Pull requests in the requested range were truncated at max_pulls={max_pulls}."
        )
        pulls_in_range = pulls_in_range[:max_pulls]

    for pull in pulls_in_range:
        _count_pull_request(stats, pull, users)
        number = pull.get("number")
        if number is not None:
            stats.warnings.extend(
                _count_reviews(
                    api,
                    f"{base_path}/pulls/{number}/reviews",
                    stats,
                    users,
                    max_pages,
                )
            )

    issues, issue_truncations = _collect_pages(
        api,
        f"{base_path}/issues",
        {"state": "all"},
        max_pages=max_pages,
    )
    if "max_pages" in issue_truncations:
        stats.warnings.append(
            f"Issue results were truncated at max_pages={max_pages}."
        )

    for issue in issues:
        if not isinstance(issue, dict) or "pull_request" in issue:
            continue
        if not _in_date_range(issue, since, until):
            continue
        stats.issues_opened += 1
        author = _user_bucket(users, _login(issue.get("user")))
        if author is not None:
            author.issues_opened += 1

    stats.users = sorted(users.values(), key=lambda user: user.login.casefold())
    return stats
