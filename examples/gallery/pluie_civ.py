import numpy as np
import shapely
import cartograpy as cp
from cartograpy.data import Bound, Climate
from cartograpy.processing import clip_gdf_by_mask

# --- 1. Pluie moyenne annuelle 2001-2020, grille NASA POWER ---------------------
civ = Bound().get_admin("CIV", adm=0)
w, s, e, n = civ.total_bounds
clim = Climate().get_region((w - 0.5, s - 0.5, e + 0.5, n + 0.5), start=2001, end=2020,
                            parameters=["PRECTOTCORR"], temporal="climatology")
ann = clim[clim["date"] == "ANN"].copy()
ann["mm_an"] = ann["value"] * 365.25                 # mm/jour -> mm/an

# --- 2. Chaque valeur couvre une maille de 0,5° x 0,625° : on dessine la maille --
dx, dy = 0.625 / 2, 0.5 / 2
ann["geometry"] = shapely.box(ann.geometry.x - dx, ann.geometry.y - dy,
                              ann.geometry.x + dx, ann.geometry.y + dy)
cells = clip_gdf_by_mask(ann, civ)                   # mailles découpées à la frontière

# --- 3. Classes de 150 mm et carte ------------------------------------------------
bins = np.arange(1050, 2000, 150)                     # 1050, 1200, ..., 1950
labels = ["moins de 1050"] + [f"{a} - {b}" for a, b in zip(bins[:-1], bins[1:])] + ["plus de 1950"]
cells["classe"] = np.digitize(cells["mm_an"], bins)
rain = cp.to_cmap(["#f3e3b5", "#c9d98f", "#7fbf7b", "#2f9e8f", "#1f6f9e", "#2b3f8c"],
                  cmap_type="continuous")
colors = [rain(i / (len(labels) - 1)) for i in range(len(labels))]

font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(8, 7.4), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("white")
for k, sub in cells.groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="white", linewidth=0.6, alpha=1)
m.add_polygons(civ, facecolor="none", edgecolor="#1b1b1b", linewidth=0.8, alpha=1)
m.set_extent([w - 1.6, e + 0.2, s - 0.2, n + 0.2])  # marge à gauche pour la légende
m.hide_gridline()
items = [(f"{lab} mm", c) for lab, c in zip(labels, colors)][::-1]
m.add_swatch_legend(items, xy=(0.08, 0.55), to="fig", rect_width=0.025, rect_height=0.03,
                    y_step=0.038, label_dx=0.032, label_dy=0.008, fontsize=8.5, font=font_text,
                    edgecolor="white")
m.add_custom_text("LA PLUIE, DE LA SAVANE À LA FORÊT", (0.5, 0.955), to="fig", fontsize=28,
                  font=font_title, ha="center", va="top")
m.add_custom_text("Pluie moyenne annuelle en Côte d'Ivoire, 2001-2020 · une case = une maille NASA POWER (0,5° x 0,625°)",
                  (0.5, 0.9), to="fig", fontsize=9, font=font_text, ha="center", va="top", color="#444")
m.add_custom_text("Données : NASA Langley POWER Project (PRECTOTCORR) · geoBoundaries", (0.5, 0.04),
                  to="fig", fontsize=7.5, font=font_text, ha="center", color="#777")
m.save("pluie-civ.png", dpi=300, smart_centering=False, auto_extent=False)
print(cells["mm_an"].min(), cells["mm_an"].max(), len(cells))
