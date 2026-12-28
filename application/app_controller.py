"""Facade over the application layer, used by both the UI and the CLI."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from application.history_files import is_favorite, is_managed_frame, observation_time, set_favorite
from application.planet_counter import PlanetCounter, PlanetStatus
from application.progress import ProgressSnapshot, ProgressTracker
from application.releases import ReleaseChecker
from application.results import UpdateResult
from application.scheduler_service import SchedulerService
from application.update_wallpaper_use_case import UpdateWallpaperUseCase
from config import ConfigPaths, load_config, save_config
from domain.entities import AppConfig, Display
from domain.enums import UpdateOutcome, WallpaperMode
from domain.interfaces import StateRepository, TimelapseGenerator
from infrastructure.persistence.filesystem_cache_manager import FilesystemCacheManager
from infrastructure.system.autostart import AutostartManager
from infrastructure.wallpaper.multi_monitor_wallpaper_setter import (
    get_displays,
    get_monitor_count,
    protected_wallpapers,
    set_wallpapers_per_monitor,
)
from logger import get_logger

_logger = get_logger(__name__)


class AutostartError(OSError):
    """Windows rejected a requested change to the startup entry."""


@dataclass(frozen=True)
class StatusSnapshot:
    last_image_timestamp: datetime | None
    last_update_at: datetime | None
    last_successful_update_at: datetime | None
    next_update_at: datetime | None
    last_outcome: UpdateOutcome | None
    last_message: str
    cache_size_bytes: int
    resolution: str
    total_updates_applied: int


class AppController:
    """UI/CLI-facing facade coordinating config, scheduler, and use case."""

    def __init__(
        self,
        config_paths: ConfigPaths,
        use_case: UpdateWallpaperUseCase,
        state_repository: StateRepository,
        cache_manager: FilesystemCacheManager,
        autostart_manager: AutostartManager,
        timelapse_generator: TimelapseGenerator,
        progress_tracker: ProgressTracker,
        planet_counter: PlanetCounter,
        releases: ReleaseChecker,
    ) -> None:
        self.releases = releases
        self._planet_counter = planet_counter
        self.revision = 0
        self._config_paths = config_paths
        self._use_case = use_case
        self._state_repository = state_repository
        self._cache_manager = cache_manager
        self._autostart_manager = autostart_manager
        self._timelapse_generator = timelapse_generator
        self._progress_tracker = progress_tracker
        self._config = load_config(config_paths)
        self._scheduler = SchedulerService(update_callback=self._on_scheduled_update)
        self._notifier: Callable[[UpdateResult], None] | None = None

    @property
    def config_paths(self) -> ConfigPaths:
        return self._config_paths

    @property
    def wallpapers_dir(self) -> Path:
        return self._config_paths.wallpapers_dir

    def start(self) -> None:
        self._scheduler.start(
            check_interval_hours=self._config.check_interval_hours,
            run_immediately=self._config.update_on_startup,
        )

    def stop(self) -> None:
        self._scheduler.stop()

    def get_config(self) -> AppConfig:
        return self._config

    def update_config(self, new_config: AppConfig, *, change_autostart: bool = True) -> None:
        interval_changed = new_config.check_interval_hours != self._config.check_interval_hours
        save_config(self._config_paths, new_config)
        if change_autostart and new_config.autostart != self.is_autostart_enabled():
            manager = self._autostart_manager
            success = manager.enable() if new_config.autostart else manager.disable()
            if not success:
                save_config(self._config_paths, self._config)
                raise AutostartError("Unable to set Windows startup entry")
        self._config = new_config
        self.revision += 1
        if interval_changed:
            self._scheduler.set_interval(new_config.check_interval_hours)

    def is_autostart_enabled(self) -> bool:
        return self._autostart_manager.is_enabled()

    def set_release_checks(self, enabled: bool) -> None:
        self.update_config(replace(self._config, check_releases_on_startup=enabled), change_autostart=False)

    def trigger_update_now(self) -> None:
        self._scheduler.trigger_now(force=True)

    def set_notifier(self, notifier: Callable[[UpdateResult], None] | None) -> None:
        self._notifier = notifier

    def is_paused(self) -> bool:
        return self._config.paused

    def set_paused(self, paused: bool) -> None:
        updated = replace(self._config, paused=paused)
        save_config(self._config_paths, updated)
        self._config = updated
        self.revision += 1

    def get_displays(self) -> list[Display]:
        return get_displays()

    def get_library(self) -> list[Path]:
        frames = [p for p in self.wallpapers_dir.glob("himawari_*.png")
                  if is_managed_frame(p, self.wallpapers_dir) and observation_time(p) and p.is_file()]
        return sorted(frames, key=lambda p: p.stem[-15:], reverse=True)

    def toggle_favorite(self, path: Path) -> None:
        if not is_managed_frame(path, self.wallpapers_dir):
            raise ValueError("Invalid frame")
        set_favorite(path, self.wallpapers_dir, not is_favorite(path))
        self.revision += 1

    def get_history(self) -> list[Path]:
        state = self._state_repository.load()
        return [p for p in map(Path, state.history)
                if is_managed_frame(p, self.wallpapers_dir) and p.is_file()]

    def reapply_from_history(self, file_path: Path) -> bool:
        return self._use_case.reapply(file_path, self._config.wallpaper_mode)

    def apply_external_wallpaper(self, file_path: Path, mode: WallpaperMode) -> bool:
        return self._use_case.reapply(file_path, mode)

    def apply_wallpapers_per_monitor(self, wallpapers: dict[int, Path], screens: tuple[str, ...] = ()) -> bool:
        applied = set_wallpapers_per_monitor(wallpapers, screens)
        if applied:
            self.revision += 1
        return applied

    def get_monitor_count(self) -> int:
        return get_monitor_count()

    def delete_from_history(self, file_path: Path) -> bool:
        state = self._state_repository.load()
        path_str = str(file_path)
        if path_str not in state.history or not is_managed_frame(file_path, self.wallpapers_dir):
            return False
        if file_path.exists():
            active = protected_wallpapers()
            if active is None or file_path in active or is_favorite(file_path):
                return False
            try:
                file_path.unlink()
            except OSError:
                _logger.exception("Failed to delete wallpaper file: %s", file_path)
                return False
        state.history.remove(path_str)
        self._state_repository.save(state)
        self.revision += 1
        return True

    def create_timelapse(self, output_path: Path, frame_duration_ms: int = 200,
                         frames: list[Path] | None = None) -> bool:
        return self._timelapse_generator.create(
            list(reversed(self.get_history())) if frames is None else frames, output_path, frame_duration_ms
        )

    def get_progress(self) -> ProgressSnapshot:
        return self._progress_tracker.get()

    def get_planet_status(self) -> PlanetStatus:
        return self._planet_counter.snapshot()

    def refresh_planets(self) -> PlanetStatus:
        return self._planet_counter.snapshot(force=True)

    def get_status_snapshot(self) -> StatusSnapshot:
        state = self._state_repository.load()
        last_result = self._scheduler.get_last_result()
        return StatusSnapshot(
            state.last_timestamp,
            state.last_update_at,
            state.last_successful_update_at,
            self._scheduler.get_next_run_at(),
            last_result.outcome if last_result else state.last_outcome,
            last_result.message if last_result else "",
            self._cache_manager.get_cache_size_bytes(),
            self._config.grid_size.value,
            state.total_updates_applied,
        )

    def _on_scheduled_update(self, force: bool) -> UpdateResult:
        result = self._use_case.execute(self._config, force=force)
        self.revision += 1
        if self._notifier is not None:
            try:
                self._notifier(result)
            except Exception:
                _logger.exception("Notifier callback raised unexpectedly.")
        return result
