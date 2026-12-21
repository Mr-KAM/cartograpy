"""LandCover and LandCoverChange, offline: the products are replaced by small local files."""

import importlib.util

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
import rasterio
from matplotlib.colors import is_color_like
from rasterio.transform import from_origin
from shapely.geometry import box

import cartograpy as cp
from cartograpy.data import _landcover_read as read
from cartograpy.data import _landcover_sources as sources
from cartograpy.data._http import ServiceError
from cartograpy.data._landcover_sources import SOURCES, Tile
from cartograpy.processing.raster import geodesic_row_areas

# not importorskip: importing plutovizu here would apply its theme to every following test
needs_plutovizu = pytest.mark.skipif(importlib.util.find_spec("plutovizu") is None, reason="plutovizu not installed")

RES = 0.00025
WEST, NORTH = -5.0, 7.0
SIZE = 80
ZONE = [WEST, NORTH - SIZE * RES, WEST + SIZE * RES, NORTH]
# raw 30 m GHLC values
BUILT, COCOA, FOREST, SHRUB, NODATA = 1, 7, 15, 26, 255


def _write(path, data, transform=None, crs="EPSG:4326", nodata=NODATA):
    transform = transform or from_origin(WEST, NORTH, RES, RES)
    with rasterio.open(path, "w", driver="GTiff", dtype="uint8", count=1, height=data.shape[0],
                       width=data.shape[1], crs=crs, transform=transform, nodata=nodata) as dst:
        dst.write(data, 1)
    return str(path)


@pytest.fixture
def ghlc(tmp_path, monkeypatch):
    """Three dates: 20 rows of forest become cocoa, then 10 rows of cocoa become built-up."""
    first = np.full((SIZE, SIZE), FOREST, dtype="uint8")
    first[:20] = COCOA
    first[70:] = SHRUB
    second = first.copy()
    second[20:40] = COCOA
    third = second.copy()
    third[:10] = BUILT
    third[79] = NODATA
    files = {year: _write(tmp_path / f"{year}.tif", data)
             for year, data in {2020: first, 2022: second, 2024: third}.items()}
    monkeypatch.setitem(sources._TILES, "ghlc", lambda bounds, year, res: [Tile(files[year], box(-180, -90, 180, 90))])
    return cp.LandCover("ghlc", level=2)


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _km2(rows):
    """Area of some full rows of the test raster."""
    areas = geodesic_row_areas(from_origin(WEST, NORTH, RES, RES), SIZE) * SIZE / 1e6
    return areas[rows].sum()


# ── Legends ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("key", list(SOURCES))
@pytest.mark.parametrize("level", [1, 2])
@pytest.mark.parametrize("lang", ["en", "fr"])
def test_official_legends_are_complete(key, level, lang):
    source = SOURCES[key]
    legend = cp.LandCover(key, level=level, lang=lang).legend()
    assert legend["name"].is_unique and legend["name"].str.len().min() > 0
    assert legend["value"].is_unique and legend["value"].between(1, 255).all()
    assert all(is_color_like(c) for c in legend["color"])
    codes = [c for group in legend["codes"] for c in group]
    assert sorted(codes) == sorted(row[0] for row in source.rows)  # every class of the product, once


def test_official_colors():
    esri = cp.LandCover("esri").legend().set_index("value")["color"]
    assert esri[2] == "#397d49" and esri[7] == "#c4281b"  # color table of the published GeoTIFFs
    worldcover = cp.LandCover("worldcover").legend().set_index("value")["color"]
    assert worldcover[10] == "#006400" and worldcover[95] == "#00cf75"
    cocoa = cp.LandCover("ghlc", level=2).legend().set_index("name").loc["Cocoa"]
    assert cocoa["color"] == "#6e4b3a" and cocoa["value"] == 7


def test_ghlc_30m_values_are_translated_to_10m_codes():
    lut = SOURCES["ghlc"].lut(30)
    assert lut[26] == 27 and lut[15] == 16 and lut[40] == 44 and lut[255] == 0
    assert SOURCES["ghlc"].lut(10)[26] == 26


