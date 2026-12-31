"""Tests for cartograpy.mapper.webmap (WebMap: folium + optional GPU engines)."""
import json

import numpy as np
import pytest
import geopandas as gpd
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import Point, Polygon

from cartograpy import WebMap


@pytest.fixture
def polygons():
    return gpd.GeoDataFrame(
        {"pop": [10, 20, 30]},
        geometry=[
            Polygon([(-5, 4), (-4, 4), (-4, 5), (-5, 5)]),
            Polygon([(-4, 4), (-3, 4), (-3, 5), (-4, 5)]),
            Polygon([(-5, 5), (-4, 5), (-4, 6), (-5, 6)]),
        ],
        crs="EPSG:4326",
    )


@pytest.fixture
def points():
    return gpd.GeoDataFrame(
        {"name": ["a", "b"], "date": ["2024-01-01", "2024-02-01"]},
        geometry=[Point(-4.5, 4.5), Point(-3.5, 4.7)],
        crs="EPSG:4326",
    )


@pytest.fixture
def tiny_geotiff(tmp_path):
    path = str(tmp_path / "tiny.tif")
    data = (np.random.default_rng(0).random((3, 10, 10)) * 255).astype("uint8")
    transform = from_bounds(-5, 4, -3, 6, 10, 10)
    profile = dict(driver="GTiff", dtype="uint8", width=10, height=10, count=3,
                   crs="EPSG:4326", transform=transform)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data)
    return path


@pytest.fixture
def tiny_dem_with_nodata(tmp_path):
    """Single-band raster with a nodata corner, for cmap/transparency tests."""
    path = str(tmp_path / "dem.tif")
    data = (np.random.default_rng(2).random((1, 20, 20)) * 2000 + 100).astype("float32")
    data[0, :4, :4] = -9999
    transform = from_bounds(-5, 4, -3, 6, 20, 20)
    profile = dict(driver="GTiff", dtype="float32", width=20, height=20, count=1,
                   crs="EPSG:4326", transform=transform, nodata=-9999)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data)
    return path


def _extract_overlay_png(html):
    import base64
    import re
    from io import BytesIO
    from PIL import Image

    match = re.search(r"data:image/png;base64,([A-Za-z0-9+/=]+)", html)
    assert match, "no embedded PNG overlay found in the saved HTML"
    return Image.open(BytesIO(base64.b64decode(match.group(1)))).convert("RGBA")


def _html(wm, tmp_path, name="out.html"):
    out = tmp_path / name
    wm.save(str(out))
    return out.read_text(encoding="utf-8")


class TestWebMapInit:
    def test_default_engine_is_folium(self):
        assert WebMap().engine == "folium"

    def test_invalid_engine_raises(self):
        with pytest.raises(ValueError):
            WebMap(engine="nope")

    def test_has_map_attribute(self):
        wm = WebMap()
        assert hasattr(wm, "map")


