"""Supervised classification of satellite images from training areas (ROI)."""

from __future__ import annotations

import logging
import os
import warnings
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.enums import ColorInterp
from rasterio.features import rasterize
from rasterio.vrt import WarpedVRT
from rasterio.warp import Resampling
from rasterio.windows import Window
from scipy import ndimage
from tqdm import tqdm

from ._optional import _import_optional_dependency

logger = logging.getLogger(__name__)

BLOCK = 1024  # pixels: size of the blocks read, sampled and classified
METHODS = ("random_forest", "svm", "gradient_boosting")
FEW_PIXELS = 30  # below, a class is reported as poorly sampled

# normalized differences (a - b) / (a + b): they do not depend on the scale of the reflectances
INDICES: Dict[str, Tuple[str, str]] = {
    "ndvi": ("nir", "red"), "gndvi": ("nir", "green"), "ndre": ("nir", "rededge"), "ndwi": ("green", "nir"),
    "mndwi": ("green", "swir1"), "ndmi": ("nir", "swir1"), "ndbi": ("swir1", "nir"), "nbr": ("nir", "swir2"),
}
_BAND_NAMES = ("blue", "green", "red", "rededge", "nir", "swir1", "swir2")


class Stack:
    """Bands of one image, or of several files put on the grid of the first one."""

    def __init__(self, image: Any, bands: Optional[Sequence[int]] = None):
        self._memory: List[Any] = []
        items = list(image) if isinstance(image, (list, tuple)) else [image]
        if not items:
            raise ValueError("Aucune image fournie.")
        self.hrefs = [self._href(i) for i in items]
        self.layers: List[Tuple[int, int]] = []  # (file, band)
        descriptions: List[Optional[str]] = []
        for n, href in enumerate(self.hrefs):
            with rasterio.open(href) as src:
                if src.crs is None:
                    raise ValueError(f"L'image n'a pas de CRS : {os.path.basename(href)}")
                if src.transform.b or src.transform.d:
                    raise ValueError("L'image est inclinée par rapport à son CRS : reprojetez-la d'abord.")
                if n == 0:
                    self.crs, self.transform = src.crs, src.transform
                    self.height, self.width = src.height, src.width
                for b in range(1, src.count + 1):
                    if src.colorinterp[b - 1] != ColorInterp.alpha:  # transparency: a mask, not a measure
                        self.layers.append((n, b))
                        descriptions.append(src.descriptions[b - 1])
        if bands is not None:
            wanted = [int(b) for b in bands]
            if not wanted or not all(1 <= b <= len(self.layers) for b in wanted):
                raise ValueError(f"bands : numéros entre 1 et {len(self.layers)}, reçu {tuple(bands)}")
        else:
            wanted = list(range(1, len(self.layers) + 1))
        self.numbers = wanted
        self.descriptions = descriptions

    def _href(self, item: Any) -> str:
        if isinstance(item, (str, os.PathLike)):
            return str(item)
        if hasattr(item, "profile") and hasattr(item, "data"):  # RasterTools
            profile = {k: v for k, v in item.profile.items() if k in
                       ("height", "width", "count", "dtype", "crs", "transform", "nodata")}
            memory = rasterio.MemoryFile()
            with memory.open(driver="GTiff", tiled=True, **profile) as dst:
                dst.write(item.data)
            self._memory.append(memory)
            return memory.name
        raise TypeError("image doit être un fichier, un RasterTools ou une liste de fichiers")

    @contextmanager
    def reader(self) -> Iterator[Any]:
        """Function (band numbers, window) -> (data float32, valid mask)."""
        opened: List[Any] = []
        try:
            sources = []
            for href in self.hrefs:
                src = rasterio.open(href)
                opened.append(src)
                same = (src.crs == self.crs and src.width == self.width and src.height == self.height and
                        src.transform.almost_equals(self.transform, 1e-6 * abs(self.transform.a)))
                if not same:
                    src = WarpedVRT(src, crs=self.crs, transform=self.transform, width=self.width,
                                    height=self.height, resampling=Resampling.nearest, add_alpha=src.nodata is None)
                    opened.append(src)
                sources.append(src)

            def read(numbers: Sequence[int], window: Window) -> Tuple[np.ndarray, np.ndarray]:
                data = np.empty((len(numbers), int(window.height), int(window.width)), dtype="float32")
                valid = np.ones(data.shape[1:], dtype=bool)
                for i, number in enumerate(numbers):
                    n, b = self.layers[number - 1]
                    data[i] = sources[n].read(b, window=window)
                    valid &= sources[n].read_masks(b, window=window) > 0
                valid &= np.isfinite(data).all(axis=0)
                data[:, ~valid] = 0
                return data, valid

            yield read
        finally:
            for src in reversed(opened):
                src.close()

    def windows(self) -> List[Window]:
        return [Window(c, r, min(BLOCK, self.width - c), min(BLOCK, self.height - r))
                for r in range(0, self.height, BLOCK) for c in range(0, self.width, BLOCK)]