def test_sources_table():
    table = cp.LandCover.sources().set_index("source")
    assert set(table.index) == {"ghlc", "esri", "worldcover", "esa_cci"}
    assert table.loc["esri", "last_year"] == 2025 and table.loc["esa_cci", "first_year"] == 1992


# ── Grouping, renaming ──────────────────────────────────────────────────────────────

def test_group_merges_and_keeps_the_original():
    lc = cp.LandCover("ghlc", level=2)
    new = lc.group({"Tree crops": ["Cocoa", "Hévéa", 9]}, colors={"Tree crops": "brown"})  # name, French name, code
    row = new.legend().set_index("name").loc["Tree crops"]
    assert row["codes"] == [7, 8, 9] and row["value"] == 7 and row["color"] == "#a52a2a"
    assert len(new.legend()) == len(lc.legend()) - 2
    assert "Cocoa" in set(lc.legend()["name"])


def test_group_others():
    lc = cp.LandCover("ghlc", level=2)
    assert len(lc.group({"Cocoa": ["Cocoa"]}, others="drop").legend()) == 1
    rest = lc.group({"Cocoa": "Cocoa"}, others="Other land").legend()
    assert list(rest["name"]) == ["Cocoa", "Other land"] and len(rest["codes"][1]) == 43


def test_groups_can_be_grouped_again():
    lc = cp.LandCover("ghlc", level=2).group({"Tree crops": ["Cocoa", "Rubber"]})
    again = lc.group({"Trees": ["Tree crops", "Other tree cover"]}).legend().set_index("name")
    assert again.loc["Trees", "codes"] == [7, 8, 26]


def test_group_errors():
    lc = cp.LandCover("ghlc", level=2)
    with pytest.raises(ValueError, match="Proches : Cocoa"):
        lc.group({"X": ["Coco"]})
    with pytest.raises(ValueError, match="à la fois"):
        lc.group({"A": ["Cocoa"], "B": ["Cocoa", "Rubber"]})
    with pytest.raises(ValueError, match="en double"):
        lc.group({"Mangrove": ["Cocoa"]})
    with pytest.raises(ValueError, match="aucune classe"):
        lc.group({"Empty": []})


def test_rename_and_colors():
    lc = cp.LandCover("esri", lang="fr").rename({"Cultures": "Champs", 7: "Ville"}).set_colors({"Ville": "black"})
    legend = lc.legend().set_index("value")
    assert legend.loc[5, "name"] == "Champs" and legend.loc[7, "color"] == "#000000"
    built = cp.LandCover("esri", classes={"Vegetation": ["Trees", "Rangeland"]}, colors={"Vegetation": "green"})
    assert built.legend().set_index("name").loc["Vegetation", "codes"] == [2, 11]


# ── Statistics ──────────────────────────────────────────────────────────────────────

def test_statistics(ghlc):
    table = ghlc.statistics(ZONE, 2020)
    area = table.set_index("class")["area"]
    assert area["Cocoa"] == pytest.approx(_km2(slice(0, 20)), rel=1e-9)
    assert area["Shrubland and heathland"] == pytest.approx(_km2(slice(70, 80)), rel=1e-9)
    assert table["percent"].sum() == pytest.approx(100)
    assert table["area"].is_monotonic_decreasing
    assert table.attrs["unit"] == "km2" and table.attrs["provenance"]["license"] == "CC BY 4.0"
    assert ghlc.statistics(ZONE, 2020, unit="ha")["area"].sum() == pytest.approx(100 * area.sum())


def test_statistics_do_not_depend_on_the_blocks(ghlc, monkeypatch):
    whole = ghlc.statistics(ZONE, 2024)
    monkeypatch.setattr(read, "WINDOW", 16)
    pd.testing.assert_frame_equal(whole, ghlc.statistics(ZONE, 2024))