class TestWebMapFolium:
    def test_add_layer_plain(self, polygons):
        wm = WebMap()
        wm.add_layer(polygons)
        assert wm.map is not None

    def test_add_layer_choropleth_respects_cmap(self, polygons, tmp_path):
        # Regression: cmap used to be silently ignored (hardcoded YlOrRd).
        wm_default = WebMap()
        wm_default.add_layer(polygons, column="pop", cmap="YlOrRd")
        wm_viridis = WebMap()
        wm_viridis.add_layer(polygons, column="pop", cmap="viridis")
        html_default = _html(wm_default, tmp_path, "a.html")
        html_viridis = _html(wm_viridis, tmp_path, "b.html")
        assert html_default != html_viridis

    def test_add_layer_unknown_cmap_raises(self, polygons):
        wm = WebMap()
        with pytest.raises(ValueError):
            wm.add_layer(polygons, column="pop", cmap="not-a-real-cmap")

    def test_add_geojson_from_dict(self, polygons, tmp_path):
        wm = WebMap()
        wm.add_geojson(json.loads(polygons.to_json()), name="g")
        html = _html(wm, tmp_path)
        assert "L.geoJson(" in html

    def test_add_geojson_from_gdf(self, polygons, tmp_path):
        wm = WebMap()
        wm.add_geojson(polygons, name="g")
        html = _html(wm, tmp_path)
        assert "L.geoJson(" in html

    def test_add_marker(self, tmp_path):
        wm = WebMap()
        wm.add_marker((4.5, -4.5), popup="hi")
        html = _html(wm, tmp_path)
        assert "marker" in html.lower()

    def test_add_cluster(self, points, tmp_path):
        wm = WebMap()
        wm.add_cluster(points, popup_columns=["name"])
        html = _html(wm, tmp_path)
        assert "markercluster" in html.lower()

    def test_add_heatmap_from_gdf(self, points, tmp_path):
        wm = WebMap()
        wm.add_heatmap(points)
        html = _html(wm, tmp_path)
        assert "heatlayer" in html.lower()

    def test_add_heatmap_from_raw_list(self, tmp_path):
        wm = WebMap()
        wm.add_heatmap([[4.5, -4.5, 0.5], [4.6, -4.4, 0.8]])
        html = _html(wm, tmp_path)
        assert "heatlayer" in html.lower()

    def test_add_basemap(self, tmp_path):
        wm = WebMap()
        wm.add_basemap("CartoDB positron", name="carto")
        html = _html(wm, tmp_path)
        assert "cartocdn" in html.lower()

    def test_add_xyz(self, tmp_path):
        wm = WebMap()
        wm.add_xyz("https://example.com/{z}/{x}/{y}.png", name="xyz", attr="Example")
        html = _html(wm, tmp_path)
        assert "example.com" in html

    def test_add_wms(self, tmp_path):
        wm = WebMap()
        wm.add_wms("https://example.com/wms", layers="test:layer", name="wms")
        html = _html(wm, tmp_path)
        assert "tileLayer.wms" in html
        assert "test:layer" in html

    def test_add_raster(self, tiny_geotiff, tmp_path):
        wm = WebMap()
        wm.add_raster(tiny_geotiff, name="raster")
        html = _html(wm, tmp_path)
        assert "imageoverlay" in html.lower()
        assert "base64" in html

    def test_add_cog_delegates_to_raster(self, tiny_geotiff, tmp_path):
        wm = WebMap()
        wm.add_cog(tiny_geotiff, name="cog", max_size=5)
        html = _html(wm, tmp_path)
        assert "imageoverlay" in html.lower()

    def test_add_cog_with_cmap_produces_colored_pixels(self, tiny_dem_with_nodata, tmp_path):
        wm = WebMap()
        wm.add_cog(tiny_dem_with_nodata, cmap="terrain")
        img = _extract_overlay_png(_html(wm, tmp_path))
        assert img.size == (20, 20)
        # a mid-value pixel should get a real (non-gray) terrain color
        r, g, b, a = img.getpixel((10, 10))
        assert a == 255
        assert (r, g, b) != (r, r, r)

    def test_add_cog_nodata_is_transparent(self, tiny_dem_with_nodata, tmp_path):
        wm = WebMap()
        wm.add_cog(tiny_dem_with_nodata, cmap="terrain")
        img = _extract_overlay_png(_html(wm, tmp_path))
        assert img.getpixel((0, 0))[3] == 0  # nodata corner -> fully transparent

    def test_add_raster_unknown_cmap_raises(self, tiny_dem_with_nodata):
        wm = WebMap()
        with pytest.raises(Exception):
            wm.add_raster(tiny_dem_with_nodata, cmap="not-a-real-cmap")

    def test_add_raster_vmin_vmax_override(self, tiny_dem_with_nodata, tmp_path):
        wm = WebMap()
        wm.add_raster(tiny_dem_with_nodata, cmap="viridis", vmin=0, vmax=5000)
        html = _html(wm, tmp_path)
        assert "imageoverlay" in html.lower()

    def test_add_raster_decimates_to_max_size(self, tiny_dem_with_nodata, tmp_path):
        wm = WebMap()
        wm.add_raster(tiny_dem_with_nodata, max_size=8)
        img = _extract_overlay_png(_html(wm, tmp_path))
        assert max(img.size) <= 8

    def test_add_legend_dict(self, tmp_path):
        wm = WebMap()
        wm.add_legend({"Low": "green", "High": "red"}, title="Legend")
        html = _html(wm, tmp_path)
        assert "Legend" in html
        assert "cp-legend" in html and "L.control" in html

    def test_add_colorbar(self, tmp_path):
        wm = WebMap()
        wm.add_colorbar(0, 100, cmap="YlOrRd", caption="pop")
        html = _html(wm, tmp_path)
        assert "pop" in html

    def test_add_layer_control(self, polygons, tmp_path):
        wm = WebMap()
        wm.add_layer(polygons, name="l1")
        wm.add_layer_control()
        html = _html(wm, tmp_path)
        assert "layercontrol" in html.lower() or "layers" in html.lower()

    def test_add_measure_control(self, tmp_path):
        wm = WebMap()
        wm.add_measure_control()
        html = _html(wm, tmp_path)
        assert "measure" in html.lower()

    def test_add_draw_control(self, tmp_path):
        wm = WebMap()
        wm.add_draw_control()
        html = _html(wm, tmp_path)
        assert "draw(" in html.lower()

    def test_add_fullscreen(self, tmp_path):
        wm = WebMap()
        wm.add_fullscreen()
        html = _html(wm, tmp_path)
        assert "fullscreen" in html.lower()

    def test_fit_bounds(self, polygons):
        wm = WebMap()
        wm.fit_bounds(polygons)  # should not raise

    def test_split_creates_dual_map(self, polygons, tmp_path):
        import folium.plugins as plugins
        left = polygons.iloc[[0]]
        right = polygons.iloc[[1]]
        wm = WebMap(location=(4.5, -4.2), zoom_start=8)
        wm.split(left=left, right=right, left_name="2015", right_name="2025")
        assert isinstance(wm.map, plugins.DualMap)
        html = _html(wm, tmp_path)
        assert html.count("L.geoJson(") == 2

    def test_time_slider(self, points, tmp_path):
        wm = WebMap()
        wm.time_slider(points, time_column="date")
        html = _html(wm, tmp_path)
        assert "timedimension" in html.lower()

    def test_show_returns_map(self):
        wm = WebMap()
        assert wm.show() is wm.map

    def test_repr_html(self, polygons):
        wm = WebMap()
        wm.add_layer(polygons)
        assert "<div" in wm._repr_html_()


