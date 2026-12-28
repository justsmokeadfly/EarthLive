from ctypes.wintypes import RECT
from pathlib import Path
from unittest.mock import Mock, patch

from infrastructure.wallpaper import multi_monitor_wallpaper_setter as displays


def test_changed_topology_cannot_redirect_an_apply(tmp_path: Path) -> None:
    png = tmp_path / "sample.png"
    png.touch()
    with patch.object(displays, "_create_desktop_wallpaper") as create, patch.object(
        displays, "_attached_monitors", return_value=["second"]
    ):
        assert not displays.set_wallpapers_per_monitor({0: png}, ("first",))
        create.return_value.SetWallpaper.assert_not_called()


def test_attached_monitors_ignore_empty_and_stale_paths_and_list_primary_first() -> None:
    desktop = Mock()
    desktop.GetMonitorDevicePathCount.return_value = 4
    desktop.GetMonitorRECT.side_effect = [
        RECT(-1920, 0, 0, 1080), RECT(), OSError("disconnected"), RECT(0, 0, 2560, 1440)
    ]
    with patch.object(displays, "_monitor_id", side_effect=["left", "empty", "gone", "primary"]):
        assert displays._attached_monitors(desktop) == ["primary", "left"]


def test_interface_layout_matches_windows_sdk() -> None:
    with patch("comtypes.CoCreateInstance") as create:
        displays._create_desktop_wallpaper()
    methods = create.call_args.kwargs["interface"]._methods_
    assert [m.name for m in methods] == [
        "SetWallpaper", "GetWallpaper", "GetMonitorDevicePathAt",
        "GetMonitorDevicePathCount", "GetMonitorRECT",
    ]
