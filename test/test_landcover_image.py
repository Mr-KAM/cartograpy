"""Land cover maps made from an image and training areas, offline."""

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Point, box

import cartograpy as cp
from cartograpy.data import _classification as ml

pytest.importorskip("sklearn")

SIZE, RES, X0, Y0 = 90, 10.0, 250000.0, 750000.0
NAMES = {1: "Eau", 2: "Forêt", 3: "Bâti"}
# green, red, nir of each class
SPECTRA = {1: (800, 500, 200), 2: (600, 400, 3500), 3: (1800, 2200, 2600)}
QUIET = {"progress": False, "lang": "fr"}


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _truth():
    truth = np.full((SIZE, SIZE), 2)
    truth[:30] = 1
    truth[60:, 45:] = 3
    return truth


def _write(path, data, res=RES, crs="EPSG:32630", x0=X0, nodata=0, names=None):
    with rasterio.open(path, "w", driver="GTiff", dtype=data.dtype, count=len(data), height=data.shape[1],
                       width=data.shape[2], crs=crs, transform=from_origin(x0, Y0, res, res), nodata=nodata) as dst:
        dst.write(data)
        for i, n in enumerate(names or [], start=1):
            dst.set_band_description(i, n)
    return str(path)


def _bands(truth, seed=0, noise=80):
    rng = np.random.default_rng(seed)
    bands = np.stack([np.vectorize(lambda c, b=b: SPECTRA[c][b])(truth) for b in range(3)]).astype(float)
    return np.clip(bands + rng.normal(0, noise, bands.shape), 1, None).astype("uint16")


def _xy(row, col):
    return X0 + (col + 0.5) * RES, Y0 - (row + 0.5) * RES


@pytest.fixture
def image(tmp_path):
    data = _bands(_truth())
    data[:, :, :3] = 0  # no data on the left
    return _write(tmp_path / "image.tif", data)


@pytest.fixture
def roi():
    """12 points per class, on a regular pattern."""
    truth = _truth()
    r = cp.ROI(classes={"Eau": "#2b83ba", "Forêt": "#1b7837", "Bâti": "#d7191c"})
    for code, name in NAMES.items():
        rows, cols = np.nonzero(truth == code)
        keep = (cols > 6)
        pick = np.linspace(0, keep.sum() - 1, 12).astype(int)
        r.add(name, [_xy(a, b) for a, b in zip(rows[keep][pick], cols[keep][pick])], crs=32630)
    return r


def _codes(m):
    with rasterio.open(m._source.files[-1][1].href) as src:
        return src.read(1)


@pytest.mark.parametrize("method", ["random_forest", "svm", "gradient_boosting"])
def test_classification_finds_the_classes(image, roi, method):
    m = cp.LandCover.from_image(image, roi, method=method, buffer=20, **QUIET)
    codes, truth = _codes(m), _truth()
    assert (codes[:, :3] == 0).all()
    assert (codes[:, 3:] == truth[:, 3:]).mean() > 0.97
    table = m.statistics().set_index("class")["area"]
    assert table["Eau"] == pytest.approx(30 * 87 / 100, rel=0.02) and list(m.legend()["color"])[0] == "#2b83ba"
    assert m.accuracy().attrs["overall_accuracy"] > 95


def test_blocks_do_not_change_the_result(image, roi, monkeypatch):
    options = dict(texture=True, indices=["ndvi", "ndwi"], band_names={"green": 1, "red": 2, "nir": 3}, buffer=15)
    whole = cp.LandCover.from_image(image, roi, **options, **QUIET)
    assert whole.features[:5] == ["band_1", "band_2", "band_3", "ndvi", "ndwi"] and len(whole.features) == 11
    monkeypatch.setattr(ml, "BLOCK", 32)
    blocks = cp.LandCover.from_image(image, roi, **options, **QUIET)
    np.testing.assert_array_equal(whole.training.values, blocks.training.values)
    assert (_codes(whole) == _codes(blocks)).mean() > 0.99  # texture: rounding differs at block edges


