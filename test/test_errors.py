"""Error messages must say what went wrong and what to do (one test per case)."""

import types

import geopandas as gpd
import matplotlib
import pytest
import requests
from shapely.geometry import box

from cartograpy.data._http import ServiceError
from test_data_offline import FakeGeoBoundariesSession, FakeResponse

matplotlib.use("Agg")


# --- Earth Engine ----------------------------------------------------------

class FakeEEException(Exception):
    pass


def _fake_ee(fail_initialize=True):
    calls = []

    def initialize(**kwargs):
        calls.append(("Initialize", kwargs))
        if fail_initialize:
            raise FakeEEException("Please authorize access to your Earth Engine account")

    return types.SimpleNamespace(
        EEException=FakeEEException, Initialize=initialize,
        Authenticate=lambda: calls.append(("Authenticate", {})),
        ServiceAccountCredentials=lambda sa, key: "creds",
    ), calls


@pytest.fixture
def gee_module(monkeypatch):
    import cartograpy.data.gee as gee_mod

    monkeypatch.delenv("GEE_PROJECT", raising=False)
    monkeypatch.setattr(gee_mod, "_require_geemap", lambda: types.SimpleNamespace())
    return gee_mod


def test_gee_without_project_explains_authenticate_and_initialize(gee_module, monkeypatch):
    ee, calls = _fake_ee()
    monkeypatch.setattr(gee_module, "_require_ee", lambda: ee)
    with pytest.raises(RuntimeError) as exc:
        gee_module.Gee()
    msg = str(exc.value)
    assert "ee.Authenticate()" in msg and "ee.Initialize(project=" in msg
    assert "GEE_PROJECT" in msg  # no project given
    assert ("Authenticate", {}) in calls  # interactive fallback still attempted


def test_gee_service_account_does_not_fall_back_to_browser_login(gee_module, monkeypatch):
    ee, calls = _fake_ee()
    monkeypatch.setattr(gee_module, "_require_ee", lambda: ee)
    with pytest.raises(RuntimeError, match="compte de service sa@x.iam"):
        gee_module.Gee(project="p", service_account="sa@x.iam", key_file="key.json")
    assert ("Authenticate", {}) not in calls


def test_gee_success_is_unchanged(gee_module, monkeypatch):
    ee, calls = _fake_ee(fail_initialize=False)
    monkeypatch.setattr(gee_module, "_require_ee", lambda: ee)
    gee_module.Gee(project="p")
    assert calls == [("Initialize", {"project": "p"})]


# --- CRS -------------------------------------------------------------------

UTM_SQUARE = gpd.GeoDataFrame(geometry=[box(400_000, 500_000, 450_000, 550_000)])


def test_layer_without_crs_and_metric_coordinates_is_named():
    from cartograpy.mapper import Map

    with pytest.raises(ValueError, match=r"couche 'Parcelles' n'a pas de CRS.*set_crs\('EPSG:32630'\)"):
        Map(verbose=False).add_polygons(UTM_SQUARE, label="Parcelles")


def test_layer_with_wrong_geographic_crs_is_named():
    from cartograpy.mapper import Map

    wrong = UTM_SQUARE.set_crs("EPSG:4326")
    with pytest.raises(ValueError, match=r"couche 'Parcelles' déclare le CRS géographique EPSG:4326.*allow_override"):
        Map(verbose=False).add_polygons(wrong, label="Parcelles")


def test_layer_without_crs_in_degrees_warns_with_name():
    from cartograpy.mapper import Map

    gdf = gpd.GeoDataFrame(geometry=[box(-5, 5, -4, 6)])
    with pytest.warns(UserWarning, match=r"couche 'Zone' : EPSG:4326 est supposé"):
        Map(verbose=False).add_polygons(gdf, label="Zone")


def test_projected_layer_is_reprojected():
    from cartograpy.mapper import Map

    m = Map(verbose=False).add_polygons(UTM_SQUARE.set_crs("EPSG:32630"), label="UTM")
    assert m.layers[-1]["gdf"].crs.to_epsg() == 4326


# --- Bound.get_admin -------------------------------------------------------

@pytest.fixture
def bound():
    from cartograpy.data import Bound

    b = Bound()
    b._session = FakeGeoBoundariesSession()
    return b


def test_unavailable_adm_level_lists_available_levels(bound):
    with pytest.raises(KeyError, match=r"ADM3 n'existe pas.*Niveaux disponibles : ADM1"):
        bound.get_admin("CIV", adm=3)


def test_malformed_adm_level_lists_accepted_values(bound):
    with pytest.raises(KeyError, match=r"Niveau ADM invalide : 'region'.*'ADM0' à 'ADM5'"):
        bound.get_admin("CIV", adm="region")


def test_unknown_country_suggests_close_names(bound):
    with pytest.raises(KeyError, match=r"Pays non trouvé : 'Senegl'.*search_country.*Vouliez-vous dire"):
        bound.get_admin("Senegl", adm=1)


# --- Remote services -------------------------------------------------------

class StatusSession:
    def __init__(self, status):
        self.status = status

    def get(self, url, **kwargs):
        return FakeResponse(self.status, text="busy", url=url)


@pytest.mark.parametrize("status, advice", [(429, "Limite de requêtes"), (503, "indisponible")])
def test_geoboundaries_http_error_names_service_code_and_cache(bound, status, advice):
    bound._session = StatusSession(status)
    with pytest.raises(ServiceError, match=rf"geoBoundaries a répondu HTTP {status}.*{advice}.*cache") as exc:
        bound.get_admin("CIV", adm=1)
    assert exc.value.status_code == status


def test_unreachable_service_is_explained(bound):
    class Down:
        def get(self, url, **kwargs):
            raise requests.ConnectionError("no route")

    bound._session = Down()
    with pytest.raises(ServiceError, match="geoBoundaries est injoignable.*connexion internet.*cache"):
        bound.get_admin("CIV", adm=1)


def test_nasa_power_rate_limit(monkeypatch):
    from cartograpy.data import Climate

    clim = Climate()
    clim._session = StatusSession(429)
    with pytest.raises(ServiceError, match="NASA POWER a répondu HTTP 429.*Limite de requêtes.*cache"):
        clim.get_point(-4.0, 5.3, "2020-01-01", "2020-01-02", ["T2M"])
