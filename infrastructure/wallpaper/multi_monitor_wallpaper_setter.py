"""Per-monitor wallpaper control using Windows IDesktopWallpaper COM."""

from __future__ import annotations

import sys
from ctypes import HRESULT, POINTER, c_void_p, windll, wstring_at
from ctypes.wintypes import LPCWSTR, RECT, UINT
from pathlib import Path
from typing import Any, cast

from domain.entities import Display
from logger import get_logger

_logger = get_logger(__name__)
_CLSID = "{C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD}"
_IID = "{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}"


def get_monitor_count() -> int:
    """Return the number of monitors known to Windows.

    Returns ``0`` (rather than raising) if the per-monitor wallpaper COM
    API is unavailable or fails, matching this module's "never raise"
    contract.
    """
    if sys.platform != "win32":
        return 0
    import comtypes

    initialized = False
    try:
        comtypes.CoInitialize()
        initialized = True
        desktop_wallpaper = _create_desktop_wallpaper()
        return len(_attached_monitors(desktop_wallpaper))
    except (OSError, RuntimeError, comtypes.COMError):
        _logger.exception("Failed to query monitor count.")
        return 0
    finally:
        if initialized:
            comtypes.CoUninitialize()


def get_displays() -> list[Display]:
    """Return connected screens with their actual wallpaper paths, without opening files."""
    import comtypes

    initialized = False
    try:
        comtypes.CoInitialize()
        initialized = True
        desktop = _create_desktop_wallpaper()
        screens = []
        for key in _attached_monitors(desktop):
            rect = desktop.GetMonitorRECT(key)
            address = desktop.GetWallpaper(key)
            try:
                path = wstring_at(address) if address else ""
            finally:
                if address:
                    windll.ole32.CoTaskMemFree(c_void_p(address))
            screens.append(Display(key, rect.left, rect.top, rect.right - rect.left,
                                   rect.bottom - rect.top, Path(path) if path else None))
        return screens
    except (OSError, RuntimeError, comtypes.COMError):
        _logger.warning("Cannot read the current display layout.")
        return []
    finally:
        if initialized:
            comtypes.CoUninitialize()


def protected_wallpapers() -> set[Path] | None:
    screens = get_displays()
    if not screens:
        return None
    return {screen.wallpaper for screen in screens if screen.wallpaper}


def set_wallpapers_per_monitor(wallpapers: dict[int, Path], expected: tuple[str, ...] = ()) -> bool:
    """Apply one image to each requested zero-based monitor index."""
    if sys.platform != "win32" or not wallpapers:
        return False
    import comtypes

    initialized = False
    try:
        comtypes.CoInitialize()
        initialized = True
        desktop_wallpaper = _create_desktop_wallpaper()
        screens = _attached_monitors(desktop_wallpaper)
        if expected and tuple(screens) != expected:
            return False
        if any(index < 0 or index >= len(screens) for index in wallpapers):
            return False
        if any(not path.is_file() for path in wallpapers.values()):
            return False
        targets = [
            (screens[index], str(path.resolve()))
            for index, path in wallpapers.items()
        ]
        for monitor_id, image in targets:
            desktop_wallpaper.SetWallpaper(monitor_id, image)
        return True
    except (OSError, RuntimeError, comtypes.COMError):
        _logger.exception("Failed to set per-monitor wallpapers.")
        return False
    finally:
        if initialized:
            comtypes.CoUninitialize()


def _attached_monitors(desktop_wallpaper: Any) -> list[str]:
    import comtypes

    # Windows remembers disconnected screens that have a wallpaper assigned.
    # GetMonitorRECT returns S_FALSE for them, leaving an empty output RECT.
    displays: list[tuple[bool, int, int, str]] = []
    for index in range(desktop_wallpaper.GetMonitorDevicePathCount()):
        try:
            monitor_id = _monitor_id(desktop_wallpaper, index)
            rect = desktop_wallpaper.GetMonitorRECT(monitor_id)
        except (comtypes.COMError, OSError, RuntimeError):
            # A stale display path can also return E_FAIL on Windows 11.
            _logger.debug("Skipping unavailable display %d.", index)
            continue
        if rect.right > rect.left and rect.bottom > rect.top:
            secondary = (rect.left, rect.top) != (0, 0)
            displays.append((secondary, rect.left, rect.top, monitor_id))
    return [entry[-1] for entry in sorted(displays)]


def _monitor_id(desktop_wallpaper: Any, index: int) -> str:
    # IDesktopWallpaper returns a COM-owned LPWSTR. Keep the pointer until freed.
    address = desktop_wallpaper.GetMonitorDevicePathAt(index)
    if not address:
        raise RuntimeError("Missing monitor ID")
    try:
        monitor_id = wstring_at(address)
        if not monitor_id:
            raise RuntimeError("Empty monitor ID")
        return monitor_id
    finally:
        windll.ole32.CoTaskMemFree(c_void_p(address))


def _create_desktop_wallpaper() -> Any:
    if sys.platform != "win32":
        raise RuntimeError("Per-monitor wallpapers require Windows.")

    import comtypes
    from comtypes import COMMETHOD, GUID, IUnknown

    class DesktopWallpaper(IUnknown):
        _iid_ = GUID(_IID)
        _methods_ = [
            COMMETHOD(
                [],
                HRESULT,
                "SetWallpaper",
                (["in"], LPCWSTR, "monitorID"),
                (["in"], LPCWSTR, "wallpaper"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetWallpaper",
                (["in"], LPCWSTR, "monitorID"),
                (["out"], POINTER(c_void_p), "wallpaper"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetMonitorDevicePathAt",
                (["in"], UINT, "monitorIndex"),
                (["out"], POINTER(c_void_p), "monitorID"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetMonitorDevicePathCount",
                (["out"], POINTER(UINT), "count"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetMonitorRECT",
                (["in"], LPCWSTR, "monitorID"),
                (["out"], POINTER(RECT), "displayRect"),
            ),
        ]

    return cast(Any, comtypes.CoCreateInstance(GUID(_CLSID), interface=DesktopWallpaper))
