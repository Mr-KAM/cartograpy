import numpy as np
import shapely
import cartograpy as cp
from cartograpy.data import Bound, Climate
from cartograpy.processing import clip_gdf_by_mask

# Carte de la pluie (voir « La pluie, de la savane à la forêt »), puis traduite
# --- 1. Pluie moyenne annuelle 2001-2020, grille NASA POWER ---------------------
civ = Bound().get_admin("CIV", adm=0)
w, s, e, n = civ.total_bounds
clim = Climate().get_region((w - 0.5, s - 0.5, e + 0.5, n + 0.5), start=2001, end=2020,
                            parameters=["PRECTOTCORR"], temporal="climatology")
ann = clim[clim["date"] == "ANN"].copy()
ann["mm_an"] = ann["value"] * 365.25                 # mm/jour -> mm/an

# --- 2. Chaque valeur couvre une maille de 0,5° x 0,625° : on dessine la maille --
dx, dy = 0.625 / 2, 0.5 / 2
ann["geometry"] = shapely.box(ann.geometry.x - dx, ann.geometry.y - dy,
                              ann.geometry.x + dx, ann.geometry.y + dy)
cells = clip_gdf_by_mask(ann, civ)                   # mailles découpées à la frontière

# --- 3. Classes de 150 mm et carte ------------------------------------------------
bins = np.arange(1050, 2000, 150)                     # 1050, 1200, ..., 1950
labels = ["moins de 1 050"] + [f"{a:,} - {b:,}".replace(",", " ") for a, b in zip(bins[:-1], bins[1:])] + ["plus de 1 950"]
cells["classe"] = np.digitize(cells["mm_an"], bins)
rain = cp.to_cmap(["#f3e3b5", "#c9d98f", "#7fbf7b", "#2f9e8f", "#1f6f9e", "#2b3f8c"],
                  cmap_type="continuous")
colors = [rain(i / (len(labels) - 1)) for i in range(len(labels))]

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(11, 8.6), dpi=300, basemap=False, title="", verbose=False)
for k, sub in cells.groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="#f7f5f0", linewidth=0.6, alpha=1)
m.add_polygons(civ, facecolor="none", edgecolor="#1d1d1d", linewidth=0.8, alpha=1)
m.set_extent([w - 0.15, e + 0.15, s - 0.15, n + 0.15])
m.add_gridlines(top_right=True, lang="fr", fontsize=7, color="#bdbdbd", linewidth=0.4)
m.add_north_arrow(location="upper right", scale=0.3)
m.add_scale_bar(style="ticks", length=100, fontsize=7, location="lower right")
items = [(f"{lab} mm", c) for lab, c in zip(labels, colors)][::-1]
m.add_custom_text("Pluie annuelle", (0.05, 0.70), to="fig", fontsize=9.5, font=f_titre, ha="left")
m.add_swatch_legend(items, xy=(0.05, 0.635), to="fig", rect_width=0.02, rect_height=0.03,
                    y_step=0.045, label_dx=0.028, label_dy=0.006, fontsize=9, font=f_texte,
                    edgecolor="#f7f5f0")
m.add_frame(
    "La pluie, de la savane à la forêt",
    subtitle="Pluie moyenne annuelle en Côte d'Ivoire, 2001-2020. Chaque case est une maille "
             "de la grille NASA POWER (0,5° x 0,625°), découpée à la frontière.",
    source="Source : NASA Langley POWER Project (PRECTOTCORR), geoBoundaries",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
    map_rect=(0.27, 0.10, 0.67, 0.72),                   # colonne de gauche pour la légende
)
# --- 4. La même carte en quatre langues -----------------------------------------------
# Le dictionnaire intégré traduit légende, source et crédit ; on donne le titre et
# le sous-titre avec extra={...}.
TITRE = "La pluie, de la savane à la forêt"
SOUS_TITRE = ("Pluie moyenne annuelle en Côte d'Ivoire, 2001-2020. Chaque case est une maille "
              "de la grille NASA POWER (0,5° x 0,625°), découpée à la frontière.")
textes = {
    "en": ("Rainfall, from savanna to forest",
           "Mean annual rainfall in Côte d'Ivoire, 2001-2020. Each square is a cell of the "
           "NASA POWER grid (0.5° x 0.625°), clipped to the border."),
    "es": ("La lluvia, de la sabana al bosque",
           "Lluvia media anual en Costa de Marfil, 2001-2020. Cada casilla es una celda de la "
           "cuadrícula NASA POWER (0,5° x 0,625°), recortada en la frontera."),
    "pt": ("A chuva, da savana à floresta",
           "Precipitação média anual na Costa do Marfim, 2001-2020. Cada quadrado é uma célula "
           "da grade NASA POWER (0,5° x 0,625°), recortada na fronteira."),
    "ar": ("الأمطار، من السافانا إلى الغابة",
           "متوسط الهطول السنوي في ساحل العاج، 2001-2020. كل مربع خلية من شبكة NASA POWER."),
}
for lang, (titre, sous_titre) in textes.items():
    m.translate(lang, extra={TITRE: titre, SOUS_TITRE: sous_titre})
    m.save(f"pluie-civ-{lang}.png", dpi=200)

# planche de comparaison (Pillow)
from PIL import Image
vues = [Image.open(f"pluie-civ-{lang}.png") for lang in ("en", "es", "pt", "ar")]
w_, h_ = vues[0].size
planche = Image.new("RGB", (2 * w_, 2 * h_), "white")
for i, v in enumerate(vues):
    planche.paste(v, ((i % 2) * w_, (i // 2) * h_))
planche.save("traduction-pluie.png")
