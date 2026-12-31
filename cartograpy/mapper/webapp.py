"""cartograpy.mapper.webapp — interactive map applications in one HTML file.

``WebApp`` builds a small web application around your data: a navigation bar,
several pages, maps whose classes the reader can change, an explorer (a list of
cards, a detail panel and a map), linked charts, key figures, a searchable table
with downloads, windows (modals), a language switch, a dark theme and a button
that adds the reader's own GeoJSON or CSV files to the maps.

The page is styled with Tailwind CSS and uses Leaflet and Chart.js, all loaded
from a CDN (or, with ``css="inline"``, a stylesheet compiled ahead of time).
Everything happens in the browser: no server is needed, and the file can be
shared, hosted on GitHub Pages or opened offline once the libraries are cached.

Example
-------
>>> from cartograpy.mapper import WebApp
>>> app = WebApp("Côte d'Ivoire", subtitle="Découpage administratif", langs=["fr", "en"])
>>> carte = app.page("Carte", icon="map")
>>> carte.map(regions, column="sous_prefectures", variables=["surface_km2"], label="region")
>>> tdb = app.page("Tableau de bord", icon="chart")
>>> tdb.kpis({"Régions": 14, "Sous-préfectures": 510})
>>> tdb.chart(regions, x="region", width="two-thirds")
>>> tdb.ranking(regions, width="third")
>>> app.page("Données", icon="table").table(regions)
>>> app.allow_upload()
>>> app.save("application.html")
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import warnings
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import numpy as np
import pandas as pd

from . import _basemaps
from ._classify import NO_DATA, category_colors, class_breaks, colors
from ._markdown import to_html as markdown_to_html

TEMPLATES = Path(__file__).parent / "templates"
TAILWIND_CDN = "https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5"
WIDTHS = ("full", "half", "third", "two-thirds", "quarter")
SCHEMES = ("quantiles", "equal", "jenks")
LANG_NAMES = ("fr", "en", "es", "pt", "ar")

ICONS = {
    "map": '<path d="M9 20l-5.5-2.5V4L9 6.5m0 13.5l6-2.5m-6 2.5V6.5m6 11l5.5 2.5V6.5L15 4m0 13.5V4M9 6.5L15 4"/>',
    "chart": '<path d="M4 20V10m6 10V4m6 16v-7m4 7H2"/>',
    "pie": '<path d="M12 3v9h9A9 9 0 1112 3z"/><path d="M15 3.5A9 9 0 0120.5 9H15z"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
    "home": '<path d="M4 11l8-7 8 7v9a1 1 0 01-1 1h-5v-6h-4v6H5a1 1 0 01-1-1z"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/>',
    "upload": '<path d="M12 16V4m0 0l-4 4m4-4l4 4M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2"/>',
    "download": '<path d="M12 4v12m0 0l-4-4m4 4l4-4M4 18v1a1 1 0 001 1h14a1 1 0 001-1v-1"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4l1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "expand": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0113 0M16 4.5a3.5 3.5 0 010 7M21.5 20a6.5 6.5 0 00-4-6"/>',
    "building": '<path d="M4 21V5l8-2v18M12 7l8 3v11M8 8h.01M8 12h.01M8 16h.01M16 13h.01M16 17h.01M2 21h20"/>',
    "leaf": '<path d="M5 19c0-8 5-14 15-15-1 10-7 15-15 15z"/><path d="M5 19l8-8"/>',
    "water": '<path d="M12 3s6 6.5 6 11a6 6 0 01-12 0c0-4.5 6-11 6-11z"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 010 18M12 3a14 14 0 000 18"/>',
    "pin": '<path d="M12 21s7-6.2 7-12a7 7 0 10-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="9" r="2.5"/>',
    "box": '<path d="M21 8l-9-5-9 5v8l9 5 9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
    "truck": '<path d="M3 6h11v10H3zM14 9h4l3 3v4h-7"/><circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
    "health": '<path d="M12 21s-8-4.8-8-11a4.5 4.5 0 018-2.8A4.5 4.5 0 0120 10c0 6.2-8 11-8 11z"/><path d="M12 9v5m-2.5-2.5h5"/>',
    "school": '<path d="M2 9l10-5 10 5-10 5-10-5z"/><path d="M6 11v5c3 2.5 9 2.5 12 0v-5"/>',
    "shop": '<path d="M4 9l1.5-5h13L20 9M4 9h16v11H4zM9 20v-6h6v6"/>',
    "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4m8-4v4"/>',
    "book": '<path d="M4 4h6a3 3 0 013 3v13a2.5 2.5 0 00-2.5-2.5H4zM20 4h-6a3 3 0 00-3 3v13a2.5 2.5 0 012.5-2.5H20z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "alert": '<path d="M12 3l10 18H2z"/><path d="M12 10v4m0 3h.01"/>',
    "tree": '<path d="M12 3l6 8h-3l4 6H5l4-6H6z"/><path d="M12 17v4"/>',
    "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
}

UI = {
    "fr": {"custom": "Personnalisé", "appearance": "Apparence", "mode": "Mode", "light": "Clair", "dark": "Sombre", "auto": "Auto", "palette": "Couleurs", "addData": "Ajouter des données", "theme": "Thème clair ou sombre", "variable": "Variable", "classes": "Classes",
           "quantiles": "Quantiles", "equal": "Égales", "jenks": "Jenks", "nclasses": "Nombre de classes",
           "goto": "Aller à", "searchPh": "Rechercher…", "layers": "Couches", "clickBar": "Cliquez pour voir le détail",
           "ranking": "Classement", "table": "Tableau", "filterPh": "Filtrer…", "rows": "lignes", "empty": "Aucun résultat",
           "close": "Fermer", "zoom": "Voir sur la carte", "mean": "Moyenne", "drop": "Déposez un fichier ou cliquez pour choisir",
           "addHelp": "GeoJSON, ou CSV avec des colonnes lat et lon. Le fichier est ajouté aux cartes dans votre navigateur, sans envoi à un serveur.",
           "layerName": "Nom de la couche", "added": "Couche ajoutée :", "badFile": "Fichier illisible : GeoJSON, ou CSV avec lat et lon.",
           "details": "Détails", "all": "Tout", "results": "résultats", "selectHint": "Choisissez un élément dans la liste ou sur la carte.",
           "sort": "Trier", "made": "Réalisé avec"},
    "en": {"custom": "Custom", "appearance": "Appearance", "mode": "Mode", "light": "Light", "dark": "Dark", "auto": "Auto", "palette": "Colours", "addData": "Add data", "theme": "Light or dark theme", "variable": "Variable", "classes": "Classes",
           "quantiles": "Quantiles", "equal": "Equal", "jenks": "Jenks", "nclasses": "Number of classes",
           "goto": "Go to", "searchPh": "Search…", "layers": "Layers", "clickBar": "Click to see the details",
           "ranking": "Ranking", "table": "Table", "filterPh": "Filter…", "rows": "rows", "empty": "No result",
           "close": "Close", "zoom": "Show on the map", "mean": "Mean", "drop": "Drop a file or click to choose",
           "addHelp": "GeoJSON, or CSV with lat and lon columns. The file is added to the maps in your browser; nothing is sent to a server.",
           "layerName": "Layer name", "added": "Layer added:", "badFile": "Unreadable file: GeoJSON, or CSV with lat and lon.",
           "details": "Details", "all": "All", "results": "results", "selectHint": "Pick an item in the list or on the map.",
           "sort": "Sort", "made": "Made with"},
    "es": {"custom": "Personalizado", "appearance": "Apariencia", "mode": "Modo", "light": "Claro", "dark": "Oscuro", "auto": "Auto", "palette": "Colores", "addData": "Añadir datos", "theme": "Tema claro u oscuro", "variable": "Variable", "classes": "Clases",
           "quantiles": "Cuantiles", "equal": "Iguales", "jenks": "Jenks", "nclasses": "Número de clases",
           "goto": "Ir a", "searchPh": "Buscar…", "layers": "Capas", "clickBar": "Haga clic para ver el detalle",
           "ranking": "Clasificación", "table": "Tabla", "filterPh": "Filtrar…", "rows": "filas", "empty": "Sin resultados",
           "close": "Cerrar", "zoom": "Ver en el mapa", "mean": "Media", "drop": "Suelte un archivo o haga clic para elegir",
           "addHelp": "GeoJSON, o CSV con columnas lat y lon. El archivo se añade a los mapas en su navegador, sin enviarse a un servidor.",
           "layerName": "Nombre de la capa", "added": "Capa añadida:", "badFile": "Archivo ilegible: GeoJSON, o CSV con lat y lon.",
           "details": "Detalles", "all": "Todo", "results": "resultados", "selectHint": "Elija un elemento en la lista o en el mapa.",
           "sort": "Ordenar", "made": "Hecho con"},
    "pt": {"custom": "Personalizado", "appearance": "Aparência", "mode": "Modo", "light": "Claro", "dark": "Escuro", "auto": "Auto", "palette": "Cores", "addData": "Adicionar dados", "theme": "Tema claro ou escuro", "variable": "Variável", "classes": "Classes",
           "quantiles": "Quantis", "equal": "Iguais", "jenks": "Jenks", "nclasses": "Número de classes",
           "goto": "Ir para", "searchPh": "Procurar…", "layers": "Camadas", "clickBar": "Clique para ver o detalhe",
           "ranking": "Classificação", "table": "Tabela", "filterPh": "Filtrar…", "rows": "linhas", "empty": "Nenhum resultado",
           "close": "Fechar", "zoom": "Ver no mapa", "mean": "Média", "drop": "Largue um ficheiro ou clique para escolher",
           "addHelp": "GeoJSON, ou CSV com colunas lat e lon. O ficheiro é adicionado aos mapas no seu navegador, sem envio a um servidor.",
           "layerName": "Nome da camada", "added": "Camada adicionada:", "badFile": "Ficheiro ilegível: GeoJSON, ou CSV com lat e lon.",
           "details": "Detalhes", "all": "Tudo", "results": "resultados", "selectHint": "Escolha um elemento na lista ou no mapa.",
           "sort": "Ordenar", "made": "Feito com"},
    "ar": {"custom": "مخصص", "appearance": "المظهر", "mode": "الوضع", "light": "فاتح", "dark": "داكن", "auto": "تلقائي", "palette": "الألوان", "addData": "إضافة بيانات", "theme": "سمة فاتحة أو داكنة", "variable": "المتغير", "classes": "الفئات",
           "quantiles": "الشرائح", "equal": "متساوية", "jenks": "جينكس", "nclasses": "عدد الفئات",
           "goto": "انتقل إلى", "searchPh": "بحث…", "layers": "الطبقات", "clickBar": "انقر لعرض التفاصيل",
           "ranking": "الترتيب", "table": "جدول", "filterPh": "تصفية…", "rows": "صفوف", "empty": "لا توجد نتائج",
           "close": "إغلاق", "zoom": "عرض على الخريطة", "mean": "المتوسط", "drop": "أفلت ملفًا أو انقر للاختيار",
           "addHelp": "GeoJSON أو CSV بأعمدة lat و lon. يُضاف الملف إلى الخرائط في متصفحك دون إرساله إلى خادم.",
           "layerName": "اسم الطبقة", "added": "تمت إضافة الطبقة:", "badFile": "ملف غير مقروء: GeoJSON أو CSV مع lat و lon.",
           "details": "التفاصيل", "all": "الكل", "results": "نتائج", "selectHint": "اختر عنصرًا من القائمة أو من الخريطة.",
           "sort": "ترتيب", "made": "أُنجز باستخدام"},
}

THEMES = {
    "dark": {"palette": "fuchsia", "tiles": "esri-dark"},
    "light": {"palette": "cartograpy", "tiles": "osm"},
    "auto": {"palette": "cartograpy", "tiles": "osm"},
}

#: Grey ramps (Tailwind v4 values) that a palette can put in place of zinc.
GREYS = {
    "slate": ["98.4% 0.003 247.858", "96.8% 0.007 247.896", "92.9% 0.013 255.508", "86.9% 0.022 252.894",
              "70.4% 0.04 256.788", "55.4% 0.046 257.417", "44.6% 0.043 257.281", "37.2% 0.044 257.287",
              "27.9% 0.041 260.031", "20.8% 0.042 265.755", "12.9% 0.042 264.695"],
    "stone": ["98.5% 0.001 106.423", "97% 0.001 106.424", "92.3% 0.003 48.717", "86.9% 0.005 56.366",
              "70.9% 0.01 56.259", "55.3% 0.013 58.071", "44.4% 0.011 73.639", "37.4% 0.01 67.558",
              "26.8% 0.007 34.298", "21.6% 0.006 56.043", "14.7% 0.004 49.25"],
    "neutral": ["98.5% 0 0", "97% 0 0", "92.2% 0 0", "87% 0 0", "70.8% 0 0", "55.6% 0 0", "43.9% 0 0",
                "37.1% 0 0", "26.9% 0 0", "20.5% 0 0", "14.5% 0 0"],
}
_GREY_STEPS = (50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950)

#: Colour palettes the reader can choose from (button « Apparence »).
PALETTES: dict[str, dict] = {
    "cartograpy": {"primary": "#4562B2", "accent": "#3A9A47", "grey": "zinc",
                   "label": {"fr": "cartograpy", "en": "cartograpy", "es": "cartograpy", "pt": "cartograpy", "ar": "cartograpy"}},
    "fuchsia": {"primary": "#d946ef", "accent": "#4ade80", "grey": "zinc",
                "label": {"fr": "Fuchsia", "en": "Fuchsia", "es": "Fucsia", "pt": "Fúcsia", "ar": "فوشيا"}},
    "ocean": {"primary": "#0284c7", "accent": "#f59e0b", "grey": "slate",
              "label": {"fr": "Océan", "en": "Ocean", "es": "Océano", "pt": "Oceano", "ar": "محيط"}},
    "foret": {"primary": "#15803d", "accent": "#ca8a04", "grey": "stone",
              "label": {"fr": "Forêt", "en": "Forest", "es": "Bosque", "pt": "Floresta", "ar": "غابة"}},
    "savane": {"primary": "#ea580c", "accent": "#0d9488", "grey": "stone",
               "label": {"fr": "Savane", "en": "Savanna", "es": "Sabana", "pt": "Savana", "ar": "سافانا"}},
    "nuit": {"primary": "#6366f1", "accent": "#22d3ee", "grey": "slate",
             "label": {"fr": "Nuit", "en": "Night", "es": "Noche", "pt": "Noite", "ar": "ليل"}},
    "corail": {"primary": "#e11d48", "accent": "#0ea5e9", "grey": "neutral",
               "label": {"fr": "Corail", "en": "Coral", "es": "Coral", "pt": "Coral", "ar": "مرجان"}},
    "graphite": {"primary": "#52525b", "accent": "#a1a1aa", "grey": "neutral",
                 "label": {"fr": "Graphite", "en": "Graphite", "es": "Grafito", "pt": "Grafite", "ar": "غرافيت"}},
}


def palette_css(names) -> str:
    """CSS of the given palettes, one ``[data-cp-palette]`` block each."""
    out = []
    for name in names:
        p = PALETTES[name]
        rules = [f"--cp-primary: {p['primary']};", f"--cp-accent: {p['accent']};"]
        if p.get("grey", "zinc") != "zinc":
            rules += [f"--color-zinc-{step}: oklch({v});" for step, v in zip(_GREY_STEPS, GREYS[p["grey"]])]
        body = "\n  ".join(rules)
        out.append(f'/* {p["label"]["fr"]} */\n[data-cp-palette="{name}"] {{\n  {body}\n}}')
    return "\n".join(out)


_LUCIDE = None


def lucide_icons():
    """Names of the Lucide icons usable anywhere an ``icon`` is asked (lucide.dev/icons)."""
    global _LUCIDE
    if _LUCIDE is None:
        f = TEMPLATES / "lucide-icons.txt"
        _LUCIDE = frozenset(f.read_text().split()) if f.exists() else frozenset()
    return _LUCIDE


def _check_icon(name):
    if name is None or name in ICONS:
        return name
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        raise ValueError(f"icône {name!r} : donnez un nom Lucide en minuscules avec tirets, ex. 'map-pin'")
    known = lucide_icons()
    if known and name not in known:
        import difflib
        near = difflib.get_close_matches(name, sorted(known | set(ICONS)), n=4)
        raise ValueError(f"icône {name!r} inconnue" + (f" ; voulez-vous dire {', '.join(near)} ?" if near else
                         " ; liste sur https://lucide.dev/icons"))
    return name


def _slug(text: str, taken: Iterable[str]) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", re.sub(r"[̀-ͯ]", "",
                                              __import__("unicodedata").normalize("NFD", str(text).lower()))).strip("-")
    s = s or "page"
    if s in ("settings", "sidebar", "customize", "upgrade", "downloads") or s.startswith("comment"):
        s = "p-" + s
    base, i = s, 2
    while s in taken:
        s, i = f"{base}-{i}", i + 1
    return s


def _jsonable(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.strftime("%Y-%m-%d") if not pd.isna(value) else None
    if value is pd.NaT:
        return None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _round_coords(obj, nd=6):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(c), nd) for c in obj]
        return [_round_coords(o, nd) for o in obj]
    return obj


class _Dataset:
    def __init__(self, ident, data, key=None, label=None, aliases=None, name=None, max_mb=5.0):
        self.id, self.name, self.source = ident, name or ident, data
        self.aliases = dict(aliases or {})
        geo = isinstance(data, gpd.GeoDataFrame)
        if not geo and not isinstance(data, pd.DataFrame):
            data = pd.DataFrame(data)
        df = data.copy()
        if geo:
            df = df.to_crs(4326) if df.crs and df.crs.to_epsg() != 4326 else df
            df = df[~df.geometry.isna() & ~df.geometry.is_empty]
        attrs = [c for c in df.columns if not (geo and c == df.geometry.name)]
        for c in attrs:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d")
        if key is None:
            key = next((c for c in attrs if df[c].dtype == object and df[c].is_unique and df[c].notna().all()), None)
        if key is None:
            key = "__id"
            df[key] = range(len(df))
        elif key not in df.columns:
            raise ValueError(f"Colonne clé {key!r} absente ; colonnes : {', '.join(map(str, attrs))}")
        if label is not None and label not in df.columns:
            raise ValueError(f"Colonne {label!r} absente ; colonnes : {', '.join(map(str, attrs))}")
        self.key, self.label = key, label or key
        self.columns = [c for c in attrs if c != "__id"]
        self.numeric = [c for c in self.columns if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]
        self.categorical = [c for c in self.columns if c not in self.numeric]
        self.kind = "geo" if geo else "table"
        self.df = df
        if geo:
            self.payload = self._geojson(df, max_mb)
        else:
            self.payload = [{c: _jsonable(v) for c, v in r.items()} for r in df[self.columns + ([key] if key == "__id" else [])].to_dict("records")]

    def _geojson(self, df, max_mb):
        props = self.columns + (["__id"] if self.key == "__id" else [])

        def build(frame):
            feats = []
            for rec, geom in zip(frame[props].to_dict("records"), frame.geometry):
                g = geom.__geo_interface__
                feats.append({"type": "Feature", "properties": {c: _jsonable(v) for c, v in rec.items()},
                              "geometry": {"type": g["type"], "coordinates": _round_coords(g["coordinates"])}})
            return {"type": "FeatureCollection", "features": feats}

        gj = build(df)
        size = len(json.dumps(gj)) / 1e6
        if size > max_mb and not set(df.geometry.geom_type) <= {"Point", "MultiPoint"}:
            tol = 0.0002
            while size > max_mb and tol < 0.05:
                simple = df.copy()
                simple["geometry"] = df.geometry.simplify(tol, preserve_topology=True)
                gj = build(simple)
                size = len(json.dumps(gj)) / 1e6
                tol *= 2
            warnings.warn(f"Les géométries de {self.name!r} ont été simplifiées (tolérance {tol / 2:.4f}°) pour que "
                          f"la page reste légère ({size:.1f} Mo). Passez max_mb=... pour changer ce seuil.",
                          UserWarning, stacklevel=4)
        return gj

    def check(self, *cols):
        for c in cols:
            if c is not None and c not in self.columns:
                raise ValueError(f"Colonne {c!r} absente de {self.name!r} ; colonnes : {', '.join(map(str, self.columns))}")


class Page:
    """One page of a WebApp: add blocks to it with its methods, top to bottom."""

    def __init__(self, app, ident, title, icon=None, intro=None):
        self.app, self.id, self.title, self.icon, self.intro = app, ident, title, icon, intro
        self.blocks = []

    # -------------------------------------------------------------- helpers
    def _add(self, block, width):
        if width not in WIDTHS:
            raise ValueError(f"width doit être parmi {WIDTHS}")
        block["id"] = f"b{len(self.app._blocks) + 1}"
        block["width"] = width
        self.blocks.append(block)
        self.app._blocks.append(block)
        return self

    def _ds(self, data, key=None, label=None, aliases=None, name=None):
        return self.app._dataset(data, key=key, label=label, aliases=aliases, name=name)

    # -------------------------------------------------------------- blocks
    def map(self, data, column=None, variables=None, scheme="quantiles", schemes=SCHEMES, k=5, cmap="Blues",
            tooltip=None, popup=None, on_click="modal", key=None, label=None, aliases=None, name=None,
            height="70vh", sidebar=True, search=True, legend=True, title=None, fill_opacity=0.8, radius=7,
            width="full"):
        """
        A choropleth (or point) map. The reader can switch between ``variables``,
        class schemes and the number of classes in a side panel.

        Parameters
        ----------
        data : GeoDataFrame
        column : str, optional
            Variable shown first (numeric for classes, text for categories).
        variables : list of str, optional
            Other variables the reader can pick.
        scheme : "quantiles", "equal" or "jenks"; ``schemes`` lists the choices offered.
        k : int
            Number of classes (3 to 7, adjustable by the reader).
        cmap : str
            matplotlib/ColorBrewer colormap ("Blues", "YlOrRd", "viridis"...).
        tooltip, popup : list of str, optional
            Columns shown on hover, and in the window opened by a click.
        on_click : "modal", "zoom" or None
            What a click on a feature (or on a bar, a row of the table) does.
        key, label : str, optional
            Column that identifies a row, and the one used as its name.
        aliases : dict, optional
            Readable names of the columns, e.g. ``{"pop": "Population"}``.
        """
        if not isinstance(data, gpd.GeoDataFrame):
            raise TypeError("map() attend un GeoDataFrame")
        ds = self._ds(data, key, label, aliases, name)
        variables = list(dict.fromkeys(([column] if column else []) + list(variables or [])))
        if not variables:
            variables = ds.numeric[:1] or ds.categorical[:1]
        ds.check(*variables, *(tooltip or []), *(popup or []))
        column = variables[0] if variables else None
        if k < 3 or k > 7:
            raise ValueError("k doit être entre 3 et 7")
        schemes = [s for s in schemes if s in SCHEMES] or ["quantiles"]
        if scheme not in schemes:
            schemes = [scheme] + schemes
        block = {"type": "map", "dataset": ds.id, "column": column, "variables": variables, "scheme": scheme,
                 "schemes": schemes if any(v in ds.numeric for v in variables) else [], "k": int(k), "cmap": cmap,
                 "tooltip": list(tooltip or []), "popup_columns": list(popup or []), "on_click": on_click,
                 "name": name or ds.name, "height": height, "sidebar": sidebar, "search": search, "legend": legend,
                 "title": title, "fill_opacity": fill_opacity, "radius": radius}
        self.app._use_palette(cmap)
        for v in variables:
            self.app._need_classes(ds, v, schemes)
            if v in ds.categorical:
                self.app._need_categories(ds, v, None)
        self.app._texts.update(filter(None, [title, name]))
        return self._add(block, width)

    def explorer(self, data, title=None, subtitle=None, badge=None, badge_colors=None, metrics=None, details=None,
                 icon="pin", lines=None, key=None, label=None, aliases=None, name=None, height="calc(100vh - 130px)",
                 search=True, sort=None, color=None, popup=None, badge_icons=None, units=None, width="full"):
        """
        An explorer: a list of cards beside a detail panel and a map, as in delivery
        and store-locator apps. Clicking a card, or a marker, selects the item: the
        map flies to it and shows a floating card.

        Parameters
        ----------
        data : GeoDataFrame
            Points (drawn as round markers with ``icon``), lines or polygons.
        title : str
            Column used as the card title (defaults to ``label`` or the key).
        subtitle : str or list of str, optional
            One or two columns shown under the title.
        badge : str, optional
            Text column shown as a coloured status pill; ``badge_colors`` maps its
            values to colours, e.g. ``{"Livré": "#4ade80", "En retard": "#f97316"}``.
        metrics : list of str, optional
            Up to two columns shown at the bottom of each card.
        details : list of str, optional
            Columns of the detail panel (all columns by default).
        icon : str
            Marker icon: "pin", "box", "truck", "health", "school", "shop", "tree", "water"...
        lines : GeoDataFrame, optional
            Routes or networks drawn under the markers, as glowing lines.
        sort : list of str, optional
            Columns the reader can sort the list by.
        popup : list of str, optional
            Up to two columns shown in the floating card on the map.
        badge_icons : dict, optional
            Icon of each badge value, e.g. ``{"Livré": "circle-check", "En route": "truck"}``.
        units : dict, optional
            Unit written after a metric, e.g. ``{"poids": "kg"}``.
        icon : any Lucide icon name (https://lucide.dev/icons) or a built-in one.
        """
        if not isinstance(data, gpd.GeoDataFrame):
            raise TypeError("explorer() attend un GeoDataFrame")
        ds = self._ds(data, key, label or title, aliases, name)
        title = title or ds.label
        subtitle = [subtitle] if isinstance(subtitle, str) else list(subtitle or [])
        metrics = list(metrics or [])[:2]
        details = list(details or [c for c in ds.columns if c not in (title,)])
        popup = list(popup or (metrics or subtitle))[:2]
        sort = list(sort or [])
        ds.check(title, badge, *subtitle, *metrics, *details, *popup, *sort)
        _check_icon(icon)
        for ic in (badge_icons or {}).values():
            _check_icon(ic)
        line_id = None
        if lines is not None:
            line_id = self._ds(lines, name=f"{ds.name} – lignes" if name else None).id
        badges = {}
        if badge:
            badges = category_colors(ds.df[badge].tolist(), badge_colors or ["#facc15", "#d946ef", "#4ade80", "#38bdf8",
                                                                             "#fb923c", "#f87171", "#a78bfa"])
        self.app._texts.update(str(v) for v in badges)
        block = {"type": "explorer", "dataset": ds.id, "title_col": title, "subtitle": subtitle[:2], "badge": badge,
                 "badges": badges, "badge_icons": {str(k): v for k, v in (badge_icons or {}).items()},
                 "units": dict(units or {}), "metrics": metrics, "details": details, "icon": icon, "lines": line_id,
                 "height": height, "search": search, "sort": sort, "color": color, "popup": popup,
                 "name": name or ds.name}
        self.app._texts.update(filter(None, [name, *(units or {}).values()]))
        return self._add(block, width)

    def callout(self, text, title=None, tone="info", icon=None, width="full"):
        """A coloured note: ``tone`` "info", "success", "warning", "danger" or "tip"; text in Markdown."""
        if tone not in ("info", "success", "warning", "danger", "tip"):
            raise ValueError("tone doit être info, success, warning, danger ou tip")
        _check_icon(icon)
        texts = text if isinstance(text, dict) else {self.app.lang: text}
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "callout", "tone": tone, "title": title, "icon": icon,
                          "html": {lang: markdown_to_html(t) for lang, t in texts.items()}}, width)

    def progress(self, items, title=None, width="full"):
        """Progress bars: list of dicts with ``label``, ``value``, optional ``max`` (100), ``unit``, ``color``, ``icon``."""
        out = []
        for it in items:
            it = dict(it)
            if "label" not in it or "value" not in it:
                raise ValueError("chaque barre a besoin de label et value")
            _check_icon(it.get("icon"))
            it["value"] = _jsonable(it["value"])
            out.append(it)
            self.app._texts.update(str(it[k]) for k in ("label", "unit") if it.get(k))
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "progress", "items": out, "title": title}, width)

    def strip(self, items, width="full"):
        """A line of figures, such as « 30 camions • 10 tournées • 531 commandes ».

        ``items``: ``{"camions": 30, ...}`` or a list of dicts with ``label``, ``value``, ``icon``."""
        if isinstance(items, dict):
            items = [{"label": k, "value": v} for k, v in items.items()]
        out = []
        for it in items:
            it = dict(it)
            _check_icon(it.get("icon"))
            it["value"] = _jsonable(it["value"])
            out.append(it)
            self.app._texts.add(str(it["label"]))
        return self._add({"type": "strip", "items": out}, width)

    def kpis(self, items, width="full"):
        """
        Key figures as cards.

        ``items``: ``{"Population": 29_389_150, ...}``, or a list of dicts with
        ``label``, ``value`` and optionally ``unit``, ``icon``, ``delta``, ``delta_unit``, ``hint``.
        """
        if isinstance(items, dict):
            items = [{"label": k, "value": v} for k, v in items.items()]
        out = []
        for it in items:
            it = dict(it) if isinstance(it, dict) else {"label": it[0], "value": it[1]}
            if "label" not in it or "value" not in it:
                raise ValueError("chaque chiffre clé a besoin de label et value")
            it["value"] = _jsonable(it["value"])
            _check_icon(it.get("icon"))
            self.app._texts.update(str(it[k]) for k in ("label", "unit", "hint", "delta_unit") if it.get(k))
            if isinstance(it["value"], str):
                self.app._texts.add(it["value"])
            out.append(it)
        return self._add({"type": "kpis", "items": out}, width)

    def chart(self, data, y=None, x=None, kind="bar", title=None, linked=True, sort=None, top=None,
              horizontal=None, color=None, cmap=None, height="360px", key=None, label=None, aliases=None,
              name=None, width="full"):
        """
        A Chart.js chart: ``kind`` "bar", "line", "pie", "doughnut" or "scatter".

        Without ``y``, the chart follows the variable chosen on the map of the same
        data; with ``linked=True``, clicking a bar selects that row everywhere.
        """
        if kind not in ("bar", "line", "pie", "doughnut", "scatter"):
            raise ValueError("kind doit être bar, line, pie, doughnut ou scatter")
        ds = self._ds(data, key, label, aliases, name)
        ds.check(x, y)
        if y is not None and y not in ds.numeric:
            raise ValueError(f"y doit être une colonne numérique ; numériques : {', '.join(ds.numeric)}")
        if cmap:
            self.app._use_palette(cmap)
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "chart", "dataset": ds.id, "x": x, "y": y, "kind": kind, "title": title,
                          "linked": linked, "sort": (kind in ("bar", "pie", "doughnut")) if sort is None else sort,
                          "top": top, "horizontal": horizontal, "color": color, "cmap": cmap, "height": height}, width)

    def ranking(self, data, column=None, n=8, title=None, ascending=False, key=None, label=None, aliases=None,
                name=None, width="full"):
        """The ``n`` first rows for a numeric column, as bars; follows the map variable without ``column``."""
        ds = self._ds(data, key, label, aliases, name)
        ds.check(column)
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "ranking", "dataset": ds.id, "column": column, "n": int(n), "title": title,
                          "ascending": ascending}, width)

    def table(self, data, columns=None, search=True, download=("csv", "geojson"), page_size=None, title=None,
              key=None, label=None, aliases=None, name=None, width="full"):
        """A sortable, searchable table, with downloads ("csv", "geojson", "json")."""
        ds = self._ds(data, key, label, aliases, name)
        columns = list(columns or ds.columns)
        ds.check(*columns)
        download = [d for d in (download or []) if d != "geojson" or ds.kind == "geo"]
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "table", "dataset": ds.id, "columns": columns, "search": search,
                          "download": download, "page_size": page_size, "title": title}, width)

    def markdown(self, text, card=True, width="full"):
        """Text in Markdown; a ``{"fr": ..., "en": ...}`` dict gives one version per language."""
        texts = text if isinstance(text, dict) else {self.app.lang: text}
        return self._add({"type": "html", "card": card,
                          "html": {lang: markdown_to_html(t) for lang, t in texts.items()}}, width)

    def html(self, content, card=True, width="full"):
        """Raw HTML (trusted content only); a dict gives one version per language."""
        texts = content if isinstance(content, dict) else {self.app.lang: content}
        return self._add({"type": "html", "card": card, "html": dict(texts)}, width)

    def image(self, src, caption=None, alt=None, width="full"):
        """An image: a local file (embedded in the page) or a URL."""
        p = Path(str(src))
        if p.exists():
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
            src = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
        self.app._texts.update(filter(None, [caption, alt]))
        return self._add({"type": "image", "src": str(src), "caption": caption, "alt": alt}, width)

    def webmap(self, wm, height="70vh", title=None, width="full"):
        """Embeds a ``WebMap`` (folium) map as it is."""
        self.app._texts.update(filter(None, [title]))
        return self._add({"type": "frame", "srcdoc": wm.to_html(), "height": height, "title": title}, width)


class WebApp:
    """
    A multi-page interactive map application, saved as one HTML file.

    Parameters
    ----------
    title : str
        Name shown in the navigation bar and the browser tab.
    subtitle : str, optional
    langs : list of str
        Languages of the interface among "fr", "en", "es", "pt" and "ar"; with more
        than one, the bar shows a language switch. The first is the source language
        of your titles, translated with ``cartograpy.translations`` (offline) and
        your own ``translate()`` entries.
    theme : "dark", "light" or "auto"
        Mode at opening: "dark", "light", or the reader's system setting.
    palette : str, optional
        Colour palette at opening, one of ``WebApp.palettes()`` ("fuchsia" in dark
        mode, "cartograpy" otherwise). A palette sets the accent colours and may
        tint the greys of the interface.
    palettes : list of str or bool, optional
        Palettes the reader can choose from with the « Apparence » button (all by
        default); ``False`` keeps only the light/dark switch.
    primary, accent : str, optional
        Your own colours: they make a « Personnalisé » palette, used at opening.
    tiles : str, optional
        Basemap of the maps (see ``WebMap.basemaps()``); "esri-dark" in dark theme.
    logo : str, optional
        Path or URL of an image, or inline SVG.
    css : "cdn", "inline" or "file"
        Tailwind from its CDN (default); the stylesheet compiled with cartograpy,
        embedded in the page (no Tailwind download; recommended for publishing); or
        "file": ``save("app.html")`` also writes ``app.css``, an editable stylesheet
        (variables and palettes first, commented) that the page links to.
    custom_css : str, optional
        CSS added after the built-in styles, or the path of a ``.css`` file, for
        instance one written by ``export_css()`` and then edited.
    footer : str or dict, optional
        Markdown under the pages (sources, credits); a dict per language.
    """

    def __init__(self, title, subtitle=None, langs=("fr",), theme="dark", primary=None, accent=None, tiles=None,
                 carto_key=None, logo=None, logo_icon="map", layout="sidebar", user=None, css="cdn", footer=None,
                 description=None, max_mb=5.0, palette=None, palettes=True, custom_css=None):
        langs = [langs] if isinstance(langs, str) else list(langs)
        bad = [lang for lang in langs if lang not in LANG_NAMES]
        if bad or not langs:
            raise ValueError(f"langs : choisissez parmi {LANG_NAMES}")
        if theme not in THEMES:
            raise ValueError("theme doit être 'dark', 'light' ou 'auto'")
        if layout not in ("sidebar", "topbar"):
            raise ValueError("layout doit être 'sidebar' (barre latérale, barre du bas sur mobile) ou 'topbar'")
        if css not in ("cdn", "inline", "file"):
            raise ValueError("css doit être 'cdn', 'inline' ou 'file'")
        self.title, self.subtitle, self.langs, self.lang, self.theme = title, subtitle, langs, langs[0], theme
        t = THEMES[theme]
        if palette is not None and palette not in PALETTES and palette != "custom":
            raise ValueError(f"palette inconnue : {palette!r}. Choisissez parmi {list(PALETTES)}")
        if palettes is True:
            offered = list(PALETTES)
        elif not palettes:
            offered = []
        else:
            offered = [palettes] if isinstance(palettes, str) else list(palettes)
            bad = [p for p in offered if p not in PALETTES]
            if bad:
                raise ValueError(f"palettes inconnues : {bad}. Choisissez parmi {list(PALETTES)}")
        self.custom = None
        if primary or accent:
            base = PALETTES[palette or t["palette"]] if palette != "custom" else PALETTES[t["palette"]]
            self.custom = {"primary": primary or base["primary"], "accent": accent or base["accent"]}
            palette = "custom"
            offered = ["custom"] + offered
        self.palette = palette or t["palette"]
        if self.palette not in offered and offered:
            offered = [self.palette] + offered
        self.offered = offered
        p = self.custom or PALETTES[self.palette]
        self.primary, self.accent = p["primary"], p["accent"]
        self.custom_css = custom_css
        self._css_href = None
        self.tiles_dark = None
        if tiles is None:
            light, dark = _basemaps.resolve("osm"), _basemaps.resolve("esri-dark")
            self.tiles_dark = {k: dark[k] for k in ("url", "attr", "max_zoom")}
            spec = dark if theme == "dark" else light
            self.tiles_light = {k: light[k] for k in ("url", "attr", "max_zoom")}
        else:
            spec = _basemaps.resolve(tiles, carto_key)
            if spec is None:
                spec = {"url": tiles, "attr": "", "max_zoom": 19}
        self.tiles = {k: spec[k] for k in ("url", "attr", "max_zoom")}
        self.logo = self._logo(logo) if logo else None
        self.css, self.description, self.max_mb = css, description, max_mb
        self.footer = footer
        self.pages, self.modals = [], []
        self._blocks, self._datasets, self._texts = [], {}, {title, subtitle} - {None}
        self._classes, self._categories, self._palettes = {}, {}, set()
        self._extra_tr = {lang: {} for lang in langs}
        self.upload, self.upload_label = False, None
        self.theme_toggle = True
        self.layout, self.logo_icon = layout, _check_icon(logo_icon)
        self.actions = []
        self.user = None
        if user:
            self.user = self._user(user)

    # -------------------------------------------------------------- building
    def page(self, title, icon=None, intro=None, id=None):
        """Adds a page to the navigation bar and returns it; add blocks to it."""
        _check_icon(icon)
        pid = id or _slug(title, [p.id for p in self.pages])
        page = Page(self, pid, title, icon, intro)
        self.pages.append(page)
        self._texts.update(filter(None, [title, intro]))
        return page

    def modal(self, title, text, icon="info", nav=True, wide=False, markdown=True, id=None):
        """A window opened from the navigation bar (method, sources, help...)."""
        _check_icon(icon)
        texts = text if isinstance(text, dict) else {self.lang: text}
        html = {lang: (markdown_to_html(t) if markdown else t) for lang, t in texts.items()}
        mid = id or "m-" + _slug(title, [m["id"] for m in self.modals])
        self.modals.append({"id": mid, "title": title, "html": html, "icon": icon, "nav": nav, "wide": wide})
        self._texts.add(title)
        return self

    def allow_upload(self, label=None, icon="upload"):
        """Adds a button (top bar) that lets readers add their own GeoJSON or CSV (lat, lon) files to the maps."""
        self.upload, self.upload_label = True, label
        if label:
            self._texts.add(label)
        return self.action(label, icon=icon, kind="primary", upload=True)

    def action(self, label, icon=None, kind="secondary", modal=None, page=None, href=None, download=None,
               format=None, upload=False):
        """
        A button of the top bar. It does one thing:

        - ``modal="m-..."`` opens a window added with ``modal()`` (or the window's title);
        - ``page="..."`` goes to a page (its title or id);
        - ``href="https://..."`` opens a link;
        - ``download=data`` downloads the data of a block (``format`` "csv", "geojson" or "json").

        ``kind``: "primary" (filled, with a glow) or "secondary" (outlined).
        """
        if kind not in ("primary", "secondary"):
            raise ValueError("kind doit être 'primary' ou 'secondary'")
        _check_icon(icon)
        if label is None and not upload:
            raise ValueError("action : donnez un label")
        act = {"label": label, "icon": icon, "kind": kind}
        if upload:
            act["upload"] = True
        elif modal:
            m = next((x for x in self.modals if modal in (x["id"], x["title"])), None)
            if not m:
                raise ValueError(f"fenêtre {modal!r} inconnue : ajoutez-la d'abord avec app.modal(...)")
            act["modal"] = m["id"]
        elif page:
            pg = next((p for p in self.pages if page in (p.id, p.title)), None)
            if not pg:
                raise ValueError(f"page {page!r} inconnue")
            act["page"] = pg.id
        elif href:
            act["href"] = href
        elif download is not None:
            ds = next((d for d in self._datasets.values() if d.source is download), None) or self._dataset(download)
            act["download"], act["format"] = ds.id, format
        else:
            raise ValueError("action : donnez modal, page, href, download ou upload")
        self.actions.append(act)
        if label:
            self._texts.add(label)
        return self

    def _user(self, user):
        """``{"name": "A. C. Kambou", "image": "photo.jpg"}`` or a name: avatar at the bottom of the sidebar."""
        if isinstance(user, str):
            user = {"name": user}
        name = user.get("name", "")
        if user.get("image"):
            html = self._logo(user["image"]).replace("object-cover", "object-cover rounded-full")
        else:
            html = "".join(w[0] for w in name.replace(".", " ").split()[:2]).upper() or "?"
        return {"name": name, "html": html}

    def translate(self, mapping):
        """Your own translations, ``{"en": {"Carte": "Map", ...}, "es": {...}}``; they take priority."""
        for lang, table in mapping.items():
            if lang not in self.langs:
                raise ValueError(f"{lang!r} n'est pas dans langs={self.langs}")
            self._extra_tr[lang].update(table)
        return self

    # -------------------------------------------------------------- internals
    def _logo(self, logo):
        s = str(logo)
        if s.lstrip().startswith("<svg"):
            return s
        p = Path(s)
        if p.exists():
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
            s = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
        return f'<img src="{s}" alt="" class="h-full w-full object-cover">'

    def _dataset(self, data, key=None, label=None, aliases=None, name=None):
        for ds in self._datasets.values():
            if ds.source is data and (key is None or key == ds.key):
                if label and ds.label == ds.key:
                    ds.check(label)
                    ds.label = label
                ds.aliases.update(aliases or {})
                self._texts.update(str(v) for v in (aliases or {}).values())
                return ds
        ident = _slug(name or f"data-{len(self._datasets) + 1}", self._datasets)
        ds = _Dataset(ident, data, key=key, label=label, aliases=aliases, name=name, max_mb=self.max_mb)
        self._datasets[ident] = ds
        self._texts.update(str(v) for v in ds.aliases.values())
        self._texts.update(c for c in ds.columns)
        return ds

    def _need_classes(self, ds, var, schemes):
        if var not in ds.numeric:
            return
        vals = ds.df[var].astype(float)
        if not np.isfinite(vals).any():
            return
        store = self._classes.setdefault(ds.id, {}).setdefault(var, {})
        for s in schemes:
            store[s] = {str(k): class_breaks(vals, s, k) for k in range(3, 8)}

    def _need_categories(self, ds, var, cmap):
        self._categories.setdefault(ds.id, {})[var] = {str(k): v for k, v in category_colors(
            [None if pd.isna(x) else str(x) for x in ds.df[var]], cmap).items()}
        self._texts.update(self._categories[ds.id][var])

    def _use_palette(self, cmap):
        colors(cmap, 3)  # raises on an unknown name now rather than in the browser
        self._palettes.add(cmap)

    def _i18n(self):
        from .. import translations

        out = {}
        for lang in self.langs:
            table = {}
            if lang != self.lang:
                for t in self._texts:
                    if not isinstance(t, str) or not t.strip():
                        continue
                    extra = self._extra_tr.get(lang, {})
                    if t in extra:
                        table[t] = extra[t]
                    elif self.lang == "fr" and translations.is_known(t, lang):
                        # only texts the dictionary covers word for word: no half-translated titles
                        tr = translations.builtin(t, lang)
                        if tr != t:
                            table[t] = tr
            table.update(self._extra_tr.get(lang, {}))
            out[lang] = table
        return out

    def _config(self):
        if not self.pages:
            raise ValueError("ajoutez au moins une page avec app.page(...)")
        for p in self.pages:
            if not p.blocks:
                raise ValueError(f"la page {p.title!r} est vide")
        linked = {}
        for b in self._blocks:
            if b["type"] == "map" and b["dataset"] not in linked:
                linked[b["dataset"]] = b
        pals = {cm: {str(n): colors(cm, n) for n in range(1, 10)} for cm in self._palettes | {"Blues", "Set2"}}
        footer = self.footer if isinstance(self.footer, dict) else ({self.lang: self.footer} if self.footer else None)
        from .. import __version__

        credit = {lang: f'{UI[lang]["made"]} <a href="https://mr-kam.github.io/cartograpy/" target="_blank" rel="noopener">cartograpy</a>'
                  for lang in self.langs}
        foot = {lang: (markdown_to_html(footer.get(lang, footer.get(self.lang, ""))) if footer else "")
                + f'<p class="mt-2">{credit[lang]} {__version__}</p>' for lang in self.langs}
        return {
            "title": self.title, "subtitle": self.subtitle, "logo": self.logo, "theme": self.theme,
            "themeToggle": self.theme_toggle, "layout": self.layout, "palette": self.palette,
            "palettes": [{"id": n, "primary": (self.custom if n == "custom" else PALETTES[n])["primary"],
                          "accent": (self.custom if n == "custom" else PALETTES[n])["accent"],
                          "label": ({lang: UI[lang]["custom"] for lang in self.langs} if n == "custom"
                                    else {lang: PALETTES[n]["label"][lang] for lang in self.langs})}
                         for n in self.offered],
            "tilesSwap": ({"light": self.tiles_light, "dark": self.tiles_dark} if self.tiles_dark else None), "logoIcon": self.logo_icon,
            "actions": self.actions, "user": self.user, "langs": self.langs, "lang": self.lang, "i18n": self._i18n(),
            "ui": {lang: UI[lang] for lang in set(self.langs) | {"en"}}, "icons": ICONS, "tiles": self.tiles,
            "upload": self.upload, "uploadLabel": self.upload_label, "nodata": NO_DATA,
            "datasets": {k: {"kind": d.kind, "key": d.key, "label": d.label, "columns": d.columns, "numeric": d.numeric,
                             "categorical": d.categorical, "aliases": d.aliases, "name": d.name, "data": d.payload}
                         for k, d in self._datasets.items()},
            "classes": self._classes, "categories": self._categories, "cmaps": pals,
            "linkedMap": linked,
            "pages": [{"id": p.id, "title": p.title, "icon": p.icon, "intro": p.intro, "blocks": p.blocks}
                      for p in self.pages],
            "modals": self.modals, "footer": foot,
        }

    # -------------------------------------------------------------- output
    def stylesheet(self, tailwind=False) -> str:
        """The cartograpy stylesheet of this application (variables, palettes, components).

        With ``tailwind=True``, the compiled Tailwind utilities follow, so that the
        sheet is all the page needs (what ``css="file"`` writes).
        """
        sheet = (TEMPLATES / "webapp-theme.css").read_text(encoding="utf-8")
        named = [n for n in dict.fromkeys(self.offered + [self.palette]) if n != "custom"]
        pal = palette_css(named)
        if self.custom:
            pal = (f'/* Personnalisé */\n[data-cp-palette="custom"] {{\n  --cp-primary: {self.custom["primary"]};\n'
                   f'  --cp-accent: {self.custom["accent"]};\n}}\n' + pal)
        sheet = sheet.replace("__PRIMARY__", self.primary).replace("__ACCENT__", self.accent).replace("__PALETTES__", pal)
        if self.custom_css:
            extra = str(self.custom_css)
            if extra.strip().endswith(".css") and "{" not in extra and Path(extra).exists():
                extra = Path(extra).read_text(encoding="utf-8")
            elif extra.strip().endswith(".css") and "{" not in extra:
                raise FileNotFoundError(f"custom_css : fichier introuvable : {extra}")
            sheet += "\n/* 4. Vos styles ------------------------------------------------------------ */\n" + extra
        if tailwind:
            sheet += ("\n\n/* 5. Utilitaires Tailwind compilés par cartograpy (inutile de les modifier) ---- */\n"
                      + self._compiled())
        return sheet

    @staticmethod
    def _compiled() -> str:
        css_file = TEMPLATES / "webapp.css"
        if not css_file.exists():
            raise FileNotFoundError("feuille webapp.css absente : utilisez css='cdn'")
        return css_file.read_text(encoding="utf-8")

    def export_css(self, path="theme.css"):
        """Writes the editable stylesheet (variables, palettes, components) and returns its path.

        Edit it, then pass it back with ``WebApp(..., custom_css="theme.css")``.
        """
        Path(path).write_text(self.stylesheet(), encoding="utf-8")
        return path

    @staticmethod
    def palettes():
        """Palettes available for ``palette=`` and ``palettes=``, as a DataFrame."""
        return pd.DataFrame([{"palette": n, "primary": p["primary"], "accent": p["accent"], "gris": p["grey"],
                              "nom": p["label"]["fr"]} for n, p in PALETTES.items()])

    def to_html(self, css_href=None) -> str:
        """The application as one HTML document.

        With ``css="file"``, the page links to ``css_href`` (``save()`` writes that
        file); without it, the stylesheet is embedded as with ``css="inline"``.
        """
        from .. import __version__

        cfg = self._config()
        app_json = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"), default=_jsonable).replace("</", "<\\/")
        mode = self.css
        if mode == "file" and not css_href:
            mode = "inline"
        if mode == "file":
            href = str(css_href).replace("&", "&amp;").replace('"', "&quot;")
            css, style = f'<link rel="stylesheet" href="{href}">', ""
        elif mode == "inline":
            css, style = "<style>" + self._compiled() + "</style>", "<style>\n" + self.stylesheet() + "</style>"
        else:
            css = (f'<script src="{TAILWIND_CDN}"></script>\n'
                   '<style type="text/tailwindcss">@custom-variant dark (&:where(.dark, .dark *));</style>')
            style = "<style>\n" + self.stylesheet() + "</style>"
        page = (TEMPLATES / "webapp.html").read_text(encoding="utf-8")
        runtime = (TEMPLATES / "webapp.js").read_text(encoding="utf-8")
        esc = lambda s: str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")  # noqa: E731
        for k, v in {"__LANG__": self.lang, "__DIR__": "rtl" if self.lang == "ar" else "ltr",
                     "__DARK__": ("dark" if self.theme == "dark" else "") + f'" data-cp-palette="{self.palette}',
                     "__TITLE__": esc(self.title),
                     "__DESCRIPTION__": esc(self.description or self.subtitle or self.title), "__VERSION__": __version__,
                     "__CSS__": css, "__STYLE__": style}.items():
            page = page.replace(k, v)
        return page.replace("__RUNTIME_JS__", runtime).replace("__APP_JSON__", app_json)

    def save(self, path="application.html"):
        """Writes the application to an HTML file and returns its path.

        With ``css="file"``, also writes the stylesheet next to it (same name, ``.css``).
        """
        path = Path(path)
        if self.css == "file":
            css_path = path.with_suffix(".css")
            css_path.write_text(self.stylesheet(tailwind=True), encoding="utf-8")
            path.write_text(self.to_html(css_href=css_path.name), encoding="utf-8")
        else:
            path.write_text(self.to_html(), encoding="utf-8")
        return str(path)

    def show(self, height=720):
        """Displays the application in a notebook."""
        from IPython.display import HTML

        src = base64.b64encode(self.to_html().encode("utf-8")).decode()
        return HTML(f'<iframe src="data:text/html;charset=utf-8;base64,{src}" style="width:100%;height:{int(height)}px;'
                    'border:0;border-radius:12px" loading="lazy"></iframe>')

    def _repr_html_(self):
        return self.show()._repr_html_()
