from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import httpx
import orjson
import pytest
import win32crypt
import win32event

import main
from config import ConfigPaths
from infrastructure import update_package as packages
from infrastructure import windows_update as update
from infrastructure.portable_update import EXE, LIB, extract_portable, replace_portable
from tools.release_manifest import write_manifest

TAG = "v12.3.4"
MANIFEST = packages.manifest_name(TAG)
ZIP = packages.package_name(TAG, False)
SETUP = packages.package_name(TAG, True)


def release(root: Path) -> bytes:
    (root / "installer" / "output").mkdir(parents=True)
    (root / "installer" / "output" / SETUP).write_bytes(b"setup")
    with ZipFile(root / ZIP, "w") as archive:
        archive.writestr(EXE, b"new")
        archive.writestr(LIB + "\\lib", b"new")
        archive.writestr("portable.flag", b"")
    write_manifest(root, TAG)
    return (root / MANIFEST).read_bytes()


@pytest.mark.parametrize("installed", [True, False])
def test_exact_release_artifacts_and_redirect(tmp_path: Path, installed: bool) -> None:
    raw = release(tmp_path)
    dest = tmp_path / "download"
    dest.mkdir()
    content = b"setup" if installed else (tmp_path / ZIP).read_bytes()
    name = SETUP if installed else ZIP

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "release-assets.githubusercontent.com":
            return httpx.Response(200, content=content)
        prefix = f"/justsmokeadfly/EarthLive/releases/download/{TAG}/"
        assert request.url.host == "github.com" and request.url.path.startswith(prefix)
        asset = request.url.path.removeprefix(prefix)
        if asset == name:
            return httpx.Response(
                302, headers={"Location": "https://release-assets.githubusercontent.com/download"}
            )
        return httpx.Response(
            200, content={MANIFEST: raw, MANIFEST + ".sigstore.json": b"bundle"}[asset]
        )

    progress = []
    with patch.object(packages, "verify_signature") as verify:
        result = packages.download(
            dest, TAG, installed, lambda p, n: progress.append((p, n)), httpx.MockTransport(handler)
        )
        verify.assert_called_once_with(TAG, raw, b"bundle")
    assert result.sha256 == hashlib.sha256(content).hexdigest()
    assert progress[-1] == ("download", 100)
    assert (dest / name).read_bytes() == content


@pytest.mark.parametrize(
    "target",
    [
        "http://github.com/x",
        "https://github.com.evil.example/a",
        "https://user@github.com/file",
        "https://github.com:8000/x",
    ],
)
def test_block_untrusted_redirects(tmp_path: Path, target: str) -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(302, headers={"location": target})

    with pytest.raises(packages.InvalidPackage):
        packages.download(tmp_path, TAG, False, lambda *_: None, httpx.MockTransport(handler))
    assert len(seen) == 1


def test_reject_missing_or_forged_signature_before_fetching_executable(tmp_path: Path) -> None:
    raw = release(tmp_path)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, content=raw if len(seen) == 1 else b"{}")

    packages.verifier()
    with pytest.raises(packages.InvalidPackage):
        packages.download(tmp_path, TAG, True, lambda *_: None, httpx.MockTransport(handler))
    assert len(seen) == 2 and not (tmp_path / SETUP).exists()
    with pytest.raises(packages.InvalidPackage):
        packages.download(
            tmp_path, TAG, True, lambda *_: None, httpx.MockTransport(lambda _: httpx.Response(404))
        )


@pytest.mark.parametrize("content", [b"shorter!", b"Setup", b"no"])
def test_corrupt_content_is_rejected(tmp_path: Path, content: bytes) -> None:
    responses = iter([release(tmp_path), b"bundle", content])
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=next(responses)))
    with patch.object(packages, "verify_signature"), pytest.raises(packages.InvalidPackage):
        packages.download(tmp_path, TAG, True, lambda *_: None, transport)


def test_refuse_mismatched_metadata_and_downgrade(tmp_path: Path) -> None:
    raw = release(tmp_path)
    with patch.object(packages, "verify_signature") as verify:
        with pytest.raises(packages.InvalidPackage):
            packages.authenticate("v1.0.0", True, raw, b"")
        verify.assert_not_called()
        changes: list[dict[str, object]] = [
            {"tag": "v12.3.5"},
            {"files": {}},
            {"files": {SETUP: {"size": True, "sha256": "0" * 64}}},
        ]
        for change in changes:
            with pytest.raises(packages.InvalidPackage):
                packages.authenticate(TAG, True, orjson.dumps(orjson.loads(raw) | change), b"")


