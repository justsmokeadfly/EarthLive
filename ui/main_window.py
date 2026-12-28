"""Orbit, the native Windows home window."""

from __future__ import annotations

import os
import shutil
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk
import win32api

from application.app_controller import AppController
from application.progress import ProgressStage
from application.releases import DISPLAY_VERSION
from logger import get_logger
from ui import theme as t
from ui.about_dialog import AboutDialog
from ui.clipboard_fix import enable_clipboard_shortcuts
from ui.home import Home
from ui.i18n import Translator
from ui.monitors_dialog import MonitorsDialog
from ui.planet_card import planet_text as _planet_text
from ui.settings import Settings
from ui.sidebar import PAGES, Sidebar

__all__ = ["MainWindow", "_planet_text"]
_logger = get_logger(__name__)


class MainWindow(ctk.CTk):
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self._controller = controller
        self._tr = Translator(controller.get_config().language)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="EarthLivePreview")
        self._timer: str | None = None
        self._revision = -1
        self._collapsed = False
        self._page: Any = None
        self._layout: tuple[bool, bool, bool, bool] | None = None
        ctk.set_appearance_mode(controller.get_config().theme.value)
        self.title(f"EarthLive {DISPLAY_VERSION}")
        scale = self._get_window_scaling()
        # Windows cascades new windows and can put the zoom controls off-screen
        # on portrait displays. CTk scales the size, but expects physical offsets.
        left, top, right, bottom = win32api.GetMonitorInfo(win32api.MonitorFromPoint((0, 0)))[
            "Work"
        ]
        width = max(570, min(1100, int((right - left) / scale) - 48))
        height = max(420, min(656, int((bottom - top) / scale) - 56))
        x = max(left, (left + right - round(width * scale)) // 2)
        y = max(top, (top + bottom - round((height + 32) * scale)) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(570, 420)
        self.configure(fg_color=t.COLOR_BACKGROUND)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self._build()
        self.bind("<Map>", self._visibility_changed, add="+")
        self.bind("<Unmap>", self._visibility_changed, add="+")
        self.bind("<Configure>", self._resize, add="+")
        self.bind("<FocusIn>", self._refocus, add="+")
        self.bind("<F11>", self._expand)
        self.bind("<F5>", lambda e: self.home.update_now())
        self.bind("<Escape>", self._escape)
        self.bind("<Control-KeyPress>", self._shortcut, add="+")
        enable_clipboard_shortcuts(self)
        self.iconbitmap(t.APP_ICON)

    @property
    def translator(self) -> Translator:
        return self._tr

    @property
    def controller(self) -> AppController:
        return self._controller

    def _build(self) -> None:
        self._settings: Settings | None = None
        self.sidebar = Sidebar(
            self, self._tr, self.navigate, self._collapse, self._controller.refresh_planets
        )
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, padx=24, pady=22, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)
        self.home = Home(
            self.content,
            self._controller,
            self._tr,
            self.pool,
            self.save,
            self.pause,
            self.favorite,
        )
        self.home.grid(row=0, column=0, sticky="nsew")
        self._layout = None
        self._resize()

    def _expand(self, event: tk.Event) -> None:
        self.home.expand()

    def _escape(self, event: tk.Event) -> None:
        self.navigate("home")

    def _shortcut(self, event: tk.Event) -> None:
        if 49 <= event.keycode < 49 + len(PAGES):
            self.navigate(PAGES[event.keycode - 49])
        elif event.keycode == 83:
            if hasattr(self._page, "save_current"):
                self._page.save_current()
            else:
                self.save()
        elif event.keycode == 68:
            self.favorite()
        elif event.keycode == 80:
            self.pause()

    def _collapse(self) -> None:
        self._collapsed = not self._collapsed
        self._resize()

    def _resize(self, event: tk.Event | None = None) -> None:
        if event and event.widget is not self:
            return
        scale = self._get_window_scaling()
        width, height = round(self.winfo_width() / scale), round(self.winfo_height() / scale)
        # Windows font metrics can make the eight padded rows taller than
        # their requested heights. Reserve space for the full NASA card.
        layout = (self._collapsed or width < 850, height < 650, width < 720, height < 525)
        if self._layout != layout:
            self._layout = layout
            self.sidebar.resize(layout[0], layout[1], layout[3])
            self.content.grid_configure(padx=13 if layout[0] else 24, pady=12 if layout[1] else 22)
            self.home.resize(layout[2])

    def _visibility_changed(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        if event.type == tk.EventType.Map:
            self._revision = -1
            self._schedule_refresh()

    def _refocus(self, event: tk.Event) -> None:
        if event.widget is self and self._timer:
            self.home.refresh_display()

    def _schedule_refresh(self) -> None:
        self._refresh_status()
        busy = self._controller.get_progress().stage != ProgressStage.IDLE
        self._timer = self.after(250 if busy else 1000, self._schedule_refresh)

    def _refresh_status(self) -> None:
        try:
            revision = self._controller.revision
            if revision != self._revision:
                self.home.set_snapshot(self._controller.get_status_snapshot())
                self._revision = revision
            self.home.tick(self._controller.get_progress())
            self.sidebar.set_planets(self._controller.get_planet_status())
        except Exception:
            _logger.exception("Could not refresh the main window.")

    def navigate(self, key: str) -> None:
        if key == "settings" and isinstance(self._page, Settings):
            return
        if key == "about":
            AboutDialog(self, self._tr, self._controller, dirty=bool(self._settings and self._settings.dirty))
            return
        if key == "monitors":
            MonitorsDialog(self, self._controller, self._tr)
            return
        if isinstance(self._page, Settings) and self._page.dirty:
            # Keep the draft if the user checks another page before saving.
            self._page.grid_remove()
            self._page = None
        elif self._page:
            if self._page is self._settings:
                self._settings = None
            self._page.destroy()
            self._page = None
        self.sidebar.select(key)
        if key == "home":
            self.home.grid()
            self.home.refresh_display()
        elif key == "settings":
            self.home.grid_remove()
            if self._settings is None:
                self._settings = Settings(
                    self.content, self._controller, self._tr, self._settings_changed
                )
            self._page = self._settings
            self._page.grid(row=0, column=0, sticky="nsew")
        else:
            from ui.wallpapers_dialog import Library

            self.home.grid_remove()
            self._page = Library(self.content, self, key)
            self._page.grid(row=0, column=0, sticky="nsew")

    def _settings_changed(self, section: str) -> None:
        config = self._controller.get_config()
        language_changed = self._tr.language != config.language
        self._tr.set_language(config.language)
        # CTk restores focus asynchronously after changing the Windows title bar.
        # Only the root survives a language rebuild.
        self.focus_set()
        ctk.set_appearance_mode(config.theme.value)
        if language_changed:
            current = self.home.pinned
            display = self.home.selected_display
            self.content.destroy()
            self.sidebar.destroy()
            self._page = None
            self._build()
            self.home.pinned = current
            self.home.selected_display = display
            self.navigate("settings")
            self.event_generate("<<LanguageChanged>>")
        self._revision = -1
        self._refresh_status()
        self._page.saved(section)

    def view_frame(self, path: Path) -> None:
        self.home.pinned = path
        self.navigate("home")

    def favorite(self) -> None:
        if self.home.path:
            try:
                self._controller.toggle_favorite(self.home.path)
                self.home.update_heart()
            except (OSError, ValueError):
                self.home.feedback(self._tr.get("home.failure"), False)

    def save(self) -> None:
        path = self.home.path
        if not path:
            return
        target = filedialog.asksaveasfilename(
            parent=self,
            initialfile=path.name,
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
        )
        if target:
            try:
                if Path(target).resolve().parent == self._controller.wallpapers_dir.resolve():
                    raise ValueError("Keep the managed library intact")
                shutil.copyfile(path, target)
                self.home.feedback(self._tr.get("home.saved"), True)
            except (OSError, ValueError):
                self.home.feedback(self._tr.get("home.failure"), False)

    def open_folder(self) -> None:
        try:
            os.startfile(str(self._controller.wallpapers_dir))  # noqa: S606
        except OSError:
            messagebox.showerror(self.title(), self._tr.get("home.broken"), parent=self)

    def pause(self) -> None:
        try:
            self._controller.set_paused(not self._controller.is_paused())
            self._refresh_status()
        except Exception:
            messagebox.showerror(self.title(), self._tr.get("settings.save_failed"), parent=self)

    def destroy(self) -> None:
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().destroy()
