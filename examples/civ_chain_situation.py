"""Chained location map: Africa -> West Africa -> Côte d'Ivoire -> District
Autonome de Yamoussoukro and its sub-prefectures.

Data: geoBoundaries (ADM0, ADM1, ADM3) through cartograpy.Bound.

    python examples/civ_chain_situation.py [--side left|right|top|bottom] [--out FILE]
"""

import argparse

import geopandas as gpd

from cartograpy import ChainSituationMap
from cartograpy.data import Bound

WEST_AFRICA = ["CIV", "GHA", "LBR", "GIN", "MLI", "BFA", "SEN", "GMB", "GNB",
               "SLE", "TGO", "BEN", "NER", "NGA", "MRT"]


def _fix_encoding(name):
    """Some geoBoundaries ADM3 names arrive double-encoded ("AttiÃ©gouakro")."""
    try:
        return name.encode("latin1").decode("utf8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def main(side="left", out="civ_chain_situation.png"):
    bound = Bound()
    africa = bound.get_countries_by_continent("Africa")
    west = africa[africa.shapeISO.isin(WEST_AFRICA)]
    districts = bound.get_admin("CIV", adm=1)
    yamoussoukro = districts[districts.shapeName == "District Autonome De Yamoussoukro"]

    sp = bound.get_admin("CIV", adm=3)
    inside = gpd.sjoin(sp.assign(geometry=sp.representative_point()),
                       yamoussoukro[["geometry"]], predicate="within").index
    sp = sp.loc[inside].copy()
    sp["nom"] = sp["shapeName"].map(_fix_encoding)

    csm = ChainSituationMap(figsize=(9.5, 6.5), side=side,
                            title="Sous-préfectures du District Autonome de Yamoussoukro")
    # Each box highlights the area of the next one (auto_highlight): West Africa
    # on Africa, Côte d'Ivoire on West Africa, the district on Côte d'Ivoire.
    csm.add_context(africa, title="Afrique", extent=(-20, 55, -36, 38))
    csm.add_context(west, title="Afrique de l'Ouest")
    csm.add_context(districts, title="Côte d'Ivoire – districts")
    csm.add_main_layer(sp, label="Sous-préfectures", label_column="nom")
    csm.add_main_layer(yamoussoukro, facecolor="none", edgecolor="#b30000",
                       linewidth=1.6, label="Limite du district")
    csm.add_gridlines()
    csm.add_north_arrow().add_scale_bar().add_legend()
    csm.add_source("Source : geoBoundaries ; réalisation : cartograpy")
    csm.save(out, dpi=300)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--side", default="left", choices=["left", "right", "top", "bottom"])
    p.add_argument("--out", default="civ_chain_situation.png")
    a = p.parse_args()
    print(main(a.side, a.out))
