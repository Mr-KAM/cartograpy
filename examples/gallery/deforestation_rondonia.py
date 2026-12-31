import cartograpy as cp

# --- 1. Zone : un carré de 0,8° autour d'Ariquemes (Rondônia, Amazonie brésilienne) --
zone = (-63.55, -10.25, -62.75, -9.45)                # (ouest, sud, est, nord)

# --- 2. Occupation du sol ESA WorldCover 2021, statistiques et carte ---------------------
lc = cp.LandCover("worldcover", lang="fr")
stats = lc.statistics(zone, year=2021, unit="km2", resolution=30)
print(stats)
foret = stats.set_index("class").loc["Couvert arboré", "percent"]

m = lc.plot(zone, year=2021, resolution=30, percent=True, width=10, title="", grid=True)
f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m.add_frame(
    "La déforestation « en arête de poisson » en Rondônia",
    subtitle=f"Autour d'Ariquemes, les pâturages (herbages) ouverts le long des routes découpent la forêt "
             f"en bandes parallèles. Le couvert arboré n'occupe plus que {foret:.0f} % de la zone.",
    source="Source : ESA WorldCover 10 m 2021 v200 (Zanaga et al. 2022)",
    credit="Carte : A. C. Kambou · cartograpy",
    theme="white", title_font=f_titre, text_font=f_texte,
    map_rect=(0.06, 0.10, 0.62, 0.72),
)
m.save("deforestation-rondonia.png", dpi=300)
