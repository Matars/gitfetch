"""Shared fixtures. No test may touch the real config, cache or network."""

from datetime import date, timedelta

import pytest

from gitfetch.config import ConfigManager


@pytest.fixture
def config(tmp_path, monkeypatch):
    """A ConfigManager backed by a temporary directory."""
    monkeypatch.setattr(ConfigManager, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ConfigManager, "CONFIG_FILE",
                        tmp_path / "gitfetch.conf")
    return ConfigManager()


def make_weeks(counts, end=date(2025, 6, 14)):
    """Build contribution weeks from daily counts, the last one on `end`."""
    start = end - timedelta(days=len(counts) - 1)
    days = [
        {"contributionCount": count,
         "date": (start + timedelta(days=i)).isoformat()}
        for i, count in enumerate(counts)
    ]
    return [{"contributionDays": days[i:i + 7]}
            for i in range(0, len(days), 7)]
