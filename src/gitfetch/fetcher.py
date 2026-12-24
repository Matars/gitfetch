"""
Git data fetcher for various git hosting providers
"""

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Dict, Any, Tuple
import subprocess
import json
import os
import re

from .stats import calculate_streaks, language_percentages


MAX_ACTIVE_REPOS = 8


class BaseFetcher(ABC):
    """Abstract base class for git hosting provider fetchers."""

    def __init__(self, token: Optional[str] = None):
        """
        Initialize the fetcher.

        Args:
            token: Optional authentication token
        """
        self.token = token

    @abstractmethod
    def get_authenticated_user(self) -> str:
        """
        Get the authenticated username.

        Returns:
            The login of the authenticated user
        """
        pass

    @abstractmethod
    def fetch_user_data(self, username: str) -> Dict[str, Any]:
        """
        Fetch basic user profile data.

        Args:
            username: Username to fetch data for

        Returns:
            Dictionary containing user profile data
        """
        pass

    @abstractmethod
    def fetch_user_stats(self, username: str, user_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Fetch detailed statistics for a user.

        Args:
            username: Username to fetch stats for
            user_data: Optional pre-fetched user data

        Returns:
            Dictionary containing user statistics
        """
        pass

    def fetch_all(self, username: str) -> Tuple[Dict[str, Any],
                                                Dict[str, Any]]:
        """
        Fetch both the profile and the statistics of a user.

        Args:
            username: Username to fetch data for

        Returns:
            Tuple of (user_data, stats)
        """
        user_data = self.fetch_user_data(username)
        return user_data, self.fetch_user_stats(username, user_data)

    def _fetch_all_pages(self, endpoint: str, page_size: str) -> list:
        """
        Fetch every page of a REST endpoint that returns a list.

        Reads until an empty page, because a server may return fewer items
        per page than requested.

        Args:
            endpoint: API endpoint without query parameters
            page_size: Query parameter that sets the items per page

        Returns:
            Items of all pages
        """
        items: list = []
        page = 1
        while True:
            batch = self._api_request(f'{endpoint}?page={page}&{page_size}')
            if not batch:
                return items
            items.extend(batch)
            page += 1

    def _fetch_active_repos(self, user: Any) -> list:
        """
        Fetch the repositories a user was active in, most recent first.

        Args:
            user: What the provider identifies the user by

        Returns:
            Dictionaries with name, open_issues, ready_prs and draft_prs
        """
        return []

    def _fetch_active_repos_or_none(self, user: Any) -> list:
        """Fetch the active repositories, or nothing if that fails."""
        try:
            return self._fetch_active_repos(user)
        except Exception:
            # Older servers may not support this. The rest is still useful.
            return []

    @staticmethod
    def _build_contribution_graph_from_git(repo_path: str = ".") -> list:
        """
        Build contribution graph from local .git history.

        Args:
            repo_path: Path to the git repository (default: current dir)

        Returns:
            List of weeks with contribution data
        """
        from datetime import datetime, timedelta
        import collections

        try:
            # Get commit dates
            result = subprocess.run(
                ['git', 'log', '--pretty=format:%ai', '--all'],
                capture_output=True, text=True, cwd=repo_path
            )
            if result.returncode != 0:
                return []

            commits = result.stdout.strip().split('\n')
            if not commits or commits == ['']:
                return []

            # Parse dates and count commits per day
            commit_counts = collections.Counter()
            for commit in commits:
                if commit:
                    date_str = commit.split(' ')[0]  # YYYY-MM-DD
                    commit_counts[date_str] += 1

            # Get date range (last year)
            end_date = datetime.now().date()
            start_date = end_date - timedelta(days=365)

            # Build weeks
            weeks = []
            current_date = start_date
            while current_date <= end_date:
                week = {'contributionDays': []}
                for i in range(7):
                    day_date = current_date + timedelta(days=i)
                    if day_date > end_date:
                        break
                    count = commit_counts.get(day_date.isoformat(), 0)
                    week['contributionDays'].append({
                        'contributionCount': count,
                        'date': day_date.isoformat()
                    })
                if week['contributionDays']:
                    weeks.append(week)
                current_date += timedelta(days=7)

            return weeks

        except Exception:
            return []


def _active_repo(name: str, issues: int, pull_requests: int,
                 drafts: Optional[int]) -> Dict[str, Any]:
    """
    Return the entry of a repository in the statistics.

    The numbers of pull requests are None if the drafts are unknown.
    """
    return {
        'name': name,
        'open_issues': issues,
        'ready_prs': (None if drafts is None
                      else max(0, pull_requests - drafts)),
        'draft_prs': drafts,
    }


class GitHubFetcher(BaseFetcher):
    """Fetches GitHub user data and statistics using GitHub CLI."""

    def __init__(self, token: Optional[str] = None):
        """
        Initialize the GitHub fetcher.

        Args:
            token: Optional GitHub personal access token
        """
        super().__init__(token)

    def _build_env(self) -> dict:
        """
        Build environment dict with token if available.

        Returns:
            Environment dict for subprocess calls
        """
        env = os.environ.copy()
        if self.token:
            env['GH_TOKEN'] = self.token
        return env

    def _run_gh(self, args: list) -> 'subprocess.CompletedProcess':
        """
        Run a gh command.

        Whether gh is logged in is only checked after a failure, because
        checking takes about as long as a request.

        Args:
            args: Arguments for gh

        Returns:
            The finished process, which may have failed
        """
        try:
            result = subprocess.run(
                ['gh', *args],
                capture_output=True,
                text=True,
                timeout=30,
                env=self._build_env()
            )
            if result.returncode != 0:
                status = subprocess.run(
                    ['gh', 'auth', 'status'],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    env=self._build_env()
                )
                if status.returncode != 0:
                    raise Exception(
                        "GitHub CLI is not authenticated. "
                        "Run: gh auth login")
            return result
        except FileNotFoundError:
            raise Exception(
                "GitHub CLI (gh) is not installed. "
                "See https://github.com/cli/cli#installation, "
                "then run: gh auth login")
        except subprocess.TimeoutExpired:
            raise Exception("GitHub API request timed out")

    def get_authenticated_user(self) -> str:
        """
        Get the authenticated username.

        Returns:
            The login of the authenticated user
        """
        try:
            result = subprocess.run(
                ['gh', 'auth', 'status', '--json', 'hosts'],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode != 0:
                try:
                    yml = open(os.path.expanduser(
                        "~/.config/gh/hosts.yml"), 'r').read()
                    user = re.findall(" +user: +(.*)", yml)
                    if len(user) != 0:
                        return user[0]
                    else:
                        raise Exception("Failed to get auth status")
                except FileNotFoundError:
                    raise Exception("Failed to get auth status")

            data = json.loads(result.stdout)
            hosts = data.get('hosts', {})
            github_com = hosts.get('github.com', [])
            if github_com and len(github_com) > 0:
                return github_com[0]['login']
            else:
                raise Exception("No GitHub.com auth found")
        except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError):
            raise Exception("Could not determine authenticated user")

    def _gh_api(self, endpoint: str, method: str = "GET") -> Any:
        """
        Call GitHub API using gh CLI.

        Args:
            endpoint: API endpoint (e.g., '/users/octocat')
            method: HTTP method

        Returns:
            Parsed JSON response
        """
        result = self._run_gh(['api', endpoint, '-X', method])
        if result.returncode != 0:
            raise Exception(f"gh api failed: {result.stderr}")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as e:
            raise Exception(f"Failed to parse GitHub API response: {e}")

    def fetch_user_data(self, username: str) -> Dict[str, Any]:
        """
        Fetch basic user profile data from GitHub.

        Args:
            username: GitHub username

        Returns:
            Dictionary containing user profile data
        """
        return self._gh_api(f'/users/{username}')

    def fetch_all(self, username: str) -> Tuple[Dict[str, Any],
                                                Dict[str, Any]]:
        """Fetch the profile and the statistics at the same time."""
        with ThreadPoolExecutor(max_workers=2) as executor:
            user_data = executor.submit(self.fetch_user_data, username)
            stats = executor.submit(self.fetch_user_stats, username)
            return user_data.result(), stats.result()

    def fetch_user_stats(self, username: str, user_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Fetch detailed statistics for a GitHub user.

        Args:
            username: GitHub username
            user_data: Optional pre-fetched user data to avoid duplicate API call

        Returns:
            Dictionary containing user statistics
        """
        with ThreadPoolExecutor(max_workers=2) as executor:
            pending_repos = executor.submit(self._fetch_repos, username)
            pending_activity = executor.submit(self._fetch_activity, username)
            repos = pending_repos.result()
            activity = pending_activity.result()

        total_stars = sum(repo.get('stargazers_count', 0) for repo in repos)
        total_forks = sum(repo.get('forks_count', 0) for repo in repos)
        languages = language_percentages(
            repo.get('language') for repo in repos)

        contrib_graph = activity['contribution_graph']

        return {
            'total_stars': total_stars,
            'total_forks': total_forks,
            'total_repos': len(repos),
            'languages': languages,
            'contribution_graph': contrib_graph,
            # Include current streak so it gets cached and reused by display
            'current_streak': calculate_streaks(contrib_graph)[0],
            'active_repos': activity['active_repos'],
        }

    def _fetch_repos(self, username: str) -> list:
        """
        Fetch all public repositories for a user.

        Args:
            username: GitHub username

        Returns:
            List of repository data
        """
        repos = []
        page = 1
        per_page = 100

        while True:
            endpoint = (
                f'/users/{username}/repos?page={page}'
                f'&per_page={per_page}&type=owner&sort=updated'
            )
            data = self._gh_api(endpoint)

            if not data:
                break

            repos.extend(data)
            page += 1

            # Stop if we got less than a full page
            if len(data) < per_page:
                break

        return repos

    def _fetch_activity(self, username: str) -> Dict[str, Any]:
        """
        Fetch the contribution graph and the active repositories of a user.

        Args:
            username: GitHub username

        Returns:
            Dictionary with contribution_graph and active_repos
        """
        kinds = ['commit', 'issue', 'pullRequest', 'pullRequestReview']
        by_repository = ' '.join(
            f'{kind}ContributionsByRepository(maxRepositories: 100) '
            '{ ...latest }'.replace('...latest', f"""
              repository {{ nameWithOwner }}
              contributions(first: 1, orderBy: {{
                {'field: OCCURRED_AT, ' if kind == 'commit' else ''}
                direction: DESC
              }}) {{ nodes {{ occurredAt }} }}
            """)
            for kind in kinds)
        query = f"""
        query($login: String!) {{
          user(login: $login) {{
            contributionsCollection {{
              contributionCalendar {{
                weeks {{ contributionDays {{ contributionCount date }} }}
              }}
              {by_repository}
            }}
          }}
        }}
        """
        # The user is null for organizations, which have no graph
        user = self._graphql(query, {'login': username}).get('user') or {}
        contributions = user.get('contributionsCollection') or {}

        last_active: Dict[str, str] = {}
        for kind in kinds:
            for entry in contributions.get(
                    f'{kind}ContributionsByRepository') or []:
                name = entry['repository']['nameWithOwner']
                for node in entry['contributions']['nodes']:
                    last_active[name] = max(
                        node['occurredAt'], last_active.get(name, ''))
        names = sorted(last_active, key=lambda name: last_active[name],
                       reverse=True)

        return {
            'contribution_graph': (contributions.get(
                'contributionCalendar') or {}).get('weeks', []),
            'active_repos': self._fetch_active_repos(
                names[:MAX_ACTIVE_REPOS]),
        }

    def _fetch_active_repos(self, names: list) -> list:
        """
        Fetch the open issues and pull requests of repositories.

        Args:
            names: Repositories as owner/name

        Returns:
            Dictionaries with name, open_issues, ready_prs and draft_prs
        """
        if not names:
            return []

        variables = {}
        fields = []
        for i, full_name in enumerate(names):
            owner, name = full_name.split('/')
            variables.update({
                f'owner{i}': owner, f'name{i}': name,
                f'drafts{i}': f'repo:{full_name} is:pr is:open draft:true'})
            fields.append(f"""
              repo{i}: repository(owner: $owner{i}, name: $name{i}) {{
                issues(states: OPEN) {{ totalCount }}
                pullRequests(states: OPEN) {{ totalCount }}
              }}
              drafts{i}: search(type: ISSUE, query: $drafts{i}) {{
                issueCount
              }}
            """)
        declarations = ', '.join(f'${name}: String!' for name in variables)
        data = self._graphql(
            f"query({declarations}) {{ {' '.join(fields)} }}", variables)

        repos = []
        for i, name in enumerate(names):
            repo = data.get(f'repo{i}')
            if repo:
                repos.append(_active_repo(
                    name, repo['issues']['totalCount'],
                    repo['pullRequests']['totalCount'],
                    (data.get(f'drafts{i}') or {}).get('issueCount', 0)))
        return repos

    def _graphql(self, query: str, variables: Dict[str, str]) -> Dict[str, Any]:
        """
        Run a GraphQL query using gh CLI.

        GitHub can answer with both data and errors, for example when one
        organization blocks the token. Whatever data came back is returned.

        Args:
            query: GraphQL query
            variables: String variables used by the query

        Returns:
            The data part of the response
        """
        args = ['api', 'graphql', '-f', f'query={query}']
        for name, value in variables.items():
            args.extend(['-f', f'{name}={value}'])
        result = self._run_gh(args)

        try:
            data = json.loads(result.stdout).get('data')
        except (json.JSONDecodeError, AttributeError):
            data = None
        if not data:
            raise Exception(f"GitHub GraphQL query failed: {result.stderr}")
        return data


class GitLabFetcher(BaseFetcher):
    """Fetches GitLab user data and statistics."""

    def __init__(self, base_url: str = "https://gitlab.com",
                 token: Optional[str] = None):
        """
        Initialize the GitLab fetcher.

        Args:
            base_url: GitLab instance base URL
            token: Optional GitLab personal access token
        """
        super().__init__(token)
        self.base_url = base_url.rstrip('/')
        self.api_base = f"{self.base_url}/api/v4"

    def _build_env(self) -> dict:
        """
        Build environment dict with token if available.

        Returns:
            Environment dict for subprocess calls
        """
        env = os.environ.copy()
        if self.token:
            env['GITLAB_TOKEN'] = self.token
        return env

    def get_authenticated_user(self) -> str:
        """
        Get the authenticated GitLab username.

        Returns:
            The username of the authenticated user
        """
        try:
            result = subprocess.run(
                ['glab', 'api', '/user'],
                capture_output=True,
                text=True,
                timeout=10,
                env=self._build_env()
            )
            if result.returncode != 0:
                raise Exception("Failed to get user info")

            data = json.loads(result.stdout)
            return data.get('username', '')
        except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError):
            raise Exception("Could not determine authenticated user")

    def _api_request(self, endpoint: str, *options: str) -> Any:
        """
        Make API request to GitLab.

        Args:
            endpoint: API endpoint
            options: More options for glab api

        Returns:
            Parsed JSON response
        """
        cmd = ['glab', 'api', endpoint, *options]
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                env=self._build_env()
            )
            if result.returncode != 0:
                raise Exception(f"API request failed: {result.stderr}")
            return json.loads(result.stdout)
        except FileNotFoundError:
            raise Exception(
                "GitLab CLI (glab) is not installed. "
                "See https://gitlab.com/gitlab-org/cli, "
                "then run: glab auth login")
        except subprocess.TimeoutExpired:
            raise Exception("GitLab API request timed out")
        except json.JSONDecodeError as e:
            raise Exception(f"Failed to parse API response: {e}")

    def fetch_user_data(self, username: str) -> Dict[str, Any]:
        """
        Fetch basic user profile data from GitLab.

        Args:
            username: GitLab username

        Returns:
            Dictionary containing user profile data
        """
        return self._api_request(f'/users?username={username}')[0]

    def fetch_user_stats(self, username: str, user_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Fetch detailed statistics for a GitLab user.

        Args:
            username: GitLab username
            user_data: Optional pre-fetched user data

        Returns:
            Dictionary containing user statistics
        """
        if not user_data:
            user_data = self.fetch_user_data(username)

        user_id = user_data.get('id')

        # Fetch user's projects
        repos = self._fetch_all_pages(f'/users/{user_id}/projects', 'per_page=100')

        total_stars = sum(repo.get('star_count', 0) for repo in repos)
        total_forks = sum(repo.get('forks_count', 0) for repo in repos)

        # GitLab doesn't have contribution graphs like GitHub
        # Return simplified stats
        return {
            'total_stars': total_stars,
            'total_forks': total_forks,
            'total_repos': len(repos),
            # The project list does not include languages
            'languages': {},
            'contribution_graph': [],  # Not available
            'active_repos': self._fetch_active_repos_or_none(user_id),
        }


    def _fetch_active_repos(self, user: Any) -> list:
        """Fetch the projects of the user's last 100 events."""
        events = self._api_request(f'/users/{user}/events?per_page=100')
        # Without duplicates, in the order of the events
        ids = list(dict.fromkeys(
            f"gid://gitlab/Project/{event['project_id']}"
            for event in events if event.get('project_id')))
        if not ids:
            return []

        ids = ids[:MAX_ACTIVE_REPOS]
        query = f"""query {{ projects(ids: {json.dumps(ids)}) {{ nodes {{
            id fullPath
            issues(state: opened) {{ count }}
            open: mergeRequests(state: opened) {{ count }}
            drafts: mergeRequests(state: opened, draft: true) {{ count }}
        }} }} }}"""
        response = self._api_request('graphql', '-f', f'query={query}')
        projects = {node['id']: node
                    for node in response['data']['projects']['nodes']}

        def count(project: dict, field: str) -> int:
            # The field is null if the project has it turned off
            return (project[field] or {}).get('count', 0)

        return [
            _active_repo(projects[i]['fullPath'],
                         count(projects[i], 'issues'),
                         count(projects[i], 'open'),
                         count(projects[i], 'drafts'))
            for i in ids if i in projects]


class GiteaFetcher(BaseFetcher):
    """Fetches Gitea/Forgejo/Codeberg user data and statistics."""

    def __init__(self, base_url: str, token: Optional[str] = None):
        """
        Initialize the Gitea fetcher.

        Args:
            base_url: Gitea instance base URL (required)
            token: Optional Gitea personal access token
        """
        super().__init__(token)
        self.base_url = base_url.rstrip('/')
        self.api_base = f"{self.base_url}/api/v1"

    def get_authenticated_user(self) -> str:
        """
        Get the authenticated Gitea username.

        Returns:
            The username of the authenticated user
        """
        if not self.token:
            raise Exception("Token required for Gitea authentication")

        try:
            import requests
            headers = {'Authorization': f'token {self.token}'}
            response = requests.get(
                f'{self.api_base}/user', headers=headers, timeout=10)
            response.raise_for_status()
            data = response.json()
            return data.get('login', '')
        except Exception as e:
            raise Exception(f"Could not get authenticated user: {e}")

    def _api_request(self, endpoint: str) -> Any:
        """
        Make API request to Gitea.

        Args:
            endpoint: API endpoint

        Returns:
            Parsed JSON response
        """
        if not self.token:
            raise Exception("Token required for Gitea API")

        try:
            import requests
            headers = {'Authorization': f'token {self.token}'}
            response = requests.get(
                f'{self.api_base}{endpoint}', headers=headers, timeout=30)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            raise Exception(f"Gitea API request failed: {e}")

    def fetch_user_data(self, username: str) -> Dict[str, Any]:
        """
        Fetch basic user profile data from Gitea.

        Args:
            username: Gitea username

        Returns:
            Dictionary containing user profile data
        """
        return self._api_request(f'/users/{username}')

    def fetch_user_stats(self, username: str, user_data=None):
        """
        Fetch detailed statistics for a Gitea user.

        Args:
            username: Gitea username
            user_data: Optional pre-fetched user data

        Returns:
            Dictionary containing user statistics
        """
        if not user_data:
            user_data = self.fetch_user_data(username)

        # Fetch user's repositories
        repos = self._fetch_all_pages(f'/users/{username}/repos', 'limit=50')

        total_stars = sum(repo.get('stars_count', 0) for repo in repos)
        total_forks = sum(repo.get('forks_count', 0) for repo in repos)

        languages = language_percentages(
            repo.get('language') for repo in repos)

        # Gitea doesn't have contribution graphs like GitHub
        return {
            'total_stars': total_stars,
            'total_forks': total_forks,
            'total_repos': len(repos),
            'languages': languages,
            'contribution_graph': [],  # Not available
            'active_repos': self._fetch_active_repos_or_none(username),
        }


    def _fetch_active_repos(self, user: Any) -> list:
        """Fetch the repositories of the user's last 50 activities."""
        activities = self._api_request(
            f'/users/{user}/activities/feeds?only-performed-by=true&limit=50')
        repos: Dict[str, Any] = {}
        for activity in activities:
            repo = activity.get('repo')  # Null if it was deleted
            if repo:
                repos.setdefault(repo['full_name'], repo)

        def with_drafts(repo: dict) -> dict:
            count = repo.get('open_pr_counter', 0)
            drafts: Optional[int] = 0
            if count:
                try:
                    # Much faster than /pulls, which includes the branches
                    pulls = self._fetch_all_pages(
                        f"/repos/{repo['full_name']}/issues",
                        'type=pulls&state=open&limit=50')
                    count = len(pulls)
                    drafts = sum(bool((pull.get('pull_request') or {})
                                      .get('draft')) for pull in pulls)
                except Exception:
                    drafts = None
            return _active_repo(repo['full_name'],
                                repo.get('open_issues_count', 0),
                                count, drafts)

        with ThreadPoolExecutor(max_workers=MAX_ACTIVE_REPOS) as executor:
            return list(executor.map(
                with_drafts, list(repos.values())[:MAX_ACTIVE_REPOS]))


class SourcehutFetcher(BaseFetcher):
    """Fetches Sourcehut user data and statistics."""

    def __init__(self, base_url: str = "https://git.sr.ht", token: Optional[str] = None):
        """
        Initialize the Sourcehut fetcher.

        Args:
            base_url: Sourcehut instance base URL
            token: Optional Sourcehut personal access token
        """
        super().__init__(token)
        self.base_url = base_url.rstrip('/')

    def get_authenticated_user(self) -> str:
        """
        Get the authenticated Sourcehut username.

        Returns:
            The username of the authenticated user
        """
        if not self.token:
            raise Exception("Token required for Sourcehut authentication")

        # Sourcehut uses GraphQL API
        try:
            import requests
            query = """
            query {
                me {
                    username
                }
            }
            """
            headers = {'Authorization': f'Bearer {self.token}'}
            response = requests.post(
                f'{self.base_url}/query',
                json={'query': query},
                headers=headers,
                timeout=10
            )
            response.raise_for_status()
            data = response.json()
            return data.get('data', {}).get('me', {}).get('username', '')
        except Exception as e:
            raise Exception(f"Could not get authenticated user: {e}")

    def fetch_user_data(self, username: str) -> Dict[str, Any]:
        """
        Fetch basic user profile data from Sourcehut.

        Args:
            username: Sourcehut username

        Returns:
            Dictionary containing user profile data
        """
        # Sourcehut GraphQL query for user
        query = f"""
        query {{
            user(username: "{username}") {{
                username
                name
                bio
                location
                website
            }}
        }}
        """
        try:
            import requests
            headers = {
                'Authorization': f'Bearer {self.token}'} if self.token else {}
            response = requests.post(
                f'{self.base_url}/query',
                json={'query': query},
                headers=headers,
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            return data.get('data', {}).get('user', {})
        except Exception as e:
            raise Exception(f"Sourcehut API request failed: {e}")

    def fetch_user_stats(self, username: str, user_data=None):
        """
        Fetch detailed statistics for a Sourcehut user.

        Fetches the authenticated user's own repositories and their commit logs
        via GraphQL, filtering commits by matching author email.

        Args:
            username: Sourcehut username
            user_data: Optional pre-fetched user data

        Returns:
            Dictionary containing user statistics
        """
        if not self.token:
            return {
                'total_stars': 0,
                'total_forks': 0,
                'total_repos': 0,
                'languages': {},
                'contribution_graph': [],
            }

        import requests
        headers = {'Authorization': f'Bearer {self.token}'}

        # Step 1: get the user's own email from the 'me' query
        me_query = """
        query {
            me {
                username
                email
            }
        }
        """
        try:
            resp = requests.post(
                f'{self.base_url}/query',
                json={'query': me_query},
                headers=headers,
                timeout=10
            )
            resp.raise_for_status()
            me_data = resp.json().get('data', {}).get('me', {})
            user_email = me_data.get('email', '')
            auth_username = me_data.get('username', username)
        except Exception:
            user_email = ''
            auth_username = username

        # Step 2: fetch repos for the authenticated user
        repo_query = """
        query {
            me {
                repositories(filter: { count: 100 }) {
                    results {
                        name
                        log {
                            cursor
                            results {
                                id
                                author {
                                    email
                                    time
                                }
                            }
                        }
                    }
                }
            }
        }
        """
        try:
            resp = requests.post(
                f'{self.base_url}/query',
                json={'query': repo_query},
                headers=headers,
                timeout=30
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            raise Exception(f"Sourcehut API request failed: {e}")

        repos = (data.get('data', {}).get('me', {})
                     .get('repositories', {}).get('results', []))

        total_repos = len(repos)
        commit_timestamps = []
        languages = {}

        for repo in repos:
            repo_name = repo.get('name', '')
            log = repo.get('log', {})
            commits = log.get('results', [])
            cursor = log.get('cursor')

            # Process first page of commits
            self._process_sourcehut_commits(
                commits, user_email, commit_timestamps, languages
            )

            # Paginate through remaining commit pages
            while cursor:
                page_query = f"""
                query {{
                    me {{
                        repository(name: "{repo_name}") {{
                            log(cursor: "{cursor}") {{
                                cursor
                                results {{
                                    id
                                    author {{
                                        email
                                        time
                                    }}
                                }}
                            }}
                        }}
                    }}
                }}
                """
                try:
                    resp = requests.post(
                        f'{self.base_url}/query',
                        json={'query': page_query},
                        headers=headers,
                        timeout=30
                    )
                    resp.raise_for_status()
                    page_data = resp.json()
                    page_log = (page_data.get('data', {}).get('me', {})
                                        .get('repository', {}).get('log', {}))
                    page_commits = page_log.get('results', [])
                    cursor = page_log.get('cursor')
                    self._process_sourcehut_commits(
                        page_commits, user_email, commit_timestamps, languages
                    )
                except Exception:
                    break  # Stop pagination on error

        # Build contribution graph from timestamps
        contrib_graph = self._build_sourcehut_contribution_graph(commit_timestamps)

        # Calculate current streak
        current_streak = self._calculate_sourcehut_streak(commit_timestamps)

        return {
            'total_stars': 0,
            'total_forks': 0,
            'total_repos': total_repos,
            'languages': languages,
            'contribution_graph': contrib_graph,
            'current_streak': current_streak,
        }

    @staticmethod
    def _process_sourcehut_commits(commits, user_email, commit_timestamps, languages):
        """Process a list of Sourcehut commits, filtering by user email."""
        from datetime import datetime
        for commit in commits:
            author = commit.get('author', {})
            email = author.get('email', '')
            time_str = author.get('time', '')

            if user_email and email != user_email:
                continue

            if time_str:
                try:
                    dt = datetime.fromisoformat(time_str.replace('Z', '+00:00'))
                    commit_timestamps.append(dt)
                except (ValueError, TypeError):
                    pass

    @staticmethod
    def _build_sourcehut_contribution_graph(commit_timestamps):
        """Build a contribution graph (weeks of days) from commit timestamps."""
        from datetime import datetime, timedelta
        from collections import Counter

        if not commit_timestamps:
            return []

        # Count commits per day
        day_counts = Counter(dt.date().isoformat() for dt in commit_timestamps)

        # Get date range (last year)
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=365)

        # Build weeks
        weeks = []
        current_date = start_date
        while current_date <= end_date:
            week = {'contributionDays': []}
            for i in range(7):
                day_date = current_date + timedelta(days=i)
                if day_date > end_date:
                    break
                count = day_counts.get(day_date.isoformat(), 0)
                week['contributionDays'].append({
                    'contributionCount': count,
                    'date': day_date.isoformat()
                })
            if week['contributionDays']:
                weeks.append(week)
            current_date += timedelta(days=7)

        return weeks

    @staticmethod
    def _calculate_sourcehut_streak(commit_timestamps):
        """Calculate current consecutive-day contribution streak."""
        from datetime import datetime, timedelta
        from collections import Counter

        if not commit_timestamps:
            return 0

        day_counts = Counter(dt.date() for dt in commit_timestamps)

        streak = 0
        current = datetime.now().date()
        while current in day_counts and day_counts[current] > 0:
            streak += 1
            current -= timedelta(days=1)

        # Check if today hasn't had commits yet — streak may still be active
        # starting from yesterday
        if streak == 0:
            current = datetime.now().date() - timedelta(days=1)
            while current in day_counts and day_counts[current] > 0:
                streak += 1
                current -= timedelta(days=1)

        return streak
