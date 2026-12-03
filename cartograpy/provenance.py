"""Provenance records for data fetched by cartograpy and maps saved with it.

Data-access classes attach a record to what they return:

- pandas / GeoPandas objects: ``obj.attrs["provenance"]`` (pandas keeps
  ``attrs`` through copies, ``to_crs`` and most row/column operations);
- downloaded files (DEM, Earth Engine): a ``<file>.provenance.json`` sidecar;
- other objects (e.g. ``RasterTools`` from STAC): a ``provenance`` attribute.

``Map.save(..., metadata=True)`` collects these records into ``<map>.json``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Optional, Union

KEY = "provenance"

# Libraries reported in the map metadata file.
CORE_LIBRARIES = ("cartograpy", "geopandas", "shapely", "pyproj", "cartopy", "matplotlib", "rasterio")


def _version(dist: str) -> Optional[str]:
    try:
        return version(dist)
    except PackageNotFoundError:
        return None


def _jsonable(value: Any) -> Any:
    """Parameters may hold GeoDataFrames, tuples, dates...: keep JSON-safe forms."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "total_bounds"):  # GeoDataFrame / GeoSeries used as an area
        return {"bounds": [float(b) for b in value.total_bounds], "crs": str(value.crs)}
    return str(value)


def record(provider: str, request: Any, parameters: Optional[dict] = None,
           license: Optional[str] = None) -> dict:
    """Builds a provenance record (provider, request URL/id, parameters, UTC time, version)."""
    rec = {
        "provider": provider,
        "request": _jsonable(request),
        "parameters": _jsonable(parameters or {}),
        "accessed_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cartograpy_version": _version("cartograpy"),
    }
    if license:
        rec["license"] = license
    return rec


def stamp(obj: Any, provider: str, request: Any, parameters: Optional[dict] = None,
          license: Optional[str] = None) -> Any:
    """Attaches a provenance record to ``obj`` and returns ``obj``.

    pandas objects get ``obj.attrs["provenance"]``, paths get a
    ``<path>.provenance.json`` sidecar, anything else a ``provenance`` attribute.
    """
    rec = record(provider, request, parameters, license)
    if hasattr(obj, "attrs") and isinstance(getattr(obj, "attrs"), dict):
        obj.attrs[KEY] = rec
    elif isinstance(obj, (str, Path)):
        sidecar_path(obj).write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        try:
            setattr(obj, KEY, rec)
        except AttributeError:  # immutable object: nothing to attach to
            pass
    return obj


def sidecar_path(path: Union[str, Path]) -> Path:
    path = Path(path)
    return path.with_name(path.name + ".provenance.json")


def get(obj: Any) -> Optional[dict]:
    """Returns the provenance record of a stamped object, path or None."""
    if obj is None:
        return None
    attrs = getattr(obj, "attrs", None)
    if isinstance(attrs, dict) and KEY in attrs:
        return attrs[KEY]
    if isinstance(obj, (str, Path)):
        side = sidecar_path(obj)
        if side.exists():
            return json.loads(side.read_text(encoding="utf-8"))
        return None
    return getattr(obj, KEY, None)


def library_versions() -> dict:
    return {name: _version(name) for name in CORE_LIBRARIES}
