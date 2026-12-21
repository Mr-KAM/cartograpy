"""The core package must work without the optional extras (styling, export, hexgrid)."""

import sys

import pytest

# Top-level modules shipped by the 'styling', 'export' and 'hexgrid' extras.
EXTRA_MODULES = [
    "seaborn", "pypalettes", "pyfonts", "mplcyberpunk", "scienceplots",
    "highlight_text", "drawarrow",
    "reportlab", "svglib", "rlPyCairo",
    "geohexgrid", "plutovizu", "sklearn", "ipyleaflet", "ipywidgets", "tkinter",
]


@pytest.fixture
def no_extras(monkeypatch):
    """Simulates an environment where the extras are not installed.

    ``sys.modules[name] = None`` makes ``import name`` (and its submodules)
    raise ImportError; cartograpy is re-imported from scratch. monkeypatch
    restores the original modules afterwards.
    """
    for name in list(sys.modules):
        if name.split(".")[0] in EXTRA_MODULES or name.split(".")[0] == "cartograpy":
            monkeypatch.delitem(sys.modules, name)
    for name in EXTRA_MODULES:
        monkeypatch.setitem(sys.modules, name, None)
    yield


def test_core_imports_without_extras(no_extras):
    import cartograpy  # noqa: F401
    from cartograpy.data import Bound  # noqa: F401
    from cartograpy.mapper import Map  # noqa: F401


def test_basic_map_without_extras(no_extras, tmp_path):
    import geopandas as gpd
    from shapely.geometry import box
    from cartograpy.mapper import Map

    gdf = gpd.GeoDataFrame({"v": [1, 2]}, geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1)], crs="EPSG:4326")
    m = Map(title="core only")
    m.add_polygons_choropleth(gdf, "v", cmap="viridis", show_labels=False)
    m.add_north_arrow()  # matplotlib-map-utils is a core dependency
    out = tmp_path / "map.png"
    m.save(str(out))
    assert out.exists()


def test_matplotlib_colormap_fallback(no_extras):
    from cartograpy.styling import load_cmap, to_cmap

    assert load_cmap("viridis").name == "viridis"
    assert to_cmap(["#000000", "#ffffff"]).N > 2


@pytest.mark.parametrize("call", [
    lambda c: c.styling.google_font("Roboto"),
    lambda c: c.styling.set_style("whitegrid", source="seaborn"),
    lambda c: c.styling.load_cmap("Alacena"),  # pypalettes-only name
])
def test_styling_functions_explain_missing_extra(no_extras, call):
    import cartograpy

    with pytest.raises(ImportError, match=r"l'extra 'styling' : pip install 'cartograpy\[styling\]'"):
        call(cartograpy)


def test_svg_north_arrow_needs_export(no_extras):
    from cartograpy.mapper import Map

    with pytest.raises(ImportError, match=r"cartograpy\[export\]"):
        Map().add_north_arrow(style="svg")


def test_hexgrid_needs_hexgrid_extra(no_extras):
    from cartograpy.mapper import make_hex_grid

    with pytest.raises(ImportError, match=r"cartograpy\[hexgrid\]"):
        make_hex_grid((0, 0, 1, 1), hex_size=0.1, crs="EPSG:4326")


def test_doctor_lists_extras():
    from click.testing import CliRunner
    from cartograpy.cli import cli

    out = CliRunner().invoke(cli, ["doctor"]).output
    for extra in ("styling", "export", "hexgrid", "webmap"):
        assert f"[{extra}]" in out
