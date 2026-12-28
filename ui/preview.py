"""Decode and resize original Himawari frames away from the Tk thread."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageTk

from application.history_files import observation_time
from ui import theme
from ui.i18n import Translator

_BLACK = "#000000"
Frame = tuple[Image.Image, tuple[int, int]]


def decode(path: Path, bounds: tuple[int, int]) -> Frame:
    with Image.open(path, formats=("PNG",)) as source:
        size = source.size
        if max(size) > 8800:
            raise ValueError("Invalid Himawari image size")
        source.thumbnail(bounds, Image.Resampling.LANCZOS, reducing_gap=2.0)
        return source.convert("RGB"), size


class Preview(ctk.CTkFrame):
    def __init__(
        self,
        master: Any,
        pool: ThreadPoolExecutor,
        tr: Translator,
        on_loaded: Callable[[tuple[int, int] | None], None],
        fullscreen: bool = False,
    ) -> None:
        super().__init__(
            master, width=1, height=1, fg_color=_BLACK, corner_radius=0 if fullscreen else 15
        )
        self.pool = pool
        self.tr = tr
        self.fullscreen = fullscreen
        self.on_loaded = on_loaded
        self.path: Path | None = None
        self.caption = ""
        self._job: Future[Frame] | None = None
        self._ticket: str | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._error = False
        self._bounds = (0, 0)
        self.surface = tk.Canvas(self, width=1, height=1, highlightthickness=0, bg=_BLACK)
        self.surface.pack(
            fill="both", expand=True, padx=0 if fullscreen else 12, pady=0 if fullscreen else 9
        )
        self.surface.bind("<Configure>", self._resize)

    def set_frame(self, path: Path | None, caption: str = "", reload: bool = False) -> None:
        self.caption = caption
        if self.path != path or reload or self._error:
            self.path = path
            self._error = False
            self._photo = None
            self.surface.delete("all")
            self._resize()
        self._paint()

    def _resize(self, event: tk.Event | None = None) -> None:
        if event:
            if self._bounds == (event.width, event.height):
                return
            self._bounds = (event.width, event.height)
        if self._ticket:
            self.after_cancel(self._ticket)
            self._ticket = None
        if self._job:
            self._job.cancel()
            self._job = None
        self._paint()
        if self.path:
            self._ticket = self.after(90, self._request)

    def _request(self) -> None:
        self._ticket = None
        if self.path is None:
            return
        w, h = self.surface.winfo_width(), self.surface.winfo_height()
        if min(w, h) <= 1:
            return
        if not self.fullscreen and w - h < 360 * self._get_widget_scaling():
            h -= round(47 * self._get_widget_scaling())
        self._job = self.pool.submit(decode, self.path, (w, max(1, h)))
        self._wait()

    def _wait(self) -> None:
        self._ticket = None
        if not self._job:
            return
        if not self._job.done():
            self._ticket = self.after(35, self._wait)
            return
        try:
            frame, size = self._job.result()
            self._photo = ImageTk.PhotoImage(frame, master=self.surface)
            self.on_loaded(size)
        except (OSError, ValueError, Image.DecompressionBombError):
            self._photo = None
            self._error = True
            self.on_loaded(None)
        self._job = None
        self._paint()

    def _paint(self) -> None:
        c = self.surface
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) <= 1:
            return
        c.delete("all")
        s = self._get_widget_scaling()
        narrow = w - h < 360 * s and not self.fullscreen
        if self._photo:
            c.create_image(w // 2, (h - (47 * s if narrow else 0)) // 2, image=self._photo)
        elif not self.path or self._error:
            c.create_text(
                w / 2,
                h / 2 - 15 * s,
                text=self.tr.get("home.broken" if self._error else "home.empty"),
                fill="#eaf4ff",
                font=(theme.FONT_FAMILY, -round(18 * s), "bold"),
            )
            if not self._error:
                c.create_text(
                    w / 2,
                    h / 2 + 19 * s,
                    text=self.tr.get("home.first"),
                    justify="center",
                    width=w - 32 * s,
                    fill="#acc6de",
                    font=(theme.FONT_FAMILY, -round(13 * s)),
                )
        if self.fullscreen or not self.path or not self._photo:
            return
        when = observation_time(self.path)
        stamp = self.tr.image_stamp(when) if when else ""
        x = round(10 * s)
        compact = narrow or w < 640 * s or h < 190 * s
        y = h - round((36 if compact else 55) * s)
        c.create_text(
            x,
            y,
            text="Himawari-8/9",
            fill="white",
            anchor="nw",
            font=(theme.FONT_FAMILY, -round(15 * s), "bold"),
        )
        if compact:
            c.create_text(
                w - x,
                h - 4 * s,
                text=self.caption,
                fill="#96cef9",
                anchor="se",
                font=(theme.FONT_FAMILY, -round(11 * s)),
            )
        else:
            c.create_text(
                x,
                y + 23 * s,
                text=stamp,
                fill="#d5e5f6",
                anchor="nw",
                font=(theme.FONT_FAMILY, -round(12 * s)),
            )
            c.create_text(
                w - x,
                h - 4 * s,
                text="NICT / JMA",
                fill="#b9c9de",
                anchor="se",
                font=(theme.FONT_FAMILY, -round(11 * s)),
            )
        c.create_text(
            x,
            h - 1 * s,
            text=stamp if compact else self.caption,
            fill="#96cef9",
            anchor="sw",
            font=(theme.FONT_FAMILY, -round(11 * s)),
        )

    def destroy(self) -> None:
        if self._ticket:
            self.after_cancel(self._ticket)
        if self._job:
            self._job.cancel()
        super().destroy()


def show_fullscreen(parent: Any, pool: ThreadPoolExecutor, tr: Translator, path: Path) -> None:
    window = theme.AppDialog(parent)
    window.configure(fg_color=_BLACK)
    window.title(tr.get("home.full"))
    window.transient(parent)
    view = Preview(window, pool, tr, lambda size: None, fullscreen=True)
    view.pack(expand=True, fill="both")
    view.set_frame(path)
    theme.action(window, "Esc", window.destroy, "close").place(relx=0.98, rely=0.03, anchor="ne")
    window.bind("<Escape>", lambda e: window.destroy())
    window.bind("<F11>", lambda e: window.destroy())
    view.surface.bind("<Double-Button-1>", lambda e: window.destroy())
    window.attributes("-fullscreen", True)
    window.focus_set()
