import numpy as np
import cartograpy as cp
from cartograpy.data import Bound, OSM
from cartograpy.mapper import make_hex_grid
from cartograpy.processing import VectorTools

# --- Mêmes données que la carte statique « Accès aux centres de santé » ----------
zone = Bound().get_admin("CIV", adm=2)
zone = zone[zone["shapeName"] == "District Autonome D'Abidjan"]
sante = OSM().get_data(zone, {"amenity": ["hospital", "clinic"]}).to_crs(4326)
sante["geometry"] = sante.geometry.representative_point()
sante = sante[sante.within(zone.geometry.iloc[0])]
sante["nom"] = sante["name"].fillna("sans nom")
sante["type"] = sante["amenity"].map({"hospital": "hôpital", "clinic": "clinique"})

utm = zone.estimate_utm_crs()
hexes = make_hex_grid(zone.to_crs(utm), hex_size=500)
hexes = hexes[hexes.intersects(zone.to_crs(utm).geometry.iloc[0])]
centres = hexes.copy()
centres["geometry"] = hexes.centroid
dist = VectorTools(centres).distance_to_nearest(sante.to_crs(utm), column_name="d_km", unit="km")
hexes["distance (km)"] = dist.gdf["d_km"].round(2).values
hexes = hexes.to_crs(4326)[["distance (km)", "geometry"]]

# --- Carte web : fond clair, hexagones, centres regroupés, plein écran ---------------
web = cp.WebMap(location=(5.36, -4.0), zoom_start=10, tiles="OpenStreetMap", height="560px")
web.add_layer(hexes, column="distance (km)", cmap="YlOrRd", name="Distance au centre le plus proche",
              tooltip_columns=["distance (km)"], fill_opacity=0.55, weight=0)
web.add_cluster(sante[["nom", "type", "geometry"]], tooltip_columns=["nom", "type"],
                name="Hôpitaux et cliniques (OSM)")
web.add_fullscreen()
web.add_layer_control()
web.fit_bounds(zone)
web.save("webmap-sante-abidjan.html")
