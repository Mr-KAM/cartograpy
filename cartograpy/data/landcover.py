"""Land cover maps: download, statistics, cartography and multi-date analysis."""

from __future__ import annotations

import copy
import difflib
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from cartograpy.provenance import stamp

from . import _landcover_read as _read
from ._landcover_sources import SOURCES, LegendClass, Source
from ._types import BBox

if TYPE_CHECKING:
    from ..mapper import Map
    from ..processing.raster import RasterTools
    from .landcover_change import LandCoverChange
    from .landcover_image import LandCoverMap

logger = logging.getLogger(__name__)

Zone = Union[str, os.PathLike, gpd.GeoDataFrame, gpd.GeoSeries, BaseGeometry, BBox]
ClassKey = Union[str, int]

UNITS = {"m2": 1.0, "ha": 1e4, "km2": 1e6}


def _check_unit(unit: str) -> float:
    if unit not in UNITS:
        raise ValueError(f"unit inconnue : {unit!r} (m2, ha, km2)")
    return UNITS[unit]


def zone_geometry(zone: Zone) -> BaseGeometry:
    """Turns any accepted description of an area into one longitude/latitude polygon."""
    if isinstance(zone, BaseGeometry):
        geom = zone
    elif isinstance(zone, (gpd.GeoDataFrame, gpd.GeoSeries)):
        if len(zone) == 0:
            raise ValueError("La zone fournie est vide.")
        if zone.crs is None:
            raise ValueError("La zone fournie n'a pas de CRS : définissez-le avec .set_crs(...).")
        geom = zone.to_crs(4326).geometry.make_valid().union_all()
    elif isinstance(zone, (str, os.PathLike)):
        if Path(zone).suffix and Path(zone).exists():
            return zone_geometry(gpd.read_file(zone))
        from .boundaries import Bound

        return zone_geometry(Bound().get_admin(str(zone), adm=0, simplified=False))
    elif isinstance(zone, (list, tuple, np.ndarray)) and len(zone) == 4:
        west, south, east, north = (float(v) for v in zone)
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError(f"Emprise invalide {list(zone)} : attendu [ouest, sud, est, nord] en degrés.")
        geom = box(west, south, east, north)
    else:
        raise TypeError(
            "zone doit être un nom de pays, un code ISO, un fichier vectoriel, un GeoDataFrame, une géométrie "
            "shapely (longitude/latitude) ou [ouest, sud, est, nord]."
        )
    if geom.area == 0:
        raise ValueError("La zone doit être une surface (polygone), pas des points ni des lignes.")
    return geom


