"""Workflow 2 — choropleth (boundaries joined to an indicator table), with cartograpy."""
import geopandas as gpd
import pandas as pd

from cartograpy.mapper import Map


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts").merge(pd.read_csv(csv), on="shapeName")
    m = Map(figsize=(8, 8), basemap=False)
    m.add_polygons_choropleth(districts, "area_km2", label_column="shapeName", cmap="YlGn",
                              label_size=7, title="Superficie (km²)")
    m.add_gridlines()
    m.add_title("Superficie des districts de Côte d'Ivoire")
    m.save(out, dpi=150, legend=False)
