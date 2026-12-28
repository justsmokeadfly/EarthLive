"""Shared release check for the About window and optional startup notice."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from threading import Lock, Thread
from time import monotonic

from logger import get_logger

_logger = get_logger(__name__)

# A stable tag matching TARGET is offered only to preview builds.
TARGET = (1, 0, 0)
IS_PREVIEW = False
DISPLAY_VERSION = f"{TARGET[0]}.{TARGET[1]} Preview" if IS_PREVIEW else ".".join(map(str, TARGET))


def is_newer(version: tuple[int, int, int]) -> bool:
    return version > TARGET or (IS_PREVIEW and version == TARGET)


@dataclass(frozen=True)
class Release:
    version: tuple[int, int, int]
    published: date
    notes: str

    @property
    def tag(self) -> str:
        return "v" + ".".join(map(str, self.version))

    @property
    def available(self) -> bool:
        return is_newer(self.version)


@dataclass(frozen=True)
class ReleaseStatus:
    release: Release | None = None
    checking: bool = False
    failed: bool = False


class ReleaseChecker:
    """One bounded background request, shared even if About is closed and reopened."""

    def __init__(self, fetch: Callable[[], Release | None]) -> None:
        self._fetch = fetch
        self._lock = Lock()
        self._state = ReleaseStatus()
        self._due = 0.0

    def snapshot(self) -> ReleaseStatus:
        with self._lock:
            return self._state

    def check(self, *, force: bool = False) -> ReleaseStatus:
        with self._lock:
            if not self._state.checking and (force or monotonic() >= self._due):
                self._state = ReleaseStatus(self._state.release, checking=True)
                Thread(target=self._run, name="GitHubReleases", daemon=True).start()
            return self._state

    def _run(self) -> None:
        try:
            release = self._fetch()
        except Exception as exc:
            _logger.warning("Release check failed (%s).", type(exc).__name__)
            with self._lock:
                self._state = ReleaseStatus(self._state.release, failed=True)
                self._due = monotonic() + 60
            return
        with self._lock:
            self._state = ReleaseStatus(release)
            self._due = monotonic() + 3600
