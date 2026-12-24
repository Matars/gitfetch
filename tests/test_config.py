import os

import pytest

from gitfetch.config import ConfigManager
from gitfetch.display import DisplayFormatter
from gitfetch.providers import ProviderConfig
from gitfetch.terminal import Palette

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX modes")


def _mode():
    return ConfigManager.CONFIG_FILE.stat().st_mode & 0o777


@posix_only
def test_saved_config_is_private(config):
    config.set_provider_config(ProviderConfig(
        name="gitea", username="me", url="https://example.com", token="t"))
    config.save()

    assert _mode() == 0o600
    assert ConfigManager().get_provider_config().token == "t"


@posix_only
def test_existing_config_becomes_private(config):
    config.save()
    ConfigManager.CONFIG_FILE.chmod(0o644)

    ConfigManager()

    assert _mode() == 0o600


@pytest.mark.parametrize("value, expected", [
    ("true", True), ("false", False), ("False", False), ("no", False)])
def test_show_date_from_config(config, value, expected):
    config.config["DEFAULT"]["show_date"] = value

    assert DisplayFormatter(config).graph.show_date is expected
    assert DisplayFormatter(config, show_date=False).graph.show_date is False


@pytest.mark.parametrize("value, expected", [
    ("#123456", "\033[38;2;18;52;86m"),
    ("#123456   # a comment", "\033[38;2;18;52;86m"),
    ("tomato", "\033[38;2;255;99;71m"),
    ("#ff5555", "\033[91m"),  # the default red, in any case
    ("not-a-color", "\033[38;2;118;215;161m"),  # falls back to the default
])
def test_custom_text_color(config, value, expected):
    config.config["COLORS"]["header"] = value
    palette = Palette(config.get_ansi_colors(), enabled=True)

    assert palette.apply("Hi", "header") == f"{expected}Hi\033[0m"


def test_custom_graph_color_with_comment(config):
    config.config["COLORS"]["2"] = "#40c463   # Level 2"

    assert config.get_colors()["2"] == "#40c463"
