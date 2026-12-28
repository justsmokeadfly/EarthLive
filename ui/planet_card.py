"""A localised NASA reading shared by the sidebar and its compact view."""

from __future__ import annotations

import math
import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import messagebox
from typing import Any

import customtkinter as ctk

from application.planet_counter import PlanetStatus
from domain.enums import Language
from infrastructure.nasa.exoplanets import overview_url
from ui import theme as t
from ui.i18n import Translator
from ui.planet_refresh import PlanetRefresh

_CARD = "#1c2b45"
_PALE = "#c2d8f3"
_LINK = "#8fdaff"


def planet_text(status: PlanetStatus, tr: Translator) -> tuple[str, str]:
    entry = status.entry
    if not entry:
        return "—", tr.get("planets.failed" if status.failed else "planets.loading")
    number = f"{entry.count:,}"
    if tr.language == Language.RU:
        number = number.replace(",", "\u202f")
    if status.refreshing:
        return number, tr.get("planets.loading")
    stamp = entry.checked_at.astimezone().strftime(
        "%d.%m.%Y" if tr.language == Language.RU else "%Y-%m-%d"
    )
    key = "planets.saved" if status.failed else "planets.checked"
    return number, tr.get(key, date=stamp)


def _illustration(canvas: tk.Canvas, scale: float) -> None:
    """Decorative orbit, independent of the selected planet."""
    canvas.delete("all")

    def ring(a: int, b: int, start: float, end: float) -> list[float]:
        points = []
        for i in range(81):
            angle = start + (end - start) * i / 80
            x, y = a * math.cos(angle), b * math.sin(angle)
            points += [(35 + x * 0.92 + y * 0.39) * scale, (23 - x * 0.39 + y * 0.92) * scale]
        return points

    canvas.create_line(*ring(44, 13, 0, 6.29), fill="#48608c", smooth=True)
    canvas.create_line(*ring(55, 19, 0, 6.29), fill="#304e77", smooth=True)
    for i in range(40):
        v = i / 40
        r = 17 * (1 - v)
        x, y = 35 - 8 * v, 23 - 7 * v
        color = f"#{int(23+146*v**2):02x}{int(28+211*v):02x}{int(84+170*math.sqrt(v)):02x}"
        canvas.create_oval(
            (x - r) * scale,
            (y - r) * scale,
            (x + r) * scale,
            (y + r) * scale,
            fill=color,
            outline="",
        )
    canvas.create_line(*ring(44, 13, 0, 3.14), fill="#7fa3d2", smooth=True)
    canvas.create_oval(5 * scale, 23 * scale, 9 * scale, 27 * scale, fill="#94e9ff", outline="")


