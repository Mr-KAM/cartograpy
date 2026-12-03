"""Workflow 1 — boundary base map, with GeoPandas + Cartopy + Matplotlib."""
import cartopy.crs as ccrs
import geopandas as gpd
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts")
    fig = plt.figure(figsize=(8, 8))
    ax = fig.add_subplot(projection=ccrs.PlateCarree())
    districts.plot(ax=ax, facecolor="lightyellow", edgecolor="black", transform=ccrs.PlateCarree())
    for name, pt in zip(districts["shapeName"], districts.representative_point()):
        ax.text(pt.x, pt.y, name, fontsize=7, ha="center", va="center", transform=ccrs.PlateCarree(),
                path_effects=[pe.withStroke(linewidth=2, foreground="white")])
    minx, miny, maxx, maxy = districts.total_bounds
    ax.set_extent([minx - 0.5, maxx + 0.5, miny - 0.5, maxy + 0.5], crs=ccrs.PlateCarree())
    gl = ax.gridlines(draw_labels=True, linestyle="--", linewidth=0.5, color="gray")
    gl.top_labels = gl.right_labels = False
    ax.set_title("Districts de Côte d'Ivoire", fontsize=16)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
