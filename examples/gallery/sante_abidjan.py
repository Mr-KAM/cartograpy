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
sante = OSM().get_data(zone, {"amenity": ["hospital", "clinic"]})
sante = sante.to_crs(4326)
sante["geometry"] = sante.geometry.representative_point()       # polygones -> points
sante = sante[sante.within(zone.geometry.iloc[0])]

# --- 3. Grille d'hexagones de 500 m et distance au centre de santé le plus proche
utm = zone.estimate_utm_crs()
hexes = make_hex_grid(zone.to_crs(utm), hex_size=500)
hexes = hexes[hexes.intersects(zone.to_crs(utm).geometry.iloc[0])]
centres = hexes.copy()
centres["geometry"] = hexes.centroid
dist = VectorTools(centres).distance_to_nearest(sante.to_crs(utm), column_name="d_km", unit="km")
hexes["d_km"] = dist.gdf["d_km"].values
hexes = hexes.to_crs(4326)

# --- 4. Carte ---------------------------------------------------------------
font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(11, 5.6), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("#f6f3ee")
cmap = cp.load_cmap("rocket_r")
labels = ["moins de 0,5 km", "0,5 - 1 km", "1 - 2 km", "2 - 3 km", "3 - 5 km", "plus de 5 km"]
hexes["classe"] = np.digitize(hexes["d_km"], [0.5, 1, 2, 3, 5])     # 0 à 5
for k, sub in hexes.groupby("classe"):
    m.add_polygons(sub, facecolor=cmap(k / 5), edgecolor="#f6f3ee", linewidth=0.15, alpha=1)
m.add_polygons(communes, facecolor="none", edgecolor="#3a3a3a", linewidth=0.5, alpha=1)
m.add_points(sante, color="#0fa3b1", size=7, edgecolor="white", linewidth=0.3)
w, so, e, n = zone.total_bounds
m.set_extent([w - 0.12, e + 0.02, so - 0.02, n + 0.02])        # marge à gauche pour la légende
m.hide_gridline()
items = [(lab, cmap(i / (len(labels) - 1))) for i, lab in enumerate(labels)]
items.append(("hôpital ou clinique (OSM)", "#0fa3b1"))
m.add_swatch_legend(items, xy=(0.05, 0.66), to="fig", rect_width=0.018, rect_height=0.03,
                    y_step=0.045, label_dx=0.025, label_dy=0.006, fontsize=8.5, font=font_text)
m.add_custom_text("DISTANCE AU CENTRE DE SANTÉ LE PLUS PROCHE", (0.05, 0.95), to="fig",
                  fontsize=24, font=font_title, ha="left", va="top", color="#1d1d1d")
m.add_custom_text(f"District d'Abidjan · {len(sante)} hôpitaux et cliniques d'OpenStreetMap · hexagones de 500 m, distance à vol d'oiseau",
                  (0.05, 0.885), to="fig", fontsize=9, font=font_text, ha="left", va="top", color="#444")
m.add_custom_text("Données : © contributeurs OpenStreetMap (ODbL) · geoBoundaries", (0.05, 0.05),
                  to="fig", fontsize=7.5, font=font_text, color="#777")

m.save("sante-abidjan.png", dpi=300, smart_centering=False, auto_extent=False)
print(len(sante), hexes["d_km"].describe())
