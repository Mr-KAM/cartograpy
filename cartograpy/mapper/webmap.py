"""cartograpy.mapper.webmap — interactive web maps.

Defaults to Folium/Leaflet (fully supported). Two optional GPU-accelerated
backends are available for datasets too large for a Leaflet DOM map:
`engine="lonboard"` (deck.gl/GeoArrow) and `engine="kepler.gl"`. Not every
method is meaningful on every engine — a method unsupported by the current
engine raises a clear `NotImplementedError` rather than silently doing
nothing.
"""
from __future__ import annotations

import base64
import html as _html
import io
import json
import logging
import math
import warnings
from importlib import import_module

import geopandas as gpd
import numpy as np
import pandas as pd

from . import _basemaps
from ._classify import NO_DATA, category_colors, class_breaks, class_index, class_labels, colors, fmt

logger = logging.getLogger(__name__)

ENGINES = ("folium", "lonboard", "kepler.gl")
_COLOR = "__cp_color"
_RADIUS = "__cp_radius"

LEGEND_TEXT = {
    "fr": {"nodata": "Pas de donnée"}, "en": {"nodata": "No data"}, "es": {"nodata": "Sin datos"},
    "pt": {"nodata": "Sem dados"}, "ar": {"nodata": "لا توجد بيانات"},
}


def _require(module_name, package_name=None):
    """Imports an optional dependency with an explicit error message."""
    try:
        return import_module(module_name)
    except ImportError as e:
        install_name = package_name or module_name
        raise ImportError(
            f"Cette fonctionnalité nécessite le paquet optionnel '{install_name}'. "
            f"Installez-le avec: pip install {install_name}"
        ) from e


def _to_wgs84(gdf):
    return gdf.to_crs(epsg=4326) if gdf.crs and gdf.crs.to_epsg() != 4326 else gdf


def _jsonable(gdf):
    """Copy whose attribute columns all serialise to JSON (dates as ISO text, NaN as null)."""
    out = gdf.copy()
    for c in out.columns:
        if c == out.geometry.name:
            continue
        s = out[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            out[c] = s.dt.strftime("%Y-%m-%d").where(s.notna(), None)
        elif s.dtype == object:
            out[c] = s.map(lambda v: v.isoformat() if hasattr(v, "isoformat") else v)
    return out


def _is_numeric(series) -> bool:
    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)


def _resolve_branca_colormap(name):
    """Continuous branca colormap from a matplotlib/ColorBrewer name (kept for compatibility)."""
    import branca.colormap as bcm

    return bcm.LinearColormap(colors(name, 9))


