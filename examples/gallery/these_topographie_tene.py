# Extrait simplifié du script de la thèse (carte_topographique_tene.py).
# Les données du projet (limites de la forêt et du dispositif, MNT FABDEM rééchantillonné)
# ne sont pas publiées : adaptez les chemins à vos propres couches.
import numpy as np
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
from matplotlib.colors import LightSource
from scipy.ndimage import gaussian_filter
import cartopy.crs as ccrs
from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter
from cartograpy.mapper import Map

L, UTM = 32630, ccrs.UTM(30)                       # WGS 84 / UTM 30 N
E = (206800., 710100., 242100., 733800.)           # emprise (x0, y0, x1, y1) en mètres
pas = 30
z = np.load("donnees/fabdem30_utm.npy")            # MNT FABDEM V1-2, 30 m, en UTM 30 N
fc = gpd.read_file("donnees/limite_foret_classee_tene.geojson").to_crs(L)
disp = gpd.read_file("donnees/limite_dispositif.gpkg").to_crs(L)
parc = gpd.read_file("donnees/parcelles_dispositif.gpkg").to_crs(L)
riviere = gpd.read_file("donnees/affluents_tene.geojson").to_crs(L)

# --- Teintes hypsométriques par classes de 10 m et ombrage --------------------------
bornes = list(range(130, 260, 10)) + [275, 300, 350, 400, 460]
cols = ["#5E9E5C", "#76AD62", "#8FBC6A", "#A8C873", "#C0D37E", "#D5DC8A", "#E5DF96",
        "#EED79A", "#EBC98C", "#E2B77C", "#D6A26C", "#C98E60", "#B97B57", "#A86B50",
        "#946052", "#8A6A66", "#A39895"]
cmap = mcolors.ListedColormap(cols[:len(bornes) - 1])
norm = mcolors.BoundaryNorm(bornes, cmap.N)
zz = np.where(np.isnan(z), np.nanmin(z), z)
rgb = LightSource(azdeg=315, altdeg=40).shade(zz, cmap=cmap, norm=norm, blend_mode="soft",
                                              vert_exag=6, dx=pas, dy=pas)

# --- Carte cartograpy en projection UTM, format A4 paysage -----------------------------
m = Map(figsize=(11.69, 8.27), projection=UTM, data_crs=f"EPSG:{L}", basemap=False, dpi=220)
ax, fig = m.ax, m.fig
ext = [E[0], E[2], E[1], E[3]]
ax.set_position([0.055, 0.085, 0.655, 0.83])
ax.set_extent(ext, crs=UTM)
ax.imshow(rgb, extent=ext, origin="upper", transform=UTM, zorder=1, interpolation="bilinear")

# courbes de niveau sur le MNT lissé : intermédiaires (10 m) et maîtresses cotées (50 m)
X = np.linspace(E[0] + pas / 2, E[2] - pas / 2, z.shape[1])
Y = np.linspace(E[3] - pas / 2, E[1] + pas / 2, z.shape[0])
zs = gaussian_filter(zz, 1.2)
ax.contour(X, Y, zs, levels=[l for l in range(140, 460, 10) if l % 50], colors="#6B4E2E",
           linewidths=0.25, alpha=0.55, transform=UTM, zorder=2)
cm = ax.contour(X, Y, zs, levels=list(range(150, 460, 50)), colors="#5A3E22",
                linewidths=0.6, alpha=0.85, transform=UTM, zorder=2)
ax.clabel(cm, fmt="%d", fontsize=7, inline=True)

# hydrographie, forêt classée, dispositif et ses 25 parcelles
ax.add_geometries(riviere.geometry, crs=UTM, facecolor="none", edgecolor="#1B5E9C", linewidth=1.4, zorder=5)
ax.add_geometries(fc.geometry, crs=UTM, facecolor="none", edgecolor="#1E5E20", linewidth=1.1, zorder=7)
ax.add_geometries(parc.geometry, crs=UTM, facecolor="none", edgecolor="#222222", linewidth=0.35, zorder=8)
ax.add_geometries(disp.geometry, crs=UTM, facecolor="none", edgecolor="#B22222", linewidth=1.5, zorder=8)

# graticule en degrés-minutes (points cardinaux à la française) et flèche du nord cartograpy
g = ax.gridlines(draw_labels=True, crs=ccrs.PlateCarree(), xlocs=np.arange(-5.70, -5.25, 0.05),
                 ylocs=np.arange(6.40, 6.70, 0.05), color="#555555", linestyle="--",
                 linewidth=0.3, alpha=0.6)
g.top_labels = g.right_labels = False
g.xformatter = LongitudeFormatter(dms=True, cardinal_labels={"west": "O", "east": "E"})
g.yformatter = LatitudeFormatter(dms=True)
m.add_north_arrow(arrow=1, style="simple", location="upper right", scale=0.11)

# (dans la thèse : localités, routes, cours d'eau BNETD/OCHA, points cotés, échelle graphique,
#  carte de situation, légende et barre des altitudes dans la colonne de droite)
fig.savefig("carte-topographique-tene.png", dpi=220, bbox_inches=None, facecolor="white")
