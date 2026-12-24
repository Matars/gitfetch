"""
Snapshot tests for the rendered output of every layout.

After an intended visual change, refresh them with:
    UPDATE_SNAPSHOTS=1 python -m pytest tests/test_display_snapshots.py
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import make_weeks
from gitfetch.display import DisplayFormatter

SNAPSHOTS = Path(__file__).parent / "snapshots"

USER = {
    "login": "octocat",
    "name": "Octo Cat 猫",
    "bio": "Building things\nwith  tentacles",
    "company": "@github",
    "blog": "https://example.com",
}


def _group(count, *titles):
    return {
        "total_count": count,
        "items": [{"title": t, "repo": "octocat/hello-world",
                   "url": "", "number": i} for i, t in enumerate(titles)],
    }


def _stats(weeks):
    return {
        "total_stars": 444,
        "total_forks": 12,
        "total_repos": 30,
        "languages": {"Python": 50.0, "Jupyter Notebook": 25.0, "Go": 12.5,
                      "Rust": 6.25, "C": 4.0, "Lua": 2.25},
        "contribution_graph": weeks,
        "pull_requests": {
            "awaiting_review": _group(0),
            "open": _group(12, "Short", "A much longer title that is cut off",
                           "修复一个非常长的中文标题需要截断", "Fourth, hidden"),
            "mentions": _group(1, "Ping"),
        },
        "issues": {
            "assigned": _group(97, "One", "Two", "Three"),
            "created": _group(0),
            "mentions": _group(0),
        },
    }


# What `git log --graph --color=always --pretty=format:""` prints
GIT_LOG = (
    b'* ""\n'
    b'\x1b[31m|\x1b[m\x1b[32m\\\x1b[m ""\n'
    b'\x1b[31m|\x1b[m * ""\n'
    b'* \x1b[32m|\x1b[m ""\n'
    b'\x1b[32m|\x1b[m\x1b[32m/\x1b[m ""\n'
    b'* ""\n'
) * 30

WEEKS = make_weeks([(i * 7) % 17 if i % 11 else 0 for i in range(371)])

CASES = {
    "full": ((160, 50), {}, {}),
    "full_not_spaced": ((160, 50), {}, {"spaced": False}),
    "full_under_120": ((118, 50), {}, {}),
    "compact": ((110, 14), {}, {}),
    "minimal": ((60, 12), {}, {}),
    "graph_only": ((160, 50), {"graph_only": True}, {}),
    "no_grid": ((160, 50), {"show_grid": False}, {}),
    "no_grid_no_sections": (
        (160, 50),
        {"show_grid": False, "show_pr": False, "show_issues": False}, {}),
    "no_grid_compact": ((110, 14), {"show_grid": False}, {}),
    "only_graph_and_prs": (
        (160, 50),
        {"show_account": False, "show_languages": False,
         "show_achievements": False, "show_issues": False}, {}),
    "custom_size_and_box": (
        (160, 50),
        {"custom_width": 60, "custom_height": 4, "custom_box": "#",
         "show_date": False}, {}),
    "text": ((160, 50), {"text": "HI YOU"}, {}),
    "timeline_full": ((200, 50), {"graph_timeline": True}, {}),
    "timeline_compact": ((110, 14), {"graph_timeline": True}, {}),
    "timeline_compact_alone": (
        (110, 14),
        {"graph_timeline": True, "show_account": False,
         "show_achievements": False}, {}),
    "timeline_minimal": (
        (160, 50), {"graph_timeline": True, "graph_only": True}, {}),
}


def _check(name, output):
    path = SNAPSHOTS / f"{name}.txt"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        SNAPSHOTS.mkdir(exist_ok=True)
        path.write_text(output, encoding="utf-8")
    assert output == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("color", [False, True], ids=["plain", "color"])
@pytest.mark.parametrize("name", CASES)
def test_layout_snapshot(name, color, config, monkeypatch, capsys):
    (columns, lines), options, display_options = CASES[name]
    monkeypatch.setenv("COLUMNS", str(columns))
    monkeypatch.setenv("LINES", str(lines))
    options = {"show_date": True, **options}

    monkeypatch.setattr(sys.stdout, "isatty", lambda: color, raising=False)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: GIT_LOG)

    formatter = DisplayFormatter(config, **options)
    formatter.display("octocat", USER, _stats(WEEKS), **display_options)

    _check(f"{name}{'_color' if color else ''}", capsys.readouterr().out)


def test_empty_graph_snapshot(config, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "160")
    monkeypatch.setenv("LINES", "50")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False, raising=False)
    formatter = DisplayFormatter(config, show_date=True)
    formatter.display("octocat", {"login": "octocat"},
                      {"contribution_graph": []})
    _check("empty_graph", capsys.readouterr().out)
