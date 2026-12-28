"""Compile the original vector artwork as a multi-size PNG-backed Windows icon."""

import struct
from pathlib import Path

import resvg_py

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SIZES = (16, 20, 24, 28, 32, 40, 48, 64, 96, 128, 256)


def main() -> None:
    svg = (ASSETS / "orbit.svg").read_text(encoding="utf-8")
    table = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    images = bytearray()
    for size in SIZES:
        source = svg
        if size <= 32:
            source = svg.replace('stroke-width="5"', 'stroke-width="8"')
        png = resvg_py.svg_to_bytes(
            svg_string=source, width=size, height=size, skip_system_fonts=True
        )
        offset = 6 + 16 * len(SIZES) + len(images)
        table.extend(
            struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        )
        images.extend(png)
        if size == 256:
            (ASSETS / "icon.png").write_bytes(png)
    (ASSETS / "icon.ico").write_bytes(table + images)


if __name__ == "__main__":
    main()
