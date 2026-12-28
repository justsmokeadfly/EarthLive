"""Confirmed Windows updates. The helper is an independent copy of the running build."""

from __future__ import annotations

import os
import shutil
import subprocess  # noqa: S404
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep

import platformdirs
import win32api
import win32con
import win32event
import win32file
import win32process

from config import ConfigPaths
from infrastructure.github_releases import version_from_tag
from infrastructure.portable_update import EXE, LIB, extract_portable, replace_portable
from infrastructure.update_package import (
    InvalidPackage,
    Progress,
    authenticate,
    download,
    manifest_name,
    sha256,
)


def is_installed(root: Path) -> bool:
    return any(p.with_suffix(".exe").is_file() for p in root.glob("unins[0-9][0-9][0-9].dat"))


def _cache() -> Path:
    # Keep pending updates outside the quota-managed satellite image cache.
    return Path(platformdirs.user_data_dir("EarthLive")) / "updates"


def clear_finished() -> None:
    """Remove only completed private helper copies. Windows locks them until exit."""
    for marker in _cache().glob("stage-*/finished"):
        if marker.is_file() and marker.parent.resolve().parent == _cache().resolve():
            shutil.rmtree(marker.parent, ignore_errors=True)


def _environment() -> dict[str, str]:
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def prepare_update(tag: str, paths: ConfigPaths, language: str, report: Progress) -> Path:
    """Called from a worker only after the user accepted this particular tag."""
    current = Path(sys.executable).resolve()
    if not getattr(sys, "frozen", False) or current.name != EXE:
        raise RuntimeError("The updater requires the packaged Windows app")
    root = current.parent
    if paths.config_file.resolve().is_relative_to(root / LIB):
        raise ValueError("The config file is in the application runtime")
    _cache().mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=_cache(), prefix="stage-"))
    try:
        download(stage, tag, is_installed(root), report)
        report("prepare", 100)
        paths.backup_for_update()
        helper = stage / "helper"
        helper.mkdir()
        shutil.copyfile(current, helper / EXE)
        shutil.copytree(root / LIB, helper / LIB)
        # No shell. Run our own copy, never an executable selected by the server.
        proc = subprocess.Popen(  # noqa: S603
            [
                str(helper / EXE),
                "--apply-update",
                tag,
                "--update-language",
                language,
                *paths.restart_args,
            ],
            cwd=helper,
            env=_environment(),
        )
        deadline = monotonic() + 60
        while not (stage / "ready").is_file():
            if proc.poll() is not None or monotonic() > deadline:
                raise RuntimeError("Update helper did not start")
            sleep(0.12)
        return stage
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _check_build(exe: Path, tag: str) -> None:
    subprocess.run(  # noqa: S603
        [str(exe), "--check-update-runtime", tag],
        cwd=exe.parent,
        env=_environment(),
        check=True,
        timeout=30,
    )


def setup_arguments(root: Path) -> list[str]:
    return [
        "/SILENT",
        "/NORESTART",
        "/NOCLOSEAPPLICATIONS",
        "/NORESTARTAPPLICATIONS",
        "/MERGETASKS=!autostart",
        f"/DIR={root}",
    ]


def _run_installer(asset: Path, root: Path) -> None:
    from win32com.shell import shell, shellcon

    result = shell.ShellExecuteEx(
        fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
        lpVerb="runas",
        lpFile=str(asset),
        lpParameters=subprocess.list2cmdline(setup_arguments(root)),
        lpDirectory=str(asset.parent),
        nShow=win32con.SW_SHOWNORMAL,
    )
    process = result["hProcess"]
    try:
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        if win32process.GetExitCodeProcess(process) != 0:
            raise OSError("Installer cancelled or failed")
    finally:
        process.Close()


def _commit(stage: Path, root: Path, tag: str, parent: object) -> bool:
    """Revalidate in the helper. Require both UI approval and parent termination."""
    installed = is_installed(root)
    manifest = manifest_name(tag)
    package = authenticate(
        tag,
        installed,
        (stage / manifest).read_bytes(),
        (stage / (manifest + ".sigstore.json")).read_bytes(),
    )
    asset = stage / package.name
    # Deny writes, replacement and deletion from validation through Setup exit.
    lock = win32file.CreateFile(
        str(asset),
        win32con.GENERIC_READ,
        win32con.FILE_SHARE_READ,
        None,
        win32con.OPEN_EXISTING,
        0,
        None,
    )
    work = None
    try:
        if asset.stat().st_size != package.size or sha256(asset) != package.sha256:
            raise InvalidPackage("Staged update changed")
        if not installed:
            work = Path(tempfile.mkdtemp(dir=root, prefix=".earthlive-"))
            with asset.open("rb") as stream:
                extract_portable(stream, work / "next")
        (stage / "ready").touch(exist_ok=False)
        deadline = monotonic() + 90
        while win32event.WaitForSingleObject(parent, 250) != win32event.WAIT_OBJECT_0:
            if (stage / "abort").exists() or monotonic() >= deadline:
                return False
        if not (stage / "proceed").is_file():
            return False
        if work is not None:
            replace_portable(root, work, lambda exe: _check_build(exe, tag))
        else:
            _run_installer(asset, root)
        return True
    finally:
        lock.Close()
        if work is not None:
            # Never discard the only copy when an external lock also blocked rollback.
            if not any((work / "previous").glob("*")):
                shutil.rmtree(work, ignore_errors=True)


def apply_update(tag: str, restart: list[str], language: str) -> int:
    """Only accept a real, matching EarthLive parent. No target path or URL arguments."""
    import ctypes

    helper = Path(sys.executable).resolve()
    stage = helper.parent.parent
    if (
        not getattr(sys, "frozen", False)
        or helper.parent.name != "helper"
        or stage.parent != _cache().resolve()
        or not stage.name.startswith("stage-")
    ):
        return 1
    version_from_tag(tag)
    parent = win32api.OpenProcess(
        win32con.SYNCHRONIZE | win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ,
        False,
        os.getppid(),
    )
    try:
        exe = Path(win32process.GetModuleFileNameEx(parent, 0)).resolve()
        if exe.name != EXE or exe == helper or sha256(exe) != sha256(helper):
            return 1
        # Avoid passing PyInstaller's DLL search directory to the installer.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            if not _commit(stage, exe.parent, tag, parent):
                return 1
        except Exception:
            if (
                not (stage / "proceed").is_file()
                or win32event.WaitForSingleObject(parent, 0) != win32event.WAIT_OBJECT_0
            ):
                return 1
            _warn(language)
        try:
            subprocess.Popen([str(exe), *restart], cwd=exe.parent, env=_environment())  # noqa: S603
        except OSError:
            _warn(language)
            return 1
        return 0
    finally:
        parent.Close()
        (stage / "finished").touch()


def _warn(language: str) -> None:
    text = (
        "Обновление не завершено. Проверьте папку EarthLive и повторите попытку."
        if language == "ru"
        else "Update did not finish. Check the EarthLive folder and try again."
    )
    win32api.MessageBox(0, text, "EarthLive", win32con.MB_ICONWARNING)
