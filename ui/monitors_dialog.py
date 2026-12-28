"""Visual layout and explicit, stable per-display assignments."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import Any

import customtkinter as ctk

from application.app_controller import AppController
from ui import theme as t
from ui.i18n import Translator


class MonitorsDialog(t.AppDialog):
    def __init__(self, master: Any, controller: AppController, translator: Translator) -> None:
        super().__init__(master)
        self.ctrl = controller
        self.get = translator.get
        self.title(self.get("monitors.title"))
        self.geometry("590x535")
        self.minsize(440, 380)
        self.configure(fg_color=t.COLOR_BACKGROUND)
        self.transient(master)
        self.grab_set()
        self.screens = controller.get_displays()
        self.frames = {p.name: p for p in controller.get_library()}
        self.choices: list[tk.StringVar] = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(self, text=self.get("nav.monitors"), font=t.font(22, True)).grid(
            row=0, column=0, sticky="w", padx=20, pady=14
        )
        self.scheme = tk.Canvas(self, height=147, bg="#101a27", highlightthickness=0)
        self.scheme.grid(row=1, column=0, padx=20, sticky="ew")
        self.scheme.bind("<Configure>", self._draw)
        form = ctk.CTkScrollableFrame(self, fg_color="transparent")
        form.grid(row=2, column=0, sticky="nsew", padx=14, pady=8)
        keep = self.get("home.unchanged")
        for index, screen in enumerate(self.screens):
            name = self.get("home.screen", number=str(index + 1))
            ctk.CTkLabel(
                form,
                text=f"{name}   ·   {screen.width} × {screen.height}",
                text_color=t.COLOR_TEXT_PRIMARY,
                font=t.font(13, True),
            ).pack(anchor="w", pady=(6, 2))
            var = tk.StringVar(self, value=keep)
            self.choices.append(var)
            ctk.CTkOptionMenu(
                form, variable=var, values=[keep, *self.frames], height=32, command=self._changed
            ).pack(fill="x", pady=(0, 6))
        status = "" if self.frames else self.get("monitors.no_wallpapers")
        self.status = ctk.CTkLabel(
            self,
            text=status if self.screens else self.get("monitors.unsupported"),
            text_color=t.COLOR_TEXT_SECONDARY,
        )
        self.status.grid(row=3, column=0)
        self.apply_btn = t.action(
            self, self.get("monitors.apply"), self._apply, "check", True, state="disabled"
        )
        self.apply_btn.grid(row=4, column=0, sticky="ew", padx=20, pady=(6, 18))

    def _draw(self, event: tk.Event) -> None:
        if not self.screens:
            return
        c = self.scheme
        c.delete("all")
        left, top = min(d.left for d in self.screens), min(d.top for d in self.screens)
        width = max(d.left + d.width for d in self.screens) - left
        height = max(d.top + d.height for d in self.screens) - top
        scale = min((event.width - 32) / width, (event.height - 24) / height)
        for i, d in enumerate(self.screens):
            x = (event.width - width * scale) / 2 + (d.left - left) * scale
            y = (event.height - height * scale) / 2 + (d.top - top) * scale
            w, h = d.width * scale, d.height * scale
            c.create_rectangle(
                x + 3, y + 3, x + w - 3, y + h - 3, fill="#223f5b", outline="#89d4ff", width=2
            )
            c.create_text(
                x + w / 2,
                y + h / 2,
                text=str(i + 1),
                font=(t.FONT_FAMILY, -20, "bold"),
                fill="#ffffff",
            )

    def mapping(self) -> dict[int, Path]:
        return {
            i: self.frames[var.get()]
            for i, var in enumerate(self.choices)
            if var.get() in self.frames
        }

    def _changed(self, value: str) -> None:
        self.apply_btn.configure(state="normal" if self.mapping() else "disabled")

    def _apply(self) -> None:
        updates = self.mapping()
        if updates:
            ok = self.ctrl.apply_wallpapers_per_monitor(
                updates, tuple(d.device_id for d in self.screens)
            )
            self.status.configure(
                text=self.get("monitors.applied" if ok else "monitors.failed"),
                text_color=t.COLOR_SUCCESS if ok else t.COLOR_ERROR,
            )