def test_features_values(tmp_path):
    data = np.array([[[2, 4], [6, 0]], [[6, 4], [2, 5]]], dtype="uint16")
    stack = ml.Stack(_write(tmp_path / "f.tif", data))
    f = ml.Features(stack, ["ndvi"], {"red": 1, "nir": 2}, texture=True)
    with stack.reader() as read:
        values, valid = f.compute(read, stack.windows()[0])
    assert valid.tolist() == [[True, True], [True, False]]  # one band without data is enough
    np.testing.assert_allclose(values[2][valid], [0.5, 0, -0.5])
    np.testing.assert_allclose(values[f.names.index("mean_1")][valid], 4)
    np.testing.assert_allclose(values[f.names.index("std_1")][valid], np.std([2, 4, 6]), rtol=1e-6)


def test_image_as_files_of_different_resolution(tmp_path, image, roi):
    data = _bands(_truth())
    a = _write(tmp_path / "b1.tif", data[:1])
    b = _write(tmp_path / "b2.tif", data[1:, ::2, ::2], res=20)
    m = cp.LandCover.from_image([a, b], roi, buffer=15, **QUIET)
    assert m.features == ["band_1", "band_2", "band_3"] and _codes(m).shape == (SIZE, SIZE)
    assert (_codes(m) == _truth()).mean() > 0.97
    single = cp.LandCover.from_image(cp.RasterTools(image), roi, bands=[3], buffer=15, **QUIET)
    assert single.features == ["band_3"]


def test_a_point_is_the_pixel_that_contains_it(tmp_path):
    data = np.arange(1, 26, dtype="uint8").reshape(1, 5, 5)
    f = ml.Features(ml.Stack(_write(tmp_path / "p.tif", data)))
    x, y = _xy(2, 3)
    near = Point(x + 4.9, y - 4.9)
    small = box(x - 1, y - 1, x + 1, y + 1).buffer(0)
    gdf = gpd.GeoDataFrame({"class_id": [1, 2, 1]}, geometry=[near, box(X0, Y0 - 20, X0 + 20, Y0), small.buffer(-0.5)],
                           crs=32630)
    s = ml._sample(f, gdf)
    assert sorted(zip(s.area.tolist(), s.X[:, 0].tolist())) == [(0, 14), (1, 1), (1, 2), (1, 6), (1, 7)]
    wide = ml.prepare_areas(gdf.iloc[:1], 32630, 12)
    assert wide.geometry[0].area == pytest.approx(np.pi * 144, rel=0.01)


def test_overlapping_areas_of_two_classes_are_ignored(tmp_path):
    f = ml.Features(ml.Stack(_write(tmp_path / "o.tif", np.ones((1, 5, 5), "uint8"))))
    gdf = gpd.GeoDataFrame({"class_id": [1, 2]}, crs=32630, geometry=[
        box(X0, Y0 - 20, X0 + 20, Y0), box(X0 + 10, Y0 - 20, X0 + 30, Y0)])
    with pytest.warns(UserWarning, match="2 pixel"):
        s = ml._sample(f, gdf)
    assert len(s.y) == 4


def test_validation_keeps_whole_areas():
    areas = np.repeat(np.arange(10), 7)
    samples = ml.Samples(np.zeros((70, 1)), np.where(areas < 9, 1, 2), areas)
    with pytest.warns(UserWarning, match="Une seule ROI pour : B"):
        held = ml.split(samples, 0.3, 0, {1: "A", 2: "B"})
    assert {held[areas == a].mean() for a in range(10)} <= {0.0, 1.0}
    assert held.sum() == 3 * 7 and not held[areas == 9].any()


