"""Workflow 2 — choropleth (boundaries joined to an indicator table), with GeoPandas + Cartopy + Matplotlib."""
import cartopy.crs as ccrs
import geopandas as gpd
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import pandas as pd


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts").merge(pd.read_csv(csv), on="shapeName")
    fig = plt.figure(figsize=(8, 8))
    ax = fig.add_subplot(projection=ccrs.PlateCarree())
    districts.plot(ax=ax, column="area_km2", cmap="YlGn", edgecolor="black", linewidth=0.5,
                   transform=ccrs.PlateCarree(), legend=True,
                   legend_kwds={"label": "Superficie (km²)", "shrink": 0.8})
    for _, row in districts.iterrows():
        pt = row.geometry.representative_point()
        ax.text(pt.x, pt.y, f"{row['shapeName']}\n{row['area_km2']:,.0f}", fontsize=7, ha="center",
                va="center", transform=ccrs.PlateCarree(),
                path_effects=[pe.withStroke(linewidth=2, foreground="white")])
    minx, miny, maxx, maxy = districts.total_bounds
    ax.set_extent([minx - 0.5, maxx + 0.5, miny - 0.5, maxy + 0.5], crs=ccrs.PlateCarree())
    gl = ax.gridlines(draw_labels=True, linestyle="--", linewidth=0.5, color="gray")
    gl.top_labels = gl.right_labels = False
    ax.set_title("Superficie des districts de Côte d'Ivoire", fontsize=16)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
