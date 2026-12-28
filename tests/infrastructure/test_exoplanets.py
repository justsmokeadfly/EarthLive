from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import httpx
import pytest

from application.planet_counter import PlanetCount, PlanetCounter, PlanetStatus
from domain.enums import Language
from infrastructure.nasa.exoplanets import TAP_URL, PlanetCache, fetch_confirmed, overview_url
from ui.i18n import Translator
from ui.main_window import _planet_text


def _finished(counter: PlanetCounter) -> PlanetStatus:
    deadline = monotonic() + 2
    while (status := counter.snapshot()).refreshing:
        assert monotonic() < deadline
        sleep(0.005)
    return status


def _entry(count: int, name: str = "HD 120056 b") -> PlanetCount:
    return PlanetCount(count, datetime.now(UTC), name, date(2025, 1, 21))


def test_confirmed_only() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url).split("?")[0] == TAP_URL
        query = request.url.params["query"]
        assert "min(releasedate)" in query and "count(*) over()" in query
        assert "group by pl_name having max(default_flag)=1" in query
        assert "order by added desc" in query and "rownum=1" in query
        assert request.url.params["format"] == "csv"
        return httpx.Response(
            200, content=b'pl_name,added,confirmed\r\n"HD 120056 b","2025-01-21",12345\r\n'
        )

    entry = fetch_confirmed(httpx.MockTransport(respond))
    assert entry.count == 12345 and entry.added == date(2025, 1, 21)
    assert entry.name == "HD 120056 b"
    assert (
        overview_url(entry) == "https://exoplanetarchive.ipac.caltech.edu/overview/HD%20120056%20b"
    )
    assert overview_url(_entry(4, "BD+20 123 b")).endswith("/BD%2B20%20123%20b")


@pytest.mark.parametrize(
    "data",
    [
        b"confirmed\n0",
        b"wrong\n33",
        b"<html>failure</html>",
        b"1" * 2049,
        b"pl_name,added,confirmed\n",
        b"pl_name,added,confirmed\nA,2024-01-01,3\nB,2024-01-02,4",
        b"pl_name,added,confirmed\n,2024-01-01,45",
        b"pl_name,added,confirmed\nA,2024-01-01,0",
        b"pl_name,added,confirmed\nA,2050-12-01,4",
        b"pl_name,added,confirmed\nB,broken,45",
        b"pl_name,added,confirmed\nhttps://other.example,2024-01-01,4",
        b"pl_name,added,confirmed\n..,2024-01-01,4",
    ],
)
def test_bad_count(data: bytes) -> None:
    with pytest.raises(ValueError):
        fetch_confirmed(httpx.MockTransport(lambda req: httpx.Response(200, content=data)))


def test_refuse_redirect() -> None:
    with pytest.raises(httpx.HTTPStatusError):
        fetch_confirmed(
            httpx.MockTransport(
                lambda _: httpx.Response(302, headers={"location": "https://example.org/"})
            )
        )


def test_latest_name_changes_even_when_count_stays_the_same(tmp_path: Path) -> None:
    cache = PlanetCache(tmp_path)
    old = _entry(55, "Planet A")
    new = _entry(55, "Planet B")
    counter = PlanetCounter(lambda: new, old, cache.write)
    assert counter.snapshot().entry == old
    counter.snapshot(force=True)
    assert _finished(counter).entry == cache.read() == new
    assert overview_url(new) != overview_url(old)


def test_persistent_count_and_labels(tmp_path: Path) -> None:
    cache = PlanetCache(tmp_path)
    entry = _entry(12345)
    cache.write(entry)
    assert cache.read() == entry
    assert _planet_text(PlanetStatus(entry), Translator(Language.RU))[0] == "12\u202f345"
    assert _planet_text(PlanetStatus(entry), Translator(Language.EN))[0] == "12,345"
    assert _planet_text(PlanetStatus(None, failed=True), Translator(Language.RU)) == (
        "—",
        "Нет данных",
    )
    assert _planet_text(PlanetStatus(entry, failed=True), Translator(Language.EN))[1].startswith(
        "Cached"
    )
    for raw in [b"{}", b"{broken", b'{"checked_at":"bad","count":1}', b"x" * 512]:
        cache.path.write_bytes(raw)
        assert cache.read() is None


def test_fresh_cache_skips_network() -> None:
    entry = _entry(12345)
    counter = PlanetCounter(lambda: pytest.fail("unexpected fetch"), entry, lambda _: None)
    assert counter.snapshot() == PlanetStatus(entry)


def test_single_flight_and_persistence() -> None:
    started = Event()
    release = Event()
    saved = Event()
    calls: list[int] = []

    def fetch() -> PlanetCount:
        calls.append(1)
        started.set()
        release.wait(2)
        return _entry(9876)

    counter = PlanetCounter(fetch, None, lambda _: saved.set())
    assert counter.snapshot().refreshing
    assert started.wait(2)
    assert counter.snapshot().refreshing
    release.set()
    assert saved.wait(2)
    entry = _finished(counter).entry
    assert entry is not None and entry.count == 9876
    assert calls == [1]


def test_timeout_keeps_last_good_reading_and_delays_retry() -> None:
    stale = PlanetCount(222, datetime.now(UTC) - timedelta(days=2), "Planet C", date(2024, 1, 1))
    calls: list[int] = []

    def fail() -> PlanetCount:
        calls.append(1)
        raise httpx.ReadTimeout("offline")

    counter = PlanetCounter(fail, stale, lambda _: pytest.fail("bad save"))
    counter._refresh()
    assert counter.snapshot() == PlanetStatus(stale, failed=True)
    assert calls == [1]


def test_refresh_skips_fresh_cache_and_shares_inflight_write() -> None:
    original = _entry(321)
    writing = Event()
    release = Event()
    written: list[PlanetCount] = []

    def persist(entry: PlanetCount) -> None:
        written.append(entry)
        writing.set()
        release.wait(2)

    counter = PlanetCounter(lambda: _entry(322), original, persist)
    assert counter.snapshot() == PlanetStatus(original)
    busy = counter.snapshot(force=True)
    try:
        assert busy == PlanetStatus(original, refreshing=True)
        assert writing.wait(2)
        assert _planet_text(busy, Translator(Language.RU)) == ("321", "Проверяем…")
        for _ in range(10):
            assert counter.snapshot(force=True) == busy
        assert counter.snapshot() == busy
    finally:
        release.set()
    assert _finished(counter) == PlanetStatus(written[0])
    assert len(written) == 1 and written[0].count == 322
    assert counter.snapshot() == PlanetStatus(written[0])


def test_manual_retry_after_failure_does_not_wait_an_hour(tmp_path: Path) -> None:
    cache = PlanetCache(tmp_path)
    original = _entry(123)
    cache.write(original)
    attempts: list[int] = []

    def fetch() -> PlanetCount:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("offline")
        return _entry(124, "Planet D")

    counter = PlanetCounter(fetch, original, cache.write)
    assert counter.snapshot(force=True).refreshing
    assert _finished(counter) == PlanetStatus(original, failed=True)
    assert cache.read() == original and len(attempts) == 1
    assert counter.snapshot(force=True).refreshing
    result = _finished(counter)
    assert result.entry and result.entry.count == 124 and not result.failed
    assert cache.read() == result.entry and len(attempts) == 2