def test_statistics_follow_the_outline_and_the_groups(ghlc):
    half = box(ZONE[0], ZONE[1], (ZONE[0] + ZONE[2]) / 2, ZONE[3])
    assert ghlc.statistics(half, 2020)["area"].sum() == pytest.approx(_km2(slice(None)) / 2, rel=1e-6)
    grouped = ghlc.group({"Vegetation": ["Cocoa", 16]}, others="drop").statistics(ZONE, 2020)
    assert list(grouped["class"]) == ["Vegetation"]
    assert grouped["area"][0] == pytest.approx(_km2(slice(0, 70)))


def test_nodata_is_excluded(ghlc):
    table = ghlc.statistics(ZONE, 2024)
    assert table["area"].sum() == pytest.approx(_km2(slice(0, 79)))
    assert table.attrs["excluded"] == pytest.approx(_km2(slice(79, 80)))


def test_projected_tiles_give_true_areas_and_do_not_overlap(tmp_path, monkeypatch):
    """Esri files are in UTM and overlap at zone limits: each one counts inside its own zone only."""
    files = {}
    for zone, x in ((29, 829000), (30, 166000)):
        data = np.full((400, 500), 2, dtype="uint8")
        files[zone] = _write(tmp_path / f"{zone}.tif", data, from_origin(x, 732000, 10, 10), f"EPSG:326{zone}", 0)
    monkeypatch.setitem(sources._TILES, "esri", lambda bounds, year, res: [
        Tile(files[29], box(-12, 0, -6, 8)), Tile(files[30], box(-6, 0, 0, 8))])
    zone = [-6.01, 6.59, -5.99, 6.61]
    table = cp.LandCover("esri").statistics(zone, 2024, unit="m2")
    expected = geodesic_row_areas(from_origin(zone[0], zone[3], 0.02, 0.02), 1)[0]
    assert table["area"].sum() == pytest.approx(expected, rel=2e-3)
    raster = cp.LandCover("esri").download(zone, 2024)
    assert raster.profile["crs"].to_epsg() == 4326
    assert (raster.data[0, 1:-1, 1:-1] == 2).all()  # no gap at the limit of the zones


def test_tile_names():
    esri = sources._esri_tiles((-6.2, 7.9, -5.8, 8.1), 2025, 10)
    assert sorted(t.href[-12:] for t in esri) == ["29N_2025.tif", "29P_2025.tif", "30N_2025.tif", "30P_2025.tif"]
    assert sum(a.cell.intersection(b.cell).area for a in esri for b in esri if a is not b) == 0
    world = sources._worldcover_tiles((-6.5, -0.5, -5.5, 0.5), 2020, 10)
    assert {t.href.split("_")[-2] for t in world} == {"N00W009", "N00W006", "S03W009", "S03W006"}
    assert all("/v100/2020/" in t.href for t in world)


def test_missing_tiles_and_outages(monkeypatch):
    monkeypatch.setitem(sources._TILES, "esri", lambda *a: [Tile("https://example.invalid/sea.tif", box(*ZONE))])
    answer = {"error": "HTTP response code: 404"}

    def fail(*args, **kwargs):
        raise rasterio.errors.RasterioIOError(answer["error"])

    monkeypatch.setattr(read.rasterio, "open", fail)
    with pytest.raises(ValueError, match="aucun fichier"):
        cp.LandCover("esri").statistics(ZONE, 2024)
    answer["error"] = "CURL error: Could not resolve host"
    with pytest.raises(ServiceError, match="connexion internet"):
        cp.LandCover("esri").statistics(ZONE, 2024)


# ── Arguments ───────────────────────────────────────────────────────────────────────

def test_argument_errors(ghlc):
    with pytest.raises(ValueError, match="source inconnue"):
        cp.LandCover("corine")
    with pytest.raises(ValueError, match="2020-2024"):
        ghlc.statistics(ZONE, 2010)
    with pytest.raises(ValueError, match="30 m"):
        ghlc.statistics(ZONE, 2024, resolution=10)  # the 10 m map only exists for 2020
    with pytest.raises(ValueError, match="output"):
        ghlc.statistics(ZONE, 2020, output="table")
    with pytest.raises(ValueError, match="unit"):
        ghlc.statistics(ZONE, 2020, unit="acre")
    with pytest.raises(ValueError, match="Emprise invalide"):
        ghlc.statistics([5, 7, -5, 8], 2020)
    with pytest.raises(TypeError):
        ghlc.statistics(12, 2020)


