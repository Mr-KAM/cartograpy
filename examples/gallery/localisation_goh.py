import cartograpy as cp
from cartograpy.data import Bound

bound = Bound()
world = bound.get_world("country")
africa = world[world["continent"] == "Africa"]
regions = bound.get_admin("CIV", adm=2)
goh = regions[regions["shapeName"] == "Goh"]

# sous-préfectures du Gôh ; certains noms ADM3 arrivent mal encodés (« OumÃ© ») : on les répare
sp = bound.get_admin("CIV", adm=3)
sp = sp[sp.representative_point().within(goh.geometry.iloc[0])].copy()
sp["nom"] = sp["shapeName"].map(lambda s: s.encode("latin-1").decode("utf-8") if "Ã" in s else s)

# --- Carte de localisation en chaîne : Afrique -> Côte d'Ivoire -> zone d'étude --
sm = cp.ChainSituationMap(figsize=(11, 6.5), title="Zone d'étude : région du Gôh",
                          side="left", highlight_color="#d4a017", dpi=300)
sm.add_context(africa, highlight=africa[africa["iso3"] == "CIV"], title="Afrique")
sm.add_context(regions, highlight=goh, title="Côte d'Ivoire")
sm.add_main_layer(sp, facecolor="#f3ead2", edgecolor="#6b5a2e", linewidth=0.7,
                  label_column="nom", fontsize=8)
sm.add_main_layer(sp[sp["nom"] == "Oumé"], facecolor="#d4a017", edgecolor="#6b5a2e",
                  linewidth=0.9, label="Sous-préfecture d'Oumé")
sm.add_north_arrow()
sm.add_scale_bar()
sm.add_legend(loc="lower right")
sm.add_source("Limites : geoBoundaries (Runfola et al. 2020) · Natural Earth")
sm.save("localisation-goh.png", dpi=300)
print(sp["nom"].tolist())
