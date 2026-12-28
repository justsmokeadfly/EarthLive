"""Behavior of the preferences page without touching real user preferences."""

from dataclasses import replace
from unittest.mock import Mock, patch

import pytest

from application.app_controller import AppController, AutostartError
from domain.entities import AppConfig
from domain.enums import Language
from ui.i18n import Translator
from ui.settings import parse_number


@pytest.mark.parametrize(
    ("key", "text", "expected"),
    [
        ("check_interval_hours", " 0,01 ", 0.01),
        ("check_interval_hours", "0.5", 0.5),
        ("history_size", "1", 1),
        ("max_cache_age_hours", "4,5", 4.5),
        ("max_cache_size_mb", "200", 200),
        ("retry_count", "0", 0),
        ("retry_count", "8", 8),
        ("retry_delay_seconds", "60", 60.0),
    ],
)
def test_valid_preferences(key: str, text: str, expected: float) -> None:
    assert parse_number(key, text) == expected


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("check_interval_hours", "NaN"),
        ("check_interval_hours", "0,009"),
        ("check_interval_hours", "10000000000"),
        ("history_size", "-5"),
        ("history_size", "0"),
        ("max_cache_age_hours", "inf"),
        ("max_cache_size_mb", "2.5"),
        ("max_cache_size_mb", "9" * 100),
        ("retry_count", "9"),
        ("retry_count", "1,3"),
        ("retry_delay_seconds", "-1"),
        ("retry_delay_seconds", "60.1"),
        ("retry_delay_seconds", ""),
    ],
)
def test_invalid_preferences_have_localized_help(key: str, text: str) -> None:
    with pytest.raises(ValueError) as error:
        parse_number(key, text)
    label = "settings." + str(error.value)
    for lang in Language:
        assert Translator(lang).get(label) != label


def test_autostart_rejection_rolls_back_preferences() -> None:
    controller = AppController.__new__(AppController)
    original = AppConfig()
    controller._config = original
    controller._config_paths = Mock()
    manager = Mock()
    controller._autostart_manager = manager
    manager.is_enabled.return_value = False
    manager.enable.return_value = False
    new = replace(original, autostart=True, language=Language.EN)
    with patch("application.app_controller.save_config") as save:
        with pytest.raises(AutostartError):
            controller.update_config(new, change_autostart=True)
        save.assert_called_with(controller._config_paths, original)
    assert controller.get_config() == original


def test_saving_language_only_leaves_windows_startup_alone() -> None:
    controller = AppController.__new__(AppController)
    controller._config_paths = Mock()
    controller._config = AppConfig(paused=True)
    controller.revision = 0
    manager = Mock()
    controller._autostart_manager = manager
    new = replace(controller.get_config(), language=Language.EN)
    with patch("application.app_controller.save_config"):
        controller.update_config(new, change_autostart=False)
    assert not manager.mock_calls
    assert controller.get_config() == new
    assert controller.is_paused()
