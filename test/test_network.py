"""Smoke tests against the real remote services.

Marked ``network``: skipped by default, run with ``pytest -m network``
(weekly CI job). They check that the services still answer in the format
cartograpy expects; the offline tests cover the parsing logic.
"""

import pytest

pytestmark = pytest.mark.network


def test_geoboundaries_civ_adm1():
    from cartograpy.data import Bound

    gdf = Bound().get_admin("CIV", adm=1)
    assert len(gdf) == 14  # 12 districts + 2 autonomous districts
    assert gdf.crs.to_epsg() == 4326


def test_nominatim_geocoding():
    from cartograpy.data import Geocoder

    gdf, missing = Geocoder(user_agent="cartograpy-test-suite").geocode("Yamoussoukro")
    assert not missing
    assert 6 < gdf.geometry.iloc[0].y < 8


def test_nasa_power_point():
    from cartograpy.data import Climate

    gdf = Climate().get_point(-4.02, 5.32, "2020-01-01", "2020-01-03", ["T2M"])
    assert len(gdf) == 3


def test_osm_features():
    pytest.importorskip("osmnx")
    from cartograpy.data import OSM

    gdf = OSM().get_data("Yamoussoukro, Côte d'Ivoire", {"amenity": "hospital"})
    assert len(gdf) > 0


def test_world_bank_indicator():
    pytest.importorskip("wbdata")
    from cartograpy.data import WorldBank

    df = WorldBank().get_data({"SP.POP.TOTL": "pop"}, country="CIV")
    assert df["pop"].dropna().gt(1e7).all()


def test_stac_earth_search():
    pytest.importorskip("pystac_client")
    from cartograpy.data import STAC

    results = STAC("earth-search").search(
        "sentinel-2-l2a", bbox=(-4.1, 5.2, -3.9, 5.4), start="2023-01-01", end="2023-01-31", limit=2,
    )
    assert len(results.items) > 0
