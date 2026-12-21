"""Land cover products known to ``LandCover``: files, years, legends and official palettes.

Each class is described by its code in the product, its English and French names, the
color published with the product and the level-1 group it belongs to. Colors were read
from the products themselves: QML styles (GHLC), color tables embedded in the GeoTIFFs
(Esri / Impact Observatory, ESA WorldCover), STAC metadata (ESA CCI).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import numpy as np
import requests
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from ._http import check_response, get


class Tile(NamedTuple):
    """A file and the (longitude/latitude) cell it is responsible for; cells do not overlap."""

    href: str
    cell: BaseGeometry


class LegendClass(NamedTuple):
    """One legend entry; ``codes`` are the product codes merged into it."""

    value: int
    name: str
    color: str
    codes: Tuple[int, ...]


# (code, English, French, color, level-1 group)
_Row = Tuple[int, str, str, str, int]
# level-1 group -> (English, French, color)
_Groups = Dict[int, Tuple[str, str, str]]


@dataclass(frozen=True)
class Source:
    """Static description of a product."""

    key: str
    title: str
    years: Tuple[int, ...]
    resolution: float  # native pixel size, meters
    coverage: str
    license: str
    citation: str
    url: str
    rows: Tuple[_Row, ...]
    groups: _Groups = field(default_factory=dict)
    geographic: bool = True
    unusable: Tuple[int, ...] = ()  # codes that are not a land cover (clouds): ignored in change analysis
    notes: str = ""
    files: Tuple[Tuple[int, Tile], ...] = ()  # maps made from images: (year, file)

    def legend(self, level: int, lang: str) -> Tuple[LegendClass, ...]:
        """Classes of a level: 1 (groups) or 2 (all the classes of the product)."""
        pos = 1 if lang == "en" else 2
        if level == 1 and self.groups:
            return tuple(
                LegendClass(g, names[pos - 1], names[2], tuple(r[0] for r in self.rows if r[4] == g))
                for g, names in self.groups.items()
            )
        return tuple(LegendClass(r[0], str(r[pos]), r[3], (r[0],)) for r in self.rows)

    def finer_resolution(self, year: int) -> Optional[float]:
        """Resolution (m) of an additional, finer product for this year, if any."""
        return 10.0 if self.key == "ghlc" and year == 2020 else None

    def tiles(self, bounds: Tuple[float, float, float, float], year: int, resolution: float) -> List[Tile]:
        """Files covering ``bounds`` (longitude/latitude) for one year."""
        if self.files:
            return [t for y, t in self.files if y == year]
        return _TILES[self.key](bounds, year, resolution)

    def lut(self, resolution: float) -> np.ndarray:
        """Table raw value (uint8) -> code of the legend; 0 = no data."""
        table = np.zeros(256, dtype="uint8")
        for row in self.rows:
            table[row[0]] = row[0]
        if self.key == "ghlc" and resolution >= 30:
            table[:] = 0
            for raw, code in _GHLC30.items():
                table[raw] = code
        return table


# ── GHLC ────────────────────────────────────────────────────────────────────────────
_GHLC_GROUPS: _Groups = {
    1: ("Built-up", "Bâti", "#d73027"),
    2: ("Cropland", "Terres cultivées", "#ffd700"),
    3: ("Grassland", "Herbages", "#e49f2e"),
    4: ("Forest and woodland", "Forêts et boisements", "#228b22"),
    5: ("Shrubland and heathland", "Arbustes et landes", "#e67e22"),
    6: ("Sparsely vegetated", "Végétation éparse ou sol nu", "#c0a46b"),
    7: ("Inland wetlands", "Zones humides", "#1abc9c"),
    8: ("Water bodies", "Eau", "#4169e1"),
    9: ("Coastal ecosystems", "Écosystèmes côtiers", "#6c5ce7"),
    10: ("Aquaculture", "Aquaculture", "#add8e6"),
}
_GHLC_ROWS: Tuple[_Row, ...] = (
    (1, "Built-up", "Bâti", "#d73027", 1),
    (2, "Soybean", "Soja", "#614d1a", 2),
    (3, "Maize", "Maïs", "#f9a41a", 2),
    (4, "Rice", "Riz", "#f9e79f", 2),
    (5, "Other annual crops", "Autres cultures annuelles", "#ffd700", 2),
    (6, "Coffee", "Café", "#9e7c2d", 2),
    (7, "Cocoa", "Cacao", "#6e4b3a", 2),
    (8, "Rubber", "Hévéa", "#a1887f", 2),
    (9, "Oil palm", "Palmier à huile", "#d4ac0d", 2),
    (10, "Cultivated grassland", "Herbage cultivé", "#81c784", 3),
    (11, "Natural grassland", "Herbage naturel", "#a5d86a", 3),
    (12, "Other grassland", "Autres herbages", "#526140", 3),
    (13, "Broadleaved evergreen forest, open", "Forêt feuillue sempervirente claire", "#66d16a", 4),
    (14, "Broadleaved evergreen forest, closed", "Forêt feuillue sempervirente dense", "#1b9e77", 4),
    (15, "Broadleaved deciduous forest, open to closed", "Forêt feuillue décidue claire à dense", "#388e3c", 4),
    (16, "Broadleaved deciduous forest, closed", "Forêt feuillue décidue dense", "#006e00", 4),
    (17, "Needleleaved evergreen forest, open to closed", "Forêt de conifères sempervirente claire à dense",
     "#4db6ac", 4),
    (18, "Needleleaved evergreen forest, closed", "Forêt de conifères sempervirente dense", "#00897b", 4),
    (19, "Needleleaved deciduous forest, open to closed", "Forêt de conifères décidue claire à dense", "#80cbc4", 4),
    (20, "Needleleaved deciduous forest, closed", "Forêt de conifères décidue dense", "#00796b", 4),
    (21, "Mixed forest, open", "Forêt mixte claire", "#8bc34a", 4),
    (22, "Mixed forest, closed", "Forêt mixte dense", "#558b2f", 4),
    (23, "Flooded forest, open", "Forêt inondée claire", "#26a69a", 4),
    (24, "Flooded forest, closed", "Forêt inondée dense", "#009688", 4),
    (25, "Other flooded forest", "Autre forêt inondée", "#00695c", 4),
    (26, "Other tree cover", "Autre couvert arboré", "#9e9d24", 4),
    (27, "Shrubland and heathland", "Arbustes et landes", "#e67e22", 5),
    (28, "Other shrubland", "Autres arbustes", "#c98804", 5),
    (29, "True desert", "Désert", "#e0cda9", 6),
    (30, "Semi-arid", "Semi-aride", "#c0a46b", 6),
    (31, "Semi-arid shrubland", "Arbustes semi-arides", "#ac5f3a", 6),
    (32, "Snow and ice", "Neige et glace", "#f0f0f0", 6),
    (33, "Rocks and mountain peaks", "Rochers et sommets", "#d7ccc8", 6),
    (34, "Moss and lichen", "Mousses et lichens", "#c9b1c9", 6),
    (35, "Sparsely vegetated wetland", "Zone humide à végétation éparse", "#1ed9b4", 7),
    (36, "Grassland wetland", "Zone humide herbacée", "#1abc9c", 7),
    (37, "Shrubland wetland", "Zone humide arbustive", "#00897b", 7),
    (38, "Other wetland", "Autre zone humide", "#2c5747", 7),
    (39, "Permanent water", "Eau permanente", "#4169e1", 8),
    (40, "Seasonal water", "Eau saisonnière", "#4189e1", 8),
    (41, "Mangrove", "Mangrove", "#6c5ce7", 9),
    (42, "Coastal wetlands", "Zones humides côtières", "#9a8cff", 9),
    (43, "Beaches and dunes", "Plages et dunes", "#f5deb3", 9),
    (44, "Aquaculture", "Aquaculture", "#add8e6", 10),
)
# The 30 m files have fewer classes, numbered differently: raw 30 m value -> 10 m code (used everywhere).
_GHLC30: Dict[int, int] = {
    **{k: k for k in range(1, 12)}, **{k: k + 1 for k in range(12, 27)},
    27: 29, 28: 30, 29: 31, 30: 33, 31: 32, 32: 35, 33: 36, 34: 37, 35: 39, 36: 40, 37: 41, 38: 42, 39: 43, 40: 44,
}


def _ghlc_tiles(bounds: Any, year: int, resolution: float) -> List[Tile]:
    res = "10m" if resolution < 30 else "30m"
    href = ("https://data.source.coop/opengeohub/ogh-ghlc10/land.cover_ifad.mcdt_c_"
            f"{res}_s_{year}0101_{year}1231_go_epsg.4326_v1.2.tif")
    return [Tile(href, box(-180, -90, 180, 90))]


# ── Esri / Impact Observatory ───────────────────────────────────────────────────────
_ESRI_ROWS: Tuple[_Row, ...] = (
    (1, "Water", "Eau", "#419bdf", 0),
    (2, "Trees", "Arbres", "#397d49", 0),
    (4, "Flooded vegetation", "Végétation inondée", "#7a87c6", 0),
    (5, "Crops", "Cultures", "#e49635", 0),
    (7, "Built area", "Bâti", "#c4281b", 0),
    (8, "Bare ground", "Sol nu", "#a59b8f", 0),
    (9, "Snow/ice", "Neige et glace", "#a8ebff", 0),
    (10, "Clouds", "Nuages", "#616161", 0),
    (11, "Rangeland", "Herbages et arbustes", "#e3e2c3", 0),
)
_BANDS = "CDEFGHJKLMNPQRSTUVWX"  # MGRS latitude bands, 8 degrees each from 80 S (X: 72-84 N)


def _esri_tiles(bounds: Any, year: int, resolution: float) -> List[Tile]:
    area = box(*bounds)
    tiles = []
    for zone in range(max(1, int((bounds[0] + 180) // 6) + 1), min(60, int((bounds[2] + 180) // 6) + 1) + 1):
        for i, band in enumerate(_BANDS):
            south = -80 + 8 * i
            cell = box(-180 + 6 * (zone - 1), south, -180 + 6 * zone, 84 if band == "X" else south + 8)
            if cell.intersection(area).area > 0:
                tiles.append(Tile(f"https://io-10m-annual-lulc.s3.amazonaws.com/{zone:02d}{band}_{year}.tif", cell))
    return tiles


# ── ESA WorldCover ──────────────────────────────────────────────────────────────────
_WORLDCOVER_ROWS: Tuple[_Row, ...] = (
    (10, "Tree cover", "Couvert arboré", "#006400", 0),
    (20, "Shrubland", "Arbustes", "#ffbb22", 0),
    (30, "Grassland", "Herbages", "#ffff4c", 0),
    (40, "Cropland", "Terres cultivées", "#f096ff", 0),
    (50, "Built-up", "Bâti", "#fa0000", 0),
    (60, "Bare / sparse vegetation", "Sol nu ou végétation éparse", "#b4b4b4", 0),
    (70, "Snow and ice", "Neige et glace", "#f0f0f0", 0),
    (80, "Permanent water bodies", "Eau permanente", "#0064c8", 0),
    (90, "Herbaceous wetland", "Zone humide herbacée", "#0096a0", 0),
    (95, "Mangroves", "Mangroves", "#00cf75", 0),
    (100, "Moss and lichen", "Mousses et lichens", "#fae6a0", 0),
)


def _worldcover_tiles(bounds: Any, year: int, resolution: float) -> List[Tile]:
    version = {2020: "v100", 2021: "v200"}[year]
    tiles = []
    for lat in range(int(bounds[1] // 3) * 3, int(-(-bounds[3] // 3)) * 3, 3):
        for lon in range(int(bounds[0] // 3) * 3, int(-(-bounds[2] // 3)) * 3, 3):
            name = f"{'S' if lat < 0 else 'N'}{abs(lat):02d}{'W' if lon < 0 else 'E'}{abs(lon):03d}"
            tiles.append(Tile(f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/{version}/{year}/map/"
                              f"ESA_WorldCover_10m_{year}_{version}_{name}_Map.tif",
                              box(lon, lat, lon + 3, lat + 3)))
    return tiles


# ── ESA CCI / C3S ───────────────────────────────────────────────────────────────────
# Level 1 follows the correspondence between LCCS and IPCC classes of the CCI product user
# guide; each group takes the color of its main class.
_CCI_GROUPS: _Groups = {
    1: ("Agriculture", "Agriculture", "#ffff64"),
    2: ("Forest", "Forêt", "#006400"),
    3: ("Grassland", "Herbages", "#ffb432"),
    4: ("Shrubland", "Arbustes", "#966400"),
    5: ("Wetland", "Zones humides", "#00dc82"),
    6: ("Settlement", "Bâti", "#c31400"),
    7: ("Sparse vegetation", "Végétation éparse", "#ffebaf"),
    8: ("Bare areas", "Sols nus", "#fff5d7"),
    9: ("Water", "Eau", "#0046c8"),
    10: ("Snow and ice", "Neige et glace", "#ffffff"),
}
_CCI_ROWS: Tuple[_Row, ...] = (
    (10, "Rainfed cropland", "Cultures pluviales", "#ffff64", 1),
    (11, "Rainfed cropland, herbaceous", "Cultures pluviales herbacées", "#ffff64", 1),
    (12, "Rainfed cropland, tree or shrub", "Cultures pluviales arborées ou arbustives", "#ffff00", 1),
    (20, "Irrigated or post-flooding cropland", "Cultures irriguées ou de décrue", "#aaf0f0", 1),
    (30, "Mosaic cropland (>50%) / natural vegetation", "Mosaïque cultures (>50 %) / végétation naturelle",
     "#dcf064", 1),
    (40, "Mosaic natural vegetation (>50%) / cropland", "Mosaïque végétation naturelle (>50 %) / cultures",
     "#c8c864", 1),
    (50, "Broadleaved evergreen forest", "Forêt feuillue sempervirente", "#006400", 2),
    (60, "Broadleaved deciduous forest", "Forêt feuillue décidue", "#00a000", 2),
    (61, "Broadleaved deciduous forest, closed", "Forêt feuillue décidue dense", "#00a000", 2),
    (62, "Broadleaved deciduous forest, open", "Forêt feuillue décidue claire", "#aac800", 2),
    (70, "Needleleaved evergreen forest", "Forêt de conifères sempervirente", "#003c00", 2),
    (71, "Needleleaved evergreen forest, closed", "Forêt de conifères sempervirente dense", "#003c00", 2),
    (72, "Needleleaved evergreen forest, open", "Forêt de conifères sempervirente claire", "#005000", 2),
    (80, "Needleleaved deciduous forest", "Forêt de conifères décidue", "#285000", 2),
    (81, "Needleleaved deciduous forest, closed", "Forêt de conifères décidue dense", "#285000", 2),
    (82, "Needleleaved deciduous forest, open", "Forêt de conifères décidue claire", "#286400", 2),
    (90, "Mixed forest", "Forêt mixte", "#788200", 2),
    (100, "Mosaic tree and shrub (>50%) / herbaceous", "Mosaïque arbres et arbustes (>50 %) / herbacées",
     "#8ca000", 2),
    (110, "Mosaic herbaceous (>50%) / tree and shrub", "Mosaïque herbacées (>50 %) / arbres et arbustes",
     "#be9600", 3),
    (120, "Shrubland", "Arbustes", "#966400", 4),
    (121, "Evergreen shrubland", "Arbustes sempervirents", "#966400", 4),
    (122, "Deciduous shrubland", "Arbustes décidus", "#966400", 4),
    (130, "Grassland", "Herbages", "#ffb432", 3),
    (140, "Lichens and mosses", "Lichens et mousses", "#ffdcd2", 7),
    (150, "Sparse vegetation", "Végétation éparse", "#ffebaf", 7),
    (151, "Sparse trees", "Arbres épars", "#ffc864", 7),
    (152, "Sparse shrubs", "Arbustes épars", "#ffd278", 7),
    (153, "Sparse herbaceous cover", "Herbacées éparses", "#ffebaf", 7),
    (160, "Flooded forest, fresh or brackish water", "Forêt inondée, eau douce ou saumâtre", "#00785a", 2),
    (170, "Flooded forest, saline water", "Forêt inondée, eau salée", "#009678", 2),
    (180, "Flooded shrub or herbaceous cover", "Arbustes ou herbacées inondés", "#00dc82", 5),
    (190, "Urban areas", "Zones urbaines", "#c31400", 6),
    (200, "Bare areas", "Sols nus", "#fff5d7", 8),
    (201, "Consolidated bare areas", "Sols nus consolidés", "#dcdcdc", 8),
    (202, "Unconsolidated bare areas", "Sols nus non consolidés", "#fff5d7", 8),
    (210, "Water bodies", "Eau", "#0046c8", 9),
    (220, "Permanent snow and ice", "Neige et glace permanentes", "#ffffff", 10),
)


_PLANETARY_COMPUTER = "https://planetarycomputer.microsoft.com/api"


def _cci_tiles(bounds: Any, year: int, resolution: float) -> List[Tile]:
    """Files listed by the Planetary Computer catalog, with its free read token (no account)."""
    service = "Planetary Computer (ESA CCI)"
    answer = check_response(get(
        requests, f"{_PLANETARY_COMPUTER}/stac/v1/search", service, timeout=60,
        params={"collections": "esa-cci-lc", "bbox": ",".join(map(str, bounds)), "limit": 500,
                "datetime": f"{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z"},
    ), service).json()
    area = box(*bounds)
    tiles = [Tile(f["assets"]["lccs_class"]["href"], box(*f["bbox"])) for f in answer["features"]
             if str(f["properties"].get("start_datetime") or f["properties"].get("datetime")).startswith(str(year))]
    tiles = sorted((t for t in tiles if t.cell.intersection(area).area > 0), key=lambda t: t.cell.bounds)
    if not tiles:
        return []
    token = check_response(get(requests, f"{_PLANETARY_COMPUTER}/sas/v1/token/esa-cci-lc", service, timeout=60),
                           service).json()["token"]
    return [t._replace(href=f"{t.href}?{token}") for t in tiles]


_TILES = {"ghlc": _ghlc_tiles, "esri": _esri_tiles, "worldcover": _worldcover_tiles, "esa_cci": _cci_tiles}

SOURCES: Dict[str, Source] = {s.key: s for s in (
    Source(
        "ghlc", "GHLC v1.2 (OpenGeoHub)", tuple(range(2020, 2025)), 30, "World", "CC BY 4.0",
        "Moreno et al. (2026), GHLC: global harmonized land cover datasets for 2020-2024, "
        "https://doi.org/10.5194/egusphere-2026-5540",
        "https://source.coop/opengeohub/ogh-ghlc10", _GHLC_ROWS, _GHLC_GROUPS,
        notes="30 m, yearly; a 10 m map also exists for 2020 (resolution=10). The classes 'Other grassland', "
              "'Other shrubland', 'Moss and lichen' and 'Other wetland' only exist at 10 m.",
    ),
    Source(
        "esri", "Esri / Impact Observatory 10 m Annual Land Cover", tuple(range(2017, 2026)), 10, "World",
        "CC BY 4.0", "Karra et al. (2021), Global land use/land cover with Sentinel-2 and deep learning, "
        "https://doi.org/10.1109/IGARSS47720.2021.9553499",
        "https://registry.opendata.aws/io-lulc/", _ESRI_ROWS, geographic=False, unusable=(10,),
        notes="A single level of 9 classes.",
    ),
    Source(
        "worldcover", "ESA WorldCover", (2020, 2021), 10, "World", "CC BY 4.0",
        "Zanaga et al. (2022), ESA WorldCover 10 m 2021 v200, https://doi.org/10.5281/zenodo.7254221",
        "https://esa-worldcover.org", _WORLDCOVER_ROWS,
        notes="A single level of 11 classes. 2020 (v100) and 2021 (v200) come from different algorithms: "
              "their differences are not all real changes.",
    ),
    Source(
        "esa_cci", "ESA CCI / C3S Land Cover", tuple(range(1992, 2021)), 300, "World",
        "ESA CCI licence", "ESA (2017), Land Cover CCI Product User Guide Version 2; "
        "Copernicus Climate Change Service, https://doi.org/10.24381/cds.006f2c9a",
        "https://planetarycomputer.microsoft.com/dataset/esa-cci-lc", _CCI_ROWS, _CCI_GROUPS,
        notes="Longest series, coarse pixels. Read from the Planetary Computer (no account).",
    ),
)}
