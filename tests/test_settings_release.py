"""Settings migration and release consistency."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from application import releases
from config import ConfigPaths, load_config, save_config
from domain.entities import AppConfig


def test_portable_package_uses_local_profile_on_double_click(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "EarthLive.exe"))
    assert ConfigPaths().data_dir != tmp_path / "data"
    (tmp_path / "portable.flag").touch()
    paths = ConfigPaths()
    assert paths.config_file == tmp_path / "data" / "config.json"
    assert paths.state_file == tmp_path / "data" / "state.json"
    assert paths.wallpapers_dir == tmp_path / "data" / "wallpapers"


def test_update_on_startup_round_trip(tmp_path: Path) -> None:
    paths = ConfigPaths(override_config_path=tmp_path / "config.json")
    save_config(paths, AppConfig(update_on_startup=True))
    assert load_config(paths).update_on_startup is True


def test_removed_photo_options_do_not_change_source(tmp_path: Path) -> None:
    paths = ConfigPaths(override_config_path=tmp_path / "config.json")
    paths.config_file.write_text(
        '{"space_mix_enabled":true,"provider":"nasa","check_interval_hours":6}',
        encoding="utf-8",
    )
    loaded = load_config(paths)
    assert loaded.provider == "himawari"
    assert loaded.check_interval_hours == 6
    assert not loaded.update_on_startup


def test_nonfinite_interval_uses_default(tmp_path: Path) -> None:
    paths = ConfigPaths(override_config_path=tmp_path / "config.json")
    paths.config_file.write_text(
        '{"check_interval_hours": "nan"}',
        encoding="utf-8",
    )
    loaded = load_config(paths)
    assert loaded.check_interval_hours == AppConfig().check_interval_hours


def test_legacy_config_is_recoverable_without_plaintext_key(tmp_path: Path) -> None:
    win32crypt = pytest.importorskip("win32crypt")
    paths = ConfigPaths(tmp_path / "config.json")
    original = b'{"language":"en","nasa_api_key":"private-test-value"}'
    paths.config_file.write_bytes(original)
    save_config(paths, load_config(paths))
    backup = (tmp_path / "config.json.v1.dpapi").read_bytes()
    assert b"private-test-value" not in backup
    assert win32crypt.CryptUnprotectData(backup, None, None, None, 1)[1] == original
    assert b"nasa_api_key" not in paths.config_file.read_bytes()
    assert load_config(paths).language.value == "en"


def test_corrupt_config_is_not_overwritten(tmp_path: Path) -> None:
    paths = ConfigPaths(tmp_path / "config.json")
    paths.config_file.write_bytes(b"{broken")
    with pytest.raises(ValueError):
        save_config(paths, AppConfig())
    assert paths.config_file.read_bytes() == b"{broken"


def _read_version_value(path: Path, prefix: str) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(prefix):
            return line.split('"')[1]
    raise AssertionError(f"Missing {prefix!r} in {path}")


def test_app_installer_and_downloader_versions_match() -> None:
    root = Path(__file__).resolve().parents[1]
    version = _read_version_value(root / "pyproject.toml", "version = ")
    about = _read_version_value(root / "ui" / "about_dialog.py", "APP_VERSION = ")
    installer = _read_version_value(root / "installer" / "EarthLive.iss", "#define MyAppVersion ")
    downloader = (root / "infrastructure" / "download" / "http_tile_downloader.py").read_text(
        encoding="utf-8"
    )

    assert version == about == installer
    if not releases.IS_PREVIEW:
        assert version == releases.DISPLAY_VERSION == ".".join(map(str, releases.TARGET))
        assert not releases.is_newer(releases.TARGET)
    assert f"EarthLive/{version}" in downloader


def test_onedir_release_is_published_as_complete_zip() -> None:
    root = Path(__file__).resolve().parents[1]
    spec = (root / "EarthLive.spec").read_text(encoding="utf-8")
    workflow = (root / ".github" / "workflows" / "release.yml").read_text(
        encoding="utf-8"
    )
    assert "coll = COLLECT(" in spec
    assert "            dist/EarthLive/EarthLive.exe\n" not in workflow
    assert 'EarthLive-${{ env.RELEASE_VERSION }}-Portable.zip' in workflow
    assert 'EarthLive-${{ env.RELEASE_VERSION }}-Setup.exe' in workflow
    assert 'EarthLive-${{ env.RELEASE_VERSION }}-update.json.sigstore.json' in workflow
    assert 'python -m sigstore sign --bundle' in workflow
    assert 'python -m tools.release_manifest "$env:RELEASE_TAG" --verify' in workflow
    assert "Smoke-test packaged application" in workflow
