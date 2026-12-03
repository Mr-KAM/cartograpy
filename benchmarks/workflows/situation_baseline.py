"""Workflow 3 — situation map (north arrow, scale bar, circular inset), with GeoPandas + Cartopy + Matplotlib."""
import cartopy.crs as ccrs
import cartopy.feature as cfeature
import geopandas as gpd
import matplotlib.path as mpath
import matplotlib.pyplot as plt
import numpy as np
from shapely.geometry import box

UTM30N = ccrs.TransverseMercator(central_longitude=-3, false_easting=500_000, scale_factor=0.9996,
                                 globe=ccrs.Globe(datum="WGS84", ellipse="WGS84"))


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts")
    africa = gpd.read_file(gpkg, layer="africa")
    fig = plt.figure(figsize=(8, 8))
    ax = fig.add_subplot(projection=UTM30N)
    districts.plot(ax=ax, facecolor="lightyellow", edgecolor="black", transform=ccrs.PlateCarree())
    minx, miny, maxx, maxy = districts.total_bounds
    ax.set_extent([minx - 0.5, maxx + 0.5, miny - 0.5, maxy + 0.5], crs=ccrs.PlateCarree())

    # North arrow (the map is in UTM: grid north ~ true north over the country)
    ax.annotate("N", xy=(0.93, 0.95), xytext=(0.93, 0.84), xycoords="axes fraction", ha="center",
                fontsize=14, arrowprops={"facecolor": "black", "width": 4, "headwidth": 12})

    # Scale bar: 200 km drawn in projected metres, ticks every 50 km
    x0, x1, y0, y1 = ax.get_extent()
    sx, sy = x0 + 0.05 * (x1 - x0), y0 + 0.05 * (y1 - y0)
    ax.plot([sx, sx + 200_000], [sy, sy], color="black", linewidth=2, transform=UTM30N)
    for d in range(0, 200_001, 50_000):
        ax.plot([sx + d, sx + d], [sy, sy + 8_000], color="black", linewidth=1, transform=UTM30N)
        ax.text(sx + d, sy + 15_000, f"{d // 1000}", ha="center", fontsize=8, transform=UTM30N)
    ax.text(sx + 215_000, sy, "km", va="center", fontsize=9, transform=UTM30N)

    # Circular inset: Africa with the study area framed
    inset = fig.add_axes([0.68, 0.12, 0.25, 0.25], projection=ccrs.PlateCarree())
    ax_minx, ax_miny, ax_maxx, ax_maxy = africa.total_bounds
    inset.set_extent([ax_minx, ax_maxx, ax_miny, ax_maxy], crs=ccrs.PlateCarree())
    inset.add_feature(cfeature.LAND, facecolor="lightgray")
    inset.add_feature(cfeature.OCEAN, facecolor="lightblue")
    africa.plot(ax=inset, facecolor="none", edgecolor="gray", linewidth=0.3, transform=ccrs.PlateCarree())
    inset.add_geometries([box(minx, miny, maxx, maxy)], crs=ccrs.PlateCarree(), facecolor="none",
                         edgecolor="black", linewidth=1)
    theta = np.linspace(0, 2 * np.pi, 100)
    inset.set_boundary(mpath.Path(np.vstack([np.sin(theta), np.cos(theta)]).T * 0.5 + 0.5),
                       transform=inset.transAxes)

    ax.set_title("Situation de la Côte d'Ivoire", fontsize=16)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
