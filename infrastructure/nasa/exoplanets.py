"""One confirmed-planet count and a recent addition from NASA's PS table."""

from __future__ import annotations

import csv
import re
from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

import httpx
import orjson

from application.planet_counter import PlanetCount

TAP_URL = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
# A revised parameter set for an old planet must not make it look newly discovered.
# Rank by the first archive date per planet. Break same-day ties by publication
# month and name. The window count is calculated before selecting a single row.
_QUERY = (
    "select pl_name,added,confirmed from ("
    "select pl_name,min(releasedate) as added,count(*) over() as confirmed,"
    "max(disc_pubdate) as published from ps group by pl_name having max(default_flag)=1 "
    "order by added desc nulls last,published desc nulls last,pl_name) where rownum=1"
)
_MAX_BYTES = 2048


def overview_url(entry: PlanetCount) -> str:
    return "https://exoplanetarchive.ipac.caltech.edu/overview/" + quote(entry.name, safe="")


def fetch_confirmed(transport: httpx.BaseTransport | None = None) -> PlanetCount:
    with (
        httpx.Client(timeout=12, transport=transport, follow_redirects=False) as client,
        client.stream(
            "GET",
            TAP_URL,
            params={"query": _QUERY, "format": "csv"},
            headers={"Accept-Encoding": "identity"},
        ) as response,
    ):
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError("Unexpected encoding")
        content = bytearray()
        for block in response.iter_bytes(chunk_size=_MAX_BYTES + 1):
            if len(content) + len(block) > _MAX_BYTES:
                raise ValueError("Oversized TAP response")
            content.extend(block)
    try:
        header, row = csv.reader(StringIO(content.decode("utf-8-sig")), strict=True)
        name, added, number = row
    except (ValueError, csv.Error) as exc:
        raise ValueError("Invalid archive response") from exc
    if header != ["pl_name", "added", "confirmed"] or not re.fullmatch(r"[1-9][0-9]{0,8}", number):
        raise ValueError("Unexpected archive columns or count")
    return PlanetCount(int(number), datetime.now(UTC), name, date.fromisoformat(added))


class PlanetCache:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "exoplanets.json"

    def read(self) -> PlanetCount | None:
        try:
            with self.path.open("rb") as source:
                payload = source.read(_MAX_BYTES + 1)
            if len(payload) > _MAX_BYTES:
                return None
            raw = orjson.loads(payload)
            return PlanetCount.from_cache(raw)
        except (OSError, ValueError):
            return None

    def write(self, entry: PlanetCount) -> None:
        data = orjson.dumps(entry)
        temp: Path | None = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as output:
                temp = Path(output.name)
                output.write(data)
            temp.replace(self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
