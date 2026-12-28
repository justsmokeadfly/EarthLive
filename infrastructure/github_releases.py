"""Read stable release metadata only. Never fetch installers or follow supplied links."""

from __future__ import annotations

import re
from datetime import datetime
from time import monotonic

import httpx
import orjson

from application.releases import Release

_REPO = "justsmokeadfly/EarthLive"
SOURCE_URL = f"https://github.com/{_REPO}"
RELEASES_URL = SOURCE_URL + "/releases"
LATEST_URL = f"https://api.github.com/repos/{_REPO}/releases/latest"
_MAX_BYTES = 512 * 1024
_PART = r"(0|[1-9][0-9]{0,5})"
_TAG = re.compile(rf"v{_PART}\.{_PART}\.{_PART}")


def version_from_tag(tag: str) -> tuple[int, int, int]:
    match = _TAG.fullmatch(tag)
    if not match:
        raise ValueError("Unknown release tag")
    return int(match[1]), int(match[2]), int(match[3])


def parse_release(raw: object) -> Release:
    if (
        not isinstance(raw, dict)
        or raw.get("draft") is not False
        or raw.get("prerelease") is not False
    ):
        raise ValueError("Expected a published stable release")
    tag, stamp = raw.get("tag_name"), raw.get("published_at")
    if not isinstance(tag, str) or not isinstance(stamp, str):
        raise ValueError("Unknown release format")
    version = version_from_tag(tag)
    if raw.get("html_url") != f"{RELEASES_URL}/tag/{tag}":
        raise ValueError("Unexpected release repository")
    published = datetime.fromisoformat(stamp)
    if published.tzinfo is None:
        raise ValueError("Missing timezone")
    body = raw.get("body")
    # Render a short plain-text excerpt. Remote Markdown is never executed.
    notes = ""
    if isinstance(body, str):
        lines = []
        for line in body[:4096].splitlines():
            text = "".join(c for c in line if c.isprintable()).strip(" #*~")
            if text and not ("EarthLive" in text and tag in text):
                lines.append(text)
        notes = "\n".join(lines)
        if len(notes) > 800 or len(body) > 4096:
            notes = notes[:800] + "…"
    return Release(version, published.date(), notes)


def fetch_release(transport: httpx.BaseTransport | None = None) -> Release | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "Accept-Encoding": "identity",
        "User-Agent": "EarthLive",
    }
    deadline = monotonic() + 15
    with (
        httpx.Client(timeout=8, transport=transport, follow_redirects=False) as client,
        client.stream("GET", LATEST_URL, headers=headers) as response,
    ):
        if response.status_code == 404:
            # A new repository may have no public stable release yet.
            return None
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError("Unexpected encoding")
        payload = bytearray()
        for block in response.iter_bytes(chunk_size=8192):
            if monotonic() > deadline or len(payload) + len(block) > _MAX_BYTES:
                raise ValueError("GitHub response exceeds limits")
            payload.extend(block)
    return parse_release(orjson.loads(payload))
