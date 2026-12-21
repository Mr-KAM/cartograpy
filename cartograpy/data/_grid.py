"""Shared helpers to assemble (remote) raster tiles on one grid."""

from __future__ import annotations

import math
from typing import Any, List, Optional, Sequence, Tuple

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from rasterio.warp import Resampling, transform_bounds
from rasterio.windows import Window

M_PER_DEGREE = 111_320.0

# rasterio.Env options: rasterio environments are per thread, so every reader enters its own.
GDAL_OPTIONS = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MAX_RETRY": 4,
    "GDAL_HTTP_RETRY_DELAY": 1,
    "GDAL_NUM_THREADS": "ALL_CPUS",
}

Bounds = Tuple[float, float, float, float]


def to_crs_units(resolution_m: float, crs: Any) -> float:
    """Converts a resolution in meters to the units of ``crs`` (degrees or meters)."""
    return resolution_m / M_PER_DEGREE if rasterio.crs.CRS.from_user_input(crs).is_geographic else resolution_m


def make_grid(bounds: Bounds, res: float, origin: Tuple[float, float] = (0.0, 0.0)) -> Tuple[Affine, int, int]:
    """Grid (transform, height, width) of step ``res`` covering ``bounds``, aligned on ``origin``."""
    x0, y0 = origin
    eps = 1e-6
    c0 = math.floor((bounds[0] - x0) / res + eps)
    c1 = math.ceil((bounds[2] - x0) / res - eps)
    r0 = math.floor((y0 - bounds[3]) / res + eps)
    r1 = math.ceil((y0 - bounds[1]) / res - eps)
    return Affine(res, 0, x0 + c0 * res, 0, -res, y0 - r0 * res), max(r1 - r0, 1), max(c1 - c0, 1)


def _overlap_window(src: Any, transform: Affine, height: int, width: int, crs: Any) -> Optional[Window]:
    """Window of the target grid covered by ``src`` (None if they do not overlap).

    The target bounds are projected into the CRS of the tile and compared there: a tile
    crossing the antimeridian has a longitude/latitude bbox of [-180, 180] and would
    otherwise be selected for any place on its latitude.
    """
    left, top = transform.c, transform.f
    right, bottom = left + width * transform.a, top + height * transform.e
    try:
        b = transform_bounds(crs, src.crs, left, bottom, right, top)
    except Exception:  # the area is outside the validity domain of the tile projection
        return None
    s = src.bounds
    if not all(math.isfinite(v) for v in b) or b[0] >= s.right or b[2] <= s.left or b[1] >= s.top or b[3] <= s.bottom:
        return None
    if src.crs == rasterio.crs.CRS.from_user_input(crs):
        t = tuple(s)
    else:
        t = transform_bounds(src.crs, crs, max(b[0], s.left), max(b[1], s.bottom), min(b[2], s.right), min(b[3], s.top))
    c0 = max(0, math.floor((t[0] - left) / transform.a) - 1)
    c1 = min(width, math.ceil((t[2] - left) / transform.a) + 1)
    r0 = max(0, math.floor((top - t[3]) / -transform.e) - 1)
    r1 = min(height, math.ceil((top - t[1]) / -transform.e) + 1)
    return Window(c0, r0, c1 - c0, r1 - r0) if c1 > c0 and r1 > r0 else None


def _coarser_level(src: Any, step: float, crs: Any) -> Optional[int]:
    """Embedded overview to read for pixels of ``step`` (units of ``crs``); None: full resolution.

    WarpedVRT does not pick one by itself for remote files: it would download every pixel.
    """
    target_degrees = rasterio.crs.CRS.from_user_input(crs).is_geographic
    if src.crs.is_geographic != target_degrees:
        step = step / M_PER_DEGREE if src.crs.is_geographic else step * M_PER_DEGREE
    ratio = step / abs(src.transform.a)
    levels = [i for i, factor in enumerate(src.overviews(1)) if factor <= ratio * 1.05]
    return levels[-1] if levels else None


def mosaic(hrefs: Sequence[str], transform: Affine, height: int, width: int, crs: Any, nodata: float,
           dtype: Any, resampling: str = "nearest", skip_missing: Any = None) -> Tuple[np.ndarray, List[str]]:
    """Reads tiles onto one grid; the first valid value wins where tiles overlap.

    ``skip_missing(error)`` tells whether an opening error means "this tile does not exist"
    (e.g. open sea). Returns the array and the hrefs actually used.
    """
    out = np.full((height, width), nodata, dtype=dtype)
    used = []
    with rasterio.Env(**GDAL_OPTIONS):
        for href in hrefs:
            try:
                src = rasterio.open(href)
            except rasterio.errors.RasterioIOError as e:
                if skip_missing is not None and skip_missing(e):
                    continue
                raise
            with src:
                win = _overlap_window(src, transform, height, width, crs)
                if win is None:
                    continue
                level = _coarser_level(src, transform.a, crs)
            with rasterio.open(href) if level is None else rasterio.open(href, overview_level=level) as src:
                src_nodata = src.nodata if src.nodata is not None else nodata
                with WarpedVRT(src, crs=crs, transform=transform, height=height, width=width, src_nodata=src_nodata,
                               nodata=nodata, resampling=Resampling[resampling]) as vrt:
                    data = vrt.read(1, window=win)
            rows, cols = win.toslices()
            part = out[rows, cols]
            empty = np.isnan(part) if isinstance(nodata, float) and math.isnan(nodata) else part == nodata
            part[empty] = data[empty]
            used.append(href)
    return out, used
