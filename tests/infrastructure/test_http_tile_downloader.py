from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from PIL import Image

from domain.entities import TileSpec
from infrastructure.download.http_tile_downloader import HttpTileDownloader, _read_tile


def _bytes(size: int = 550, fmt: str = "PNG") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (size, size), "white").save(buffer, format=fmt)
    return buffer.getvalue()


def test_only_correct_nict_png_is_accepted() -> None:
    assert HttpTileDownloader._is_valid_image_bytes(_bytes())
    for bad in [_bytes(8), _bytes(550, "JPEG"), b"<html>failure</html>", _bytes()[:-50]]:
        assert not HttpTileDownloader._is_valid_image_bytes(bad)


def test_declared_and_streamed_size_are_both_bounded() -> None:
    request = httpx.Request("GET", "https://example.invalid/tile.png")
    for headers in [{"content-length": "9999999"}, {}]:
        response = httpx.Response(
            200,
            headers={"content-type": "image/png", **headers},
            request=request,
            content=b"a" * (2 * 1024 * 1024 + 1),
        )
        if not headers:
            del response.headers["content-length"]
        with pytest.raises(ValueError):
            _read_tile(response)


@pytest.mark.parametrize("code", [429, 503])
def test_retry_and_cache_hit(tmp_path: Path, code: int) -> None:
    tile = TileSpec("https://example.invalid/tile.png", 0, 0, "frame.png")
    responses = [
        httpx.Response(code, headers={"retry-after": "3"}),
        httpx.Response(200, content=_bytes(), headers={"content-type": "image/png"}),
    ]
    client = httpx.Client(transport=httpx.MockTransport(lambda req: responses.pop(0)))
    downloader = HttpTileDownloader()
    with client, patch("time.sleep") as sleep:
        assert downloader._download_with_retry(client, tile, tmp_path / tile.cache_key, 1, 1)
        sleep.assert_called_once_with(3)
    with patch("httpx.Client", side_effect=AssertionError):
        assert downloader.fetch_missing((tile,), tmp_path, 1, 0) == {
            tile: tmp_path / tile.cache_key
        }
