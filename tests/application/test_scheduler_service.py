import threading
import time

from application.results import UpdateResult
from application.scheduler_service import SchedulerService
from domain.enums import UpdateOutcome


def test_manual_trigger_preserves_forced_request_when_concurrent() -> None:
    calls: list[bool] = []
    done = threading.Event()

    def update(force: bool) -> UpdateResult:
        calls.append(force)
        done.set()
        return UpdateResult(UpdateOutcome.ALREADY_UP_TO_DATE, "ok")

    scheduler = SchedulerService(update)
    scheduler.start(check_interval_hours=24)
    try:
        scheduler.trigger_now(force=False)
        scheduler.trigger_now(force=True)
        assert done.wait(timeout=3)
        assert calls == [True]
    finally:
        scheduler.stop()


def test_scheduler_start_does_not_update_immediately_by_default() -> None:
    calls: list[bool] = []

    def update(force: bool) -> UpdateResult:
        calls.append(force)
        return UpdateResult(UpdateOutcome.ALREADY_UP_TO_DATE, "ok")

    scheduler = SchedulerService(update)
    scheduler.start(check_interval_hours=24)
    try:
        time.sleep(1.2)
        scheduler.stop()
        scheduler.start(check_interval_hours=24, run_immediately=False)
        time.sleep(0.1)
        assert calls == []
    finally:
        scheduler.stop()


def test_changing_interval_preserves_current_run_and_queued_manual_update() -> None:
    busy = threading.Event()
    release = threading.Event()
    complete = threading.Event()
    calls: list[bool] = []

    def update(force: bool) -> UpdateResult:
        calls.append(force)
        if len(calls) == 1:
            busy.set()
            release.wait(timeout=5)
        else:
            complete.set()
        return UpdateResult(UpdateOutcome.SUCCESS, "ok")

    scheduler = SchedulerService(update)
    scheduler.start(24, run_immediately=True)
    try:
        assert busy.wait(timeout=3)
        original = scheduler.get_next_run_at()
        scheduler.trigger_now()
        scheduler.set_interval(0.5)
        changed = scheduler.get_next_run_at()
        assert original and changed and changed < original
        assert calls == [False]
        release.set()
        assert complete.wait(timeout=3)
        assert calls == [False, True]
    finally:
        release.set()
        scheduler.stop()
