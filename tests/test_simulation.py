"""End-to-end tests for --text and --shape."""

import sys

import pytest

from gitfetch import cli
from gitfetch.providers import ProviderConfig
from test_display_snapshots import _check


@pytest.fixture
def run(config, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("COLUMNS", "160")
    monkeypatch.setenv("LINES", "50")
    config.set_default_username("octocat")
    config.set_provider_config(
        ProviderConfig("gitea", "octocat", "https://example.com"))
    config.save()

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["gitfetch", *args])
        code = cli.main()
        return code, capsys.readouterr()
    return run


@pytest.mark.parametrize("name, args", [
    ("cli_text", ["--text", "hi you"]),
    ("cli_shape", ["--shape", "kitty"]),
    ("cli_shapes", ["--shape", "kitty", "heart_shiny"]),
])
def test_simulated_graph(run, monkeypatch, name, args):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    code, captured = run(*args)

    assert code == 0
    _check(name, captured.out)


@pytest.mark.parametrize("args, message", [
    (["--text", "h1"], "only supports A-Z"),
    (["--shape", "nope"], "Available shapes: "),
    (["--text", "a", "--shape", "kitty"], "cannot be used together"),
])
def test_invalid_simulation(run, args, message):
    code, captured = run(*args)

    assert code == 1
    assert message in captured.err
