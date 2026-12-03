"""Provenance records attached by the data classes and written by Map.save(metadata=True)."""

import json
import types
from datetime import datetime

import geopandas as gpd
import matplotlib
import pandas as pd
import pytest
from shapely.geometry import box

import cartograpy
from cartograpy import provenance
from test_data_offline import FakeGeoBoundariesSession

matplotlib.use("Agg")


def _check_record(rec, provider_prefix):
    assert rec["provider"].startswith(provider_prefix)
    assert rec["cartograpy_version"] == cartograpy.__version__
    assert datetime.fromisoformat(rec["accessed_utc"]).utcoffset().total_seconds() == 0
    json.dumps(rec)  # serialisable as-is


@pytest.fixture
def civ():
    from cartograpy.data import Bound

    b = Bound()
    b._session = FakeGeoBoundariesSession()
    return b.get_admin("CIV", adm=1)


def test_bound_provenance(civ):
    rec = civ.attrs["provenance"]
    _check_record(rec, "geoBoundaries")
    assert rec["request"] == ["https://github.com/wmgeolab/geoBoundaries/raw/fixture/CIV_ADM1_simplified.geojson"]
    assert rec["parameters"]["adm"] == 1
    assert rec["parameters"]["datasets"][0]["boundaryID"] == "CIV-ADM1-fixture"
    assert "CC BY 3.0 IGO" in rec["license"]


def test_provenance_survives_reprojection_and_filtering(civ):
    assert civ.to_crs(32630)[civ["shapeName"] == "Abidjan"].attrs["provenance"]["provider"].startswith("geoBoundaries")


def test_climate_provenance(monkeypatch):
    from cartograpy.data import Climate

    payload = {"properties": {"parameter": {"T2M": {"20200101": 27.1}}}}
    clim = Climate()
    monkeypatch.setattr(type(clim), "_get", lambda self, url, params: payload)
    rec = clim.get_point(-4.0, 5.3, "2020-01-01", "2020-01-01", ["T2M"]).attrs["provenance"]
    _check_record(rec, "NASA POWER")
    assert rec["request"].endswith("/daily/point")
    assert rec["parameters"]["parameters"] == "T2M"


def test_osm_provenance(monkeypatch):
    import cartograpy.data.osm as osm_mod

    gdf = gpd.GeoDataFrame({"amenity": ["school"]}, geometry=[box(0, 0, 1, 1)], crs="EPSG:4326")
    fake_ox = types.SimpleNamespace(features_from_place=lambda place, tags: gdf,
                                    settings=types.SimpleNamespace(overpass_url="https://overpass.example/api"))
    monkeypatch.setattr(osm_mod, "_require_osmnx", lambda: fake_ox)
    rec = osm_mod.OSM().get_data("Abidjan", {"amenity": "school"}).attrs["provenance"]
    _check_record(rec, "OpenStreetMap")
    assert rec["request"] == "https://overpass.example/api"
    assert rec["parameters"]["tags"] == {"amenity": "school"}
    assert rec["license"].startswith("ODbL")


def test_worldbank_provenance(monkeypatch):
    import cartograpy.data.worldbank as wb_mod

    fake = types.SimpleNamespace(get_dataframe=lambda ind, country, **kw: pd.DataFrame({"pop": [1.0]}))
    monkeypatch.setattr(wb_mod, "_require_wbdata", lambda: fake)
    rec = wb_mod.WorldBank().get_data({"SP.POP.TOTL": "pop"}, country="CIV").attrs["provenance"]
    _check_record(rec, "World Bank")
    assert rec["request"] == "https://api.worldbank.org/v2/country/CIV/indicator/SP.POP.TOTL"


def test_geocoder_provenance(monkeypatch):
    from cartograpy.data import Geocoder

    loc = types.SimpleNamespace(address="Abidjan", latitude=5.3, longitude=-4.0, altitude=0.0, raw={})
    geo = Geocoder(delay=0)
    monkeypatch.setattr(geo.geolocator, "geocode", lambda q, **kw: loc)
    rec = geo.geocode("Abidjan")[0].attrs["provenance"]
    _check_record(rec, "OpenStreetMap Nominatim")
    assert rec["parameters"] == {"places": ["Abidjan"]}


def test_file_sidecar_roundtrip(tmp_path):
    tif = tmp_path / "dem.tif"
    tif.write_bytes(b"")
    provenance.stamp(tif, "AWS Terrain Tiles", "https://example/skadi", {"bbox": (0, 0, 1, 1)})
    assert (tmp_path / "dem.tif.provenance.json").exists()
    assert provenance.get(tif)["parameters"] == {"bbox": [0, 0, 1, 1]}
    assert provenance.get(str(tmp_path / "missing.tif")) is None


class TestMapMetadata:
    def test_save_metadata_writes_json(self, civ, tmp_path):
        from cartograpy.mapper import Map

        m = Map(verbose=False)
        m.add_polygons(civ, label="Districts")
        out = tmp_path / "carte.png"
        m.save(str(out), dpi=50, metadata=True)

        meta = json.loads((tmp_path / "carte.json").read_text(encoding="utf-8"))
        assert meta["file"] == "carte.png" and meta["dpi"] == 50
        assert set(provenance.CORE_LIBRARIES) <= set(meta["software"])
        assert meta["software"]["cartograpy"] == cartograpy.__version__
        assert meta["projection"]["proj4"]
        layer = meta["layers"][0]
        assert layer["name"] == "Districts"
        assert layer["crs"]["epsg"] == 4326
        assert layer["provenance"]["provider"].startswith("geoBoundaries")

    def test_save_without_metadata_writes_no_json(self, tmp_path):
        from cartograpy.mapper import Map

        Map(verbose=False).save(str(tmp_path / "carte.png"), dpi=50)
        assert not (tmp_path / "carte.json").exists()
