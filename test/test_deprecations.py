"""Matplotlib argument names (facecolor/edgecolor/linewidth) and their deprecated aliases."""

import warnings

import geopandas as gpd
import matplotlib
import matplotlib.colors as mcolors
import pytest
from shapely.geometry import Point, box

from cartograpy._deprecation import renamed_kwargs
from cartograpy.mapper import Map

matplotlib.use("Agg")

POLYS = gpd.GeoDataFrame({"v": [1, 2], "name": ["a", "b"]},
                         geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1)], crs="EPSG:4326")
POINTS = gpd.GeoDataFrame({"v": [1, 2]}, geometry=[Point(0, 0), Point(1, 1)], crs="EPSG:4326")
RED = mcolors.to_rgb("red")

# (method, positional args, extra kwargs)
EDGE_METHODS = [
    ("add_polygons", (POLYS,), {}),
    ("add_points", (POINTS,), {}),
    ("add_point", ([(0, 0), (1, 1)],), {}),
    ("add_polygon", ([(0, 0), (1, 0), (1, 1)],), {}),
    ("add_polygons_choropleth", (POLYS, "v"), {"show_labels": False, "show_colorbar": False}),
    ("add_points_choropleth", (POINTS, "v"), {"show_labels": False, "show_colorbar": False}),
]


def _last_color(m, key="edgecolor"):
    """RGB of the last layer: raw layers (add_point/add_polygon) are drawn at render time."""
    style = m.layers[-1].get("style", {}) if m.layers else {}
    if m.layers and m.layers[-1]["type"] in ("point", "polygon") and m.layers[-1]["src"] is None and key in style:
        return mcolors.to_rgb(style[key])
    getter = m.ax.collections[-1].get_edgecolor if key == "edgecolor" else m.ax.collections[-1].get_facecolor
    return tuple(getter()[0][:3])


def _cartograpy_deprecations(record):
    return [w for w in record if issubclass(w.category, DeprecationWarning) and "déprécié" in str(w.message)]


@pytest.mark.parametrize("method, args, extra", EDGE_METHODS)
def test_edgecolor_new_name_no_warning(method, args, extra):
    m = Map(verbose=False)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        getattr(m, method)(*args, edgecolor="red", **extra)
    assert not _cartograpy_deprecations(record)
    assert _last_color(m) == pytest.approx(RED)


@pytest.mark.parametrize("method, args, extra", EDGE_METHODS)
def test_edge_color_old_name_still_works(method, args, extra):
    m = Map(verbose=False)
    with pytest.warns(DeprecationWarning, match="'edge_color' est déprécié, utiliser 'edgecolor'"):
        getattr(m, method)(*args, edge_color="red", **extra)
    assert _last_color(m) == pytest.approx(RED)


def test_add_polygon_color_alias_for_facecolor():
    m = Map(verbose=False)
    with pytest.warns(DeprecationWarning, match="'color' est déprécié, utiliser 'facecolor'"):
        m.add_polygon([(0, 0), (1, 0), (1, 1)], color="red", alpha=1)
    assert _last_color(m, "color") == pytest.approx(RED)


def test_add_polygon_positional_facecolor_unchanged():
    m = Map(verbose=False)
    m.add_polygon([(0, 0), (1, 0), (1, 1)], None, "red", 1)  # coordinates, label, facecolor, alpha
    assert _last_color(m, "color") == pytest.approx(RED)


def test_swatch_legend_edge_color_alias():
    m = Map(verbose=False)
    with pytest.warns(DeprecationWarning, match="edge_color"):
        m.add_swatch_legend([("A", "blue")], xy=(0, 0), edge_color="red")


def test_both_names_is_an_error():
    m = Map(verbose=False)
    with pytest.raises(TypeError, match="à la fois 'edge_color'"):
        m.add_polygons(POLYS, edge_color="red", edgecolor="blue")


def test_renamed_kwargs_helper():
    @renamed_kwargs(old="new")
    def f(new=0):
        return new

    assert f(new=1) == 1
    with pytest.warns(DeprecationWarning):
        assert f(old=2) == 2


@pytest.mark.parametrize("alias, target", [
    ("add_polygons_cloropleth", "add_polygons_choropleth"),
    ("add_points_cloropleth", "add_points_choropleth"),
])
def test_cloropleth_aliases_warn(alias, target):
    m = Map(verbose=False)
    gdf = POLYS if "polygons" in alias else POINTS
    with pytest.warns(DeprecationWarning, match=target):
        getattr(m, alias)(gdf, "v", show_labels=False, show_colorbar=False)
