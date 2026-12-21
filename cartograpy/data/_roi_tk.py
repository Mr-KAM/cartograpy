"""ROI editor in a tkinter window."""

from __future__ import annotations

import os
from typing import Any, List, Optional, Tuple

from ._roi_session import Session
from ._roi_view import to_lonlat, to_mercator


def _require_tkinter() -> Any:
    try:
        import tkinter
    except ImportError as e:
        raise ImportError(
            "tkinter n'est pas installé avec ce Python. Linux : sudo apt install python3-tk ; macOS (Homebrew) : "
            "brew install python-tk. Dans un notebook, utilisez roi.edit()."
        ) from e
    return tkinter


class Window:
    """The editor: tools and classes on the right, the image on the left."""

    def __init__(self, roi: Any, lang: str):
        tk = _require_tkinter()
        from tkinter import colorchooser, filedialog, ttk

        from PIL import ImageTk

        self.tk, self.ttk, self.colors, self.files, self.ImageTk = tk, ttk, colorchooser, filedialog, ImageTk
        self.session = Session(roi, lang)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            raise RuntimeError("Aucun écran disponible pour ouvrir une fenêtre. Dans un notebook, utilisez "
                               "roi.edit().") from e
        self.root.title("cartograpy – " + self.session.text["title"])
        self.root.geometry("1150x720")
        self.vertices: List[Tuple[float, float]] = []  # polygon being drawn, EPSG:3857
        self.new_color = "#e41a1c"
        self._drag: Optional[Tuple[int, int, float, float]] = None
        self._pending: Optional[str] = None
        x0, y0, x1, y1 = self.session.view.bounds
        self.center = ((x0 + x1) / 2, (y0 + y1) / 2)
        self.scale = 0.0  # screen pixels per meter; 0: fit the image when the window appears
        self._build()

    # ── Layout ─────────────────────────────────────────────────────────────────

    def _build(self) -> None:
        tk, ttk, t = self.tk, self.ttk, self.session.text
        panel = ttk.Frame(self.root, padding=10, width=290)
        panel.pack(side="right", fill="y")
        self.canvas = tk.Canvas(self.root, background="#dddddd", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(side="left", fill="both", expand=True)

        def title(key: str) -> None:
            ttk.Label(panel, text=t[key], font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(10, 2))

        title("new")
        row = ttk.Frame(panel)
        row.pack(fill="x")
        self.name = ttk.Entry(row, width=18)
        self.name.pack(side="left")
        self.name.bind("<Return>", lambda e: self.add_class())
        self.swatch = tk.Button(row, background=self.new_color, activebackground=self.new_color, width=2,
                                command=self.pick_color)
        self.swatch.pack(side="left", padx=4)
        ttk.Button(row, text=t["add"], command=self.add_class, width=8).pack(side="left")

        title("classes")
        self.list = tk.Listbox(panel, height=9, exportselection=False, activestyle="none", selectborderwidth=0)
        self.list.pack(fill="x")
        self.list.bind("<<ListboxSelect>>", self._on_select)
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=3)
        ttk.Button(row, text=t["recolor"], command=self.recolor).pack(side="left")
        ttk.Button(row, text=t["remove_class"], command=self.remove_class).pack(side="left", padx=4)

        title("mode")
        self.mode = tk.StringVar(value="point")
        row = ttk.Frame(panel)
        row.pack(fill="x")
        for i, key in enumerate(("point", "polygon", "delete", "move")):
            ttk.Radiobutton(row, text=t[key], value=key, variable=self.mode, command=self._on_mode,
                            style="Toolbutton").grid(row=0, column=i, padx=1)
        ttk.Button(panel, text=t["undo"], command=self.undo).pack(anchor="w", pady=4)

        title("bands")
        row = ttk.Frame(panel)
        row.pack(fill="x")
        view = self.session.view
        shown = view.bands if len(view.bands) == 3 else view.bands * 3
        self.channels = []
        for key, band in zip(("red", "green", "blue"), shown):
            ttk.Label(row, text=t[key]).pack(side="left")
            box = ttk.Combobox(row, values=view.names, state="readonly", width=6)
            box.current(band - 1)
            box.pack(side="left", padx=(2, 6))
            box.bind("<<ComboboxSelected>>", self._on_bands)
            self.channels.append(box)
        ttk.Button(panel, text=t["all"], command=self.fit).pack(anchor="w", pady=6)

        self.message = tk.StringVar(value=t["help_point"])
        row = ttk.Frame(panel)
        row.pack(side="bottom", fill="x")
        ttk.Button(row, text=t["save"] + "…", command=self.save).pack(side="left")
        ttk.Button(row, text=t["close"], command=self.root.destroy).pack(side="right")
        ttk.Label(panel, textvariable=self.message, wraplength=260, foreground="#444444").pack(
            side="bottom", anchor="w", pady=8)

        c = self.canvas
        c.bind("<Configure>", lambda e: self.schedule())
        c.bind("<Button-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Double-Button-1>", self._on_double)
        c.bind("<Motion>", self._on_motion)
        for button in ("2", "3"):  # drag with the right or middle button in any mode
            c.bind(f"<Button-{button}>", self._start_drag)
            c.bind(f"<B{button}-Motion>", self._on_drag)
            c.bind(f"<ButtonRelease-{button}>", self._on_release)
        c.bind("<MouseWheel>", lambda e: self.zoom(1.25 if e.delta > 0 else 0.8, e.x, e.y))
        c.bind("<Button-4>", lambda e: self.zoom(1.25, e.x, e.y))  # Linux
        c.bind("<Button-5>", lambda e: self.zoom(0.8, e.x, e.y))
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Escape>", lambda e: self._cancel())
        self.root.bind("<Return>", lambda e: self.close_polygon())
        self.refresh_classes()

    # ── View ───────────────────────────────────────────────────────────────────

    def to_screen(self, x: float, y: float) -> Tuple[float, float]:
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return w / 2 + (x - self.center[0]) * self.scale, h / 2 - (y - self.center[1]) * self.scale

    def to_map(self, px: float, py: float) -> Tuple[float, float]:
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return self.center[0] + (px - w / 2) / self.scale, self.center[1] - (py - h / 2) / self.scale

    def fit(self) -> None:
        x0, y0, x1, y1 = self.session.view.bounds
        w, h = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        self.center = ((x0 + x1) / 2, (y0 + y1) / 2)
        self.scale = 0.96 * min(w / (x1 - x0), h / (y1 - y0))
        self.draw()

    def zoom(self, factor: float, px: float, py: float) -> None:
        x, y = self.to_map(px, py)
        self.scale *= factor
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.center = (x - (px - w / 2) / self.scale, y + (py - h / 2) / self.scale)
        self.schedule()

    def schedule(self) -> None:
        """Redraws once the wheel, or the resizing, stops."""
        if self._pending is not None:
            self.root.after_cancel(self._pending)
        self._pending = self.root.after(60, self.draw)

    def draw(self) -> None:
        self._pending = None
        if self.scale == 0:
            self.fit()
            return
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        x0, y1 = self.to_map(0, 0)
        x1, y0 = self.to_map(w, h)
        c.delete("all")
        full = self.session.view.bounds
        side = max(min(x1, full[2]) - max(x0, full[0]), min(y1, full[3]) - max(y0, full[1])) * self.scale
        rendered = self.session.view.render((x0, y0, x1, y1), max(1, round(side))) if side > 0 else None
        if rendered is not None:
            from PIL import Image

            rgba, b = rendered
            self.photo = self.ImageTk.PhotoImage(Image.fromarray(rgba), master=self.root)
            c.create_image(*self.to_screen(b[0], b[3]), image=self.photo, anchor="nw")
        self.draw_areas()

    def draw_areas(self) -> None:
        c, roi = self.canvas, self.session.roi
        c.delete("area")
        for name, geometry in roi._items:
            color = roi._classes[name].color
            if geometry.geom_type == "Point":
                px, py = self.to_screen(*to_mercator(geometry.x, geometry.y))
                c.create_oval(px - 5, py - 5, px + 5, py + 5, fill=color, outline="white", width=1.5, tags="area")
            else:
                flat = [v for p in geometry.exterior.coords for v in self.to_screen(*to_mercator(p[0], p[1]))]
                c.create_polygon(flat, fill=color, stipple="gray25", outline=color, width=2, tags="area")
        self._draw_sketch()

    def _draw_sketch(self, cursor: Optional[Tuple[float, float]] = None) -> None:
        self.canvas.delete("sketch")
        points = [self.to_screen(*v) for v in self.vertices] + ([cursor] if cursor and self.vertices else [])
        if len(points) > 1:
            self.canvas.create_line([v for p in points for v in p], fill="#ffff00", width=2, tags="sketch")
        for px, py in points[:len(self.vertices)]:
            self.canvas.create_rectangle(px - 3, py - 3, px + 3, py + 3, fill="#ffff00", tags="sketch")

    # ── Mouse ──────────────────────────────────────────────────────────────────

    def _on_press(self, event: Any) -> None:
        self.canvas.focus_set()
        if self.session.mode == "move":
            self._start_drag(event)
            return
        x, y = self.to_map(event.x, event.y)
        if self.session.mode == "polygon":
            if self.session.current is None:
                self.message.set(self.session.text["no_class"])
                return
            self.vertices.append((x, y))
            self._draw_sketch()
            return
        lon, lat = to_lonlat(x, y)
        tolerance = abs(to_lonlat(x + 8 / self.scale, y)[0] - lon)
        self._after(self.session.click(lon, lat, tolerance))

    def _on_double(self, event: Any) -> None:
        if self.session.mode == "polygon":  # its first click already added the last vertex
            self.close_polygon()
        else:
            self._on_press(event)  # two quick clicks are two points

    def _on_motion(self, event: Any) -> None:
        if self.vertices:
            self._draw_sketch((event.x, event.y))

    def _start_drag(self, event: Any) -> None:
        self._drag = (event.x, event.y, *self.center)

    def _on_drag(self, event: Any) -> None:
        if self._drag:
            x, y, cx, cy = self._drag
            self.center = (cx - (event.x - x) / self.scale, cy + (event.y - y) / self.scale)
            self.schedule()

    def _on_release(self, event: Any) -> None:
        self._drag = None

    # ── Actions ────────────────────────────────────────────────────────────────

    def _after(self, message: str) -> None:
        if message:
            self.message.set(message)
        self.refresh_classes()
        self.draw_areas()

    def close_polygon(self) -> None:
        if not self.vertices:
            return
        ring = [to_lonlat(*v) for v in self.vertices]
        self.vertices = []
        self._after(self.session.polygon(ring) or self.session.text["help_polygon"])

    def _cancel(self) -> None:
        self.vertices = []
        self._draw_sketch()

    def _on_mode(self) -> None:
        self.session.mode = self.mode.get()
        self._cancel()
        self.canvas.configure(cursor={"move": "fleur", "delete": "X_cursor"}.get(self.session.mode, "crosshair"))
        self.message.set(self.session.text["help_" + self.session.mode])

    def _on_select(self, event: Any = None) -> None:
        chosen = self.list.curselection()
        if chosen:
            self.session.current = list(self.session.roi._classes)[chosen[0]]
            self._highlight()

    def _highlight(self) -> None:
        for i, name in enumerate(self.session.roi._classes):
            if name == self.session.current:
                self.list.selection_clear(0, "end")
                self.list.selection_set(i)

    def refresh_classes(self) -> None:
        self.list.delete(0, "end")
        for i, (name, color, count) in enumerate(self.session.counts()):
            self.list.insert("end", f" ■ {name}   ({count})")
            self.list.itemconfigure(i, foreground=color, selectforeground=color, selectbackground="#dfe8f5")
        self._highlight()

    def pick_color(self) -> None:
        chosen = self.colors.askcolor(self.new_color, parent=self.root)[1]
        if chosen:
            self._new_color(chosen)

    def _new_color(self, color: str) -> None:
        self.new_color = color
        self.swatch.configure(background=color, activebackground=color)

    def add_class(self) -> None:
        from .roi import PALETTE

        name = self.name.get()
        known = len(self.session.roi._classes)
        self._after(self.session.add_class(name, self.new_color))
        if len(self.session.roi._classes) > known:
            self.name.delete(0, "end")
            used = {c.color for c in self.session.roi._classes.values()}
            self._new_color(next((c for c in PALETTE if c not in used), "#000000"))

    def recolor(self) -> None:
        if self.session.current is None:
            self.message.set(self.session.text["no_class"])
            return
        chosen = self.colors.askcolor(self.session.roi._classes[self.session.current].color, parent=self.root)[1]
        if chosen:
            self._after(self.session.set_color(chosen))

    def remove_class(self) -> None:
        self._after(self.session.remove_class())

    def undo(self) -> None:
        if self.vertices:
            self.vertices.pop()
            self._draw_sketch()
        else:
            self.session.roi.undo()
            self._after("")

    def _on_bands(self, event: Any = None) -> None:
        bands = [box.current() + 1 for box in self.channels]
        self.session.view.set_bands(bands[:1] if len(set(bands)) == 1 else bands)
        self.draw()

    def save(self) -> None:
        path = self.files.asksaveasfilename(
            parent=self.root, defaultextension=".gpkg", initialfile="roi.gpkg", initialdir=os.getcwd(),
            filetypes=[("GeoPackage", "*.gpkg"), ("GeoJSON", "*.geojson"), ("Shapefile", "*.shp"), ("CSV", "*.csv")])
        if path:
            self.message.set(self.session.save(path))


def run(roi: Any, lang: str = "fr") -> None:
    Window(roi, lang).root.mainloop()
