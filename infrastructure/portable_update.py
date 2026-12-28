"""Transactional replacement of the two owned PyInstaller paths, on the same volume."""

from __future__ import annotations

import shutil
import stat
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from typing import BinaryIO
from zipfile import ZipFile

from infrastructure.update_package import InvalidPackage

EXE = "EarthLive.exe"
LIB = "_internal"


def extract_portable(source: BinaryIO, destination: Path) -> None:
    """Accept the release ZIP layout only. Never deploy a flag, user data or root extras."""
    destination.mkdir()
    with ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) > 16000 or sum(item.file_size for item in entries) > 1024**3:
            raise InvalidPackage("Archive too large")
        for item in entries:
            path = PureWindowsPath(item.filename)
            if (
                not path.parts
                or path.anchor
                or ".." in path.parts
                or any(
                    ":" in p or p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved()
                    for p in path.parts
                )
                or stat.S_ISLNK(item.external_attr >> 16)
            ):
                raise InvalidPackage("Unexpected ZIP path")
            if path.parts == ("portable.flag",):
                continue
            if path.parts != (EXE,) and path.parts[0] != LIB:
                raise InvalidPackage("Unexpected ZIP layout")
            out = destination.joinpath(*path.parts)
            if item.is_dir():
                out.mkdir(parents=True, exist_ok=True)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, out.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    if not (destination / EXE).is_file() or not (destination / LIB).is_dir():
        raise InvalidPackage("Incomplete portable release")


def replace_portable(root: Path, work: Path, validate: Callable[[Path], None]) -> None:
    """Keep the original tree until the new binary passes its offline startup check."""
    backup = work / "previous"
    backup.mkdir()
    moves: list[tuple[Path, Path]] = []
    try:
        for src, dst in ((root, backup), (work / "next", root)):
            for name in (EXE, LIB):
                (src / name).rename(dst / name)
                moves.append((src / name, dst / name))
        validate(root / EXE)
    except Exception:
        for old, new in reversed(moves):
            new.rename(old)
        raise
    else:
        shutil.rmtree(backup, ignore_errors=True)
