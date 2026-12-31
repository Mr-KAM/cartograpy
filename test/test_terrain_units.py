"""Slope on a DEM in degrees (EPSG:4326) must be computed in metres, like on a projected DEM."""
import math

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from cartograpy.data import DEM
from cartograpy.processing import RasterTools

GRADE = 0.10  # 10 m of height per 100 m eastwards -> atan(0.1) = 5.71 deg
EXPECTED = math.degrees(math.atan(GRADE))


def _write(path, crs, cell, cell_m_x):
    n = 60
    x = np.arange(n) * cell_m_x
    z = np.tile(200 + GRADE * x, (n, 1)).astype("float32")
    origin_x, origin_y = (-5.5, 7.0) if crs == "EPSG:4326" else (300000, 780000)
    with rasterio.open(path, "w", driver="GTiff", height=n, width=n, count=1, dtype="float32",
                       crs=crs, transform=from_origin(origin_x, origin_y, cell, cell), nodata=-9999) as dst:
        dst.write(z, 1)
    return path


@pytest.fixture
def geographic(tmp_path):
    cell = 1 / 3600  # one arc-second
    lat = 7.0 - 30 * cell
    cell_m_x = cell * 111_320 * math.cos(math.radians(lat))
    return _write(tmp_path / "geo.tif", "EPSG:4326", cell, cell_m_x)


@pytest.fixture
def projected(tmp_path):
    return _write(tmp_path / "utm.tif", "EPSG:32630", 30.0, 30.0)


@pytest.mark.parametrize("which", ["geographic", "projected"])
def test_rastertools_slope_in_metres(which, request):
    rt = RasterTools(str(request.getfixturevalue(which)))
    s = np.asarray(rt.compute_slope(degrees=True).data)[0][5:-5, 5:-5]
    assert np.nanmedian(s) == pytest.approx(EXPECTED, rel=0.02)


@pytest.mark.parametrize("which", ["geographic", "projected"])
def test_dem_slope_in_metres(which, request):
    s = DEM.slope(str(request.getfixturevalue(which)))[5:-5, 5:-5]
    assert np.nanmedian(s) == pytest.approx(EXPECTED, rel=0.02)
