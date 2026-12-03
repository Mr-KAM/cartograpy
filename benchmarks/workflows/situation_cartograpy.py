"""Workflow 3 — situation map (north arrow, scale bar, circular inset), with cartograpy."""
import cartopy.crs as ccrs
import geopandas as gpd

from cartograpy.mapper import Map

UTM30N = ccrs.TransverseMercator(central_longitude=-3, false_easting=500_000, scale_factor=0.9996,
                                 globe=ccrs.Globe(datum="WGS84", ellipse="WGS84"))


def run(gpkg, csv, out):
    districts = gpd.read_file(gpkg, layer="districts")
    africa = gpd.read_file(gpkg, layer="africa")
    m = Map(figsize=(8, 8), projection=UTM30N, basemap=False)
    m.add_polygons(districts, facecolor="lightyellow", edgecolor="black", alpha=1)
    m.add_north_arrow(location="upper right")
    m.add_scale_bar(style="ticks")
    m.add_inset(data=districts, on=africa, zoom_to_on=True, circular=True, to="fig",
                position=(0.70, 0.20), box_color="black", box_linewidth=1)
    m.add_title("Situation de la Côte d'Ivoire")
    m.save(out, dpi=150, legend=False)
