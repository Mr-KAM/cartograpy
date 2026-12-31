import numpy as np
import cartograpy as cp
from cartograpy.data import Bound, DEM
from cartograpy.processing import RasterTools

# --- 1. Rwanda : frontière, provinces et MNT SRTM ~30 m ---------------------------
bound = Bound()
rwa = bound.get_admin("RWA", adm=0)
provinces = bound.get_admin("RWA", adm=1)
w, s, e, n = rwa.total_bounds
tif = str(DEM(work_dir="_dem").download((w - 0.05, s - 0.05, e + 0.05, n + 0.05),
                                       out_tif="_dem/rwanda.tif"))

# --- 2. Altitude détourée au pays, ombrage du relief ---------------------------------
rt = RasterTools(tif).mask_raster(rwa, invert=False)
alt = rt.data[0].astype("float32")
alt[alt == rt.profile.get("nodata")] = np.nan
left, bottom, right, top = rt.get_raster_info()["bounds"]
extent = [left, right, bottom, top]
hs = DEM.hillshade(tif, azimuth=315, altitude=35, z_factor=1.5)
hs[np.isnan(alt)] = np.nan
pente = np.tan(np.radians(DEM.slope(tif)))[~np.isnan(alt)] * 100

# --- 3. Carte hypsométrique ----------------------------------------------------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
hypso = cp.to_cmap(["#3b7a57", "#8db27a", "#d9d2a0", "#c79a5b", "#8c5a3c", "#f2efe9"],
                   cmap_type="continuous")
lo, hi = np.nanpercentile(alt, [1, 99.5])

m = cp.Map(figsize=(11, 8.6), dpi=300, basemap=False, title="", verbose=False)
m.add_raster(raster_array=alt, extent=extent, cmap=hypso, vmin=lo, vmax=hi, alpha=1,
             show_colorbar=False)
m.add_raster(raster_array=hs, extent=extent, cmap="gray", vmin=0, vmax=255, alpha=0.45,
             show_colorbar=False)
m.add_polygons(provinces, facecolor="none", edgecolor="#3a3a3a", linewidth=0.4, alpha=0.7)
m.add_polygons(rwa, facecolor="none", edgecolor="#1d1d1d", linewidth=0.9, alpha=1)
m.set_extent([left, right, bottom, top])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=20, fontsize=7, location="lower left")
paliers = np.linspace(lo, hi, 6)
items = [(f"{v:,.0f} m".replace(",", " "), hypso((v - lo) / (hi - lo))) for v in paliers][::-1]
m.add_custom_text("Altitude", (0.05, 0.70), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.635), to="fig", rect_width=0.02, rect_height=0.03,
                    y_step=0.045, label_dx=0.028, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_frame(
    "Le pays des mille collines",
    subtitle=f"Relief du Rwanda d'après le MNT SRTM (~30 m), de {np.nanmin(alt):.0f} à {np.nanmax(alt):.0f} m. "
             f"La moitié du territoire a une pente supérieure à {np.median(pente):.0f} %.",
    source="Source : NASA SRTM (Farr et al. 2007), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.24, 0.10, 0.70, 0.72),
)
m.save("relief-rwanda.png", dpi=300)
print(np.nanmin(alt), np.nanmax(alt), np.median(pente))
