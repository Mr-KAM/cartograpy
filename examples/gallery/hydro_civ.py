import cartograpy as cp
from cartograpy.data import Bound, Hydro
from cartograpy.processing import clip_gdf_by_mask

# --- 1. Données : frontière nationale + réseau HydroRIVERS d'Afrique -------
civ = Bound().get_admin("CIV", adm=0)
rivers = Hydro().download("af", output_dir="_hydro")          # tout le continent africain

# --- 2. Garder les cours d'eau de Côte d'Ivoire, débit moyen > 0,5 m³/s ----
riv = clip_gdf_by_mask(rivers, civ)
riv = riv[riv["DIS_AV_CMS"] > 0.5].copy()
# épaisseur du trait selon l'ordre de Strahler (1 = ruisseau de tête)
riv["lw"] = 0.15 * riv["ORD_STRA"] ** 1.4

# --- 3. Carte : fond nuit, fleuves en dégradé de bleus ---------------------
font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")

m = cp.Map(figsize=(8, 8), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("#0b1d33")
m.add_polygons(civ, facecolor="#10294a", edgecolor="#3d6b99", linewidth=0.6, alpha=1)
water = cp.to_cmap(["#2b5d8a", "#4f9bd1", "#9fd6ff", "#eaf8ff"], cmap_type="continuous")
top = riv["ORD_STRA"].max()
for order, sub in riv.groupby("ORD_STRA"):                    # plus le fleuve est grand, plus il est clair
    m.add_lines(sub, color=water((order - 1) / (top - 1)),
                linewidth=sub["lw"].iloc[0], alpha=0.95)
m.hide_gridline()
m.add_custom_text("LES FLEUVES DE CÔTE D'IVOIRE", (0.5, 0.95), to="fig",
                  fontsize=30, color="#e8f1fa", font=font_title, ha="center", va="top")
m.add_custom_text("Cours d'eau HydroRIVERS (débit moyen supérieur à 0,5 m³/s), épaisseur selon l'ordre de Strahler",
                  (0.5, 0.89), to="fig", fontsize=9.5, color="#a9c4de", font=font_text,
                  ha="center", va="top")
m.add_custom_text("Données : HydroSHEDS / HydroRIVERS v1.0 (Lehner & Grill 2013) · geoBoundaries",
                  (0.5, 0.04), to="fig", fontsize=8, color="#7f9bb8", font=font_text, ha="center")
m.save("hydro-civ.png", dpi=300)
