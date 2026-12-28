"""Orbit settings page. One draft for all sections, committed only on Save."""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageDraw

from application.app_controller import AppController, AutostartError
from domain.enums import GridSize, Language, Theme, WallpaperMode
from logger import get_logger
from ui import theme as t
from ui.i18n import Translator

_logger = get_logger(__name__)
_SECTIONS = ("general", "wallpaper", "downloads")
_LANGUAGES = {"Русский": Language.RU, "English": Language.EN}
_SELECTED = ("#d9efff", "#294860")
_HOVER = ("#c2e4fa", "#345972")
_NUMBERS = {
    "check_interval_hours": ("hours", "interval_error"),
    "history_size": ("", "integer_error"),
    "retry_count": ("", "retry_error"),
    "retry_delay_seconds": ("seconds", "delay_error"),
    "max_cache_size_mb": ("mb", "integer_error"),
    "max_cache_age_hours": ("hours", "interval_error"),
}


def parse_number(key: str, raw: str) -> float | int:
    """Parse an editable setting, returning a localized error key on failure."""
    _, error = _NUMBERS[key]
    raw = raw.strip().replace(",", ".")
    try:
        if not raw or any(c not in "0123456789." for c in raw):
            raise ValueError
        if key in ("history_size", "max_cache_size_mb", "retry_count"):
            number = int(raw)
            if number > 2**64 - 1:  # JSON writer's integer limit
                raise OverflowError
            if not (0 <= number <= 8 if key == "retry_count" else number >= 1):
                raise ValueError
            return number
        value = float(raw)
        if not math.isfinite(value) or not (
            0 <= value <= 60 if key == "retry_delay_seconds" else value >= 0.01
        ):
            raise ValueError
        if key == "check_interval_hours":
            # The scheduler must be able to represent its next run.
            (datetime.now() + timedelta(hours=value)).astimezone()
        return value
    except (OSError, OverflowError) as exc:
        raise ValueError("large_error") from exc
    except ValueError as exc:
        raise ValueError(error) from exc


def _keyboard(
    widget: Any, activate: Callable[[], Any], previous: Callable[[], Any] | None = None
) -> None:
    """Make the CTk composite a single visible Tab stop, independent of its labels."""
    tk.Frame.configure(widget, takefocus=True)

    def highlight(event: tk.Event) -> None:
        color = t.COLOR_ACCENT[int(ctk.get_appearance_mode() == "Dark")]
        visible = event.type == tk.EventType.FocusIn
        tk.Frame.configure(widget, highlightcolor=color, highlightthickness=2 if visible else 0)

    tk.Misc.bind(widget, "<FocusIn>", highlight)
    tk.Misc.bind(widget, "<FocusOut>", highlight)
    for key in ("<Return>", "<space>"):
        tk.Misc.bind(widget, key, lambda _: activate())
    if previous:
        tk.Misc.bind(widget, "<Right>", lambda _: activate())
        tk.Misc.bind(widget, "<Left>", lambda _: previous())


def _swatch(mode: Theme) -> Any:
    """Draw miniature Orbit windows, including a split light/dark system theme."""
    image = Image.new("RGBA", (320, 168))
    draw = ImageDraw.Draw(image)
    for i in range(2):
        dark = mode == Theme.DARK or (mode == Theme.SYSTEM and i == 1)
        bg, nav, text, accent = (
            ("#151f30", "#35455c", "#8097af", "#86d2ff")
            if dark
            else ("#f0f6ff", "#cfdeef", "#90a8c3", "#1266ae")
        )
        x0, x1 = i * 160, i * 160 + 159
        draw.rounded_rectangle((x0, 0, x1, 167), 18, fill=bg, outline="#778fa8", width=3)
        draw.rectangle((x0 + (134 if i == 0 else 0), 0, x0 + (159 if i == 0 else 25), 167), fill=bg)
        for y in (0, 165):
            draw.rectangle(
                (x0 + (134 if i == 0 else 0), y, x0 + (159 if i == 0 else 25), y + 2),
                fill="#778fa8",
            )
        if not i:
            draw.rounded_rectangle((10, 10, 76, 157), 9, fill=nav)
            for y in (32, 60, 88, 116):
                draw.rounded_rectangle((22, y, 64, y + 8), 4, fill=accent if y == 32 else text)
            draw.rounded_rectangle((90, 125, 140, 145), 6, fill=accent)
        else:
            for y in (125, 138):
                draw.rounded_rectangle((177, y, 290, y + 5), 3, fill=text)
    draw.rounded_rectangle((90, 16, 302, 110), 10, fill="#0b1628")
    draw.ellipse((154, 22, 236, 104), fill="#76d8ff")
    draw.ellipse((158, 26, 234, 103), fill="#2575c6")
    draw.ellipse((175, 32, 235, 101), fill="#173359")
    draw.arc((155, 26, 233, 101), 145, 262, fill="#e1faff", width=4)
    for point in [(112, 52), (132, 77), (257, 39), (279, 68)]:
        x, y = point
        draw.ellipse((x, y, x + 4, y + 4), fill="#9dd4ff")
    return ctk.CTkImage(image, size=(100, 52))


