import cartograpy as cp
from cartograpy.data import Bound

# --- 1. Zone : sous-préfecture de Soubré, cœur de la « boucle du cacao » ------
zone = Bound().get_admin("CIV", adm=3)
zone = zone[zone["shapeName"].str.contains("Soubr")]

# --- 2. Occupation du sol ESA WorldCover 2021 (10 m) --------------------------
lc = cp.LandCover("worldcover", lang="fr")
stats = lc.statistics(zone, year=2021, unit="km2", resolution=30)   # 30 m suffit pour les surfaces
print(stats)

# --- 3. Carte prête à publier : légende, échelle, nord, pourcentages ----------
m = lc.plot(zone, year=2021, resolution=30, percent=True, width=8,
            title="Occupation du sol, sous-préfecture de Soubré (ESA WorldCover 2021)")
m.save("cacao-soubre.png", dpi=300)
