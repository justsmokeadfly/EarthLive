"""Compact NASA counter refresh control for both sidebar layouts."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from typing import Any

import customtkinter as ctk

from application.planet_counter import PlanetStatus
from ui import theme as t
from ui.i18n import Translator

_BLUE = ("#a9dfff", "#a9dfff")


class PlanetRefresh(ctk.CTkButton):
    def __init__(self, master: Any, tr: Translator, refresh: Callable[[], None]) -> None:
        self._frames = {0: t.icon("update", _BLUE, 15)}
        super().__init__(
            master,
            width=28,
            height=28,
            corner_radius=6,
            border_spacing=2,
            text="",
            image=self._frames[0],
            command=self._start,
            fg_color="#2b4260",
            hover_color="#3c5a80",
            border_width=0,
        )
        self._refresh = refresh
        self._tr = tr
        self._busy = False
        self._frame = 0
        self._tip_key = "planets.refresh"
        self._tip: Any = None
        self._timer: str | None = None
        tk.Frame.configure(self, takefocus=True)
        # Bind the whole control so crossing the icon does not dismiss the hint.
        tk.Misc.bind(self, "<Map>", self._resume)
        tk.Misc.bind(self, "<Unmap>", self._hide)
        for event in ("<Enter>", "<FocusIn>"):
            tk.Misc.bind(self, event, self._show_tip)
        for event in ("<Leave>", "<FocusOut>"):
            tk.Misc.bind(self, event, self._dismiss)
        for event in ("<Return>", "<space>"):
            tk.Misc.bind(self, event, lambda _: self.invoke())

    def _start(self) -> None:
        self._dismiss()
        if not self._busy:
            self._refresh()

    def set_status(self, status: PlanetStatus) -> None:
        was_busy = self._busy
        self._busy = status.refreshing
        self._dismiss()
        self._stop()
        self.configure(state="disabled" if self._busy else "normal")
        if self._busy:
            self._tip_key = "planets.loading"
            self._frame = 0
            self._resume()
        elif status.failed:
            self._tip_key = "planets.retry"
            self.configure(image=t.icon("update", ("#ffd28b", "#ffd28b"), 15))
        else:
            self._tip_key = "planets.refresh"
            if was_busy and self.winfo_ismapped():
                self.configure(image=t.icon("check", ("#85edc3", "#85edc3"), 15))
                self._timer = self.after(1400, self._ready)
            else:
                self._ready()

    def _ready(self) -> None:
        self._timer = None
        self.configure(image=self._frames[0])

    def _resume(self, event: tk.Event | None = None) -> None:
        if self._busy and self._timer is None and self.winfo_ismapped():
            self._spin()

    def _spin(self) -> None:
        self._frame = (self._frame + 12) % 360
        if self._frame not in self._frames:
            self._frames[self._frame] = t.icon("update", _BLUE, 15, angle=-self._frame)
        self.configure(image=self._frames[self._frame])
        self._timer = self.after(33, self._spin)

    def _stop(self) -> None:
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None

    def _show_tip(self, event: tk.Event) -> None:
        if self._tip is not None:
            return
        root = self.winfo_toplevel()
        self._tip = ctk.CTkLabel(
            root,
            text=self._tr.get(self._tip_key),
            font=t.font(12, True),
            fg_color="#102035",
            text_color="#f0f7ff",
            corner_radius=6,
            padx=10,
            height=29,
        )
        self._tip.place(in_=self, relx=1, x=6, y=-2, anchor="sw")
        self._tip.lift()

    def _dismiss(self, event: tk.Event | None = None) -> None:
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None

    def _hide(self, event: tk.Event | None = None) -> None:
        self._dismiss()
        if self._busy:
            self._stop()

    def destroy(self) -> None:
        self._dismiss()
        self._stop()
        super().destroy()