class Settings(ctk.CTkFrame):
    def __init__(
        self,
        master: Any,
        controller: AppController,
        tr: Translator,
        on_saved: Callable[[str], None],
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.controller = controller
        self.tr = tr
        self.on_saved = on_saved
        self._sections = {self.label(k): k for k in _SECTIONS}
        self.modes = {tr.get("wallpaper_mode." + m.value): m for m in WallpaperMode}
        config = controller.get_config()
        self.values: dict[str, tk.Variable] = {
            "theme": tk.StringVar(self, config.theme.value),
            "grid_size": tk.StringVar(self, config.grid_size.value),
            "language": tk.StringVar(
                self, next(k for k, v in _LANGUAGES.items() if v == config.language)
            ),
            "wallpaper_mode": tk.StringVar(
                self, tr.get("wallpaper_mode." + config.wallpaper_mode.value)
            ),
            "autostart": tk.BooleanVar(self, controller.is_autostart_enabled()),
            "update_on_startup": tk.BooleanVar(self, config.update_on_startup),
        }
        for key in _NUMBERS:
            value = str(getattr(config, key)).removesuffix(".0")
            if tr.language == Language.RU:
                value = value.replace(".", ",")
            self.values[key] = tk.StringVar(self, value)
        self.initial = self._read()
        self.cards: dict[str, dict[str, Any]] = {}
        self.entries: dict[str, Any] = {}
        self.hints: list[Any] = []
        self._error = ""
        self._compact: tuple[bool, bool] | None = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            header, text=self.label("title"), font=t.font(26, True), text_color=t.COLOR_TEXT_PRIMARY
        ).pack(side="left")
        self.tabs = ctk.CTkSegmentedButton(
            header,
            values=list(self._sections),
            width=288,
            dynamic_resizing=False,
            height=35,
            font=t.font(13, True),
            command=lambda value: self.show(self._sections[value]),
            fg_color=t.COLOR_SURFACE,
            unselected_color=t.COLOR_SURFACE,
            unselected_hover_color=t.LINE,
            selected_color=_SELECTED,
            selected_hover_color=_HOVER,
            text_color=t.COLOR_TEXT_PRIMARY,
        )
        self.tabs.pack(side="right")
        _keyboard(self.tabs, partial(self._step_section, 1), partial(self._step_section, -1))
        self.pages: dict[str, Any] = {}
        for section in _SECTIONS:
            page = ctk.CTkFrame(self, fg_color="transparent")
            page.grid_columnconfigure(0, weight=1)
            page.grid_rowconfigure(1, weight=1)
            page.grid_rowconfigure(3, weight=2 if section != "downloads" else 1)
            self.pages[section] = page
        self._general()
        self._wallpaper()
        self._downloads()
        self._footer()
        self.show("general")
        self._changed()
        self._traces = {
            key: var.trace_add("write", self._changed) for key, var in self.values.items()
        }
        self.bind("<Configure>", self._resize, add="+")

    def _step_section(self, step: int) -> None:
        self.show(_SECTIONS[(_SECTIONS.index(self.section) + step) % len(_SECTIONS)])
        self.tabs.focus_set()

    def _cycle(self, name: str, step: int) -> None:
        options = list(self.modes if name == "wallpaper_mode" else _LANGUAGES)
        var = self.values[name]
        var.set(options[(options.index(var.get()) + step) % len(options)])

    def label(self, name: str) -> str:
        return self.tr.get("settings." + name)

    def show(self, section: str) -> None:
        for page in self.pages.values():
            page.grid_remove()
        self.section = section
        self.tabs.set(self.label(section))
        self.pages[section].grid(row=1, column=0, sticky="nsew")
        self.winfo_toplevel().focus_set()

    def _group(
        self, section: str, heading: str, second: bool = False, choices: bool = False
    ) -> Any:
        parent = self.pages[section]
        row = 2 if second else 0
        ctk.CTkLabel(
            parent,
            text=self.label(heading),
            font=t.font(15, True),
            height=22,
            text_color=t.COLOR_TEXT_PRIMARY,
        ).grid(row=row, column=0, sticky="w", pady=(8, 6))
        body = ctk.CTkFrame(
            parent,
            fg_color="transparent" if choices else t.COLOR_SURFACE,
            corner_radius=12,
            height=1,
        )
        body.grid(row=row + 1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        return body

    def _choices(self, parent: Any, key: str, names: list[tuple[str, str, Any]]) -> None:
        parent.grid_rowconfigure(0, weight=1)
        self.cards[key] = {}
        for col, (value, title, image) in enumerate(names):
            parent.grid_columnconfigure(col, weight=1, uniform="choice")
            button = t.action(
                parent,
                title,
                partial(self.values[key].set, value),
                image=image,
                compound="top",
                height=60,
                font=t.font(14, True),
                border_spacing=4,
                corner_radius=11,
            )
            button.grid(
                row=0,
                column=col,
                sticky="nsew",
                padx=(0 if col == 0 else 5, 0 if col == len(names) - 1 else 5),
            )
            self.cards[key][value] = button
            _keyboard(button, button.invoke)

    def _row(self, group: Any, row: int, name: str, symbol: str) -> Any:
        if row:
            ctk.CTkFrame(group, height=1, corner_radius=0, fg_color=t.LINE, bg_color=t.LINE).grid(
                row=row * 2 - 1, column=0, sticky="ew", padx=16
            )
        group.grid_rowconfigure(row * 2, weight=1, uniform="item")
        bar = ctk.CTkFrame(group, fg_color="transparent", height=1)
        bar.grid(row=row * 2, column=0, sticky="ew", padx=16, pady=4)
        bar.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(bar, text="", width=26, image=t.icon(symbol, t.COLOR_ACCENT, 20)).grid(
            row=0, column=0, rowspan=2, padx=(0, 12)
        )
        ctk.CTkLabel(
            bar,
            text=self.label(name),
            font=t.font(14, True),
            height=20,
            text_color=t.COLOR_TEXT_PRIMARY,
        ).grid(row=0, column=1, sticky="w")
        hint = ctk.CTkLabel(
            bar,
            text=self.label(name + "_hint"),
            font=t.font(12),
            height=18,
            text_color=t.COLOR_TEXT_SECONDARY,
            justify="left",
            anchor="w",
        )
        hint.grid(row=1, column=1, sticky="w", pady=(2, 0))
        self.hints.append(hint)
        holder = ctk.CTkFrame(bar, fg_color="transparent", height=1, width=1)
        holder.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 0))
        return holder

    def _general(self) -> None:
        top = self._group("general", "theme", choices=True)
        self._choices(
            top,
            "theme",
            [
                (mode.value, self.tr.get("theme." + mode.value), _swatch(mode))
                for mode in (Theme.LIGHT, Theme.DARK, Theme.SYSTEM)
            ],
        )
        form = self._group("general", "general_form", second=True)
        parent = self._row(form, 0, "language", "language")
        languages = ctk.CTkSegmentedButton(
            parent,
            variable=self.values["language"],
            values=list(_LANGUAGES),
            width=185,
            dynamic_resizing=False,
            height=34,
            font=t.font(13, True),
            fg_color=t.COLOR_BACKGROUND,
            unselected_color=t.COLOR_BACKGROUND,
            unselected_hover_color=t.LINE,
            selected_color=_SELECTED,
            selected_hover_color=_HOVER,
            text_color=t.COLOR_TEXT_PRIMARY,
        )
        languages.pack()
        _keyboard(
            languages, partial(self._cycle, "language", 1), partial(self._cycle, "language", -1)
        )
        for row, (name, icon) in enumerate(
            (("autostart", "power"), ("update_on_startup", "update")), 1
        ):
            switch = ctk.CTkSwitch(
                self._row(form, row, name, icon),
                text="",
                variable=self.values[name],
                width=46,
                switch_width=44,
                switch_height=23,
                button_color=("#23415b", "#ffffff"),
                button_hover_color=("#102a40", "#d7efff"),
                fg_color=("#c2d0df", "#64768a"),
                progress_color=("#55b8ef", "#2874ac"),
            )
            switch.pack()
            _keyboard(switch, switch.toggle)

    def _wallpaper(self) -> None:
        top = self._group("wallpaper", "resolution", choices=True)
        tiles = []
        for grid in GridSize:
            side = grid.dimension * 550
            tiles.append((grid.value, f"{side} × {side}", t.icon("resolution", t.COLOR_ACCENT, 23)))
        self._choices(top, "grid_size", tiles)
        form = self._group("wallpaper", "wallpaper_form", second=True)
        parent = self._row(form, 0, "wallpaper_mode", "monitors")
        mode = ctk.CTkOptionMenu(
            parent,
            variable=self.values["wallpaper_mode"],
            values=list(self.modes),
            width=185,
            height=34,
            font=t.font(13, True),
            text_color=t.COLOR_TEXT_PRIMARY,
            fg_color=t.COLOR_BACKGROUND,
            button_color=t.COLOR_SURFACE_ALT,
            button_hover_color=t.LINE,
        )
        mode.pack()
        _keyboard(
            mode,
            partial(self._cycle, "wallpaper_mode", 1),
            partial(self._cycle, "wallpaper_mode", -1),
        )
        self._number(form, 1, "check_interval_hours", "clock")
        self._number(form, 2, "history_size", "history")

    def _downloads(self) -> None:
        retries = self._group("downloads", "retries")
        self._number(retries, 0, "retry_count", "update")
        self._number(retries, 1, "retry_delay_seconds", "clock")
        cache = self._group("downloads", "cache", second=True)
        self._number(cache, 0, "max_cache_size_mb", "cache")
        self._number(cache, 1, "max_cache_age_hours", "history")

    def _number(self, group: Any, row: int, key: str, icon: str) -> None:
        control = self._row(group, row, key, icon)
        unit = _NUMBERS[key][0]
        if unit:
            ctk.CTkLabel(
                control,
                text=self.label(unit),
                font=t.font(13),
                anchor="e",
                text_color=t.COLOR_TEXT_SECONDARY,
            ).pack(side="right", padx=(9, 0))
        field = ctk.CTkEntry(
            control,
            textvariable=self.values[key],
            height=34,
            width=104,
            justify="center",
            font=t.font(14, True),
            fg_color=t.COLOR_BACKGROUND,
            border_color=t.LINE,
            border_width=1,
            text_color=t.COLOR_TEXT_PRIMARY,
        )
        field.pack(side="right")
        field.bind("<Return>", lambda _: self.save_current())
        self.entries[key] = field

    def _footer(self) -> None:
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.save_button = t.action(
            footer,
            self.tr.get("button.save"),
            self.save_current,
            "check",
            True,
            width=124,
            text_color_disabled=t.COLOR_TEXT_SECONDARY,
        )
        self.save_button.pack(side="right")
        self.undo = t.action(
            footer, self.label("undo"), self.revert, text_color_disabled=t.COLOR_TEXT_SECONDARY
        )
        self.undo.pack(side="right", padx=9)
        _keyboard(self.save_button, self.save_button.invoke)
        _keyboard(self.undo, self.undo.invoke)
        self.feedback = ctk.CTkLabel(
            footer,
            text="",
            font=t.font(13),
            anchor="w",
            justify="left",
            text_color=t.COLOR_TEXT_SECONDARY,
            wraplength=214,
        )
        self.feedback.pack(side="left", fill="x", expand=True)

    def _resize(self, event: tk.Event) -> None:
        scale = self._get_widget_scaling()
        compact = event.width < 630 * scale, event.height < 434 * scale
        if compact == self._compact:
            return
        self._compact = compact
        narrow, short = compact
        for hint in self.hints:
            if narrow:
                hint.grid_remove()
            else:
                hint.grid()
        for button in self.cards["theme"].values():
            button.cget("image").configure(size=(50, 26) if short else (108, 57))

    def _read(self) -> dict[str, Any]:
        return {key: var.get() for key, var in self.values.items()}

    @property
    def dirty(self) -> bool:
        return self._read() != self.initial

    def _changed(self, *args: str) -> None:
        if self._error:
            self.entries[self._error].configure(border_color=t.LINE)
            self._error = ""
        for key, buttons in self.cards.items():
            if args and args[0] != str(self.values[key]):
                continue
            for value, button in buttons.items():
                selected = value == self.values[key].get()
                button.configure(
                    border_width=2 if selected else 1,
                    border_color=t.COLOR_ACCENT if selected else t.LINE,
                    fg_color=_SELECTED if selected else t.COLOR_SURFACE,
                    hover_color=_HOVER if selected else t.COLOR_SURFACE_ALT,
                    text_color=t.COLOR_ACCENT if selected else t.COLOR_TEXT_PRIMARY,
                )
        dirty = self.dirty
        state = "normal" if dirty else "disabled"
        if self.save_button.cget("state") != state:
            self.save_button.configure(
                state=state,
                fg_color=t.COLOR_ACCENT if dirty else t.COLOR_SURFACE_ALT,
                image=t.icon("check", t.ACCENT_TEXT if dirty else t.COLOR_TEXT_SECONDARY),
            )
            self.undo.configure(state=state)
        hint = "unsaved" if dirty else "save_hint"
        size = self.values["history_size"].get()
        if size != self.initial["history_size"]:
            try:
                if parse_number("history_size", size) < self.controller.get_config().history_size:
                    hint = "reduce_history"
            except ValueError:
                pass  # On Save we focus the invalid entry and explain the valid range.
        self.feedback.configure(
            text=self.label(hint),
            text_color=t.COLOR_WARNING if dirty else t.COLOR_TEXT_SECONDARY,
        )

    def revert(self) -> None:
        for key, value in self.initial.items():
            if self.values[key].get() != value:
                self.values[key].set(value)
        self.focus_set()

    def saved(self, section: str) -> None:
        self.initial = self._read()
        self.show(section)
        self._changed()
        self.feedback.configure(text=self.label("saved"), text_color=t.COLOR_SUCCESS)

    def save_current(self) -> None:
        if not self.dirty:
            return
        draft = self._read()
        current = self.controller.get_config()
        for key in _NUMBERS:
            # Keep legacy values intact when changing an unrelated preference.
            if draft[key] == self.initial[key]:
                draft[key] = getattr(current, key)
                continue
            try:
                draft[key] = parse_number(key, draft[key])
            except ValueError as exc:
                self.show(
                    "wallpaper" if key in ("check_interval_hours", "history_size") else "downloads"
                )
                self._error = key
                field = self.entries[key]
                field.configure(border_color=t.COLOR_ERROR)
                field.focus_set()
                field.select_range(0, "end")
                self.feedback.configure(text=self.label(str(exc)), text_color=t.COLOR_ERROR)
                return
        draft["language"] = _LANGUAGES[draft["language"]]
        draft["wallpaper_mode"] = self.modes[draft["wallpaper_mode"]]
        draft["theme"] = Theme(draft["theme"])
        draft["grid_size"] = GridSize(draft["grid_size"])
        change_startup = draft["autostart"] != self.initial["autostart"]
        if not change_startup:
            draft["autostart"] = current.autostart
        config = replace(current, **draft)
        try:
            self.controller.update_config(config, change_autostart=change_startup)
        except AutostartError:
            self.show("general")
            self.feedback.configure(text=self.label("autostart_failed"), text_color=t.COLOR_ERROR)
            return
        except Exception:
            _logger.exception("Could not save settings")
            self.feedback.configure(text=self.label("save_failed"), text_color=t.COLOR_ERROR)
            return
        self.on_saved(self.section)

    def destroy(self) -> None:
        for key, token in self._traces.items():
            self.values[key].trace_remove("write", token)
        super().destroy()