# ── Download ────────────────────────────────────────────────────────────────────────

def test_download_writes_names_and_colors(ghlc, tmp_path):
    path = tmp_path / "out" / "map.tif"
    raster = ghlc.group({"Tree crops": ["Cocoa", "Rubber"]}).download(ZONE, 2020, path=path)
    assert raster.data.shape == (1, SIZE, SIZE)
    assert set(np.unique(raster.data)) == {7, 16, 27}
    assert "Tree crops" in set(raster.legend["name"])
    with rasterio.open(path) as src:
        assert src.nodata == 0 and src.tags(1)["CLASS_7"] == "Tree crops"
        assert src.colormap(1)[7][:3] == (0x6E, 0x4B, 0x3A)
        np.testing.assert_array_equal(src.read(), raster.data)
    assert (tmp_path / "out" / "map.tif.provenance.json").exists()


def test_download_coarse_takes_the_majority(tmp_path, monkeypatch):
    data = np.full((40, 40), FOREST, dtype="uint8")
    data[::4, ::4] = BUILT  # 1 pixel out of 16
    href = _write(tmp_path / "m.tif", data)
    monkeypatch.setitem(sources._TILES, "ghlc", lambda *a: [Tile(href, box(-180, -90, 180, 90))])
    zone = [WEST, NORTH - 40 * RES, WEST + 40 * RES, NORTH]
    coarse = cp.LandCover("ghlc", level=2).download(zone, 2020, resolution=120)
    assert coarse.data.shape == (1, 10, 10) and set(np.unique(coarse.data)) == {16}


def test_download_too_large(ghlc, monkeypatch):
    monkeypatch.setattr(read, "MAX_PIXELS", 1000)
    with pytest.raises(ValueError, match="resolution="):
        ghlc.download(ZONE, 2020)


# ── Change ──────────────────────────────────────────────────────────────────────────

def test_change_indicators(ghlc):
    evo = ghlc.multitemporal(ZONE, [2024, 2020, 2022])
    assert evo.years == [2020, 2022, 2024]
    assert evo.periods() == [(2020, 2022), (2022, 2024), (2020, 2024)]
    table = evo.statistics().set_index(["class", "start", "end"])
    cocoa = table.loc[("Cocoa", 2020, 2022)]
    s1, s2 = _km2(slice(0, 20)), _km2(slice(0, 40))
    assert cocoa["net_change"] == pytest.approx(s2 - s1)
    assert cocoa["speed"] == pytest.approx((s2 - s1) / 2)
    assert cocoa["change_rate"] == pytest.approx(100 * (s2 - s1) / s1)
    assert cocoa["annual_rate"] == pytest.approx(100 * np.log(s2 / s1) / 2)
    assert cocoa["loss"] == pytest.approx(0) and cocoa["stable"] == pytest.approx(s1)
    built = table.loc[("Built-up", 2022, 2024)]
    assert np.isnan(built["change_rate"]) and np.isnan(built["annual_rate"])  # starts from zero
    np.testing.assert_allclose(table["net_change"], table["gain"] - table["loss"], atol=1e-12)


def test_change_ignores_pixels_missing_at_one_date(ghlc):
    evo = ghlc.multitemporal(ZONE, [2020, 2024])
    np.testing.assert_allclose(evo.areas().sum(), _km2(slice(0, 79)))  # row 79 has no data in 2024


def test_transitions_and_summary(ghlc):
    evo = ghlc.multitemporal(ZONE, [2020, 2022, 2024])
    m = evo.transitions(2020, 2024)
    forest = "Broadleaved deciduous forest, closed"
    assert m.loc[forest, "Cocoa"] == pytest.approx(_km2(slice(20, 40)))
    assert m.loc["Cocoa", "Built-up"] == pytest.approx(_km2(slice(0, 10)))
    np.testing.assert_allclose(evo.transitions(percent=True).sum(axis=1).loc[[forest, "Cocoa"]], 100)
    changed = evo.summary().set_index(["start", "end"]).loc[(2020, 2024)]
    assert changed["changed"] == pytest.approx(_km2(slice(0, 10)) + _km2(slice(20, 40)))
    assert changed["percent_per_year"] == pytest.approx(changed["changed_percent"] / 4)
    with pytest.raises(ValueError, match="2020-2022"):
        evo.transitions(2020, 2021)


