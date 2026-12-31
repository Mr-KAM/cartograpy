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
font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(8, 10.4), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("#efe9dd")
m.add_polygons(eau, facecolor="#b9d3dc", edgecolor="none", alpha=1)
m.add_lines(routes, color="#d2c6b0", linewidth=0.6)
m.add_polygons(batis, facecolor="#1c1c1c", edgecolor="none", alpha=1)
m.set_extent([bbox[0], bbox[2], bbox[1], bbox[3]])
m.hide_gridline()
m.add_custom_text("ABIDJAN : PLATEAU ET TREICHVILLE", (0.5, 0.955), to="fig", fontsize=30,
                  font=font_title, ha="center", va="top", color="#1c1c1c")
m.add_custom_text(f"{len(batis):,} bâtiments et {len(routes):,} tronçons de voirie d'OpenStreetMap".replace(",", " "),
                  (0.5, 0.075), to="fig", fontsize=9.5, font=font_text, ha="center", va="center", color="#555")
m.add_custom_text("Données : © contributeurs OpenStreetMap (ODbL)", (0.5, 0.04), to="fig",
                  fontsize=7.5, font=font_text, ha="center", color="#777")
m.save("forme-urbaine-plateau.png", dpi=300, smart_centering=False, auto_extent=False)
