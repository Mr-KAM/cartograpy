import cartograpy as cp
from cartograpy.data import OSM

# --- 1. Emprise : le Plateau et Treichville, de part et d'autre de la lagune Ébrié
bbox = (-4.040, 5.290, -3.995, 5.340)                 # (ouest, sud, est, nord)
osm = OSM()
batis = osm.get_data(bbox, {"building": True}, data_type="polygons")
routes = osm.get_data(bbox, {"highway": ["motorway", "trunk", "primary", "secondary",
                                         "tertiary", "residential", "unclassified"]},
                      data_type="lines")
eau = osm.get_data(bbox, {"natural": "water"}, data_type="polygons")

# --- 2. Carte « figure-fond » : le bâti en noir, les vides en clair -------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(9, 11), dpi=300, basemap=False, title="", verbose=False)
m.add_polygons(eau, facecolor="#b9d3dc", edgecolor="none", alpha=1)
m.add_lines(routes, color="#d2c6b0", linewidth=0.6)
m.add_polygons(batis, facecolor="#1c1c1c", edgecolor="none", alpha=1)
m.set_extent([bbox[0], bbox[2], bbox[1], bbox[3]])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4,
                dms=True)                                   # degrés-minutes à cette échelle
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=1, fontsize=7, location="lower right")
m.add_frame(
    "Abidjan : Plateau et Treichville",
    subtitle=f"{len(batis):,} bâtiments et {len(routes):,} tronçons de voirie d'OpenStreetMap. "
             "La trame en damier de Treichville répond aux grands îlots du Plateau.".replace(",", " "),
    source="Source : © contributeurs OpenStreetMap (ODbL)",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.08, 0.10, 0.84, 0.73),
)
m.save("forme-urbaine-plateau.png", dpi=300)
