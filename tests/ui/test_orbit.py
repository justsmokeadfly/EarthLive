from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from application.history_files import is_favorite, observation_time, set_favorite
from domain.enums import Language
from ui.home import clock_text, countdown, format_size
from ui.preview import decode
from ui.wallpapers_dialog import export_frames, filter_frames


def test_clock_is_based_on_actual_deadline() -> None:
    now = datetime.now(UTC)
    assert countdown(now + timedelta(days=2, minutes=1), now) == "48:01:00"
    assert countdown(now - timedelta(seconds=5), now) == "00:00:00"
    assert countdown(None, now) == "—"
    assert format_size(1536, Language.RU) == "1,50 КиБ"
    assert format_size(1024**2, Language.EN) == "1.00 MiB"
    earlier = datetime(2000, 3, 10, 7, tzinfo=UTC)
    assert clock_text(earlier, Language.EN) == "03-10 07:00 UTC"
    assert clock_text(earlier, Language.RU) == "10.03 07:00 UTC"


def test_library_time_grid_search_and_invalid_input(tmp_path: Path) -> None:
    a = tmp_path / "himawari_4x4_20261226_030000.png"
    b = tmp_path / "himawari_2x2_20261226_022000.png"
    bad = tmp_path / "himawari_4x4_20261399_030000.png"
    assert observation_time(a) == datetime(2026, 12, 26, 3, tzinfo=UTC)
    assert observation_time(bad) is None
    assert filter_frames([a, b, bad], "26.12.2026", "", True) == [b, a]
    assert filter_frames([a, b], "03:00", "4x4", False) == [a]
    assert filter_frames([a, b], "2026-12-26", "2x2", False) == [b]
    assert filter_frames([a, b], "other", "", False) == []
    assert filter_frames([b, a], "", "", False) == [a, b]
    assert filter_frames([b, a], "", "", True) == [b, a]


def test_preview_preserves_aspect_and_original(tmp_path: Path) -> None:
    path = tmp_path / "sample.png"
    Image.new("RGB", (800, 400), "white").save(path)
    original = path.read_bytes()
    frame, dims = decode(path, (140, 180))
    assert dims == (800, 400) and frame.size == (140, 70)
    assert path.read_bytes() == original
    path.write_bytes(b"bad")
    with pytest.raises(OSError):
        decode(path, (100, 100))


def test_exports_and_markers_do_not_replace_user_data(tmp_path: Path) -> None:
    a = tmp_path / "himawari_4x4_20261226_030000.png"
    a.write_bytes(b"original")
    folder = tmp_path / "copies"
    folder.mkdir()
    assert export_frames([a], folder) == 1
    assert (folder / a.name).read_bytes() == b"original"
    (folder / a.name).write_bytes(b"other")
    assert export_frames([a], folder) == 0
    assert (folder / a.name).read_bytes() == b"other"
    set_favorite(a, tmp_path, True)
    assert is_favorite(a)
    a.with_suffix(".favorite").write_bytes(b"other")
    with pytest.raises(ValueError):
        set_favorite(a, tmp_path, False)
    with pytest.raises(ValueError):
        set_favorite(folder / a.name, tmp_path, True)
    assert a.with_suffix(".favorite").read_bytes() == b"other"
    assert a.read_bytes() == b"original"
