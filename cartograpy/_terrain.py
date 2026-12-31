"""Cell size in metres of a raster grid, for terrain derivatives (slope, aspect, hillshade)."""
import math

import rasterio.crs

M_PER_DEG_LAT = 110_574.0   # metres per degree of latitude (WGS 84, mean)
M_PER_DEG_LON_EQ = 111_320.0  # metres per degree of longitude at the equator


def metric_cellsize(transform, crs, n_rows):
    """Return (dx, dy) in metres.

    In a geographic CRS the cell size in degrees is converted at the grid's central latitude:
    longitude spacing shrinks with cos(latitude), latitude spacing does not. In a projected CRS
    the transform is already in metres (or the CRS's linear unit) and is returned as is.
    """
    cx, cy = abs(transform.a), abs(transform.e)
    geographic = False
    if crs is not None:
        try:
            geographic = rasterio.crs.CRS.from_user_input(crs).is_geographic
        except Exception:
            geographic = False
    if not geographic:
        return cx, cy
    lat = transform.f + (n_rows / 2.0) * transform.e
    return cx * M_PER_DEG_LON_EQ * math.cos(math.radians(lat)), cy * M_PER_DEG_LAT
