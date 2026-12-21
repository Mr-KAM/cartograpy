"""Regions of interest (training areas) for the classification of satellite images."""

from __future__ import annotations

import logging
import os
import warnings
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple, Union

import geopandas as gpd
import pandas as pd
from matplotlib.colors import to_hex
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

logger = logging.getLogger(__name__)

COLUMNS = ["class_id", "class", "color", "geometry"]
PALETTE = ("#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00", "#ffd92f", "#a65628", "#f781bf", "#17becf",
           "#666666", "#1b9e77", "#bcbd22")
_CLASS_NAMES = ("class", "classe", "class_name", "nom_classe", "label", "classname", "name", "nom", "type",
                "landcover", "occupation", "class_id", "id_classe", "code")
_X_NAMES = ("x", "lon", "long", "longitude", "lng", "easting", "est")
_Y_NAMES = ("y", "lat", "latitude", "northing", "nord")
_COLOR_NAMES = ("color", "colour", "couleur")
MAX_CLASSES = 250  # classified maps are written in 8 bits


class _Class(NamedTuple):
    id: int
    color: str


def _pick(columns: Iterable[Any], wanted: Sequence[str]) -> Optional[str]:
    lower = {str(c).strip().casefold(): c for c in columns}
    return next((lower[w] for w in wanted if w in lower), None)


