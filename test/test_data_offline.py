"""Offline tests of the data-access classes: remote services are replaced by fakes."""

import json
import types
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, box

FIXTURES = Path(__file__).parent / "fixtures"
GB_BASE = "https://www.geoboundaries.org/api/current/gbOpen"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=None, url=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)
        self.url = url
        self.reason = "OK" if status_code == 200 else "Error"

    def json(self):
        if self._payload is None:
            return json.loads(self.text)
        return self._payload


class FakeGeoBoundariesSession:
    """Answers the geoBoundaries URLs used by Bound with the CIV ADM1 fixtures."""

    def __init__(self):
        self.meta = json.loads((FIXTURES / "geoboundaries_CIV_ADM1_meta.json").read_text(encoding="utf-8"))
        self.geojson = (FIXTURES / "geoboundaries_CIV_ADM1.geojson").read_text(encoding="utf-8")
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url == f"{GB_BASE}/CIV/ADM1/":
            return FakeResponse(200, self.meta, url=url)
        if url in (self.meta["simplifiedGeometryGeoJSON"], self.meta["gjDownloadURL"]):
            return FakeResponse(200, text=self.geojson, url=url)
        return FakeResponse(404, text="Not Found", url=url)


@pytest.fixture
def bound():
    from cartograpy.data import Bound

    b = Bound()
    b._session = FakeGeoBoundariesSession()
    return b


class TestBoundOffline:
    def test_get_admin_parses_geojson(self, bound):
        gdf = bound.get_admin("CIV", adm=1)
        assert isinstance(gdf, gpd.GeoDataFrame)
        assert list(gdf["shapeName"]) == ["Abidjan", "Yamoussoukro"]
        assert gdf.crs is not None and gdf.crs.to_epsg() == 4326

    def test_country_name_resolves_to_iso3(self, bound):
        gdf = bound.get_admin("Côte d'Ivoire", adm="ADM1")
        assert len(gdf) == 2

    def test_unsimplified_uses_full_resolution_url(self, bound):
        bound.get_admin("CIV", adm=1, simplified=False)
        assert bound._session.meta["gjDownloadURL"] in bound._session.calls

    def test_missing_level_raises(self, bound):
        with pytest.raises(KeyError, match="ADM3"):
            bound.get_admin("CIV", adm=3)


class TestBoundEncoding:
    """geoBoundaries files are served without a charset, and some names are double-encoded."""

    def test_repair_text_fixes_double_encoding(self):
        from cartograpy.data.boundaries import _repair_text

        assert _repair_text("OumÃ©") == "Oumé"
        assert _repair_text("AssiÃ©-Koumassi") == "Assié-Koumassi"

    def test_repair_text_keeps_clean_and_non_text_values(self):
        from cartograpy.data.boundaries import _repair_text

        for value in ("Oumé", "Abidjan", "Ã", None, 3):
            assert _repair_text(value) == value

    def test_get_admin_decodes_bytes_and_repairs_names(self, bound):
        geojson = bound._session.geojson.replace("Abidjan", "AssiÃ©")
        bound._session.geojson = geojson

        def get(url, **kwargs):
            resp = FakeGeoBoundariesSession.get(bound._session, url, **kwargs)
            if url == bound._session.meta["simplifiedGeometryGeoJSON"]:
                resp.content = geojson.encode("utf-8")   # served as raw bytes
                resp.text = geojson.encode("utf-8").decode("latin-1")  # what requests would guess
            return resp

        bound._session.get = get
        gdf = bound.get_admin("CIV", adm=1)
        assert list(gdf["shapeName"]) == ["Assié", "Yamoussoukro"]


class TestHydroOffline:
    def test_rivers_returns_the_river_network(self, monkeypatch):
        from cartograpy.data import Hydro

        network = gpd.GeoDataFrame({"ORD_STRA": [1]}, geometry=[box(0, 0, 1, 1).boundary], crs="EPSG:4326")
        calls = []
        h = Hydro()
        monkeypatch.setattr(h, "download", lambda region, output_dir="x": calls.append((region, output_dir)) or network)
        assert h.rivers("af", output_dir="d") is network
        assert calls == [("af", "d")]

    def test_rivers_rejects_other_resolutions(self):
        from cartograpy.data import Hydro

        with pytest.raises(ValueError, match="basins_archive"):
            Hydro().rivers("af", resolution=30)

    def test_basins_archive_keeps_the_former_behaviour(self):
        from cartograpy.data import Hydro

        assert callable(Hydro().basins_archive)
        assert "basins_archive" in Hydro().sources()["description"].str.cat()


