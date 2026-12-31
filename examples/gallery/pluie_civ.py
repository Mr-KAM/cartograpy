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
labels = ["moins de 1 050"] + [f"{a:,} - {b:,}".replace(",", " ") for a, b in zip(bins[:-1], bins[1:])] + ["plus de 1 950"]
cells["classe"] = np.digitize(cells["mm_an"], bins)
rain = cp.to_cmap(["#f3e3b5", "#c9d98f", "#7fbf7b", "#2f9e8f", "#1f6f9e", "#2b3f8c"],
                  cmap_type="continuous")
colors = [rain(i / (len(labels) - 1)) for i in range(len(labels))]

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(11, 8.6), dpi=300, basemap=False, title="", verbose=False)
for k, sub in cells.groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="#f7f5f0", linewidth=0.6, alpha=1)
m.add_polygons(civ, facecolor="none", edgecolor="#1d1d1d", linewidth=0.8, alpha=1)
m.set_extent([w - 0.15, e + 0.15, s - 0.15, n + 0.15])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=100, fontsize=7, location="lower right")
items = [(f"{lab} mm", c) for lab, c in zip(labels, colors)][::-1]
m.add_custom_text("Pluie annuelle", (0.05, 0.70), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.635), to="fig", rect_width=0.02, rect_height=0.03,
                    y_step=0.045, label_dx=0.028, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_frame(
    "La pluie, de la savane à la forêt",
    subtitle="Pluie moyenne annuelle en Côte d'Ivoire, 2001-2020. Chaque case est une maille "
             "de la grille NASA POWER (0,5° x 0,625°), découpée à la frontière.",
    source="Source : NASA Langley POWER Project (PRECTOTCORR), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.27, 0.10, 0.67, 0.72),                   # colonne de gauche pour la légende
)
m.save("pluie-civ.png", dpi=300)