def test_accuracy(image, roi):
    m = cp.LandCover.from_image(image, roi, buffer=15, **QUIET)
    m._trained.confusion[:] = 0
    for (a, b), n in {(1, 1): 50, (2, 2): 30, (2, 3): 10, (3, 3): 8, (3, 1): 2}.items():
        m._trained.confusion[a, b] = n
    table = m.accuracy().set_index("class")
    assert table.loc["Forêt", "producer_accuracy"] == pytest.approx(75)
    assert table.loc["Bâti", "user_accuracy"] == pytest.approx(100 * 8 / 18)
    assert table.loc["Eau", "f1"] == pytest.approx(200 * 50 / 102)
    expected = (50 * 52 + 40 * 30 + 10 * 18) / 100**2
    assert table.attrs["overall_accuracy"] == pytest.approx(88)
    assert table.attrs["kappa"] == pytest.approx((0.88 - expected) / (1 - expected))
    assert m.accuracy(output="matrix").loc["Forêt", "Bâti"] == 10
    merged = m.group({"Terre": ["Forêt", "Bâti"]}).accuracy()
    assert merged.attrs["overall_accuracy"] == pytest.approx(98)


def test_accuracy_with_independent_areas(image, roi, tmp_path):
    m = cp.LandCover.from_image(image, roi, buffer=15, validation=0, **QUIET)
    with pytest.raises(ValueError, match="reference="):
        m.accuracy()
    path = roi.save(tmp_path / "ref.gpkg")
    assert m.accuracy(path).attrs == pytest.approx({"overall_accuracy": 100, "kappa": 1, "pixels": 36})
    other = cp.ROI(classes=["Lac"]).add("Lac", _xy(5, 50), crs=32630)
    with pytest.raises(ValueError, match="Lac"):
        m.accuracy(other)


def test_save_and_reopen(image, roi, tmp_path):
    m = cp.LandCover.from_image(image, roi, buffer=15, **QUIET).group({"Terre": ["Forêt", "Bâti"]}, {"Terre": "brown"})
    path = m.save(tmp_path / "out" / "map.tif")
    back = cp.LandCover.from_raster(path, lang="fr")
    assert back.legend()[["value", "name", "color"]].equals(m.legend()[["value", "name", "color"]])
    pd.testing.assert_series_equal(back.statistics()["area"], m.statistics()["area"])
    renamed = cp.LandCover.from_raster(path, classes={1: "Lac"}, colors={1: "navy"})
    assert renamed.legend()["name"][0] == "Lac" and renamed.legend()["color"][0] == "#000080"
    with rasterio.open(path) as src:
        assert src.crs.to_epsg() == 32630 and src.shape == (SIZE, SIZE)


def test_plot_and_zone(image, roi, tmp_path):
    m = cp.LandCover.from_image(image, roi, buffer=15, title="Image", **QUIET)
    drawn = m.plot(dpi=40)
    drawn.save(str(tmp_path / "m.png"), dpi=40)
    assert drawn.ax.get_title(loc="left") == "Occupation du sol – Image"
    dated = cp.LandCover.from_image(image, roi, buffer=15, title="Image", year=2024, **QUIET)
    assert dated.plot(dpi=40).ax.get_title(loc="left") == "Occupation du sol 2024 – Image"
    west, south, east, north = m._outline.bounds
    half = m.statistics([west, south, (west + east) / 2, north])
    assert half["area"].sum() < 0.6 * m.statistics()["area"].sum()
    with pytest.raises(ValueError, match="en dehors"):
        m.statistics([0, 0, 1, 1])
    with pytest.raises(TypeError, match="compare"):
        m.multitemporal([2020, 2024])


def test_compare_two_images(tmp_path, roi):
    first, second = _truth(), _truth()
    second[30:45] = 3  # 15 rows of forest become built-up
    a = cp.LandCover.from_image(_write(tmp_path / "a.tif", _bands(first)), roi, buffer=15, **QUIET)
    moved = cp.ROI(classes={"Bâti": "#d7191c", "Eau": "#2b83ba", "Forêt": "#1b7837"})  # other codes, other order
    for name, rows in (("Bâti", (32, 38, 44)), ("Eau", (5, 15, 25)), ("Forêt", (48, 52, 57))):
        moved.add(name, [box(*_xy(r + 1, 20), *_xy(r - 1, 80)) for r in rows], crs=32630)
    b = cp.LandCover.from_image(_write(tmp_path / "b.tif", _bands(second, 1)), moved, **QUIET)
    evo = cp.LandCover.compare({2024: b, 2020: a}, min_patch=0.05, progress=False)
    assert evo.years == [2020, 2024]
    assert evo.transitions(unit="ha").loc["Forêt", "Bâti"] == pytest.approx(15 * 90 / 100, rel=0.02)
    assert evo.summary("ha")["changed"][0] == pytest.approx(13.5, rel=0.03)
    evo.plot(path=tmp_path / "evo.png", dpi=40)
    with pytest.raises(ValueError, match="2 ou 3"):
        cp.LandCover.compare({2020: a})


