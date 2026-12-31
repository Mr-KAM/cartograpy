import os
import requests
import numpy as np
import cartograpy as cp
from cartograpy.processing import RasterTools

# --- Frontières : 14 régions (ADM1) ------------------------------------------
regions = cp.Bound().get_admin("SEN", adm=1).set_crs("EPSG:4326")
regions["superficie_km2"] = regions.to_crs(regions.estimate_utm_crs()).area / 1e6

# --- Population : grille WorldPop 2020 (~100 m, ajustée ONU) --------------------
os.makedirs("_pop_cache", exist_ok=True)
pop_tif = "_pop_cache/sen_ppp_2020_UNadj.tif"
if not os.path.exists(pop_tif):
    url = "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/SEN/sen_ppp_2020_UNadj.tif"
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(pop_tif, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)

# --- Population par région = somme des pixels dans chaque polygone -----------
regions = (RasterTools(pop_tif).zonal_statistics(regions, stats=["sum"])
           .rename(columns={"sum": "population"}))
regions["densite"] = regions["population"] / regions["superficie_km2"]

# --- Classes et carte --------------------------------------------------------------
bins = [25, 50, 100, 200, 1000]
labels = ["moins de 25", "25 - 50", "50 - 100", "100 - 200", "200 - 1 000", "plus de 1 000"]
cmap = cp.load_cmap("YlOrRd")
colors = [cmap(0.12 + 0.17 * i) for i in range(6)]
regions["classe"] = np.digitize(regions["densite"], bins)

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(11, 8.6), dpi=300, basemap=False, title="", verbose=False)
for k, sub in regions.groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="white", linewidth=0.8, alpha=1)
for _, r in regions.iterrows():
    p = r.geometry.representative_point()
    m.add_text(f"{r['densite']:.0f}", (p.x, p.y), fontsize=9, color="#1d1d1d",
               outline_width=2, outline_color="white", ha="center", fontproperties=f_texte)
w, s, e, n = regions.total_bounds
m.set_extent([w - 0.15, e + 0.15, s - 0.15, n + 0.15])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=100, fontsize=7, location="lower right")
items = [(f"{lab} hab./km²", c) for lab, c in zip(labels, colors)][::-1]
m.add_custom_text("Densité", (0.05, 0.70), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.635), to="fig", rect_width=0.02, rect_height=0.03,
                    y_step=0.045, label_dx=0.028, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="white")
m.add_frame(
    "Où vivent les Sénégalais ?",
    subtitle="Densité de population par région en 2020, en habitants par km² (valeur sur la carte). "
             "Population WorldPop sommée dans chaque région ; Dakar concentre l'essentiel de la densité.",
    source="Source : WorldPop 2020 (ajusté ONU), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.27, 0.10, 0.67, 0.72),                   # colonne de gauche pour la légende
)
m.save("densite-senegal.png", dpi=300)
print(regions[["shapeName", "densite"]].sort_values("densite"))
