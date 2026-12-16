"""Régressions : nodata NaN, fenêtre STAC qui déborde, carte raster seule."""
import datetime

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from cartograpy.processing import RasterTools
from cartograpy.processing.raster import _is_nodata


def _rt_nan():
    data = np.array([[[0.1, np.nan], [0.3, 0.2]]], dtype="float32")
    profile = dict(driver="GTiff", dtype="float32", nodata=np.nan, count=1,
                   width=2, height=2, crs="EPSG:32630",
                   transform=from_origin(0, 2, 1, 1))
    return RasterTools((data, profile))


def test_is_nodata_handles_nan_nodata_and_nan_values():
    a = np.array([1.0, np.nan, 0.0])
    assert _is_nodata(a, np.nan).tolist() == [False, True, False]
    assert _is_nodata(a, 0).tolist() == [False, True, True]
    assert _is_nodata(np.array([1, 0]), None).tolist() == [False, False]


def test_band_statistics_with_nan_nodata():
    st = _rt_nan().band_statistics()[0]
    assert st["valid_pixels"] == 3
    assert st["min"] == pytest.approx(0.1)
    assert st["max"] == pytest.approx(0.3)


def test_stretch_contrast_with_nan_nodata_is_finite_on_valid_pixels():
    out = _rt_nan().stretch_contrast().data[0]
    assert np.isfinite(out[[0, 1, 1], [0, 0, 1]]).all()


def _tif(path, x0=500000, y0=800000, size=100, res=10):
    data = np.arange(size * size, dtype="uint16").reshape(size, size) + 1
    with rasterio.open(path, "w", driver="GTiff", width=size, height=size,
                       count=1, dtype="uint16", crs="EPSG:32630", nodata=0,
                       transform=from_origin(x0, y0, res, res)) as dst:
        dst.write(data, 1)
    return data


def test_stac_load_window_overflowing_the_scene_stays_georeferenced(tmp_path):
    pystac = pytest.importorskip("pystac")
    from cartograpy.data.stac import STACResults
    tif = tmp_path / "b04.tif"
    data = _tif(tif)
    item = pystac.Item("t", None, [-3.1, 7.2, -3.0, 7.3],
                       datetime.datetime(2026, 1, 1), {})
    item.add_asset("B04", pystac.Asset(str(tif)))
    with rasterio.open(tif) as src:
        b = src.bounds
    # emprise qui déborde de 500 m à l'ouest et au nord de la scène
    from rasterio.warp import transform_bounds
    bbox = list(transform_bounds("EPSG:32630", "EPSG:4326",
                                 b.left - 500, b.bottom + 200,
                                 b.left + 300, b.top + 500))
    rt = STACResults([item]).load(["B04"], bbox=bbox)
    t = rt.profile["transform"]
    # le premier pixel lu doit être le coin haut-gauche de la scène
    assert t.c == pytest.approx(b.left)
    assert t.f == pytest.approx(b.top)
    assert rt.data[0, 0, 0] == data[0, 0]


def test_map_with_only_a_projected_raster_renders(tmp_path):
    ccrs = pytest.importorskip("cartopy.crs")
    from cartograpy.mapper import Map
    tif = tmp_path / "r.tif"
    _tif(tif)
    m = Map(projection=ccrs.UTM(30), basemap=False, title="")
    m.add_raster(raster_path=str(tif))
    m.save(str(tmp_path / "r.png"), dpi=50)          # levait « NaN or Inf »
    assert (tmp_path / "r.png").stat().st_size > 0
    assert m.ax.get_xlabel() == "" and m.ax.get_ylabel() == ""
