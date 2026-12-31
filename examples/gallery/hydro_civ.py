import cartograpy as cp
from cartograpy.data import Bound, Hydro
from cartograpy.processing import clip_gdf_by_mask

# --- 1. Données : frontière nationale + réseau HydroRIVERS d'Afrique -------
civ = Bound().get_admin("CIV", adm=0)
rivers = Hydro().rivers("af", output_dir="_hydro")            # tout le continent africain

# --- 2. Cours d'eau de Côte d'Ivoire, débit moyen supérieur à 0,5 m³/s -------
riv = clip_gdf_by_mask(rivers, civ)
riv = riv[riv["DIS_AV_CMS"] > 0.5]

# --- 3. Carte : plus le cours d'eau est d'ordre élevé, plus il est épais et clair
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
water = cp.to_cmap(["#2b5d8a", "#4f9bd1", "#9fd6ff", "#eaf8ff"], cmap_type="continuous")
top = riv["ORD_STRA"].max()

m = cp.Map(figsize=(9, 10), dpi=300, basemap=False, title="", verbose=False)
m.add_polygons(civ, facecolor="#142640", edgecolor="#3d6b99", linewidth=0.6, alpha=1)
for order, sub in riv.groupby("ORD_STRA"):
    m.add_lines(sub, color=water((order - 1) / (top - 1)),
                linewidth=0.15 * order ** 1.4, alpha=0.95)
w, s, e, n = civ.total_bounds
m.set_extent([w - 0.1, e + 0.1, s - 0.1, n + 0.1])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4, label_color="#9aa3b2")
m.add_north_arrow(location="upper right", scale=0.3, color="#f2f2f2")
m.add_scale_bar(style="ticks", length=100, fontsize=7, location="lower right", color="#f2f2f2")

m.add_frame(
    "Les fleuves de Côte d'Ivoire",
    subtitle="Cours d'eau dont le débit moyen dépasse 0,5 m³/s. L'épaisseur et la clarté du trait "
             "suivent l'ordre de Strahler, du ruisseau de tête au fleuve.",
    source="Source : HydroSHEDS / HydroRIVERS v1.0 (Lehner & Grill 2013), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    theme="dark", title_font=f_titre, text_font=f_texte,
    map_rect=(0.07, 0.10, 0.86, 0.72),
)
m.save("hydro-civ.png", dpi=300)
