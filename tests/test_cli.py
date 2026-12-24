import subprocess
import sys

import pytest

from gitfetch import cli
from gitfetch.providers import ProviderConfig


@pytest.fixture
def spawned(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen",
                        lambda cmd, **kwargs: calls.append((cmd, kwargs)))
    return calls


def test_background_refresh_with_python(spawned):
    cli._spawn_background_refresh("octocat")

    assert spawned[0][0] == [sys.executable, "-m", "gitfetch.cli",
                             "--background-refresh", "octocat"]


def test_background_refresh_with_standalone_binary(spawned, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    cli._spawn_background_refresh("octocat")

    command, kwargs = spawned[0]
    assert command == [sys.executable, "--background-refresh", "octocat"]
    assert kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    # The binary must understand its own arguments
    monkeypatch.setattr(sys, "argv", command)
    assert cli.parse_args().background_refresh == "octocat"


def test_providers_do_not_share_cache_entries(config, tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    caches = [
        cli._create_cache_manager(config, ProviderConfig(name, "me", url))
        for name, url in [("github", "https://api.github.com"),
                          ("gitea", "https://codeberg.org"),
                          ("gitea", "https://git.example.com")]]

    for i, cache in enumerate(caches):
        cache.cache_user_data("me", {"id": i}, {})

    assert [c.get_cached_user_data("me")["id"] for c in caches] == [0, 1, 2]
