"""On-demand UI statistic, independent from the wallpaper scheduler."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from threading import Lock, Thread

from logger import get_logger

_logger = get_logger(__name__)
_LIFETIME = timedelta(days=1)
_RETRY = timedelta(hours=1)


@dataclass(frozen=True)
class PlanetCount:
    count: int
    checked_at: datetime
    name: str
    added: date

    def __post_init__(self) -> None:
        if type(self.count) is not int or not 0 < self.count < 10**9:
            raise ValueError("Invalid confirmed planet count")
        if self.checked_at.tzinfo is None or self.checked_at > datetime.now(UTC):
            raise ValueError("Invalid check timestamp")
        if (
            not isinstance(self.name, str)
            or not 1 <= len(self.name) <= 100
            or not self.name.isprintable()
            or self.name.strip() != self.name
            or not any(c.isalnum() for c in self.name)
            or any(c in self.name for c in "/\\:?#%")
        ):
            raise ValueError("Invalid archive object name")
        if self.added > self.checked_at.astimezone(UTC).date():
            raise ValueError("Future archive entry")

    @classmethod
    def from_cache(cls, raw: object) -> PlanetCount | None:
        if not isinstance(raw, dict):
            return None
        try:
            return cls(
                count=raw["count"],
                checked_at=datetime.fromisoformat(raw["checked_at"]),
                name=raw["name"],
                added=date.fromisoformat(raw["added"]),
            )
        except (KeyError, TypeError, ValueError):
            return None


@dataclass(frozen=True)
class PlanetStatus:
    entry: PlanetCount | None
    refreshing: bool = False
    failed: bool = False


class PlanetCounter:
    def __init__(
        self,
        fetch: Callable[[], PlanetCount],
        cached: PlanetCount | None,
        persist: Callable[[PlanetCount], None],
    ) -> None:
        self._fetch = fetch
        self._persist = persist
        self._lock = Lock()
        self._status = PlanetStatus(cached)
        self._due = cached.checked_at + _LIFETIME if cached else datetime.min.replace(tzinfo=UTC)

    def snapshot(self, *, force: bool = False) -> PlanetStatus:
        """Manual checks skip the deadline, but always share an in-flight request."""
        with self._lock:
            if not self._status.refreshing and (force or datetime.now(UTC) >= self._due):
                self._status = PlanetStatus(self._status.entry, refreshing=True)
                Thread(target=self._refresh, name="ExoplanetArchive", daemon=True).start()
            return self._status

    def _refresh(self) -> None:
        try:
            entry = self._fetch()
        except Exception as exc:
            _logger.warning("Exoplanet Archive query failed (%s).", type(exc).__name__)
            with self._lock:
                self._status = PlanetStatus(self._status.entry, failed=True)
                self._due = datetime.now(UTC) + _RETRY
            return
        try:
            self._persist(entry)
        except OSError:
            _logger.warning("Could not save the exoplanet count.")
        finally:
            # Keep the request busy until the cache write finishes. A second
            # manual check must not race the previous write to disk.
            with self._lock:
                self._status = PlanetStatus(entry)
                self._due = entry.checked_at + _LIFETIME
