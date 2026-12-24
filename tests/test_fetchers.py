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


def _by_repository(*entries):
    return [{"repository": {"nameWithOwner": name},
             "contributions": {"nodes": [{"occurredAt": time}]}}
            for name, time in entries]


def _activity(weeks, issues=0, pull_requests=0, drafts=0):
    """Answers for both GraphQL queries in one."""
    return {
        "user": {"contributionsCollection": {
            "contributionCalendar": {"weeks": weeks},
            "commitContributionsByRepository": _by_repository(
                ("o/old", "2025-01-01"), ("o/both", "2025-02-01")),
            "pullRequestContributionsByRepository": _by_repository(
                ("o/both", "2025-06-01"), ("o/hidden", "2025-05-01")),
        }},
        "repo0": {"issues": {"totalCount": issues},
                  "pullRequests": {"totalCount": pull_requests}},
        "drafts0": {"issueCount": drafts},
        "repo1": None,  # Not accessible
        "repo2": {"issues": {"totalCount": 0},
                  "pullRequests": {"totalCount": 0}},
        "drafts2": None,
    }


def test_github_stats(monkeypatch):
    weeks = make_weeks([0, 1, 1])
    gh = FakeGh(
        repos=[{"stargazers_count": 3, "forks_count": 1, "language": "Go"},
               {"stargazers_count": 4, "forks_count": 0, "language": None}],
        graphql={"data": _activity(weeks, 97, 12, 5)})
    monkeypatch.setattr(subprocess, "run", gh)

    stats = GitHubFetcher().fetch_user_stats("octocat")

    assert stats["total_stars"] == 7
    assert stats["total_repos"] == 2
    assert stats["languages"] == {"Go": 100.0}
    assert stats["contribution_graph"] == weeks
    assert stats["current_streak"] == 2
    # Most recent first, each repository once
    assert stats["active_repos"] == [
        {"name": "o/both", "open_issues": 97, "ready_prs": 7, "draft_prs": 5},
        {"name": "o/old", "open_issues": 0, "ready_prs": 0, "draft_prs": 0}]


def test_github_organizations_have_no_activity(monkeypatch):
    monkeypatch.setattr(subprocess, "run", FakeGh(
        graphql={"data": {"user": None, "x": 1}, "errors": [{}]},
        stderr="gh: Could not resolve to a User"))

    assert GitHubFetcher()._fetch_activity("some-org") == {
        "contribution_graph": [], "active_repos": []}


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


def test_gitlab_active_repos(monkeypatch):
    fetcher = GitLabFetcher()

    def request(endpoint, *options):
        if endpoint != "graphql":
            assert endpoint.startswith("/users/7/events")
            return [{"project_id": 2}, {"project_id": None},
                    {"project_id": 1}, {"project_id": 2}, {"project_id": 3}]
        # Not in the requested order, and without the inaccessible project 3
        return {"data": {"projects": {"nodes": [
            {"id": "gid://gitlab/Project/1", "fullPath": "a/one",
             "issues": None, "open": {"count": 0}, "drafts": {"count": 0}},
            {"id": "gid://gitlab/Project/2", "fullPath": "a/two",
             "issues": {"count": 4}, "open": {"count": 3},
             "drafts": {"count": 1}}]}}}
    monkeypatch.setattr(fetcher, "_api_request", request)

    assert fetcher._fetch_active_repos(7) == [
        {"name": "a/two", "open_issues": 4, "ready_prs": 2, "draft_prs": 1},
        {"name": "a/one", "open_issues": 0, "ready_prs": 0, "draft_prs": 0}]


def test_gitea_active_repos(monkeypatch):
    fetcher = GiteaFetcher("https://codeberg.org", "t")

    def repo(name, issues, pulls):
        return {"repo": {"full_name": name, "open_issues_count": issues,
                         "open_pr_counter": pulls}}

    def request(endpoint):
        if "/activities/" in endpoint:
            return [repo("a/one", 5, 2), {"repo": None}, repo("a/one", 5, 2),
                    repo("a/slow", 1, 9), repo("a/quiet", 0, 0)]
        if "a/slow" in endpoint:
            raise Exception("timed out")
        assert "/repos/a/one/issues?" in endpoint
        return [{"pull_request": {"draft": True}},
                {"pull_request": {"draft": False}}
                ] if "page=1&" in endpoint else []
    monkeypatch.setattr(fetcher, "_api_request", request)

    assert fetcher._fetch_active_repos("me") == [
        {"name": "a/one", "open_issues": 5, "ready_prs": 1, "draft_prs": 1},
        {"name": "a/slow", "open_issues": 1, "ready_prs": None,
         "draft_prs": None},
        {"name": "a/quiet", "open_issues": 0, "ready_prs": 0, "draft_prs": 0}]


@pytest.mark.parametrize("fetcher", [
    GitLabFetcher(), GiteaFetcher("https://codeberg.org", "t")])
def test_statistics_work_without_active_repos(monkeypatch, fetcher):
    def request(endpoint, *options):
        if "events" in endpoint or "activities" in endpoint:
            raise Exception("404")
        return []
    monkeypatch.setattr(fetcher, "_api_request", request)

    stats = fetcher.fetch_user_stats("me", {"id": 7})

    assert stats["active_repos"] == []


def test_github_fetches_everything_with_four_commands(monkeypatch):
    gh = FakeGh(graphql={"data": _activity([])})
    monkeypatch.setattr(subprocess, "run", gh)

    user_data, stats = GitHubFetcher().fetch_all("octocat")

    assert user_data == {"login": "octocat"}
    assert stats["total_repos"] == 0
    assert len(gh.commands) == 4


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
