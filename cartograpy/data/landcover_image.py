"""Land cover maps made from a satellite image, or read from a classified raster."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple, Union

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.warp import Resampling, transform_geom
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry

from . import _classification as _ml
from ._grid import M_PER_DEGREE
from ._landcover_sources import Source, Tile
from .landcover import LandCover, Zone, zone_geometry
from .roi import PALETTE, ROI

if TYPE_CHECKING:
    from ..mapper import Map
    from ..processing.raster import RasterTools
    from .landcover_change import LandCoverChange

NO_YEAR = 0


def _footprint(href: str) -> Tuple[BaseGeometry, float, Any]:
    """Outline (longitude/latitude), pixel size in meters and CRS of a file."""
    with rasterio.open(href) as src:
        outline = box(*src.bounds)
        side = max(src.bounds.right - src.bounds.left, src.bounds.top - src.bounds.bottom)
        geom = shape(transform_geom(src.crs, "EPSG:4326", mapping(outline.segmentize(side / 50))))
        step = abs(src.transform.a)
        if src.crs.is_geographic:
            step *= M_PER_DEGREE
        else:
            step *= src.crs.linear_units_factor[1]
        return geom, step, src.crs


def _source(files: Dict[int, str], legend: Sequence[Tuple[int, str, str]], title: str) -> Tuple[Source, BaseGeometry]:
    """Describes classified files as a product, so that all the methods of ``LandCover`` apply."""
    geom, step, crs = _footprint(next(iter(files.values())))
    cell = box(*geom.bounds)
    source = Source(
        "image", title, tuple(sorted(files)), step, "image", "", "", next(iter(files.values())),
        tuple((code, name, name, color, code) for code, name, color in legend), geographic=crs.is_geographic,
        files=tuple((year, Tile(href, cell)) for year, href in sorted(files.items())),
    )
    return source, geom


class LandCoverMap(LandCover):
    """
    Land cover map of an image, created by ``LandCover.from_image()`` or
    ``LandCover.from_raster()``.

    It has the methods of ``LandCover`` (``legend``, ``group``, ``rename``,
    ``set_colors``, ``statistics``, ``plot``, ``download``); the area is
    optional and defaults to the whole image. ``accuracy()`` gives its quality
    and ``save()`` writes it.
    """

    def __init__(self, *args: Any, **kwargs: Any):
        raise TypeError("Créez la carte avec LandCover.from_image(...) ou LandCover.from_raster(...).")

    @classmethod
    def _build(cls, files: Dict[int, str], legend: Sequence[Tuple[int, str, str]], title: str, lang: str,
               keep: Any = None) -> "LandCoverMap":
        if lang not in ("en", "fr"):
            raise ValueError("lang doit être 'en' ou 'fr'")
        new = object.__new__(cls)
        new.source, new.level, new.lang = "image", 1, lang
        new._source, new._outline = _source(files, legend, title)
        new._classes = new._source.legend(1, lang)
        new._keep = keep  # temporary folder: deleted with the last map using it
        new._trained = None
        new.model = None
        new.features = []
        return new

    _outline: BaseGeometry
    _keep: Any
    _trained: Optional[_ml.Trained]
    model: Any  # trained scikit-learn classifier (None for from_raster)
    features: List[str]  # its variables, in order

    def __repr__(self) -> str:
        return f"LandCoverMap({self._source.title!r}, {len(self._classes)} classes)"

    # ── Creation ───────────────────────────────────────────────────────────────

    @classmethod
    def _from_image(cls, image: Any, roi: Any, method: Any, bands: Optional[Sequence[int]], indices: Sequence[str],
                    band_names: Optional[Dict[str, int]], texture: bool, validation: float,
                    buffer: Optional[float], class_column: Optional[str], max_pixels: Optional[int],
                    year: Optional[int], title: Optional[str], lang: str, random_state: Optional[int],
                    progress: bool, options: Dict[str, Any]) -> "LandCoverMap":
        if not 0 <= validation < 1:
            raise ValueError("validation doit être compris entre 0 et 1 (0.3 = 30 % des ROI)")
        roi = as_roi(roi, class_column)
        areas = roi.to_gdf()
        if areas.empty:
            raise ValueError("Les ROI sont vides : ajoutez des points ou des polygones à chaque classe.")
        stack = _ml.Stack(image, bands)
        features = _ml.Features(stack, indices, band_names, texture)
        names = {c.id: n for n, c in roi._classes.items()}
        colors = {c.id: c.color for c in roi._classes.values()}
        trained = _ml.train(features, _ml.prepare_areas(areas, stack.crs, buffer), names, method, validation,
                            max_pixels, random_state, options, progress)
        used = [c for c in names if c in trained.pixels]
        folder = tempfile.TemporaryDirectory(prefix="cartograpy_", ignore_cleanup_errors=True)
        path = os.path.join(folder.name, "land_cover.tif")
        _ml.predict(features, trained.model, path, {c: colors[c] for c in used}, {c: names[c] for c in used}, progress)
        if title is None:
            first = image[0] if isinstance(image, (list, tuple)) else image
            title = Path(str(first).split("?")[0]).stem if isinstance(first, (str, os.PathLike)) else "image"
        new = cls._build({year if year is not None else NO_YEAR: path},
                         [(c, names[c], colors[c]) for c in used], title, lang, folder)
        new._trained, new.model, new.features = trained, trained.model, features.names
        return new

    @classmethod
    def _from_raster(cls, path: Any, classes: Optional[Dict[int, str]], colors: Optional[Dict[int, str]],
                     year: Optional[int], title: Optional[str], lang: str) -> "LandCoverMap":
        path = str(path)
        with rasterio.open(path) as src:
            if src.crs is None:
                raise ValueError("Le raster n'a pas de CRS.")
            if src.dtypes[0] != "uint8":
                raise ValueError(f"from_raster attend des classes en uint8 (0 = sans donnée), reçu {src.dtypes[0]}.")
            present = np.zeros(256, dtype=bool)
            for _, window in src.block_windows(1):
                present |= np.bincount(src.read(1, window=window).ravel(), minlength=256) > 0
            present[0] = False
            if src.nodata is not None and 0 <= src.nodata <= 255:
                present[int(src.nodata)] = False
            tags = {int(k[6:]): v for k, v in src.tags(1).items() if k.startswith("CLASS_") and k[6:].isdigit()}
            try:
                table = {c: "#%02x%02x%02x" % rgb[:3] for c, rgb in src.colormap(1).items()}
            except ValueError:
                table = {}
        named = {**tags, **{int(k): str(v) for k, v in (classes or {}).items()}}
        codes = [int(c) for c in np.flatnonzero(present)]
        if not codes:
            raise ValueError("Le raster ne contient aucune classe.")
        given = colors or {}
        legend = [(c, named.get(c, str(c)), given.get(c) or table.get(c) or PALETTE[i % len(PALETTE)])
                  for i, c in enumerate(codes)]
        new = cls._build({year if year is not None else NO_YEAR: path}, legend, title or Path(path).stem, lang)
        return new.set_colors({c: color for c, color in given.items() if c in codes}) if given else new  # type: ignore

    # ── LandCover methods, on the whole image by default ───────────────────────

    def _year(self, year: Optional[int]) -> int:
        if self._source.years == (NO_YEAR,):
            return NO_YEAR
        return super()._year(year)

    def _zone(self, zone: Optional[Zone]) -> BaseGeometry:
        if zone is None:
            return self._outline
        geom = zone_geometry(zone)
        if not geom.intersects(self._outline):
            raise ValueError("La zone est en dehors de l'image.")
        return geom.intersection(self._outline)

    def _title(self, year: Optional[int]) -> str:
        words = {"en": "Land cover", "fr": "Occupation du sol"}[self.lang]
        year = self._year(year)
        return f"{words}{f' {year}' if year != NO_YEAR else ''} – {self._source.title}"

    def download(self, zone: Optional[Zone] = None, year: Optional[int] = None,  # type: ignore[override]
                 path: Optional[Union[str, os.PathLike]] = None, resolution: Optional[float] = None,
                 crs: Optional[str] = None) -> "RasterTools":
        """Map as a ``RasterTools`` (and a GeoTIFF with ``path``); see ``LandCover.download()``."""
        return super().download(self._zone(zone), year, path, resolution, crs)

    def statistics(self, zone: Optional[Zone] = None, year: Optional[int] = None,  # type: ignore[override]
                   output: str = "dataframe", unit: str = "ha", resolution: Optional[float] = None,
                   progress: bool = True, **chart_kwargs: Any) -> Any:
        """Area and share of each class (hectares by default); see ``LandCover.statistics()``."""
        if output != "dataframe" and self._source.years == (NO_YEAR,):
            chart_kwargs.setdefault("title", self._title(year))
        return super().statistics(self._zone(zone), year, output, unit, resolution, progress, **chart_kwargs)

    def plot(self, zone: Optional[Zone] = None, year: Optional[int] = None,  # type: ignore[override]
             title: Optional[str] = None, **kwargs: Any) -> "Map":
        """Map of the image, or of an area; see ``LandCover.plot()``."""
        return super().plot(self._zone(zone), year, self._title(year) if title is None else title, **kwargs)

    def multitemporal(self, *args: Any, **kwargs: Any) -> "LandCoverChange":
        raise TypeError("Pour comparer des cartes faites à partir d'images : "
                        "LandCover.compare({2020: carte1, 2024: carte2}).")

    def save(self, path: Union[str, os.PathLike]) -> Path:
        """Writes the map in a GeoTIFF, with the names and colors of the classes."""
        path = Path(path)
        with rasterio.open(self._source.files[-1][1].href) as src:
            data, profile = src.read(), dict(src.profile)
        table = np.zeros(256, dtype="uint8")
        for c in self._classes:
            table[list(c.codes)] = c.value
        from ..processing.raster import RasterTools

        raster = RasterTools((table[data], {**profile, "nodata": 0}))
        self._write(raster, path)
        self._describe(path, self._outline, features=self.features, method=type(self.model).__name__)
        return path

    # ── Quality ────────────────────────────────────────────────────────────────

    @property
    def training(self) -> pd.DataFrame:
        """ROI and pixels used for each class, before any grouping."""
        if self._trained is None:
            raise ValueError("Cette carte ne vient pas de from_image().")
        rows = self._source.rows
        return pd.DataFrame([{"class": r[1], "roi": self._trained.pixels[r[0]][0],
                              "training_pixels": self._trained.pixels[r[0]][1],
                              "validation_pixels": self._trained.pixels[r[0]][2]} for r in rows])

    def accuracy(self, reference: Any = None, output: str = "dataframe", class_column: Optional[str] = None,
                 buffer: Optional[float] = None) -> pd.DataFrame:
        """
        Accuracy of the map, for the current classes.

        Parameters
        ----------
        reference : independent areas (ROI, GeoDataFrame or file) whose classes
            have the names of the map. Default: the ROI kept for validation by
            ``from_image()``, never seen by the classifier.
        output : "dataframe" (per class) or "matrix" (confusion matrix: rows =
            reference, columns = map, in pixels).
        buffer : meters added around the reference points.

        Returns
        -------
        pandas.DataFrame: ``producer_accuracy`` (share of the reference pixels
        well mapped, 1 - omission), ``user_accuracy`` (share of the mapped
        pixels that are right, 1 - commission), ``f1``, ``pixels``, in %. The
        overall accuracy (%) and kappa are in ``.attrs``.
        """
        if output not in ("dataframe", "matrix"):
            raise ValueError("output doit être 'dataframe' ou 'matrix'")
        n = len(self._classes)
        positions = self._positions()
        if reference is None:
            if self._trained is None or not self._trained.confusion.any():
                raise ValueError("Pas de ROI de validation : donnez reference=, ou classez avec validation=0.3.")
            rows, cols = np.nonzero(self._trained.confusion)
            counts = self._trained.confusion[rows, cols]
            a, b = positions[rows], positions[cols]
        else:
            roi = as_roi(reference, class_column)
            unknown = [name for name in roi._classes if name not in {c.name for c in self._classes}]
            if unknown:
                raise ValueError(f"Classes absentes de la carte : {', '.join(unknown)}. Classes de la carte : "
                                 f"{', '.join(c.name for c in self._classes)}.")
            href = self._source.files[-1][1].href
            order = {name: i for i, name in enumerate(c.name for c in self._classes)}
            gdf = roi.to_gdf()
            gdf["class_id"] = gdf["class"].map(order)
            areas = _ml.prepare_areas(gdf, _footprint(href)[2], buffer)
            confusion = _ml.confusion_at(href, areas)
            a, cols = np.nonzero(confusion)
            counts, b = confusion[a, cols], positions[cols]
        matrix = np.zeros((n, n), dtype="int64")
        known = (a >= 0) & (b >= 0)
        np.add.at(matrix, (a[known], b[known]), counts[known])
        if not matrix.any():
            raise ValueError("Aucune zone de référence ne tombe sur la carte.")
        names = [c.name for c in self._classes]
        total, right = matrix.sum(), np.trace(matrix)
        reference_sum, map_sum = matrix.sum(axis=1), matrix.sum(axis=0)
        expected = float((reference_sum * map_sum).sum()) / total**2
        overall = right / total
        scores = {"overall_accuracy": 100 * overall,
                  "kappa": (overall - expected) / (1 - expected) if expected < 1 else np.nan, "pixels": int(total)}
        if output == "matrix":
            table = pd.DataFrame(matrix, index=pd.Index(names, name="reference"),
                                 columns=pd.Index(names, name="map"))
        else:
            with np.errstate(invalid="ignore", divide="ignore"):
                diagonal = np.diag(matrix)
                producer, user = 100 * diagonal / reference_sum, 100 * diagonal / map_sum
                f1 = 200 * diagonal / (reference_sum + map_sum)
            table = pd.DataFrame({"class": names, "producer_accuracy": producer, "user_accuracy": user, "f1": f1,
                                  "pixels": reference_sum})
        table.attrs.update(scores)
        return table


def as_roi(roi: Any, class_column: Optional[str] = None) -> ROI:
    """ROI from what the user gave: ROI, GeoDataFrame or file."""
    if isinstance(roi, ROI):
        return roi
    if isinstance(roi, gpd.GeoDataFrame):
        return ROI.from_gdf(roi, class_column)
    if isinstance(roi, (str, os.PathLike)):
        return ROI.from_file(roi, class_column)
    raise TypeError("roi doit être un ROI, un GeoDataFrame ou un fichier (.gpkg, .geojson, .shp, .csv)")


def compare(maps: Dict[int, LandCoverMap], min_patch: Optional[float], temporal_filter: bool,
            progress: bool) -> "LandCoverChange":
    """Puts classified maps on the same grid and legend, then compares them."""
    from .landcover_change import LandCoverChange

    if len(maps) not in (2, 3):
        raise ValueError(f"La comparaison prend 2 ou 3 cartes, reçu : {len(maps)}.")
    for m in maps.values():
        if not isinstance(m, LandCoverMap):
            raise TypeError("compare attend des cartes de LandCover.from_image() ou LandCover.from_raster().")
    years = sorted(int(y) for y in maps)
    ordered = {int(y): m for y, m in maps.items()}
    first = ordered[years[0]]
    legend: Dict[str, str] = {}
    for y in years:
        for c in ordered[y]._classes:
            legend.setdefault(c.name, c.color)
    codes = {name: i for i, name in enumerate(legend, start=1)}
    folder = tempfile.TemporaryDirectory(prefix="cartograpy_", ignore_cleanup_errors=True)
    files, common = {}, first._outline
    with rasterio.open(first._source.files[-1][1].href) as reference:
        grid = dict(crs=reference.crs, transform=reference.transform, width=reference.width, height=reference.height)
        for y in years:
            m = ordered[y]
            common = common.intersection(m._outline)
            table = np.zeros(256, dtype="uint8")
            for c in m._classes:
                table[list(c.codes)] = codes[c.name]
            files[y] = os.path.join(folder.name, f"{y}.tif")
            with rasterio.open(m._source.files[-1][1].href) as src, \
                    WarpedVRT(src, resampling=Resampling.nearest, src_nodata=0, nodata=0, **grid) as vrt, \
                    rasterio.open(files[y], "w", driver="GTiff", dtype="uint8", count=1, nodata=0, tiled=True,
                                  compress="deflate", **grid) as dst:
                for _, window in dst.block_windows(1):
                    dst.write(table[vrt.read(1, window=window)], 1, window=window)
    if common.is_empty or common.area == 0:
        raise ValueError("Les cartes ne se recouvrent pas.")
    merged = LandCoverMap._build(files, [(codes[n], n, color) for n, color in legend.items()],
                                 " / ".join(dict.fromkeys(ordered[y]._source.title for y in years)), first.lang, folder)
    return LandCoverChange(merged, common, years, None, progress, min_patch, temporal_filter)