class Features:
    """Variables given to the classifier: bands, spectral indices, local texture."""

    def __init__(self, stack: Stack, indices: Sequence[str] = (), band_names: Optional[Dict[str, int]] = None,
                 texture: bool = False):
        self.stack = stack
        self.indices = [str(i).lower() for i in ([indices] if isinstance(indices, str) else indices or ())]
        names = {str(k).lower(): int(v) for k, v in (band_names or {}).items()}
        if not names:  # names written in the file, if they are standard ones
            names = {d.lower(): i for i, d in enumerate(stack.descriptions, start=1) if d and d.lower() in _BAND_NAMES}
        wrong = {k: v for k, v in names.items() if not 1 <= v <= len(stack.layers)}
        if wrong:
            raise ValueError(f"band_names : numéros entre 1 et {len(stack.layers)}, reçu {wrong}")
        self.pairs = []
        for index in self.indices:
            if index not in INDICES:
                raise ValueError(f"Indice inconnu : {index!r}. Disponibles : {', '.join(INDICES)}")
            missing = [b for b in INDICES[index] if b not in names]
            if missing:
                raise ValueError(f"{index} demande la bande {' et '.join(missing)} : indiquez son numéro, par exemple "
                                 f"band_names={{{', '.join(f'{b!r}: ...' for b in INDICES[index])}}}")
            self.pairs.append((names[INDICES[index][0]], names[INDICES[index][1]]))
        self.numbers = list(stack.numbers)
        self.read_numbers = list(dict.fromkeys(self.numbers + [b for pair in self.pairs for b in pair]))
        self.texture = bool(texture)
        self.names = [f"band_{b}" for b in self.numbers] + self.indices
        if self.texture:
            self.names += [f"{kind}_{b}" for b in self.numbers for kind in ("mean", "std")]

    def compute(self, read: Any, window: Window) -> Tuple[np.ndarray, np.ndarray]:
        """(features × height × width, valid mask) of a window."""
        pad = 2 if self.texture else 0
        c0, r0 = max(0, window.col_off - pad), max(0, window.row_off - pad)
        c1 = min(self.stack.width, window.col_off + window.width + pad)
        r1 = min(self.stack.height, window.row_off + window.height + pad)
        data, valid = read(self.read_numbers, Window(c0, r0, c1 - c0, r1 - r0))
        at = {b: i for i, b in enumerate(self.read_numbers)}
        layers = [data[at[b]] for b in self.numbers]
        for a, b in self.pairs:
            total = data[at[a]] + data[at[b]]
            layers.append(np.divide(data[at[a]] - data[at[b]], total, out=np.zeros_like(total), where=total != 0))
        if self.texture:  # mean and standard deviation of the valid pixels, 5 × 5
            weight = ndimage.uniform_filter(valid.astype("float64"), 5, mode="constant")
            weight = np.where(weight > 1e-9, weight, 1)
            for b in self.numbers:
                values = data[at[b]].astype("float64")
                offset = float(values[valid].mean()) if valid.any() else 0.0
                values = np.where(valid, values - offset, 0)
                mean = ndimage.uniform_filter(values, 5, mode="constant") / weight
                square = ndimage.uniform_filter(values**2, 5, mode="constant") / weight
                layers += [(mean + offset).astype("float32"),
                           np.sqrt(np.maximum(square - mean**2, 0)).astype("float32")]
        core = (slice(int(window.row_off - r0), int(window.row_off - r0 + window.height)),
                slice(int(window.col_off - c0), int(window.col_off - c0 + window.width)))
        return np.stack([layer[core] for layer in layers]), valid[core]


class Samples(NamedTuple):
    """Pixels found under the training areas."""

    X: np.ndarray  # (pixels, features)
    y: np.ndarray  # class code of each pixel
    area: np.ndarray  # row number of its ROI


