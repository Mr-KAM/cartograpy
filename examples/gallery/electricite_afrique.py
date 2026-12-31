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

font_title = cp.google_font("Bebas Neue")
font_text = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(8, 8.6), dpi=300, basemap=False, title="", verbose=False)
m.set_background_color("#0e0b16")
m.add_polygons(gdf[gdf["acces"].isna()], facecolor="#3a3a3a", edgecolor="#0e0b16",
               linewidth=0.4, alpha=1)
for k, sub in gdf.dropna(subset=["acces"]).groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="#0e0b16", linewidth=0.4, alpha=1)
m.hide_gridline()
items = [(lab, c) for lab, c in zip(labels, colors)][::-1] + [("pas de donnée", "#3a3a3a")]
m.add_swatch_legend(items, xy=(0.13, 0.42), to="fig", rect_width=0.025, rect_height=0.022,
                    y_step=0.03, label_dx=0.032, label_dy=0.005, fontsize=8.5,
                    color="#e9e4f0", edgecolor="#0e0b16", font=font_text)
civ = gdf[gdf["iso3"] == "CIV"].iloc[0]
m.add_custom_text("QUI A L'ÉLECTRICITÉ EN AFRIQUE ?", (0.5, 0.955), to="fig", fontsize=28,
                  font=font_title, ha="center", va="top", color="#fff6c2")
m.add_custom_text(f"Part de la population ayant accès à l'électricité en 2023 · Côte d'Ivoire : {civ['acces']:.0f} %",
                  (0.5, 0.905), to="fig", fontsize=9.5, font=font_text, ha="center", va="top", color="#c9c1d6")
m.add_custom_text("Données : Banque mondiale, WDI (EG.ELC.ACCS.ZS) · Natural Earth", (0.5, 0.04),
                  to="fig", fontsize=7.5, font=font_text, ha="center", color="#8d84a0")
m.save("electricite-afrique.png", dpi=300)
print(gdf[["name", "acces"]].sort_values("acces").head(5), gdf["acces"].isna().sum())
