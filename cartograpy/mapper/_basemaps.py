"""Basemaps for WebMap and WebApp.

CARTO's raster basemaps now need a free API key (without one, every tile carries an
"API key required" watermark) and Stamen's styles are served by Stadia with a key too.
The catalogue below defaults to providers that need no key; CARTO stays available with
``carto_key=`` or the ``CARTO_API_KEY`` environment variable.
"""
from __future__ import annotations

import os
import warnings
from typing import Optional

OSM_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"

BASEMAPS = {
    "osm": {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "attr": OSM_ATTR, "max_zoom": 19,
            "label": "OpenStreetMap"},
    "opentopomap": {"url": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", "max_zoom": 17,
                    "attr": OSM_ATTR + ', SRTM | &copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)',
                    "label": "OpenTopoMap"},
    "esri-imagery": {"url": ESRI.format("World_Imagery"), "max_zoom": 19, "label": "Esri World Imagery",
                     "attr": "Tiles &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community"},
    "esri-topo": {"url": ESRI.format("World_Topo_Map"), "max_zoom": 19, "label": "Esri World Topo",
                  "attr": "Tiles &copy; Esri and contributors"},
    "esri-gray": {"url": ESRI.format("Canvas/World_Light_Gray_Base"), "max_zoom": 16, "label": "Esri Light Gray",
                  "attr": "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors"},
    "esri-dark": {"url": ESRI.format("Canvas/World_Dark_Gray_Base"), "max_zoom": 16, "label": "Esri Dark Gray",
                  "attr": "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors"},
    "esri-street": {"url": ESRI.format("World_Street_Map"), "max_zoom": 19, "label": "Esri World Street",
                    "attr": "Tiles &copy; Esri and contributors"},
}
CARTO_STYLES = {"carto-positron": "light_all", "carto-dark": "dark_all", "carto-voyager": "voyager"}
CARTO_ATTR = OSM_ATTR + ' &copy; <a href="https://carto.com/attributions">CARTO</a>'

# vector styles for the lonboard engine (MapLibre), free and without key
OPENFREEMAP = {"positron": "https://tiles.openfreemap.org/styles/positron",
               "liberty": "https://tiles.openfreemap.org/styles/liberty",
               "bright": "https://tiles.openfreemap.org/styles/bright"}

ALIASES = {
    "openstreetmap": "osm", "osm": "osm", "opentopomap": "opentopomap", "topo": "opentopomap",
    "satellite": "esri-imagery", "imagery": "esri-imagery", "esri": "esri-imagery", "esriworldimagery": "esri-imagery",
    "esriworldtopomap": "esri-topo", "gray": "esri-gray", "grey": "esri-gray", "light": "esri-gray",
    "darkgray": "esri-dark", "darkgrey": "esri-dark", "night": "esri-dark",
    "cartodbpositron": "carto-positron", "cartodb positron": "carto-positron", "positron": "carto-positron",
    "cartodbdarkmatter": "carto-dark", "darkmatter": "carto-dark", "dark": "carto-dark",
    "cartodbvoyager": "carto-voyager", "voyager": "carto-voyager",
}


def _key(name: str) -> str:
    k = str(name).strip().lower()
    return ALIASES.get(k, ALIASES.get(k.replace(" ", "").replace("_", "").replace("-", ""), k))


def resolve(name: str, carto_key: Optional[str] = None) -> Optional[dict]:
    """Tile layer for a basemap name: ``{"url", "attr", "max_zoom", "label"}``.

    Returns ``None`` for a name outside the catalogue (a raw XYZ URL, or a name left to
    folium). Stamen names fall back on OpenTopoMap, with a warning.
    """
    if str(name).lower().startswith(("http://", "https://")):
        return None
    k = _key(name)
    if k.startswith("stamen"):
        warnings.warn("Les fonds Stamen sont servis par Stadia Maps avec une clé API : "
                      "OpenTopoMap est utilisé à la place.", UserWarning, stacklevel=3)
        k = "opentopomap"
    if k in CARTO_STYLES:
        key = carto_key or os.environ.get("CARTO_API_KEY")
        if not key:
            warnings.warn("Les fonds CARTO exigent maintenant une clé API gratuite (carto.com/basemaps/apikey) : "
                          "sans clé, les tuiles portent un filigrane « API key required ». Passez carto_key=... "
                          "ou définissez CARTO_API_KEY, ou choisissez un fond sans clé : "
                          + ", ".join(BASEMAPS), UserWarning, stacklevel=3)
        style = CARTO_STYLES[k]
        url = f"https://basemaps.cartocdn.com/rastertiles/{style}/{{z}}/{{x}}/{{y}}{{r}}.png"
        return {"url": url + (f"?key={key}" if key else ""), "attr": CARTO_ATTR, "max_zoom": 20,
                "label": "CARTO " + style.replace("_all", "").replace("light", "Positron").title()}
    return BASEMAPS.get(k)


def lonboard_style(name: str, carto_key: Optional[str] = None) -> str:
    """MapLibre style URL for the lonboard engine."""
    k = str(name).strip().lower().replace(" ", "")
    if k.startswith(("http://", "https://")):
        return name
    if k in OPENFREEMAP:
        return OPENFREEMAP[k]
    carto = {"carto-positron": "positron", "carto-dark": "dark-matter", "carto-voyager": "voyager",
             "darkmatter": "dark-matter", "dark": "dark-matter", "voyager": "voyager"}.get(_key(name) if k != "positron" else "")
    if carto:
        key = carto_key or os.environ.get("CARTO_API_KEY")
        if not key:
            warnings.warn("Les styles CARTO exigent une clé API (carto_key=... ou CARTO_API_KEY) : "
                          "OpenFreeMap Positron est utilisé à la place.", UserWarning, stacklevel=3)
            return OPENFREEMAP["positron"]
        return f"https://basemaps.cartocdn.com/gl/{carto}-gl-style/style.json?key={key}"
    raise ValueError(f"Style {name!r} inconnu pour lonboard : choisissez parmi {', '.join(OPENFREEMAP)} "
                     "(OpenFreeMap, sans clé), une URL de style MapLibre, ou un style CARTO avec carto_key.")
