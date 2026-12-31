import cartograpy as cp
from cartograpy.data import Bound, Hydro

# --- 1. Bassins HydroBASINS (niveau 3) et grands fleuves d'Afrique de l'Ouest -----
hydro = Hydro()
bbox = (-18.0, 3.5, 16.5, 25.0)                       # (ouest, sud, est, nord)
# .cx[...] garde les entités qui touchent l'emprise (sélection GeoPandas)
bassins = hydro.basins("af", level="03", output_dir="_hydro").cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
fleuves = hydro.rivers("af", output_dir="_hydro").cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
fleuves = fleuves[fleuves["ORD_FLOW"] <= 4]           # les plus gros débits seulement
pays = Bound().get_world("country")

# --- 2. Une couleur par bassin, fleuves en blanc par-dessus -------------------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
palette = cp.load_cmap("tab20")
bassins = bassins.sort_values("SUB_AREA", ascending=False).reset_index(drop=True)

m = cp.Map(figsize=(11, 8.2), dpi=300, basemap=False, title="", verbose=False)
for i, row in bassins.iterrows():
    m.add_polygons(bassins.iloc[[i]], facecolor=palette((i % 20) / 19), edgecolor="white",
                   linewidth=0.8, alpha=0.45)
m.add_polygons(pays, facecolor="none", edgecolor="#8a8a8a", linewidth=0.3, alpha=0.7,
               linestyle=":")
for flow, sub in fleuves.groupby("ORD_FLOW"):
    m.add_lines(sub, color="#1f5f8b", linewidth=2.2 - 0.4 * flow, alpha=0.9)
m.set_extent([bbox[0], bbox[2], bbox[1], bbox[3]])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=500, fontsize=7, location="lower left")
for x, y, nom in [(-4.5, 14.6, "Niger"), (5.6, 11.2, "Niger"), (-13.2, 15.2, "Sénégal"),
                  (-0.8, 10.2, "Volta"), (14.3, 13.4, "Lac Tchad")]:
    m.add_text(nom, (x, y), fontsize=8.5, color="#173f5f", outline_width=2,
               outline_color="white", fontproperties=f_texte)
m.add_frame(
    "Les grands bassins versants d'Afrique de l'Ouest",
    subtitle="Bassins HydroBASINS de niveau 3 (une couleur par bassin) et cours d'eau HydroRIVERS "
             "aux plus forts débits. Les frontières nationales, en pointillés, ne suivent pas les bassins.",
    source="Source : HydroSHEDS / HydroBASINS et HydroRIVERS (Lehner & Grill 2013), Natural Earth",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.07, 0.11, 0.86, 0.68),
)
m.save("bassins-afrique-ouest.png", dpi=300)
print(len(bassins), len(fleuves))
