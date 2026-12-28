"""Orbit navigation and the independent NASA archive readout."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import customtkinter as ctk

from application.planet_counter import PlanetStatus
from ui import theme as t
from ui.i18n import Translator
from ui.planet_card import PlanetCard, planet_text
from ui.planet_refresh import PlanetRefresh

PAGES = (
    "home",
    "gallery",
    "favorites",
    "history",
    "timelapse",
    "monitors",
    "settings",
    "about",
)


class Sidebar(ctk.CTkFrame):
    def __init__(
        self,
        master: Any,
        tr: Translator,
        open_page: Callable[[str], None],
        toggle: Callable[[], None],
        refresh_planets: Callable[[], PlanetStatus],
    ) -> None:
        super().__init__(master, width=212, fg_color=t.SIDEBAR, corner_radius=0)
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(PAGES.index("settings") + 1, weight=1)
        self._tr = tr
        self._last: PlanetStatus | None = None
        self._active = ""
        self._mode: tuple[bool, bool, bool] | None = None
        self._refresh_planets = refresh_planets
        self._popup: t.AppDialog | None = None
        self._popup_card: PlanetCard | None = None
        self.menu = t.action(
            self,
            "EarthLive",
            toggle,
            "menu",
            fg_color="transparent",
            border_width=0,
            anchor="w",
            font=t.font(16, True),
        )
        self.menu.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 7))
        self.items = {}
        for i, key in enumerate(PAGES):

            def navigate(page: str = key) -> None:
                open_page(page)

            btn = t.action(
                self,
                tr.get("nav." + key),
                navigate,
                key,
                height=37,
                border_width=0,
                fg_color="transparent",
                anchor="w",
                font=t.font(14),
                border_spacing=10,
            )
            btn.grid(
                row=i + 1 + (i >= PAGES.index("settings")), column=0, sticky="ew", padx=12, pady=2
            )
            self.items[key] = btn
        self.marker = ctk.CTkFrame(
            self, width=3, height=18, corner_radius=2, fg_color=t.COLOR_ACCENT
        )
        self.card = PlanetCard(self, tr, self._refresh)
        self.card.grid(row=10, column=0, padx=12, pady=(8, 14), sticky="ew")
        self.small = t.action(
            self,
            "—",
            self._show_count,
            height=34,
            border_spacing=2,
            font=t.font(12, True),
            text_color=t.COLOR_ACCENT,
        )
        self.refresh = PlanetRefresh(self, tr, self._refresh)
        self.select("home")

    def _refresh(self) -> None:
        self.set_planets(self._refresh_planets())

    def _show_count(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.lift()
            return
        popup = self._popup = t.AppDialog(self)
        popup.withdraw()
        popup.title("NASA Exoplanet Archive")
        popup.transient(self.winfo_toplevel())
        popup.resizable(False, False)
        popup.configure(fg_color=t.SIDEBAR)
        self._popup_card = PlanetCard(popup, self._tr, self._refresh, width=280)
        self._popup_card.pack(padx=12, pady=12)
        self._popup_card.set_planets(self._last or PlanetStatus(None))
        popup.bind("<Escape>", lambda _: popup.destroy())
        popup.update_idletasks()
        root = self.winfo_toplevel()
        x = root.winfo_rootx() + (root.winfo_width() - popup.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - popup.winfo_reqheight()) // 2
        popup.geometry(f"+{x}+{y}")
        popup.deiconify()

    def _small_text(self) -> str:
        number, _ = planet_text(self._last or PlanetStatus(None), self._tr)
        if not self._mode or self._mode[0]:
            return number
        name = self._last.entry.name if self._last and self._last.entry else ""
        return number + "  ·  " + name + " ↗" if name and len(name) < 19 else number

    def set_planets(self, status: PlanetStatus) -> None:
        if status == self._last:
            return
        self._last = status
        self.card.set_planets(status)
        self.refresh.set_status(status)
        self.small.configure(text=self._small_text())
        if self._popup_card and self._popup_card.winfo_exists():
            self._popup_card.set_planets(status)

    def select(self, key: str) -> None:
        if self._active:
            self.items[self._active].configure(fg_color="transparent", font=t.font(14))
        self._active = key
        current = self.items[key]
        current.configure(fg_color=t.COLOR_SURFACE_ALT, font=t.font(14, True))
        self.marker.place(in_=current, relx=0, rely=0.5, anchor="w")
        self.marker.lift()

    def resize(self, compact: bool, short: bool, tiny: bool) -> None:
        if self._mode == (compact, short, tiny):
            return
        self._mode = compact, short, tiny
        self.configure(width=70 if compact else 212)
        self.menu.configure(
            text="" if compact else "EarthLive",
            anchor="center" if compact else "w",
            height=30 if short else 39,
            border_spacing=3 if compact or short else 10,
        )
        for key, btn in self.items.items():
            btn.configure(
                text="" if compact else self._tr.get("nav." + key),
                anchor="center" if compact else "w",
                height=30 if short else 37,
                border_spacing=3 if compact or short else 10,
            )
            btn.grid_configure(pady=1 if short else 2)
        if compact or tiny:
            self.card.grid_remove()
            self.small.configure(text=self._small_text())
            self.small.grid(row=10, column=0, padx=6, pady=(2, 2), sticky="ew")
            self.refresh.grid(row=11, column=0, pady=(1, 6))
        else:
            self.small.grid_remove()
            self.refresh.grid_remove()
            self.card.grid()
