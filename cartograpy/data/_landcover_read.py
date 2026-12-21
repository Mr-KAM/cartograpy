"""Reading of land cover products: areas in full resolution, and rasters for display or download."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import pyproj
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject, transform_bounds, transform_geom
from rasterio.windows import Window
from scipy import ndimage
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep
from tqdm import tqdm

from ..processing.raster import RasterTools, geodesic_row_areas
from . import _grid
from ._http import ServiceError
from ._landcover_sources import Source, Tile

logger = logging.getLogger(__name__)

WINDOW = 4096  # pixels: size of the blocks read by each worker
WORKERS = 4
MAX_PIXELS = 400_000_000  # largest raster built in memory


class Tabulation(NamedTuple):
    """Areas in m² by product code: per year, and per pair of years."""

    areas: Dict[int, np.ndarray]  # year -> (256,)
    pairs: Dict[Tuple[int, int], np.ndarray]  # (year1, year2) -> (256, 256)
    excluded: float  # m² without a usable class for every year
    resolution: float  # m, resolution actually read
    filtered: float = 0.0  # m² whose class was corrected at one date or more by the filter


class ChangeFilter(NamedTuple):
    """Removes the changes that are probably classification errors (see ``LandCover.multitemporal``)."""

    positions: np.ndarray  # (256,) class of each product code: only changes of class count
    min_area: float  # m², smallest patch of changed pixels kept
    temporal: bool  # drops A -> B -> A
    unusable: Tuple[int, ...] = ()  # codes that are not a land cover (clouds)

    def min_pixels(self, pixel_area: float) -> int:
        return max(1, int(np.ceil(self.min_area / pixel_area - 1e-6)))

    def apply(self, codes: List[np.ndarray], min_pixels: int) -> List[np.ndarray]:
        """Codes of the successive dates (0 = no data), corrected."""
        usable = np.logical_and.reduce([(c > 0) & ~np.isin(c, self.unusable) for c in codes])
        out = list(codes)
        if self.temporal:
            first, middle, last = (self.positions[c] for c in out)
            out[1] = np.where(usable & (first == last) & (middle != first), out[0], out[1])
        if min_pixels > 1:
            for i in range(1, len(out)):
                changed = usable & (self.positions[out[i]] != self.positions[out[i - 1]])
                patches, _ = ndimage.label(changed, structure=np.ones((3, 3)))
                small = np.bincount(patches.ravel()) < min_pixels
                small[0] = False
                out[i] = np.where(small[patches], out[i - 1], out[i])
        return out

    def apply_rasters(self, rasters: List[RasterTools]) -> None:
        """Same, in place, on rasters in degrees read for a map."""
        transform = rasters[0].profile["transform"]
        height = rasters[0].data.shape[1]
        pixel = float(geodesic_row_areas(transform, height)[height // 2])
        for raster, data in zip(rasters, self.apply([r.data[0] for r in rasters], self.min_pixels(pixel))):
            raster._data = data[np.newaxis]


def _is_missing(error: Exception) -> bool:
    """A tile that does not exist (open sea) is not an outage."""
    return "404" in str(error)


def _service_error(source: Source, error: Exception) -> ServiceError:
    return ServiceError(
        f"{source.title} est injoignable ({error}) : vérifiez la connexion internet, puis réessayez.", source.title
    )


def _tiles(source: Source, geom: BaseGeometry, year: int, resolution: float) -> List[Tile]:
    area = prep(geom)
    return [t for t in source.tiles(geom.bounds, year, resolution) if area.intersects(t.cell)]


def _overview(src: Any, native: float, resolution: float) -> Optional[int]:
    """Index of the coarsest embedded overview not coarser than ``resolution`` (None: full resolution)."""
    level = None
    for i, factor in enumerate(src.overviews(1)):
        if native * factor <= resolution * 1.001:
            level = i
    return level


def _open(href: str, level: Optional[int]) -> Any:
    return rasterio.open(href) if level is None else rasterio.open(href, overview_level=level)


def _project(geom: BaseGeometry, crs: Any) -> BaseGeometry:
    """Reprojects a longitude/latitude geometry, with extra vertices on long edges."""
    if rasterio.crs.CRS.from_user_input(crs).is_geographic:
        return geom
    return shape(transform_geom("EPSG:4326", crs, mapping(geom.segmentize(0.05)))).buffer(0)


def _pixel_areas(src: Any, window: Window) -> np.ndarray:
    """True area (m²) of the pixels of each row of a window."""
    transform = src.window_transform(window)
    height = int(window.height)
    if src.crs.is_geographic:
        return geodesic_row_areas(transform, height)
    x, y = transform * (window.width / 2, window.height / 2)
    crs = pyproj.CRS.from_user_input(src.crs)
    lon, lat = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(x, y)
    scale = pyproj.Proj(crs).get_factors(lon, lat).areal_scale  # corrects the distortion of the projection
    return np.full(height, abs(transform.a * transform.e) / scale)


def tabulate(source: Source, geom: BaseGeometry, years: Sequence[int], native: float,
             resolution: Optional[float] = None, progress: bool = True,
             change_filter: Optional[ChangeFilter] = None) -> Tabulation:
    """Areas per class (and per transition) inside ``geom``, window by window.

    With several years, only the pixels with a usable class every year are counted, so
    that net changes are exactly gains minus losses.
    """
    years = list(years)
    resolution = max(resolution or native, native)
    lut = source.lut(native)
    if len(years) > 1:
        lut[np.isin(lut, source.unusable)] = 0
    per_year = {y: _tiles(source, geom, y, native) for y in years}
    n_tiles = {len(t) for t in per_year.values()}
    if n_tiles == {0}:
        raise ValueError(f"{source.title} ne couvre pas cette zone.")
    if len(n_tiles) > 1:
        raise RuntimeError(f"{source.title} : les fichiers des années {years} ne se correspondent pas.")

    jobs: List[Tuple[List[str], Optional[int], Window, Any]] = []
    min_pixels = 0  # smallest patch kept by the filter: the same number in every window
    actual = native
    found = 0
    with rasterio.Env(**_grid.GDAL_OPTIONS):
        for i, tile in enumerate(per_year[years[0]]):
            hrefs = [per_year[y][i].href for y in years]
            try:
                grids = []
                with rasterio.open(hrefs[0]) as full:
                    level = _overview(full, native, resolution)
                    if level is not None:
                        actual = native * full.overviews(1)[level]
                for href in hrefs:
                    with _open(href, level) as src:
                        grids.append((src.crs, src.transform, src.width, src.height))
                        crs, transform, width, height = grids[-1]
            except rasterio.errors.RasterioIOError as e:
                if _is_missing(e):
                    logger.debug("Tuile absente (hors des terres émergées ?) : %s", hrefs[0])
                    continue
                raise _service_error(source, e) from e
            if any(g != grids[0] for g in grids[1:]):
                raise RuntimeError(f"{source.title} : les grilles des années {years} diffèrent.")
            found += 1
            if change_filter is not None and not min_pixels:
                lon, lat = geom.representative_point().coords[0]
                if not crs.is_geographic:
                    lon, lat = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
                row = int(np.clip((lat - transform.f) / transform.e, 0, height - 1))
                with _open(hrefs[0], level) as src:
                    min_pixels = change_filter.min_pixels(float(_pixel_areas(src, Window(0, row, 1, 1))[0]))
                if min_pixels > 1000:
                    raise ValueError("min_patch est trop grand pour cette résolution (1000 pixels au plus).")
            piece = _project(geom.intersection(tile.cell), crs)
            if piece.is_empty:
                continue
            inside = prep(piece)
            x0, y0, x1, y1 = piece.bounds
            c0 = max(0, int((x0 - transform.c) / transform.a) // WINDOW * WINDOW)
            r0 = max(0, int((y1 - transform.f) / transform.e) // WINDOW * WINDOW)
            for r in range(r0, min(height, int((y0 - transform.f) / transform.e) + 1), WINDOW):
                for c in range(c0, min(width, int((x1 - transform.c) / transform.a) + 1), WINDOW):
                    w = Window(c, r, min(WINDOW, width - c), min(WINDOW, height - r))
                    cell = box(*rasterio.windows.bounds(w, transform))
                    if inside.intersects(cell):
                        jobs.append((hrefs, level, w, None if inside.contains(cell) else piece))
    if not found:
        raise ValueError(f"{source.title} ne publie aucun fichier pour cette zone ({years[0]}).")

    def count(job: Tuple[List[str], Optional[int], Window, Any]) -> Tuple[list, list, float, float]:
        hrefs, level, window, piece = job
        codes = []
        # The filter needs the neighborhood: a patch smaller than min_pixels extends less than
        # min_pixels away, and each date depends on the previous one.
        pad = min_pixels * (len(hrefs) - 1) if min_pixels > 1 else 0
        with rasterio.Env(**_grid.GDAL_OPTIONS):
            for href in hrefs:
                with _open(href, level) as src:
                    c0, r0 = max(0, window.col_off - pad), max(0, window.row_off - pad)
                    c1 = min(src.width, window.col_off + window.width + pad)
                    r1 = min(src.height, window.row_off + window.height + pad)
                    codes.append(lut[src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0))])
                    transform = src.window_transform(window)
                    row_area = _pixel_areas(src, window)
        touched = None
        if change_filter is not None:
            core = (slice(window.row_off - r0, window.row_off - r0 + window.height),
                    slice(window.col_off - c0, window.col_off - c0 + window.width))
            raw = [c[core] for c in codes]
            codes = [c[core] for c in change_filter.apply(codes, min_pixels)]
            touched = np.logical_or.reduce([a != b for a, b in zip(raw, codes)])
        inside = (np.ones(codes[0].shape, dtype=bool) if piece is None else
                  geometry_mask([piece], codes[0].shape, transform, invert=True))
        usable = inside & np.logical_and.reduce([c > 0 for c in codes])
        lost = float(((inside & ~usable).sum(axis=1) * row_area).sum())
        corrected = 0.0 if touched is None else float(((usable & touched).sum(axis=1) * row_area).sum())
        # codes renumbered 0..k-1 to keep the counting tables small
        present = np.flatnonzero(np.bincount(np.concatenate([np.bincount(c.ravel(), minlength=256).nonzero()[0]
                                                             for c in codes]), minlength=256))
        k = len(present)
        compact = np.zeros(256, dtype="int64")
        compact[present] = np.arange(k)
        rows = np.nonzero(usable)[0]
        small = [compact[c[usable]] for c in codes]
        height = len(row_area)

        def add_up(index: np.ndarray, size: int) -> np.ndarray:
            return row_area @ np.bincount(rows * size + index, minlength=height * size).reshape(height, size)

        singles, doubles = [], []
        for s in small:
            table = np.zeros(256)
            table[present] = add_up(s, k)
            singles.append(table)
        for a, b in combinations(range(len(small)), 2):
            matrix = np.zeros((256, 256))
            matrix[np.ix_(present, present)] = add_up(small[a] * k + small[b], k * k).reshape(k, k)
            doubles.append(matrix)
        return singles, doubles, lost, corrected

    areas = {y: np.zeros(256) for y in years}
    pairs = {p: np.zeros((256, 256)) for p in combinations(years, 2)}
    excluded = filtered = 0.0
    try:
        with ThreadPoolExecutor(WORKERS) as pool:
            results = tqdm(pool.map(count, jobs), total=len(jobs), desc=f"{source.key} {'-'.join(map(str, years))}",
                           disable=not progress or len(jobs) < 12, leave=False)
            for singles, doubles, lost, corrected in results:
                for y, s in zip(years, singles):
                    areas[y] += s
                for p, d in zip(combinations(years, 2), doubles):
                    pairs[p] += d
                excluded += lost
                filtered += corrected
    except rasterio.errors.RasterioIOError as e:
        raise _service_error(source, e) from e
    return Tabulation(areas, pairs, excluded, actual, filtered)


def read_raster(source: Source, geom: BaseGeometry, year: int, native: float, resolution: Optional[float] = None,
                crs: Optional[str] = None, oversample: int = 1) -> Tuple[RasterTools, RasterTools]:
    """Codes of one year on a regular grid, clipped to ``geom`` (0 = no data).

    Returns two rasters on the same grid: the majority class of ``oversample`` × ``oversample``
    samples per pixel (what a map shows best), and the class at the center of the pixel
    (keeps the proportions of scattered changes). They are the same when ``oversample=1``.
    """
    tiles = _tiles(source, geom, year, native)
    if not tiles:
        raise ValueError(f"{source.title} ne couvre pas cette zone.")
    origin = (0.0, 0.0)
    with rasterio.Env(**_grid.GDAL_OPTIONS):
        crss, transforms = [], []
        for tile in tiles:
            try:
                with rasterio.open(tile.href) as src:
                    crss.append(src.crs)
                    transforms.append(src.transform)
            except rasterio.errors.RasterioIOError as e:
                if not _is_missing(e):
                    raise _service_error(source, e) from e
    if not crss:
        raise ValueError(f"{source.title} ne publie aucun fichier pour cette zone ({year}).")
    shared = crss[0] if all(c == crss[0] for c in crss) else rasterio.crs.CRS.from_epsg(4326)
    out_crs = rasterio.crs.CRS.from_user_input(crs) if crs else shared
    if out_crs == crss[0]:
        origin = (transforms[0].c, transforms[0].f)
        native_step = transforms[0].a
    else:
        native_step = _grid.to_crs_units(native, out_crs)
    step = native_step * max((resolution or native) / native, 1.0)
    area = _project(geom, out_crs)
    bounds = area.bounds if out_crs.is_geographic else transform_bounds("EPSG:4326", out_crs, *geom.bounds)
    transform, height, width = _grid.make_grid(bounds, step, origin)
    pixels = height * width
    while oversample > 1 and pixels * oversample**2 > MAX_PIXELS:  # fewer samples per pixel rather than an error
        oversample -= 1
    if pixels > MAX_PIXELS:
        advice = (resolution or native) * (pixels / MAX_PIXELS) ** 0.5
        raise ValueError(
            f"Raster trop grand pour la mémoire ({pixels / 1e6:,.0f} millions de pixels) : demandez une "
            f"résolution plus grossière, par exemple resolution={int(advice // 10 + 1) * 10}, ou une zone plus petite."
        )
    fine = transform * transform.scale(1 / oversample)
    raw_fill = 255 if source.key == "ghlc" else 0
    try:
        data, _ = _grid.mosaic([t.href for t in tiles], fine, height * oversample, width * oversample, out_crs,
                               raw_fill, "uint8", "nearest", _is_missing)
    except rasterio.errors.RasterioIOError as e:
        raise _service_error(source, e) from e
    data = source.lut(native)[data]
    if oversample > 1:
        middle = oversample // 2
        center = data[middle::oversample, middle::oversample].copy()
        major = np.zeros((height, width), dtype="uint8")
        reproject(data, major, src_transform=fine, src_crs=out_crs, dst_transform=transform, dst_crs=out_crs,
                  src_nodata=0, dst_nodata=0, resampling=Resampling.mode)
    else:
        center = major = data
    outside = geometry_mask([area], (height, width), transform)
    profile = dict(driver="GTiff", dtype="uint8", count=1, height=height, width=width, crs=out_crs,
                   transform=transform, nodata=0)

    def wrap(values: np.ndarray) -> RasterTools:
        return RasterTools((np.where(outside, 0, values).astype("uint8")[np.newaxis], profile))

    return wrap(major), wrap(center)