class WebMap:
    """
    Interactive map, backed by Folium/Leaflet by default, with optional
    GPU-accelerated backends for large datasets.

    Parameters:
    -----------
    engine : str
        "folium" (default, full feature set), "lonboard" (deck.gl/GeoArrow,
        GPU-rendered, best for large point/polygon datasets), or
        "kepler.gl" (deck.gl-based studio with its own built-in UI).
    location : tuple, optional
        Initial center (latitude, longitude). Without it, the map zooms on the
        first layer added.
    zoom_start : int, optional
        Initial zoom level (6 by default when ``location`` is given).
    tiles : str
        Basemap: "osm" (default), "opentopomap", "esri-imagery", "esri-topo",
        "esri-gray", "esri-street", any folium tile name or XYZ URL, or a CARTO
        style ("carto-positron", "carto-dark", "carto-voyager"), which needs
        ``carto_key``.
    carto_key : str, optional
        Free CARTO basemaps API key (or the ``CARTO_API_KEY`` environment variable).
    lang : str, optional
        "fr", "en", "es", "pt" or "ar": texts added to the map (legends, layer
        names, tooltip labels) are translated when the map is saved; see ``translate``.
    width, height : str
        Map size ('100%' or pixels / '600px').

    Example:
    --------
    >>> wm = WebMap()
    >>> wm.add_layer(regions, column="population", scheme="quantiles", k=5)
    >>> wm.add_controls()
    >>> wm.save("carte.html")
    """

    def __init__(
        self,
        engine="folium",
        location=None,
        zoom_start=None,
        tiles="osm",
        width="100%",
        height="600px",
        carto_key=None,
        lang=None,
    ):
        if engine not in ENGINES:
            raise ValueError(f"engine doit être parmi {ENGINES}, reçu: {engine!r}")
        self.engine = engine
        self._carto_key = carto_key
        self._auto_fit = location is None
        self._fitted = False
        self._init_kwargs = dict(location=location or (0, 0), zoom_start=zoom_start or (6 if location else 2),
                                 tiles=tiles)
        self._width, self._height = width, height
        self._replay = []          # vector layers to copy into both sides of split()
        self._texts = set()        # texts to translate at save time
        self._lang, self._lang_extra = None, {}
        self.legend_lang = "fr"

        if engine == "folium":
            folium = _require("folium")
            self._folium = folium
            self.map = folium.Map(
                location=self._init_kwargs["location"], zoom_start=self._init_kwargs["zoom_start"],
                tiles=None, width=width, height=height, control_scale=True,
            )
            self._add_tiles(tiles, name=None, base=True)
        elif engine == "lonboard":
            self._lonboard = _require("lonboard")
            basemap = _require("lonboard.basemap")
            style = _basemaps.lonboard_style(tiles if tiles not in ("osm", "OpenStreetMap") else "positron",
                                             carto_key)
            self.map = self._lonboard.Map(layers=[], basemap=basemap.MaplibreBasemap(style=style))
        elif engine == "kepler.gl":
            keplergl = _require("keplergl")
            self._keplergl = keplergl
            self.map = keplergl.KeplerGl(height=self._height_px())
        if lang:
            self.translate(lang)

    # ------------------------------------------------------------------ #
    # helpers                                                            #
    # ------------------------------------------------------------------ #

    def _height_px(self):
        h = str(self._height)
        return int(h.replace("px", "")) if h.replace("px", "").isdigit() else 600

    def _require_engine(self, feature, *supported):
        if self.engine not in supported:
            hint = ""
            if self.engine == "kepler.gl" and feature in ("time_slider",):
                hint = (
                    " kepler.gl détecte nativement les colonnes temporelles "
                    "via add_layer(); passez-y directement vos données."
                )
            elif self.engine != "folium" and feature == "add_cluster":
                hint = (
                    " un moteur GPU affiche directement tous les points, "
                    "le clustering n'est pas nécessaire."
                )
            raise NotImplementedError(
                f"{feature} n'est pas disponible avec engine={self.engine!r} "
                f"(supporté par: {', '.join(supported)}).{hint}"
            )

    def _add_tiles(self, tiles, name=None, attr=None, base=False, target=None, **kwargs):
        target = target or self.map
        spec = _basemaps.resolve(tiles, self._carto_key)
        if spec:
            self._folium.TileLayer(tiles=spec["url"], attr=attr or spec["attr"], name=name or spec["label"],
                                   max_zoom=spec["max_zoom"], overlay=not base, control=True,
                                   subdomains="abc", **kwargs).add_to(target)
        else:
            self._folium.TileLayer(tiles=tiles, name=name or str(tiles)[:40], attr=attr or "",
                                   overlay=not base, **kwargs).add_to(target)

    def _note(self, *texts):
        for t in texts:
            if isinstance(t, str) and t.strip():
                self._texts.add(t)

    def _fit(self, gdf_wgs84):
        if self._auto_fit and not self._fitted and self.engine == "folium" and len(gdf_wgs84):
            self.fit_bounds(gdf_wgs84)
            self._fitted = True

    # ------------------------------------------------------------------ #
    # Vector data                                                        #
    # ------------------------------------------------------------------ #

    def add_layer(self, gdf, column=None, cmap=None, scheme=None, k=5, categorical=None,
                  color=None, weight=None, opacity=None, fill_opacity=None,
                  radius=None, size=None, size_range=(4, 22),
                  style_function=None, tooltip_columns=None, popup_columns=None,
                  aliases=None, name=None, legend=True, legend_title=None,
                  legend_position="bottomright", **kwargs):
        """
        Adds a GeoDataFrame as a vector layer.

        Parameters:
        -----------
        gdf : gpd.GeoDataFrame
            Geographic data (reprojected to WGS 84 if needed).
        column : str, optional
            Column that colours the features. Numeric: a continuous colour
            ramp, or classes with ``scheme``. Text, category or ``categorical=True``:
            one colour per value, with a legend.
        cmap : str, list or dict, optional
            matplotlib/ColorBrewer colormap name ("YlOrRd", "viridis", "Set2"...), a
            list of colours, or for categories a ``{value: colour}`` dict.
        scheme : str or list, optional
            "quantiles", "equal" or "jenks" (natural breaks), or a list of
            thresholds. ``k`` sets the number of classes.
        color, weight, opacity, fill_opacity : optional
            Simple style without a ``style_function``: outline (or line) colour and
            width, outline and fill opacity. ``color`` alone also fills polygons.
        radius : float, optional
            Points drawn as circles of this radius (px), instead of pins.
        size : str, optional
            Proportional circles: numeric column whose values set the circle areas,
            between ``size_range`` radii (px).
        tooltip_columns, popup_columns : list, optional
            Columns shown on hover / click, numbers formatted for the reader's locale.
        aliases : dict, optional
            Labels shown for the columns, e.g. ``{"pop": "Population"}``.
        legend, legend_title, legend_position :
            Legend of the colours (and sizes), its title and corner.
        **kwargs :
            lonboard: forwarded to the deck.gl layer. kepler.gl: forwarded to `add_data()`.
        """
        gdf_wgs84 = _jsonable(_to_wgs84(gdf))
        if column is not None and column not in gdf_wgs84.columns:
            raise ValueError(f"Colonne {column!r} absente ; colonnes : {', '.join(map(str, gdf_wgs84.columns))}")
        if size is not None and size not in gdf_wgs84.columns:
            raise ValueError(f"Colonne {size!r} absente pour size")
        if self.engine == "folium":
            self._replay.append(dict(gdf=gdf, column=column, cmap=cmap, scheme=scheme, k=k, categorical=categorical,
                                     color=color, weight=weight, opacity=opacity, fill_opacity=fill_opacity,
                                     radius=radius, size=size, size_range=size_range, style_function=style_function,
                                     tooltip_columns=tooltip_columns, popup_columns=popup_columns, aliases=aliases,
                                     name=name, legend=False))
            self._add_layer_folium(gdf_wgs84, column, cmap, scheme, k, categorical, color, weight, opacity,
                                   fill_opacity, radius, size, size_range, style_function, tooltip_columns,
                                   popup_columns, aliases, name, legend, legend_title, legend_position)
            self._fit(gdf_wgs84)
            return self
        if self.engine == "lonboard":
            return self._add_layer_lonboard(gdf_wgs84, column, cmap, scheme, k, categorical, color, name, **kwargs)
        if self.engine == "kepler.gl":
            if column or scheme:
                warnings.warn("kepler.gl choisit les couleurs dans son interface : column/scheme sont ignorés.",
                              UserWarning, stacklevel=2)
            self.map.add_data(data=gdf_wgs84, name=name or "layer")
            return self

    def _feature_colors(self, gdf, column, cmap, scheme, k, categorical):
        """Colour of each feature, and the legend items [(label, colour)] and type."""
        s = gdf[column]
        if categorical or not _is_numeric(s):
            cmapping = category_colors(s.tolist(), cmap)
            cols = s.map(lambda v: cmapping.get(v, NO_DATA))
            items = [(str(c), col) for c, col in cmapping.items()]
            return cols, items, "categories", None
        if scheme is not None:
            edges = class_breaks(s, scheme, k)
            pal = colors(cmap or "YlOrRd", len(edges) - 1)
            idx = s.map(lambda v: class_index(v, edges))
            cols = idx.map(lambda i: NO_DATA if i is None or (isinstance(i, float) and math.isnan(i)) else pal[int(i)])
            items = list(zip(class_labels(edges, self.legend_lang), pal))
            return cols, items, "classes", None
        import branca.colormap as bcm

        vmin, vmax = float(np.nanmin(s)), float(np.nanmax(s))
        cm = bcm.LinearColormap(colors(cmap or "YlOrRd", 9), vmin=vmin, vmax=vmax if vmax > vmin else vmin + 1)
        cols = s.map(lambda v: NO_DATA if v is None or (isinstance(v, float) and math.isnan(v)) else cm(v)[:7])
        return cols, [], "continuous", cm

    def _add_layer_folium(self, gdf, column, cmap, scheme, k, categorical, color, weight, opacity,
                          fill_opacity, radius, size, size_range, style_function, tooltip_columns,
                          popup_columns, aliases, name, legend, legend_title, legend_position, target=None):
        target = target or self.map
        gdf = gdf.copy()
        geom_types = set(gdf.geometry.geom_type.dropna())
        is_points = bool(geom_types) and geom_types <= {"Point", "MultiPoint"}
        is_lines = bool(geom_types) and geom_types <= {"LineString", "MultiLineString"}
        cm = None
        items, kind = [], None
        if column:
            gdf[_COLOR], items, kind, cm = self._feature_colors(gdf, column, cmap, scheme, k, categorical)
            if gdf[column].isna().any() and kind != "continuous":
                items.append((LEGEND_TEXT.get(self.legend_lang, LEGEND_TEXT["fr"])["nodata"], NO_DATA))
        base_color = color or ("#2b6cb0" if (is_lines or is_points) else "#4562B2")
        if size:
            v = pd.to_numeric(gdf[size], errors="coerce")
            vmax = float(np.nanmax(v)) if v.notna().any() else 1.0
            r0, r1 = size_range
            gdf[_RADIUS] = v.map(lambda x: r0 if not np.isfinite(x) or vmax <= 0 else
                                 max(r0, r1 * math.sqrt(max(x, 0) / vmax)))
            gdf = gdf.sort_values(_RADIUS, ascending=False)  # small circles on top
            is_points = True
        has_color, has_radius = _COLOR in gdf, _RADIUS in gdf

        def _style(feature):
            p = feature["properties"]
            fill = p.get(_COLOR) if has_color else base_color
            st = {"color": color or ("#ffffff" if has_color and not is_lines else base_color),
                  "weight": weight if weight is not None else (2.5 if is_lines else 1),
                  "opacity": opacity if opacity is not None else 0.9,
                  "fillColor": fill,
                  "fillOpacity": fill_opacity if fill_opacity is not None else (0.85 if is_points else 0.72)}
            if is_lines and has_color:
                st["color"] = fill
            if has_radius:
                st["radius"] = p.get(_RADIUS, size_range[0])
            return st

        marker = None
        if is_points and (radius or has_color or has_radius or color):
            marker = self._folium.CircleMarker(radius=radius or 6, fill=True)
        fields_hidden = {_COLOR, _RADIUS}
        layer = self._folium.GeoJson(
            gdf.__geo_interface__,
            style_function=style_function or _style,
            highlight_function=lambda f: {"weight": 3, "color": "#1B1F4B"},
            name=name or column or "layer",
            marker=marker,
        )
        aliases = aliases or {}
        if tooltip_columns:
            fields = [c for c in tooltip_columns if c not in fields_hidden]
            layer.add_child(self._folium.GeoJsonTooltip(fields=fields, aliases=[aliases.get(c, c) for c in fields],
                                                        localize=True, sticky=True))
            self._note(*[aliases.get(c, c) for c in fields])
        if popup_columns:
            fields = [c for c in popup_columns if c not in fields_hidden]
            layer.add_child(self._folium.GeoJsonPopup(fields=fields, aliases=[aliases.get(c, c) for c in fields],
                                                      localize=True))
            self._note(*[aliases.get(c, c) for c in fields])
        layer.add_to(target)
        self._note(name or column)
        if legend and column:
            title = legend_title or aliases.get(column, column)
            if kind == "continuous":
                cm.caption = title
                cm.add_to(target)
                self._note(title)
            else:
                self.add_legend(items, title=title, position=legend_position, target=target)
        if legend and size:
            v = pd.to_numeric(gdf[size], errors="coerce").dropna()
            if len(v):
                vals = [float(v.max()), float(v.max()) / 4, float(v.max()) / 16]
                rmax = size_range[1]
                circles = [(fmt(x, self.legend_lang), max(size_range[0], rmax * math.sqrt(x / vals[0]))) for x in vals]
                self._size_legend(circles, legend_title if (legend_title and not column) else aliases.get(size, size),
                                  "bottomleft" if legend_position == "bottomright" else legend_position, target)
        return self

    def _add_layer_lonboard(self, gdf_wgs84, column, cmap, scheme, k, categorical, color, name, **kwargs):
        lb = self._lonboard
        geom = set(gdf_wgs84.geometry.geom_type.dropna())
        if column:
            cols, _, _, cm = self._feature_colors(gdf_wgs84, column, cmap, scheme, k, categorical)
            rgba = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] + [220] for c in cols], dtype=np.uint8)
            if geom <= {"Point", "MultiPoint"}:
                layer = lb.ScatterplotLayer.from_geopandas(gdf_wgs84, get_fill_color=rgba, radius_min_pixels=3, **kwargs)
            elif geom <= {"LineString", "MultiLineString"}:
                layer = lb.PathLayer.from_geopandas(gdf_wgs84, get_color=rgba, width_min_pixels=1.5, **kwargs)
            else:
                layer = lb.PolygonLayer.from_geopandas(gdf_wgs84, get_fill_color=rgba, get_line_color=[255, 255, 255, 200],
                                                       line_width_min_pixels=0.5, **kwargs)
            self.map.add_layer(layer)
            return self
        # lonboard.viz() auto-picks a layer type (scatterplot/path/polygon)
        # from the geometry type and returns a full Map; only its layers
        # are reused so repeated add_layer() calls accumulate.
        built = lb.viz(gdf_wgs84, **kwargs)
        new_layers = list(built.layers) if hasattr(built, "layers") else [built]
        self.map.add_layer(new_layers)
        return self

    def add_geojson(self, data, name=None, style=None,
                    tooltip_columns=None, popup_columns=None, **kwargs):
        """
        Adds raw GeoJSON: a dict, a path to a .geojson file, or a GeoDataFrame.
        """
        if self.engine == "folium":
            if hasattr(data, "geometry"):
                data = _jsonable(_to_wgs84(data)).__geo_interface__
            layer = self._folium.GeoJson(data, style_function=style, name=name, **kwargs)
            if tooltip_columns:
                layer.add_child(self._folium.GeoJsonTooltip(fields=tooltip_columns, localize=True))
            if popup_columns:
                layer.add_child(self._folium.GeoJsonPopup(fields=popup_columns, localize=True))
            layer.add_to(self.map)
            return self

        if hasattr(data, "geometry"):
            gdf = data
        else:
            raw = data if isinstance(data, dict) else json.load(open(data))
            gdf = gpd.GeoDataFrame.from_features(raw["features"], crs="EPSG:4326")
        return self.add_layer(gdf, name=name)

    def add_marker(self, location, popup=None, tooltip=None, icon=None):
        """
        Adds a single marker (folium only).

        Parameters:
        -----------
        location : tuple
            (latitude, longitude)
        popup, tooltip : str, optional
        icon : folium.Icon, optional
        """
        self._require_engine("add_marker", "folium")
        self._folium.Marker(
            location=location, popup=popup, tooltip=tooltip, icon=icon,
        ).add_to(self.map)
        self._note(popup, tooltip)
        return self

    def add_cluster(self, gdf, popup_columns=None, tooltip_columns=None, name=None):
        """Adds points as a clustered marker layer (folium only)."""
        self._require_engine("add_cluster", "folium")
        plugins = _require("folium.plugins")
        gdf_wgs84 = _to_wgs84(gdf)
        cluster = plugins.MarkerCluster(name=name)
        for _, row in gdf_wgs84.iterrows():
            pt = row.geometry if row.geometry.geom_type == "Point" else row.geometry.centroid
            popup = ("<br>".join(f"<b>{_html.escape(str(c))}</b> : {_html.escape(fmt(row[c], self.legend_lang))}"
                                 for c in popup_columns) if popup_columns else None)
            tooltip = ", ".join(str(row[c]) for c in tooltip_columns) if tooltip_columns else None
            self._folium.Marker(location=(pt.y, pt.x), popup=popup, tooltip=tooltip).add_to(cluster)
        cluster.add_to(self.map)
        self._fit(gdf_wgs84)
        return self

    def add_heatmap(self, data, weight_column=None, radius=15, blur=15,
                    name=None, **kwargs):
        """
        Adds a heatmap layer (folium only).

        Parameters:
        -----------
        data : GeoDataFrame of points, or a list of [lat, lon] / [lat, lon, weight].
        weight_column : str, optional
            Column used to weight each point (GeoDataFrame input only).
        """
        self._require_engine("add_heatmap", "folium")
        plugins = _require("folium.plugins")
        points = self._to_lat_lon_weight(data, weight_column)
        plugins.HeatMap(points, radius=radius, blur=blur, name=name, **kwargs).add_to(self.map)
        if hasattr(data, "geometry"):
            self._fit(_to_wgs84(data))
        return self

    @staticmethod
    def _to_lat_lon_weight(data, weight_column=None):
        if hasattr(data, "geometry"):
            gdf = _to_wgs84(data)
            coords = gdf.geometry.apply(
                lambda g: (g.y, g.x) if g.geom_type == "Point" else (g.centroid.y, g.centroid.x)
            )
            if weight_column and weight_column in gdf.columns:
                return [[c[0], c[1], w] for c, w in zip(coords, gdf[weight_column])]
            return [[c[0], c[1]] for c in coords]
        return list(data)

    # ------------------------------------------------------------------ #
    # Basemaps                                                           #
    # ------------------------------------------------------------------ #

    def add_basemap(self, tiles, name=None, attr=None, **kwargs):
        """
        Adds an extra base layer, switchable with ``add_layer_control()``.

        folium: a name of the catalogue ("osm", "opentopomap", "esri-imagery",
        "esri-topo", "esri-gray", "esri-street"), a CARTO style with ``carto_key``,
        any tile name accepted by ``folium.TileLayer``, or a raw XYZ URL.
        lonboard: "positron", "liberty" or "bright" (OpenFreeMap, no key), a
        MapLibre style URL, or a CARTO style with ``carto_key``.
        """
        if self.engine == "folium":
            self._add_tiles(tiles, name=name, attr=attr, base=True, **kwargs)
            return self
        if self.engine == "lonboard":
            basemap_module = _require("lonboard.basemap")
            self.map.basemap = basemap_module.MaplibreBasemap(style=_basemaps.lonboard_style(tiles, self._carto_key))
            return self
        self._require_engine("add_basemap", "folium")

    @staticmethod
    def basemaps():
        """Table of the basemaps that need no key (name, label, attribution)."""
        return pd.DataFrame([{"name": k, "label": v["label"], "attribution": v["attr"]}
                             for k, v in _basemaps.BASEMAPS.items()])

    def add_xyz(self, url_template, name=None, attr=""):
        """Adds a raw XYZ tile layer ('.../{z}/{x}/{y}.png') as an overlay. Folium only."""
        self._require_engine("add_xyz", "folium")
        self._folium.TileLayer(tiles=url_template, name=name or "XYZ", attr=attr, overlay=True).add_to(self.map)
        return self

    def add_wms(self, url, layers, name=None, fmt="image/png",
                transparent=True, version="1.1.1", attr="", **kwargs):
        """Adds a WMS layer. Folium only."""
        self._require_engine("add_wms", "folium")
        self._folium.raster_layers.WmsTileLayer(
            url=url, layers=layers, fmt=fmt, transparent=transparent,
            version=version, attr=attr, name=name, **kwargs,
        ).add_to(self.map)
        return self

    # ------------------------------------------------------------------ #
    # Raster / imagery                                                   #
    # ------------------------------------------------------------------ #

    def _read_raster_for_overlay(self, source, bands=None, cmap=None, vmin=None, vmax=None,
                                 max_size=1024, colormap=None, resampling=None):
        """
        Reads a raster (local path, URL or RasterTools), reprojects a decimated copy
        to Web Mercator (EPSG:3857, the grid Leaflet draws on, so that the image
        lines up with the basemap) and renders it as an RGBA PNG.

        Returns (PNG bytes, [[south, west], [north, east]] in WGS84).
        """
        import rasterio
        from PIL import Image
        from rasterio.enums import Resampling
        from rasterio.warp import calculate_default_transform, reproject, transform_bounds

        from ..processing.raster import RasterTools

        tmp_path = None
        if isinstance(source, RasterTools):
            path = source.path
            if path is None:
                path = tmp_path = source._write_tmp()
        else:
            path = source
        try:
            with rasterio.open(path) as src:
                idx = [b + 1 for b in bands] if bands else ([1, 2, 3] if src.count >= 3 and not cmap and not colormap
                                                              else [1])
                dst_crs = "EPSG:3857"
                t, w, h = calculate_default_transform(src.crs, dst_crs, src.width, src.height, *src.bounds)
                scale = max(w, h) / max_size if max(w, h) > max_size else 1.0
                ow, oh = max(1, round(w / scale)), max(1, round(h / scale))
                dst_t = t @ rasterio.Affine.scale(w / ow, h / oh)
                categorical = colormap is not None or (src.dtypes[0].startswith(("uint", "int")) and len(idx) == 1
                                                       and not cmap and _has_colortable(src))
                rs = resampling or (Resampling.nearest if categorical else Resampling.bilinear)
                nodata = src.nodata
                out = np.full((len(idx), oh, ow), np.nan, dtype="float64")
                for k, b in enumerate(idx):
                    reproject(rasterio.band(src, b), out[k], src_transform=src.transform, src_crs=src.crs,
                              src_nodata=nodata, dst_transform=dst_t, dst_crs=dst_crs, dst_nodata=np.nan,
                              resampling=rs)
                table = src.colormap(1) if (categorical and colormap is None and _has_colortable(src)) else None
                west, south, east, north = transform_bounds(dst_crs, "EPSG:4326",
                                                            *rasterio.transform.array_bounds(oh, ow, dst_t))
        finally:
            if tmp_path:
                import os
                os.remove(tmp_path)

        valid = np.all(np.isfinite(out), axis=0)
        rgba = np.zeros((oh, ow, 4), dtype=np.uint8)
        if colormap is not None or table is not None:
            from matplotlib.colors import to_rgba

            lut = colormap if colormap is not None else {k: tuple(c[:3]) for k, c in table.items()}
            band = out[0]
            for value, col in lut.items():
                m = valid & (band == value)
                if not m.any():
                    continue
                c = to_rgba(col) if isinstance(col, str) else tuple(x / 255 for x in col[:3]) + (1.0,)
                rgba[m] = [round(c[0] * 255), round(c[1] * 255), round(c[2] * 255), 255]
        elif len(idx) >= 3:
            for k in range(3):
                b = out[k]
                lo = vmin if vmin is not None else np.nanpercentile(b[valid], 2) if valid.any() else 0
                hi = vmax if vmax is not None else np.nanpercentile(b[valid], 98) if valid.any() else 1
                rgba[..., k] = np.clip((np.nan_to_num(b) - lo) / max(hi - lo, 1e-12) * 255, 0, 255).astype(np.uint8)
            rgba[..., 3] = np.where(valid, 255, 0)
        else:
            import matplotlib

            b = out[0]
            lo = vmin if vmin is not None else (float(np.nanmin(b[valid])) if valid.any() else 0.0)
            hi = vmax if vmax is not None else (float(np.nanmax(b[valid])) if valid.any() else 1.0)
            norm = np.clip((np.nan_to_num(b) - lo) / max(hi - lo, 1e-12), 0, 1)
            if cmap:
                try:
                    cm = matplotlib.colormaps[cmap]
                except KeyError as e:
                    raise ValueError(f"cmap {cmap!r} inconnue (noms matplotlib : terrain, viridis, Greens...)") from e
                rgba[:] = (cm(norm) * 255).astype(np.uint8)
            else:
                g = (norm * 255).astype(np.uint8)
                rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = g
            rgba[..., 3] = np.where(valid, 255, 0)
        buf = io.BytesIO()
        Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)
        return buf.getvalue(), [[south, west], [north, east]]

    def add_raster(self, source, bands=None, cmap=None, vmin=None, vmax=None,
                   opacity=1.0, name=None, max_size=1024, colormap=None, legend=None,
                   legend_title=None, colorbar=None):
        """
        Adds a raster as an image overlay (folium only), reprojected to Web Mercator.

        Parameters:
        -----------
        source : str or RasterTools
            Path or URL of a raster (Cloud-Optimized GeoTIFF read in place), or a
            RasterTools instance.
        bands : list of int, optional
            0-based band indices to render (1 band -> grayscale/colormap, 3 -> RGB).
        cmap : str, optional
            matplotlib colormap applied to a single band (e.g. "terrain", "viridis").
        colormap : dict, optional
            Colour of each value of a categorical raster, e.g. ``{10: "#006400"}``.
            The raster's own colour table is used when it has one.
        vmin, vmax : float, optional
            Value range used to stretch the data before display.
        max_size : int
            Longest side (px) of the image shown.
        legend : dict, optional
            ``{label: colour}`` legend added with the layer.
        colorbar : str, optional
            Caption of a colour bar for a single band with ``cmap`` (from vmin to vmax).
        """
        self._require_engine("add_raster", "folium")
        png_bytes, bounds = self._read_raster_for_overlay(
            source, bands=bands, cmap=cmap, vmin=vmin, vmax=vmax, max_size=max_size, colormap=colormap,
        )
        url = "data:image/png;base64," + base64.b64encode(png_bytes).decode()
        self._folium.raster_layers.ImageOverlay(
            image=url, bounds=bounds, opacity=opacity, name=name or "raster", interactive=False,
        ).add_to(self.map)
        self._note(name)
        if legend:
            self.add_legend(legend, title=legend_title)
        if colorbar and cmap and vmin is not None and vmax is not None:
            self.add_colorbar(vmin, vmax, cmap=cmap, caption=colorbar)
        if self._auto_fit and not self._fitted:
            self.map.fit_bounds(bounds)
            self._fitted = True
        return self

    def add_cog(self, url, bands=None, cmap=None, vmin=None, vmax=None,
                opacity=1.0, name=None, max_size=1024, **kwargs):
        """
        Adds a (local or remote) Cloud-Optimized GeoTIFF as a decimated overlay
        (folium only): only the overview needed for ``max_size`` is read.

        Example:
            wm.add_cog("https://.../landcover.tif", cmap="terrain")
        """
        return self.add_raster(url, bands=bands, cmap=cmap, vmin=vmin, vmax=vmax,
                               opacity=opacity, name=name, max_size=max_size, **kwargs)

    def add_landcover(self, lc, area, year, opacity=0.85, name=None, legend=True, resolution=None,
                      max_size=1400, legend_position="bottomright"):
        """
        Adds a land cover map of ``cartograpy.LandCover`` with its official colours
        and a legend of the classes present (folium only).

        Parameters:
        -----------
        lc : LandCover
            e.g. ``cp.LandCover("esri", lang="fr")``.
        area : bbox, GeoDataFrame, file path or country code
            Area of interest, as for ``LandCover.download``.
        year : int
        """
        import os
        import tempfile

        self._require_engine("add_landcover", "folium")
        tmp = tempfile.NamedTemporaryFile(suffix=".tif", delete=False)
        tmp.close()
        try:
            kw = {"resolution": resolution} if resolution else {}
            lc.download(area, year, path=tmp.name, **kw)
            classes = {c.value: c.color for c in lc._classes}
            import rasterio

            with rasterio.open(tmp.name) as src:
                data = src.read(1, masked=True)
                present = set(np.unique(data.compressed()).tolist())
            title = name or f"{lc._source.title} {year}"
            self.add_raster(tmp.name, colormap=classes, opacity=opacity, name=title, max_size=max_size)
            if legend:
                items = [(c.name, c.color) for c in lc._classes if c.value in present]
                self.add_legend(items, title=title, position=legend_position)
        finally:
            os.remove(tmp.name)
        return self

    # ------------------------------------------------------------------ #
    # Legend / colorbar / controls                                       #
    # ------------------------------------------------------------------ #

    def add_legend(self, items, title=None, position="bottomright", target=None):
        """
        Adds a colour-swatch legend inside the map (folium only).

        Parameters:
        -----------
        items : dict {label: color} or list of (label, color) tuples.
        title : str, optional
        position : str
            "bottomright", "bottomleft", "topright", or "topleft".
        """
        self._require_engine("add_legend", "folium")
        if isinstance(items, dict):
            items = list(items.items())
        rows = "".join(
            f'<div class="cp-row"><span class="cp-sw" style="background:{_html.escape(str(color))}"></span>'
            f'<span>{_html.escape(str(label))}</span></div>' for label, color in items
        )
        self._note(title, *[str(lbl) for lbl, _ in items])
        head = f'<div class="cp-title">{_html.escape(title)}</div>' if title else ""
        self._legend_control(head + rows, position, target)
        return self

    def _size_legend(self, circles, title, position, target=None):
        rmax = max(r for _, r in circles)
        svg = "".join(
            f'<circle cx="{rmax + 1}" cy="{2 * rmax + 1 - r}" r="{r}" fill="none" stroke="#475569"/>'
            f'<line x1="{rmax + 1}" x2="{2 * rmax + 12}" y1="{2 * rmax + 1 - 2 * r}" y2="{2 * rmax + 1 - 2 * r}" '
            f'stroke="#94a3b8" stroke-dasharray="2 2"/>'
            f'<text x="{2 * rmax + 15}" y="{2 * rmax + 5 - 2 * r}" font-size="11" fill="#334155">{_html.escape(lbl)}</text>'
            for lbl, r in circles)
        w = 2 * rmax + 80
        head = f'<div class="cp-title">{_html.escape(str(title))}</div>' if title else ""
        self._note(title)
        self._legend_control(f'{head}<svg width="{w}" height="{2 * rmax + 4}">{svg}</svg>', position, target)

    def _legend_control(self, inner, position, target=None):
        from branca.element import MacroElement, Template

        target = target or self.map
        if position not in ("bottomright", "bottomleft", "topright", "topleft"):
            position = "bottomright"
        content = json.dumps(inner, ensure_ascii=False)
        tpl = (
            "{% macro header(this, kwargs) %}<style>"
            ".cp-legend{background:rgba(255,255,255,.94);padding:8px 11px;border-radius:10px;"
            "box-shadow:0 2px 10px rgba(15,23,42,.18);font:12px/1.45 system-ui,sans-serif;color:#1e293b;max-width:260px}"
            ".cp-legend .cp-title{font-weight:600;margin-bottom:4px}.cp-legend .cp-row{display:flex;align-items:center;gap:7px}"
            ".cp-legend .cp-sw{width:14px;height:11px;border-radius:2px;flex:none;border:1px solid rgba(0,0,0,.15)}"
            "</style>{% endmacro %}"
            "{% macro script(this, kwargs) %}(function(){var c=L.control({position:'" + position + "'});"
            "c.onAdd=function(){var d=L.DomUtil.create('div','cp-legend');d.innerHTML=" + content
            + ";L.DomEvent.disableClickPropagation(d);return d;};c.addTo({{this._parent.get_name()}});})();"
            "{% endmacro %}"
        )
        macro = MacroElement()
        macro._template = Template(tpl)
        target.add_child(macro)

    def add_colorbar(self, vmin, vmax, cmap="YlOrRd", caption=None):
        """Adds a continuous colorbar legend (folium only)."""
        self._require_engine("add_colorbar", "folium")
        import branca.colormap as bcm

        colormap = bcm.LinearColormap(colors(cmap, 9), vmin=vmin, vmax=vmax)
        if caption:
            colormap.caption = caption
            self._note(caption)
        colormap.add_to(self.map)
        return self

    def add_layer_control(self, collapsed=True):
        """Adds a layer control (folium only)."""
        self._require_engine("add_layer_control", "folium")
        self._folium.LayerControl(collapsed=collapsed).add_to(self.map)
        return self

    def add_measure_control(self, **kwargs):
        """Adds a distance/area measurement tool (folium only)."""
        self._require_engine("add_measure_control", "folium")
        plugins = _require("folium.plugins")
        kwargs.setdefault("primary_length_unit", "kilometers")
        kwargs.setdefault("primary_area_unit", "hectares")
        plugins.MeasureControl(**kwargs).add_to(self.map)
        return self

    def add_draw_control(self, **kwargs):
        """Adds free-hand drawing/editing tools (folium only)."""
        self._require_engine("add_draw_control", "folium")
        plugins = _require("folium.plugins")
        plugins.Draw(**kwargs).add_to(self.map)
        return self

    def add_fullscreen(self, **kwargs):
        """Adds a fullscreen toggle button (folium only)."""
        self._require_engine("add_fullscreen", "folium")
        plugins = _require("folium.plugins")
        plugins.Fullscreen(**kwargs).add_to(self.map)
        return self

    def add_minimap(self, tiles="osm", position="bottomleft", **kwargs):
        """Adds an overview map in a corner (folium only)."""
        self._require_engine("add_minimap", "folium")
        plugins = _require("folium.plugins")
        spec = _basemaps.resolve(tiles, self._carto_key)
        layer = self._folium.TileLayer(tiles=spec["url"], attr=spec["attr"]) if spec else tiles
        plugins.MiniMap(tile_layer=layer, position=position, toggle_display=True, **kwargs).add_to(self.map)
        return self

    def add_mouse_position(self, position="bottomleft", digits=4):
        """Shows the latitude and longitude under the cursor (folium only)."""
        self._require_engine("add_mouse_position", "folium")
        plugins = _require("folium.plugins")
        fmt_js = f"function(n) {{return L.Util.formatNum(n, {int(digits)});}}"
        plugins.MousePosition(position=position, separator=" · ", prefix="", num_digits=digits,
                              lat_formatter=fmt_js, lng_formatter=fmt_js).add_to(self.map)
        return self

    def add_search(self, position="topleft", placeholder=None, **kwargs):
        """Adds a place search box (Nominatim, OpenStreetMap; folium only)."""
        self._require_engine("add_search", "folium")
        plugins = _require("folium.plugins")
        options = {"placeholder": placeholder or {"en": "Search a place…", "es": "Buscar un lugar…",
                                                  "pt": "Procurar um lugar…", "ar": "ابحث عن مكان…"}.get(
                                                      self._lang or self.legend_lang, "Chercher un lieu…")}
        plugins.Geocoder(position=position, collapsed=True, add_marker=True, **options, **kwargs).add_to(self.map)
        return self

    def add_locate(self, position="topleft", **kwargs):
        """Adds a button that centres the map on the reader's position (folium only)."""
        self._require_engine("add_locate", "folium")
        plugins = _require("folium.plugins")
        plugins.LocateControl(position=position, **kwargs).add_to(self.map)
        return self

    def add_controls(self, *names):
        """Adds several controls at once: "fullscreen", "minimap", "mouse", "search",
        "locate", "measure", "layers". Without names: all of them."""
        allc = ("fullscreen", "search", "locate", "measure", "minimap", "mouse", "layers")
        unknown = set(names) - set(allc)
        if unknown:
            raise ValueError(f"contrôles inconnus : {sorted(unknown)} ; choisissez parmi {allc}")
        actions = {"fullscreen": self.add_fullscreen, "search": self.add_search, "locate": self.add_locate,
                   "measure": self.add_measure_control, "minimap": self.add_minimap,
                   "mouse": self.add_mouse_position, "layers": self.add_layer_control}
        for n in (names or allc):
            actions[n]()
        return self

    # ------------------------------------------------------------------ #
    # Translation                                                        #
    # ------------------------------------------------------------------ #

    def translate(self, lang="en", extra=None, from_="builtin"):
        """
        Translates the texts added to the map (legend titles and labels, layer names,
        tooltip labels, colour bar captions) into ``lang`` when the map is saved or
        shown, with the same dictionary as ``Map.translate``.

        Parameters:
        -----------
        lang : str
            "fr" (original), "en", "es", "pt" or "ar".
        extra : dict, optional
            Exact or phrase translations that take priority, e.g. ``{"Densité": "Density"}``.
        from_ : str
            "builtin" (offline dictionary) or "online" (translation service, needs network).
        """
        from .. import translations

        if lang not in translations.LANGS:
            raise ValueError(f"lang doit être parmi {translations.LANGS}")
        self._lang, self._lang_extra, self._lang_source = (None if lang == "fr" else lang), dict(extra or {}), from_
        self.legend_lang = lang
        return self

    def _translated(self, text: str) -> str:
        from .. import translations

        if not self._lang:
            return text
        if text in self._lang_extra:
            return self._lang_extra[text]
        out = text
        for k, v in sorted(self._lang_extra.items(), key=lambda kv: -len(kv[0])):
            out = out.replace(k, v)
        if self._lang_source == "online" and out == text:
            try:
                return translations.online(text, self._lang)
            except Exception:  # offline: keep the dictionary result
                pass
        return translations.builtin(out, self._lang)

    def _apply_translation(self, html_text: str) -> str:
        if not self._lang:
            return html_text
        for t in sorted(self._texts, key=len, reverse=True):
            tr = self._translated(t)
            if tr == t:
                continue
            for a, b in ((json.dumps(t)[1:-1], json.dumps(tr)[1:-1]), (_html.escape(t), _html.escape(tr)),
                         (json.dumps(t, ensure_ascii=False)[1:-1], json.dumps(tr, ensure_ascii=False)[1:-1])):
                html_text = html_text.replace(f'"{a}"', f'"{b}"').replace(f">{a}<", f">{b}<")
        if self._lang == "ar":
            html_text = html_text.replace("<html>", '<html lang="ar">', 1)
        return html_text

    # ------------------------------------------------------------------ #
    # Views                                                              #
    # ------------------------------------------------------------------ #

    def fit_bounds(self, gdf):
        """Fits the zoom to a GeoDataFrame's bounds."""
        gdf_wgs84 = _to_wgs84(gdf)
        bounds = gdf_wgs84.total_bounds  # minx, miny, maxx, maxy
        if self.engine == "folium":
            self.map.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]])
            self._fitted = True
            return self
        self._require_engine("fit_bounds", "folium")

    def split(self, left, right, left_name=None, right_name=None,
              column=None, cmap="YlOrRd", layout="horizontal", **layer_kwargs):
        """
        Replaces this map with a side-by-side comparison of two layers
        (folium only): `folium.plugins.DualMap`. Vector layers added before with
        ``add_layer`` are drawn on both sides.

        Parameters:
        -----------
        left, right : GeoDataFrame
            Layers shown on each side.
        left_name, right_name : str, optional
        column : str, optional
            Column used for colouring on both sides (same classes on both).
        layout : str
            "horizontal" or "vertical".
        """
        self._require_engine("split", "folium")
        plugins = _require("folium.plugins")
        dual = plugins.DualMap(
            location=self._init_kwargs["location"],
            zoom_start=self._init_kwargs["zoom_start"],
            layout=layout,
            tiles=None,
        )
        for m in (dual.m1, dual.m2):
            self._add_tiles(self._init_kwargs["tiles"], base=True, target=m)
        scheme = layer_kwargs.pop("scheme", None)
        k = layer_kwargs.pop("k", 5)
        if column and scheme is not None and not isinstance(scheme, (list, tuple)):
            both = pd.concat([pd.Series(left[column]), pd.Series(right[column])])
            scheme = class_breaks(both, scheme, k)[1:-1]  # same thresholds on both sides
        for gdf, side_name, m in ((left, left_name, dual.m1), (right, right_name, dual.m2)):
            for prev in self._replay:
                p = dict(prev)
                g = _jsonable(_to_wgs84(p.pop("gdf")))
                self._add_layer_folium(g, p["column"], p["cmap"], p["scheme"], p["k"], p["categorical"], p["color"],
                                       p["weight"], p["opacity"], p["fill_opacity"], p["radius"], p["size"],
                                       p["size_range"], p["style_function"], p["tooltip_columns"],
                                       p["popup_columns"], p["aliases"], p["name"], False, None, "bottomright",
                                       target=m)
            g = _jsonable(_to_wgs84(gdf))
            self._add_layer_folium(g, column, cmap, scheme, k, None, layer_kwargs.get("color"), None, None, None,
                                   None, None, (4, 22), None, layer_kwargs.get("tooltip_columns"), None,
                                   layer_kwargs.get("aliases"), side_name, bool(column), None, "bottomright",
                                   target=m)
        allb = pd.concat([_to_wgs84(left).geometry, _to_wgs84(right).geometry]).total_bounds
        if self._auto_fit:
            dual.m1.fit_bounds([[allb[1], allb[0]], [allb[3], allb[2]]])
        self.map = dual
        return self

    def time_slider(self, gdf, time_column="date", style_columns=None,
                    period="P1D", duration=None, transition_time=200,
                    auto_play=True, loop=True):
        """
        Adds a time-animated layer (folium only): one row per
        (feature, timestamp).

        Parameters:
        -----------
        gdf : GeoDataFrame
            One row per feature per date; `time_column` holds a
            datetime-like value.
        time_column : str
        style_columns : list of str, optional
            Columns copied into each feature's 'style' (e.g. color, radius).
        period, duration : str
            ISO 8601 durations (see `folium.plugins.TimestampedGeoJson`).
        """
        self._require_engine("time_slider", "folium")
        plugins = _require("folium.plugins")
        gdf_wgs84 = _to_wgs84(gdf)
        features = []
        for _, row in gdf_wgs84.iterrows():
            iso = pd.Timestamp(row[time_column]).isoformat()
            props = {"times": [iso]}
            if style_columns:
                props["style"] = {c: row[c] for c in style_columns}
            features.append({
                "type": "Feature",
                "geometry": row.geometry.__geo_interface__,
                "properties": props,
            })
        fc = {"type": "FeatureCollection", "features": features}
        plugins.TimestampedGeoJson(
            fc, period=period, duration=duration,
            transition_time=transition_time, auto_play=auto_play, loop=loop,
        ).add_to(self.map)
        self._fit(gdf_wgs84)
        return self

    # ------------------------------------------------------------------ #
    # Output                                                             #
    # ------------------------------------------------------------------ #

    def show(self):
        """Returns the underlying map/widget object (auto-displayed in a notebook)."""
        if self.engine == "folium" and self._lang:
            from IPython.display import HTML  # noqa: F401  (available in notebooks)
            return _HTMLView(self.to_html())
        return self.map

    def to_html(self) -> str:
        """The map as a standalone HTML document (folium only)."""
        self._require_engine("to_html", "folium")
        return self._apply_translation(self.map.get_root().render())

    def save(self, filename="map.html"):
        """Saves the map to a standalone HTML file."""
        if self.engine == "folium":
            with open(filename, "w", encoding="utf-8") as f:
                f.write(self.to_html())
        elif self.engine == "lonboard":
            self.map.to_html(filename)
        elif self.engine == "kepler.gl":
            self.map.save_to_html(file_name=filename)
        return self

    def _repr_html_(self):
        if self.engine == "folium" and self._lang:
            return _HTMLView(self.to_html())._repr_html_()
        return self.map._repr_html_()


def _has_colortable(src) -> bool:
    try:
        return bool(src.colormap(1))
    except ValueError:
        return False


class _HTMLView:
    """Notebook view of a translated map (an iframe holding the rendered page)."""

    def __init__(self, page: str):
        self.page = page

    def _repr_html_(self):
        src = base64.b64encode(self.page.encode("utf-8")).decode()
        return (f'<iframe src="data:text/html;charset=utf-8;base64,{src}" style="width:100%;height:600px;border:0" '
                'loading="lazy"></iframe>')
