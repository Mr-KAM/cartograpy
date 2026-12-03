"""Workflow 1 — boundary base map, with cartograpy."""
import geopandas as gpd

from cartograpy.mapper import Map


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts")
    m = Map(figsize=(8, 8), basemap=False)
    m.add_polygons(districts, facecolor="lightyellow", edgecolor="black", alpha=1)
    m.add_labels(districts, label_column="shapeName", fontsize=7)
    m.add_gridlines()
    m.add_title("Districts de Côte d'Ivoire")
    m.save(out, dpi=150, legend=False)
