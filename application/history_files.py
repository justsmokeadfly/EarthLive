"""Bounds for filesystem operations driven by the saved history."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

_GENERATED = re.compile(r"himawari_(?:2x2|4x4|8x8|16x16)_[0-9]{8}_[0-9]{6}\.png")


def is_managed_frame(path: Path, folder: Path) -> bool:
    """Only direct, non-linked outputs of the Himawari assembler may be pruned."""
    if not path.is_absolute() or not _GENERATED.fullmatch(path.name):
        return False
    try:
        # Reject foreign paths before following them, including network paths.
        return (
            path.parent == folder.absolute()
            and not path.is_symlink()
            and path.resolve().parent == folder.resolve()
        )
    except (OSError, RuntimeError, ValueError):
        return False


def observation_time(path: Path) -> datetime | None:
    if not _GENERATED.fullmatch(path.name):
        return None
    try:
        return datetime.strptime(path.stem[-15:], "%Y%m%d_%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def is_favorite(path: Path) -> bool:
    return path.with_suffix(".favorite").is_file()


def set_favorite(path: Path, folder: Path, enabled: bool) -> None:
    """A marker survives history rotation and never modifies a PNG or state.json."""
    if not is_managed_frame(path, folder) or not path.is_file():
        raise ValueError("Invalid frame")
    marker = path.with_suffix(".favorite")
    if marker.is_symlink() or (marker.exists() and marker.stat().st_size != 0):
        raise ValueError("Invalid marker")
    if enabled:
        marker.touch(exist_ok=False)
    else:
        marker.unlink(missing_ok=True)