class TestWebMapUnsupportedOnFolium:
    """Methods with no folium equivalent don't exist; nothing to test here.

    The reverse (folium-only methods rejected by other engines) is
    covered in TestWebMapEngineGuards below.
    """


class TestWebMapEngineGuards:
    def test_lonboard_rejects_marker(self):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        with pytest.raises(NotImplementedError):
            wm.add_marker((0, 0))

    def test_lonboard_rejects_split(self):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        with pytest.raises(NotImplementedError):
            wm.split(left=None, right=None)

    def test_keplergl_rejects_heatmap(self):
        pytest.importorskip("keplergl")
        wm = WebMap(engine="kepler.gl")
        with pytest.raises(NotImplementedError):
            wm.add_heatmap([[0, 0]])


class TestWebMapLonboard:
    def test_add_layer_polygons(self, polygons):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        wm.add_layer(polygons)
        assert wm.map is not None
        assert len(wm.map.layers) >= 1

    def test_add_layer_accumulates(self, polygons, points):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        wm.add_layer(polygons)
        wm.add_layer(points)
        assert len(wm.map.layers) >= 2

    def test_save_html(self, polygons, tmp_path):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        wm.add_layer(polygons)
        out = tmp_path / "lonboard.html"
        wm.save(str(out))
        assert out.exists() and out.stat().st_size > 0

    def test_starts_with_empty_layers(self):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        assert len(wm.map.layers) == 0

    def test_add_basemap_valid_style(self, polygons):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        wm.add_layer(polygons)
        wm.add_basemap("positron")
        # OpenFreeMap: no key needed (CARTO styles now need one)
        assert wm.map.basemap.style == "https://tiles.openfreemap.org/styles/positron"

    def test_add_basemap_unknown_style_raises(self):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        with pytest.raises(ValueError):
            wm.add_basemap("not-a-real-style")


class TestWebMapKeplerGl:
    def test_add_layer(self, polygons):
        pytest.importorskip("keplergl")
        wm = WebMap(engine="kepler.gl")
        wm.add_layer(polygons, name="polys")
        assert wm.map is not None

    def test_save_html(self, polygons, tmp_path):
        pytest.importorskip("keplergl")
        wm = WebMap(engine="kepler.gl")
        wm.add_layer(polygons, name="polys")
        out = tmp_path / "kepler.html"
        wm.save(str(out))
        assert out.exists() and out.stat().st_size > 0


