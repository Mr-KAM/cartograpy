import geopandas as gpd
import os
from typing import Optional
import numpy as np
from shapely.geometry import MultiPolygon, Polygon, LineString, Point, box
import warnings
import rasterio
import logging

logger = logging.getLogger(__name__)


def geodesic_row_areas(transform, height):
    """
    Area (m²) of one pixel of each row of a north-up raster in degrees (WGS 84 ellipsoid).
    """
    a, e2 = 6378137.0, 0.00669437999014
    e = np.sqrt(e2)
    sin_lat = np.sin(np.radians(transform.f + transform.e * np.arange(height + 1)))
    zone = a * a * (1 - e2) / 2 * (sin_lat / (1 - e2 * sin_lat**2)
                                   + np.log((1 + e * sin_lat) / (1 - e * sin_lat)) / (2 * e))
    return np.abs(np.radians(transform.a) * np.diff(zone))


class RasterTools:
    """
    Toolbox for raster data processing.

    Wraps a raster file (via rasterio) and provides chainable methods for:
    1. Preprocessing (validation, CRS/resolution harmonization,
       clipping, radiometric cleanup, satellite preprocessing)
    2. Processing / analysis (band math, reclassification,
       statistics, neighborhood analysis, terrain, classification,
       change detection, multi-criteria analysis)
    3. Post-processing (result cleanup, raster-to-vector conversion,
       mapping, export)

    Usage::

        rt = RasterTools("path/to/raster.tif")
        info = rt.get_raster_info()

        # Chainable via in-memory result
        rt2 = (rt
            .reproject_raster("EPSG:32630")
            .resample_raster(10)
            .clip_raster(geodf))
        rt2.export_geotiff("result.tif")

    For a large raster (e.g. a Sentinel scene), open with `lazy=True` to
    defer reading pixel data until it's actually needed. `clip_raster`
    reads straight from the file, so clipping to a small area of
    interest never loads the full array into memory::

        rt = RasterTools("sentinel.tif", lazy=True)
        aoi_only = rt.clip_raster(aoi_gdf)   # rt.data is never loaded
        ndvi = aoi_only.ndvi()               # now operates on the small clip
    """

    def __init__(self, source, lazy: bool = False):
        """
        Initializes RasterTools.

        Args:
            source: Path to a raster file (str / Path),
                    or a tuple (data, profile) where data is a np.ndarray
                    and profile a rasterio-compatible dict.
            lazy: When True and `source` is a file path, only the
                  metadata (`profile`) is read upfront; pixel data is
                  loaded from disk on first access to `.data`. This
                  avoids pulling a large raster (e.g. a Sentinel scene)
                  fully into memory just to open it. `clip_raster` /
                  `mask_raster` / `crop_raster` read straight from the
                  file through rasterio, so clipping to a small AOI
                  never triggers a full load.
        """
        self._data = None
        self.path: Optional[str]
        if isinstance(source, (str, os.PathLike)):
            self.path = str(source)
            with rasterio.open(self.path) as src:
                self.profile = dict(src.profile)
                if not lazy:
                    self._data = src.read()
        elif isinstance(source, tuple) and len(source) == 2:
            self._data, self.profile = source[0].copy(), dict(source[1])
            self.path = None
        else:
            raise TypeError(
                "source doit être un chemin ou un tuple (ndarray, profile)"
            )

    @property
    def data(self):
        """
        Pixel data as a np.ndarray. If opened with `lazy=True` and not
        yet loaded, this reads the full raster from `path` on first
        access.
        """
        if self._data is None:
            with rasterio.open(self.path) as src:
                self._data = src.read()
        return self._data

    def _wrap(self, data, profile=None):
        """Builds a new RasterTools from in-memory data."""
        p = dict(profile) if profile else dict(self.profile)
        if data.ndim == 2:
            data = data[np.newaxis, ...]
        p.update(count=data.shape[0], height=data.shape[1], width=data.shape[2])
        return RasterTools((data, p))

    def _write_tmp(self, data=None, profile=None):
        """Writes to a temporary file and returns its path."""
        import tempfile
        d = data if data is not None else self.data
        p = profile if profile is not None else self.profile
        if d.ndim == 2:
            d = d[np.newaxis, ...]
        p = dict(p)
        p.update(count=d.shape[0], height=d.shape[1], width=d.shape[2])
        tmp = tempfile.NamedTemporaryFile(suffix=".tif", delete=False)
        tmp.close()
        with rasterio.open(tmp.name, "w", **p) as dst:
            dst.write(d)
        return tmp.name

    # ────────────────────────────────────────────────────────────────
    #  1. PREPROCESSING
    # ────────────────────────────────────────────────────────────────

    # --- Checks and validation -------------------------------------- #

    def get_raster_info(self) -> dict:
        """Returns the raster's essential metadata."""
        p = self.profile
        return {
            "driver": p.get("driver"),
            "dtype": str(p.get("dtype")),
            "width": p.get("width"),
            "height": p.get("height"),
            "count": p.get("count"),
            "crs": str(p.get("crs")),
            "transform": p.get("transform"),
            "nodata": p.get("nodata"),
            "resolution": (p["transform"].a, abs(p["transform"].e))
            if p.get("transform") else None,
            "bounds": rasterio.transform.array_bounds(
                p["height"], p["width"], p["transform"]
            ) if p.get("transform") else None,
        }

    def check_raster_metadata(self) -> dict:
        """Checks the critical metadata and flags any anomalies."""
        info = self.get_raster_info()
        issues = []
        if info["crs"] is None or info["crs"] == "None":
            issues.append("CRS manquant")
        if info["nodata"] is None:
            issues.append("Valeur NoData non définie")
        if info["resolution"] and info["resolution"][0] != abs(info["resolution"][1]):
            issues.append("Pixels non carrés")
        if self.data.size == 0:
            issues.append("Raster vide")
        return {"info": info, "issues": issues, "valid": len(issues) == 0}

    def validate_raster(self) -> bool:
        """Returns True if the raster has no critical issue."""
        return self.check_raster_metadata()["valid"]

    def check_nodata(self) -> dict:
        """Analyzes the raster's NoData values."""
        nodata = self.profile.get("nodata")
        total = int(self.data.size)
        if nodata is not None:
            count = int(np.sum(self.data == nodata))
        else:
            count = int(np.sum(np.isnan(self.data))) if np.issubdtype(self.data.dtype, np.floating) else 0
        return {
            "nodata_value": nodata,
            "nodata_count": count,
            "total_pixels": total,
            "nodata_pct": round(count / total * 100, 2) if total > 0 else 0,
        }

    def check_band_count(self) -> int:
        """Returns the number of bands."""
        return self.data.shape[0]

    def check_resolution(self) -> tuple:
        """Returns the resolution (pixel_x, pixel_y)."""
        t = self.profile.get("transform")
        if t:
            return (t.a, abs(t.e))
        return (None, None)

    def check_alignment(self, other) -> dict:
        """Checks compatibility (CRS, resolution, grid) with another raster."""
        if isinstance(other, RasterTools):
            other_profile = other.profile
        else:
            with rasterio.open(other) as src:
                other_profile = dict(src.profile)
        crs_match = str(self.profile.get("crs")) == str(other_profile.get("crs"))
        t1, t2 = self.profile.get("transform"), other_profile.get("transform")
        res_match = False
        grid_aligned = False
        if t1 and t2:
            res_match = (abs(t1.a - t2.a) < 1e-10 and abs(t1.e - t2.e) < 1e-10)
            if res_match:
                dx = (t1.c - t2.c) % t1.a
                dy = (t1.f - t2.f) % abs(t1.e)
                grid_aligned = (abs(dx) < 1e-10 and abs(dy) < 1e-10)
        return {
            "crs_match": crs_match,
            "resolution_match": res_match,
            "grid_aligned": grid_aligned,
            "compatible": crs_match and res_match and grid_aligned,
        }

    # --- Spatial harmonization ---------------------------------------- #

    def set_crs(self, crs):
        """Assigns a CRS to the raster (without reprojecting)."""
        from rasterio.crs import CRS
        profile = dict(self.profile)
        profile["crs"] = CRS.from_user_input(crs)
        return self._wrap(self.data, profile)

    def reproject_raster(self, target_crs, resampling="nearest"):
        """Reprojects the raster to another CRS."""
        from rasterio.warp import calculate_default_transform, reproject
        from rasterio.enums import Resampling

        resamp = getattr(Resampling, resampling, Resampling.nearest)
        src_crs = self.profile["crs"]
        t, w, h = calculate_default_transform(
            src_crs, target_crs,
            self.profile["width"], self.profile["height"],
            *rasterio.transform.array_bounds(
                self.profile["height"], self.profile["width"],
                self.profile["transform"]
            ),
        )
        profile = dict(self.profile)
        profile.update(crs=target_crs, transform=t, width=w, height=h)
        dst_data = np.zeros((self.data.shape[0], h, w), dtype=self.data.dtype)
        for i in range(self.data.shape[0]):
            reproject(
                source=self.data[i],
                destination=dst_data[i],
                src_transform=self.profile["transform"],
                src_crs=src_crs,
                dst_transform=t,
                dst_crs=target_crs,
                resampling=resamp,
            )
        return self._wrap(dst_data, profile)

    def resample_raster(self, target_resolution, resampling="nearest"):
        """Resamples the raster to a target resolution (in CRS units)."""
        from rasterio.enums import Resampling as Resamp
        resamp = getattr(Resamp, resampling, Resamp.nearest)
        t = self.profile["transform"]
        scale_x = t.a / target_resolution
        scale_y = abs(t.e) / target_resolution
        new_w = int(self.profile["width"] * scale_x)
        new_h = int(self.profile["height"] * scale_y)
        if new_w < 1 or new_h < 1:
            raise ValueError("Résolution cible trop grande par rapport à l'emprise.")
        new_t = rasterio.transform.from_bounds(
            *rasterio.transform.array_bounds(
                self.profile["height"], self.profile["width"], t
            ),
            new_w, new_h,
        )
        from rasterio.warp import reproject
        profile = dict(self.profile)
        profile.update(transform=new_t, width=new_w, height=new_h)
        dst = np.zeros((self.data.shape[0], new_h, new_w), dtype=self.data.dtype)
        for i in range(self.data.shape[0]):
            reproject(
                source=self.data[i],
                destination=dst[i],
                src_transform=t,
                src_crs=self.profile["crs"],
                dst_transform=new_t,
                dst_crs=self.profile["crs"],
                resampling=resamp,
            )
        return self._wrap(dst, profile)

    def align_rasters(self, reference):
        """Aligns this raster to a reference raster's grid."""
        if isinstance(reference, RasterTools):
            ref_profile = reference.profile
        else:
            with rasterio.open(reference) as src:
                ref_profile = dict(src.profile)
        from rasterio.warp import reproject
        from rasterio.enums import Resampling
        dst = np.zeros(
            (self.data.shape[0], ref_profile["height"], ref_profile["width"]),
            dtype=self.data.dtype,
        )
        for i in range(self.data.shape[0]):
            reproject(
                source=self.data[i],
                destination=dst[i],
                src_transform=self.profile["transform"],
                src_crs=self.profile["crs"],
                dst_transform=ref_profile["transform"],
                dst_crs=ref_profile["crs"],
                resampling=Resampling.nearest,
            )
        profile = dict(ref_profile)
        profile.update(count=self.data.shape[0], dtype=str(self.data.dtype))
        return self._wrap(dst, profile)

    def snap_raster_grid(self, reference):
        """Alias for align_rasters - snaps the grid onto a reference."""
        return self.align_rasters(reference)

    # --- Clipping and extent reduction -------------------------------- #

    def clip_raster(self, geodf, crop=True, all_touched=False):
        """
        Clips the raster by a GeoDataFrame (or shapely geometry).

        When this instance still points at its source file (fresh from
        `RasterTools(path)`, including `lazy=True` and not yet loaded),
        the clip reads directly from that file instead of materializing
        `.data` first — so clipping a large raster to a small AOI never
        loads the full array into memory.
        """
        from rasterio.mask import mask as rio_mask
        if isinstance(geodf, gpd.GeoDataFrame):
            shapes = geodf.geometry.values
        elif isinstance(geodf, (Polygon, MultiPolygon)):
            shapes = [geodf]
        else:
            shapes = list(geodf)
        path = self.path or self._write_tmp()
        try:
            with rasterio.open(path) as src:
                out_data, out_transform = rio_mask(
                    src, shapes, crop=crop, all_touched=all_touched,
                )
            profile = dict(self.profile)
            profile.update(
                transform=out_transform,
                height=out_data.shape[1],
                width=out_data.shape[2],
            )
            return self._wrap(out_data, profile)
        finally:
            if path != self.path and os.path.exists(path):
                os.remove(path)

    def crop_raster(self, bbox):
        """Clips the raster by an extent (xmin, ymin, xmax, ymax)."""
        clip_geom = box(*bbox)
        return self.clip_raster(clip_geom)

    def mask_raster(self, geodf, invert=False):
        """
        Masks pixels outside the GeoDataFrame (sets NoData).

        Reads directly from `path` when this instance still points at
        its source file, without first loading `.data` into memory
        (see `clip_raster`).
        """
        from rasterio.mask import mask as rio_mask
        if isinstance(geodf, gpd.GeoDataFrame):
            shapes = geodf.geometry.values
        elif isinstance(geodf, (Polygon, MultiPolygon)):
            shapes = [geodf]
        else:
            shapes = list(geodf)
        path = self.path or self._write_tmp()
        try:
            with rasterio.open(path) as src:
                out_data, out_transform = rio_mask(
                    src, shapes, crop=False, invert=invert,
                )
            profile = dict(self.profile)
            profile.update(transform=out_transform)
            return self._wrap(out_data, profile)
        finally:
            if path != self.path and os.path.exists(path):
                os.remove(path)

    def extract_by_extent(self, bbox):
        """Alias for crop_raster."""
        return self.crop_raster(bbox)

    # --- Radiometric and numeric cleanup ------------------------------ #

    def replace_nodata(self, old_nodata, new_nodata):
        """Replaces one NoData value with another."""
        data = self.data.copy()
        if old_nodata is not None:
            data[data == old_nodata] = new_nodata
        profile = dict(self.profile)
        profile["nodata"] = new_nodata
        return self._wrap(data, profile)

    def fill_nodata(self, max_search_distance=100, smoothing_iterations=0):
        """Interpolates NoData pixels from valid neighbors."""
        from rasterio.fill import fillnodata
        data = self.data.copy().astype("float32")
        nodata = self.profile.get("nodata")
        for i in range(data.shape[0]):
            band = data[i]
            if nodata is not None:
                mask_arr = (band != nodata).astype(np.uint8)
            else:
                mask_arr = (~np.isnan(band)).astype(np.uint8)
            fillnodata(band, mask=mask_arr,
                       max_search_distance=max_search_distance,
                       smoothing_iterations=smoothing_iterations)
            data[i] = band
        profile = dict(self.profile)
        profile["dtype"] = "float32"
        return self._wrap(data, profile)

    def scale_raster_values(self, factor=1.0, offset=0.0):
        """Applies a linear transform: pixel = pixel * factor + offset."""
        data = self.data.astype("float64") * factor + offset
        return self._wrap(data.astype(self.data.dtype))

    def convert_dtype(self, target_dtype):
        """Converts the raster's data type."""
        data = self.data.astype(target_dtype)
        profile = dict(self.profile)
        profile["dtype"] = str(np.dtype(target_dtype))
        return self._wrap(data, profile)

    def normalize_raster(self, band_index=None, vmin=0.0, vmax=1.0):
        """Normalizes the values between vmin and vmax (min-max scaling)."""
        data = self.data.astype("float64").copy()
        nodata = self.profile.get("nodata")
        bands = [band_index] if band_index is not None else range(data.shape[0])
        for b in bands:
            band = data[b]
            if nodata is not None:
                valid = band[band != nodata]
            else:
                valid = band[~np.isnan(band)]
            if valid.size == 0:
                continue
            bmin, bmax = valid.min(), valid.max()
            if bmax - bmin > 0:
                band_norm = (band - bmin) / (bmax - bmin) * (vmax - vmin) + vmin
                if nodata is not None:
                    band_norm[band == nodata] = nodata
                data[b] = band_norm
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(data, profile)

    # --- Satellite image preprocessing --------------------------------- #

    def cloud_masking(self, cloud_band_index, cloud_values, replace_with=None):
        """
        Masks cloudy pixels.

        Args:
            cloud_band_index: Index of the cloud mask (QA) band.
            cloud_values: List of values considered clouds.
            replace_with: Replacement value (default: nodata).
        """
        data = self.data.copy().astype("float64")
        nodata = self.profile.get("nodata", np.nan)
        fill = replace_with if replace_with is not None else nodata
        cloud_mask = np.isin(self.data[cloud_band_index], cloud_values)
        for i in range(data.shape[0]):
            data[i][cloud_mask] = fill
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        profile["nodata"] = nodata if replace_with is None else profile.get("nodata")
        return self._wrap(data, profile)

    def shadow_masking(self, nir_band, threshold=0.1, replace_with=None):
        """
        Masks shadows via a threshold on the near-infrared band.

        Args:
            nir_band: Index of the NIR band.
            threshold: Threshold below which a pixel is considered shadow.
            replace_with: Replacement value (default: nodata).
        """
        data = self.data.copy().astype("float64")
        nodata = self.profile.get("nodata", np.nan)
        fill = replace_with if replace_with is not None else nodata
        shadow_mask = self.data[nir_band].astype("float64") < threshold
        for i in range(data.shape[0]):
            data[i][shadow_mask] = fill
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(data, profile)

    def band_selection(self, band_indices):
        """Selects a subset of bands."""
        data = self.data[band_indices]
        if data.ndim == 2:
            data = data[np.newaxis, ...]
        return self._wrap(data)

    def band_stacking(self, others):
        """Stacks the bands of several rasters."""
        all_data = [self.data]
        for other in others:
            if isinstance(other, RasterTools):
                all_data.append(other.data)
            else:
                with rasterio.open(other) as src:
                    all_data.append(src.read())
        stacked = np.concatenate(all_data, axis=0)
        return self._wrap(stacked)

    def mosaic_rasters(self, others, method="first"):
        """
        Mosaics several rasters together.

        Args:
            others: List of RasterTools or paths.
            method: 'first', 'last', 'min', 'max', 'mean'.
        """
        from rasterio.merge import merge
        tmp_paths = [self._write_tmp()]
        for other in others:
            if isinstance(other, RasterTools):
                tmp_paths.append(other._write_tmp())
            else:
                tmp_paths.append(str(other))
        try:
            datasets = [rasterio.open(p) for p in tmp_paths]
            mosaic, out_transform = merge(datasets, method=method)
            for ds in datasets:
                ds.close()
            profile = dict(self.profile)
            profile.update(
                transform=out_transform,
                height=mosaic.shape[1],
                width=mosaic.shape[2],
            )
            return self._wrap(mosaic, profile)
        finally:
            for p in tmp_paths:
                if p != self.path and os.path.exists(p):
                    os.remove(p)

    # ────────────────────────────────────────────────────────────────
    #  2. PROCESSING AND ANALYSIS
    # ────────────────────────────────────────────────────────────────

    # --- Raster computations ------------------------------------------ #

    def raster_calculator(self, expression, band_vars=None):
        """
        Applies a mathematical expression across the bands.

        Args:
            expression: NumPy expression, e.g. "(B4 - B3) / (B4 + B3)".
            band_vars: Dict {variable_name: band_index}.
                       Default: B1=band 0, B2=band 1, etc.
        """
        if band_vars is None:
            band_vars = {f"B{i+1}": i for i in range(self.data.shape[0])}
        local_ns = {}
        for name, idx in band_vars.items():
            local_ns[name] = self.data[idx].astype("float64")
        local_ns["np"] = np
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            result = eval(expression, {"__builtins__": {}}, local_ns)  # noqa: S307
        if isinstance(result, (int, float)):
            result = np.full_like(self.data[0], result, dtype="float64")
        result = result.astype("float64")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def apply_formula(self, expression, band_vars=None):
        """Alias for raster_calculator."""
        return self.raster_calculator(expression, band_vars)

    def band_math(self, expression, band_vars=None):
        """Alias for raster_calculator."""
        return self.raster_calculator(expression, band_vars)

    def ndvi(self, red_band=0, nir_band=1):
        """Computes NDVI = (NIR - Red) / (NIR + Red)."""
        red = self.data[red_band].astype("float64")
        nir = self.data[nir_band].astype("float64")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            result = np.where(
                (nir + red) != 0, (nir - red) / (nir + red), 0
            )
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def ndwi(self, green_band=0, nir_band=1):
        """Computes NDWI = (Green - NIR) / (Green + NIR)."""
        green = self.data[green_band].astype("float64")
        nir = self.data[nir_band].astype("float64")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            result = np.where(
                (green + nir) != 0, (green - nir) / (green + nir), 0
            )
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def ndbi(self, swir_band=0, nir_band=1):
        """Computes NDBI = (SWIR - NIR) / (SWIR + NIR)."""
        swir = self.data[swir_band].astype("float64")
        nir = self.data[nir_band].astype("float64")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            result = np.where(
                (swir + nir) != 0, (swir - nir) / (swir + nir), 0
            )
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def spectral_index(self, band_a, band_b):
        """Computes a generic normalized spectral index = (A - B) / (A + B)."""
        a = self.data[band_a].astype("float64")
        b = self.data[band_b].astype("float64")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            result = np.where((a + b) != 0, (a - b) / (a + b), 0)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    # --- Reclassification ---------------------------------------------- #

    def reclassify_raster(self, rules, band_index=0):
        """
        Reclassifies a raster according to rules.

        Args:
            rules: List of (min, max, new_value) tuples or dict {old: new}.
            band_index: Index of the band to reclassify.
        """
        band = self.data[band_index].copy().astype("float64")
        result = np.full_like(band, self.profile.get("nodata", 0), dtype="float64")
        if isinstance(rules, dict):
            for old_val, new_val in rules.items():
                result[band == old_val] = new_val
        else:
            for vmin, vmax, new_val in rules:
                result[(band >= vmin) & (band < vmax)] = new_val
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def remap_values(self, mapping, band_index=0):
        """Remaps values via a {old: new} dictionary."""
        return self.reclassify_raster(mapping, band_index=band_index)

    def threshold_raster(self, threshold, band_index=0, above=1, below=0):
        """Binarizes a raster around a threshold."""
        band = self.data[band_index].astype("float64")
        result = np.where(band >= threshold, above, below).astype("float64")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    # --- Raster statistics ---------------------------------------------- #

    def raster_statistics(self, band_index=0) -> dict:
        """Descriptive statistics for a band."""
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None:
            valid = band[band != nodata]
        else:
            valid = band[~np.isnan(band)]
        if valid.size == 0:
            return {"min": None, "max": None, "mean": None, "std": None,
                    "median": None, "valid_pixels": 0, "total_pixels": int(band.size)}
        return {
            "min": float(np.min(valid)),
            "max": float(np.max(valid)),
            "mean": float(np.mean(valid)),
            "std": float(np.std(valid)),
            "median": float(np.median(valid)),
            "valid_pixels": int(valid.size),
            "total_pixels": int(band.size),
        }

    def band_statistics(self) -> list:
        """Statistics for each band."""
        return [self.raster_statistics(i) for i in range(self.data.shape[0])]

    def histogram_raster(self, band_index=0, bins=256) -> dict:
        """Histogram of a band."""
        band = self.data[band_index].astype("float64").ravel()
        nodata = self.profile.get("nodata")
        if nodata is not None:
            band = band[band != nodata]
        else:
            band = band[~np.isnan(band)]
        counts, edges = np.histogram(band, bins=bins)
        return {"counts": counts, "edges": edges}

    def class_areas(self, band_index=0, unit="ha", crs=None):
        """
        Area of each class in a categorical raster (land cover, etc.).

        Args:
            band_index: Band to analyze.
            unit: 'pixel', 'm2', 'ha', or 'km2'. For a raster in degrees,
                metric units use the true (geodesic, WGS 84) area of the
                pixels of each row: no reprojection is needed.
            crs: Optional projected CRS (e.g. 'EPSG:32630') to reproject to
                before counting.

        Returns:
            pandas.DataFrame sorted by class, with columns ``class``,
            ``pixel_count``, ``area`` (in ``unit``), ``percent``.
        """
        import pandas as pd

        src = self.reproject_raster(crs) if crs is not None else self
        band = src.data[band_index].ravel()
        nodata = src.profile.get("nodata")
        if nodata is not None:
            band = band[band != nodata]
        if np.issubdtype(band.dtype, np.floating):
            band = band[~np.isnan(band)]
        classes, counts = np.unique(band, return_counts=True)

        unit = unit.lower()
        if unit == "pixel":
            areas = counts * 1.0
        else:
            per_unit = {"m2": 1.0, "ha": 1e4, "km2": 1e6}
            if unit not in per_unit:
                raise ValueError(f"unit inconnue : {unit} (pixel, m2, ha, km2)")
            crs_obj = src.profile.get("crs")
            t = src.profile["transform"]
            if crs_obj is not None and rasterio.crs.CRS.from_user_input(crs_obj).is_geographic:
                full = src.data[band_index]
                weights = np.broadcast_to(geodesic_row_areas(t, full.shape[0])[:, None], full.shape).ravel()
                valid = np.ones(full.size, dtype=bool)
                if nodata is not None:
                    valid &= full.ravel() != nodata
                if np.issubdtype(full.dtype, np.floating):
                    valid &= ~np.isnan(full.ravel())
                index = np.searchsorted(classes, full.ravel()[valid])
                areas = np.bincount(index, weights=weights[valid], minlength=len(classes)) / per_unit[unit]
            else:
                areas = counts * (abs(t.a * t.e - t.b * t.d) / per_unit[unit])  # CRS units, squared

        total = float(areas.sum())
        return pd.DataFrame({
            "class": classes,
            "pixel_count": counts.astype("int64"),
            "area": areas,
            "percent": 100.0 * areas / total if total else areas * 0.0,
        })

    def zonal_statistics(self, geodf, stats=None, band_index=0) -> gpd.GeoDataFrame:
        """
        Zonal statistics per polygon.

        Args:
            geodf: GeoDataFrame of polygons.
            stats: List of statistics ('min','max','mean','std','median','sum','count').
            band_index: Band index.
        """
        if stats is None:
            stats = ["min", "max", "mean", "std", "count"]
        from rasterio.features import geometry_mask
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        t = self.profile["transform"]
        results = []
        for _, row in geodf.iterrows():
            geom = row.geometry
            try:
                mask_arr = geometry_mask(
                    [geom], out_shape=band.shape, transform=t, invert=True,
                )
                pixels = band[mask_arr]
                if nodata is not None:
                    pixels = pixels[pixels != nodata]
                pixels = pixels[~np.isnan(pixels)]
            except Exception:
                pixels = np.array([])
            stat_row: dict = {}
            for s in stats:
                if pixels.size == 0:
                    stat_row[s] = None
                elif s == "min":
                    stat_row[s] = float(np.min(pixels))
                elif s == "max":
                    stat_row[s] = float(np.max(pixels))
                elif s == "mean":
                    stat_row[s] = float(np.mean(pixels))
                elif s == "std":
                    stat_row[s] = float(np.std(pixels))
                elif s == "median":
                    stat_row[s] = float(np.median(pixels))
                elif s == "sum":
                    stat_row[s] = float(np.sum(pixels))
                elif s == "count":
                    stat_row[s] = int(pixels.size)
            results.append(stat_row)
        result_gdf = geodf.copy()
        for s in stats:
            result_gdf[s] = [r[s] for r in results]
        return result_gdf

    # --- Neighborhood analysis ------------------------------------------- #

    def _focal(self, func, size=3, band_index=0):
        """Applies a generic focal filter."""
        from scipy.ndimage import generic_filter
        band = self.data[band_index].astype("float64")
        result = generic_filter(band, func, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def focal_mean(self, size=3, band_index=0):
        """Mean filter (moving average)."""
        from scipy.ndimage import uniform_filter
        band = self.data[band_index].astype("float64")
        result = uniform_filter(band, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def focal_median(self, size=3, band_index=0):
        """Median filter."""
        from scipy.ndimage import median_filter
        band = self.data[band_index].astype("float64")
        result = median_filter(band, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def focal_max(self, size=3, band_index=0):
        """Maximum filter."""
        from scipy.ndimage import maximum_filter
        band = self.data[band_index].astype("float64")
        result = maximum_filter(band, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def focal_min(self, size=3, band_index=0):
        """Minimum filter."""
        from scipy.ndimage import minimum_filter
        band = self.data[band_index].astype("float64")
        result = minimum_filter(band, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def moving_window_analysis(self, func, size=3, band_index=0):
        """Applies a custom function via a sliding window."""
        return self._focal(func, size=size, band_index=band_index)

    # --- Morphological and terrain analysis ------------------------------ #

    def _dem_band(self, band_index):
        """Band as float64, nodata set to NaN."""
        dem = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None and not np.isnan(nodata):
            dem[dem == nodata] = np.nan
        return dem

    def _metric_resolution(self, dem):
        """Cell size (x, y) in metres; degrees are converted in a geographic CRS."""
        from .._terrain import metric_cellsize
        t = self.profile.get("transform")
        if t is None:
            return self.check_resolution()
        return metric_cellsize(t, self.profile.get("crs"), dem.shape[0])

    def compute_slope(self, band_index=0, degrees=True):
        """Computes the slope from a DEM."""
        dem = self._dem_band(band_index)
        res_x, res_y = self._metric_resolution(dem)
        dy, dx = np.gradient(dem, res_y, res_x)
        slope_rad = np.arctan(np.sqrt(dx**2 + dy**2))
        result = np.degrees(slope_rad) if degrees else slope_rad
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def compute_aspect(self, band_index=0, degrees=True):
        """Computes the aspect (exposure) from a DEM."""
        dem = self._dem_band(band_index)
        res_x, res_y = self._metric_resolution(dem)
        dy, dx = np.gradient(dem, res_y, res_x)
        aspect = np.arctan2(-dy, dx)
        if degrees:
            aspect = np.degrees(aspect)
            aspect = (aspect + 360) % 360
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(aspect[np.newaxis, ...], profile)

    def compute_hillshade(self, band_index=0, azimuth=315, altitude=45):
        """Computes the terrain hillshade."""
        dem = self._dem_band(band_index)
        res_x, res_y = self._metric_resolution(dem)
        dy, dx = np.gradient(dem, res_y, res_x)
        slope = np.arctan(np.sqrt(dx**2 + dy**2))
        aspect = np.arctan2(-dy, dx)
        az_rad = np.radians(azimuth)
        alt_rad = np.radians(altitude)
        hillshade = (
            np.sin(alt_rad) * np.cos(slope)
            + np.cos(alt_rad) * np.sin(slope) * np.cos(az_rad - aspect)
        )
        hillshade = np.clip(hillshade * 255, 0, 255).astype("float64")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(hillshade[np.newaxis, ...], profile)

    def compute_curvature(self, band_index=0):
        """Computes the terrain curvature."""
        dem = self._dem_band(band_index)
        res_x, res_y = self._metric_resolution(dem)
        dy, dx = np.gradient(dem, res_y, res_x)
        dyy, dyx = np.gradient(dy, res_y, res_x)
        dxy, dxx = np.gradient(dx, res_y, res_x)
        curvature = -2 * (dxx + dyy)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(curvature[np.newaxis, ...], profile)

    def compute_tpi(self, size=3, band_index=0):
        """
        Computes the Topographic Position Index.
        TPI = elevation - local mean.
        """
        from scipy.ndimage import uniform_filter
        dem = self.data[band_index].astype("float64")
        mean_elev = uniform_filter(dem, size=size)
        tpi = dem - mean_elev
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(tpi[np.newaxis, ...], profile)

    def compute_tri(self, size=3, band_index=0):
        """
        Computes the Terrain Ruggedness Index.
        TRI = mean of the absolute differences with the neighbors.
        """
        from scipy.ndimage import generic_filter
        dem = self.data[band_index].astype("float64")
        def _tri_func(window):
            center = window[len(window) // 2]
            return np.mean(np.abs(window - center))
        tri = generic_filter(dem, _tri_func, size=size)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(tri[np.newaxis, ...], profile)

    def flow_direction(self, band_index=0):
        """
        Computes the flow direction (D8).
        Convention: 1=E, 2=SE, 4=S, 8=SW, 16=W, 32=NW, 64=N, 128=NE.
        """
        dem = self.data[band_index].astype("float64")
        h, w = dem.shape
        directions = np.zeros_like(dem, dtype="int32")
        d8_codes = [1, 2, 4, 8, 16, 32, 64, 128]
        d8_offsets = [(0, 1), (1, 1), (1, 0), (1, -1),
                      (0, -1), (-1, -1), (-1, 0), (-1, 1)]
        d8_dist = [1, np.sqrt(2), 1, np.sqrt(2),
                   1, np.sqrt(2), 1, np.sqrt(2)]
        padded = np.pad(dem, 1, mode="edge")
        for i in range(h):
            for j in range(w):
                pi, pj = i + 1, j + 1
                max_drop = -np.inf
                best_dir = 0
                for k in range(8):
                    di, dj = d8_offsets[k]
                    ni, nj = pi + di, pj + dj
                    drop = (padded[pi, pj] - padded[ni, nj]) / d8_dist[k]
                    if drop > max_drop:
                        max_drop = drop
                        best_dir = d8_codes[k]
                directions[i, j] = best_dir if max_drop > 0 else 0
        profile = dict(self.profile)
        profile["dtype"] = "int32"
        return self._wrap(directions[np.newaxis, ...], profile)

    def flow_accumulation(self, band_index=0):
        """Computes the flow accumulation from a DEM."""
        fdir = self.flow_direction(band_index)
        fdir_data = fdir.data[0]
        h, w = fdir_data.shape
        accum = np.ones((h, w), dtype="float64")
        d8_codes = [1, 2, 4, 8, 16, 32, 64, 128]
        d8_offsets = [(0, 1), (1, 1), (1, 0), (1, -1),
                      (0, -1), (-1, -1), (-1, 0), (-1, 1)]
        reverse_map = {}
        for k, code in enumerate(d8_codes):
            di, dj = d8_offsets[k]
            reverse_map[code] = (-di, -dj)
        in_degree = np.zeros((h, w), dtype="int32")
        for i in range(h):
            for j in range(w):
                code = fdir_data[i, j]
                if code in reverse_map:
                    continue
                for k, c in enumerate(d8_codes):
                    di, dj = d8_offsets[k]
                    ni, nj = i + di, j + dj
                    if 0 <= ni < h and 0 <= nj < w and fdir_data[ni, nj] == c:
                        pass
        # Simplified flow accumulation using topological sort
        from collections import deque
        for i in range(h):
            for j in range(w):
                code = fdir_data[i, j]
                idx = None
                for k, c in enumerate(d8_codes):
                    if c == code:
                        idx = k
                        break
                if idx is not None:
                    di, dj = d8_offsets[idx]
                    ni, nj = i + di, j + dj
                    if 0 <= ni < h and 0 <= nj < w:
                        in_degree[ni, nj] += 1
        queue = deque()
        for i in range(h):
            for j in range(w):
                if in_degree[i, j] == 0:
                    queue.append((i, j))
        while queue:
            ci, cj = queue.popleft()
            code = fdir_data[ci, cj]
            idx = None
            for k, c in enumerate(d8_codes):
                if c == code:
                    idx = k
                    break
            if idx is not None:
                di, dj = d8_offsets[idx]
                ni, nj = ci + di, cj + dj
                if 0 <= ni < h and 0 <= nj < w:
                    accum[ni, nj] += accum[ci, cj]
                    in_degree[ni, nj] -= 1
                    if in_degree[ni, nj] == 0:
                        queue.append((ni, nj))
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(accum[np.newaxis, ...], profile)

    def watershed_analysis(self, band_index=0, threshold=100):
        """
        Delineates simplified watersheds.

        Args:
            band_index: DEM band.
            threshold: Accumulation threshold used to define the network.
        """
        accum = self.flow_accumulation(band_index)
        from scipy.ndimage import label
        stream = (accum.data[0] >= threshold).astype("int32")
        non_stream = (stream == 0).astype("int32")
        basins, num_basins = label(non_stream)
        profile = dict(self.profile)
        profile["dtype"] = "int32"
        return self._wrap(basins[np.newaxis, ...], profile)

    # --- Raster classification -------------------------------------------- #

    def unsupervised_classification(self, n_classes=5, band_indices=None, method="kmeans"):
        """
        Unsupervised classification (KMeans / MiniBatchKMeans).

        Args:
            n_classes: Number of classes.
            band_indices: Bands to use (default: all).
            method: 'kmeans' or 'minibatch'.
        """
        try:
            from sklearn.cluster import KMeans, MiniBatchKMeans
        except ImportError:
            raise ImportError("scikit-learn est requis : pip install 'cartograpy[classification]'")
        indices = band_indices if band_indices is not None else list(range(self.data.shape[0]))
        bands = np.stack([self.data[i].astype("float64") for i in indices], axis=-1)
        h, w, nb = bands.shape
        pixels = bands.reshape(-1, nb)
        nodata = self.profile.get("nodata")
        if nodata is not None:
            valid_mask = ~np.any(pixels == nodata, axis=1)
        else:
            valid_mask = ~np.any(np.isnan(pixels), axis=1)
        valid_pixels = pixels[valid_mask]
        if valid_pixels.size == 0:
            result = np.zeros((h, w), dtype="int32")
        else:
            clf = MiniBatchKMeans(n_clusters=n_classes, n_init=3) if method == "minibatch" else KMeans(n_clusters=n_classes, n_init=10)
            labels = clf.fit_predict(valid_pixels)
            result = np.full(pixels.shape[0], -1, dtype="int32")
            result[valid_mask] = labels
            result = result.reshape(h, w)
        profile = dict(self.profile)
        profile["dtype"] = "int32"
        profile["nodata"] = -1
        return self._wrap(result[np.newaxis, ...], profile)

    def _training_pixels(self, training_data, label_column, band_indices):
        """Pixels under the training samples (reprojected if needed) and their classes."""
        from rasterio.features import geometry_mask
        if label_column not in training_data.columns:
            raise ValueError(f"Colonne {label_column!r} absente : {', '.join(map(str, training_data.columns))}")
        crs = self.profile.get("crs")
        if training_data.crs is not None and crs is not None:
            training_data = training_data.to_crs(crs)
        indices = band_indices if band_indices is not None else list(range(self.data.shape[0]))
        h, w = self.data.shape[1:]
        t = self.profile["transform"]
        valid = self._valid_pixels(indices)
        X, y, skipped = [], [], 0
        for geom, label in zip(training_data.geometry, training_data[label_column]):
            if geom is None or geom.is_empty or label is None or label != label:
                skipped += 1
                continue
            if geom.geom_type == "Point":  # the pixel that contains it
                col, row = ~t * (geom.x, geom.y)
                rows, cols = np.array([int(np.floor(row))]), np.array([int(np.floor(col))])
                if not (0 <= rows[0] < h and 0 <= cols[0] < w):
                    skipped += 1
                    continue
            else:
                try:
                    rows, cols = np.nonzero(geometry_mask([geom], out_shape=(h, w), transform=t, invert=True))
                except ValueError:
                    rows = cols = np.array([], dtype=int)
            ok = valid[rows, cols]
            rows, cols = rows[ok], cols[ok]
            if len(rows) == 0:
                skipped += 1
                continue
            X.append(np.stack([self.data[i][rows, cols] for i in indices], axis=1).astype("float64"))
            y.extend([label] * len(rows))
        if skipped:
            warnings.warn(f"{skipped} échantillon(s) ignoré(s) : hors du raster, sans pixel valide ou sans classe.",
                          UserWarning, stacklevel=3)
        if not X:
            raise ValueError("Aucun pixel d'entraînement extrait : vérifiez l'emprise et le CRS des échantillons.")
        return np.concatenate(X), np.array(y)

    def _valid_pixels(self, indices):
        nodata = self.profile.get("nodata")
        valid = np.ones(self.data.shape[1:], dtype=bool)
        for i in indices:
            band = self.data[i]
            if nodata is not None and nodata == nodata:
                valid &= band != nodata
            if np.issubdtype(band.dtype, np.floating):
                valid &= np.isfinite(band)
        return valid

    def supervised_classification(self, training_data, label_column, band_indices=None, method="random_forest", **kwargs):
        """
        Supervised classification.

        ``LandCover.from_image()`` does the same from a file, block by block, with
        validation, spectral indices, legend and maps.

        Args:
            training_data: GeoDataFrame with the training samples (points or
                polygons, reprojected to the CRS of the raster if needed).
            label_column: Column containing the classes (numbers or names).
            band_indices: Bands to use (default: all).
            method: 'random_forest', 'svm', 'gradient_boosting'.

        Returns:
            RasterTools: class of each pixel, -1 = no data. With class names, codes
            are 1, 2, 3... and ``result.classes`` gives ``{code: name}``.
        """
        clf = self.train_classifier(training_data, label_column, band_indices, method, **kwargs)
        return self.predict_raster_classes(clf, band_indices)

    def train_classifier(self, training_data, label_column, band_indices=None, method="random_forest", **kwargs):
        """
        Trains a classifier and returns it (without predicting on the raster).

        Returns:
            Trained scikit-learn model.
        """
        try:
            from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
            from sklearn.svm import SVC
        except ImportError:
            raise ImportError("scikit-learn est requis : pip install 'cartograpy[classification]'")
        models = {"random_forest": RandomForestClassifier, "gradient_boosting": GradientBoostingClassifier, "svm": SVC}
        if method not in models:
            raise ValueError(f"method inconnue : {method!r} ({', '.join(models)})")
        X_train, y_train = self._training_pixels(training_data, label_column, band_indices)
        clf = models[method](**kwargs)
        clf.fit(X_train, y_train)
        return clf

    def predict_raster_classes(self, classifier, band_indices=None):
        """Predicts classes over the whole raster with a trained classifier."""
        indices = band_indices if band_indices is not None else list(range(self.data.shape[0]))
        valid = self._valid_pixels(indices)
        rows, cols = np.nonzero(valid)
        labels = np.asarray(getattr(classifier, "classes_", []))
        named = labels.dtype.kind in "OUS"
        result = np.full(valid.shape, -1, dtype="int32")
        for start in range(0, len(rows), 500_000):  # by blocks: the pixel table of a whole scene is huge
            r, c = rows[start:start + 500_000], cols[start:start + 500_000]
            found = classifier.predict(np.stack([self.data[i][r, c] for i in indices], axis=1).astype("float64"))
            result[r, c] = np.searchsorted(labels, found) + 1 if named else found
        profile = dict(self.profile)
        profile["dtype"] = "int32"
        profile["nodata"] = -1
        wrapped = self._wrap(result[np.newaxis, ...], profile)
        if named:
            wrapped.classes = {i: str(name) for i, name in enumerate(labels, start=1)}
        return wrapped

    def accuracy_assessment(self, classified, reference_data, label_column, band_index=0):
        """
        Assesses the accuracy of a classification.

        Args:
            classified: Classified RasterTools (or self).
            reference_data: GeoDataFrame of validation points (reprojected to the
                CRS of the raster if needed).
            label_column: Column of reference classes (numbers, or names if the
                raster was classified from names).
            band_index: Band of the classified raster.

        Returns:
            dict: overall_accuracy, kappa, confusion_matrix, per_class_accuracy
        """
        try:
            from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix as cm
        except ImportError:
            raise ImportError("scikit-learn est requis : pip install 'cartograpy[classification]'")
        raster = classified if isinstance(classified, RasterTools) else self
        cls_data, cls_transform = raster.data[band_index], raster.profile["transform"]
        names = getattr(raster, "classes", None) or {}
        codes = {name: code for code, name in names.items()}
        crs = raster.profile.get("crs")
        if reference_data.crs is not None and crs is not None:
            reference_data = reference_data.to_crs(crs)
        y_true, y_pred = [], []
        for pt, label in zip(reference_data.geometry, reference_data[label_column]):
            col_idx, row_idx = ~cls_transform * (pt.x, pt.y)
            r, c = int(np.floor(row_idx)), int(np.floor(col_idx))
            if 0 <= r < cls_data.shape[0] and 0 <= c < cls_data.shape[1]:
                if isinstance(label, str) and label not in codes:
                    raise ValueError(f"Classe de référence absente du raster : {label!r} ({', '.join(codes) or '-'})")
                y_true.append(codes.get(label, label))
                y_pred.append(int(cls_data[r, c]))
        if len(y_true) == 0:
            return {"overall_accuracy": None, "kappa": None,
                    "confusion_matrix": None, "per_class_accuracy": {}}
        y_true, y_pred = np.array(y_true), np.array(y_pred)
        conf = cm(y_true, y_pred)
        classes = np.unique(np.concatenate([y_true, y_pred]))
        per_class = {}
        for cls in classes:
            mask_cls = y_true == cls
            if mask_cls.sum() > 0:
                per_class[names.get(int(cls), int(cls))] = float(np.sum(y_pred[mask_cls] == cls) / mask_cls.sum())
        return {
            "overall_accuracy": float(accuracy_score(y_true, y_pred)),
            "kappa": float(cohen_kappa_score(y_true, y_pred)),
            "confusion_matrix": conf,
            "per_class_accuracy": per_class,
        }

    # --- Change detection --------------------------------------------- #

    def change_detection(self, other, band_index=0):
        """Change detection via raster difference."""
        if isinstance(other, RasterTools):
            other_data = other.data
        else:
            other = RasterTools(other)
            other_data = other.data
        diff = self.data[band_index].astype("float64") - other_data[band_index].astype("float64")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(diff[np.newaxis, ...], profile)

    def raster_difference(self, other, band_index=0):
        """Alias for change_detection."""
        return self.change_detection(other, band_index)

    def post_classification_comparison(self, other, band_index=0, base=None):
        """
        Post-classification comparison between two classified rasters.

        Args:
            other: Classified raster of the second date (same grid).
            band_index: Band to compare.
            base: Multiplier of the transition code. Default: 100, or the next
                power of 10 when a class code exceeds 99 (with 100, codes such
                as those of ESA CCI Land Cover are ambiguous: 10 -> 190 and
                11 -> 90 would both give 1190).

        Returns:
            RasterTools with the transition code (class_t1 * base + class_t2),
            -1 (nodata) where either date has no data. ``base`` is available as
            ``result.transition_base``: ``class_t1, class_t2 = divmod(code, base)``.
        """
        if isinstance(other, RasterTools):
            other_data = other.data
        else:
            other = RasterTools(other)
            other_data = other.data
        t1, t2 = self.data[band_index], other_data[band_index]
        if t1.shape != t2.shape:
            raise ValueError(
                f"Grilles différentes ({t1.shape} et {t2.shape}) : alignez d'abord les rasters "
                "avec align_rasters()."
            )
        valid = np.ones(t1.shape, dtype=bool)
        for values, nodata in ((t1, self.profile.get("nodata")), (t2, other.profile.get("nodata"))):
            if nodata is not None:
                valid &= values != nodata
            if np.issubdtype(values.dtype, np.floating):
                valid &= ~np.isnan(values)
        a = np.where(valid, t1, 0).astype("int64")
        b = np.where(valid, t2, 0).astype("int64")
        highest = int(max(a.max(), b.max()))
        if base is None:
            base = 100
            while base <= highest:
                base *= 10
        elif base <= highest:
            raise ValueError(f"base={base} est ambigu : le code de classe le plus élevé est {highest}.")
        transition = np.where(valid, a * base + b, -1)
        dtype = "int32" if highest * base + highest <= np.iinfo("int32").max else "int64"
        profile = dict(self.profile)
        profile.update(dtype=dtype, nodata=-1)
        result = self._wrap(transition.astype(dtype)[np.newaxis, ...], profile)
        result.transition_base = base
        return result

    def time_series_analysis(self, others, band_index=0, stat="mean"):
        """
        Time-series analysis over several rasters.

        Args:
            others: List of RasterTools or paths.
            band_index: Band to analyze.
            stat: 'mean', 'std', 'min', 'max', 'trend'.
        """
        all_bands = [self.data[band_index].astype("float64")]
        for other in others:
            if isinstance(other, RasterTools):
                all_bands.append(other.data[band_index].astype("float64"))
            else:
                with rasterio.open(other) as src:
                    all_bands.append(src.read(band_index + 1).astype("float64"))
        stack = np.stack(all_bands, axis=0)
        if stat == "mean":
            result = np.nanmean(stack, axis=0)
        elif stat == "std":
            result = np.nanstd(stack, axis=0)
        elif stat == "min":
            result = np.nanmin(stack, axis=0)
        elif stat == "max":
            result = np.nanmax(stack, axis=0)
        elif stat == "trend":
            t_vals = np.arange(len(all_bands), dtype="float64")
            result = np.zeros_like(all_bands[0])
            for i in range(stack.shape[1]):
                for j in range(stack.shape[2]):
                    vals = stack[:, i, j]
                    if np.all(np.isnan(vals)):
                        result[i, j] = np.nan
                    else:
                        valid = ~np.isnan(vals)
                        if valid.sum() >= 2:
                            coeffs = np.polyfit(t_vals[valid], vals[valid], 1)
                            result[i, j] = coeffs[0]
                        else:
                            result[i, j] = 0
        else:
            raise ValueError(f"Statistique inconnue : {stat}")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    # --- Multi-criteria analysis ---------------------------------------- #

    def weighted_overlay(self, others, weights):
        """
        Weighted overlay of several criteria rasters.

        Args:
            others: List of RasterTools or paths.
            weights: List of weights (same length as [self] + others).
        """
        all_rasters = [self]
        for other in others:
            if not isinstance(other, RasterTools):
                other = RasterTools(other)
            all_rasters.append(other)
        if len(weights) != len(all_rasters):
            raise ValueError("Le nombre de poids doit correspondre au nombre de rasters.")
        total_weight = sum(weights)
        result = np.zeros_like(all_rasters[0].data[0], dtype="float64")
        for rt, w in zip(all_rasters, weights):
            result += rt.data[0].astype("float64") * (w / total_weight)
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def suitability_analysis(self, criteria_rasters, weights, thresholds=None):
        """
        Multi-criteria suitability analysis.

        Args:
            criteria_rasters: List of RasterTools (criteria).
            weights: List of weights for each criterion.
            thresholds: Optional dict {index: (min, max)} for filtering.
        """
        all_rasters = criteria_rasters
        if len(weights) != len(all_rasters):
            raise ValueError("Le nombre de poids doit correspondre au nombre de critères.")
        total_weight = sum(weights)
        result = np.zeros_like(all_rasters[0].data[0], dtype="float64")
        valid_mask = np.ones_like(result, dtype=bool)
        for idx, (rt, w) in enumerate(zip(all_rasters, weights)):
            band = rt.data[0].astype("float64")
            bmin, bmax = np.nanmin(band), np.nanmax(band)
            if bmax - bmin > 0:
                normalized = (band - bmin) / (bmax - bmin)
            else:
                normalized = np.zeros_like(band)
            if thresholds and idx in thresholds:
                tmin, tmax = thresholds[idx]
                valid_mask &= (band >= tmin) & (band <= tmax)
            result += normalized * (w / total_weight)
        result[~valid_mask] = 0
        profile = dict(all_rasters[0].profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def normalize_criteria(self, band_index=0, method="minmax"):
        """
        Normalizes a criterion for multi-criteria analysis.

        Args:
            band_index: Band to normalize.
            method: 'minmax' or 'zscore'.
        """
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None:
            valid = band != nodata
        else:
            valid = ~np.isnan(band)
        if method == "minmax":
            bmin = np.min(band[valid]) if valid.any() else 0
            bmax = np.max(band[valid]) if valid.any() else 1
            if bmax - bmin > 0:
                result = np.where(valid, (band - bmin) / (bmax - bmin), band)
            else:
                result = np.where(valid, 0, band)
        elif method == "zscore":
            bmean = np.mean(band[valid]) if valid.any() else 0
            bstd = np.std(band[valid]) if valid.any() else 1
            if bstd > 0:
                result = np.where(valid, (band - bmean) / bstd, band)
            else:
                result = np.where(valid, 0, band)
        else:
            raise ValueError(f"Méthode inconnue : {method}")
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(result[np.newaxis, ...], profile)

    def combine_weighted_layers(self, others, weights):
        """Alias for weighted_overlay."""
        return self.weighted_overlay(others, weights)

    # ────────────────────────────────────────────────────────────────
    #  3. POST-PROCESSING
    # ────────────────────────────────────────────────────────────────

    # --- Result cleanup -------------------------------------------------- #

    def remove_small_patches(self, min_size, band_index=0, connectivity=1):
        """Removes small patches (< min_size pixels)."""
        from scipy.ndimage import label as ndlabel
        band = self.data[band_index].copy()
        unique_vals = np.unique(band)
        for val in unique_vals:
            if val == self.profile.get("nodata"):
                continue
            binary = (band == val).astype("int32")
            labeled, n_features = ndlabel(binary)
            for i in range(1, n_features + 1):
                patch = labeled == i
                if patch.sum() < min_size:
                    band[patch] = self.profile.get("nodata", 0)
        return self._wrap(band[np.newaxis, ...])

    def majority_filter(self, size=3, band_index=0):
        """Majority filter (replaces each pixel with the most frequent value in the neighborhood)."""
        from scipy.ndimage import generic_filter
        from scipy.stats import mode as scipy_mode
        band = self.data[band_index].astype("float64")
        def _majority(window):
            result = scipy_mode(window, keepdims=False)
            return result.mode
        result = generic_filter(band, _majority, size=size)
        return self._wrap(result[np.newaxis, ...])

    def sieve_raster(self, threshold, band_index=0, connectivity=4):
        """
        Sieve filter - removes groups smaller than threshold pixels.
        Uses rasterio.features.sieve.
        """
        from rasterio.features import sieve
        band = self.data[band_index].astype("int32").copy()
        sieved = sieve(band, size=threshold, connectivity=connectivity)
        return self._wrap(sieved[np.newaxis, ...])

    def smooth_classes(self, size=3, band_index=0):
        """Alias for majority_filter to smooth a classification."""
        return self.majority_filter(size=size, band_index=band_index)

    # --- Raster-vector conversion ---------------------------------------- #

    def polygonize_raster(self, band_index=0) -> gpd.GeoDataFrame:
        """Converts a classified raster into polygons."""
        from rasterio.features import shapes
        band = self.data[band_index].astype("int32")
        t = self.profile["transform"]
        crs = self.profile.get("crs")
        results = []
        for geom, value in shapes(band, transform=t):
            from shapely.geometry import shape
            results.append({"geometry": shape(geom), "value": int(value)})
        if results:
            return gpd.GeoDataFrame(results, crs=crs)
        return gpd.GeoDataFrame(columns=["geometry", "value"], crs=crs)

    def raster_to_points(self, band_index=0, skip_nodata=True) -> gpd.GeoDataFrame:
        """Converts each pixel to a point."""
        band = self.data[band_index]
        t = self.profile["transform"]
        nodata = self.profile.get("nodata")
        crs = self.profile.get("crs")
        rows = []
        for i in range(band.shape[0]):
            for j in range(band.shape[1]):
                val = band[i, j]
                if skip_nodata and nodata is not None and val == nodata:
                    continue
                if skip_nodata and np.isnan(val):
                    continue
                x, y = rasterio.transform.xy(t, i, j)
                rows.append({"geometry": Point(x, y), "value": float(val)})
        if rows:
            return gpd.GeoDataFrame(rows, crs=crs)
        return gpd.GeoDataFrame(columns=["geometry", "value"], crs=crs)

    def contours_from_raster(self, band_index=0, levels=10) -> gpd.GeoDataFrame:
        """Extracts contour lines from a raster."""
        import matplotlib.pyplot as plt
        band = self.data[band_index].astype("float64")
        t = self.profile["transform"]
        crs = self.profile.get("crs")
        h, w = band.shape
        cols = np.arange(w)
        rows_arr = np.arange(h)
        xs = t.c + cols * t.a + 0.5 * t.a
        ys = t.f + rows_arr * t.e + 0.5 * t.e
        fig, ax = plt.subplots()
        cs = ax.contour(xs, ys, band, levels=levels)
        plt.close(fig)
        features = []
        for level_val, segs in zip(cs.levels, cs.allsegs):
            for seg in segs:
                if len(seg) >= 2:
                    features.append({
                        "level": float(level_val),
                        "geometry": LineString(seg),
                    })
        if features:
            return gpd.GeoDataFrame(features, crs=crs)
        return gpd.GeoDataFrame(columns=["level", "geometry"], crs=crs)

    # --- Generalization and mapping --------------------------------------- #

    def apply_colormap(self, colormap="viridis", band_index=0):
        """
        Applies a matplotlib colormap and returns an RGB raster (3 bands, uint8).

        Args:
            colormap: Name of the matplotlib colormap.
            band_index: Source band.
        """
        import matplotlib.pyplot as plt
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None:
            valid = band[band != nodata]
        else:
            valid = band[~np.isnan(band)]
        bmin = valid.min() if valid.size > 0 else 0
        bmax = valid.max() if valid.size > 0 else 1
        if bmax - bmin > 0:
            normalized = (band - bmin) / (bmax - bmin)
        else:
            normalized = np.zeros_like(band)
        cmap = plt.get_cmap(colormap)
        rgba = cmap(normalized)
        rgb = (rgba[:, :, :3] * 255).astype("uint8")
        rgb_data = np.moveaxis(rgb, -1, 0)
        profile = dict(self.profile)
        profile.update(dtype="uint8", count=3, nodata=None)
        return self._wrap(rgb_data, profile)

    def stretch_contrast(self, band_index=0, percentile_low=2, percentile_high=98):
        """Contrast stretching by percentiles."""
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None:
            valid = band[band != nodata]
        else:
            valid = band[~np.isnan(band)]
        if valid.size == 0:
            return self._wrap(band[np.newaxis, ...])
        low = np.percentile(valid, percentile_low)
        high = np.percentile(valid, percentile_high)
        stretched = np.clip((band - low) / (high - low) * 255, 0, 255)
        if nodata is not None:
            stretched[band == nodata] = 0
        profile = dict(self.profile)
        profile["dtype"] = "float64"
        return self._wrap(stretched[np.newaxis, ...], profile)

    def build_pyramids(self, factors=None):
        """
        Builds pyramids (overviews) for fast display.
        Requires a file on disk.

        Args:
            factors: List of reduction factors. Default: [2, 4, 8, 16].
        """
        if factors is None:
            factors = [2, 4, 8, 16]
        path = self.path or self._write_tmp()
        with rasterio.open(path, "r+") as ds:
            ds.build_overviews(factors, rasterio.enums.Resampling.nearest)
            ds.update_tags(ns="rio_overview", resampling="nearest")
        return path

    def create_overview(self, factor=4, resampling="average"):
        """
        Creates a reduced-resolution raster (preview).

        Use ``resampling="mode"`` (majority) or ``"nearest"`` for categorical
        rasters: averaging class codes creates classes that do not exist.
        """
        from rasterio.enums import Resampling
        from rasterio.warp import reproject
        new_h = max(1, self.profile["height"] // factor)
        new_w = max(1, self.profile["width"] // factor)
        new_t = rasterio.transform.from_bounds(
            *rasterio.transform.array_bounds(
                self.profile["height"], self.profile["width"],
                self.profile["transform"],
            ),
            new_w, new_h,
        )
        dst = np.zeros((self.data.shape[0], new_h, new_w), dtype=self.data.dtype)
        for i in range(self.data.shape[0]):
            reproject(
                source=self.data[i],
                destination=dst[i],
                src_transform=self.profile["transform"],
                src_crs=self.profile["crs"],
                dst_transform=new_t,
                dst_crs=self.profile["crs"],
                resampling=Resampling[resampling],
            )
        profile = dict(self.profile)
        profile.update(height=new_h, width=new_w, transform=new_t)
        return self._wrap(dst, profile)

    # --- Export --------------------------------------------------------- #

    def export_geotiff(self, path, compress="lzw"):
        """Exports to GeoTIFF."""
        profile = dict(self.profile)
        profile.update(driver="GTiff", compress=compress)
        data = self.data
        if data.ndim == 2:
            data = data[np.newaxis, ...]
        profile.update(count=data.shape[0], height=data.shape[1], width=data.shape[2])
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(data)
        return path

    def export_cog(self, path):
        """Exports to Cloud Optimized GeoTIFF (COG)."""
        profile = dict(self.profile)
        profile.update(driver="GTiff", tiled=True, blockxsize=256, blockysize=256, compress="deflate")
        data = self.data
        if data.ndim == 2:
            data = data[np.newaxis, ...]
        profile.update(count=data.shape[0], height=data.shape[1], width=data.shape[2])
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(data)
            dst.build_overviews([2, 4, 8, 16], rasterio.enums.Resampling.nearest)
            dst.update_tags(ns="rio_overview", resampling="nearest")
        return path

    def export_ascii_grid(self, path, band_index=0):
        """Exports to ASCII Grid (.asc)."""
        band = self.data[band_index]
        t = self.profile["transform"]
        nodata = self.profile.get("nodata", -9999)
        h, w = band.shape
        with open(path, "w") as f:
            f.write(f"ncols         {w}\n")
            f.write(f"nrows         {h}\n")
            f.write(f"xllcorner     {t.c}\n")
            f.write(f"yllcorner     {t.f + h * t.e}\n")
            f.write(f"cellsize      {t.a}\n")
            f.write(f"NODATA_value  {nodata}\n")
            for i in range(h):
                row_str = " ".join(str(band[i, j]) for j in range(w))
                f.write(row_str + "\n")
        return path

    def export_png_map(self, path, colormap="viridis", band_index=0, dpi=150):
        """Exports a colorized PNG image."""
        import matplotlib.pyplot as plt
        band = self.data[band_index].astype("float64")
        nodata = self.profile.get("nodata")
        if nodata is not None:
            band = np.where(band == nodata, np.nan, band)
        fig, ax = plt.subplots(figsize=(10, 10))
        im = ax.imshow(band, cmap=colormap)
        plt.colorbar(im, ax=ax, shrink=0.7)
        ax.set_axis_off()
        fig.savefig(path, dpi=dpi, bbox_inches="tight", pad_inches=0.1)
        plt.close(fig)
        return path

    # --- Representation --------------------------------------------------- #

    def __repr__(self):
        shape = (
            self.profile.get("count"),
            self.profile.get("height"),
            self.profile.get("width"),
        )
        crs = self.profile.get("crs", "N/A")
        loaded = "loaded" if self._data is not None else "not loaded (lazy)"
        return f"RasterTools(shape={shape}, CRS={crs}, data={loaded})"

    def __len__(self):
        return self.profile.get("count", 0)
