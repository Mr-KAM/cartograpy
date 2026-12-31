import numpy as np
import cartograpy as cp
from cartograpy.data import Bound, OSM
from cartograpy.mapper import make_hex_grid
from cartograpy.processing import VectorTools

# --- 1. Zone : le district autonome d'Abidjan et ses sous-préfectures --------
bound = Bound()
zone = bound.get_admin("CIV", adm=2)
zone = zone[zone["shapeName"] == "District Autonome D'Abidjan"]
communes = bound.get_admin("CIV", adm=3)
communes = communes[communes.representative_point().within(zone.geometry.iloc[0])]

# --- 2. Hôpitaux et cliniques cartographiés dans OpenStreetMap ---------------
sante = OSM().get_data(zone, {"amenity": ["hospital", "clinic"]}).to_crs(4326)
sante["geometry"] = sante.geometry.representative_point()       # polygones -> points
sante = sante[sante.within(zone.geometry.iloc[0])]

# --- 3. Hexagones de 500 m et distance au centre de santé le plus proche -----
utm = zone.estimate_utm_crs()
hexes = make_hex_grid(zone.to_crs(utm), hex_size=500)
hexes = hexes[hexes.intersects(zone.to_crs(utm).geometry.iloc[0])]
centres = hexes.copy()
centres["geometry"] = hexes.centroid
dist = VectorTools(centres).distance_to_nearest(sante.to_crs(utm), column_name="d_km", unit="km")
hexes["d_km"] = dist.gdf["d_km"].values
hexes = hexes.to_crs(4326)
hexes["classe"] = np.digitize(hexes["d_km"], [0.5, 1, 2, 3, 5])     # 0 à 5

# --- 4. Carte -----------------------------------------------------------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
cmap = cp.load_cmap("rocket_r")
labels = ["moins de 0,5 km", "0,5 - 1 km", "1 - 2 km", "2 - 3 km", "3 - 5 km", "plus de 5 km"]

m = cp.Map(figsize=(11, 6.2), dpi=300, basemap=False, title="", verbose=False)
for k, sub in hexes.groupby("classe"):
    m.add_polygons(sub, facecolor=cmap(k / 5), edgecolor="#f7f5f0", linewidth=0.15, alpha=1)
m.add_polygons(communes, facecolor="none", edgecolor="#3a3a3a", linewidth=0.4, alpha=0.8)
m.add_points(sante, color="#0fa3b1", size=6, edgecolor="white", linewidth=0.3)
w, s, e, n = zone.total_bounds
m.set_extent([w - 0.01, e + 0.01, s - 0.01, n + 0.01])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=10, fontsize=7, location="lower right")

items = [(lab, cmap(i / 5)) for i, lab in enumerate(labels)] + [("hôpital ou clinique", "#0fa3b1")]
m.add_swatch_legend(items, xy=(0.05, 0.60), to="fig", rect_width=0.016, rect_height=0.03,
                    y_step=0.048, label_dx=0.022, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_custom_text("Distance à vol d'oiseau", (0.05, 0.68), to="fig", fontsize=9.5,
                  font=f_titre, ha="left", color="#1d1d1d")

m.add_frame(
    "Distance au centre de santé le plus proche, district d'Abidjan",
    subtitle=f"{len(sante)} hôpitaux et cliniques cartographiés dans OpenStreetMap ; "
             "chaque hexagone de 500 m est coloré selon la distance au plus proche.",
    source="Source : © contributeurs OpenStreetMap (ODbL), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.25, 0.11, 0.69, 0.68),                   # colonne de gauche pour la légende
)
m.save("sante-abidjan.png", dpi=300)