def test_warnings_and_errors(image, roi):
    lone = cp.ROI(classes=["A", "B", "C"]).add("A", _xy(5, 50), crs=32630).add("B", _xy(50, 50), crs=32630)
    lone.add("C", (20, 40))
    with pytest.warns(UserWarning) as seen:
        cp.LandCover.from_image(image, lone, **QUIET)
    text = " ".join(str(w.message) for w in seen)
    for part in ("1 ROI sur 3 hors de l'image", "absentes de la carte : C", "Peu de pixels", "Une seule ROI"):
        assert part in text
    with pytest.raises(ValueError, match="vides"):
        cp.LandCover.from_image(image, cp.ROI(classes=["A"]))
    with pytest.raises(ValueError, match="nir et red"):
        cp.LandCover.from_image(image, roi, indices=["ndvi"])
    with pytest.raises(ValueError, match="Indice inconnu"):
        cp.LandCover.from_image(image, roi, indices=["evi"])
    with pytest.raises(ValueError, match="method inconnue"):
        cp.LandCover.from_image(image, roi, method="forest")
    with pytest.raises(ValueError, match="entre 1 et 3"):
        cp.LandCover.from_image(image, roi, bands=[7])
    with pytest.raises(ValueError, match="validation"):
        cp.LandCover.from_image(image, roi, validation=30)
    with pytest.raises(ValueError, match="CRS"):
        cp.LandCover.from_image(image, cp.ROI(classes=["A"]).add("A", (100, 0)))


def test_own_classifier(image, roi):
    from sklearn.neighbors import KNeighborsClassifier

    m = cp.LandCover.from_image(image, roi, method=KNeighborsClassifier(3), buffer=15, **QUIET)
    assert m.accuracy().attrs["overall_accuracy"] > 95 and isinstance(m.model, KNeighborsClassifier)


def test_missing_extra(image, roi, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "sklearn.ensemble", None)
    with pytest.raises(ImportError, match=r"cartograpy\[classification\]"):
        cp.LandCover.from_image(image, roi, **QUIET)


# ── RasterTools ─────────────────────────────────────────────────────────────────────

def test_rastertools_accepts_names_and_other_crs(image, roi):
    rt = cp.RasterTools(image)
    gdf = roi.to_gdf()  # longitude/latitude, on a UTM raster
    result = rt.supervised_classification(gdf, "class", random_state=0)
    assert result.classes == {1: "Bâti", 2: "Eau", 3: "Forêt"}
    assert (result.data[0, :, :3] == -1).all() and (result.data[0, :30, 3:] == 2).mean() > 0.95
    scores = rt.accuracy_assessment(result, gdf, "class")
    assert scores["overall_accuracy"] > 0.95 and set(scores["per_class_accuracy"]) == {"Bâti", "Eau", "Forêt"}
    numbers = rt.supervised_classification(gdf, "class_id", random_state=0)
    assert set(np.unique(numbers.data)) == {-1, 1, 2, 3} and not hasattr(numbers, "classes")


def test_rastertools_reports_lost_samples(image, roi):
    rt = cp.RasterTools(image)
    gdf = roi.add("Eau", (20, 40)).to_gdf()
    with pytest.warns(UserWarning, match="1 échantillon"):
        rt.train_classifier(gdf, "class")
    with pytest.raises(ValueError, match="absente"):
        rt.train_classifier(gdf, "classe")
    with pytest.raises(ValueError, match="method inconnue"):
        rt.train_classifier(gdf, "class", method="magic")
