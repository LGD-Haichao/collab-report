import http.client
import io
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from collab_report.github import GitHubClient, GitHubError, fetch_github_stats


class FakeClient:
    def __init__(self, pulls=None, issues=None, reviews=None):
        self.pulls = list(pulls or [])
        self.issues = list(issues or [])
        self.reviews = reviews or {}
        self.calls = []

    def get_json(self, path, params=None):
        params = dict(params or {})
        self.calls.append((path, params))
        if path.endswith("/pulls"):
            return self._page(self.pulls, params)
        if path.endswith("/issues"):
            return self._page(self.issues, params)
        if "/pulls/" in path and path.endswith("/reviews"):
            number = int(path.rsplit("/", 2)[-2])
            return self._page(self.reviews.get(number, []), params)
        raise AssertionError(f"unexpected GitHub path: {path}")

    @staticmethod
    def _page(items, params):
        page = params.get("page", 1)
        per_page = params.get("per_page", len(items) or 1)
        start = (page - 1) * per_page
        return items[start : start + per_page]


def make_pull(number, login, created_at, state="open", merged_at=None):
    return {
        "number": number,
        "user": {"login": login},
        "created_at": created_at,
        "state": state,
        "merged_at": merged_at,
    }


def make_issue(number, login, created_at):
    return {
        "number": number,
        "user": {"login": login},
        "created_at": created_at,
    }


def make_review(review_id, login, state):
    return {"id": review_id, "user": {"login": login}, "state": state}