def test_change_grouping_reads_nothing(ghlc, monkeypatch):
    evo = ghlc.multitemporal(ZONE, [2020, 2024])
    monkeypatch.setattr(read, "tabulate", None)
    merged = evo.group({"Green": ["Cocoa", 16]})
    assert merged.transitions().loc["Green", "Green"] == pytest.approx(_km2(slice(10, 70)))
    assert "Cocoa" in evo.areas().index


def test_change_arguments(ghlc):
    with pytest.raises(ValueError, match="2 ou 3"):
        ghlc.multitemporal(ZONE, [2020])
    with pytest.raises(ValueError, match="différentes"):
        ghlc.multitemporal(ZONE, [2020, 2020])
    with pytest.raises(ValueError, match="kind inconnu"):
        ghlc.multitemporal(ZONE, [2020, 2024]).chart("radar")


def test_clouds_are_not_a_change(tmp_path, monkeypatch):
    first = np.full((10, 10), 2, dtype="uint8")
    second = first.copy()
    second[:5] = 10  # clouds
    files = {2023: first, 2024: second}
    files = {y: _write(tmp_path / f"{y}.tif", d, nodata=0) for y, d in files.items()}
    monkeypatch.setitem(sources._TILES, "esri", lambda b, year, r: [Tile(files[year], box(-180, -90, 180, 90))])
    zone = [WEST, NORTH - 10 * RES, WEST + 10 * RES, NORTH]
    evo = cp.LandCover("esri").multitemporal(zone, [2023, 2024])
    assert evo.summary()["changed"][0] == 0
    assert evo.areas().attrs["excluded"] == pytest.approx(evo.areas()[2023].sum(), rel=1e-3)


def test_worldcover_change_warns(ghlc, tmp_path, monkeypatch):
    href = _write(tmp_path / "w.tif", np.full((10, 10), 10, dtype="uint8"), nodata=0)
    monkeypatch.setitem(sources._TILES, "worldcover", lambda *a: [Tile(href, box(-180, -90, 180, 90))])
    with pytest.warns(UserWarning, match="algorithmes différents"):
        cp.LandCover("worldcover").multitemporal([WEST, NORTH - 10 * RES, WEST + 10 * RES, NORTH], [2020, 2021])


# ── Filters against false changes ───────────────────────────────────────────────────

def _dates(tmp_path, monkeypatch, *grids):
    files = {y: _write(tmp_path / f"f{y}.tif", g.astype("uint8")) for y, g in zip((2020, 2022, 2024), grids)}
    monkeypatch.setitem(sources._TILES, "ghlc", lambda b, year, r: [Tile(files[year], box(-180, -90, 180, 90))])
    return cp.LandCover("ghlc", level=2)


def test_min_patch_ignores_small_patches(tmp_path, monkeypatch):
    first = np.full((SIZE, SIZE), FOREST)
    second = first.copy()
    second[10:20, 10:20] = COCOA  # 100 pixels, about 7.6 ha
    second[40, 40:43] = COCOA  # 3 pixels
    second[60, 60] = second[61, 61] = COCOA  # 2 pixels touching by a corner
    lc = _dates(tmp_path, monkeypatch, first, second)
    raw = lc.multitemporal(ZONE, [2020, 2022])
    clean = lc.multitemporal(ZONE, [2020, 2022], min_patch=0.5)  # 7 pixels
    pixel = _km2(slice(0, 1)) / SIZE
    assert raw.summary()["changed"][0] == pytest.approx(105 * pixel, rel=1e-4)
    assert clean.summary()["changed"][0] == pytest.approx(100 * pixel, rel=1e-4)
    assert clean.areas().attrs["filtered"] == pytest.approx(5 * pixel, rel=1e-4)
    assert clean.areas()[2022].sum() == pytest.approx(raw.areas()[2022].sum())
    assert raw.areas().attrs["filtered"] == 0