class PlanetCard(ctk.CTkFrame):
    def __init__(
        self,
        master: Any,
        tr: Translator,
        refresh: Callable[[], None],
        width: int = 188,
    ) -> None:
        super().__init__(
            master,
            width=width,
            height=193,
            corner_radius=14,
            fg_color=_CARD,
            border_width=1,
            border_color="#344869",
        )
        self._tr = tr
        self._last: PlanetStatus | None = None
        self._link_width = width - 18

        def label(value: str, y: int, size: int = 11, bold: bool = False) -> Any:
            widget = ctk.CTkLabel(
                self,
                text=value,
                font=t.font(size, bold),
                height=1,
                text_color="#f5faff" if bold else _PALE,
                anchor="w",
                justify="left",
            )
            widget.place(x=13, y=y)
            return widget

        self.number = label("—", 7, 30, True)
        label(tr.get("home.archive"), 49, 13, True)
        self.orbit = tk.Canvas(self, bg=_CARD, highlightthickness=0)
        self.orbit.place(relx=0.60, rely=0.025, relwidth=0.37, relheight=0.222)
        self.orbit.bind("<Configure>", lambda e: _illustration(self.orbit, e.width / 75))
        ctk.CTkFrame(self, height=1, fg_color="#384e6e").place(x=13, y=86, relwidth=0.85)
        self.added = label("", 94)
        self.link = ctk.CTkButton(
            self,
            text="—",
            width=self._link_width,
            height=28,
            corner_radius=7,
            fg_color="transparent",
            hover_color="#2b4260",
            text_color=_LINK,
            text_color_disabled=_PALE,
            anchor="w",
            border_spacing=4,
            state="disabled",
            command=self._open_planet,
            font=t.font(15, True),
        )
        self.link.place(x=9, y=110)
        self._hint: Any = None
        tk.Misc.bind(self.link, "<Enter>", self._show_hint)
        tk.Misc.bind(self.link, "<Leave>", self._hide_hint)
        tk.Misc.bind(self.link, "<Unmap>", self._hide_hint)
        tk.Frame.configure(self.link, takefocus=True)
        for event in ("<Return>", "<space>"):
            tk.Misc.bind(self.link, event, lambda _: self.link.invoke())
        tk.Misc.bind(self.link, "<FocusIn>", lambda _: self.link.configure(fg_color="#2b4260"))
        tk.Misc.bind(self.link, "<FocusOut>", lambda _: self.link.configure(fg_color="transparent"))
        label("NASA Exoplanet Archive", 147)
        self.detail = label("", 163)
        self.refresh = PlanetRefresh(self, tr, refresh)
        self.refresh.configure(bg_color=_CARD)
        self.refresh.place(relx=1, rely=1, x=-10, y=-14, anchor="se")

    def _show_hint(self, event: tk.Event) -> None:
        if self._hint is not None or not self._last or not self._last.entry:
            return
        self._hint = ctk.CTkLabel(
            self.winfo_toplevel(),
            text=self._tr.get("planets.open", name=self._last.entry.name),
            fg_color="#102035",
            text_color="#f0f7ff",
            corner_radius=6,
            font=t.font(12, True),
            padx=10,
            pady=5,
            wraplength=250,
        )
        self._hint.place(in_=self.link, relx=0, x=-4, y=-3, anchor="sw")
        self._hint.lift()

    def _hide_hint(self, event: tk.Event | None = None) -> None:
        if self._hint is not None:
            self._hint.destroy()
            self._hint = None

    def destroy(self) -> None:
        self._hide_hint()
        super().destroy()

    def _open_planet(self) -> None:
        self._hide_hint()
        if not self._last or not self._last.entry:
            return
        try:
            if webbrowser.open(overview_url(self._last.entry)):
                return
        except (OSError, webbrowser.Error):
            pass
        messagebox.showerror(
            "NASA Exoplanet Archive",
            self._tr.get("release.open_failed"),
            parent=self,
        )

    def _set_link(self, name: str) -> None:
        # Measure logical pixels so the external-link arrow fits at any display scale.
        for size in (15, 14, 13, 12, 11):
            font = t.font(size, True)
            if font.measure(name + "  ↗") <= self._link_width - 12:
                break
        text = name
        while len(text) > 1 and font.measure(text + "  ↗") > self._link_width - 12:
            text = text.removesuffix("…")[:-1] + "…"
        self.link.configure(text=text + "  ↗", font=font, state="normal")

    def set_planets(self, status: PlanetStatus) -> None:
        if status == self._last:
            return
        previous = self._last.entry if self._last else None
        self._hide_hint()
        self._last = status
        number, detail = planet_text(status, self._tr)
        self.number.configure(text=number)
        self.detail.configure(text=detail)
        self.refresh.set_status(status)
        entry = status.entry
        if entry:
            pattern = "%d.%m.%Y" if self._tr.language == Language.RU else "%Y-%m-%d"
            self.added.configure(
                text=self._tr.get("planets.new", date=entry.added.strftime(pattern))
            )
            if not previous or previous.name != entry.name:
                self._set_link(entry.name)
        else:
            self.link.configure(text="—", state="disabled")
            self.added.configure(text=self._tr.get("planets.latest"))
