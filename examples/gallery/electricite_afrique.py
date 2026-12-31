import numpy as np
import wbdata
import cartograpy as cp
from cartograpy.data import WorldBank, Bound

# --- 1. Indicateur Banque mondiale : accès à l'électricité (% population), 2023 --
df = WorldBank().get_data({"EG.ELC.ACCS.ZS": "acces"}, country="all", date="2023").reset_index()
iso = {c["name"]: c["id"] for c in wbdata.get_countries() if c["region"]["value"] != "Aggregates"}
df["iso3"] = df["country"].map(iso)
df = df.dropna(subset=["iso3", "acces"])

# --- 2. Jointure avec les frontières des pays d'Afrique ------------------------
world = Bound().get_world("country")
africa = world[world["continent"] == "Africa"]
gdf = africa.merge(df[["iso3", "acces"]], on="iso3", how="left")

# --- 3. Classes de 20 points et carte -----------------------------------------
bins = [20, 40, 60, 80, 99]
labels = ["moins de 20 %", "20 - 40 %", "40 - 60 %", "60 - 80 %", "80 - 99 %", "99 % et plus"]
cmap = cp.to_cmap(["#2a1a3d", "#5b2a6e", "#b2456e", "#ef8a4c", "#f9d057", "#fff6c2"],
                  cmap_type="continuous")
colors = [cmap(i / 5) for i in range(6)]
gdf["classe"] = np.digitize(gdf["acces"], bins)

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(9, 10), dpi=300, basemap=False, title="", verbose=False)
m.add_polygons(gdf[gdf["acces"].isna()], facecolor="#3a3a3a", edgecolor="#0e1420",
               linewidth=0.4, alpha=1)
for k, sub in gdf.dropna(subset=["acces"]).groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="#0e1420", linewidth=0.4, alpha=1)
m.set_extent([-19, 53, -36, 38.5])
m.hide_gridline()
items = [(lab, c) for lab, c in zip(labels, colors)][::-1] + [("pas de donnée", "#3a3a3a")]
m.add_custom_text("Population raccordée", (0.08, 0.45), to="fig", fontsize=9.5, font=f_titre,
                  color="#f2f2f2", ha="left")
m.add_swatch_legend(items, xy=(0.08, 0.41), to="fig", rect_width=0.022, rect_height=0.022,
                    y_step=0.031, label_dx=0.03, label_dy=0.005, fontsize=9,
                    color="#e9e4f0", edgecolor="#0e1420", font=f_texte)
civ = gdf[gdf["iso3"] == "CIV"].iloc[0]
m.add_frame(
    "Qui a l'électricité en Afrique ?",
    subtitle=f"Part de la population ayant accès à l'électricité en 2023 (indicateur ODD 7.1.1). "
             f"Côte d'Ivoire : {civ['acces']:.0f} %.",
    source="Source : Banque mondiale, WDI (EG.ELC.ACCS.ZS), Natural Earth",
    credit="Carte : A. C. Kambou · cartograpy",
    theme="dark", title_font=f_titre, text_font=f_texte,
    map_rect=(0.05, 0.08, 0.90, 0.76),
)
m.save("electricite-afrique.png", dpi=300)