class FetchGitHubStatsTests(unittest.TestCase):
    def test_aggregates_pull_requests_reviews_and_issues(self):
        pulls = [
            make_pull(1, "alice", "2024-01-02T10:00:00Z"),
            make_pull(
                2,
                "alice",
                "2024-01-03T10:00:00Z",
                state="closed",
                merged_at="2024-01-04T10:00:00Z",
            ),
            make_pull(3, "bob", "2024-01-04T10:00:00Z", state="closed"),
            make_pull(4, "charlie", "2024-01-05T10:00:00Z"),
        ]
        issues = [
            make_issue(10, "carol", "2024-01-06T10:00:00Z"),
            make_issue(11, "alice", "2024-01-07T10:00:00Z"),
            {**make_issue(12, "mallory", "2024-01-08T10:00:00Z"), "pull_request": {}},
        ]
        reviews = {
                1: [
                    make_review(0, "bob", "PENDING"),
                    make_review(1, "bob", "APPROVED"),
                make_review(2, "bob", "APPROVED"),
                make_review(3, "bob", "CHANGES_REQUESTED"),
                make_review(4, "carol", "COMMENTED"),
                make_review(5, "carol", "COMMENTED"),
            ],
            2: [
                make_review(6, "bob", "APPROVED"),
                make_review(7, "dave", "CHANGES_REQUESTED"),
            ],
            3: [make_review(8, "alice", "APPROVED")],
        }
        client = FakeClient(pulls=pulls, issues=issues, reviews=reviews)

        stats = fetch_github_stats("acme", "widget", client=client)

        self.assertEqual(stats.owner, "acme")
        self.assertEqual(stats.repo, "widget")
        self.assertTrue(stats.fetched_at.endswith("+00:00"))
        self.assertEqual(stats.open_pull_requests, 2)
        self.assertEqual(stats.merged_pull_requests, 1)
        self.assertEqual(stats.closed_pull_requests, 1)
        self.assertEqual(stats.reviews_submitted, 6)
        self.assertEqual(stats.issues_opened, 2)
        self.assertEqual(stats.warnings, [])
        self.assertEqual(
            [user.login for user in stats.users],
            ["alice", "bob", "carol", "charlie", "dave"],
        )

        users = {user.login: user for user in stats.users}
        self.assertEqual(users["alice"].pull_requests_opened, 2)
        self.assertEqual(users["alice"].pull_requests_merged, 1)
        self.assertEqual(users["alice"].reviews_submitted, 1)
        self.assertEqual(users["alice"].approvals, 1)
        self.assertEqual(users["alice"].issues_opened, 1)
        self.assertEqual(users["bob"].pull_requests_opened, 1)
        self.assertEqual(users["bob"].reviews_submitted, 3)
        self.assertEqual(users["bob"].approvals, 2)
        self.assertEqual(users["bob"].changes_requested, 1)
        self.assertEqual(users["carol"].reviews_submitted, 1)
        self.assertEqual(users["carol"].issues_opened, 1)
        self.assertEqual(users["dave"].changes_requested, 1)

        pull_calls = [params for path, params in client.calls if path.endswith("/pulls")]
        issue_calls = [params for path, params in client.calls if path.endswith("/issues")]
        self.assertEqual(pull_calls[0]["state"], "all")
        self.assertEqual(issue_calls[0]["state"], "all")

    def test_filters_created_dates_inclusively(self):
        pulls = [
            make_pull(1, "before", "2024-01-09T23:59:59Z"),
            make_pull(2, "alice", "2024-01-10T00:00:00Z"),
            make_pull(
                3,
                "bob",
                "2024-01-20T23:59:59Z",
                state="closed",
                merged_at="2024-01-21T00:00:01Z",
            ),
            make_pull(4, "after", "2024-01-21T00:00:00Z"),
        ]
        issues = [
            make_issue(10, "before", "2024-01-09T23:59:59Z"),
            make_issue(11, "carol", "2024-01-15T12:00:00Z"),
            make_issue(12, "after", "2024-01-21T00:00:00Z"),
        ]
        client = FakeClient(pulls=pulls, issues=issues)

        stats = fetch_github_stats(
            "acme",
            "widget",
            client=client,
            since="2024-01-10",
            until="2024-01-20",
        )

        self.assertEqual(stats.open_pull_requests, 1)
        self.assertEqual(stats.merged_pull_requests, 1)
        self.assertEqual(stats.closed_pull_requests, 0)
        self.assertEqual(stats.issues_opened, 1)
        self.assertEqual([user.login for user in stats.users], ["alice", "bob", "carol"])
        review_paths = [path for path, _ in client.calls if path.endswith("/reviews")]
        self.assertEqual(review_paths, ["/repos/acme/widget/pulls/2/reviews", "/repos/acme/widget/pulls/3/reviews"])

    def test_excludes_pull_request_objects_from_issues(self):
        pull_request_issue = {
            **make_issue(1, "alice", "2024-01-01T00:00:00Z"),
            "pull_request": {"url": "https://api.github.com/repos/acme/widget/pulls/1"},
        }
        client = FakeClient(issues=[pull_request_issue])

        stats = fetch_github_stats("acme", "widget", client=client)

        self.assertEqual(stats.issues_opened, 0)
        self.assertEqual(stats.users, [])

    def test_max_pulls_limits_results_and_adds_warning(self):
        pulls = [make_pull(number, "alice", "2024-01-01T00:00:00Z") for number in range(1, 4)]
        client = FakeClient(pulls=pulls)

        stats = fetch_github_stats(
            "acme",
            "widget",
            client=client,
            max_pulls=2,
        )

        self.assertEqual(stats.open_pull_requests, 2)
        self.assertEqual(len(stats.warnings), 1)
        self.assertIn("max_pulls=2", stats.warnings[0])

    def test_date_filter_runs_before_max_pulls(self):
        pulls = [
            make_pull(2, "new", "2024-02-01T00:00:00Z"),
            make_pull(1, "old", "2024-01-01T00:00:00Z"),
        ]
        client = FakeClient(pulls=pulls)

        stats = fetch_github_stats(
            "acme",
            "widget",
            client=client,
            until="2024-01-31",
            max_pulls=1,
        )

        self.assertEqual(stats.open_pull_requests, 1)
        self.assertEqual([user.login for user in stats.users], ["old"])
        self.assertEqual(stats.warnings, [])
        review_paths = [path for path, _ in client.calls if path.endswith("/reviews")]
        self.assertEqual(review_paths, ["/repos/acme/widget/pulls/1/reviews"])

    def test_max_pulls_does_not_limit_issues(self):
        pulls = [make_pull(1, "alice", "2024-01-01T00:00:00Z")]
        issues = [
            make_issue(10, "bob", "2024-01-01T00:00:00Z"),
            make_issue(11, "carol", "2024-01-02T00:00:00Z"),
        ]
        client = FakeClient(pulls=pulls, issues=issues)

        stats = fetch_github_stats("acme", "widget", client=client, max_pulls=1)

        self.assertEqual(stats.issues_opened, 2)
        self.assertEqual(stats.warnings, [])

    def test_issue_with_deleted_user_still_counts_in_total(self):
        issue = {
            "number": 10,
            "user": None,
            "created_at": "2024-01-01T00:00:00Z",
        }
        stats = fetch_github_stats(
            "acme", "widget", client=FakeClient(issues=[issue])
        )

        self.assertEqual(stats.issues_opened, 1)
        self.assertEqual(stats.users, [])

    def test_review_with_deleted_user_still_counts_in_total(self):
        pulls = [make_pull(1, "alice", "2024-01-01T00:00:00Z")]
        reviews = {1: [{"id": 9, "user": None, "state": "APPROVED"}]}
        stats = fetch_github_stats(
            "acme", "widget", client=FakeClient(pulls=pulls, reviews=reviews)
        )

        self.assertEqual(stats.reviews_submitted, 1)
        self.assertEqual([user.login for user in stats.users], ["alice"])

    def test_pending_review_does_not_create_user_row(self):
        pulls = [make_pull(1, "alice", "2024-01-01T00:00:00Z")]
        reviews = {1: [{"id": 9, "user": {"login": "bob"}, "state": "PENDING"}]}
        stats = fetch_github_stats(
            "acme", "widget", client=FakeClient(pulls=pulls, reviews=reviews)
        )

        self.assertEqual(stats.reviews_submitted, 0)
        self.assertEqual([user.login for user in stats.users], ["alice"])

    def test_invalid_date_bound_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "since"):
            fetch_github_stats("acme", "widget", client=FakeClient(), since="last week")
        with self.assertRaisesRegex(ValueError, "valid YYYY-MM-DD"):
            fetch_github_stats(
                "acme", "widget", client=FakeClient(), since="2024-02-30"
            )

    def test_paginates_pulls_and_warns_when_max_pages_truncates(self):
        pulls = [make_pull(number, "alice", "2024-01-01T00:00:00Z") for number in range(1, 102)]
        client = FakeClient(pulls=pulls)

        stats = fetch_github_stats(
            "acme",
            "widget",
            client=client,
            since="2099-01-01",
            max_pulls=200,
            max_pages=1,
        )

        pull_pages = [
            params["page"] for path, params in client.calls if path.endswith("/pulls")
        ]
        self.assertEqual(pull_pages, [1, 2])
        self.assertEqual(len(stats.warnings), 1)
        self.assertIn("max_pages=1", stats.warnings[0])

    def test_exact_full_last_page_is_not_reported_as_truncated(self):
        pulls = [make_pull(number, "alice", "2024-01-01T00:00:00Z") for number in range(1, 101)]
        client = FakeClient(pulls=pulls)

        stats = fetch_github_stats(
            "acme", "widget", client=client, max_pulls=200, max_pages=1
        )

        pull_pages = [
            params["page"] for path, params in client.calls if path.endswith("/pulls")
        ]
        self.assertEqual(pull_pages, [1, 2])
        self.assertEqual(stats.open_pull_requests, 100)
        self.assertEqual(stats.warnings, [])

    def test_fetches_multiple_pages_without_false_truncation_warning(self):
        pulls = [make_pull(number, "alice", "2024-01-01T00:00:00Z") for number in range(1, 102)]
        client = FakeClient(pulls=pulls)

        stats = fetch_github_stats(
            "acme",
            "widget",
            client=client,
            since="2099-01-01",
            max_pulls=200,
            max_pages=2,
        )

        pull_pages = [
            params["page"] for path, params in client.calls if path.endswith("/pulls")
        ]
        self.assertEqual(pull_pages, [1, 2])
        self.assertEqual(stats.warnings, [])


