"""Chained location map: 1 to 4 context boxes linked by arrows, plus a large
main map.

Each context box shows a wider area with one entity highlighted. An arrow goes
from that highlighted entity to the next box, and the last arrow points to the
main map, which shows the study area in detail. This is the classic layout of
location maps in theses and reports (Africa -> country -> region -> study area).
"""

import logging
from io import BytesIO

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.gridspec import GridSpec
from matplotlib.lines import Line2D
from matplotlib.patches import ConnectionPatch, Patch, Rectangle
from pyproj import CRS, Geod

logger = logging.getLogger(__name__)

MAX_CONTEXTS = 4
_SIDES = ("left", "right", "top", "bottom")
_ARROW_STYLES = {"straight": "arc3", "elbow": "angle,angleA=0,angleB=90,rad=0"}
_CORNERS = {
    "lower left": (0.05, 0.05), "lower right": (0.95, 0.05),
    "upper left": (0.05, 0.95), "upper right": (0.95, 0.95),
    "lower center": (0.5, 0.05), "upper center": (0.5, 0.95),
}


def resolve_figsize(figsize):
    """
    Figure size in inches from a (width, height) tuple, a paper format
    ("A4", "A3"... landscape) or a dict {"paper": "A4", "orientation":
    "portrait"}, as in :class:`Map`.
    """
    from .map import Map

    if isinstance(figsize, (tuple, list)) and len(figsize) == 2:
        return tuple(float(v) for v in figsize)
    if isinstance(figsize, str):
        paper, orientation = figsize, "landscape"
    elif isinstance(figsize, dict):
        paper = figsize.get("paper", "A4")
        orientation = figsize.get("orientation", "landscape")
    else:
        raise ValueError("figsize doit être un tuple (largeur, hauteur) en pouces, "
                         "un format papier ('A4') ou un dict {'paper', 'orientation'}")
    paper = str(paper).upper()
    if paper not in Map.PAPER_SIZES:
        raise ValueError(f"Format de papier '{paper}' non supporté. Formats disponibles : "
                         + ", ".join(sorted(Map.PAPER_SIZES)))
    w, h = (v / 25.4 for v in Map.PAPER_SIZES[paper])   # portrait, mm -> in
    if str(orientation).lower() == "portrait":
        return (w, h)
    if str(orientation).lower() == "landscape":
        return (h, w)
    raise ValueError("orientation doit être 'portrait' ou 'landscape'")


def _nice_length(km):
    """Round a distance in km down to 1, 2 or 5 x 10^n."""
    if km <= 0:
        return 1
    p = 10 ** np.floor(np.log10(km))
    for m in (5, 2, 1):
        if m * p <= km:
            return float(m * p)
    return float(p)