class ROI:
    """
    Training areas: classes (name, color) and the points or polygons drawn for each.

    Create them by hand on an image, with ``edit()`` in a notebook or ``gui()``
    in a window, or import them with ``from_file()``. Coordinates are kept in
    longitude/latitude (EPSG:4326).

    Example
    -------
    >>> roi = ROI("sentinel2.tif", bands=(4, 3, 2))
    >>> roi.add_class("Cocoa", color="#6e4b3a")
    >>> roi.add_class("Forest", color="#1b7837")
    >>> roi.edit()                    # notebook (or roi.gui(): window)
    >>> roi.save("roi.gpkg")
    >>> land = LandCover.from_image("sentinel2.tif", roi)
    """

    def __init__(self, image: Any = None, bands: Optional[Sequence[int]] = None,
                 classes: Optional[Union[Dict[str, str], Sequence[str]]] = None):
        """
        Parameters
        ----------
        image : raster file or RasterTools shown in the editors.
        bands : bands displayed, numbered from 1: three (red, green, blue) or one.
        classes : classes to create, ``["Cocoa", "Forest"]`` or ``{"Cocoa": "#6e4b3a"}``.
        """
        self.image = image
        self.bands = bands
        self._classes: Dict[str, _Class] = {}
        self._items: Tuple[Tuple[str, BaseGeometry], ...] = ()
        self._history: List[Tuple[Tuple[str, BaseGeometry], ...]] = []
        if classes:
            for name in classes:
                self.add_class(name, classes[name] if isinstance(classes, dict) else None)

    def __len__(self) -> int:
        return len(self._items)

    def __repr__(self) -> str:
        return f"ROI({len(self._classes)} classes, {len(self)} zones)"

    # ── Classes ────────────────────────────────────────────────────────────────

    @property
    def classes(self) -> pd.DataFrame:
        """Classes: ``class_id``, ``class``, ``color``, number of ``points`` and ``polygons``."""
        rows = []
        for name, c in self._classes.items():
            kinds = [g.geom_type for n, g in self._items if n == name]
            points = kinds.count("Point")
            rows.append({"class_id": c.id, "class": name, "color": c.color, "points": points,
                         "polygons": len(kinds) - points})
        return pd.DataFrame(rows, columns=["class_id", "class", "color", "points", "polygons"])

    def _check(self, name: str) -> str:
        if name not in self._classes:
            known = ", ".join(self._classes) or "aucune"
            raise ValueError(f"Classe inconnue : {name!r}. Classes : {known}. Créez-la avec add_class().")
        return name

    def add_class(self, name: str, color: Optional[str] = None, class_id: Optional[int] = None) -> "ROI":
        """Creates a class. ``color``: any Matplotlib color (default: next color of a palette)."""
        name = str(name).strip()
        if not name:
            raise ValueError("Donnez un nom à la classe.")
        if name in self._classes:
            raise ValueError(f"La classe {name!r} existe déjà.")
        ids = {c.id for c in self._classes.values()}
        if class_id is None:
            class_id = next(i for i in range(1, MAX_CLASSES + 2) if i not in ids)
        if class_id in ids or not 1 <= class_id <= MAX_CLASSES:
            raise ValueError(f"class_id doit être unique et compris entre 1 et {MAX_CLASSES}, reçu : {class_id}")
        if color is None:
            used = {c.color for c in self._classes.values()}
            color = next((c for c in PALETTE if c not in used), PALETTE[len(self._classes) % len(PALETTE)])
        self._classes[name] = _Class(int(class_id), to_hex(color))
        return self

    def remove_class(self, name: str) -> "ROI":
        """Deletes a class and its areas."""
        del self._classes[self._check(name)]
        self._items = tuple(i for i in self._items if i[0] != name)
        self._history.clear()
        return self

    def rename_class(self, name: str, new_name: str) -> "ROI":
        self._check(name)
        new_name = str(new_name).strip()
        if new_name != name and new_name in self._classes:
            raise ValueError(f"La classe {new_name!r} existe déjà.")
        self._classes = {new_name if n == name else n: c for n, c in self._classes.items()}
        self._items = tuple((new_name if n == name else n, g) for n, g in self._items)
        self._history.clear()
        return self

    def set_color(self, name: str, color: str) -> "ROI":
        self._classes[self._check(name)] = self._classes[name]._replace(color=to_hex(color))
        return self

    # ── Areas ──────────────────────────────────────────────────────────────────

    def _set(self, items: Tuple[Tuple[str, BaseGeometry], ...]) -> None:
        self._history.append(self._items)
        self._items = items

    def add(self, name: str, geometry: Any, crs: Any = 4326) -> "ROI":
        """
        Adds areas to a class: ``(x, y)``, a shapely point or polygon, or a list of them.

        ``crs``: CRS of the coordinates (default: longitude/latitude).
        """
        self._check(name)
        if isinstance(geometry, BaseGeometry) or (len(geometry) == 2 and not hasattr(geometry[0], "__len__")
                                                  and not isinstance(geometry[0], BaseGeometry)):
            geometry = [geometry]
        shapes = [g if isinstance(g, BaseGeometry) else Point(g) for g in geometry]
        series = gpd.GeoSeries(shapes, crs=crs).to_crs(4326).explode(ignore_index=True)
        valid = [g for g in series.make_valid().explode(ignore_index=True) if g.geom_type in ("Point", "Polygon")]
        if not valid:
            raise ValueError("Une zone doit être un point ou un polygone.")
        self._set(self._items + tuple((name, g) for g in valid))
        return self

    def remove(self, index: int) -> "ROI":
        """Deletes an area, by its row number in ``to_gdf()``."""
        if not 0 <= index < len(self._items):
            raise IndexError(f"Pas de zone n° {index} (il y en a {len(self._items)}).")
        self._set(self._items[:index] + self._items[index + 1:])
        return self

    def undo(self) -> "ROI":
        """Cancels the last addition or deletion of areas."""
        if self._history:
            self._items = self._history.pop()
        return self

    def _nearest(self, lon: float, lat: float, tolerance: float) -> Optional[int]:
        """Index of the area under a click, within ``tolerance`` degrees."""
        click = Point(lon, lat)
        distances = [(g.distance(click), g.area, i) for i, (_, g) in enumerate(self._items)]
        best = min(distances, default=None)
        return best[2] if best is not None and best[0] <= tolerance else None

    # ── Import and export ──────────────────────────────────────────────────────

    def to_gdf(self, crs: Any = 4326) -> gpd.GeoDataFrame:
        """GeoDataFrame with one row per area: ``class_id``, ``class``, ``color``, ``geometry``."""
        rows = [(self._classes[n].id, n, self._classes[n].color, g) for n, g in self._items]
        return gpd.GeoDataFrame(rows, columns=COLUMNS, geometry="geometry", crs=4326).to_crs(crs)

    @classmethod
    def from_gdf(cls, gdf: gpd.GeoDataFrame, class_column: Optional[str] = None, color_column: Optional[str] = None,
                 image: Any = None, bands: Optional[Sequence[int]] = None) -> "ROI":
        """Areas from a GeoDataFrame; see ``from_file()``."""
        others = [c for c in gdf.columns if c != gdf.geometry.name]
        column = class_column or _pick(others, _CLASS_NAMES)
        if column is None or column not in others:
            raise ValueError(f"Colonne des classes {'introuvable' if class_column is None else repr(class_column)} : "
                             f"précisez class_column parmi {', '.join(map(str, others)) or '(aucune colonne)'}.")
        if gdf.crs is None:
            raise ValueError("Les ROI n'ont pas de CRS : définissez-le avec .set_crs(...) ou crs=...")
        color_column = color_column or _pick(others, _COLOR_NAMES)
        id_column = _pick(others, ("class_id",))
        gdf = gdf[[*dict.fromkeys([column, *filter(None, (color_column, id_column))]), gdf.geometry.name]]
        kinds = ["Point", "Polygon", "MultiPoint", "MultiPolygon"]
        wrong = (gdf.geometry.isna() | gdf.geometry.is_empty | gdf[column].isna()
                 | ~gdf.geometry.geom_type.isin(kinds))
        if wrong.any():
            warnings.warn(f"{int(wrong.sum())} ROI ignorée(s) : sans géométrie, sans classe, ou ni point ni "
                          "polygone.", UserWarning, stacklevel=2)
        gdf = gdf[~wrong].to_crs(4326).explode(ignore_index=True)
        if gdf.empty:
            raise ValueError("Aucune ROI utilisable (points ou polygones avec une classe).")
        values = gdf[column]
        if pd.api.types.is_float_dtype(values) and (values % 1 == 0).all():
            values = values.astype(int)  # numbers read from a file with empty cells
        roi = cls(image, bands)
        ids = gdf[id_column] if id_column else (values if pd.api.types.is_integer_dtype(values) else None)
        for value in values.drop_duplicates():
            first = values[values == value].index[0]
            color = gdf[color_column][first] if color_column else None
            try:
                color = to_hex(color) if isinstance(color, str) else None
            except ValueError:
                color = None
            number = float(pd.to_numeric(ids[first], errors="coerce")) if ids is not None else 0.0
            taken = {0, *(c.id for c in roi._classes.values())}
            usable = number % 1 == 0 and 0 < number <= MAX_CLASSES and int(number) not in taken
            roi.add_class(str(value), color, int(number) if usable else None)
        shapes = gdf.geometry.make_valid()
        roi._items = tuple((str(v).strip(), part) for v, g in zip(values, shapes)
                           for part in getattr(g, "geoms", [g]) if part.geom_type in ("Point", "Polygon"))
        return roi

    @classmethod
    def from_file(cls, path: Union[str, os.PathLike], class_column: Optional[str] = None, x: Optional[str] = None,
                  y: Optional[str] = None, crs: Any = None, color_column: Optional[str] = None, image: Any = None,
                  bands: Optional[Sequence[int]] = None) -> "ROI":
        """
        Areas from a georeferenced file (GeoPackage, GeoJSON, Shapefile...) or a CSV
        of points.

        Parameters
        ----------
        class_column : column of the classes, names or numbers (default: found
            from usual names: class, classe, label...).
        x, y : CSV: coordinate columns (default: x/y, lon/lat, longitude/latitude...).
        crs : CRS of the coordinates (CSV: EPSG:4326 by default); for other
            files, only needed when the file has none.
        color_column : column of the colors (default: "color" if present).
        image, bands : see ``ROI``.
        """
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Fichier introuvable : {path}")
        if path.suffix.lower() in (".csv", ".txt", ".tsv"):
            gdf = cls._read_csv(path, x, y, crs or 4326)
        else:
            gdf = gpd.read_file(path)
            if gdf.crs is None and crs is not None:
                gdf = gdf.set_crs(crs)
        return cls.from_gdf(gdf, class_column, color_column, image, bands)

    @staticmethod
    def _read_csv(path: Path, x: Optional[str], y: Optional[str], crs: Any) -> gpd.GeoDataFrame:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="cp1252")  # file saved by Excel
        header = text.split("\n", 1)[0]
        sep = max(";\t,", key=header.count)
        from io import StringIO

        table = pd.read_csv(StringIO(text), sep=sep)
        table.columns = [str(c).strip() for c in table.columns]
        cx, cy = x or _pick(table.columns, _X_NAMES), y or _pick(table.columns, _Y_NAMES)
        if cx not in table.columns or cy not in table.columns:
            raise ValueError(f"Colonnes de coordonnées introuvables : précisez x= et y= parmi "
                             f"{', '.join(table.columns)}.")
        xs, ys = (pd.to_numeric(table[c].astype(str).str.replace(",", "."), errors="coerce") for c in (cx, cy))
        gdf = gpd.GeoDataFrame(table.drop(columns=[cx, cy]), geometry=gpd.points_from_xy(xs, ys), crs=crs)
        if gdf.crs.is_geographic and (xs.abs().max() > 180 or ys.abs().max() > 90):
            raise ValueError("Les coordonnées ne sont pas en degrés : précisez le CRS, par exemple crs=32630.")
        gdf.loc[xs.isna() | ys.isna(), "geometry"] = None
        return gdf

    def save(self, path: Union[str, os.PathLike], crs: Any = 4326) -> Path:
        """
        Writes the areas; the format follows the extension: ``.gpkg`` (recommended),
        ``.geojson``, ``.shp`` or ``.csv`` (points only: ``class_id, class, color, x, y``).
        """
        path = Path(path)
        gdf = self.to_gdf(crs)
        if gdf.empty:
            raise ValueError("Aucune zone à enregistrer.")
        suffix = path.suffix.lower()
        points = gdf.geometry.geom_type == "Point"
        if suffix not in (".gpkg", ".geojson", ".json", ".shp", ".csv"):
            raise ValueError(f"Extension non gérée : {suffix!r} (.gpkg, .geojson, .shp ou .csv)")
        if suffix == ".csv" and not points.all():
            raise ValueError("Un CSV ne garde que des points : enregistrez les polygones en .gpkg ou .geojson.")
        if suffix == ".shp" and points.any() and not points.all():
            raise ValueError("Un shapefile ne mélange pas points et polygones : utilisez .gpkg ou .geojson.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if suffix == ".csv":
            table = pd.DataFrame(gdf.drop(columns="geometry"))
            table["x"], table["y"] = gdf.geometry.x, gdf.geometry.y
            table.to_csv(path, index=False, encoding="utf-8-sig")
        elif suffix in (".geojson", ".json"):
            gdf.to_file(path, driver="GeoJSON")
        else:
            gdf.to_file(path, **({"layer": "roi", "driver": "GPKG"} if suffix == ".gpkg" else {}))
        return path

    # ── Editors ────────────────────────────────────────────────────────────────

    def edit(self, image: Any = None, bands: Optional[Sequence[int]] = None, height: int = 560,
             lang: str = "fr") -> Any:
        """
        Interactive map in a notebook (Jupyter, JupyterLab, VS Code, Colab): create
        classes, choose their color, click points or draw polygons on the image.

        Changes are written in this ROI as you go. Needs
        ``pip install 'cartograpy[classification]'``.
        """
        from ._roi_notebook import editor

        self._use(image, bands)
        return editor(self, height, lang)

    def gui(self, image: Any = None, bands: Optional[Sequence[int]] = None, lang: str = "fr") -> "ROI":
        """
        Same editor in a tkinter window, for scripts. Returns this ROI once the
        window is closed.
        """
        from ._roi_tk import run

        self._use(image, bands)
        run(self, lang)
        return self

    def _use(self, image: Any, bands: Optional[Sequence[int]]) -> None:
        if image is not None:
            self.image = image
        if bands is not None:
            self.bands = bands
        if self.image is None:
            raise ValueError("Indiquez l'image à afficher : ROI(image=...) ou image=...")