# --------------------------------------------------------------------------- #
# New behaviour: categories, classes, auto-fit, basemaps, sizes, translation    #
# --------------------------------------------------------------------------- #

@pytest.fixture
def mixed():
    return gpd.GeoDataFrame(
        {"nom": ["A", "B", "C", "D"], "cat": ["forêt", "savane", "forêt", None],
         "val": [1.0, float("nan"), 3.0, 10.0],
         "date": __import__("pandas").to_datetime(["2024-01-01", "2024-02-01", "2024-03-01", None])},
        geometry=[Polygon([(x, 5), (x + 1, 5), (x + 1, 6), (x, 6)]) for x in (-6, -5, -4, -3)],
        crs="EPSG:4326",
    )


class TestWebMapThematic:
    def test_categorical_column_gets_colours_and_legend(self, mixed, tmp_path):
        wm = WebMap()
        wm.add_layer(mixed, column="cat", tooltip_columns=["nom", "cat"])
        html = _html(wm, tmp_path)
        assert "forêt" in html and "savane" in html and "cp-legend" in html
        assert "Pas de donnée" in html  # the missing category

    def test_scheme_classes_in_legend(self, mixed, tmp_path):
        wm = WebMap()
        wm.add_layer(mixed, column="val", scheme="equal", k=3, cmap="Blues")
        html = _html(wm, tmp_path)
        assert "cp-legend" in html and "1 – 4" in html

    def test_jenks_and_quantiles_breaks(self):
        from cartograpy.mapper._classify import class_breaks
        vals = [1, 2, 2, 3, 10, 11, 12, 30, 31, 32]
        assert class_breaks(vals, "jenks", 3) == [1.0, 3.0, 12.0, 32.0]
        q = class_breaks(vals, "quantiles", 2)
        assert q[0] == 1 and q[-1] == 32 and len(q) == 3
        assert class_breaks(vals, [5, 20]) == [1.0, 5.0, 20.0, 32.0]
        with pytest.raises(ValueError):
            class_breaks(vals, "bogus")

    def test_dates_and_nan_serialise(self, mixed, tmp_path):
        wm = WebMap()
        wm.add_layer(mixed, column="val", popup_columns=["nom", "date"])
        html = _html(wm, tmp_path)
        assert "2024-01-01" in html and "NaN" not in html

    def test_auto_fit_on_first_layer(self, polygons, tmp_path):
        wm = WebMap()
        wm.add_layer(polygons)
        assert wm._fitted
        assert "fitBounds" in _html(wm, tmp_path)

    def test_explicit_location_is_kept(self, polygons):
        wm = WebMap(location=(5, -4), zoom_start=8)
        wm.add_layer(polygons)
        assert not wm._fitted

    def test_proportional_circles(self, points, tmp_path):
        pts = points.assign(pop=[100, 400])
        wm = WebMap()
        wm.add_layer(pts, size="pop", color="#c0392b")
        html = _html(wm, tmp_path)
        assert "circlemarker" in html.lower() and "radius" in html and "<svg" in html

    def test_unknown_column_raises(self, polygons):
        with pytest.raises(ValueError):
            WebMap().add_layer(polygons, column="absent")

    def test_split_keeps_previous_layers(self, polygons, points, tmp_path):
        wm = WebMap()
        wm.add_layer(points, name="Ecoles", color="red", radius=5)
        wm.split(polygons, polygons, left_name="2015", right_name="2025", column="pop", scheme="equal", k=3)
        html = _html(wm, tmp_path)
        assert html.count("L.geoJson(") >= 4  # points and polygons on each side

    def test_simple_style_on_lines(self, tmp_path):
        from shapely.geometry import LineString
        lines = gpd.GeoDataFrame(geometry=[LineString([(-5, 5), (-4, 6)])], crs="EPSG:4326")
        wm = WebMap()
        wm.add_layer(lines, color="#ff0000", weight=4)
        assert "#ff0000" in _html(wm, tmp_path)


