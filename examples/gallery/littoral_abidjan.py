import numpy as np
import shapely
import cartograpy as cp
from cartograpy.data import Bound, DEM, OSM
from cartograpy.processing import RasterTools

# --- 1. Zone, terres émergées et plans d'eau -------------------------------------
bound = Bound()
district = bound.get_admin("CIV", adm=2)
district = district[district["shapeName"] == "District Autonome D'Abidjan"]
w, s, e, n = district.total_bounds
bbox = (w - 0.05, s - 0.06, e + 0.05, n + 0.03)
terre = bound.get_admin("CIV", adm=0)                                  # le reste = océan
eau = OSM().get_data(bbox, {"natural": "water"}, data_type="polygons")  # lagunes, lacs
eau = eau[eau.to_crs(32630).area > 10_000]                              # plus de 1 ha

# --- 2. MNT SRTM, sans la mer ni les lagunes ----------------------------------
tif = str(DEM(work_dir="_dem").download(bbox, out_tif="_dem/abidjan.tif"))
rt = RasterTools(tif).mask_raster(terre, invert=False)
alt = rt.data[0].astype("float32")
alt[(alt == rt.profile.get("nodata")) | (alt <= 0.5)] = np.nan       # 0 m = mer dans SRTM
left, bottom, right, top = rt.get_raster_info()["bounds"]
extent = [left, right, bottom, top]
# coordonnées des centres de pixels, pour enlever les lagunes et lacs
xs = np.linspace(left, right, alt.shape[1]); ys = np.linspace(top, bottom, alt.shape[0])
xx, yy = np.meshgrid(xs, ys)
alt[shapely.contains_xy(eau.union_all(), xx, yy)] = np.nan

# --- 3. Tranches d'altitude : la zone côtière de basse altitude est sous 10 m -----
bins = [5, 10, 20, 40]
labels = ["0 - 5 m", "5 - 10 m", "10 - 20 m", "20 - 40 m", "plus de 40 m"]
colors = ["#d7301f", "#fc8d59", "#fdd49e", "#d9e4c8", "#a6bf8f"]
classes = np.where(np.isnan(alt), np.nan, np.digitize(alt, bins)).astype("float32")
hs = DEM.hillshade(tif, azimuth=315, altitude=35, z_factor=4)
hs[np.isnan(alt)] = np.nan

# part des terres du district sous 10 m (hors plans d'eau)
dans = shapely.contains_xy(district.union_all(), xx, yy) & ~np.isnan(alt)
part_10m = (alt[dans] < 10).mean() * 100

# --- 4. Carte ----------------------------------------------------------------------
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
OCEAN = "#1f3b57"
m = cp.Map(figsize=(11, 7.4), dpi=300, basemap=False, title="", verbose=False)
m.add_raster(raster_array=classes, extent=extent, cmap=cp.to_cmap(colors, cmap_type="discrete"),
             vmin=-0.5, vmax=4.5, alpha=1, show_colorbar=False)
m.add_raster(raster_array=hs, extent=extent, cmap="gray", vmin=0, vmax=255, alpha=0.18,
             show_colorbar=False)
m.add_polygons(eau, facecolor=OCEAN, edgecolor="none", alpha=1)
m.add_polygons(district, facecolor="none", edgecolor="#f7f5f0", linewidth=1, alpha=1)
m.set_extent(extent)
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=10, fontsize=7, location="lower left")
m.add_custom_text("Altitude (SRTM)", (0.795, 0.72), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(list(zip(labels, colors))[::-1] + [("mer et lagunes", OCEAN)],
                    xy=(0.795, 0.665), to="fig", rect_width=0.016, rect_height=0.026,
                    y_step=0.04, label_dx=0.022, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_frame(
    "Abidjan face à la mer : la zone côtière de basse altitude",
    subtitle=f"{part_10m:.0f} % des terres du district (contour blanc) sont à moins de 10 m d'altitude, "
             "le seuil retenu pour définir la zone côtière de basse altitude.",
    source="Source : NASA SRTM (~30 m), © OpenStreetMap, geoBoundaries. "
           "SRTM surestime l'altitude sous le bâti et la végétation.",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.06, 0.12, 0.70, 0.70),
)
m.ax.set_facecolor(OCEAN)                      # la mer = le fond de la carte
m.save("littoral-abidjan.png", dpi=300)
print(round(part_10m, 1), len(eau))
