"""Unit tests for AppController.delete_from_history.

These tests construct a bare AppController instance (bypassing __init__,
which wires up config loading, the scheduler, and several infrastructure
singletons that aren't relevant here) and inject only the one
collaborator delete_from_history actually touches: the state repository.
This mirrors how the rest of the suite favors small, focused fakes over
heavyweight object graphs.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

if sys.platform != "win32":
    pytest.skip(
        "application.app_controller imports infrastructure.system.autostart, "
        "which requires the stdlib winreg module (Windows-only).",
        allow_module_level=True,
    )

from application.app_controller import AppController
from domain.entities import AppState
from domain.interfaces import StateRepository


@pytest.fixture(autouse=True)
def isolate_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("application.app_controller.protected_wallpapers", set)


class FakeStateRepository(StateRepository):
    """In-memory StateRepository fake with an optional counter."""

    def __init__(self, initial_state: AppState) -> None:
        self._state = initial_state
        self.save_count = 0

    def load(self) -> AppState:
        return self._state

    def save(self, state: AppState) -> None:
        self._state = state
        self.save_count += 1


def _make_bare_controller(state_repository: StateRepository, directory: Path) -> AppController:
    """Build an AppController with only `_state_repository` wired up,
    skipping the full constructor (config loading, scheduler, cache
    manager, autostart manager, etc.) that delete_from_history never
    touches.
    """
    controller = AppController.__new__(AppController)
    controller._state_repository = state_repository  # type: ignore[attr-defined]
    controller._config_paths = Mock(wallpapers_dir=directory)
    controller.revision = 0
    return controller


class TestDeleteFromHistory:
    """Tests for AppController.delete_from_history."""

    def test_protect_favorites_and_active_frames(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        path = tmp_path / "himawari_4x4_20260101_000000.png"
        path.write_bytes(b"untouched")
        controller = _make_bare_controller(FakeStateRepository(AppState(history=[str(path)])), tmp_path)
        controller.toggle_favorite(path)
        assert not controller.delete_from_history(path)
        assert controller.get_library() == [path]
        controller.toggle_favorite(path)
        monkeypatch.setattr("application.app_controller.protected_wallpapers", lambda: {path})
        assert not controller.delete_from_history(path)
        assert path.read_bytes() == b"untouched"

    def test_deletes_file_and_removes_history_entry(self, tmp_path: Path) -> None:
        wallpaper = tmp_path / "himawari_4x4_20260101_000000.png"
        wallpaper.write_bytes(b"fake png bytes")
        state = AppState(history=[str(wallpaper), "other.png"])
        repo = FakeStateRepository(state)
        controller = _make_bare_controller(repo, tmp_path)

        result = controller.delete_from_history(wallpaper)

        assert result is True
        assert not wallpaper.exists()
        assert str(wallpaper) not in repo.load().history
        assert "other.png" in repo.load().history
        assert repo.save_count == 1

    def test_missing_file_still_cleans_up_stale_history_entry(self, tmp_path: Path) -> None:
        wallpaper = tmp_path / "himawari_4x4_20260101_000000.png"
        state = AppState(history=[str(wallpaper)])
        repo = FakeStateRepository(state)
        controller = _make_bare_controller(repo, tmp_path)

        result = controller.delete_from_history(wallpaper)

        assert result is True
        assert repo.load().history == []

    def test_unlink_failure_leaves_history_untouched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        wallpaper = tmp_path / "himawari_4x4_20260101_000000.png"
        wallpaper.write_bytes(b"fake png bytes")
        state = AppState(history=[str(wallpaper)])
        repo = FakeStateRepository(state)
        controller = _make_bare_controller(repo, tmp_path)

        def _raise_os_error(self: Path) -> None:
            raise OSError("file is in use")

        monkeypatch.setattr(Path, "unlink", _raise_os_error)

        result = controller.delete_from_history(wallpaper)

        assert result is False
        assert str(wallpaper) in repo.load().history
        assert repo.save_count == 0

    def test_untracked_image_is_not_deleted(
        self, tmp_path: Path
    ) -> None:
        """Even a correctly named file needs a corresponding history record."""
        wallpaper = tmp_path / "himawari_4x4_20260101_000000.png"
        wallpaper.write_bytes(b"fake png bytes")
        state = AppState(history=[])
        repo = FakeStateRepository(state)
        controller = _make_bare_controller(repo, tmp_path)

        result = controller.delete_from_history(wallpaper)

        assert result is False
        assert wallpaper.exists()
        assert repo.save_count == 0

    def test_foreign_path_in_history_is_not_deleted(self, tmp_path: Path) -> None:
        foreign = tmp_path / "himawari_4x4_20260101_000000.png"
        foreign.write_bytes(b"untouched")
        repo = FakeStateRepository(AppState(history=[str(foreign)]))
        controller = _make_bare_controller(repo, tmp_path / "wallpapers")
        assert not controller.delete_from_history(foreign)
        assert foreign.read_bytes() == b"untouched"
