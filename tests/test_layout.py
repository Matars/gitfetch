"""Tests that the output adapts to every window size."""

import pytest

from gitfetch.display import DisplayFormatter
from gitfetch.terminal import clip, display_width
from test_display_snapshots import USER, WEEKS, _stats

TITLES = {
    'account': 'contributions this year',
    'achievements': 'ACHIEVEMENTS',
    'pull_requests': 'PULL REQUESTS',
    'issues': 'ISSUES',
    'languages': 'TOP LANGUAGES',
}


def _render(config, width, height, **options):
    formatter = DisplayFormatter(config, **options)
    return formatter.render(USER, _stats(WEEKS), width, height)


def _shown(lines):
    text = "\n".join(lines)
    return {name for name, title in TITLES.items() if title in text}


@pytest.mark.parametrize("options", [
    {}, {"show_grid": False}, {"custom_width": 60}, {"graph_only": True}])
def test_output_fits_every_window(config, options):
    for height in (1, 5, 10, 22, 38, 60):
        for width in range(1, 221, 3):
            lines = _render(config, width, height, **options)
            assert len(lines) <= height, (width, height)
            assert max(map(display_width, lines), default=0) <= width, (
                width, height)


@pytest.mark.parametrize("height", [10, 22, 38, 60])
def test_a_wider_window_never_hides_a_section(config, height):
    before = set()
    for width in range(50, 221):
        shown = _shown(_render(config, width, height))
        assert before <= shown, width
        before = shown


def test_a_taller_window_never_hides_a_section(config):
    for width in (60, 100, 160):
        before = set()
        for height in range(8, 61):
            shown = _shown(_render(config, width, height))
            assert before <= shown, (width, height)
            before = shown
        assert before == set(TITLES)


def test_clip_keeps_colors_and_wide_characters_intact():
    assert clip("plain", 10) == "plain"
    assert display_width(clip("\033[31mred\033[0m and more", 6)) <= 6
    assert clip("\033[31mred\033[0m and more", 6).endswith("\033[0m")
    assert display_width(clip("猫猫猫", 3)) <= 3
