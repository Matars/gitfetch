import json
import subprocess

import pytest

from conftest import make_weeks
from gitfetch.fetcher import GiteaFetcher, GitHubFetcher, GitLabFetcher


class FakeGh:
    """Stands in for subprocess.run and answers gh commands."""

    def __init__(self, repos=(), graphql=None, stderr=""):
        self.repos = list(repos)
        self.graphql = graphql
        self.stderr = stderr
        self.commands = []

    def __call__(self, cmd, **kwargs):
        self.commands.append(cmd)
        code, out = 0, ""
        if cmd[:3] == ["gh", "api", "graphql"]:
            code = 1 if self.stderr else 0
            out = json.dumps(self.graphql) if self.graphql else ""
        elif "/repos?" in cmd[2]:
            out = json.dumps(self.repos)
        elif cmd[:2] == ["gh", "api"]:
            out = json.dumps({"login": "octocat"})
        return subprocess.CompletedProcess(cmd, code, out, self.stderr)


def _activity(weeks, counts):
    item = {"title": "T", "url": "u", "number": 1,
            "repository": {"nameWithOwner": "o/r"}}
    data = {f"s{i}": {"issueCount": count, "nodes": [item] * min(count, 5)}
            for i, count in enumerate(counts)}
    data["user"] = {"contributionsCollection": {
        "contributionCalendar": {"weeks": weeks}}}
    return data


def test_github_stats(monkeypatch):
    weeks = make_weeks([0, 1, 1])
    gh = FakeGh(
        repos=[{"stargazers_count": 3, "forks_count": 1, "language": "Go"},
               {"stargazers_count": 4, "forks_count": 0, "language": None}],
        graphql={"data": _activity(weeks, [0, 12, 1, 97, 0, 2])})
    monkeypatch.setattr(subprocess, "run", gh)

    stats = GitHubFetcher().fetch_user_stats("octocat")

    assert stats["total_stars"] == 7
    assert stats["total_repos"] == 2
    assert stats["languages"] == {"Go": 100.0}
    assert stats["contribution_graph"] == weeks
    assert stats["current_streak"] == 2
    # Real totals, not the number of items that were fetched
    assert stats["pull_requests"]["open"]["total_count"] == 12
    assert len(stats["pull_requests"]["open"]["items"]) == 5
    assert stats["issues"]["assigned"]["total_count"] == 97
    assert stats["issues"]["mentions"]["items"][0] == {
        "title": "T", "url": "u", "number": 1, "repo": "o/r"}


def test_github_partial_errors_keep_the_data(monkeypatch):
    data = _activity([], [1, 0, 0, 0, 0, 0])
    data["user"] = None  # what GitHub returns for an organization
    data["s1"] = None
    monkeypatch.setattr(subprocess, "run", FakeGh(
        graphql={"data": data, "errors": [{}]}, stderr="gh: some error"))

    activity = GitHubFetcher()._fetch_activity("some-org")

    assert activity["contribution_graph"] == []
    assert activity["pull_requests"]["awaiting_review"]["total_count"] == 1
    assert activity["pull_requests"]["open"]["total_count"] == 0


def test_github_failure_is_reported(monkeypatch):
    monkeypatch.setattr(subprocess, "run", FakeGh(stderr="HTTP 502"))

    with pytest.raises(Exception, match="HTTP 502"):
        GitHubFetcher()._fetch_activity("octocat")


def _paged(pages, requested):
    def request(endpoint):
        requested.append(endpoint)
        page = int(endpoint.split("page=")[1].split("&")[0])
        return pages[page - 1] if page <= len(pages) else []
    return request


def test_gitlab_reads_all_pages_and_has_no_unknown_language(monkeypatch):
    fetcher, requested = GitLabFetcher(), []
    monkeypatch.setattr(fetcher, "_api_request", _paged(
        [[{"star_count": 1, "forks_count": 0}] * 100,
         [{"star_count": 1, "forks_count": 2}]], requested))

    stats = fetcher.fetch_user_stats("me", {"id": 7})

    assert stats["total_stars"] == stats["total_repos"] == 101
    assert stats["languages"] == {}
    assert requested[0] == "/users/7/projects?page=1&per_page=100"


def test_gitea_reads_all_pages_and_uses_percentages(monkeypatch):
    fetcher, requested = GiteaFetcher("https://codeberg.org", "t"), []
    # A server may return fewer items per page than requested
    monkeypatch.setattr(fetcher, "_api_request", _paged(
        [[{"stars_count": 1, "language": "Go"}] * 3,
         [{"stars_count": 1, "language": "C"}, {"language": ""}]],
        requested))

    stats = fetcher.fetch_user_stats("me", {"id": 7})

    assert stats["total_repos"] == 5
    assert stats["total_stars"] == 4
    assert stats["languages"] == {"Go": 75.0, "C": 25.0}
    assert requested[0] == "/users/me/repos?page=1&limit=50"


def test_github_fetches_everything_with_three_commands(monkeypatch):
    gh = FakeGh(graphql={"data": _activity([], [0] * 6)})
    monkeypatch.setattr(subprocess, "run", gh)

    user_data, stats = GitHubFetcher().fetch_all("octocat")

    assert user_data == {"login": "octocat"}
    assert stats["total_repos"] == 0
    assert len(gh.commands) == 3


def test_github_explains_a_missing_gh(monkeypatch):
    def run(cmd, **kwargs):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(Exception, match="not installed"):
        GitHubFetcher().fetch_all("octocat")


def test_github_explains_a_missing_login(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 4, "", "no"))

    with pytest.raises(Exception, match="gh auth login"):
        GitHubFetcher().fetch_all("octocat")