class TestOSMOffline:
    @pytest.fixture
    def osm(self, monkeypatch):
        import cartograpy.data.osm as osm_mod

        features = gpd.GeoDataFrame(
            {"amenity": ["school", "school"]},
            geometry=[Point(-4.0, 5.3), box(-4.1, 5.3, -4.0, 5.4)], crs="EPSG:4326",
        )
        fake_ox = types.SimpleNamespace(
            features_from_place=lambda place, tags: features,
            features_from_bbox=lambda bbox, tags: features,
            features_from_polygon=lambda polygon, tags: features,
        )
        monkeypatch.setattr(osm_mod, "_require_osmnx", lambda: fake_ox)
        return osm_mod.OSM()

    def test_place_query_filters_points(self, osm):
        gdf = osm.get_data("Abidjan", {"amenity": "school"}, data_type="points")
        assert list(gdf.geometry.geom_type) == ["Point"]

    def test_bbox_query(self, osm):
        gdf = osm.get_data((-4.2, 5.2, -3.9, 5.5), {"amenity": "school"})
        assert len(gdf) == 2

    def test_gdf_area_query_polygons(self, osm):
        area = gpd.GeoDataFrame(geometry=[box(-4.2, 5.2, -3.9, 5.5)], crs="EPSG:4326")
        gdf = osm.get_data(area, {"amenity": "school"}, data_type="polygons")
        assert list(gdf.geometry.geom_type) == ["Polygon"]


class TestWorldBankOffline:
    def test_get_data_forwards_to_wbdata(self, monkeypatch):
        import cartograpy.data.worldbank as wb_mod

        seen = {}

        def get_dataframe(indicators, country, **kwargs):
            seen.update(indicators=indicators, country=country, **kwargs)
            return pd.DataFrame({"pop": [31.2]}, index=pd.Index(["Cote d'Ivoire"], name="country"))

        monkeypatch.setattr(wb_mod, "_require_wbdata", lambda: types.SimpleNamespace(get_dataframe=get_dataframe))
        df = wb_mod.WorldBank().get_data({"SP.POP.TOTL": "pop"}, country="CIV")
        assert df.loc["Cote d'Ivoire", "pop"] == 31.2
        assert seen == {"indicators": {"SP.POP.TOTL": "pop"}, "country": "CIV"}


class TestGeocoderOffline:
    def test_geocode_builds_points(self, monkeypatch):
        from cartograpy.data import Geocoder

        abidjan = types.SimpleNamespace(address="Abidjan, Côte d'Ivoire", latitude=5.32, longitude=-4.02,
                                        altitude=0.0, raw={"place_id": 1})
        geo = Geocoder(delay=0)
        monkeypatch.setattr(geo.geolocator, "geocode", lambda q, **kw: abidjan if q == "Abidjan" else None)
        gdf, missing = geo.geocode(["Abidjan", "Nowhere"])
        assert missing == ["Nowhere"]
        assert gdf.crs.to_epsg() == 4326
        assert (gdf.geometry.iloc[0].x, gdf.geometry.iloc[0].y) == (-4.02, 5.32)


def test_world_countries_have_iso3_for_france_and_norway(monkeypatch):
    """Natural Earth's ISO_A3 is "-99" for France and Norway: the fallback columns fill it."""
    import geopandas as gpd
    from shapely.geometry import box
    from cartograpy.data import Bound

    fake = gpd.GeoDataFrame(
        {"NAME": ["France", "Norway", "Kosovo", "Senegal"],
         "ISO_A3": ["-99", "-99", "-99", "SEN"],
         "ISO_A3_EH": ["FRA", "NOR", "-99", "SEN"],
         "ADM0_A3": ["FRA", "NOR", "KOS", "SEN"],
         "CONTINENT": ["Europe", "Europe", "Europe", "Africa"]},
        geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1), box(3, 0, 4, 1)], crs="EPSG:4326")
    monkeypatch.setattr(Bound, "_read_natural_earth", lambda self: fake)
    world = Bound().get_world("country")
    codes = dict(zip(world["name"], world["iso3"]))
    assert codes == {"France": "FRA", "Norway": "NOR", "Kosovo": "KOS", "Senegal": "SEN"}


def test_worldbank_get_indicators_forwards_query(monkeypatch):
    """query and topic reach wbdata; a plain string becomes a case-insensitive regex."""
    import re
    from cartograpy.data import worldbank as wbmod

    seen = {}

    class FakeWB:
        def get_indicators(self, **kw):
            seen.update(kw)
            return ["ok"]

    monkeypatch.setattr(wbmod, "_require_wbdata", lambda: FakeWB())
    wb = wbmod.WorldBank()
    assert wb.get_indicators(source=2, query="Population", topic=19) == ["ok"]
    assert seen["source"] == 2 and seen["topic"] == 19
    assert isinstance(seen["query"], re.Pattern) and seen["query"].search("total POPULATION")
    seen.clear()
    wb.get_indicators()
    assert seen == {"source": 1}