def _sample(features: Features, gdf: gpd.GeoDataFrame, progress: bool = False) -> Samples:
    """Values of the pixels whose center is in a ROI (or that contain a point)."""
    stack = features.stack
    n = len(gdf)
    codes = gdf["class_id"].to_numpy()
    shapes = list(gdf.geometry)
    bounds = gdf.geometry.bounds.to_numpy()
    inverse = ~stack.transform
    corners = np.array([[*(inverse * (b[0], b[1])), *(inverse * (b[2], b[3]))] for b in bounds]).reshape(n, 4)
    left, right = np.minimum(corners[:, 0], corners[:, 2]), np.maximum(corners[:, 0], corners[:, 2])
    top, bottom = np.minimum(corners[:, 1], corners[:, 3]), np.maximum(corners[:, 1], corners[:, 3])
    found: List[Tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    conflicts = 0
    with stack.reader() as read:
        for window in tqdm(stack.windows(), desc="ROI", disable=not progress, leave=False):
            here = np.flatnonzero((right >= window.col_off) & (left <= window.col_off + window.width) &
                                  (bottom >= window.row_off) & (top <= window.row_off + window.height))
            if not len(here):
                continue
            transform = rasterio.windows.transform(window, stack.transform)
            size = (int(window.height), int(window.width))
            owner = np.zeros(size, dtype="int32")  # 1 + ROI number
            clash = np.zeros(size, dtype=bool)
            for i in here:
                burned = rasterize([shapes[i]], out_shape=size, transform=transform, dtype="uint8",
                                   all_touched=False).astype(bool)
                if not burned.any() and right[i] - left[i] < 3 and bottom[i] - top[i] < 3:
                    # smaller than a pixel: the pixel holding its center
                    x, y = inverse * (shapes[i].representative_point().coords[0])
                    r, c = int(np.floor(y - window.row_off)), int(np.floor(x - window.col_off))
                    if 0 <= r < size[0] and 0 <= c < size[1]:
                        burned[r, c] = True
                taken = burned & (owner > 0)
                if taken.any():
                    clash |= taken & (codes[np.maximum(owner - 1, 0)] != codes[i])
                owner[burned & ~taken] = i + 1
            if not owner.any():
                continue
            values, valid = features.compute(read, window)
            conflicts += int((clash & valid).sum())
            keep = (owner > 0) & valid & ~clash
            found.append((values[:, keep].T, codes[owner[keep] - 1], owner[keep] - 1))
    if conflicts:
        warnings.warn(f"{conflicts} pixel(s) couverts par des ROI de classes différentes : ils sont ignorés.",
                      UserWarning, stacklevel=5)
    if not found:
        return Samples(np.empty((0, len(features.names)), "float32"), np.empty(0, int), np.empty(0, int))
    return Samples(*(np.concatenate(part) for part in zip(*found)))


def prepare_areas(gdf: gpd.GeoDataFrame, crs: Any, buffer: Optional[float]) -> gpd.GeoDataFrame:
    """ROI in the CRS of the image, points enlarged by ``buffer`` meters."""
    if buffer is not None:
        if buffer <= 0:
            raise ValueError("buffer doit être positif (en mètres)")
        points = gdf.geometry.geom_type == "Point"
        if points.any():
            local = gdf.estimate_utm_crs()
            wide = gdf.geometry[points].to_crs(local).buffer(buffer).to_crs(gdf.crs)
            gdf = gdf.copy()
            gdf.loc[points, gdf.geometry.name] = wide
    return gdf.to_crs(crs).reset_index(drop=True)


def split(samples: Samples, share: float, random_state: Optional[int], names: Dict[int, str]) -> np.ndarray:
    """True for validation pixels. Whole ROI are kept together, class by class."""
    rng = np.random.default_rng(random_state)
    held = np.zeros(len(samples.y), dtype=bool)
    alone: List[str] = []
    if share == 0:
        return held
    for code in np.unique(samples.y):
        areas = np.unique(samples.area[samples.y == code])
        if len(areas) < 2:
            alone.append(names[int(code)])
            continue
        count = min(max(1, int(round(share * len(areas)))), len(areas) - 1)
        held |= np.isin(samples.area, rng.permutation(areas)[:count])
    if alone:
        warnings.warn(f"Une seule ROI pour : {', '.join(alone)}. Ces classes ne peuvent pas être validées ; ajoutez "
                      "des ROI à des endroits différents.", UserWarning, stacklevel=5)
    return held


def make_classifier(method: Any, random_state: Optional[int], options: Dict[str, Any]) -> Any:
    """scikit-learn estimator for a method name, or the estimator given."""
    if not isinstance(method, str):
        if not (hasattr(method, "fit") and hasattr(method, "predict")):
            raise TypeError("method doit être un nom ou un classificateur scikit-learn (fit, predict)")
        if options:
            raise ValueError("Réglez directement le classificateur fourni dans method.")
        return method
    if method not in METHODS:
        raise ValueError(f"method inconnue : {method!r} ({', '.join(METHODS)})")
    ensemble = _import_optional_dependency("sklearn.ensemble", "classification", "scikit-learn")
    if method == "random_forest":
        return ensemble.RandomForestClassifier(**{"n_estimators": 200, "n_jobs": -1, "random_state": random_state,
                                                  **options})
    if method == "gradient_boosting":
        return ensemble.HistGradientBoostingClassifier(**{"random_state": random_state, **options})
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    return make_pipeline(StandardScaler(), SVC(**{"C": 10, "random_state": random_state, **options}))


class Trained(NamedTuple):
    model: Any
    confusion: np.ndarray  # (256, 256) pixels, reference code × mapped code, on the validation ROI
    pixels: Dict[int, Tuple[int, int, int]]  # code -> (ROI, training pixels, validation pixels)


def train(features: Features, gdf: gpd.GeoDataFrame, names: Dict[int, str], method: Any, validation: float,
          max_pixels: Optional[int], random_state: Optional[int], options: Dict[str, Any],
          progress: bool) -> Trained:
    model = make_classifier(method, random_state, options)  # first: a wrong option should fail before reading
    samples = _sample(features, gdf, progress)
    # same order whatever the reading blocks, so that the result is reproducible
    order = np.lexsort((*samples.X.T[::-1], samples.area))
    samples = Samples(samples.X[order], samples.y[order], samples.area[order])
    outside = len(gdf) - len(np.unique(samples.area))
    if len(samples.y) == 0:
        raise ValueError("Aucune ROI ne tombe sur des pixels valides de l'image : vérifiez l'emprise et le CRS.")
    if outside:
        warnings.warn(f"{outside} ROI sur {len(gdf)} hors de l'image, ou sans pixel valide : elles sont ignorées.",
                      UserWarning, stacklevel=4)
    present = np.unique(samples.y)
    lost = [names[c] for c in names if c not in present]
    if lost:
        warnings.warn(f"Classe(s) sans aucun pixel, absentes de la carte : {', '.join(lost)}.", UserWarning,
                      stacklevel=4)
    if len(present) < 2:
        raise ValueError("Il faut des ROI d'au moins 2 classes sur l'image.")
    held = split(samples, validation, random_state, names)
    rng = np.random.default_rng(random_state)
    chosen, pixels, poor = [], {}, []
    for code in present:
        index = np.flatnonzero((samples.y == code) & ~held)
        if len(index) < FEW_PIXELS:
            poor.append(f"{names[int(code)]} ({len(index)})")
        if max_pixels is not None and len(index) > max_pixels:
            index = rng.choice(index, max_pixels, replace=False)
        chosen.append(index)
        pixels[int(code)] = (len(np.unique(samples.area[samples.y == code])), len(index),
                             int(((samples.y == code) & held).sum()))
    if poor:
        warnings.warn(f"Peu de pixels d'entraînement (moins de {FEW_PIXELS}) : {', '.join(poor)}. Ajoutez des ROI, "
                      "ou élargissez les points avec buffer=.", UserWarning, stacklevel=4)
    index = np.sort(np.concatenate(chosen))
    model.fit(samples.X[index], samples.y[index])
    confusion = np.zeros((256, 256), dtype="int64")
    if held.any():
        np.add.at(confusion, (samples.y[held], np.asarray(model.predict(samples.X[held])).astype(int)), 1)
    return Trained(model, confusion, pixels)


def predict(features: Features, model: Any, path: str, colors: Dict[int, str], names: Dict[int, str],
            progress: bool) -> None:
    """Classifies the image block by block in a GeoTIFF (0 = no data)."""
    stack = features.stack
    tiled = {"tiled": True, "blockxsize": 256, "blockysize": 256} if min(stack.height, stack.width) >= 256 else {}
    with rasterio.open(path, "w", driver="GTiff", dtype="uint8", count=1, height=stack.height, width=stack.width,
                       crs=stack.crs, transform=stack.transform, nodata=0, compress="deflate", **tiled) as dst:
        with stack.reader() as read:
            for window in tqdm(stack.windows(), desc="Classification", disable=not progress or
                               stack.height * stack.width < 4 * BLOCK**2, leave=False):
                values, valid = features.compute(read, window)
                out = np.zeros(valid.shape, dtype="uint8")
                if valid.any():
                    out[valid] = np.asarray(model.predict(values[:, valid].T)).astype("uint8")
                dst.write(out, 1, window=window)
        dst.write_colormap(1, {0: (0, 0, 0, 0), **{
            c: tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) + (255,) for c, color in colors.items()}})
        dst.update_tags(1, **{f"CLASS_{c}": n for c, n in names.items()})


def confusion_at(href: str, gdf: gpd.GeoDataFrame) -> np.ndarray:
    """Confusion (reference code × mapped code) between a classified file and reference areas."""
    samples = _sample(Features(Stack(href)), gdf)
    confusion = np.zeros((256, 256), dtype="int64")
    np.add.at(confusion, (samples.y.astype(int), samples.X[:, 0].astype(int)), 1)
    return confusion