class GitHubClientTests(unittest.TestCase):
    @patch("collab_report.github.urlopen")
    def test_get_json_sends_headers_query_and_timeout(self, mocked_urlopen):
        response = MagicMock()
        response.read.return_value = b'{"ok": true}'
        response.__enter__.return_value = response
        mocked_urlopen.return_value = response
        client = GitHubClient(
            token="secret-token",
            api_base="https://example.test/api/",
            timeout=3,
        )

        result = client.get_json("/repos/acme/widget", {"state": "all", "page": 1})

        self.assertEqual(result, {"ok": True})
        request = mocked_urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://example.test/api/repos/acme/widget?state=all&page=1",
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(request.get_header("Accept"), "application/vnd.github+json")
        self.assertEqual(request.get_header("X-github-api-version"), "2022-11-28")
        self.assertTrue(request.get_header("User-agent").startswith("collab-report/"))
        self.assertEqual(mocked_urlopen.call_args.kwargs["timeout"], 3)

    @patch("collab_report.github.urlopen")
    def test_http_rate_limit_is_mapped_to_github_error(self, mocked_urlopen):
        error = urllib.error.HTTPError(
            "https://api.github.com/repos/acme/widget",
            403,
            "Forbidden",
            {
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": "1700000000",
            },
            io.BytesIO(b'{"message": "API rate limit exceeded"}'),
        )
        mocked_urlopen.side_effect = error

        with self.assertRaisesRegex(GitHubError, "rate limit.*HTTP 403"):
            GitHubClient().get_json("/repos/acme/widget")

    @patch("collab_report.github.urlopen")
    def test_http_error_includes_status_and_api_message(self, mocked_urlopen):
        error = urllib.error.HTTPError(
            "https://api.github.com/repos/acme/widget",
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"message": "Not Found"}'),
        )
        mocked_urlopen.side_effect = error

        with self.assertRaisesRegex(GitHubError, "HTTP 404: Not Found"):
            GitHubClient().get_json("/repos/acme/widget")

    @patch("collab_report.github.urlopen")
    def test_network_error_is_mapped_to_github_error(self, mocked_urlopen):
        mocked_urlopen.side_effect = urllib.error.URLError("offline")

        with self.assertRaisesRegex(GitHubError, "network error:.*offline"):
            GitHubClient().get_json("/repos/acme/widget")

    @patch("collab_report.github.urlopen")
    def test_incomplete_read_is_mapped_to_github_error(self, mocked_urlopen):
        mocked_urlopen.side_effect = http.client.IncompleteRead(b"partial")

        with self.assertRaisesRegex(GitHubError, "network error"):
            GitHubClient().get_json("/repos/acme/widget")


if __name__ == "__main__":
    unittest.main()