class LandCover:
    """
    Land cover maps of any area, without an account or an API key.

    Four products are available (see ``sources()``), each with its official
    classes and colors: ``"ghlc"`` (30 m, 2020-2024, crops such as cocoa or
    rubber), ``"esri"`` (10 m, 2017-2025), ``"worldcover"`` (10 m, 2020 and
    2021) and ``"esa_cci"`` (300 m, 1992-2020).

    Parameters
    ----------
    source : key of the product.
    level : 1 for the main groups (default), 2 for all the classes of the
        product. Products with a single level ignore it.
    lang : "en" or "fr", language of the class names and of the maps.
    classes : optional grouping of classes, same as calling ``group()``.
    colors : optional ``{class name: color}``, same as ``set_colors()``.

    Example
    -------
    >>> lc = LandCover("ghlc", level=2)
    >>> lc.statistics("Côte d'Ivoire", 2020)
    >>> lc = lc.group({"Forest": ["Broadleaved deciduous forest, closed",
    ...                           "Broadleaved evergreen forest, closed"]})
    >>> lc.plot("Côte d'Ivoire", 2020).save("land_cover.png")
    """

    def __init__(self, source: str = "ghlc", level: int = 1, lang: str = "en",
                 classes: Optional[Dict[str, Any]] = None, colors: Optional[Dict[ClassKey, str]] = None):
        if source not in SOURCES:
            raise ValueError(f"source inconnue : {source!r}. Disponibles : {', '.join(SOURCES)}")
        if level not in (1, 2):
            raise ValueError("level doit valoir 1 (grands groupes) ou 2 (classes détaillées)")
        if lang not in ("en", "fr"):
            raise ValueError("lang doit être 'en' ou 'fr'")
        self.source = source
        self.level = level
        self.lang = lang
        self._source: Source = SOURCES[source]
        self._classes: Tuple[LegendClass, ...] = self._source.legend(level, lang)
        if classes:
            self._classes = self.group(classes)._classes
        if colors:
            self._classes = self.set_colors(colors)._classes

    def __repr__(self) -> str:
        return f"LandCover(source={self.source!r}, level={self.level}, {len(self._classes)} classes)"

    # ── Products and legend ────────────────────────────────────────────────────

    @staticmethod
    def sources() -> pd.DataFrame:
        """Available products: years, resolution, number of classes, license, citation."""
        return pd.DataFrame([
            {
                "source": s.key, "title": s.title, "first_year": s.years[0], "last_year": s.years[-1],
                "resolution_m": s.resolution, "coverage": s.coverage,
                "classes_level_1": len(s.legend(1, "en")), "classes_level_2": len(s.rows),
                "license": s.license, "notes": s.notes, "citation": s.citation, "url": s.url,
            }
            for s in SOURCES.values()
        ])

    @property
    def years(self) -> List[int]:
        """Years published for this product."""
        return list(self._source.years)

    def legend(self) -> pd.DataFrame:
        """
        Current classes: ``value`` (written in downloaded rasters), ``name``,
        ``color`` and ``codes`` (codes of the product merged into the class).
        """
        return pd.DataFrame(
            [{"value": c.value, "name": c.name, "color": c.color, "codes": list(c.codes)} for c in self._classes]
        )

    def _find(self, key: ClassKey) -> LegendClass:
        """A class by its current name or value, or by its English or French original name."""
        for c in self._classes:
            if (not isinstance(key, str) and c.value == key) or (isinstance(key, str) and c.name == key):
                return c
        if isinstance(key, str):
            wanted = key.strip().casefold()
            for c in self._classes:
                if c.name.casefold() == wanted:
                    return c
            for lang in ("en", "fr"):
                for original in self._source.legend(self.level, lang):
                    if original.name.casefold() == wanted:
                        for c in self._classes:
                            if c.codes == original.codes:
                                return c
        names = [c.name for c in self._classes]
        close = difflib.get_close_matches(str(key), names, n=3, cutoff=0.4)
        hint = f" Proches : {', '.join(close)}." if close else ""
        raise ValueError(f"Classe inconnue : {key!r}.{hint} Classes actuelles : {', '.join(names)}.")

    def _with(self, classes: Iterable[LegendClass]) -> "LandCover":
        new = copy.copy(self)
        new._classes = tuple(classes)
        names = [c.name for c in new._classes]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ValueError(
                f"Nom de classe en double : {', '.join(twice)}. Ajoutez la classe existante au regroupement."
            )
        return new

    def group(self, mapping: Dict[str, Union[ClassKey, Sequence[ClassKey]]],
              colors: Optional[Dict[ClassKey, str]] = None, others: str = "keep") -> "LandCover":
        """
        Merges classes, and returns a new ``LandCover`` (this one is unchanged).

        Parameters
        ----------
        mapping : ``{new class: [classes to merge]}``. Classes are given by
            name (current, English or French) or by value. A single class in
            the list simply renames it.
        colors : ``{new class: color}``; by default a group takes the color
            of its first class.
        others : what to do with the classes that are not mentioned: "keep"
            (default), "drop" (excluded from maps and statistics) or any other
            text, used as the name of a class gathering them (gray).

        Example
        -------
        >>> lc.group({"Tree crops": ["Cocoa", "Rubber", "Oil palm", "Coffee"]},
        ...          colors={"Tree crops": "#6e4b3a"}, others="Other land")
        """
        taken: Dict[int, str] = {}
        merged: Dict[int, LegendClass] = {}
        for name, keys in mapping.items():
            members = [self._find(k) for k in ([keys] if isinstance(keys, (str, int, np.integer)) else keys)]
            if not members:
                raise ValueError(f"Le regroupement {name!r} ne contient aucune classe.")
            for m in members:
                if m.value in taken:
                    raise ValueError(f"La classe {m.name!r} est à la fois dans {taken[m.value]!r} et {name!r}.")
                taken[m.value] = name
            codes = tuple(code for m in members for code in m.codes)
            merged[members[0].value] = LegendClass(members[0].value, name, members[0].color, codes)
        rest = [c for c in self._classes if c.value not in taken]
        # a group takes the place of its first member, so the legend keeps its order
        result = [merged.get(c.value, c) for c in self._classes if c.value in merged or c.value not in taken]
        if others != "keep":
            result = [c for c in result if c.value in merged]
            if others != "drop" and rest:
                result.append(LegendClass(rest[0].value, others, "#bdbdbd", tuple(k for c in rest for k in c.codes)))
        new = self._with(result)
        return new.set_colors(colors) if colors else new

    def rename(self, mapping: Dict[ClassKey, str]) -> "LandCover":
        """
        Renames classes (``{current name or value: new name}``) and returns a
        new ``LandCover``. Use ``group()`` to merge several classes.
        """
        names = {self._find(k).value: str(v) for k, v in mapping.items()}
        return self._with(c._replace(name=names.get(c.value, c.name)) for c in self._classes)

    def set_colors(self, mapping: Dict[ClassKey, str]) -> "LandCover":
        """Changes the color of classes (``{name or value: color}``) and returns a new ``LandCover``."""
        from matplotlib.colors import to_hex

        colors = {self._find(k).value: to_hex(v) for k, v in mapping.items()}
        return self._with(c._replace(color=colors.get(c.value, c.color)) for c in self._classes)

    def _positions(self) -> np.ndarray:
        """Product code -> position of its class in the legend (-1: not in the legend)."""
        table = np.full(256, -1)
        for i, c in enumerate(self._classes):
            table[list(c.codes)] = i
        return table

    # ── Reading ────────────────────────────────────────────────────────────────

    def _year(self, year: Optional[int]) -> int:
        year = self._source.years[-1] if year is None else int(year)
        if year not in self._source.years:
            years = self._source.years
            raise ValueError(f"{self._source.title} : année {year} non disponible ({years[0]}-{years[-1]}).")
        return year

    def _native(self, resolution: Optional[float], years: Sequence[int]) -> float:
        """Resolution of the files to read: the main product, or its finer version when asked."""
        native = self._source.resolution
        if resolution is not None:
            if resolution <= 0:
                raise ValueError("resolution doit être positive (en mètres)")
            if resolution < native:
                finer = [self._source.finer_resolution(y) for y in years]
                if len(years) == 1 and finer[0] is not None and resolution >= finer[0]:
                    return finer[0]
                raise ValueError(
                    f"{self._source.title} est à {native:g} m pour {', '.join(map(str, years))} : "
                    f"resolution={resolution:g} n'est pas possible."
                )
        return native

    def _codes(self, zone: Zone, year: int, resolution: Optional[float], crs: Optional[str],
               majority: bool = True) -> Tuple["RasterTools", "RasterTools"]:
        native = self._native(resolution, [year])
        ratio = (resolution or native) / native
        oversample = min(6, max(1, int(round(ratio)))) if majority else 1
        return _read.read_raster(self._source, zone_geometry(zone), year, native, resolution, crs, oversample)

    def _describe(self, obj: Any, zone: Zone, **parameters: Any) -> Any:
        parameters.update(source=self.source, zone=zone,
                          classes={c.name: list(c.codes) for c in self._classes})
        return stamp(obj, self._source.title, self._source.url, parameters, self._source.license)

    def download(self, zone: Zone, year: Optional[int] = None, path: Optional[Union[str, os.PathLike]] = None,
                 resolution: Optional[float] = None, crs: Optional[str] = None) -> "RasterTools":
        """
        Land cover of an area as a raster, clipped to its outline.

        Parameters
        ----------
        zone : country name or ISO code, vector file, GeoDataFrame, shapely
            geometry (longitude/latitude) or [west, south, east, north].
        year : year of the map (default: the latest one).
        path : optional GeoTIFF to write. Class names and colors are stored in
            the file (QGIS displays the right colors), and the source in
            ``<path>.provenance.json``.
        resolution : pixel size in meters (default: that of the product). A
            coarser pixel takes the majority class. For ``"ghlc"`` in 2020,
            ``resolution=10`` reads the 10 m map.
        crs : output CRS (default: that of the product; EPSG:4326 when the
            area spans several UTM zones of the "esri" product).

        Returns
        -------
        RasterTools : class values (see ``legend()``), 0 = no data. The legend
            is also available as ``result.legend``.
        """
        year = self._year(year)
        codes, _ = self._codes(zone, year, resolution, crs)
        table = np.zeros(256, dtype="uint8")
        for c in self._classes:
            table[list(c.codes)] = c.value
        codes._data = table[codes.data]
        result: Any = codes
        result.legend = self.legend()
        self._describe(result, zone, year=year, resolution=resolution)
        if path is not None:
            self._write(result, Path(path))
            self._describe(Path(path), zone, year=year, resolution=resolution)
        return result

    def _write(self, raster: "RasterTools", path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        profile = {**raster.profile, "driver": "GTiff", "compress": "deflate", "tiled": True,
                   "blockxsize": 256, "blockysize": 256}
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(raster.data)
            colormap = {c.value: tuple(int(c.color[i:i + 2], 16) for i in (1, 3, 5)) + (255,) for c in self._classes}
            dst.write_colormap(1, {0: (0, 0, 0, 0), **colormap})
            dst.update_tags(1, **{f"CLASS_{c.value}": c.name for c in self._classes})
            dst.update_tags(SOURCE=self._source.title, CITATION=self._source.citation, LICENSE=self._source.license)

    # ── Statistics ─────────────────────────────────────────────────────────────

    def statistics(self, zone: Zone, year: Optional[int] = None, output: str = "dataframe", unit: str = "km2",
                   resolution: Optional[float] = None, progress: bool = True, **chart_kwargs: Any) -> Any:
        """
        Area and share of each class in an area.

        Areas are computed on the pixels of the product (not on a reduced
        map), with their true ground area.

        Parameters
        ----------
        zone, year : see ``download()``.
        output : "dataframe" (default), "pie" or "bar". Charts need plutovizu
            (``pip install 'cartograpy[charts]'``) and have ``.save()``.
        unit : "km2" (default), "ha" or "m2".
        resolution : in meters; a coarser value reads the overviews of the
            files: much faster on large areas, but approximate.
        chart_kwargs : ``title``, ``figsize``, and ``min_percent`` (pie: smaller
            classes are gathered, default 2).

        Returns
        -------
        pandas.DataFrame (``class``, ``area``, ``percent``; largest first) or
        plutovizu.Chart (the table is then ``chart.data``).
        """
        if output not in ("dataframe", "pie", "bar"):
            raise ValueError("output doit être 'dataframe', 'pie' ou 'bar'")
        factor = _check_unit(unit)
        if output != "dataframe":
            from . import _landcover_charts as charts

            charts.require_plutovizu()
        year = self._year(year)
        native = self._native(resolution, [year])
        result = _read.tabulate(self._source, zone_geometry(zone), [year], native, resolution, progress)
        table = self._table(result.areas[year] / factor)
        table.attrs.update(unit=unit, year=year, resolution_m=result.resolution, excluded=result.excluded / factor)
        self._describe(table, zone, year=year, resolution=resolution)
        if output == "dataframe":
            return table
        return charts.composition(self, table, output, year, unit, **chart_kwargs)

    def _group_areas(self, by_code: np.ndarray) -> np.ndarray:
        """Areas by product code (last axes) -> areas by class of the legend."""
        positions = self._positions()
        select = np.zeros((len(self._classes), 256))
        used = positions >= 0
        select[positions[used], np.flatnonzero(used)] = 1
        return select @ by_code @ select.T if by_code.ndim == 2 else select @ by_code

    def _table(self, by_code: np.ndarray) -> pd.DataFrame:
        areas = self._group_areas(by_code)
        table = pd.DataFrame({"class": [c.name for c in self._classes], "area": areas})
        table = table[table["area"] > 0].sort_values("area", ascending=False, ignore_index=True)
        table["percent"] = 100 * table["area"] / table["area"].sum()
        return table

    # ── Maps ───────────────────────────────────────────────────────────────────

    def plot(self, zone: Zone, year: Optional[int] = None, title: Optional[str] = None,
             resolution: Optional[float] = None, grid: bool = True, scale_bar: bool = True,
             north_arrow: bool = True, legend: bool = True, boundary: bool = True, percent: bool = False,
             width: float = 7.0, dpi: int = 300) -> "Map":
        """
        Land cover map of an area.

        Parameters
        ----------
        zone, year : see ``download()``; ``zone`` is the limit of the map.
        title : default: product and year; "" for none.
        resolution : pixel size in meters (default: suited to the figure).
        grid, scale_bar, north_arrow, legend, boundary : map elements.
        percent : adds the share of each class (of the displayed pixels) to
            the legend.
        width : width of the map in inches, legend not included.

        Returns
        -------
        Map : still editable (``add_polygons``, ``add_text``...); ``.save()``
            or ``.show()`` it.
        """
        from . import _landcover_maps as maps

        year = self._year(year)
        geom = zone_geometry(zone)
        major, _ = self._codes(geom, year, maps.display_resolution(self, geom, width, [year], resolution),
                               "EPSG:4326")
        return maps.single(self, geom, major, year, title, grid, scale_bar, north_arrow, legend, boundary,
                           percent, width, dpi)

    def multitemporal(self, zone: Zone, years: Sequence[int], resolution: Optional[float] = None,
                      progress: bool = True, min_patch: Optional[float] = None,
                      temporal_filter: bool = False) -> "LandCoverChange":
        """
        Compares 2 or 3 dates of an area.

        Returns a ``LandCoverChange``: side by side maps (``plot``), maps of
        the changes (``plot_changes``), indicators (``statistics``,
        ``summary``), transition matrix (``transitions``) and charts
        (``chart``). ``resolution`` (meters): coarser and faster, but
        approximate, areas.

        Two optional filters reduce the false changes due to classification
        errors (group the classes first, the filters use the current ones):

        - ``min_patch`` (hectares): patches of changed pixels smaller than
          this are ignored, the previous class is kept;
        - ``temporal_filter`` (3 dates): a pixel that changes at the second
          date and returns to its first class at the third is left unchanged.

        Example
        -------
        >>> evo = LandCover("ghlc", level=2).multitemporal("CIV", [2020, 2022, 2024])
        >>> evo.statistics()
        >>> evo.chart("sankey").save("transitions.png")
        """
        from .landcover_change import LandCoverChange

        return LandCoverChange(self, zone, years, resolution, progress, min_patch, temporal_filter)

    # ── Maps made from an image ────────────────────────────────────────────────

    @staticmethod
    def from_image(image: Any, roi: Any, method: Any = "random_forest", bands: Optional[Sequence[int]] = None,
                   indices: Sequence[str] = (), band_names: Optional[Dict[str, int]] = None, texture: bool = False,
                   validation: float = 0.3, buffer: Optional[float] = None, class_column: Optional[str] = None,
                   max_pixels: Optional[int] = 5000, year: Optional[int] = None, title: Optional[str] = None,
                   lang: str = "en", random_state: Optional[int] = 0, progress: bool = True,
                   **options: Any) -> "LandCoverMap":
        """
        Land cover map of a satellite image, from training areas (supervised
        classification). Needs ``pip install 'cartograpy[classification]'``.

        Parameters
        ----------
        image : georeferenced file (one or several bands), RasterTools, or list
            of files, one per band for instance: they are put on the grid of the
            first one.
        roi : training areas: ``ROI``, GeoDataFrame, or file (GeoPackage,
            GeoJSON, Shapefile, CSV of points).
        method : "random_forest", "svm", "gradient_boosting", or a scikit-learn
            classifier. ``options`` are passed to it (``n_estimators=500``).
        bands : bands used, numbered from 1 (default: all).
        indices : spectral indices added to the bands: "ndvi", "gndvi", "ndre",
            "ndwi", "mndwi", "ndmi", "ndbi", "nbr".
        band_names : numbers of the bands they need, for instance
            ``{"green": 2, "red": 3, "nir": 4}``.
        texture : adds the local mean and standard deviation (5 × 5 pixels) of
            each band; useful with a single band.
        validation : share of the ROI of each class kept to measure the
            accuracy. Whole ROI are set aside, not pixels: neighboring pixels
            look alike and would overestimate the accuracy.
        buffer : a point stands for the pixel that contains it; ``buffer=20``
            takes the pixels within 20 m.
        class_column : column of the classes, if ``roi`` is a file or GeoDataFrame.
        max_pixels : most training pixels per class, drawn at random.
        year, title : for the titles.

        Returns
        -------
        LandCoverMap : ``plot()``, ``statistics()``, ``accuracy()``, ``save()``,
            ``group()``...

        Example
        -------
        >>> land = LandCover.from_image("sentinel2.tif", "roi.gpkg", indices=["ndvi"],
        ...                             band_names={"red": 3, "nir": 4})
        >>> land.accuracy()
        >>> land.plot().save("map.png")
        """
        from .landcover_image import LandCoverMap

        return LandCoverMap._from_image(image, roi, method, bands, indices, band_names, texture, validation, buffer,
                                        class_column, max_pixels, year, title, lang, random_state, progress, options)

    @staticmethod
    def from_raster(path: Union[str, os.PathLike], classes: Optional[Dict[int, str]] = None,
                    colors: Optional[Dict[int, str]] = None, year: Optional[int] = None,
                    title: Optional[str] = None, lang: str = "en") -> "LandCoverMap":
        """
        Opens a classified raster (uint8, 0 = no data), for instance written by
        ``save()``. ``classes`` and ``colors`` (``{code: name}``, ``{code: color}``)
        are only needed if the file does not contain them.
        """
        from .landcover_image import LandCoverMap

        return LandCoverMap._from_raster(path, classes, colors, year, title, lang)

    @staticmethod
    def compare(maps: Dict[int, "LandCoverMap"], min_patch: Optional[float] = None, temporal_filter: bool = False,
                progress: bool = True) -> "LandCoverChange":
        """
        Compares 2 or 3 maps made from images, ``{2020: map1, 2024: map2}``.

        Classes are matched by name, and the maps put on the grid of the oldest
        one. See ``multitemporal()`` for the filters and the result.
        """
        from .landcover_image import compare

        return compare(maps, min_patch, temporal_filter, progress)