class TestWebMapBasemaps:
    def test_default_is_osm(self, tmp_path):
        assert "tile.openstreetmap.org" in _html(WebMap(), tmp_path)

    def test_catalogue_names(self, tmp_path):
        html = _html(WebMap(tiles="esri-imagery"), tmp_path)
        assert "World_Imagery" in html

    def test_carto_without_key_warns(self, monkeypatch):
        monkeypatch.delenv("CARTO_API_KEY", raising=False)
        with pytest.warns(UserWarning, match="clé API"):
            WebMap(tiles="carto-positron")

    def test_carto_with_key_in_url(self, tmp_path):
        html = _html(WebMap(tiles="CartoDB positron", carto_key="ABC123"), tmp_path)
        assert "key=ABC123" in html

    def test_stamen_falls_back(self, tmp_path):
        with pytest.warns(UserWarning, match="Stadia"):
            wm = WebMap(tiles="Stamen Terrain")
        assert "opentopomap" in _html(wm, tmp_path)

    def test_basemaps_table(self):
        t = WebMap.basemaps()
        assert {"osm", "esri-imagery"} <= set(t["name"])


class TestWebMapRasterAndControls:
    def test_raster_is_reprojected_to_web_mercator(self, tmp_path):
        # 20 x 20 degrees near the equator -> taller than wide once in Web Mercator at 40-60 N
        path = str(tmp_path / "north.tif")
        data = np.ones((1, 20, 20), dtype="float32")
        with rasterio.open(path, "w", driver="GTiff", dtype="float32", width=20, height=20, count=1,
                           crs="EPSG:4326", transform=from_bounds(0, 40, 20, 60, 20, 20)) as dst:
            dst.write(data)
        wm = WebMap()
        wm.add_raster(path, cmap="viridis")
        img = _extract_overlay_png(_html(wm, tmp_path))
        assert img.size[1] > img.size[0]

    def test_categorical_raster_colormap_and_legend(self, tmp_path):
        path = str(tmp_path / "lc.tif")
        data = np.array([[[10, 10], [20, 30]]], dtype="uint8")
        with rasterio.open(path, "w", driver="GTiff", dtype="uint8", width=2, height=2, count=1,
                           crs="EPSG:4326", transform=from_bounds(-5, 5, -4, 6, 2, 2)) as dst:
            dst.write(data)
        wm = WebMap()
        wm.add_raster(path, colormap={10: "#006400", 20: "#ffbb22", 30: "#0064c8"},
                      legend={"Forêt": "#006400", "Arbustes": "#ffbb22", "Eau": "#0064c8"})
        html = _html(wm, tmp_path)
        img = _extract_overlay_png(html)
        assert (0, 100, 0, 255) in set(img.getdata())
        assert "Arbustes" in html

    def test_controls(self, tmp_path):
        wm = WebMap()
        wm.add_controls()
        html = _html(wm, tmp_path).lower()
        for token in ("minimap", "mouseposition", "geocoder", "locate", "fullscreen", "measure"):
            assert token in html, token

    def test_unknown_control(self):
        with pytest.raises(ValueError):
            WebMap().add_controls("radar")


class TestWebMapTranslate:
    def test_legend_and_names_translated(self, mixed, tmp_path):
        wm = WebMap()
        wm.add_layer(mixed, column="val", scheme="equal", k=2, name="Densité de population",
                     legend_title="Densité de population")
        wm.translate("en")
        html = _html(wm, tmp_path)
        assert "Population density" in html and "Densité de population" not in html

    def test_extra_overrides(self, mixed, tmp_path):
        wm = WebMap(lang="es")
        wm.add_layer(mixed, column="cat", legend_title="Occupation", name="Occupation")
        wm.translate("es", extra={"Occupation": "Cobertura"})
        assert "Cobertura" in _html(wm, tmp_path)

    def test_invalid_lang(self):
        with pytest.raises(ValueError):
            WebMap().translate("xx")


class TestWebMapLonboardColours:
    def test_column_colours_polygons(self, polygons):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        wm.add_layer(polygons, column="pop", scheme="quantiles", k=3)
        assert len(wm.map.layers) == 1

    def test_default_basemap_has_no_carto(self):
        pytest.importorskip("lonboard")
        wm = WebMap(engine="lonboard")
        assert "cartocdn" not in str(wm.map.basemap.style)
