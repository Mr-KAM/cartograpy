import numpy as np
import cartograpy as cp
from cartograpy.data import Bound, DEM
from cartograpy.processing import RasterTools

# --- 1. Zone et MNT SRTM ~30 m -------------------------------------------------
zone = Bound().get_admin("CIV", adm=2)
zone = zone[zone["shapeName"] == "Tonkpi"]
w, s, e, n = zone.total_bounds
tif = str(DEM(work_dir="_dem").download((w - 0.02, s - 0.02, e + 0.02, n + 0.02),
                                       out_tif="_dem/tonkpi.tif"))

# --- 2. Pente en %, détourée à la zone -----------------------------------------
pente = np.tan(np.radians(DEM.slope(tif, degrees=True))) * 100
rt = RasterTools(tif).mask_raster(zone, invert=False)
alt = rt.data[0].astype("float32")
dehors = alt == rt.profile.get("nodata")
pente[dehors] = np.nan
left, bottom, right, top = rt.get_raster_info()["bounds"]
extent = [left, right, bottom, top]

# --- 3. Classes de pente utilisées en aménagement et en conservation des sols --
bins = [2, 8, 15, 30]
labels = ["0 - 2 % : plat", "2 - 8 % : faible", "8 - 15 % : modérée",
          "15 - 30 % : forte", "plus de 30 % : très forte"]
classes = np.where(np.isnan(pente), np.nan, np.digitize(pente, bins)).astype("float32")
part = [np.sum(classes == k) / np.sum(~np.isnan(classes)) * 100 for k in range(5)]
colors = ["#eef5dc", "#a6d96a", "#fdae61", "#f46d43", "#a50026"]
cmap = cp.to_cmap(colors, cmap_type="discrete")

hs = DEM.hillshade(tif, azimuth=315, altitude=40, z_factor=2)
hs[dehors] = np.nan

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(11, 8.4), dpi=300, basemap=False, title="", verbose=False)
m.add_raster(raster_array=classes, extent=extent, cmap=cmap, vmin=-0.5, vmax=4.5,
             alpha=1, show_colorbar=False)
m.add_raster(raster_array=hs, extent=extent, cmap="gray", vmin=0, vmax=255,
             alpha=0.2, show_colorbar=False)
m.add_polygons(zone, facecolor="none", edgecolor="#333", linewidth=0.7, alpha=1)
m.set_extent([left, right, bottom, top])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=10, fontsize=7, location="lower right")
items = [(f"{lab}  ({p:.0f} %)", c) for lab, c, p in zip(labels, colors, part)]
m.add_custom_text("Pente (part de la surface)", (0.05, 0.70), to="fig", fontsize=9.5,
                  font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.64), to="fig", rect_width=0.02, rect_height=0.028,
                    y_step=0.045, label_dx=0.03, label_dy=0.005, fontsize=9, font=f_texte)
m.add_frame(
    "Les pentes du pays de Man",
    subtitle="Classes de pente calculées sur le MNT SRTM (~30 m), département de Tonkpi. "
             f"Un tiers de la surface ({part[3] + part[4]:.0f} %) dépasse 15 % de pente.",
    source="Source : NASA SRTM (Farr et al. 2007), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    theme="white", title_font=f_titre, text_font=f_texte,
    map_rect=(0.30, 0.10, 0.64, 0.72),
)
m.save("pentes-man.png", dpi=300)
print([round(p, 1) for p in part])
