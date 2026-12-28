"""Orbit palette. CTk selects the first color for light, the second for dark."""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

COLOR_BACKGROUND = ("#f0f4f9", "#1e2631")
SIDEBAR = ("#e6edf6", "#161f2b")
COLOR_SURFACE = ("#ffffff", "#293544")
COLOR_SURFACE_ALT = ("#e1e9f4", "#313e4e")
LINE = ("#ced9e6", "#3b4655")
COLOR_ACCENT = ("#09639e", "#86d2ff")
ACCENT_TEXT = ("#ffffff", "#092239")
COLOR_ACCENT_HOVER = ("#075384", "#a9e0ff")
COLOR_TEXT_PRIMARY = ("#162739", "#f3f7fc")
COLOR_TEXT_SECONDARY = ("#475f75", "#b6c8dc")
COLOR_SUCCESS = ("#00694a", "#78e3be")
COLOR_WARNING = ("#854f05", "#f3be74")
COLOR_ERROR = ("#a81816", "#ff948f")

FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
APP_ICON = str(ASSETS / "icon.ico")
FONT_FAMILY = "Segoe UI Variable Text" if (FONTS / "SegUIVar.ttf").exists() else "Segoe UI"
FONT_SIZE_TITLE = 21
FONT_SIZE_BODY = 13
FONT_SIZE_SMALL = 12
CORNER_RADIUS = 10
PADDING = 16

_GLYPHS = {
    "plus": 0xE710,
    "minus": 0xE738,
    "restore": 0xE73F,
    "menu": 0xE700,
    "home": 0xE80F,
    "gallery": 0xE91B,
    "favorites": 0xEB51,
    "liked": 0xEB52,
    "history": 0xE81C,
    "timelapse": 0xE8B2,
    "monitors": 0xE7F4,
    "settings": 0xE713,
    "about": 0xE946,
    "expand": 0xE740,
    "resolution": 0xE799,
    "clock": 0xE823,
    "cache": 0xEDA2,
    "update": 0xE72C,
    "pause": 0xE769,
    "play": 0xE768,
    "save": 0xE896,
    "folder": 0xE8B7,
    "left": 0xE76B,
    "right": 0xE76C,
    "close": 0xE8BB,
    "delete": 0xE74D,
    "check": 0xE73E,
    "apply": 0xE8B9,
    "language": 0xE8C1,
    "power": 0xE7E8,
}


class AppDialog(ctk.CTkToplevel):
    """Keep the product icon when CTk schedules its own title bar icon on Windows."""

    def __init__(self, master: Any) -> None:
        super().__init__(master)
        self.iconbitmap(APP_ICON)

    def iconbitmap(self, bitmap: str | None = None, default: str | None = None) -> Any:
        return super().wm_iconbitmap(APP_ICON if bitmap else bitmap, default)


def app_logo(size: int) -> Any:
    with Image.open(ASSETS / "icon.png") as image:
        return ctk.CTkImage(image.copy(), size=(size, size))


def font(size: int, bold: bool = False) -> Any:
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight="bold" if bold else "normal")


@lru_cache(maxsize=96)
def _glyphs(name: str, colors: tuple[str, str], size: int) -> tuple[Image.Image, Image.Image]:
    """Rasterize Windows vector icons at 4x for crisp high-DPI rendering."""
    face = FONTS / "SegoeIcons.ttf"
    if not face.exists():
        face = FONTS / "segmdl2.ttf"
    glyph = chr(_GLYPHS[name])
    face_font = ImageFont.truetype(str(face), size * 4 - 4)
    left, top, right, bottom = face_font.getbbox(glyph)
    images = []
    for color in colors:
        im = Image.new("RGBA", (size * 4, size * 4))
        xy = (size * 2 - (left + right) / 2, size * 2 - (top + bottom) / 2)
        ImageDraw.Draw(im).text(xy, glyph, font=face_font, fill=color)
        images.append(im)
    return images[0], images[1]


def icon(
    name: str, colors: tuple[str, str] = COLOR_TEXT_PRIMARY, size: int = 17, *, angle: int = 0
) -> Any:
    # CTkImage owns widget callbacks. Never retain it in a process-wide cache.
    light, dark = _glyphs(name, colors, size)
    if angle:
        light = light.rotate(angle, resample=Image.Resampling.BICUBIC)
        dark = (
            light
            if colors[0] == colors[1]
            else dark.rotate(angle, resample=Image.Resampling.BICUBIC)
        )
    return ctk.CTkImage(light_image=light, dark_image=dark, size=(size, size))


def action(
    parent: Any,
    title: str,
    command: Callable[[], Any],
    symbol: str = "",
    primary: bool = False,
    **kwargs: Any,
) -> Any:
    colors = ACCENT_TEXT if primary else COLOR_TEXT_PRIMARY
    options = dict(
        width=38,
        height=39,
        corner_radius=8,
        border_spacing=10 if title else 3,
        fg_color=COLOR_ACCENT if primary else COLOR_SURFACE,
        hover_color=COLOR_ACCENT_HOVER if primary else COLOR_SURFACE_ALT,
        text_color=colors,
        font=font(13, True),
        border_width=0 if primary else 1,
        border_color=LINE,
    )
    if symbol:
        options["image"] = icon(symbol, colors)
    options.update(kwargs)
    button = ctk.CTkButton(parent, text=title, command=command, **options)
    button.bind("<Return>", lambda e: button.invoke())
    button.bind("<space>", lambda e: button.invoke())
    return button
