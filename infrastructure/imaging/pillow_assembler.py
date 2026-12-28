"""Validate and stitch a complete satellite frame before changing any output."""

from __future__ import annotations

import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

from domain.entities import AssembledImage, SatelliteImage, TileSpec
from domain.interfaces import ImageAssembler
from logger import get_logger

_logger = get_logger(__name__)


class PillowImageAssembler(ImageAssembler):
    def assemble(
        self,
        image: SatelliteImage,
        tile_paths: dict[TileSpec, Path],
        output_dir: Path,
    ) -> AssembledImage | None:
        dim = image.grid_size.dimension
        expected = {(x, y) for y in range(dim) for x in range(dim)}
        if (
            len(image.tiles) != dim * dim
            or set(tile_paths) != set(image.tiles)
            or {(t.column, t.row) for t in image.tiles} != expected
        ):
            _logger.warning("Incomplete or inconsistent tile grid. Keeping previous image.")
            return None
        name = f"{image.provider_name}_{image.grid_size.value}_{image.timestamp:%Y%m%d_%H%M%S}.png"
        output = output_dir / name
        temp: Path | None = None
        canvas: Image.Image | None = None
        side = 0
        try:
            for tile in image.tiles:
                with Image.open(tile_paths[tile], formats=("PNG",)) as part:
                    if not side:
                        side = part.width
                        if side > 550 or (image.provider_name == "himawari" and side != 550):
                            raise ValueError("Unexpected tile size")
                        canvas = Image.new("RGB", (dim * side, dim * side))
                    if part.size != (side, side) or canvas is None:
                        raise ValueError("Inconsistent tile dimensions")
                    part.load()
                    canvas.paste(part, (tile.column * side, tile.row * side))
            if canvas is None or (image.provider_name == "himawari" and not canvas.getbbox()):
                raise ValueError("Empty frame")
            output_dir.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=output_dir, suffix=".tmp", delete=False) as handle:
                temp = Path(handle.name)
                canvas.save(handle, format="PNG", optimize=True)
            with temp.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            temp.replace(output)
            return AssembledImage(image, output, digest, *canvas.size)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            _logger.warning("Unable to assemble a complete frame (%s).", type(exc).__name__)
            return None
        finally:
            if canvas is not None:
                canvas.close()
            if temp is not None:
                temp.unlink(missing_ok=True)