def test_temporal_filter_drops_returns(tmp_path, monkeypatch):
    first = np.full((SIZE, SIZE), FOREST)
    second, third = first.copy(), first.copy()
    second[:10] = COCOA  # comes back in 2024: classification error
    second[10:20] = third[10:20] = COCOA  # confirmed
    lc = _dates(tmp_path, monkeypatch, first, second, third)
    evo = lc.multitemporal(ZONE, [2020, 2022, 2024], temporal_filter=True)
    changed = evo.summary().set_index(["start", "end"])["changed"]
    assert changed[(2020, 2022)] == pytest.approx(_km2(slice(10, 20)))
    assert changed[(2022, 2024)] == pytest.approx(0)
    shown = evo.plot(dpi=40).axes[1].images[0].get_array()
    assert (shown[~np.isnan(shown)] == lc._positions()[7]).mean() == pytest.approx(10 / SIZE, abs=0.02)


@pytest.mark.parametrize("window", [16, 33])
def test_filters_do_not_depend_on_the_blocks(tmp_path, monkeypatch, window):
    rng = np.random.default_rng(0)
    grids = [rng.choice([FOREST, COCOA, BUILT, NODATA], (SIZE, SIZE), p=[0.7, 0.2, 0.09, 0.01]) for _ in range(3)]
    lc = _dates(tmp_path, monkeypatch, *grids)
    options = {"min_patch": 0.7, "temporal_filter": True}
    whole = lc.multitemporal(ZONE, [2020, 2022, 2024], **options)
    monkeypatch.setattr(read, "WINDOW", window)
    blocks = lc.multitemporal(ZONE, [2020, 2022, 2024], **options)
    pd.testing.assert_frame_equal(whole.statistics(), blocks.statistics())
    assert whole.areas().attrs["filtered"] == pytest.approx(blocks.areas().attrs["filtered"]) and \
        whole.areas().attrs["filtered"] > 0


def test_filter_arguments(ghlc):
    with pytest.raises(ValueError, match="3 dates"):
        ghlc.multitemporal(ZONE, [2020, 2024], temporal_filter=True)
    with pytest.raises(ValueError, match="positif"):
        ghlc.multitemporal(ZONE, [2020, 2024], min_patch=0)
    with pytest.raises(ValueError, match="trop grand"):
        ghlc.multitemporal(ZONE, [2020, 2024], min_patch=1000)


def test_esa_cci_needs_no_extra(monkeypatch):
    """Catalog answers include the previous year; files get the public read token."""
    import sys

    monkeypatch.setitem(sys.modules, "pystac_client", None)

    def item(year, west):
        return {"bbox": [west, 0, west + 45, 45], "properties": {"start_datetime": f"{year}-01-01T00:00:00Z"},
                "assets": {"lccs_class": {"href": f"https://x/{year}_{west}.tif"}}}

    class Answer:
        status_code = 200

        def __init__(self, content):
            self.json = lambda: content

    monkeypatch.setattr(sources, "get", lambda session, url, service, **k: Answer(
        {"token": "abc"} if "token" in url else {"features": [item(2009, -45), item(2010, -45), item(2010, 0)]}))
    tiles = sources._cci_tiles((-6, 5, -4, 7), 2010, 300)
    assert [t.href for t in tiles] == ["https://x/2010_-45.tif?abc"]


# ── Maps ────────────────────────────────────────────────────────────────────────────