class ChainSituationMap:
    """
    Location map made of 1 to 4 context boxes linked by arrows and a large
    main map.

    Layers are recorded by the ``add_*`` methods and the figure is built when
    :meth:`render`, :meth:`save`, :meth:`show` or :meth:`to_bytes` is called,
    once the number of boxes is known.

    Parameters:
    -----------
    figsize : tuple, str or dict
        Figure size: (width, height) in inches, a paper format ("A4", "A3",
        "B2"... in landscape) or {"paper": "A4", "orientation": "portrait"},
        as in :class:`Map`. To keep the exact paper size in the file, save
        with ``save(..., bbox_inches=None)``.
    title : str, optional
        Title of the main map.
    side : str
        Where the strip of context boxes goes: "left" (default), "right",
        "top" or "bottom".
    context_orientation : str
        How the boxes are aligned in that strip, from the widest area to the
        most detailed: "vertical" (a column), "horizontal" (a row) or "auto"
        (default: a column for "left"/"right", a row for "top"/"bottom").
    main_crs : str, pyproj.CRS or "auto"
        CRS of the main map. "auto" (default) picks the UTM zone of the first
        main layer, so that the scale bar is exact. ``None`` keeps the layer's
        CRS.
    context_ratio : float
        Size of the box strip relative to the main map (default 0.5).
    highlight_color : str
        Fill color of the highlighted entity in the boxes.
    arrow_color : str
        Color of the arrows.
    arrow_style : str
        "straight" (default) or "elbow" (right-angle arrows); used with
        ``arrow_from="highlight"``.
    arrow_from : str
        "box" (default): straight horizontal or vertical arrows, centered
        between the facing edges of two boxes. "highlight": arrows start
        from the highlighted entity.
    fit_layout : bool
        True (default): every map widens its limits to fill its cell, so the
        main map spans exactly the height of a column of boxes, or the width
        of a row of boxes, and the edges line up. False: each map keeps the
        extent of its data (or ``extent``), with empty space around.
    fill_figure : bool
        True (default): margins are adjusted so that the content fills the
        figure, ``figure_pad`` inches (default 0.15) from its edges.
    auto_highlight : bool
        When a box has no ``highlight``, highlight in it the area shown by the
        next box (its data dissolved into one outline); the last box
        highlights the area of the main map. Default True.
    base_fontsize : float
        Base text size in points (default 10). Every text is sized from it:
        main title x1.3, north arrow x1.1, box titles x1, labels of the main
        map x0.9, legend and scale bar x0.85, grid labels and source x0.8,
        labels in the boxes x0.7. A ``fontsize`` given to a method wins.
    dpi : int
        Figure resolution. It changes the number of pixels only: sizes are
        set in inches and points, so proportions are the same at any dpi.

    Example:
    --------
    >>> csm = ChainSituationMap(title="Zone d'étude")
    >>> csm.add_context(africa, title="Afrique", extent=(-20, 55, -36, 38))
    >>> csm.add_context(districts, title="Côte d'Ivoire")   # highlights the main area
    >>> csm.add_main_layer(sous_prefectures, facecolor="#e6e6e6",
    ...                    label_column="shapeName")
    >>> csm.add_north_arrow().add_scale_bar().add_legend()
    >>> csm.save("carte_localisation.png")
    """

    def __init__(self, figsize=(12, 8), title=None, side="left", main_crs="auto",
                 context_ratio=0.5, highlight_color="#d4a017", arrow_color="black",
                 arrow_style="straight", arrow_from="box", auto_highlight=True,
                 context_orientation="auto", fit_layout=True, fill_figure=True,
                 figure_pad=0.15, base_fontsize=10, dpi=200, **kwargs):
        if kwargs:
            logger.debug("ChainSituationMap ignore : %s", sorted(kwargs))
        if side not in _SIDES:
            raise ValueError(f"side doit être l'un de {_SIDES}, reçu {side!r}")
        if context_orientation not in ("auto", "horizontal", "vertical"):
            raise ValueError("context_orientation doit être 'auto', 'horizontal' ou "
                             f"'vertical', reçu {context_orientation!r}")
        if arrow_from not in ("box", "highlight"):
            raise ValueError("arrow_from doit être 'box' ou 'highlight', "
                             f"reçu {arrow_from!r}")
        if arrow_style not in _ARROW_STYLES:
            raise ValueError(f"arrow_style doit être l'un de {tuple(_ARROW_STYLES)}, "
                             f"reçu {arrow_style!r}")
        self.figsize = resolve_figsize(figsize)
        self.title = title
        self.side = side
        self.main_crs = main_crs
        self.context_ratio = context_ratio
        self.highlight_color = highlight_color
        self.arrow_color = arrow_color
        self.arrow_style = arrow_style
        self.auto_highlight = auto_highlight
        self.arrow_from = arrow_from
        self.context_orientation = context_orientation
        self.fit_layout = fit_layout
        self.fill_figure = fill_figure
        self.figure_pad = figure_pad
        self.base_fontsize = base_fontsize
        self.dpi = dpi

        self._contexts = []
        self._main_layers = []
        self._north = None
        self._scale = None
        self._legend = None
        self._source = None
        self._grid = None

        self.fig = None
        self.ax = None
        self.context_axes = []
        self.arrows = []
        self.arrow_targets = []

    # -- recording ----------------------------------------------------------

    def add_context(self, gdf, highlight=None, title=None, extent=None, crs=None,
                    facecolor="white", edgecolor="#7a7a7a", linewidth=0.4,
                    highlight_color=None, highlight_edgecolor="black",
                    label_column=None, fontsize=None):
        """
        Adds a context box. Call it from the widest area to the most detailed.

        Parameters:
        -----------
        gdf : GeoDataFrame
            Background of the box (e.g. the countries of Africa).
        highlight : GeoDataFrame or False, optional
            Entity to highlight; the arrow to the next box starts from it.
            By default (``None``) and with ``auto_highlight``, the area of the
            next box, or of the main map for the last box. ``False``: no
            highlight, the arrow starts from the box's center.
        title : str, optional
            Title shown above the box.
        extent : tuple, optional
            (xmin, xmax, ymin, ymax) in the box's CRS, to crop the box.
        crs : str or pyproj.CRS, optional
            CRS to draw the box in (default: the CRS of ``gdf``).
        highlight_color : str, optional
            Fill color of the highlight (default: the map's ``highlight_color``).
        label_column : str, optional
            Column of ``gdf`` used to label its features.
        """
        if len(self._contexts) >= MAX_CONTEXTS:
            raise ValueError(f"Au plus {MAX_CONTEXTS} boxes de contexte "
                             "(add_context appelé une fois de trop).")
        if extent is not None and len(extent) != 4:
            raise ValueError("extent doit être (xmin, xmax, ymin, ymax).")
        self._contexts.append(dict(
            gdf=gdf, highlight=highlight, title=title, extent=extent, crs=crs,
            facecolor=facecolor, edgecolor=edgecolor, linewidth=linewidth,
            highlight_color=highlight_color or self.highlight_color,
            highlight_edgecolor=highlight_edgecolor,
            label_column=label_column, fontsize=fontsize,
        ))
        self._invalidate()
        return self

    def add_main_layer(self, gdf, facecolor="#e6e6e6", edgecolor="#555555",
                       linewidth=0.6, alpha=1.0, column=None, cmap="viridis",
                       label=None, label_column=None, fontsize=None, marker="o",
                       markersize=None, **kwargs):
        """
        Adds a GeoDataFrame to the main map (polygons, lines or points).

        Parameters:
        -----------
        label : str, optional
            Name of the layer in the legend (see :meth:`add_legend`).
        label_column : str, optional
            Column used to write a label on each feature.
        column, cmap :
            Color the layer from a column (choropleth), as ``GeoDataFrame.plot``.
        **kwargs :
            Passed to ``GeoDataFrame.plot``.
        """
        self._main_layers.append(dict(
            gdf=gdf, facecolor=facecolor, edgecolor=edgecolor, linewidth=linewidth,
            alpha=alpha, column=column, cmap=cmap, label=label,
            label_column=label_column, fontsize=fontsize, marker=marker,
            markersize=markersize, kwargs=kwargs,
        ))
        self._invalidate()
        return self

    def add_north_arrow(self, location="upper right", size=0.08, label="N"):
        """Adds a north arrow to the main map (``location`` as in matplotlib)."""
        self._north = dict(location=location, size=size, label=label)
        self._invalidate()
        return self

    def add_scale_bar(self, length=None, location="lower left", units="km",
                      fontsize=None):
        """
        Adds a scale bar to the main map.

        ``length`` in ``units`` ("km" or "m"); by default about a fifth of the
        map's width, rounded to 1, 2 or 5 x 10^n.
        """
        if units not in ("km", "m"):
            raise ValueError("units doit être 'km' ou 'm'.")
        self._scale = dict(length=length, location=location, units=units,
                           fontsize=fontsize)
        self._invalidate()
        return self

    def add_legend(self, loc="lower right", title=None, fontsize=None, extra=None,
                   highlight_label="Entité localisée", **kwargs):
        """
        Adds a legend to the main map with the layers that have a ``label``,
        plus an entry for the highlighted entity when boxes have one.

        ``extra`` : list of matplotlib handles to append.
        ``highlight_label`` : legend text of the highlighted entity (e.g.
        "Département d'Oumé"); ``None`` leaves that entry out.
        ``**kwargs`` : passed to ``Axes.legend`` (e.g. ``bbox_to_anchor`` and
        ``ncol`` to put the legend under the map).
        """
        self._legend = dict(loc=loc, title=title, fontsize=fontsize,
                            extra=list(extra or []), highlight_label=highlight_label,
                            kwargs=kwargs)
        self._invalidate()
        return self

    def add_source(self, text, fontsize=None):
        """Writes a source / credit line under the figure."""
        self._source = dict(text=text, fontsize=fontsize)
        self._invalidate()
        return self

    def add_gridlines(self, step=None, color="#8c8c8c", linewidth=0.4,
                      linestyle="--", labels=True, fontsize=None, lang="fr",
                      label_sides=("bottom", "top", "left", "right")):
        """
        Adds a graticule (meridians and parallels) to the main map, labelled
        in degrees and minutes on its four edges, whatever the map's CRS.

        ``step`` in degrees; by default 3 to 6 lines across the map.
        ``lang`` : "fr" (E/O, N/S) or "en" (E/W, N/S).
        ``label_sides`` : edges that carry labels; all four by default (a
        label hit by the arrow coming into the main map is hidden). "auto":
        every edge but the one facing the boxes.
        """
        if lang not in ("fr", "en"):
            raise ValueError("lang doit être 'fr' ou 'en'.")
        if label_sides != "auto":
            bad = set(label_sides) - {"bottom", "top", "left", "right"}
            if bad:
                raise ValueError(f"label_sides inconnus : {sorted(bad)}")
        self._grid = dict(step=step, color=color, linewidth=linewidth,
                          linestyle=linestyle, labels=labels, fontsize=fontsize,
                          lang=lang, label_sides=label_sides)
        self._invalidate()
        return self

    # -- building -----------------------------------------------------------

    # size of each kind of text, relative to base_fontsize
    _FONT_ROLES = {"title": 1.3, "north": 1.1, "box_title": 1.0, "main_label": 0.9,
                   "legend": 0.85, "scale": 0.85, "grid": 0.8, "source": 0.8,
                   "context_label": 0.7}

    def _fs(self, role, explicit=None):
        """Font size in points: the one given to the method, else
        ``base_fontsize`` times the role's ratio."""
        if explicit is not None:
            return explicit
        return round(self.base_fontsize * self._FONT_ROLES[role], 1)

    def _invalidate(self):
        if self.fig is not None:
            plt.close(self.fig)
        self.fig = None
        self.ax = None
        self.context_axes = []
        self.arrows = []
        self.arrow_targets = []

    def _resolve_main_crs(self):
        if self.main_crs is None:
            return None
        if isinstance(self.main_crs, str) and self.main_crs == "auto":
            first = self._main_layers[0]["gdf"]
            if first.crs is None or not CRS(first.crs).is_geographic:
                return None
            try:
                return first.estimate_utm_crs()
            except Exception as e:  # pragma: no cover - depends on pyproj data
                logger.warning("CRS UTM non estimé (%s) : CRS d'origine conservé", e)
                return None
        return CRS(self.main_crs)

    def _orientation(self):
        if self.context_orientation != "auto":
            return self.context_orientation
        return "vertical" if self.side in ("left", "right") else "horizontal"

    def _make_axes(self, margins):
        from matplotlib.gridspec import GridSpecFromSubplotSpec

        n = max(len(self._contexts), 1)
        self.fig = plt.figure(figsize=self.figsize, dpi=self.dpi)
        r = self.context_ratio
        if self.side in ("left", "right"):
            ratios = [r, 1] if self.side == "left" else [1, r]
            gs = GridSpec(1, 2, figure=self.fig, width_ratios=ratios, wspace=0.06,
                          **margins)
            strip, main = (gs[0, 0], gs[0, 1]) if self.side == "left" else (gs[0, 1], gs[0, 0])
        else:
            ratios = [r, 1] if self.side == "top" else [1, r]
            gs = GridSpec(2, 1, figure=self.fig, height_ratios=ratios, hspace=0.15,
                          **margins)
            strip, main = (gs[0, 0], gs[1, 0]) if self.side == "top" else (gs[1, 0], gs[0, 0])
        self.ax = self.fig.add_subplot(main)
        if self._orientation() == "vertical":
            sub = GridSpecFromSubplotSpec(n, 1, subplot_spec=strip, hspace=0.22)
            cells = [sub[i, 0] for i in range(len(self._contexts))]
        else:
            sub = GridSpecFromSubplotSpec(1, n, subplot_spec=strip, wspace=0.10)
            cells = [sub[0, i] for i in range(len(self._contexts))]
        self.context_axes = [self.fig.add_subplot(c) for c in cells]

    @staticmethod
    def _frame(ax):
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("")
        ax.set_ylabel("")
        ax.set_aspect("equal")
        for s in ax.spines.values():
            s.set_visible(True)
            s.set_linewidth(0.8)

    def _draw_context(self, ax, c):
        gdf = c["gdf"].to_crs(c["crs"]) if c["crs"] is not None else c["gdf"]
        gdf.plot(ax=ax, facecolor=c["facecolor"], edgecolor=c["edgecolor"],
                 linewidth=c["linewidth"])
        hl = c["_hl"]
        if hl is not None:
            hl = hl.to_crs(gdf.crs) if (gdf.crs is not None and hl.crs is not None) else hl
            hl.plot(ax=ax, facecolor=c["highlight_color"],
                    edgecolor=c["highlight_edgecolor"], linewidth=0.8)
            g = hl.geometry
            union = g.union_all() if hasattr(g, "union_all") else g.unary_union
            c["_anchor"] = union.representative_point()
        else:
            c["_anchor"] = None
        if c["label_column"]:
            for _, row in gdf.iterrows():
                p = row.geometry.representative_point()
                ax.text(p.x, p.y, str(row[c["label_column"]]), ha="center",
                        va="center", fontsize=self._fs("context_label", c["fontsize"]))
        if c["extent"] is not None:
            x0, x1, y0, y1 = c["extent"]
            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
        if c["title"]:
            ax.set_title(c["title"], fontsize=self._fs("box_title"), loc="left", pad=3)
        self._frame(ax)

    def _draw_main(self, crs):
        ax = self.ax
        for lay in self._main_layers:
            gdf = lay["gdf"].to_crs(crs) if crs is not None else lay["gdf"]
            kw = dict(ax=ax, edgecolor=lay["edgecolor"], linewidth=lay["linewidth"],
                      alpha=lay["alpha"])
            geom = set(gdf.geom_type.dropna().unique())
            if geom <= {"Point", "MultiPoint"}:
                kw.pop("edgecolor")
                kw["marker"] = lay["marker"]
                kw["color"] = lay["facecolor"]
                if lay["markersize"] is not None:
                    kw["markersize"] = lay["markersize"]
            elif geom <= {"LineString", "MultiLineString"}:
                kw["color"] = lay["edgecolor"]
                kw.pop("edgecolor")
            elif lay["column"] and lay["column"] in gdf.columns:
                kw["column"] = lay["column"]
                kw["cmap"] = lay["cmap"]
            else:
                kw["facecolor"] = lay["facecolor"]
            kw.update(lay["kwargs"])
            gdf.plot(**kw)
            if lay["label_column"]:
                for _, row in gdf.iterrows():
                    p = row.geometry.representative_point()
                    ax.text(p.x, p.y, str(row[lay["label_column"]]), ha="center",
                            va="center", fontsize=self._fs("main_label", lay["fontsize"]))
        ax.margins(0.06)
        if self.title:
            ax.set_title(self.title, fontsize=self._fs("title"), loc="left", pad=4)
        self._frame(ax)

    def _target_point(self, src, tgt):
        """Point on the edge of ``tgt`` facing ``src`` (axes fraction)."""
        sb, tb = src.get_position(), tgt.get_position()
        if tgt is self.ax:
            return {"left": (0.0, 0.55), "right": (1.0, 0.55),
                    "top": (1.0, 0.85), "bottom": (1.0, 0.15)}[self.side]
        if tb.y1 <= sb.y0 + 1e-6:      # below
            return (0.93, 1.0)
        if tb.y0 >= sb.y1 - 1e-6:      # above
            return (0.93, 0.0)
        if tb.x0 >= sb.x1 - 1e-6:      # to the right
            return (0.0, 0.8)
        return (1.0, 0.8)              # to the left

    @staticmethod
    def _straight_points(sb, tb):
        """Start and end (figure fraction) of a straight arrow centered
        between the facing edges of boxes ``sb`` and ``tb``."""
        def mid(a0, a1, b0, b1):
            lo, hi = max(a0, b0), min(a1, b1)
            if lo < hi:                         # overlap: its middle
                return (lo + hi) / 2
            c = (a0 + a1) / 2                   # else source center, clamped
            return min(max(c, b0), b1)

        if tb.x0 >= sb.x1 - 1e-6:               # target to the right
            y = mid(sb.y0, sb.y1, tb.y0, tb.y1)
            return (sb.x1, y), (tb.x0, y)
        if tb.x1 <= sb.x0 + 1e-6:               # target to the left
            y = mid(sb.y0, sb.y1, tb.y0, tb.y1)
            return (sb.x0, y), (tb.x1, y)
        x = mid(sb.x0, sb.x1, tb.x0, tb.x1)
        if tb.y1 <= sb.y0 + 1e-6:               # target below
            return (x, sb.y0), (x, tb.y1)
        return (x, sb.y1), (x, tb.y0)           # target above

    def _title_tops(self, ax, renderer):
        """(x0, x1, top) in figure fraction of each title of ``ax``."""
        out = []
        for t in (ax.title, ax._left_title, ax._right_title):
            if t.get_text():
                tb = t.get_window_extent(renderer).transformed(
                    self.fig.transFigure.inverted())
                out.append((tb.x0, tb.x1, tb.y1))
        return out

    def _clear_titles(self, xy_a, xy_b, tgt, renderer):
        """A vertical arrow coming down onto ``tgt`` ends above its title
        when the title lies under the arrow."""
        (xa, ya), (xb, yb) = xy_a, xy_b
        if abs(xa - xb) > 1e-9 or yb >= ya:
            return xy_b
        for x0, x1, top in self._title_tops(tgt, renderer):
            if x0 - 0.005 <= xb <= x1 + 0.005 and yb < top < ya:
                yb = top
        return (xb, yb)

    def _draw_arrows(self):
        targets = self.context_axes[1:] + [self.ax]
        if self.arrow_from == "box":
            for a in [self.ax] + self.context_axes:
                a.apply_aspect()
            renderer = self.fig.canvas.get_renderer()
        for ax, c, tgt in zip(self.context_axes, self._contexts, targets):
            if self.arrow_from == "box":
                xy_a, xy_b = self._straight_points(ax.get_position(), tgt.get_position())
                xy_b = self._clear_titles(xy_a, xy_b, tgt, renderer)
                kw = dict(xyA=xy_a, coordsA="figure fraction",
                          xyB=xy_b, coordsB="figure fraction")
                style = "arc3"
            else:
                if c["_anchor"] is not None:
                    xy_a, coords_a = (c["_anchor"].x, c["_anchor"].y), "data"
                else:
                    xy_a, coords_a = (0.5, 0.5), "axes fraction"
                kw = dict(xyA=xy_a, coordsA=coords_a, axesA=ax,
                          xyB=self._target_point(ax, tgt), coordsB="axes fraction",
                          axesB=tgt)
                style = _ARROW_STYLES[self.arrow_style]
            arrow = ConnectionPatch(
                **kw, arrowstyle="-|>", mutation_scale=12, lw=1.1,
                color=self.arrow_color, connectionstyle=style, zorder=20,
            )
            self.fig.add_artist(arrow)
            self.arrows.append(arrow)
            self.arrow_targets.append(tgt)

    @staticmethod
    def _grid_step(span):
        for st in (0.01, 1 / 60 * 2, 0.05, 0.1, 1 / 6, 0.25, 0.5, 1, 2, 5, 10, 20):
            if span / st <= 5:
                return st
        return 30

    @staticmethod
    def _dms(value, axis, lang):
        if axis == "lon":
            hemi = "E" if value >= 0 else ("O" if lang == "fr" else "W")
        else:
            hemi = "N" if value >= 0 else "S"
        v = abs(value)
        d = int(v)
        m = int(round((v - d) * 60))
        if m == 60:
            d, m = d + 1, 0
        return f"{d}°{m:02d}'{hemi}"

    def _draw_grid(self, crs):
        from pyproj import Transformer
        from shapely.geometry import LineString, box as sbox

        g = self._grid
        ax = self.ax
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        map_crs = crs or self._main_layers[0]["gdf"].crs or "EPSG:4326"
        to_geo = Transformer.from_crs(map_crs, "EPSG:4326", always_xy=True)
        to_map = Transformer.from_crs("EPSG:4326", map_crs, always_xy=True)
        xs = np.linspace(x0, x1, 21)
        ys = np.linspace(y0, y1, 21)
        bx = np.concatenate([xs, np.full(21, x1), xs[::-1], np.full(21, x0)])
        by = np.concatenate([np.full(21, y0), ys, np.full(21, y1), ys[::-1]])
        lon, lat = to_geo.transform(bx, by)
        lon0, lon1, lat0, lat1 = min(lon), max(lon), min(lat), max(lat)
        step = g["step"] or self._grid_step(max(lon1 - lon0, lat1 - lat0))
        frame = sbox(x0, y0, x1, y1)
        edges = {
            "bottom": LineString([(x0, y0), (x1, y0)]),
            "top": LineString([(x0, y1), (x1, y1)]),
            "left": LineString([(x0, y0), (x0, y1)]),
            "right": LineString([(x1, y0), (x1, y1)]),
        }
        dx, dy = 0.012 * (x1 - x0), 0.012 * (y1 - y0)
        place = {
            "bottom": lambda p: (p.x, y0 - dy, "center", "top", 0),
            "top": lambda p: (p.x, y1 + dy, "center", "bottom", 0),
            "left": lambda p: (x0 - dx, p.y, "right", "center", 90),
            "right": lambda p: (x1 + dx, p.y, "left", "center", 90),
        }
        if g["label_sides"] == "auto":
            shown = {"bottom", "top", "left", "right"} - (
                {self.side} if self._contexts else set())
        else:
            shown = set(g["label_sides"])
        sides = {"lon": tuple(x for x in ("bottom", "top") if x in shown),
                 "lat": tuple(x for x in ("left", "right") if x in shown)}
        n = 60
        for kind, lo, hi, other_lo, other_hi in (("lon", lon0, lon1, lat0, lat1),
                                                  ("lat", lat0, lat1, lon0, lon1)):
            v = np.ceil(lo / step) * step
            while v <= hi + 1e-9:
                t = np.linspace(other_lo, other_hi, n)
                gx, gy = (to_map.transform(np.full(n, v), t) if kind == "lon"
                          else to_map.transform(t, np.full(n, v)))
                line = LineString(zip(gx, gy)).intersection(frame)
                if not line.is_empty:
                    ax.plot(*np.asarray(LineString(zip(gx, gy)).coords).T,
                            color=g["color"], lw=g["linewidth"], ls=g["linestyle"],
                            zorder=5)
                    if g["labels"]:
                        text = self._dms(v, kind, g["lang"])
                        for side in sides[kind]:
                            hit = LineString(zip(gx, gy)).intersection(edges[side])
                            if hit.is_empty or hit.geom_type != "Point":
                                continue
                            # skip labels at a corner (line on the frame edge)
                            if side in ("bottom", "top"):
                                f = (hit.x - x0) / (x1 - x0)
                            else:
                                f = (hit.y - y0) / (y1 - y0)
                            if f < 0.04 or f > 0.96:
                                continue
                            px, py, ha, va, rot = place[side](hit)
                            ax.text(px, py, text, ha=ha, va=va, rotation=rot,
                                    fontsize=self._fs("grid", g["fontsize"]),
                                    clip_on=False, gid="grid-label")
                v += step
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        if self.title and g["labels"] and "top" in shown:  # room for top labels
            ax.set_title(self.title, fontsize=self._fs("title"), loc="left",
                         pad=self._fs("grid", g["fontsize"]) + 10)

    def _draw_north(self):
        n = self._north
        x, y = _CORNERS.get(n["location"], _CORNERS["upper right"])
        y = min(y, 0.95)
        self.ax.annotate(
            n["label"], xy=(x, y), xytext=(x, y - n["size"] - 0.03),
            xycoords="axes fraction", ha="center", va="center",
            fontsize=self._fs("north"),
            fontweight="bold", zorder=15,
            arrowprops=dict(facecolor="black", edgecolor="black", width=3,
                            headwidth=9, headlength=9),
        )

    def _draw_scale(self, crs):
        s = self._scale
        ax = self.ax
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        projected = crs is not None and not CRS(crs).is_geographic
        if not projected:
            src_crs = self._main_layers[0]["gdf"].crs
            projected = src_crs is not None and not CRS(src_crs).is_geographic
        mid_y = (y0 + y1) / 2
        if projected:
            m_per_unit = 1.0
        else:
            _, _, d = Geod(ellps="WGS84").inv(x0, mid_y, x0 + 1, mid_y)
            m_per_unit = abs(d)
        factor = 1000.0 if s["units"] == "km" else 1.0
        width_u = (x1 - x0) * m_per_unit / factor
        length = s["length"] or _nice_length(width_u / 5)
        bar = length * factor / m_per_unit
        fx, fy = _CORNERS.get(s["location"], _CORNERS["lower left"])
        xs = x0 + fx * (x1 - x0) - (bar if fx > 0.5 else 0)
        if fx == 0.5:
            xs = x0 + 0.5 * (x1 - x0) - bar / 2
        ys = y0 + (fy if fy < 0.5 else fy - 0.06) * (y1 - y0)
        h = 0.012 * (y1 - y0)
        for i in range(4):
            ax.add_patch(Rectangle((xs + i * bar / 4, ys), bar / 4, h,
                                   facecolor="black" if i % 2 == 0 else "white",
                                   edgecolor="black", lw=0.6, zorder=15))
        for frac in (0, 0.5, 1):
            ax.text(xs + frac * bar, ys + 2.2 * h, f"{frac * length:g}", ha="center",
                    va="bottom", fontsize=self._fs("scale", s["fontsize"]), zorder=15)
        ax.text(xs + bar + 0.015 * (x1 - x0), ys, s["units"], va="bottom",
                fontsize=self._fs("scale", s["fontsize"]), zorder=15)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)

    def _draw_legend(self):
        lg = self._legend
        handles = []
        hl_label = lg.get("highlight_label", "Entité localisée")
        if hl_label and any(c.get("_hl") is not None for c in self._contexts):
            handles.append(Patch(facecolor=self.highlight_color, edgecolor="black",
                                 label=hl_label))
        for lay in self._main_layers:
            if not lay["label"]:
                continue
            geom = set(lay["gdf"].geom_type.dropna().unique())
            if geom <= {"Point", "MultiPoint"}:
                handles.append(Line2D([], [], marker=lay["marker"], linestyle="",
                                      color=lay["facecolor"], label=lay["label"]))
            elif geom <= {"LineString", "MultiLineString"}:
                handles.append(Line2D([], [], color=lay["edgecolor"],
                                      lw=max(lay["linewidth"], 1), label=lay["label"]))
            else:
                fc = lay["facecolor"] if lay["facecolor"] not in (None, "none") else "none"
                handles.append(Patch(facecolor=fc, edgecolor=lay["edgecolor"],
                                     linewidth=lay["linewidth"], label=lay["label"]))
        handles += lg["extra"]
        if handles:
            self.ax.legend(handles=handles, loc=lg["loc"], title=lg["title"],
                           fontsize=self._fs("legend", lg["fontsize"]),
                           title_fontsize=self._fs("legend", lg["fontsize"]) + 1,
                           **{"frameon": True, "framealpha": 0.9, **lg["kwargs"]})

    @staticmethod
    def _dissolve(gdf):
        g = gdf.geometry
        union = g.union_all() if hasattr(g, "union_all") else g.unary_union
        return gpd.GeoDataFrame(geometry=[union], crs=gdf.crs)

    def _resolve_highlights(self):
        """Highlight of each box: given explicitly, or (auto_highlight) the
        outline of the next box's data, the last box getting the main map's."""
        nexts = [c["gdf"] for c in self._contexts[1:]] + [self._main_layers[0]["gdf"]]
        for c, nxt in zip(self._contexts, nexts):
            hl = c["highlight"]
            if hl is False:
                c["_hl"] = None
            elif hl is not None:
                c["_hl"] = hl
            elif self.auto_highlight:
                c["_hl"] = self._dissolve(nxt)
            else:
                c["_hl"] = None

    def _build(self, crs, margins):
        self._make_axes(margins)
        if self.fit_layout:
            for a in [self.ax] + self.context_axes:
                a.set_adjustable("datalim")
        for ax, c in zip(self.context_axes, self._contexts):
            self._draw_context(ax, c)
            ax.apply_aspect()
        self._draw_main(crs)
        # final limits now, so that grid, scale bar and north arrow use them
        self.ax.apply_aspect()
        if self._grid:
            self._draw_grid(crs)
        if self._scale:
            self._draw_scale(crs)
        if self._north:
            self._draw_north()
        if self._legend:
            self._draw_legend()
        if self._source:
            # just under the lowest map, once aspect ratios have shrunk the axes
            for a in [self.ax] + self.context_axes:
                a.apply_aspect()
            bottom = min(a.get_position().y0 for a in [self.ax] + self.context_axes)
            left = min(a.get_position().x0 for a in [self.ax] + self.context_axes)
            gap_in = 0.32 if (self._grid and self._grid["labels"]) else 0.12
            self.fig.text(left, max(bottom - gap_in / self.figsize[1], 0.005),
                          self._source["text"],
                          fontsize=self._fs("source", self._source["fontsize"]),
                          ha="left", va="top")
        self._draw_arrows()
        self._hide_labels_under_arrows()

    def _hide_labels_under_arrows(self):
        """Hides a grid label that an arrow runs over."""
        if not (self._grid and self.arrows):
            return
        r = self.fig.canvas.get_renderer()
        boxes = [a.get_window_extent(r) for a in self.arrows]
        for t in self.ax.texts:
            if t.get_gid() != "grid-label":
                continue
            tb = t.get_window_extent(r)
            if any(tb.overlaps(b) for b in boxes):
                t.set_visible(False)

    def render(self):
        """Builds the figure and returns it. Called by save/show/to_bytes.

        With ``fill_figure`` the figure is built up to four times: after each
        pass the margins are moved so that the whole content (maps, titles,
        labels, legend, source) sits ``figure_pad`` inches from the edges.
        Everything is measured in inches and points, so the layout is the
        same at any dpi.
        """
        if self.fig is not None:
            return self.fig
        if not self._main_layers:
            raise ValueError("Ajoutez au moins une couche avec add_main_layer().")
        crs = self._resolve_main_crs()
        self._resolve_highlights()
        W, H = self.figsize
        margins = dict(left=0.05, right=0.95, bottom=0.07, top=0.93)
        # fit_layout widens limits that were set on purpose (extent): expected
        mpl_log = logging.getLogger("matplotlib.axes._base")
        level = mpl_log.level
        mpl_log.setLevel(logging.ERROR)
        try:
            self._render_passes(crs, W, H, margins)
        finally:
            mpl_log.setLevel(level)
        return self.fig

    def _render_passes(self, crs, W, H, margins):
        for attempt in range(4):
            self._build(crs, margins)
            if not self.fill_figure or attempt == 3:
                break
            bb = self.fig.get_tightbbox(self.fig.canvas.get_renderer())
            pad = self.figure_pad
            slack = dict(left=(bb.x0 - pad) / W, right=(W - bb.x1 - pad) / W,
                         bottom=(bb.y0 - pad) / H, top=(H - bb.y1 - pad) / H)
            if all(abs(v) * min(W, H) < 0.005 for v in slack.values()):
                break
            margins = dict(left=margins["left"] - slack["left"],
                           right=margins["right"] + slack["right"],
                           bottom=margins["bottom"] - slack["bottom"],
                           top=margins["top"] + slack["top"])
            if (margins["right"] - margins["left"] < 0.3
                    or margins["top"] - margins["bottom"] < 0.3):
                break  # content too large for the page: keep this pass
            self._invalidate()

    # -- output -------------------------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fig is not None:
            plt.close(self.fig)
        return False

    def show(self):
        self.render()
        plt.show()
        return self

    def save(self, filename, dpi=300, bbox_inches="tight"):
        self.render().savefig(filename, dpi=dpi, bbox_inches=bbox_inches)
        return self

    def to_bytes(self, format="png", dpi=300) -> BytesIO:
        buf = BytesIO()
        self.render().savefig(buf, format=format, dpi=dpi, bbox_inches="tight")
        buf.seek(0)
        return buf
