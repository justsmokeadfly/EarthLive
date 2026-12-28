from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from time import monotonic
from typing import Any
from unittest.mock import patch

import pytest

from app import build_app_controller
from application.planet_counter import PlanetCount, PlanetStatus
from application.releases import ReleaseChecker
from config import ConfigPaths
from domain.enums import Language
from ui.main_window import MainWindow
from ui.sidebar import PAGES


def _resize(window: MainWindow, size: str) -> None:
    # CustomTkinter temporarily locks the window size during a DPI change.
    # Wait for the requested geometry before checking the actual widgets.
    width, height = map(int, size.split("x"))
    deadline = monotonic() + 4
    while True:
        window.geometry(size + "+20000+20000")
        window.update()
        scale = window._get_window_scaling()
        actual = round(window.winfo_width() / scale), round(window.winfo_height() / scale)
        if actual == (width, height):
            return
        assert monotonic() < deadline, (size, actual)
        window.after(50, window.quit)
        window.mainloop()


def test_navigation_and_live_planet_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ConfigPaths, "_portable_root", property(lambda _: tmp_path))
    controller = build_app_controller(portable=True)
    controller.releases = ReleaseChecker(lambda: None)
    entry = PlanetCount(101, datetime.now(UTC), "HD 120056 b", date(2025, 1, 21))
    next_entry = replace(entry, name="BD+20 123 b")
    monkeypatch.setattr(controller, "get_planet_status", lambda: PlanetStatus(entry))
    monkeypatch.setattr(controller, "refresh_planets", lambda: PlanetStatus(next_entry))
    controller.update_config(
        replace(controller.get_config(), language=Language.RU), change_autostart=False
    )
    window = MainWindow(controller)
    errors: list[Any] = []
    window.report_callback_exception = lambda *exc: errors.append(exc)
    try:
        # The Windows CI desktop is only 1024 pixels wide. Keep the wide
        # case above the 850px sidebar breakpoint and below that limit.
        # No scheduler or tray, and keep the window off the user's desktop.
        window.geometry("960x656+20000+20000")
        window.update()
        assert window.title() == "EarthLive 1.0.0"
        assert PAGES == (
            "home",
            "gallery",
            "favorites",
            "history",
            "timelapse",
            "monitors",
            "settings",
            "about",
        )
        assert tuple(window.sidebar.items) == PAGES
        assert window.sidebar.items["gallery"].cget("text") == "Галерея"
        assert window.sidebar.card.added.cget("text").endswith("21.01.2025")
        for size in (
            "960x656",
            "900x650",
            "900x649",
            "900x610",
            "900x525",
            "900x420",
            "570x420",
            "960x656",
        ):
            _resize(window, size)
            sidebar = window.sidebar
            card = sidebar.card
            if size == "900x610":
                assert sidebar.items["home"].cget("height") == 30
            if size in ("900x420", "570x420"):
                assert sidebar.small.winfo_ismapped()
                sidebar.small.invoke()
                window.after(100, window.quit)
                window.mainloop()
                assert not errors, [str(err[1]) for err in errors]
                assert sidebar._popup_card and sidebar._popup_card.winfo_ismapped()
                assert sidebar._popup_card.link.cget("text").startswith(entry.name)
                assert sidebar._popup
                sidebar._popup.destroy()
            else:
                assert card.winfo_ismapped()
                assert card.winfo_y() + card.winfo_height() <= sidebar.winfo_height()
                assert card.link.winfo_x() + card.link.winfo_width() <= card.winfo_width()
                assert card.detail.winfo_x() + card.detail.winfo_width() <= card.refresh.winfo_x()
        card = window.sidebar.card
        with patch("ui.planet_card.webbrowser.open", return_value=True) as browser:
            card.link.invoke()
            browser.assert_called_once_with(
                "https://exoplanetarchive.ipac.caltech.edu/overview/HD%20120056%20b"
            )
            card.refresh.invoke()
            assert card.link.cget("text").startswith(next_entry.name)
            card.link.invoke()
            browser.assert_called_with(
                "https://exoplanetarchive.ipac.caltech.edu/overview/BD%2B20%20123%20b"
            )
            card.set_planets(PlanetStatus(next_entry, failed=True))
            assert card.link.cget("state") == "normal" and "кэша" in card.detail.cget("text")
            card.set_planets(PlanetStatus(None, failed=True))
            assert card.link.cget("state") == "disabled"
        window.navigate("settings")
        controller.update_config(
            replace(controller.get_config(), language=Language.EN), change_autostart=False
        )
        window._settings_changed("general")
        window.update()
        assert window.sidebar.items["gallery"].cget("text") == "Gallery"
        assert window.sidebar.card.added.cget("text").endswith("2025-01-21")
        window.navigate("home")
        window.update()
        assert not errors
    finally:
        window.destroy()
