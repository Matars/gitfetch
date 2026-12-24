"""Tests for live mode."""

import os
import select
import struct
import subprocess
import sys
import time

import pytest

from gitfetch import cli, live
from gitfetch.display import DisplayFormatter
from test_display_snapshots import USER, WEEKS, _stats


class FakeProcess:
    code = None

    def poll(self):
        return self.code


@pytest.fixture
def view(config):
    process = FakeProcess()
    view = live.LiveView(
        DisplayFormatter(config), (USER, _stats(WEEKS)),
        start_refresh=lambda: process,
        load=lambda: ({"name": "New"}, _stats(WEEKS)))
    view.fake = process
    return view


def test_refresh_replaces_the_data(view):
    view._update_data()
    assert view.process is None  # Not due yet

    view.next_refresh = 0
    view._update_data()
    assert "refreshing" in view.status()
    assert view.data[0] is USER

    view.fake.code = 0
    view._update_data()
    assert view.data[0] == {"name": "New"}
    assert "updated" in view.status()
    assert view.next_refresh > time.time()


def test_failed_refresh_keeps_the_data(view):
    view.next_refresh = 0
    view._update_data()
    view.fake.code = 1
    view._update_data()

    assert view.data[0] is USER
    assert "refresh failed" in view.status()
    assert view.next_refresh > time.time()


@pytest.mark.parametrize("height", [1, 2, 3, 24, 60])
def test_frame_fills_the_window(view, height):
    lines = view.frame(100, height)
    assert len(lines) <= height
    if height >= 3:
        assert len(lines) == height
        assert "q quit" in lines[-1]


@pytest.mark.parametrize("flag, setting, terminal, expected", [
    ([], None, True, False),
    ([], "true", True, True),
    (["--live"], None, True, True),
    (["--once"], "true", True, False),
    (["--live"], "true", False, False),
])
def test_when_live_mode_is_used(
        config, monkeypatch, flag, setting, terminal, expected):
    if setting:
        config.config["DEFAULT"]["live"] = setting
        config.save()
        config._load_config()
    monkeypatch.setattr(sys, "argv", ["gitfetch", *flag])
    monkeypatch.setattr(live, "is_supported", lambda: terminal)
    assert cli._use_live_mode(cli.parse_args(), config) is expected


@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo-terminal")
def test_resize_and_quit_in_a_terminal():
    import fcntl
    import pty
    import termios

    script = """
from gitfetch.live import LiveView
class Formatter:
    def render(self, user_data, stats, width, height):
        return [f"size {width}x{height}"]
LiveView(Formatter(), ({}, {})).run()
"""
    master, slave = pty.openpty()

    def resize(columns, lines):
        fcntl.ioctl(slave, termios.TIOCSWINSZ,
                    struct.pack("HHHH", lines, columns, 0, 0))

    def read_until(text):
        output = b""
        deadline = time.time() + 10
        while text not in output and time.time() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                output += os.read(master, 65536)
        assert text in output

    resize(80, 24)
    before = termios.tcgetattr(slave)
    process = subprocess.Popen([sys.executable, "-c", script],
                               stdin=slave, stdout=slave)
    try:
        read_until(b"size 80x22")
        resize(120, 40)
        read_until(b"size 120x38")
        os.write(master, b"q")
        read_until(live.LEAVE_SCREEN.encode())
        assert process.wait(timeout=10) == 0
        assert termios.tcgetattr(slave) == before
    finally:
        process.kill()
        os.close(master)
        os.close(slave)
