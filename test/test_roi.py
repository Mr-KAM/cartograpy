"""ROI (training areas) and their two editors, without screen nor network."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import LineString, MultiPoint, Point, box

import cartograpy as cp
from cartograpy.data._roi_view import ImageView, to_lonlat, to_mercator


@pytest.fixture
def image(tmp_path):
    """Four bands, 60 × 60 pixels of 10 m, UTM 30N; the first columns have no data."""
    data = np.arange(4 * 60 * 60, dtype="uint16").reshape(4, 60, 60) + 1
    data[:, :, :5] = 0
    path = str(tmp_path / "image.tif")
    with rasterio.open(path, "w", driver="GTiff", dtype="uint16", count=4, height=60, width=60, crs="EPSG:32630",
                       transform=from_origin(250000, 750000, 10, 10), nodata=0) as dst:
        dst.write(data)
    return path


@pytest.fixture
def roi():
    r = cp.ROI(classes={"Cacao": "#6e4b3a", "Forêt": "green"})
    r.add("Cacao", [(-5.26, 6.78), (-5.25, 6.78)])
    return r.add("Forêt", box(-5.24, 6.77, -5.23, 6.78))


def test_classes():
    r = cp.ROI(classes=["A", "B"]).add_class("C", "red")
    assert r.classes["class_id"].tolist() == [1, 2, 3] and r.classes["color"][2] == "#ff0000"
    assert r.classes["color"].is_unique
    r.add("A", (0, 0)).rename_class("A", "Z").set_color("Z", "blue")
    assert r.to_gdf()["class"].tolist() == ["Z"] and r.to_gdf()["color"][0] == "#0000ff"
    r.remove_class("Z")
    assert len(r) == 0 and r.add_class("D").classes["class_id"].tolist() == [2, 3, 1]
    for name, message in (("B", "existe déjà"), ("  ", "nom")):
        with pytest.raises(ValueError, match=message):
            r.add_class(name)
    with pytest.raises(ValueError, match="Classe inconnue"):
        r.add("nope", (0, 0))
    with pytest.raises(ValueError, match="class_id"):
        r.add_class("E", class_id=300)


def test_add_remove_undo(roi):
    assert len(roi) == 3 and list(roi.to_gdf().columns) == ["class_id", "class", "color", "geometry"]
    roi.remove(0)
    assert len(roi) == 2
    roi.undo()
    assert len(roi) == 3 and roi.to_gdf().geometry[0].equals(Point(-5.26, 6.78))
    x, y = 250000, 750000
    roi.add("Cacao", (x, y), crs=32630)
    assert roi.to_gdf(32630).geometry.iloc[-1].distance(Point(x, y)) < 1e-3
    with pytest.raises(ValueError, match="point ou un polygone"):
        roi.add("Cacao", LineString([(0, 0), (1, 1)]))
    with pytest.raises(IndexError):
        roi.remove(99)


@pytest.mark.parametrize("name", ["r.gpkg", "r.geojson"])
def test_files_keep_everything(roi, tmp_path, name):
    back = cp.ROI.from_file(roi.save(tmp_path / "new" / name))
    a, b = roi.to_gdf(), back.to_gdf()
    pd.testing.assert_frame_equal(pd.DataFrame(a.drop(columns="geometry")), pd.DataFrame(b.drop(columns="geometry")))
    assert a.geometry.geom_equals_exact(b.geometry, 1e-6).all()


def test_csv_and_shapefile(roi, tmp_path):
    with pytest.raises(ValueError, match="CSV ne garde que des points"):
        roi.save(tmp_path / "r.csv")
    with pytest.raises(ValueError, match="shapefile"):
        roi.save(tmp_path / "r.shp")
    with pytest.raises(ValueError, match="Extension"):
        roi.save(tmp_path / "r.xyz")
    points = roi.remove_class("Forêt")
    for name in ("r.csv", "r.shp"):
        back = cp.ROI.from_file(points.save(tmp_path / name))
        assert back.classes.equals(points.classes)
    with pytest.raises(ValueError, match="Aucune zone"):
        cp.ROI(classes=["A"]).save(tmp_path / "e.gpkg")


def test_csv_of_a_spreadsheet(tmp_path):
    """Semicolons, decimal commas, accents in cp1252, projected coordinates, an empty line."""
    path = tmp_path / "terrain.csv"
    path.write_bytes("Classe;X;Y\nForêt;250100,5;749900\nCacao;250200;749800\nCacao;;\n".encode("cp1252"))
    with pytest.raises(ValueError, match="crs=32630"):
        cp.ROI.from_file(path)
    with pytest.warns(UserWarning, match="1 ROI ignorée"):
        r = cp.ROI.from_file(path, crs=32630)
    assert r.classes["class"].tolist() == ["Forêt", "Cacao"] and len(r) == 2
    assert r.to_gdf(32630).geometry[0].distance(Point(250100.5, 749900)) < 1e-3
    with pytest.raises(ValueError, match="x= et y="):
        cp.ROI.from_file(path, x="easting", y="Y")
    with pytest.raises(FileNotFoundError):
        cp.ROI.from_file(tmp_path / "absent.gpkg")


def test_from_gdf():
    gdf = gpd.GeoDataFrame({"code": [10.0, 20.0, np.nan]}, crs=4326,
                           geometry=[MultiPoint([(0, 0), (1, 1)]), box(0, 0, 1, 1), Point(5, 5)])
    with pytest.warns(UserWarning, match="ignorée"):
        r = cp.ROI.from_gdf(gdf)
    assert r.classes[["class_id", "class"]].values.tolist() == [[10, "10"], [20, "20"]] and len(r) == 3
    with pytest.raises(ValueError, match="class_column parmi autre"):
        cp.ROI.from_gdf(gdf.rename(columns={"code": "autre"}))
    with pytest.raises(ValueError, match="CRS"):
        cp.ROI.from_gdf(gdf.set_crs(None, allow_override=True))


# ── Image under the editors ─────────────────────────────────────────────────────────

def test_view(image, tmp_path):
    view = ImageView(image, bands=(3, 2, 1))
    rgba, bounds = view.render(size=200)
    assert max(rgba.shape[:2]) == 200 and bounds == view.bounds
    assert (rgba[..., 3] == 0).any() and rgba[..., 3].max() == 255  # no data is transparent
    x0, y0, x1, y1 = view.bounds
    part, exact = view.render((x0 - 50, y0 - 50, (x0 + x1) / 2, (y0 + y1) / 2), size=100)
    assert exact == pytest.approx((x0, y0, (x0 + x1) / 2, (y0 + y1) / 2))
    assert view.render((x1 + 10, y0, x1 + 20, y1)) is None
    assert to_mercator(*to_lonlat(x0, y0)) == pytest.approx((x0, y0))
    with pytest.raises(ValueError, match="entre 1 et 4"):
        view.set_bands((9, 2, 1))
    gray = ImageView(cp.RasterTools(image), bands=[2]).render(size=50)[0]
    assert (gray[..., 0] == gray[..., 2]).all()
    with rasterio.open(tmp_path / "bare.tif", "w", driver="GTiff", dtype="uint8", count=1, height=5, width=5) as dst:
        dst.write(np.ones((1, 5, 5), "uint8"))
    with pytest.raises(ValueError, match="CRS"):
        ImageView(tmp_path / "bare.tif")


def test_editor_needs_an_image():
    with pytest.raises(ValueError, match="image"):
        cp.ROI().edit()


# ── Notebook ────────────────────────────────────────────────────────────────────────

def test_notebook_editor(image, tmp_path):
    pytest.importorskip("ipyleaflet")
    r = cp.ROI(image, bands=(3, 2, 1))
    e = r.edit().editor
    west, south, east, north = e.session.view.lonlat_bounds
    lon, lat = (west + east) / 2, (south + north) / 2

    def click(x, y):
        e._on_interaction(type="click", coordinates=(y, x))

    click(lon, lat)
    assert len(r) == 0 and "classe" in e.message.value
    e.name.value, e.color.value = "Eau", "#0000ff"
    e._add_class()
    e.name.value = "Bâti"
    e._add_class()
    e.selector.value = "Eau"
    click(lon, lat)
    click(east + 1, lat)
    assert len(r) == 1 and "hors de l" in e.message.value and "1 pt" in e.counts.value
    e.tool.value = "polygon"
    assert e.draw in e.map.controls
    click(lon, lat)  # clicks belong to the drawing tool
    ring = [[west, south], [lon, south], [lon, lat], [west, south]]
    e.selector.value = "Bâti"
    e._on_draw(None, "created", {"geometry": {"type": "Polygon", "coordinates": [ring]}})
    assert r.classes["polygons"].tolist() == [0, 1] and len(r) == 2
    e.recolor.value = "#ff0000"
    assert r.classes["color"].tolist() == ["#0000ff", "#ff0000"]
    e.tool.value = "delete"
    assert e.draw not in e.map.controls
    e.map.zoom = 16
    click(lon, lat)
    assert len(r) == 1
    e._undo()
    assert len(r) == 2
    e.channels[0].value = 4
    assert e.session.view.bands == [4, 2, 1]
    e.path.value = str(tmp_path / "nb.gpkg")
    assert e.session.save(e.path.value).startswith("2 zones") and (tmp_path / "nb.gpkg").exists()
    e._remove_class()
    assert e.session.current == "Eau" and list(r._classes) == ["Eau"]


# ── tkinter ─────────────────────────────────────────────────────────────────────────

def test_tk_window(image, tmp_path):
    tk = pytest.importorskip("tkinter")
    from cartograpy.data._roi_tk import Window

    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no screen")
    r = cp.ROI(image)
    w = Window(r, "en")
    try:
        w.root.geometry("900x600")
        for _ in range(20):
            w.root.update()
        w.fit()
        cx, cy = w.canvas.winfo_width() // 2, w.canvas.winfo_height() // 2

        class Event:
            def __init__(self, x, y):
                self.x, self.y = x, y

        w._on_press(Event(cx, cy))
        assert w.message.get() == "Create a class first."
        w.name.insert(0, "Water")
        w.add_class()
        w._on_press(Event(cx, cy))
        x0, y0, x1, y1 = w.session.view.bounds
        lon, lat = to_lonlat((x0 + x1) / 2, (y0 + y1) / 2)
        assert r.to_gdf().geometry[0].distance(Point(lon, lat)) < 1e-4
        w.mode.set("polygon")
        w._on_mode()
        for dx, dy in ((20, 20), (60, 20), (60, 60)):
            w._on_press(Event(cx + dx, cy + dy))
        w.close_polygon()
        assert len(r) == 2 and not w.vertices
        before = w.to_map(cx + 30, cy)
        w.zoom(3, cx + 30, cy)
        assert w.to_map(cx + 30, cy) == pytest.approx(before)  # zooms on the pointer
        w.mode.set("delete")
        w._on_mode()
        w._on_press(Event(*map(round, w.to_screen(*to_mercator(lon, lat)))))
        assert r.classes["points"][0] == 0
        w.undo()
        assert len(r) == 2
    finally:
        w.root.destroy()


def test_missing_tkinter(image, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "tkinter", None)
    with pytest.raises(ImportError, match="python3-tk"):
        cp.ROI(image).gui()
