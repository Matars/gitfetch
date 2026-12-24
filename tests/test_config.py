import os

import pytest

from gitfetch.config import ConfigManager
from gitfetch.display import DisplayFormatter
from gitfetch.providers import ProviderConfig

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

    assert DisplayFormatter(config).show_date is expected
    assert DisplayFormatter(config, show_date=False).show_date is False
