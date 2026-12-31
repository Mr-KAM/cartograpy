import numpy as np
import shapely
import cartograpy as cp
from cartograpy.data import Bound, Climate, Hydro
from cartograpy.processing import clip_gdf_by_mask

# --- Données communes ---------------------------------------------------------------
bound = Bound()
civ = bound.get_admin("CIV", adm=0)
districts = bound.get_admin("CIV", adm=1)
w, s, e, n = civ.total_bounds
import pandas as pd
emprise = (w - 0.5, s - 0.5, e + 0.5, n + 0.5)
clim = pd.concat([Climate().get_region(emprise, start=2001, end=2020, parameters=[p],
                                       temporal="climatology")       # un paramètre par requête
                  for p in ("PRECTOTCORR", "T2M")])
ann = clim[clim["date"] == "ANN"].copy()
ann["geometry"] = shapely.box(ann.geometry.x - 0.3125, ann.geometry.y - 0.25,
                              ann.geometry.x + 0.3125, ann.geometry.y + 0.25)
cells = clip_gdf_by_mask(ann, civ)
pluie = cells[cells["parameter"] == "PRECTOTCORR"].assign(v=lambda d: d["value"] * 365.25)
temp = cells[cells["parameter"] == "T2M"].assign(v=lambda d: d["value"])
riv = clip_gdf_by_mask(Hydro().rivers("af", output_dir="_hydro"), civ)
riv = riv[riv["DIS_AV_CMS"] > 2]

def carte(gdf=None, cmap=None, lignes=None, barre=True):
    """Une petite carte de la Côte d'Ivoire, sans habillage."""
    m = cp.Map(figsize=(5, 5), dpi=200, basemap=False, title="", verbose=False)
    if gdf is not None:
        m.add_polygons(gdf, column="v", cmap=cmap, edgecolor="none", alpha=1, legend=barre,
                       legend_kwds={"shrink": 0.7, "orientation": "horizontal", "pad": 0.02}
                       if barre else None)
    m.add_polygons(districts, facecolor="none" if gdf is not None else "#efe8d8",
                   edgecolor="#555", linewidth=0.4, alpha=1)
    if lignes is not None:
        for o, sub in lignes.groupby("ORD_STRA"):
            m.add_lines(sub, color="#2b6ca3", linewidth=0.12 * o ** 1.3)
    m.hide_gridline()
    return m

# --- Planche A4 portrait, modèle « atlas » ----------------------------------------------
planche = cp.Layout("A4", orientation="portrait", template="atlas", nrows=2, ncols=2)
planche.add_map(carte(districts.assign(v=np.arange(len(districts))), "tab20", barre=False),
                caption="Les 14 districts")
planche.add_map(carte(pluie, "YlGnBu"), caption="Pluie annuelle (mm)")
planche.add_map(carte(temp, "OrRd"), caption="Température moyenne (°C)")
planche.add_map(carte(lignes=riv), caption="Cours d'eau principaux")
planche.add_title("La Côte d'Ivoire en quatre cartes", subtitle="Climat 2001-2020 (NASA POWER) et réseau hydrographique, sur une planche A4")
planche.add_source("Sources : geoBoundaries, NASA POWER, HydroSHEDS / HydroRIVERS")
planche.add_credits("Carte : A. C. Kambou · cartograpy")
planche.export("planche-civ.png", dpi=200)
