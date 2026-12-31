import geopandas as gpd
import shapely
import cartograpy as cp
from cartograpy.data import Bound, Climate
from cartograpy.processing import clip_gdf_by_mask

# --- 1. Climatologie mensuelle de la pluie 2001-2020 sur le Burkina Faso ------------
bound = Bound()
bfa = bound.get_admin("BFA", adm=0)
regions = bound.get_admin("BFA", adm=1)
w, s, e, n = bfa.total_bounds
clim = Climate().get_region((w - 0.5, s - 0.5, e + 0.5, n + 0.5), start=2001, end=2020,
                            parameters=["PRECTOTCORR"], temporal="climatology")
mois = clim[clim["date"] != "ANN"].copy()
jours = dict(zip(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"],
                 [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]))
mois["mm"] = mois["value"] * mois["date"].map(jours)              # mm/jour -> mm/mois

# --- 2. Nombre de mois humides (au moins 100 mm) par maille -----------------------------
mois["x"], mois["y"] = mois.geometry.x, mois.geometry.y
humides = (mois.assign(h=mois["mm"] >= 100).groupby(["x", "y"])["h"].sum().reset_index())
humides["geometry"] = shapely.box(humides.x - 0.3125, humides.y - 0.25,
                                  humides.x + 0.3125, humides.y + 0.25)
cells = clip_gdf_by_mask(gpd.GeoDataFrame(humides, crs=4326), bfa)

# --- 3. Carte ----------------------------------------------------------------------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
valeurs = sorted(cells["h"].unique())
cmap = cp.load_cmap("YlGnBu")
couleur = {v: cmap(0.15 + 0.8 * i / max(1, len(valeurs) - 1)) for i, v in enumerate(valeurs)}

m = cp.Map(figsize=(11, 7.6), dpi=300, basemap=False, title="", verbose=False)
for v, sub in cells.groupby("h"):
    m.add_polygons(sub, facecolor=couleur[v], edgecolor="#f7f5f0", linewidth=0.6, alpha=1)
m.add_polygons(regions, facecolor="none", edgecolor="#555", linewidth=0.4, alpha=0.8)
m.add_polygons(bfa, facecolor="none", edgecolor="#1d1d1d", linewidth=0.9, alpha=1)
m.set_extent([w - 0.1, e + 0.1, s - 0.1, n + 0.1])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=100, fontsize=7, location="lower right")
items = [(f"{int(v)} mois", couleur[v]) for v in valeurs][::-1]
m.add_custom_text("Mois humides", (0.05, 0.70), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.635), to="fig", rect_width=0.02, rect_height=0.03,
                    y_step=0.045, label_dx=0.028, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_frame(
    "Combien de mois de pluie au Burkina Faso ?",
    subtitle="Nombre de mois recevant au moins 100 mm de pluie en moyenne (2001-2020), par maille NASA POWER. "
             "La saison des pluies raccourcit du sud-ouest vers le nord sahélien.",
    source="Source : NASA Langley POWER Project (PRECTOTCORR), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.24, 0.11, 0.70, 0.70),
)
m.save("mois-humides-burkina.png", dpi=300)
print(cells["h"].value_counts().sort_index())