@pytest.mark.parametrize(
    "member",
    [
        "../outside",
        "data/config.json",
        r"_internal\..\data\config.json",
        r"C:\evil",
        "/evil",
        "_internal/a:stream",
        "_internal/CON",
        "_internal/f.",
    ],
)
def test_never_extract_unexpected_members(tmp_path: Path, member: str) -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(EXE, b"x")
        z.writestr("_internal/test", b"x")
        z.writestr(member, b"bad")
    with pytest.raises(packages.InvalidPackage):
        extract_portable(stream, tmp_path / "next")
    assert not (tmp_path / "outside").exists()


def old_install(root: Path) -> None:
    root.mkdir()
    (root / EXE).write_bytes(b"old")
    (root / LIB).mkdir()
    (root / LIB / "lib").write_bytes(b"old")
    (root / "data").mkdir()
    (root / "data" / "config.json").write_bytes(b'{"custom": 123}')
    (root / "data" / "photo.png").write_bytes(b"photo")


@pytest.mark.parametrize("failure", [True, False])
def test_swap_keeps_profile_and_rolls_back_failed_launch(tmp_path: Path, failure: bool) -> None:
    root = tmp_path / "Earth Live"
    old_install(root)
    release(tmp_path)
    with (tmp_path / ZIP).open("rb") as source:
        extract_portable(source, tmp_path / "next")

    def check(exe: Path) -> None:
        assert exe.read_bytes() == b"new"
        if failure:
            raise OSError("Startup failed")

    if failure:
        with pytest.raises(OSError):
            replace_portable(root, tmp_path, check)
    else:
        replace_portable(root, tmp_path, check)
    expected = b"old" if failure else b"new"
    assert (root / EXE).read_bytes() == (root / LIB / "lib").read_bytes() == expected
    assert (root / "data" / "config.json").read_bytes() == b'{"custom": 123}'
    assert (root / "data" / "photo.png").read_bytes() == b"photo"
    assert not (root / "portable.flag").exists()


@pytest.mark.parametrize("approve", [False, True])
def test_helper_requires_ui_handoff(tmp_path: Path, approve: bool) -> None:
    root = tmp_path / "Земля"
    old_install(root)
    release(tmp_path)
    (tmp_path / (MANIFEST + ".sigstore.json")).write_bytes(b"bundle")
    if approve:
        (tmp_path / "proceed").touch()
    finished = win32event.CreateEvent(None, True, True, None)
    with patch.object(packages, "verify_signature"), patch.object(update, "_check_build") as smoke:
        assert update._commit(tmp_path, root, TAG, finished) is approve
        assert smoke.call_count == int(approve)
    assert (root / EXE).read_bytes() == (b"new" if approve else b"old")


def test_installed_variant_rechecks_and_does_not_change_autostart(tmp_path: Path) -> None:
    root = tmp_path / "Program Files" / "EarthLive"
    root.parent.mkdir()
    old_install(root)
    release(tmp_path)
    (root / "unins000.dat").touch()
    (root / "unins000.exe").touch()
    (tmp_path / (MANIFEST + ".sigstore.json")).write_bytes(b"bundle")
    (tmp_path / "proceed").touch()
    assert update.is_installed(root)
    assert f"/DIR={root}" in update.setup_arguments(root)
    assert "/MERGETASKS=!autostart" in update.setup_arguments(root)
    (tmp_path / SETUP).write_bytes(b"wrong")
    with (
        patch.object(packages, "verify_signature"),
        patch.object(update, "_run_installer") as launch,
    ):
        with pytest.raises(packages.InvalidPackage):
            update._commit(tmp_path, root, TAG, win32event.CreateEvent(None, True, True, None))
        launch.assert_not_called()
        (tmp_path / SETUP).write_bytes(b"setup")
        assert update._commit(tmp_path, root, TAG, win32event.CreateEvent(None, True, True, None))
        launch.assert_called_once_with(tmp_path / SETUP, root)


def test_backup_and_restart_preserve_custom_profile(tmp_path: Path) -> None:
    profile = tmp_path / "мой профиль.json"
    original = b'{"custom": 5, "paused": true,"theme": "dark"}'
    profile.write_bytes(original)
    paths = ConfigPaths(profile, portable=True)
    paths.backup_for_update()
    assert profile.read_bytes() == original
    backup = profile.with_suffix(".json.before-update.dpapi").read_bytes()
    assert original not in backup
    assert win32crypt.CryptUnprotectData(backup, None, None, None, 1)[1] == original
    assert paths.restart_args == ["--portable", "--config", str(profile)]
    assert ConfigPaths().restart_args == []


def test_runtime_check_does_not_start_controller() -> None:
    with patch.object(main, "build_app_controller") as start:
        assert main.main(["--check-update-runtime"]) == 0
        assert main.main(["--check-update-runtime", "v1.0.0"]) == 0
        assert main.main(["--check-update-runtime", "v1.0.1"]) == 1
        assert main.main(["--apply-update", TAG]) == 1
        start.assert_not_called()
