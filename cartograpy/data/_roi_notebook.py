"""ROI editor for notebooks (ipyleaflet + ipywidgets)."""

from __future__ import annotations

import base64
import html
from io import BytesIO
from typing import Any, Dict, List, Optional

from PIL import Image

from ._optional import _import_optional_dependency
from ._roi_session import Session
from ._roi_view import to_lonlat, to_mercator


class Editor:
    """Builds the widget; ``widget`` is what the notebook displays."""

    def __init__(self, roi: Any, height: int, lang: str):
        self.L: Any = _import_optional_dependency("ipyleaflet", "classification")
        self.W: Any = _import_optional_dependency("ipywidgets", "classification")
        self.session = Session(roi, lang)
        self.session.text = {**self.session.text, "help_polygon": self.session.text["help_draw"]}
        self._layers: Dict[Any, Any] = {}
        self._busy = False
        self._zoomed = False
        self._build_map(height)
        self._build_panel(height)
        self.widget = self.W.HBox([self.map, self.panel], layout=self.W.Layout(width="100%"))
        self._draw_areas()

    # ── Map ────────────────────────────────────────────────────────────────────

    def _build_map(self, height: int) -> None:
        L, view = self.L, self.session.view
        west, south, east, north = view.lonlat_bounds
        self.map = L.Map(center=((south + north) / 2, (west + east) / 2), zoom=12, max_zoom=24,
                         scroll_wheel_zoom=True, double_click_zoom=False, basemap=L.basemaps.OpenStreetMap.Mapnik,
                         layout=self.W.Layout(height=f"{height}px", flex="1 1 auto", min_width="400px"))
        for layer in self.map.layers:
            layer.max_zoom, layer.max_native_zoom = 24, 19
        self.overlay = L.ImageOverlay(url=self._picture(None)[0], bounds=self._corners(view.bounds))
        self.map.add(self.overlay)
        self.map.add(L.ScaleControl(position="bottomleft", imperial=False))
        self.draw = L.DrawControl(polyline={}, circlemarker={}, circle={}, marker={}, edit=False, remove=False,
                                  polygon={"shapeOptions": {"color": "#ffff00", "weight": 2}},
                                  rectangle={"shapeOptions": {"color": "#ffff00", "weight": 2}})
        self.draw.on_draw(self._on_draw)
        self.map.on_interaction(self._on_interaction)
        self.map.observe(self._on_move, "bounds")
        self.map.fit_bounds([[south, west], [north, east]])

    @staticmethod
    def _corners(bounds: Any) -> Any:
        (west, south), (east, north) = to_lonlat(bounds[0], bounds[1]), to_lonlat(bounds[2], bounds[3])
        return ((south, west), (north, east))

    def _picture(self, bounds: Any) -> Any:
        rendered = self.session.view.render(bounds)
        if rendered is None:
            return None
        rgba, exact = rendered
        buffer = BytesIO()
        Image.fromarray(rgba).save(buffer, format="PNG", compress_level=1)
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode(), exact

    def _refresh_image(self) -> None:
        """Reads again the visible part: the image stays sharp at every zoom."""
        full = self.session.view.bounds
        bounds: Any = None
        if self.map.bounds:
            (south, west), (north, east) = self.map.bounds
            x0, y0 = to_mercator(west, max(south, -85))
            x1, y1 = to_mercator(east, min(north, 85))
            if (x1 - x0) * (y1 - y0) < 0.6 * (full[2] - full[0]) * (full[3] - full[1]):
                bounds = (x0, y0, x1, y1)
        if bounds is None and not self._zoomed and not self._busy:
            return
        picture = self._picture(bounds)
        if picture is None:
            return
        self._zoomed = bounds is not None
        # a new layer rather than a new url: both the picture and its position change together
        new = self.L.ImageOverlay(url=picture[0], bounds=self._corners(picture[1]), opacity=self.opacity.value)
        self.map.substitute(self.overlay, new)
        self.overlay = new

    def _on_move(self, change: Any) -> None:
        self._refresh_image()

    def _on_interaction(self, **event: Any) -> None:
        if event.get("type") != "click" or self.session.mode == "polygon":
            return
        lat, lon = event["coordinates"]
        degrees = 360 / 256 / 2 ** (self.map.zoom or 12)  # one screen pixel
        self._say(self.session.click(lon, lat, 8 * degrees))
        self._draw_areas()

    def _on_draw(self, target: Any = None, action: str = "", geo_json: Any = None, **_: Any) -> None:
        if action != "created" or not geo_json:
            return
        self._say(self.session.polygon(geo_json["geometry"]["coordinates"][0]))
        self.draw.clear()
        self._draw_areas()

    def _draw_areas(self) -> None:
        # one layer per class and kind: the style of a GeoJSON layer also applies to its points
        groups: Dict[Any, List[Any]] = {(name, kind): [] for name in self.session.roi._classes
                                        for kind in ("Polygon", "Point")}
        for name, geometry in self.session.roi._items:
            groups[name, geometry.geom_type].append(
                {"type": "Feature", "properties": {}, "geometry": geometry.__geo_interface__})
        for key in [k for k in self._layers if k not in groups]:
            self.map.remove(self._layers.pop(key)[0])
        for key, features in groups.items():
            color = self.session.roi._classes[key[0]].color
            layer, shown = self._layers.get(key, (None, None))
            state = (color, len(features), str(features[-1:]))
            if shown == state or (layer is None and not features):
                continue
            if key[1] == "Point":
                style = {"radius": 6, "color": "#ffffff", "weight": 1.5, "fillColor": color, "fillOpacity": 1}
            else:
                style = {"color": color, "weight": 2, "fillColor": color, "fillOpacity": 0.35}
            new = self.L.GeoJSON(data={"type": "FeatureCollection", "features": features}, name=key[0], style=style,
                                 point_style=style)
            if layer is None:
                self.map.add(new)
            else:
                self.map.substitute(layer, new)
            self._layers[key] = (new, state)
        self._fill_classes()

    # ── Panel ──────────────────────────────────────────────────────────────────

    def _build_panel(self, height: int) -> None:
        W, t, s = self.W, self.session.text, self.session
        wide = W.Layout(width="auto")

        def title(key: str) -> Any:
            return W.HTML(f"<b>{html.escape(t[key])}</b>")

        def button(key: str, action: Any, **kwargs: Any) -> Any:
            b = W.Button(description=t[key], layout=wide, **kwargs)
            b.on_click(lambda _: action())
            return b

        self.name = W.Text(placeholder=t["name"], layout=W.Layout(width="150px"))
        self.color = W.ColorPicker(concise=True, value="#e41a1c", layout=W.Layout(width="40px"))
        self.selector = W.RadioButtons(options=[], layout=wide)
        self.selector.observe(self._on_select, "value")
        self.counts = W.HTML()
        self.recolor = W.ColorPicker(concise=True, value="#e41a1c", layout=W.Layout(width="40px"))
        self.recolor.observe(self._on_recolor, "value")
        self.tool = W.ToggleButtons(options=[(t["point"], "point"), (t["polygon"], "polygon"),
                                             (t["delete"], "delete")], style={"button_width": "92px"})
        self.tool.observe(self._on_tool, "value")
        options = [(name, i) for i, name in enumerate(s.view.names, start=1)]
        shown = s.view.bands if len(s.view.bands) == 3 else s.view.bands * 3
        self.channels = [W.Dropdown(options=options, value=b, layout=W.Layout(width="82px")) for b in shown]
        for channel in self.channels:
            channel.observe(self._on_bands, "value")
        self.opacity = W.FloatSlider(value=1, min=0, max=1, step=0.05, readout=False, description=t["opacity"],
                                     style={"description_width": "auto"}, layout=wide)
        self.opacity.observe(lambda c: setattr(self.overlay, "opacity", c["new"]), "value")
        self.path = W.Text(value="roi.gpkg", layout=W.Layout(width="150px"))
        self.message = W.HTML()
        self.panel = W.VBox([
            title("new"), W.HBox([self.name, self.color, button("add", self._add_class, button_style="primary")]),
            title("classes"), self.selector, self.counts,
            W.HBox([W.Label(t["recolor"], layout=W.Layout(width="135px")), self.recolor]),
            button("remove_class", self._remove_class),
            title("mode"), self.tool, button("undo", self._undo),
            title("bands"), W.HBox(self.channels), self.opacity,
            title("file"), W.HBox([self.path, button("save", lambda: self._say(s.save(self.path.value)))]),
            self.message,
        ], layout=W.Layout(width="340px", height=f"{height}px", overflow="auto", padding="0 0 0 10px",
                           flex="0 0 auto"))
        self._say(t["help_point"])

    def _say(self, message: str) -> None:
        self.message.value = f"<i>{html.escape(message)}</i>" if message else ""

    def _fill_classes(self) -> None:
        s = self.session
        self._busy = True
        self.selector.options = list(s.roi._classes)
        self.selector.value = s.current
        if s.current is not None:
            self.recolor.value = s.roi._classes[s.current].color
        self._busy = False
        self.counts.value = "".join(
            f'<div style="line-height:1.5"><span style="display:inline-block;width:12px;height:12px;'
            f'background:{color};margin-right:6px"></span>{html.escape(name)} : {count}</div>'
            for name, color, count in s.counts())

    def _on_select(self, change: Any) -> None:
        if not self._busy and change["new"] is not None:
            self.session.current = change["new"]
            self._fill_classes()

    def _on_recolor(self, change: Any) -> None:
        if not self._busy:
            self._say(self.session.set_color(change["new"]))
            self._draw_areas()

    def _on_tool(self, change: Any) -> None:
        self.session.mode = change["new"]
        if self.session.mode == "polygon" and self.draw not in self.map.controls:
            self.map.add(self.draw)
        elif self.session.mode != "polygon" and self.draw in self.map.controls:
            self.map.remove(self.draw)
        self._say(self.session.text["help_" + self.session.mode])

    def _on_bands(self, change: Any) -> None:
        bands = [c.value for c in self.channels]
        self.session.view.set_bands(bands[:1] if len(set(bands)) == 1 else bands)
        self._busy = True
        self._refresh_image()
        self._busy = False

    def _add_class(self) -> None:
        self._say(self.session.add_class(self.name.value, self.color.value))
        if self.session.current == self.name.value.strip():
            self.name.value = ""
            from .roi import PALETTE

            used = {c.color for c in self.session.roi._classes.values()}
            self.color.value = next((c for c in PALETTE if c not in used), "#000000")
        self._draw_areas()

    def _remove_class(self) -> None:
        self._say(self.session.remove_class())
        self._draw_areas()

    def _undo(self) -> None:
        self.session.roi.undo()
        self._draw_areas()


def editor(roi: Any, height: int = 560, lang: str = "fr") -> Any:
    built = Editor(roi, height, lang)
    built.widget.editor: Optional[Editor] = built  # type: ignore[misc]  # keeps the callbacks alive
    return built.widget
