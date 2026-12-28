"""Paged local library, favorites, update history and GIF selection."""

from __future__ import annotations

import shutil
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING, Any

import customtkinter as ctk

from application.history_files import is_favorite, observation_time
from domain.enums import GridSize
from ui import theme as t
from ui.preview import Frame, Preview, decode

if TYPE_CHECKING:
    from ui.main_window import MainWindow

_PER_PAGE = 6


def filter_frames(paths: list[Path], query: str, grid: str, reverse: bool) -> list[Path]:
    result = []
    for path in paths:
        when = observation_time(path)
        if not when or (grid and f"_{grid}_" not in path.name):
            continue
        if (
            query.strip().lower()
            in (path.name + " " + when.strftime("%Y-%m-%d %H:%M %d.%m.%Y")).lower()
        ):
            result.append(path)
    # History stores application order, which can differ from capture time.
    return sorted(result, key=lambda path: path.stem[-15:], reverse=not reverse)


def export_frames(paths: list[Path], folder: Path) -> int:
    count = 0
    for original in paths:
        dest = folder / original.name
        try:
            with original.open("rb") as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out)
            count += 1
        except FileExistsError:
            continue
    return count


class Library(ctk.CTkFrame):
    def __init__(self, master: Any, window: MainWindow, key: str) -> None:
        super().__init__(master, fg_color="transparent")
        self.window = window
        self.ctrl = window.controller
        self.key = key
        self.tr = window.translator
        self.get = self.tr.get
        self.selection: set[Path] = set()
        self.pending: list[tuple[Future[Frame], Any, Any]] = []
        self._timer: str | None = None
        self._job: Future[Any] | None = None
        self._job_timer: str | None = None
        self._search: str | None = None
        self.page = 0
        self.paths: list[Path] = []
        self._columns = 3
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            header,
            text=self.get("nav." + key),
            text_color=t.COLOR_TEXT_PRIMARY,
            font=t.font(26, True),
        ).pack(side="left")
        t.action(header, self.get("home.folder"), window.open_folder, "folder", height=34).pack(
            side="right"
        )
        filters = ctk.CTkFrame(self, fg_color="transparent")
        filters.grid(row=1, column=0, sticky="ew", pady=(12, 12))
        self.search = ctk.CTkEntry(filters, placeholder_text=self.get("library.query"), height=33)
        self.search.pack(side="left", expand=True, fill="x")
        self.search.bind("<KeyRelease>", self._delay_filter)
        self.order = ctk.CTkOptionMenu(
            filters,
            width=145,
            height=33,
            values=[self.get("library.order"), self.get("library.reverse")],
            command=self._filter,
        )
        self.order.pack(side="right")
        self.sizes = ctk.CTkOptionMenu(
            filters,
            width=120,
            height=33,
            values=[self.get("library.all"), *[g.value for g in GridSize]],
            command=self._filter,
        )
        self.sizes.pack(side="right", padx=8)
        self.cards = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.cards.grid(row=2, column=0, sticky="nsew")
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", pady=(9, 0))
        self.prev = t.action(footer, "", partial(self.move, -1), "left", height=32)
        self.prev.pack(side="left")
        self.position = ctk.CTkLabel(footer, text="", font=t.font(13))
        self.position.pack(side="left", padx=9)
        self.next = t.action(footer, "", partial(self.move, 1), "right", height=32)
        self.next.pack(side="left")
        self.toggle = t.action(
            footer, self.get("library.invert"), self.toggle_all, height=32, border_spacing=5
        )
        self.toggle.pack(side="right")
        self.selected = ctk.CTkLabel(
            footer, text="", font=t.font(13), text_color=t.COLOR_TEXT_SECONDARY
        )
        self.selected.pack(side="right", padx=10)
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=4, column=0, sticky="ew", pady=(9, 0))
        self.status = ctk.CTkLabel(
            bottom,
            text="",
            font=t.font(12),
            wraplength=265,
            justify="left",
            anchor="w",
            text_color=t.COLOR_TEXT_SECONDARY,
        )
        self.compare = t.action(bottom, self.get("library.compare"), self.compare_frames, "gallery")
        if key == "timelapse":
            self.run = t.action(bottom, self.get("library.gif"), self.make_gif, "timelapse", True)
            self.run.pack(side="right")
            self.fps = ctk.CTkOptionMenu(bottom, values=["5", "1", "2", "4", "10", "20"], width=69)
            self.fps.pack(side="right", padx=8)
            ctk.CTkLabel(bottom, text=self.get("library.fps")).pack(side="right")
            self.status.configure(text=self.get("library.timelapse"), wraplength=185)
        else:
            self.run = t.action(bottom, self.get("library.export"), self.export, "save", True)
            self.run.pack(side="right")
            self.compare.pack(side="right", padx=8)
        self.status.pack(side="left", expand=True, fill="x")
        self.bind("<Configure>", self._resize, add="+")
        self.reload()

    def _resize(self, event: Any) -> None:
        columns = 2 if event.width / self._get_widget_scaling() < 690 else 3
        if self._columns != columns:
            self._columns = columns
            self.render()

    def _delay_filter(self, event: Any) -> None:
        if self._search:
            self.after_cancel(self._search)
        self._search = self.after(200, self._filter)

    def reload(self) -> None:
        self.all_paths = (
            self.ctrl.get_history() if self.key == "history" else self.ctrl.get_library()
        )
        if self.key == "favorites":
            self.all_paths = [p for p in self.all_paths if is_favorite(p)]
        self.selection.intersection_update(self.all_paths)
        self._filter()

    def _filter(self, value: str = "") -> None:
        self._search = None
        grid = "" if self.sizes.get() == self.get("library.all") else self.sizes.get()
        self.paths = filter_frames(
            self.all_paths, self.search.get(), grid, self.order.get() == self.get("library.reverse")
        )
        self.page = 0
        self.render()

    def move(self, offset: int) -> None:
        self.page += offset
        self.render()

    def render(self) -> None:
        self._cancel_thumbs()
        for child in self.cards.winfo_children():
            child.destroy()
        for i in range(3):
            self.cards.grid_columnconfigure(
                i, weight=int(i < self._columns), uniform="cards" if i < self._columns else ""
            )
        pages = max(1, (len(self.paths) + _PER_PAGE - 1) // _PER_PAGE)
        self.position.configure(text=f"{self.page+1} / {pages}")
        self.prev.configure(state="normal" if self.page else "disabled")
        self.next.configure(state="normal" if self.page < pages - 1 else "disabled")
        if not self.paths:
            msg = (
                "home.favempty"
                if self.key == "favorites" and not self.all_paths
                else "library.none"
            )
            ctk.CTkLabel(
                self.cards,
                text=self.get(msg),
                font=t.font(15),
                text_color=t.COLOR_TEXT_SECONDARY,
                wraplength=375,
            ).grid(row=0, column=0, columnspan=self._columns, pady=65)
        start = self.page * _PER_PAGE
        for index, path in enumerate(self.paths[start : start + _PER_PAGE]):
            self._card(index, path)
        self.cards._parent_canvas.yview_moveto(0)
        self._update_controls()
        self._collect()

    def _card(self, index: int, path: Path) -> None:
        card = ctk.CTkFrame(self.cards, fg_color=t.COLOR_SURFACE, corner_radius=11)
        card.grid(
            row=index // self._columns, column=index % self._columns, padx=4, pady=5, sticky="ew"
        )
        thumb = ctk.CTkButton(
            card,
            text="…",
            height=147,
            width=1,
            fg_color="#000000",
            hover_color="#0b1826",
            command=partial(self.window.view_frame, path),
        )
        thumb.pack(fill="x", padx=7, pady=(7, 0))
        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(fill="x", padx=9, pady=(6, 0))
        when = observation_time(path)
        stamp = self.tr.image_stamp(when) if when else path.stem
        check = ctk.CTkCheckBox(
            info,
            text=stamp,
            font=t.font(12, True),
            width=1,
            checkbox_width=17,
            checkbox_height=17,
            command=partial(self.toggle_path, path),
        )
        check.pack(side="left")
        if path in self.selection:
            check.select()
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=9, pady=(3, 7))
        dims = ctk.CTkLabel(
            row, text="", height=24, font=t.font(12), text_color=t.COLOR_TEXT_SECONDARY
        )
        dims.pack(side="left")
        if self.key == "history":
            t.action(row, "", partial(self.delete, path), "delete", width=28, height=28).pack(
                side="right", padx=(5, 0)
            )
        heart = t.action(
            row,
            "",
            partial(self.favorite, path),
            "liked" if is_favorite(path) else "favorites",
            width=28,
            height=28,
        )
        heart.pack(side="right")
        self.pending.append((self.window.pool.submit(decode, path, (300, 300)), thumb, dims))

    def _collect(self) -> None:
        self._timer = None
        while self.pending and self.pending[0][0].done():
            future, button, dims = self.pending.pop(0)
            try:
                frame, (width, height) = future.result()
                button.configure(
                    image=ctk.CTkImage(frame, size=(138, 138)), text="", state="normal"
                )
                dims.configure(text=f"{width} × {height}")
            except Exception:
                button.configure(text=self.get("home.broken"), state="disabled")
        if self.pending:
            self._timer = self.after(45, self._collect)

    def _cancel_thumbs(self) -> None:
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        for future, _, _ in self.pending:
            future.cancel()
        self.pending.clear()

    def toggle_path(self, path: Path) -> None:
        self.selection.symmetric_difference_update([path])
        self._update_controls()

    def toggle_all(self) -> None:
        if self.selection:
            self.selection.clear()
        else:
            self.selection.update(self.paths)
        self.render()

    def _update_controls(self) -> None:
        count = len(self.selection)
        self.selected.configure(text=f"{self.get('library.select')}   {count}")
        self.toggle.configure(text=self.get("library.reset" if count else "library.invert"))
        valid = count >= (2 if self.key == "timelapse" else 1)
        self.run.configure(state="normal" if valid and not self._job else "disabled")
        self.compare.configure(state="normal" if count == 2 else "disabled")

    def favorite(self, path: Path) -> None:
        try:
            self.ctrl.toggle_favorite(path)
            if self.key == "favorites":
                self.reload()
            else:
                self.render()
        except (OSError, ValueError):
            self.status.configure(text=self.get("home.failure"))

    def delete(self, path: Path) -> None:
        if messagebox.askyesno(
            self.get("wallpapers.delete_confirm"), self.get("library.delete"), parent=self
        ):
            if self.ctrl.delete_from_history(path):
                self.reload()
            else:
                self.status.configure(text=self.get("home.protected"))

    def compare_frames(self) -> None:
        if len(self.selection) != 2:
            return
        dialog = t.AppDialog(self)
        dialog.title(self.get("library.compare"))
        dialog.geometry("900x490")
        dialog.transient(self.window)
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        dialog.grid_rowconfigure(0, weight=1)
        for i, path in enumerate(sorted(self.selection)):
            dialog.grid_columnconfigure(i, weight=1, uniform="views")
            pane = Preview(dialog, self.window.pool, self.tr, lambda size: None, fullscreen=True)
            pane.grid(row=0, column=i, sticky="nsew", padx=2)
            pane.set_frame(path)
            ctk.CTkLabel(dialog, text=path.name).grid(row=1, column=i, pady=6)

    def make_gif(self) -> None:
        target = filedialog.asksaveasfilename(
            parent=self, defaultextension=".gif", filetypes=[("GIF", "*.gif")]
        )
        if target and Path(target).suffix.lower() == ".gif":
            frames = sorted(self.selection, key=lambda p: p.stem[-15:])
            self.status.configure(text=self.get("wallpapers.creating_timelapse"))
            self._job = self.window.pool.submit(
                self.ctrl.create_timelapse, Path(target), 1000 // int(self.fps.get()), frames
            )
            self._wait_export()

    def export(self) -> None:
        folder = filedialog.askdirectory(parent=self)
        if folder:
            self._job = self.window.pool.submit(export_frames, list(self.selection), Path(folder))
            self._wait_export()

    def _wait_export(self) -> None:
        self._job_timer = None
        if not self._job:
            return
        if not self._job.done():
            self.run.configure(state="disabled")
            self._job_timer = self.after(100, self._wait_export)
            return
        try:
            result = self._job.result()
            if self.key == "timelapse" and not result:
                self.status.configure(text=self.get("library.gif_error"))
            else:
                self.status.configure(text=self.get("library.exported", count=str(int(result))))
        except OSError:
            self.status.configure(text=self.get("home.failure"))
        self._job = None
        self._update_controls()

    def destroy(self) -> None:
        self._cancel_thumbs()
        for timer in (self._job_timer, self._search):
            if timer:
                self.after_cancel(timer)
        super().destroy()
