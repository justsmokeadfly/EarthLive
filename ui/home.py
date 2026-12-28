"""Orbit home view with local preview, per-display target and live controls."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import customtkinter as ctk

from application.app_controller import AppController, StatusSnapshot
from application.history_files import is_favorite, is_managed_frame
from application.progress import ProgressSnapshot, ProgressStage
from domain.entities import Display
from domain.enums import Language, UpdateOutcome
from ui import theme as t
from ui.i18n import Translator
from ui.preview import Preview, show_fullscreen


def countdown(when: datetime | None, now: datetime) -> str:
    if when is None:
        return "—"
    seconds = max(0, int(when.timestamp() - now.timestamp()))
    hours, seconds = divmod(seconds, 3600)
    return f"{hours:02}:{seconds//60:02}:{seconds%60:02}"


def format_size(value: int, language: Language) -> str:
    units = ("Б", "КиБ", "МиБ", "ГиБ") if language == Language.RU else ("B", "KiB", "MiB", "GiB")
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            result = f"{size:.2f} {unit}" if size else f"0 {unit}"
            return result.replace(".", ",") if language == Language.RU else result
        size /= 1024
    return "—"


def clock_text(value: datetime | None, language: Language) -> str:
    if not value:
        return "—"
    utc = value.astimezone(UTC)
    day = "%d.%m" if language == Language.RU else "%m-%d"
    prefix = "" if utc.date() == datetime.now(UTC).date() else day + " "
    return utc.strftime(prefix + "%H:%M UTC")


def _text(label: Any, value: str) -> None:
    if label.cget("text") != value:
        label.configure(text=value)


class Home(ctk.CTkFrame):
    def __init__(
        self,
        master: Any,
        controller: AppController,
        tr: Translator,
        pool: ThreadPoolExecutor,
        save: Callable[[], None],
        pause: Callable[[], None],
        favorite: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.controller = controller
        self.tr = tr
        self.pool = pool
        self.screens: list[Display] = []
        self.selected_display = ""
        self._choices: list[str] = []
        self.pinned: Path | None = None
        self._ready = False
        self._last_progress: ProgressSnapshot | None = None
        self._snapshot: StatusSnapshot | None = None
        self._compact: bool | None = None
        self._feedback: str | None = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        ctk.CTkLabel(
            header, text=tr.get("nav.home"), font=t.font(26, True), text_color=t.COLOR_TEXT_PRIMARY
        ).pack(side="left")
        self.monitor = ctk.CTkOptionMenu(
            header,
            values=["—"],
            command=self.choose_screen,
            width=202,
            height=34,
            font=t.font(13),
            text_color=t.COLOR_TEXT_PRIMARY,
            fg_color=t.COLOR_SURFACE,
            button_color=t.COLOR_SURFACE,
            button_hover_color=t.COLOR_SURFACE_ALT,
            dynamic_resizing=False,
        )
        self.monitor.pack(side="right")
        self.pause_button = t.action(header, "", pause, "pause", height=34, width=35)
        self.pause_button.pack(side="right", padx=(0, 9))
        self.view = Preview(self, pool, tr, self._loaded)
        self.view.grid(row=1, column=0, sticky="nsew")
        self.view.surface.bind("<Double-Button-1>", lambda e: self.expand())
        options: dict[str, Any] = dict(
            height=34,
            width=34,
            fg_color="#152130",
            bg_color="#000000",
            hover_color="#35465b",
            border_color="#3c4c62",
            text_color="white",
        )
        self.expand_btn = t.action(
            self.view, "", self.expand, image=t.icon("expand", ("white", "white")), **options
        )
        self.expand_btn.place(relx=1, x=-14, y=14, anchor="ne")
        self.heart = t.action(self.view, "", favorite, **options)
        self.heart.place(relx=1, x=-56, y=14, anchor="ne")
        self.line = ctk.CTkFrame(self, fg_color="transparent", height=22)
        self.line.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.outcome = ctk.CTkLabel(self.line, text="", height=20, font=t.font(12), anchor="w")
        self.outcome.pack(side="left")
        self.attempt = ctk.CTkLabel(
            self.line, text="", height=20, font=t.font(12), text_color=t.COLOR_TEXT_SECONDARY
        )
        self.attempt.pack(side="right")
        self.metrics = ctk.CTkFrame(self, fg_color="transparent")
        self.metrics.grid(row=3, column=0, sticky="ew", pady=(9, 17))
        self.fields = {}
        self.symbols = []
        for i, (name, symbol) in enumerate(
            zip(
                ("resolution", "last", "next", "cache"),
                ("resolution", "clock", "update", "cache"),
                strict=True,
            )
        ):
            self.metrics.grid_columnconfigure(i, weight=1, uniform="metrics")
            group = ctk.CTkFrame(self.metrics, fg_color="transparent")
            group.grid(row=0, column=i, sticky="ew")
            if i:
                ctk.CTkFrame(group, width=1, height=35, fg_color=t.LINE).pack(
                    side="left", padx=(0, 10)
                )
            label = ctk.CTkLabel(group, text="", width=18, image=t.icon(symbol, t.COLOR_ACCENT))
            label.pack(side="left", padx=(3, 10))
            self.symbols.append(label)
            value = ctk.CTkFrame(group, fg_color="transparent")
            value.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(
                value,
                text=tr.get("home." + name),
                text_color=t.COLOR_TEXT_SECONDARY,
                height=16,
                font=t.font(12),
                anchor="w",
            ).pack(fill="x")
            self.fields[name] = ctk.CTkLabel(
                value,
                text="—",
                text_color=t.COLOR_TEXT_PRIMARY,
                font=t.font(13, True),
                height=21,
                anchor="w",
            )
            self.fields[name].pack(fill="x")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=4, column=0, sticky="ew")
        self.update_button = t.action(
            row, tr.get("button.update_now"), self.update_now, "update", True
        )
        self.update_button.pack(side="left")
        self.save_button = t.action(row, tr.get("button.save"), save, "save")
        self.save_button.pack(side="left", padx=9)
        self.apply_button = t.action(row, tr.get("home.apply"), self.apply_current, "apply")
        self.apply_button.pack(side="right")
        self._loaded(None)

    @property
    def path(self) -> Path | None:
        return self.view.path if self._ready else None

    def resize(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        for symbol in self.symbols:
            if compact:
                symbol.pack_forget()
            else:
                symbol.pack(side="left", padx=(3, 10), before=symbol.master.winfo_children()[-1])
        self.save_button.configure(text="" if compact else self.tr.get("button.save"))
        self.apply_button.configure(
            text=self.tr.get("wallpapers.apply" if compact else "home.apply")
        )
        self.metrics.grid_configure(pady=(5, 9) if compact else (9, 17))

    def _loaded(self, size: tuple[int, int] | None) -> None:
        self._ready = size is not None
        for btn, off in ((self.heart, -56), (self.expand_btn, -14)):
            if size:
                btn.place(relx=1, x=off, y=14, anchor="ne")
            else:
                btn.place_forget()
        for btn in (self.heart, self.expand_btn, self.save_button, self.apply_button):
            btn.configure(state="normal" if size else "disabled")
        _text(self.fields["resolution"], f"{size[0]} × {size[1]}" if size else "—")
        self.update_heart()

    def update_heart(self) -> None:
        liked = self.path and is_favorite(self.path)
        color = "#ff91b5" if liked else "#ffffff"
        self.heart.configure(image=t.icon("liked" if liked else "favorites", (color, color)))

    def choose_screen(self, choice: str) -> None:
        self.selected_display = (
            self.screens[self._choices.index(choice)].device_id if self.screens else ""
        )
        self.pinned = None
        self.refresh_display()

    def refresh_display(self) -> None:
        screens = self.controller.get_displays()
        choices = [
            self.tr.get("home.screen", number=str(i + 1)) + f"  ·  {d.width} × {d.height}"
            for i, d in enumerate(screens)
        ] or [self.tr.get("home.all")]
        index = next((i for i, d in enumerate(screens) if d.device_id == self.selected_display), 0)
        self.screens = screens
        self._choices = choices
        self.monitor.configure(values=choices, state="normal" if screens else "disabled")
        self.monitor.set(choices[index])
        active = None
        if screens:
            display = screens[index]
            self.selected_display = display.device_id
            path = display.wallpaper
            if path and is_managed_frame(path, self.controller.wallpapers_dir) and path.is_file():
                active = path
        if self.pinned and not self.pinned.is_file():
            self.pinned = None
        candidate = self.pinned or active
        if candidate is None:
            history = self.controller.get_history() or self.controller.get_library()
            candidate = history[0] if history else None
        key = (
            "home.current"
            if active and active == candidate
            else "home.pinned"
            if self.pinned
            else "home.latest"
        )
        if self.view.path != candidate:
            self._loaded(None)
        self.view.set_frame(candidate, self.tr.get(key))
        self.update_heart()

    def update_now(self) -> None:
        if self.update_button.cget("state") != "disabled":
            self.pinned = None
            self.update_button.configure(state="disabled", text=self.tr.get("button.updating"))
            self._last_progress = None
            self.controller.trigger_update_now()

    def expand(self) -> None:
        if self.path:
            show_fullscreen(self, self.pool, self.tr, self.path)

    def apply_current(self) -> None:
        path = self.path
        if not path:
            return
        if self.screens:
            ids = tuple(d.device_id for d in self.screens)
            ok = self.controller.apply_wallpapers_per_monitor(
                {ids.index(self.selected_display): path}, ids
            )
        else:
            ok = self.controller.reapply_from_history(path)
        if ok:
            self.pinned = None
        self.refresh_display()
        self.feedback(self.tr.get("home.applied" if ok else "monitors.failed"), ok)

    def feedback(self, text: str, ok: bool) -> None:
        if self._feedback:
            self.after_cancel(self._feedback)
        self.outcome.configure(text=text, text_color=t.COLOR_SUCCESS if ok else t.COLOR_ERROR)
        self._feedback = self.after(3500, self._reset)

    def _reset(self) -> None:
        self._feedback = None
        self._last_progress = None

    def set_snapshot(self, snapshot: StatusSnapshot) -> None:
        if (
            self._snapshot
            and snapshot.last_successful_update_at != self._snapshot.last_successful_update_at
        ):
            self.pinned = None
        self._snapshot = snapshot
        self._last_progress = None
        self.pause_button.configure(
            image=t.icon("play" if self.controller.is_paused() else "pause")
        )
        _text(
            self.attempt,
            self.tr.get("home.attempt")
            + "   "
            + clock_text(snapshot.last_update_at, self.tr.language),
        )
        _text(self.fields["last"], clock_text(snapshot.last_successful_update_at, self.tr.language))
        _text(self.fields["cache"], format_size(snapshot.cache_size_bytes, self.tr.language))
        self.refresh_display()

    def tick(self, progress: ProgressSnapshot) -> None:
        if not self._snapshot:
            return
        value = (
            self.tr.get("home.pause")
            if self.controller.is_paused()
            else countdown(self._snapshot.next_update_at, datetime.now(UTC))
        )
        _text(self.fields["next"], value)
        if progress == self._last_progress:
            return
        self._last_progress = progress
        busy = progress.stage != ProgressStage.IDLE
        self.update_button.configure(
            state="disabled" if busy else "normal",
            text=self.tr.get("button.updating" if busy else "button.update_now"),
        )
        if self._feedback:
            return
        outcome = self._snapshot.last_outcome
        color = t.COLOR_TEXT_SECONDARY
        if busy:
            status = self.tr.get(
                "progress." + progress.stage.value,
                current=str(progress.current),
                total=str(progress.total),
            )
            color = t.COLOR_ACCENT
        elif outcome:
            status = self.tr.outcome_label(outcome.value)
            if outcome in (
                UpdateOutcome.SUCCESS,
                UpdateOutcome.ALREADY_UP_TO_DATE,
                UpdateOutcome.DUPLICATE_CONTENT,
            ):
                color = t.COLOR_SUCCESS
            elif outcome != UpdateOutcome.PAUSED:
                color = t.COLOR_WARNING
        else:
            status = self.tr.get("status_waiting")
        self.outcome.configure(text="NICT   ·   " + status, text_color=color)

    def destroy(self) -> None:
        if self._feedback:
            self.after_cancel(self._feedback)
        super().destroy()
