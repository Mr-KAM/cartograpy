import cartograpy as cp
from cartograpy.data import Bound

# --- 1. Zone : sous-préfecture de Soubré, cœur de la « boucle du cacao » ------
zone = Bound().get_admin("CIV", adm=3)
zone = zone[zone["shapeName"] == "Soubre"]

# --- 2. Occupation du sol ESA WorldCover 2021 (10 m) --------------------------
lc = cp.LandCover("worldcover", lang="fr")
stats = lc.statistics(zone, year=2021, unit="km2", resolution=30)   # 30 m suffit pour les surfaces
print(stats)

# --- 3. Carte prête à publier (légende avec %, échelle, nord), puis cadre --------
m = lc.plot(zone, year=2021, resolution=30, percent=True, width=10, title="", grid=True)
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m.add_frame(
    "Occupation du sol dans la sous-préfecture de Soubré",
    subtitle="Le couvert arboré domine (61 %) et les terres cultivées sont presque absentes : "
             "WorldCover confond les cacaoyères ombragées avec la forêt.",
    source="Source : ESA WorldCover 10 m 2021 v200 (Zanaga et al. 2022), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    theme="white", title_font=f_titre, text_font=f_texte,
    map_rect=(0.05, 0.10, 0.62, 0.74),
)
m.save("cacao-soubre.png", dpi=300)
