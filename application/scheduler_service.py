"""Background scheduling service."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime

import schedule

from application.results import UpdateResult
from logger import get_logger

_logger = get_logger(__name__)
_POLL_INTERVAL_SECONDS = 1.0


class SchedulerService:
    """Runs recurring updates in a background thread and supports on-demand triggers."""

    def __init__(self, update_callback: Callable[[bool], UpdateResult]) -> None:
        self._update_callback = update_callback
        self._scheduler = schedule.Scheduler()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._trigger_event = threading.Event()
        self._lock = threading.Lock()
        self._next_run_at: datetime | None = None
        self._last_result: UpdateResult | None = None
        self._pending_force = False

    def start(self, check_interval_hours: float, run_immediately: bool = False) -> None:
        if self._thread is not None and self._thread.is_alive():
            _logger.warning("Scheduler already running; ignoring start() call.")
            return
        self.set_interval(check_interval_hours)
        self._stop_event.clear()
        self._trigger_event.clear()
        self._pending_force = False
        self._thread = threading.Thread(target=self._loop, name="EarthLiveScheduler", daemon=True)
        self._thread.start()
        _logger.info("Scheduler started (interval=%.1fh, immediate=%s).", check_interval_hours, run_immediately)
        if run_immediately:
            self.trigger_now(force=False)

    def set_interval(self, hours: float) -> None:
        """Replace the schedule without joining an in-flight download or losing pending work."""
        new_schedule = schedule.Scheduler()
        new_schedule.every(hours).hours.do(self._run_scheduled_update)
        with self._lock:
            self._scheduler = new_schedule
            self._next_run_at = new_schedule.next_run.astimezone()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        _logger.info("Scheduler stopped.")

    def trigger_now(self, force: bool = True) -> None:
        """Queue an immediate update; a forced request wins while pending."""
        with self._lock:
            self._pending_force = self._pending_force or force
        self._trigger_event.set()

    def get_next_run_at(self) -> datetime | None:
        with self._lock:
            return self._next_run_at

    def get_last_result(self) -> UpdateResult | None:
        with self._lock:
            return self._last_result

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            if self._trigger_event.is_set():
                self._trigger_event.clear()
                with self._lock:
                    force = self._pending_force
                    self._pending_force = False
                self._run_update(force=force)
            else:
                with self._lock:
                    current = self._scheduler
                current.run_pending()
            self._update_next_run()
            self._stop_event.wait(_POLL_INTERVAL_SECONDS)

    def _run_scheduled_update(self) -> None:
        self._run_update(force=False)

    def _run_update(self, force: bool) -> None:
        try:
            result = self._update_callback(force)
        except Exception:  # noqa: BLE001 - scheduler must never die
            _logger.exception("Update callback raised unexpectedly.")
            return
        with self._lock:
            self._last_result = result

    def _update_next_run(self) -> None:
        with self._lock:
            next_run = self._scheduler.next_run
            self._next_run_at = (
                next_run.astimezone() if next_run is not None and next_run.tzinfo is None else next_run
            )
