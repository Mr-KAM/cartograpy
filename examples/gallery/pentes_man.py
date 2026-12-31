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

font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(8, 9), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("white")
m.add_raster(raster_array=classes, extent=extent, cmap=cmap, vmin=-0.5, vmax=4.5,
             alpha=1, show_colorbar=False)
m.add_raster(raster_array=hs, extent=extent, cmap="gray", vmin=0, vmax=255,
             alpha=0.2, show_colorbar=False)
m.add_polygons(zone, facecolor="none", edgecolor="#333", linewidth=0.7, alpha=1)
m.set_extent(extent)
m.hide_gridline()
items = [(f"{lab}  ({p:.0f} %)", c) for lab, c, p in zip(labels, colors, part)]
m.add_swatch_legend(items, xy=(0.66, 0.30), to="fig", rect_width=0.025, rect_height=0.022,
                    y_step=0.03, label_dx=0.032, label_dy=0.005, fontsize=8.5, font=font_text)
m.add_custom_text("LES PENTES DU PAYS DE MAN", (0.5, 0.955), to="fig", fontsize=28,
                  font=font_title, ha="center", va="top")
m.add_custom_text("Classes de pente, MNT SRTM (~30 m), département de Tonkpi · (part de la surface)",
                  (0.5, 0.905), to="fig", fontsize=8.5, font=font_text, ha="center", va="top", color="#444")
m.add_custom_text("Données : NASA SRTM (Farr et al. 2007) · geoBoundaries", (0.5, 0.04), to="fig",
                  fontsize=7.5, font=font_text, ha="center", color="#777")
m.save("pentes-man.png", dpi=300, smart_centering=False, auto_extent=False)
print([round(p, 1) for p in part])
