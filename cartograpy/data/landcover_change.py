"""Land cover change between 2 or 3 dates."""

from __future__ import annotations

import copy
import os
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from . import _landcover_read as _read
from .landcover import ClassKey, LandCover, Zone, _check_unit, zone_geometry

if TYPE_CHECKING:
    from ..processing.raster import RasterTools

CHARTS = ("sankey", "bar", "line", "gain_loss", "rate")


class LandCoverChange:
    """
    Land cover of one area at 2 or 3 dates, created by ``LandCover.multitemporal()``.

    Areas are computed once, on the pixels having a class at every date, and
    reused by all the methods: net changes are exactly gains minus losses.

    Example
    -------
    >>> evo = LandCover("esri").multitemporal("CIV", [2017, 2021, 2025])
    >>> evo.plot(orientation="horizontal", path="maps.png")
    >>> evo.plot_changes(focus="Trees", path="trees.png")
    >>> evo.statistics()
    >>> evo.transitions(2017, 2025)
    >>> evo.chart("sankey").save("sankey.png")
    """

    def __init__(self, landcover: LandCover, zone: Zone, years: Sequence[int],
                 resolution: Optional[float] = None, progress: bool = True,
                 min_patch: Optional[float] = None, temporal_filter: bool = False):
        dates = sorted({landcover._year(y) for y in years})
        if len(dates) != len(list(years)):
            raise ValueError("Les années doivent être différentes.")
        if len(dates) not in (2, 3):
            raise ValueError(f"L'analyse multitemporelle prend 2 ou 3 années, reçu : {len(dates)}.")
        if min_patch is not None and min_patch <= 0:
            raise ValueError("min_patch doit être positif (en hectares)")
        if temporal_filter and len(dates) != 3:
            raise ValueError("temporal_filter demande 3 dates.")
        if landcover.source == "worldcover":
            import warnings

            warnings.warn(
                "ESA WorldCover 2020 (v100) et 2021 (v200) viennent d'algorithmes différents : une partie des "
                "écarts n'est pas un changement réel. Préférez 'esri' ou 'ghlc' pour une analyse d'évolution.",
                UserWarning, stacklevel=3,
            )
        self.landcover = landcover
        self.years: List[int] = dates
        self.zone = zone
        self.resolution = resolution
        self._geom = zone_geometry(zone)
        native = landcover._native(resolution, dates)
        self.min_patch = min_patch
        self.temporal_filter = temporal_filter
        self._filter = None
        if min_patch is not None or temporal_filter:
            self._filter = _read.ChangeFilter(landcover._positions(), 1e4 * (min_patch or 0), temporal_filter,
                                              landcover._source.unusable)
        self._result = _read.tabulate(landcover._source, self._geom, dates, native, resolution, progress,
                                      self._filter)
        self._rasters: Dict[Tuple[int, float], Tuple["RasterTools", "RasterTools"]] = {}

    def __repr__(self) -> str:
        return f"LandCoverChange({self.landcover!r}, years={self.years})"

    # ── Classes ────────────────────────────────────────────────────────────────

    def _with(self, landcover: LandCover) -> "LandCoverChange":
        new = copy.copy(self)  # areas and rasters are stored by product code: nothing to read again
        new.landcover = landcover
        return new

    def group(self, mapping: Dict[str, Any], colors: Optional[Dict[ClassKey, str]] = None,
              others: str = "keep") -> "LandCoverChange":
        """Merges classes without reading the data again; see ``LandCover.group()``."""
        return self._with(self.landcover.group(mapping, colors, others))

    def rename(self, mapping: Dict[ClassKey, str]) -> "LandCoverChange":
        """Renames classes; see ``LandCover.rename()``."""
        return self._with(self.landcover.rename(mapping))

    def set_colors(self, mapping: Dict[ClassKey, str]) -> "LandCoverChange":
        """Changes the color of classes; see ``LandCover.set_colors()``."""
        return self._with(self.landcover.set_colors(mapping))

    # ── Indicators ─────────────────────────────────────────────────────────────

    def periods(self) -> List[Tuple[int, int]]:
        """Consecutive periods, then the whole period when there are 3 dates."""
        steps = list(zip(self.years[:-1], self.years[1:]))
        return steps if len(steps) == 1 else steps + [(self.years[0], self.years[-1])]

    def _period(self, start: Optional[int], end: Optional[int]) -> Tuple[int, int]:
        pair = (self.years[0] if start is None else int(start), self.years[-1] if end is None else int(end))
        if pair not in self._result.pairs:
            known = ", ".join(f"{a}-{b}" for a, b in combinations(self.years, 2))
            raise ValueError(f"Période {pair[0]}-{pair[1]} inconnue. Disponibles : {known}.")
        return pair

    def _matrix(self, pair: Tuple[int, int]) -> np.ndarray:
        """Areas (m²) class at the first date × class at the second date."""
        return self.landcover._group_areas(self._result.pairs[pair])

    def _names(self) -> List[str]:
        return [c.name for c in self.landcover._classes]

    def areas(self, unit: str = "km2") -> pd.DataFrame:
        """Area of each class (rows) at each date (columns)."""
        factor = _check_unit(unit)
        table = pd.DataFrame(
            {y: self.landcover._group_areas(self._result.areas[y]) / factor for y in self.years},
            index=pd.Index(self._names(), name="class"),
        )
        table = table[(table > 0).any(axis=1)]
        table.attrs.update(unit=unit, resolution_m=self._result.resolution, excluded=self._result.excluded / factor,
                           filtered=self._result.filtered / factor)
        return self.landcover._describe(table, self._geom_label(), years=self.years, resolution=self.resolution)

    def _geom_label(self) -> Any:
        return self.zone

    def statistics(self, unit: str = "km2") -> pd.DataFrame:
        """
        Indicators of each class for each period (and for the whole period with 3 dates).

        With S1 and S2 the areas at the two dates and t the number of years:

        - ``area_start``, ``area_end``: S1 and S2;
        - ``net_change``: S2 - S1; ``speed``: (S2 - S1) / t, per year;
        - ``change_rate``: 100 × (S2 - S1) / S1, in % (NaN if S1 = 0);
        - ``annual_rate``: 100 × ln(S2 / S1) / t, in % per year (NaN if S1 or S2 = 0);
        - ``gain``, ``loss``: areas that became, or ceased to be, this class;
        - ``stable``: area of the class at both dates.
        """
        factor = _check_unit(unit)
        rows = []
        for start, end in self.periods():
            m = self._matrix((start, end)) / factor
            t = end - start
            for i, name in enumerate(self._names()):
                s1, s2, same = m[i].sum(), m[:, i].sum(), m[i, i]
                if s1 == 0 and s2 == 0:
                    continue
                rows.append({
                    "class": name, "start": start, "end": end, "area_start": s1, "area_end": s2,
                    "net_change": s2 - s1, "speed": (s2 - s1) / t,
                    "change_rate": 100 * (s2 - s1) / s1 if s1 > 0 else np.nan,
                    "annual_rate": 100 * np.log(s2 / s1) / t if s1 > 0 and s2 > 0 else np.nan,
                    "gain": s2 - same, "loss": s1 - same, "stable": same,
                })
        table = pd.DataFrame(rows)
        table.attrs.update(unit=unit, resolution_m=self._result.resolution)
        return table

    def summary(self, unit: str = "km2") -> pd.DataFrame:
        """
        All classes together, for each period: total area, changed area
        (``changed``), its share (``changed_percent``) and speed
        (``changed_per_year``, ``percent_per_year``).
        """
        factor = _check_unit(unit)
        rows = []
        for start, end in self.periods():
            m = self._matrix((start, end)) / factor
            total, changed, t = m.sum(), m.sum() - np.trace(m), end - start
            share = 100 * changed / total if total else np.nan
            rows.append({"start": start, "end": end, "total": total, "changed": changed, "changed_percent": share,
                         "changed_per_year": changed / t, "percent_per_year": share / t})
        table = pd.DataFrame(rows)
        table.attrs["unit"] = unit
        return table

    def transitions(self, start: Optional[int] = None, end: Optional[int] = None, output: str = "dataframe",
                    unit: str = "km2", percent: bool = False, title: Optional[str] = None,
                    figsize: Optional[Tuple[float, float]] = None) -> Any:
        """
        Transition matrix: rows = class at the first date, columns = class at
        the second one, diagonal = stable areas.

        ``output``: "dataframe" (default) or "heatmap" (needs the extra
        'charts'). ``percent=True``: share of the initial area of each class.
        Default period: first to last date.
        """
        if output not in ("dataframe", "heatmap"):
            raise ValueError("output doit être 'dataframe' ou 'heatmap'")
        pair = self._period(start, end)
        m = self._matrix(pair) / _check_unit(unit)
        used = (m.sum(axis=0) + m.sum(axis=1)) > 0
        names = np.array(self._names(), dtype=object)[used]
        table = pd.DataFrame(m[np.ix_(used, used)], index=pd.Index(names, name=pair[0]),
                             columns=pd.Index(names, name=pair[1]))
        if percent:
            table = 100 * table.div(table.sum(axis=1).replace(0, np.nan), axis=0)
        table.attrs["unit"] = "%" if percent else unit
        if output == "dataframe":
            return table
        from . import _landcover_charts as charts

        words = charts.TEXT[self.landcover.lang]["transitions"]
        default = f"{words} {pair[0]}–{pair[1]} ({'%' if percent else charts.UNIT[unit]})"
        return charts.matrix(self.landcover, table, pair, unit, title or default, figsize)

    def chart(self, kind: str = "sankey", unit: str = "km2", title: Optional[str] = None,
              figsize: Optional[Tuple[float, float]] = None, min_share: float = 0.0) -> Any:
        """
        Chart of the changes (needs ``pip install 'cartograpy[charts]'``).

        ``kind``: "sankey" (transitions between consecutive dates, stable
        areas left out), "bar" (area of each class at each date), "line",
        "gain_loss" (gains, losses and net change over the whole period) or
        "rate" (annual rate of change). ``min_share``: hides the Sankey flows
        smaller than this percentage of all the changes.

        Returns a plutovizu.Chart (``.save()``, ``.show()``).
        """
        if kind not in CHARTS:
            raise ValueError(f"kind inconnu : {kind!r} ({', '.join(CHARTS)})")
        from . import _landcover_charts as charts

        charts.require_plutovizu()
        factor = _check_unit(unit)
        names = self._names()
        flows = []
        for start, end in zip(self.years[:-1], self.years[1:]):
            m = self._matrix((start, end)) / factor
            flows += [{"start": start, "end": end, "from": a, "to": b, "area": m[i, j]}
                      for i, a in enumerate(names) for j, b in enumerate(names) if i != j]
        table = pd.DataFrame(flows, columns=["start", "end", "from", "to", "area"])
        return charts.evolution(self.landcover, kind, unit, self.years, self.areas(unit), table,
                                self.statistics(unit), title, figsize, min_share)

    # ── Maps ───────────────────────────────────────────────────────────────────

    def _display(self, year: int, width: float, resolution: Optional[float]) -> Tuple["RasterTools", "RasterTools"]:
        from . import _landcover_maps as maps

        res = maps.display_resolution(self.landcover, self._geom, width, self.years, resolution)
        if (year, res) not in self._rasters:
            native = self.landcover._native(res, self.years)
            oversample = min(6, max(1, int(round(res / native))))
            years = [year] if self._filter is None else self.years  # a filter compares the dates
            rasters = [_read.read_raster(self.landcover._source, self._geom, y, native, res, "EPSG:4326", oversample)
                       for y in years]
            if self._filter is not None:
                self._filter.apply_rasters([r[0] for r in rasters])
                if rasters[0][0] is not rasters[0][1]:
                    self._filter.apply_rasters([r[1] for r in rasters])
            for y, pair in zip(years, rasters):
                self._rasters[y, res] = pair
        return self._rasters[year, res]

    @staticmethod
    def _save(fig: Figure, path: Optional[Union[str, os.PathLike]], dpi: int) -> Figure:
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(path, dpi=dpi)
        return fig

    def plot(self, orientation: str = "horizontal", title: Optional[str] = None,
             path: Optional[Union[str, os.PathLike]] = None, resolution: Optional[float] = None, grid: bool = True,
             scale_bar: bool = True, north_arrow: bool = True, legend: bool = True, boundary: bool = True,
             width: float = 3.4, dpi: int = 300) -> Figure:
        """
        Land cover maps of the 2 or 3 dates, with one legend.

        ``orientation``: "horizontal" (side by side) or "vertical" (one above
        the other). ``path``: optional image file to write. ``width``: width
        of one map, in inches. Returns the Matplotlib figure.
        """
        from . import _landcover_maps as maps

        lc = self.landcover
        items = []
        for year in self.years:
            major, _ = self._display(year, width, resolution)
            items.append(maps.Panel(maps._positions(lc, major), major.profile["transform"], str(year)))
        present = set(np.unique(np.concatenate([np.unique(p.positions) for p in items])))
        handles = maps.legend_patches([(c.name, c.color) for i, c in enumerate(lc._classes) if i in present])
        fig = maps.panels(lc, self._geom, items, [c.color for c in lc._classes], handles, None, orientation, title,
                          grid, scale_bar, north_arrow, legend, boundary, width, dpi)
        return self._save(fig, path, dpi)

    def plot_changes(self, focus: Optional[ClassKey] = None, pairs: str = "consecutive",
                     orientation: str = "horizontal", title: Optional[str] = None,
                     path: Optional[Union[str, os.PathLike]] = None, resolution: Optional[float] = None,
                     grid: bool = True, scale_bar: bool = True, north_arrow: bool = True, legend: bool = True,
                     boundary: bool = True, width: float = 3.4, dpi: int = 300) -> Figure:
        """
        Maps of the changes between dates, two by two.

        By default, each changed pixel takes the color of its new class.
        ``focus``: name of a class whose losses, gains and stable areas are
        mapped instead. ``pairs``: "consecutive" (default), "all" (adds first
        to last date) or "overall" (first to last date only). Each pixel shows
        the class at its center, so that scattered changes keep their
        proportion. Other arguments: see ``plot()``.
        """
        from . import _landcover_maps as maps

        steps = {"consecutive": list(zip(self.years[:-1], self.years[1:])), "all": self.periods(),
                 "overall": [(self.years[0], self.years[-1])]}
        if pairs not in steps:
            raise ValueError("pairs doit être 'consecutive', 'all' ou 'overall'")
        lc = self.landcover
        words = maps.TEXT[lc.lang]
        n = len(lc._classes)
        target = lc._classes.index(lc._find(focus)) if focus is not None else None
        unusable = np.isin(np.arange(256), lc._source.unusable)
        items = []
        for start, end in steps[pairs]:
            first, second = self._display(start, width, resolution)[1], self._display(end, width, resolution)[1]
            a, b = maps._positions(lc, first), maps._positions(lc, second)
            hidden = (a < 0) | (b < 0) | unusable[first.data[0]] | unusable[second.data[0]]
            if target is None:
                shown = np.where(a == b, n, b)
            else:
                shown = np.select([(a == target) & (b == target), a == target, b == target], [2, 0, 1], default=3)
            items.append(maps.Panel(np.where(hidden, -1, shown), first.profile["transform"], f"{start}–{end}"))
        if target is None:
            colors = [c.color for c in lc._classes] + [maps.UNCHANGED]
            present = set(np.unique(np.concatenate([np.unique(p.positions) for p in items])))
            entries = [(c.name, c.color) for i, c in enumerate(lc._classes) if i in present]
            entries.append((words["unchanged"], maps.UNCHANGED))
            legend_title = words["became"]
        else:
            colors = ["#b2182b", "#2166ac", "#8c8c8c", maps.UNCHANGED]
            entries = [(words["loss"], colors[0]), (words["gain"], colors[1]), (words["stable"], colors[2]),
                       (words["other"], colors[3])]
            legend_title = lc._classes[target].name
        fig = maps.panels(lc, self._geom, items, colors, maps.legend_patches(entries), legend_title, orientation,
                          title, grid, scale_bar, north_arrow, legend, boundary, width, dpi)
        return self._save(fig, path, dpi)
