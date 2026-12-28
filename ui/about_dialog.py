"""Orbit About window with a non-blocking check of public GitHub releases."""

from __future__ import annotations

import sys
import webbrowser
from contextlib import suppress
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from tkinter import messagebox
from typing import Any

import customtkinter as ctk
import httpx
import win32api

from application.app_controller import AppController
from application.releases import DISPLAY_VERSION, ReleaseStatus
from domain.enums import Language
from infrastructure.github_releases import RELEASES_URL, SOURCE_URL
from infrastructure.update_package import InvalidPackage
from infrastructure.windows_update import is_installed, prepare_update
from logger import get_logger
from ui import theme as t
from ui.i18n import Translator

_logger = get_logger(__name__)
APP_VERSION = "1.0.0"
APP_AUTHOR = "@justsmokeadfly"
AUTHOR_URL = "https://github.com/justsmokeadfly"


class AboutDialog(t.AppDialog):
    def __init__(
        self,
        master: ctk.CTk,
        translator: Translator,
        controller: AppController,
        *,
        dirty: bool = False,
    ) -> None:
        super().__init__(master)
        self._tr = translator
        self.get = translator.get
        self.controller = controller
        self._timer: str | None = None
        self._target: str | None = None
        self._dirty = dirty
        self._busy = False
        self._stop = Event()
        self._confirming = False
        self._events: SimpleQueue[tuple[str, int | Path]] = SimpleQueue()
        self.title(self.get("about.title"))
        self.configure(fg_color=t.COLOR_BACKGROUND)
        self.transient(master)
        self.withdraw()
        self.resizable(False, False)
        scale = self._get_window_scaling()
        point = (
            master.winfo_rootx() + master.winfo_width() // 2,
            master.winfo_rooty() + master.winfo_height() // 2,
        )
        left, top, right, bottom = win32api.GetMonitorInfo(win32api.MonitorFromPoint(point, 2))[
            "Work"
        ]
        self._limit = int((bottom - top) / scale) - 60
        self._center = point
        self._work = (left, top, right, bottom)
        self._scroll = self._limit < 630
        self._fitted_height = 0
        self.body = (
            ctk.CTkScrollableFrame(self, fg_color="transparent")
            if self._scroll
            else ctk.CTkFrame(self, fg_color="transparent")
        )
        self.body.pack(fill="both", expand=True, padx=16, pady=(14, 0))
        self._build()
        self.close_button = t.action(self, self.get("about.close"), self._close, height=35)
        self.close_button.pack(fill="x", padx=18, pady=(8, 14))
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _: self._close())
        self._show_result(controller.releases.check())
        self._fit()
        self.deiconify()
        self.grab_set()

    def _fit(self) -> None:
        self.update_idletasks()
        scale = self._get_window_scaling()
        height = min(self._limit, round(self.body.winfo_reqheight() / scale) + 74)
        if height == self._fitted_height:
            return
        self._fitted_height = height
        width = 517 if self._scroll else 495
        cx, cy = self._center
        left, top, right, bottom = self._work
        x = max(left, min(round(cx - width * scale / 2), right - round(width * scale) - 8))
        y = max(top, min(round(cy - height * scale / 2), bottom - round((height + 40) * scale)))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build(self) -> None:
        header = ctk.CTkFrame(self.body, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            header,
            text="EarthLive",
            image=t.app_logo(36),
            compound="left",
            padx=8,
            font=t.font(23, True),
            text_color=t.COLOR_TEXT_PRIMARY,
        ).pack(side="left")
        ctk.CTkLabel(
            header,
            text=DISPLAY_VERSION,
            font=t.font(12, True),
            corner_radius=7,
            padx=7,
            text_color=t.COLOR_ACCENT,
            fg_color=t.COLOR_SURFACE_ALT,
        ).pack(side="right")
        ctk.CTkLabel(
            self.body,
            text=self.get("about.description"),
            font=t.font(13),
            text_color=t.COLOR_TEXT_SECONDARY,
            wraplength=430,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(0, 13))
        panel = ctk.CTkFrame(self.body, fg_color=t.COLOR_SURFACE, corner_radius=13)
        panel.pack(fill="x", pady=(0, 12))
        self.status = ctk.CTkLabel(
            panel,
            text="",
            font=t.font(17, True),
            height=25,
            anchor="w",
            compound="left",
            padx=6,
            text_color=t.COLOR_TEXT_PRIMARY,
        )
        self.status.pack(fill="x", padx=12, pady=(13, 0))
        self.detail = ctk.CTkLabel(
            panel,
            text="",
            font=t.font(13),
            anchor="w",
            height=22,
            wraplength=420,
            justify="left",
            text_color=t.COLOR_TEXT_SECONDARY,
        )
        self.detail.pack(fill="x", padx=16, pady=(3, 0))
        self.notes = ctk.CTkTextbox(
            panel,
            height=88,
            wrap="word",
            font=t.font(12),
            fg_color=t.COLOR_BACKGROUND,
            text_color=t.COLOR_TEXT_PRIMARY,
            activate_scrollbars=True,
        )
        actions = ctk.CTkFrame(panel, fg_color="transparent", height=40)
        actions.pack(fill="x", padx=14, pady=(11, 8))
        self.actions = actions
        self.check_button = t.action(
            actions,
            self.get("release.check"),
            self._check,
            "update",
            True,
            text_color_disabled=t.ACCENT_TEXT,
        )
        self.check_button.pack(side="left", fill="x", expand=True)
        self.update_button = t.action(
            actions, self.get("release.update"), self._confirm, primary=True, width=148
        )
        self.progress = ctk.CTkProgressBar(panel, height=5, progress_color=t.COLOR_ACCENT)
        self.cancel = t.action(actions, self.get("install.cancel"), self._cancel, width=120)
        self.accept = t.action(actions, self.get("install.accept"), self._install, primary=True)
        self.explain = ctk.CTkLabel(
            panel,
            text=self.get("release.details"),
            height=18,
            font=t.font(12),
            text_color=t.COLOR_TEXT_SECONDARY,
        )
        row = ctk.CTkFrame(panel, fg_color="transparent", height=28)
        row.pack(fill="x", padx=15, pady=(0, 12))
        self.options = row
        self.startup = ctk.CTkSwitch(
            row,
            text=self.get("release.startup"),
            command=self._save_startup,
            font=t.font(12),
            switch_width=34,
            switch_height=18,
            text_color=t.COLOR_TEXT_PRIMARY,
            button_color=t.COLOR_TEXT_PRIMARY,
            progress_color=("#55b8ef", "#2874ac"),
        )
        if self.controller.get_config().check_releases_on_startup:
            self.startup.select()
        self.startup.pack(side="left")
        self._link(row, "GitHub Releases ↗", RELEASES_URL)
        info = ctk.CTkFrame(self.body, fg_color=t.COLOR_SURFACE, corner_radius=12)
        info.pack(fill="x")
        for key, value, url in (
            ("author", APP_AUTHOR + " ↗", AUTHOR_URL),
            ("license", "MIT", None),
            ("source", self.get("about.open_github"), SOURCE_URL),
        ):
            line = ctk.CTkFrame(info, fg_color="transparent")
            line.pack(fill="x", padx=15, pady=5)
            ctk.CTkLabel(
                line,
                text=self.get("about." + key),
                font=t.font(13),
                text_color=t.COLOR_TEXT_SECONDARY,
            ).pack(side="left")
            if url:
                self._link(line, value, url)
            else:
                ctk.CTkLabel(
                    line, text=value, font=t.font(13, True), text_color=t.COLOR_TEXT_PRIMARY
                ).pack(side="right")
        ctk.CTkLabel(
            self.body,
            text="Himawari-8/9   ·   NASA Exoplanet Archive",
            font=t.font(12),
            text_color=t.COLOR_TEXT_SECONDARY,
        ).pack(pady=(5, 0))

    def _link(self, parent: Any, title: str, url: str) -> None:
        link = ctk.CTkLabel(
            parent, text=title, font=t.font(12, True), cursor="hand2", text_color=t.COLOR_ACCENT
        )
        link.pack(side="right")
        link.bind("<Button-1>", lambda _: self._open_url(url))

    def _save_startup(self) -> None:
        try:
            self.controller.set_release_checks(bool(self.startup.get()))
        except Exception:
            _logger.exception("Could not save release check preference.")
            if self.controller.get_config().check_releases_on_startup:
                self.startup.select()
            else:
                self.startup.deselect()
            messagebox.showerror(self.title(), self.get("settings.save_failed"), parent=self)

    def _check(self) -> None:
        if self._timer is None:
            self._show_result(self.controller.releases.check(force=True))

    def _poll(self) -> None:
        self._timer = None
        state = self.controller.releases.snapshot()
        if state.checking:
            self._timer = self.after(150, self._poll)
            return
        self._show_result(state)
        self._fit()

    def _show_result(self, state: ReleaseStatus) -> None:
        release = state.release
        if state.checking:
            self.status.configure(
                text=self.get("release.checking"), image=t.icon("update", t.COLOR_ACCENT, 19)
            )
            self.check_button.configure(state="disabled", text=self.get("release.check"))
            self.update_button.configure(state="disabled")
            self._timer = self.after(150, self._poll)
            return
        self._target = None
        secondary = bool(release and release.available and not state.failed)
        colors = t.COLOR_TEXT_PRIMARY if secondary else t.ACCENT_TEXT
        self.check_button.configure(
            state="normal",
            text=self.get("release.retry" if state.failed else "release.check"),
            text_color=colors,
            text_color_disabled=colors,
            image=t.icon("update", colors),
            fg_color=t.COLOR_BACKGROUND if secondary else t.COLOR_ACCENT,
            hover_color=t.COLOR_SURFACE_ALT if secondary else t.COLOR_ACCENT_HOVER,
        )
        self.notes.pack_forget()
        self.update_button.pack_forget()
        self.explain.pack_forget()
        if release:
            pattern = "%d.%m.%Y" if self._tr.language == Language.RU else "%Y-%m-%d"
            line = self.get(
                "release.cached" if state.failed else "release.info",
                tag=release.tag,
                date=release.published.strftime(pattern),
            )
        else:
            line = self.get("release.offline" if state.failed else "release.unpublished_detail")
        self.detail.configure(text=line)
        if state.failed:
            self.status.configure(
                text=self.get("release.error"), image=t.icon("about", t.COLOR_WARNING, 19)
            )
        elif release is None:
            self.status.configure(
                text=self.get("release.unpublished"), image=t.icon("about", t.COLOR_ACCENT, 19)
            )
        elif release.available:
            self.status.configure(
                text=self.get("release.available", tag=release.tag),
                image=t.icon("update", t.COLOR_ACCENT, 19),
            )
            self._target = release.tag
            if release.notes:
                self.notes.configure(state="normal")
                self.notes.delete("1.0", "end")
                self.notes.insert("1.0", release.notes)
                self.notes.configure(state="disabled")
                self.notes.pack(before=self.actions, fill="x", padx=14, pady=(8, 0))
            self.update_button.configure(state="normal")
            self.update_button.pack(side="right", padx=(8, 0))
            self.explain.pack(before=self.options, pady=(0, 6))
        else:
            self.status.configure(
                text=self.get("release.latest"), image=t.icon("check", t.COLOR_SUCCESS, 19)
            )

    def _close(self) -> None:
        if not self._busy:
            self.destroy()

    def _confirm(self) -> None:
        if self._busy or not self._target or self._confirming:
            return
        if self._dirty:
            self.detail.configure(text=self.get("install.dirty"))
            return
        self._confirming = True
        self.notes.pack_forget()
        self.explain.pack_forget()
        self.check_button.pack_forget()
        self.update_button.pack_forget()
        self.status.configure(text=self.get("install.ask", tag=self._target))
        prompt = self.get("install.confirm")
        if is_installed(Path(sys.executable).parent):
            prompt += " " + self.get("install.rights")
        self.detail.configure(text=prompt)
        self.cancel.pack(side="left")
        self.accept.pack(side="right", fill="x", expand=True, padx=(8, 0))
        self._fit()

    def _cancel(self) -> None:
        if self._busy:
            self._stop.set()
            self.cancel.configure(state="disabled")
            self.status.configure(text=self.get("install.stopping"))
            return
        self._confirming = False
        self.cancel.configure(state="normal")
        self.cancel.pack_forget()
        self.accept.pack_forget()
        self.progress.pack_forget()
        self.startup.configure(state="normal")
        self.close_button.configure(state="normal")
        self.check_button.pack(side="left", fill="x", expand=True)
        self._show_result(self.controller.releases.snapshot())
        self._fit()

    def _install(self) -> None:
        if not self._confirming or not self._target or self._busy:
            return
        if not getattr(sys, "frozen", False):
            self._failed("source")
            return
        tag = self._target
        language = self._tr.language.value
        paths = self.controller.config_paths
        self._busy = True
        self._stop.clear()
        self.accept.pack_forget()
        self.close_button.configure(state="disabled")
        self.startup.configure(state="disabled")
        self.status.configure(text=self.get("install.verify"))
        self.detail.configure(text=tag)
        self.progress.set(0)
        self.progress.pack(before=self.actions, fill="x", padx=16, pady=(10, 0))
        self._fit()

        def report(phase: str, percent: int) -> None:
            if self._stop.is_set():
                raise InterruptedError("Cancelled by user")
            self._events.put((phase, percent))

        def run() -> None:
            try:
                stage = prepare_update(tag, paths, language, report)
            except Exception as exc:
                if self._stop.is_set():
                    self._events.put(("cancelled", 0))
                    return
                _logger.warning("Update preparation failed (%s).", type(exc).__name__)
                error = (
                    "invalid"
                    if isinstance(exc, InvalidPackage)
                    else "offline"
                    if isinstance(exc, httpx.HTTPError)
                    else "error"
                )
                self._events.put((error, 0))
            else:
                self._events.put(("ready", stage))

        Thread(target=run, daemon=True, name="EarthLiveUpdate").start()
        self._timer = self.after(90, self._poll_update)

    def _poll_update(self) -> None:
        self._timer = None
        latest = None
        while not self._events.empty():
            latest = self._events.get()
        if latest:
            phase, value = latest
            if self._stop.is_set():
                if phase in ("ready", "cancelled", "invalid", "offline", "error"):
                    if isinstance(value, Path):
                        with suppress(OSError):
                            (value / "abort").touch()
                    self._busy = False
                    self._cancel()
                else:
                    self._timer = self.after(90, self._poll_update)
                return
            if phase == "ready" and isinstance(value, Path):
                try:
                    (value / "proceed").touch(exist_ok=False)
                except OSError:
                    self._failed("error")
                    return
                self.master.destroy()
                return
            if phase in ("invalid", "offline", "error"):
                self._failed(phase)
                return
            if isinstance(value, int):
                self.status.configure(text=self.get("install." + phase, percent=str(value)))
                self.progress.set(value / 100)
                if phase == "prepare":
                    self.cancel.pack_forget()
                    self.detail.configure(text=self.get("install.keep"))
        self._timer = self.after(90, self._poll_update)

    def _failed(self, reason: str) -> None:
        self._busy = False
        self._cancel()
        self.status.configure(
            text=self.get("install.failed"), image=t.icon("about", t.COLOR_WARNING, 19)
        )
        self.notes.pack_forget()
        self.explain.pack_forget()
        self.detail.configure(text=self.get("install." + reason))
        self._fit()

    def _open_url(self, url: str) -> None:
        try:
            if webbrowser.open(url):
                return
        except Exception:
            _logger.exception("Could not open GitHub.")
        messagebox.showerror(self.title(), self.get("release.open_failed"), parent=self)

    def destroy(self) -> None:
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None
        super().destroy()
