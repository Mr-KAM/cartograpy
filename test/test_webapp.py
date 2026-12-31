"""Tests for cartograpy.mapper.webapp (WebApp: multi-page map applications in one HTML file)."""
import json
import re

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon

from cartograpy.mapper import WebApp
from cartograpy.mapper._markdown import to_html


@pytest.fixture
def regions():
    return gpd.GeoDataFrame(
        {"region": ["Lacs", "Savanes", "Comoé", "Abidjan"], "pop": [1.2, 1.7, 0.9, 6.3],
         "zone": ["Centre", "Nord", "Est", "Sud"], "surface": [26061.0, 40146.0, 13975.0, 2137.0]},
        geometry=[Polygon([(x, 5), (x + 1, 5), (x + 1, 6), (x, 6)]) for x in (-6, -5, -4, -3)], crs="EPSG:4326")


@pytest.fixture
def sites():
    return gpd.GeoDataFrame(
        {"nom": ["CHU", "Clinique A", "Clinique B"], "type": ["Hôpital", "Clinique", "Clinique"], "lits": [400, 20, 35]},
        geometry=[Point(-4.0, 5.3), Point(-4.02, 5.35), Point(-3.98, 5.31)], crs="EPSG:4326")


def _app_json(html):
    m = re.search(r'<script id="cp-app" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


def build(regions, sites, **kw):
    app = WebApp("Côte d'Ivoire", subtitle="Démo", langs=["fr", "en"], **kw)
    p = app.page("Carte", icon="map")
    p.map(regions, column="pop", variables=["surface", "zone"], label="region", tooltip=["pop"])
    d = app.page("Tableau de bord", icon="layout-dashboard")
    d.kpis({"Régions": 4, "Population": 10.1})
    d.chart(regions, x="region", width="two-thirds")
    d.ranking(regions, width="third")
    d.callout("Une **note**.", title="À noter", tone="tip")
    d.progress([{"label": "Lacs", "value": 30, "unit": "%"}])
    d.strip({"sites": 3})
    e = app.page("Explorer", icon="map-pinned")
    e.explorer(sites, title="nom", subtitle="type", badge="type", metrics=["type", "lits"], icon="hospital",
               badge_icons={"Hôpital": "hospital"})
    app.page("Données", icon="table").table(regions)
    app.modal("Méthode", "## Données\n- geoBoundaries")
    app.action("Méthode", icon="book-open", modal="Méthode")
    app.allow_upload()
    return app


class TestWebAppBuild:
    def test_html_and_config(self, regions, sites, tmp_path):
        app = build(regions, sites)
        out = app.save(tmp_path / "app.html")
        html = (tmp_path / "app.html").read_text(encoding="utf-8")
        assert out and html.startswith("<!DOCTYPE html>")
        cfg = _app_json(html)
        assert [p["id"] for p in cfg["pages"]] == ["carte", "tableau-de-bord", "explorer", "donnees"]
        types = [b["type"] for p in cfg["pages"] for b in p["blocks"]]
        assert types == ["map", "kpis", "chart", "ranking", "callout", "progress", "strip", "explorer", "table"]
        assert cfg["layout"] == "sidebar" and cfg["upload"] is True
        assert any(a.get("upload") for a in cfg["actions"]) and any(a.get("modal") for a in cfg["actions"])

    def test_same_data_is_one_dataset(self, regions, sites):
        cfg = build(regions, sites)._config()
        assert len(cfg["datasets"]) == 2
        ds = next(d for d in cfg["datasets"].values() if d["kind"] == "geo" and "region" in d["columns"])
        assert ds["label"] == "region" and "pop" in ds["numeric"] and "zone" in ds["categorical"]
        assert cfg["linkedMap"]

    def test_classes_precomputed_for_every_k(self, regions, sites):
        cfg = build(regions, sites)._config()
        cls = next(iter(cfg["classes"].values()))["pop"]
        assert set(cls) == {"quantiles", "equal", "jenks"} and set(cls["jenks"]) == {"3", "4", "5", "6", "7"}

    def test_categories_coloured(self, regions, sites):
        cfg = build(regions, sites)._config()
        cats = next(iter(cfg["categories"].values()))["zone"]
        assert set(cats) == {"Centre", "Nord", "Est", "Sud"}

    def test_cdn_and_inline_css(self, regions, sites):
        assert "@tailwindcss/browser@4" in build(regions, sites).to_html()
        html = build(regions, sites, css="inline").to_html()
        assert "@tailwindcss/browser" not in html and "--tw-" in html

    def test_libraries_pinned(self, regions, sites):
        html = build(regions, sites).to_html()
        for lib in ("leaflet@1.9.4", "chart.js@4.6.2", "lucide@1.90.0"):
            assert lib in html

    def test_script_close_tag_escaped(self, regions, sites):
        regions = regions.assign(region=["</script><b>x", "Savanes", "Comoé", "Abidjan"])
        html = build(regions, sites).to_html()
        assert "</script><b>x" not in html
        assert any("</script><b>x" in str(v) for d in _app_json(html)["datasets"].values() for v in d["data"]["features"])

    def test_translation_only_when_fully_known(self, regions, sites):
        app = build(regions, sites)
        app.translate({"en": {"Démo": "Demo"}})
        i18n = app._config()["i18n"]["en"]
        assert i18n["Démo"] == "Demo"
        assert i18n.get("Tableau de bord") in (None, "Dashboard")
        assert "Ajouter des data" not in json.dumps(i18n)


class TestWebAppValidation:
    def test_unknown_column(self, regions):
        app = WebApp("X")
        with pytest.raises(ValueError, match="absente"):
            app.page("A").map(regions, column="absent")

    def test_unknown_icon_suggests(self):
        with pytest.raises(ValueError, match="hospital"):
            WebApp("X").page("A", icon="hopsital")

    def test_any_lucide_icon(self):
        assert WebApp("X").page("A", icon="tractor").icon == "tractor"

    def test_bad_lang_theme_layout(self):
        for kw in ({"langs": ["xx"]}, {"theme": "neon"}, {"layout": "grid"}, {"css": "sass"}, {"palette": "zzz"}):
            with pytest.raises(ValueError):
                WebApp("X", **kw)

    def test_empty_app_and_page(self, regions):
        with pytest.raises(ValueError):
            WebApp("X").to_html()
        app = WebApp("X")
        app.page("Vide")
        with pytest.raises(ValueError):
            app.to_html()

    def test_action_needs_target(self):
        with pytest.raises(ValueError):
            WebApp("X").action("Rien")
        with pytest.raises(ValueError):
            WebApp("X").action("Fenêtre", modal="inexistante")

    def test_map_needs_geodataframe(self):
        with pytest.raises(TypeError):
            WebApp("X").page("A").map(pd.DataFrame({"a": [1]}))

    def test_k_range(self, regions):
        with pytest.raises(ValueError):
            WebApp("X").page("A").map(regions, column="pop", k=9)


class TestWebAppData:
    def test_dates_and_nan(self, tmp_path):
        g = gpd.GeoDataFrame({"n": ["a", "b"], "d": pd.to_datetime(["2024-01-01", None]), "v": [1.0, float("nan")]},
                             geometry=[Point(0, 0), Point(1, 1)], crs="EPSG:4326")
        app = WebApp("X")
        app.page("A").explorer(g, title="n")
        cfg = _app_json(app.to_html())
        props = next(iter(cfg["datasets"].values()))["data"]["features"][1]["properties"]
        assert props["d"] is None and props["v"] is None

    def test_reprojection(self, regions):
        app = WebApp("X")
        app.page("A").map(regions.to_crs(32630), column="pop")
        coords = next(iter(app._config()["datasets"].values()))["data"]["features"][0]["geometry"]["coordinates"]
        assert -7 < coords[0][0][0] < -2

    def test_large_geometries_simplified(self):
        import numpy as np
        t = np.linspace(0, 2 * np.pi, 20000)
        poly = Polygon(np.c_[np.cos(t), np.sin(t)])
        g = gpd.GeoDataFrame({"n": ["cercle"]}, geometry=[poly], crs="EPSG:4326")
        app = WebApp("X", max_mb=0.05)
        with pytest.warns(UserWarning, match="simplifiées"):
            app.page("A").map(g)

    def test_table_without_geometry(self):
        df = pd.DataFrame({"pays": ["CIV", "SEN"], "pop": [29, 18]})
        app = WebApp("X")
        app.page("A").table(df, download=["csv", "geojson"])
        blk = app.pages[0].blocks[0]
        assert blk["download"] == ["csv"]


class TestMarkdown:
    def test_basic(self):
        h = to_html("# Titre\n\nUn **gras** et un [lien](https://ex.org).\n\n- a\n- b\n\n1. un\n2. deux")
        assert "<h1>Titre</h1>" in h and "<strong>gras</strong>" in h and 'href="https://ex.org"' in h
        assert "<ul><li>a</li><li>b</li></ul>" in h and "<ol>" in h

    def test_html_escaped_and_bad_links(self):
        h = to_html("<script>x</script> [x](javascript:alert(1))")
        assert "<script>" not in h and "javascript:" not in h

    def test_code_block(self):
        assert "<pre><code>a &lt; b</code></pre>" in to_html("```\na < b\n```")


class TestWebAppThemes:
    def _app(self, regions, **kw):
        app = WebApp("X", **kw)
        app.page("A").map(regions, column="pop")
        return app

    def test_palettes_offered_by_default(self, regions):
        cfg = self._app(regions)._config()
        ids = [p["id"] for p in cfg["palettes"]]
        assert {"cartograpy", "fuchsia", "ocean", "foret", "savane"} <= set(ids)
        assert cfg["palette"] == "fuchsia"
        assert not WebApp.palettes().empty

    def test_palette_choice_and_restriction(self, regions):
        app = self._app(regions, palette="ocean", palettes=["ocean", "foret"], theme="light")
        html = app.to_html()
        assert 'data-cp-palette="ocean"' in html and '[data-cp-palette="foret"]' in html
        assert '[data-cp-palette="savane"]' not in html
        assert self._app(regions, palettes=False)._config()["palettes"] == []

    def test_unknown_palette(self):
        with pytest.raises(ValueError, match="palette"):
            WebApp("X", palette="arc-en-ciel")
        with pytest.raises(ValueError, match="palettes"):
            WebApp("X", palettes=["ocean", "zzz"])

    def test_custom_colours_make_custom_palette(self, regions):
        app = self._app(regions, primary="#123456")
        cfg = app._config()
        assert cfg["palette"] == "custom" and cfg["palettes"][0]["primary"] == "#123456"
        assert "--cp-primary: #123456" in app.stylesheet()

    def test_tiles_follow_mode_unless_given(self, regions):
        assert self._app(regions)._config()["tilesSwap"]
        assert self._app(regions, tiles="esri-imagery")._config()["tilesSwap"] is None

    def test_css_file_written_next_to_page(self, regions, tmp_path):
        app = self._app(regions, css="file")
        app.save(tmp_path / "app.html")
        html = (tmp_path / "app.html").read_text(encoding="utf-8")
        css = (tmp_path / "app.css").read_text(encoding="utf-8")
        assert '<link rel="stylesheet" href="app.css">' in html and "--cp-primary" not in html.split("<script")[0]
        assert css.startswith("/* ====") and "1. Variables" in css and "--tw-" in css

    def test_export_and_reuse_css(self, regions, tmp_path):
        path = self._app(regions).export_css(tmp_path / "theme.css")
        edited = tmp_path / "mon-theme.css"
        edited.write_text(".cp-btn-primary { border-radius: 4px; }", encoding="utf-8")
        assert "1. Variables" in open(path, encoding="utf-8").read()
        html = self._app(regions, custom_css=str(edited)).to_html()
        assert "border-radius: 4px" in html and "4. Vos styles" in html
        assert "h1 { color: red }" in self._app(regions, custom_css="h1 { color: red }").to_html()
        with pytest.raises(FileNotFoundError):
            self._app(regions, custom_css="absent.css").to_html()