def test_plot_returns_an_editable_map(ghlc, tmp_path):
    m = ghlc.plot(ZONE, 2020, title="Test", percent=True, dpi=60)
    assert isinstance(m, cp.Map)
    m.add_text("here", (WEST + 0.005, NORTH - 0.005))
    before = m.ax.get_position().bounds
    m.save(str(tmp_path / "map.png"), dpi=60)
    assert m.ax.get_position().bounds == before and m.ax.get_title(loc="left") == "Test"
    labels = [t.get_text() for t in m.ax.get_legend().get_texts()]
    assert len(labels) == 3 and labels[0].startswith("Cocoa") and labels[0].endswith("%")


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_multidate_maps(ghlc, tmp_path, orientation):
    evo = ghlc.multitemporal(ZONE, [2020, 2022, 2024])
    fig = evo.plot(orientation, title="Three dates", path=tmp_path / "m.png", dpi=50)
    assert (tmp_path / "m.png").exists()
    boxes = [ax.get_position() for ax in fig.axes]
    assert [ax.get_title(loc="left") for ax in fig.axes] == ["2020", "2022", "2024"]
    if orientation == "horizontal":
        assert boxes[0].x1 < boxes[1].x0 and boxes[1].x1 < boxes[2].x0
    else:
        assert boxes[0].y0 > boxes[1].y1 and boxes[1].y0 > boxes[2].y1
    assert len(fig.legends) == 1  # shared legend


def test_change_maps(ghlc, tmp_path):
    evo = ghlc.multitemporal(ZONE, [2020, 2022, 2024])
    assert len(evo.plot_changes(dpi=50).axes) == 2
    assert len(evo.plot_changes(pairs="all", dpi=50).axes) == 3
    fig = evo.plot_changes(focus="Cocoa", pairs="overall", dpi=50, path=tmp_path / "c.png")
    assert [t.get_text() for t in fig.legends[0].get_texts()] == ["Loss", "Gain", "Stable", "Other"]
    shown = fig.axes[0].images[0].get_array()
    values, counts = np.unique(shown[~np.isnan(shown)], return_counts=True)
    share = dict(zip(values, counts / counts.sum()))
    assert share[1] / share[0] == pytest.approx(2, rel=0.1)  # 20 rows gained, 10 lost
    with pytest.raises(ValueError, match="orientation"):
        evo.plot("diagonal")


# ── Charts ──────────────────────────────────────────────────────────────────────────

@needs_plutovizu
def test_charts(ghlc, tmp_path):
    before = dict(mpl.rcParams)
    evo = ghlc.multitemporal(ZONE, [2020, 2022, 2024])
    charts = [evo.chart(k) for k in ("sankey", "bar", "line", "gain_loss", "rate")]
    charts += [evo.transitions(output="heatmap"), ghlc.statistics(ZONE, 2020, output="pie"),
               ghlc.statistics(ZONE, 2020, output="bar")]
    for i, chart in enumerate(charts):
        chart.save(str(tmp_path / f"{i}.png"), dpi=40)
        assert (tmp_path / f"{i}.png").stat().st_size > 1000
    assert charts[-1].data["area"].sum() == pytest.approx(_km2(slice(None)))
    changed = {k for k in before if before[k] != mpl.rcParams[k]}
    assert not changed  # maps drawn afterwards keep the style of the user


@needs_plutovizu
def test_sankey_without_change(ghlc):
    evo = ghlc.group({"Land": ["Cocoa", 16, 27, 1]}).multitemporal(ZONE, [2020, 2024])
    with pytest.raises(ValueError, match="Aucun changement"):
        evo.chart("sankey")


def test_charts_name_the_missing_extra(ghlc, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "plutovizu", None)
    with pytest.raises(ImportError, match=r"cartograpy\[charts\]"):
        ghlc.statistics(ZONE, 2020, output="pie")
    assert len(ghlc.statistics(ZONE, 2020)) == 3  # tables do not need it


# ── Real services ───────────────────────────────────────────────────────────────────

@pytest.mark.network
@pytest.mark.parametrize("key, year", [("ghlc", 2024), ("esri", 2024), ("worldcover", 2021), ("esa_cci", 2020)])
def test_real_sources(key, year):
    zone = [-5.30, 6.78, -5.22, 6.86]  # Yamoussoukro
    table = cp.LandCover(key).statistics(zone, year)
    expected = geodesic_row_areas(from_origin(zone[0], zone[3], 0.08, 0.08), 1)[0] / 1e6
    assert table["area"].sum() == pytest.approx(expected, rel=0.01 if key != "esa_cci" else 0.1)
    assert len(table) >= 3
