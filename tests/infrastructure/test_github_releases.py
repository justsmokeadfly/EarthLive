from datetime import date
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import httpx
import pytest

from application import releases
from application.releases import ReleaseChecker, ReleaseStatus
from config import ConfigPaths, load_config, save_config
from domain.entities import AppConfig
from infrastructure.github_releases import LATEST_URL, RELEASES_URL, fetch_release, parse_release


def metadata(tag: str) -> dict[str, object]:
    return dict(
        tag_name=tag,
        html_url=f"{RELEASES_URL}/tag/{tag}",
        draft=False,
        prerelease=False,
        published_at="2026-03-01T22:30:00Z",
        body="## EarthLive " + tag + "\n- Changes\n",
    )


def test_numeric_release_order_and_final_after_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(releases, "TARGET", (2, 0, 0))
    monkeypatch.setattr(releases, "IS_PREVIEW", True)
    assert not parse_release(metadata("v1.99.99")).available
    assert parse_release(metadata("v2.0.0")).available
    monkeypatch.setattr(releases, "IS_PREVIEW", False)
    assert not parse_release(metadata("v2.0.0")).available
    assert parse_release(metadata("v2.0.1")).available
    monkeypatch.setattr(releases, "TARGET", (2, 9, 0))
    assert parse_release(metadata("v2.10.0")).available


@pytest.mark.parametrize(
    "changes",
    [
        {"tag_name": "v3.0.0-rc.1"},
        {"tag_name": "v2.0.1/../other"},
        {"tag_name": True},
        {"tag_name": "v3.0"},
        {"html_url": "https://example.org/tag/v2.0.1"},
        {"html_url": RELEASES_URL + "/tag/v2.0.2"},
        {"draft": True},
        {"prerelease": True},
        {"prerelease": "false"},
        {"published_at": "2026-10-11"},
        {"published_at": None},
    ],
)
def test_invalid_metadata(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_release(metadata("v2.0.1") | changes)


def test_only_read_metadata_from_the_expected_repository() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == LATEST_URL and request.method == "GET"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=metadata("v2.0.0"))

    info = fetch_release(httpx.MockTransport(respond))
    assert info is not None and info.tag == "v2.0.0" and info.published == date(2026, 3, 1)
    assert info.notes == "- Changes"


def test_before_first_public_release() -> None:
    assert fetch_release(httpx.MockTransport(lambda _: httpx.Response(404))) is None
    with pytest.raises(httpx.HTTPStatusError):
        fetch_release(httpx.MockTransport(lambda _: httpx.Response(500)))


def test_reject_oversized_and_redirected_responses() -> None:
    with pytest.raises(ValueError):
        fetch_release(httpx.MockTransport(lambda _: httpx.Response(200, content=b" " * 524289)))
    with pytest.raises(httpx.HTTPStatusError):
        fetch_release(
            httpx.MockTransport(
                lambda _: httpx.Response(302, headers={"Location": "https://example.org"})
            )
        )


def wait_for_check(checker: ReleaseChecker) -> ReleaseStatus:
    deadline = monotonic() + 2
    while (state := checker.snapshot()).checking:
        assert monotonic() < deadline
        sleep(0.005)
    return state


def test_reopen_during_check_cache_and_manual_retry() -> None:
    started = Event()
    unblock = Event()
    calls = []
    info = parse_release(metadata("v2.0.1"))

    def fetch() -> releases.Release:
        calls.append(1)
        started.set()
        unblock.wait(2)
        if len(calls) == 2:
            raise OSError("offline")
        return info

    checker = ReleaseChecker(fetch)
    try:
        assert checker.check().checking and started.wait(2)
        assert checker.check(force=True).checking
        assert checker.check().checking
    finally:
        unblock.set()
    assert wait_for_check(checker) == ReleaseStatus(info)
    assert checker.check() == ReleaseStatus(info) and len(calls) == 1
    assert checker.check(force=True).checking
    assert wait_for_check(checker) == ReleaseStatus(info, failed=True)
    assert checker.check().failed and len(calls) == 2
    assert checker.check(force=True).checking
    assert wait_for_check(checker) == ReleaseStatus(info) and len(calls) == 3


def test_checking_for_releases_does_not_enable_wallpaper_updates(tmp_path: Path) -> None:
    paths = ConfigPaths(override_config_path=tmp_path / "config.json")
    assert not load_config(paths).check_releases_on_startup
    save_config(paths, AppConfig(check_releases_on_startup=True, paused=True))
    config = load_config(paths)
    assert config.check_releases_on_startup and config.paused and not config.update_on_startup
