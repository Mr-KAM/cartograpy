"""Cartography of land cover: one map, or several panels sharing a legend."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, List, NamedTuple, Optional, Sequence, Tuple

import cartopy.crs as ccrs
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
from shapely.geometry.base import BaseGeometry

if TYPE_CHECKING:
    from ..mapper import Map
    from ..processing.raster import RasterTools
    from .landcover import LandCover

STRIP = 0.48  # inches kept under the area for the scale bar and the north arrow
UNCHANGED = "#e8e8e8"

TEXT = {
    "en": dict(title="Land cover", unchanged="Unchanged", became="Changed to", loss="Loss", gain="Gain",
               stable="Stable", other="Other", legend="Class"),
    "fr": dict(title="Occupation du sol", unchanged="Sans changement", became="Devenu", loss="Perte", gain="Gain",
               stable="Stable", other="Autre", legend="Classe"),
}


class Panel(NamedTuple):
    """Raster of color positions (-1: transparent) and its title."""

    positions: np.ndarray
    transform: Any
    title: str


def display_resolution(lc: "LandCover", geom: BaseGeometry, width_in: float, years: Sequence[int],
                       resolution: Optional[float]) -> float:
    """Pixel size (m) giving about 250 pixels per inch, never finer than the product."""
    native = lc._native(resolution, years)
    if resolution is not None:
        return resolution
    west, south, east, north = geom.bounds
    span = max((east - west) * math.cos(math.radians((south + north) / 2)), (north - south))
    return max(native, span * 111_320 / (width_in * 250))


def _nice(value: float) -> float:
    power = 10.0 ** math.floor(math.log10(value))
    return max(k for k in (1, 2, 5) if k * power <= value) * power


def _extent(geom: BaseGeometry, width: float) -> Tuple[List[float], float]:
    """Map extent [x0, x1, y0, y1], with room for the map elements, and the height in inches."""
    west, south, east, north = geom.bounds
    dx, dy = east - west, north - south
    if dy > 1.6 * dx:  # narrow area: a wider frame, not a very tall figure
        west, east = west - (dy / 1.6 - dx) / 2, east + (dy / 1.6 - dx) / 2
        dx = east - west
    x0, x1, y1 = west - 0.03 * dx, east + 0.03 * dx, north + 0.03 * dx
    per_inch = (x1 - x0) / width
    y0 = south - STRIP * per_inch
    return [x0, x1, y0, y1], (y1 - y0) / per_inch


def _draw(m: "Map", panel: Panel, colors: Sequence[str], geom: BaseGeometry, extent: List[float], width: float,
          lang: str, grid: bool, scale_bar: bool, north_arrow: bool, boundary: bool, fontsize: float,
          left_labels: bool = True, bottom_labels: bool = True, all_sides: bool = False) -> None:
    m.set_extent(extent)
    rows, cols = panel.positions.shape
    t = panel.transform
    shown = np.where(panel.positions < 0, np.nan, panel.positions).astype("float64")
    m.add_raster(raster_array=shown, extent=(t.c, t.c + cols * t.a, t.f + rows * t.e, t.f),
                 cmap=ListedColormap(list(colors)), alpha=1, vmin=-0.5, vmax=len(colors) - 0.5,
                 show_colorbar=False).set_interpolation("nearest")
    if boundary:
        m.add_polygons(gpd.GeoDataFrame(geometry=[geom], crs=4326), facecolor="none", edgecolor="#333333",
                       linewidth=0.5, alpha=1)
    if grid:
        ticks = MaxNLocator(nbins=4 if width > 3 else 3, steps=[1, 2, 2.5, 5, 10])
        x0, x1, y0, y1 = extent
        inside = [[v for v in ticks.tick_values(a, b) if a < v < b] for a, b in ((x0, x1), (y0, y1))]
        m.add_gridlines(top_right=all_sides, xlocs=inside[0], ylocs=inside[1], color="#666666",
                        linestyle=(0, (4, 3)), linewidth=0.35, alpha=0.6, fontsize=fontsize, lang=lang)
        gl = m.gridlines
        gl.left_labels, gl.bottom_labels = left_labels, bottom_labels
        gl.xpadding = gl.ypadding = 3
        gl.rotate_labels = False
        gl.ylabel_style = {"size": fontsize, "rotation": 90, "va": "center"}
    m.ax.spines["geo"].set(edgecolor="#888888", linewidth=0.6)
    km_wide = (extent[1] - extent[0]) * 111.32 * math.cos(math.radians(extent[2]))
    if scale_bar:
        length = _nice(km_wide / 3)
        units = "km"
        if length < 1:
            length, units = length * 1000, "m"
        height = extent[3] - extent[2]
        per_inch = (extent[1] - extent[0]) / width
        m.add_scale_bar(length=length, units=units, style="manual", linewidth=1.2, fontsize=fontsize,
                        location=(0.04, 0.09 * per_inch / height), pad=0.03 * per_inch,
                        label=f"{length:g} {units}")
    if north_arrow:
        label: Any = {"text": "N", "fontsize": fontsize - 1}
        m.add_north_arrow(style="simple", location="lower right", scale=0.15, rotation=0, label=label)


def _render(m: "Map") -> None:
    m._render(legend=False, auto_extent=False, tight_layout=False, smart_centering=False)


def _positions(lc: "LandCover", raster: "RasterTools") -> np.ndarray:
    return lc._positions()[raster.data[0]]


def single(lc: "LandCover", geom: BaseGeometry, raster: "RasterTools", year: int, title: Optional[str], grid: bool,
           scale_bar: bool, north_arrow: bool, legend: bool, boundary: bool, percent: bool, width: float,
           dpi: int) -> "Map":
    from ..mapper import Map

    extent, height = _extent(geom, width)
    left, top, side = 0.45, 0.5, 0.35
    names = [c.name for c in lc._classes]
    positions = _positions(lc, raster)
    counts = np.bincount(positions[positions >= 0], minlength=len(names))
    shown = [n for n, k in zip(names, counts) if k] or names
    room = 0.75 + 0.085 * (max(map(len, shown)) + (8 if percent else 0)) if legend else 0.0
    total = (left + width + side + room, height + top + 0.35)
    fig = plt.figure(figsize=total, dpi=dpi)
    ax = fig.add_axes((left / total[0], 0.35 / total[1], width / total[0], height / total[1]),
                      projection=ccrs.PlateCarree())
    m = Map(ax=ax, basemap=False, dpi=dpi)
    if title is None:
        title = f"{TEXT[lc.lang]['title']} {year} – {lc._source.title}"
    panel = Panel(positions, raster.profile["transform"], title)
    _draw(m, panel, [c.color for c in lc._classes], geom, extent, width, lc.lang, grid, scale_bar, north_arrow,
          boundary, 8, all_sides=True)
    m.title = title
    ax.set_title(title, fontsize=11, fontweight="bold", loc="left", pad=16 if grid else 6)
    if legend:
        handles = []
        for c, n in zip(lc._classes, counts):
            if n:
                pct = 100 * n / counts.sum()
                share = (f"  {pct:.1f} %" if pct >= 0.05 else "  < 0.1 %") if percent else ""
                share = share.replace(".", ",") if lc.lang == "fr" else share
                handles.append(Patch(facecolor=c.color, edgecolor="#888888", linewidth=0.3, label=c.name + share))
        m.custom_legend(elements=handles, loc="center left", bbox_to_anchor=(1 + side / width, 0.5), frameon=False,
                        shadow=False, fontsize=9, handlelength=1.3, handleheight=1.1, labelspacing=0.55,
                        borderpad=0)
    _render(m)
    # save()/show() must not refit what has been laid out here
    m.fixed_layout = True
    return m


def panels(lc: "LandCover", geom: BaseGeometry, items: Sequence[Panel], colors: Sequence[str],
           handles: List[Patch], legend_title: Optional[str], orientation: str, title: Optional[str], grid: bool,
           scale_bar: bool, north_arrow: bool, legend: bool, boundary: bool, width: float, dpi: int) -> Figure:
    """Maps of the same area side by side or one above the other, with one legend."""
    from ..mapper import Map

    if orientation not in ("horizontal", "vertical"):
        raise ValueError("orientation doit être 'horizontal' ou 'vertical'")
    n = len(items)
    across = orientation == "horizontal" and n > 1  # a single map keeps its legend on the right
    gap, left, side = 0.15, 0.4, 0.15
    extent, height = _extent(geom, width)
    head = 0.4 if title else 0.1
    above = 0.28  # title of a panel
    below = 0.25
    longest = max((len(str(h.get_label())) for h in handles), default=0)
    cell = 0.45 + 0.072 * longest
    if across:
        total_w = left + n * width + (n - 1) * gap + side
        columns = max(1, min(len(handles), int((total_w - 0.3) / cell)))
        lines = -(-len(handles) // columns)
        foot = (0.17 * lines + (0.3 if legend_title else 0.15)) if legend else 0.0
        total_h = head + above + height + below + foot
    else:
        columns, foot = 1, 0.0
        total_w = left + width + side + (cell if legend else 0.0)
        total_h = head + n * (above + height) + below
    fig = plt.figure(figsize=(total_w, total_h), dpi=dpi)
    for i, item in enumerate(items):
        x = left + (i * (width + gap) if across else 0)
        y = foot + below if across else below + (n - 1 - i) * (height + above)
        ax = fig.add_axes((x / total_w, y / total_h, width / total_w, height / total_h),
                          projection=ccrs.PlateCarree())
        m = Map(ax=ax, basemap=False, dpi=dpi)
        _draw(m, item, colors, geom, extent, width, lc.lang, grid, scale_bar, north_arrow, boundary, 7,
              left_labels=i == 0 or not across, bottom_labels=across or i == n - 1)
        _render(m)
        ax.set_title(item.title, fontsize=10, fontweight="bold", loc="left", pad=5)
    if title:
        fig.text(left / total_w, 1 - 0.13 / total_h, title, fontsize=12, fontweight="bold", va="top", ha="left")
    if legend and handles:
        style: Any = dict(handles=handles, frameon=False, fontsize=8, handlelength=1.2, title=legend_title,
                          title_fontproperties={"size": 8, "weight": "bold"}, alignment="left", borderpad=0,
                          borderaxespad=0)
        if across:
            fig.legend(loc="lower left", bbox_to_anchor=(left / total_w, 0.08 / total_h), ncol=columns,
                       columnspacing=1.2, **style)
        else:
            fig.legend(loc="center left", bbox_to_anchor=((left + width + side) / total_w, 0.5), **style)
    return fig


def legend_patches(entries: Sequence[Tuple[str, str]]) -> List[Patch]:
    return [Patch(facecolor=color, edgecolor="#888888", linewidth=0.3, label=name) for name, color in entries]
