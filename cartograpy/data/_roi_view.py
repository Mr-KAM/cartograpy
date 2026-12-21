"""Display of a satellite image under the ROI editors (notebook and tkinter)."""

from __future__ import annotations

import os
from typing import Any, List, Optional, Sequence, Tuple

import numpy as np
import rasterio
from rasterio.enums import ColorInterp
from rasterio.vrt import WarpedVRT
from rasterio.warp import Resampling, transform, transform_bounds
from rasterio.windows import from_bounds

Bounds = Tuple[float, float, float, float]


def to_mercator(lon: float, lat: float) -> Tuple[float, float]:
    x, y = transform("EPSG:4326", "EPSG:3857", [lon], [lat])
    return x[0], y[0]


def to_lonlat(x: float, y: float) -> Tuple[float, float]:
    lon, lat = transform("EPSG:3857", "EPSG:4326", [x], [y])
    return lon[0], lat[0]


class ImageView:
    """Renders any part of an image in Web Mercator, reading only the pixels needed."""

    def __init__(self, image: Any, bands: Optional[Sequence[int]] = None):
        self._memory: Any = None
        if isinstance(image, (str, os.PathLike)):
            self.href = str(image)
        elif hasattr(image, "profile") and hasattr(image, "data"):  # RasterTools
            profile = {k: v for k, v in image.profile.items() if k in
                       ("height", "width", "count", "dtype", "crs", "transform", "nodata")}
            self._memory = rasterio.MemoryFile()
            with self._memory.open(driver="GTiff", tiled=True, **profile) as dst:
                dst.write(image.data)
            self.href = self._memory.name
        else:
            raise TypeError("image doit être un chemin de fichier ou un RasterTools")
        with rasterio.open(self.href) as src:
            if src.crs is None:
                raise ValueError("L'image n'est pas géoréférencée (pas de CRS) : impossible d'y placer des ROI.")
            self.count = src.count
            self.names = [f"{i}" + (f" – {d}" if d else "") for i, d in enumerate(src.descriptions, start=1)]
            rgb = [src.colorinterp.index(c) + 1 for c in (ColorInterp.red, ColorInterp.green, ColorInterp.blue)
                   if c in src.colorinterp]
            self.bounds: Bounds = transform_bounds(src.crs, "EPSG:3857", *src.bounds)
        self._ranges: dict = {}
        if bands is None:
            bands = rgb if len(rgb) == 3 else ((3, 2, 1) if self.count >= 3 else (1,))
        self.bands: List[int] = []
        self.set_bands(bands)

    def set_bands(self, bands: Sequence[int]) -> None:
        """Bands shown (numbered from 1): three for a color composite, or one in gray."""
        bands = [int(b) for b in ([bands] if isinstance(bands, (int, np.integer)) else bands)]
        if len(bands) not in (1, 3) or not all(1 <= b <= self.count for b in bands):
            raise ValueError(f"bands : 1 ou 3 numéros entre 1 et {self.count}, reçu {tuple(bands)}")
        self.bands = bands

    @property
    def lonlat_bounds(self) -> Bounds:
        return transform_bounds("EPSG:3857", "EPSG:4326", *self.bounds)

    def _read(self, bounds: Bounds, width: int, height: int, bands: Sequence[int]) -> Tuple[np.ndarray, np.ndarray]:
        with rasterio.open(self.href) as src, WarpedVRT(src, crs="EPSG:3857", resampling=Resampling.nearest,
                                                        add_alpha=src.nodata is None) as vrt:
            window = from_bounds(*bounds, transform=vrt.transform)
            data = vrt.read(list(bands), window=window, out_shape=(len(bands), height, width), boundless=False)
            mask = vrt.read_masks(list(bands), window=window, out_shape=(len(bands), height, width))
        return data.astype("float32"), (mask > 0).all(axis=0) & np.isfinite(data.astype("float32")).all(axis=0)

    def _range(self, band: int) -> Tuple[float, float]:
        if band not in self._ranges:
            data, valid = self._read(self.bounds, 512, 512, [band])
            values = data[0][valid]
            low, high = np.percentile(values, [2, 98]) if values.size else (0.0, 1.0)
            self._ranges[band] = (float(low), float(high) if high > low else float(low) + 1.0)
        return self._ranges[band]

    def render(self, bounds: Optional[Bounds] = None, size: int = 900) -> Optional[Tuple[np.ndarray, Bounds]]:
        """RGBA picture (uint8) of the part of the image inside ``bounds`` (EPSG:3857), and its exact bounds."""
        full = self.bounds
        b = full if bounds is None else (max(bounds[0], full[0]), max(bounds[1], full[1]),
                                         min(bounds[2], full[2]), min(bounds[3], full[3]))
        if b[0] >= b[2] or b[1] >= b[3]:
            return None
        scale = size / max(b[2] - b[0], b[3] - b[1])
        width, height = max(1, round((b[2] - b[0]) * scale)), max(1, round((b[3] - b[1]) * scale))
        data, valid = self._read(b, width, height, self.bands)
        out = np.zeros((height, width, 4), dtype="uint8")
        for i in range(3):
            band = i if len(self.bands) == 3 else 0
            low, high = self._range(self.bands[band])
            stretched = np.clip(np.nan_to_num(data[band] - low) / (high - low), 0, 1)
            out[..., i] = (255 * stretched).astype("uint8")
        out[..., 3] = np.where(valid, 255, 0)
        return out, b
