import numpy as np
import wbdata
import cartopy.crs as ccrs
import cartograpy as cp
from cartograpy.data import WorldBank, Bound

# --- 1. Espérance de vie à la naissance, 2023 (Banque mondiale) --------------------
df = WorldBank().get_data({"SP.DYN.LE00.IN": "ev"}, country="all", date="2023").reset_index()
iso = {c["name"]: c["id"] for c in wbdata.get_countries() if c["region"]["value"] != "Aggregates"}
df["iso3"] = df["country"].map(iso)
monde = Bound().get_world("country").merge(df[["iso3", "ev"]], on="iso3", how="left")
monde = monde[monde["continent"] != "Antarctica"]

# --- 2. Classes de 5 ans, projection Robinson ---------------------------------------
bins = [55, 60, 65, 70, 75, 80]
labels = ["moins de 55 ans", "55 - 60", "60 - 65", "65 - 70", "70 - 75", "75 - 80", "80 ans et plus"]
cmap = cp.load_cmap("mako")
colors = [cmap(0.15 + 0.12 * i) for i in range(7)]
monde["classe"] = np.digitize(monde["ev"], bins)

f_titre = cp.google_font("Fira Sans", weight="semi-bold")
f_texte = cp.google_font("Fira Sans", weight="light")
m = cp.Map(figsize=(12, 7.6), dpi=300, basemap=False, title="", verbose=False,
           projection=ccrs.Robinson())
m.add_polygons(monde[monde["ev"].isna()], facecolor="#d9d9d9", edgecolor="white",
               linewidth=0.2, alpha=1)
for k, sub in monde.dropna(subset=["ev"]).groupby("classe"):
    m.add_polygons(sub, facecolor=colors[k], edgecolor="white", linewidth=0.2, alpha=1)
m.ax.set_global()
m.hide_gridline()
items = list(zip(labels, colors)) + [("pas de donnée", "#d9d9d9")]
m.add_swatch_legend(items, xy=(0.06, 0.40), to="fig", rect_width=0.014, rect_height=0.022,
                    y_step=0.032, label_dx=0.02, label_dy=0.005, fontsize=8.5, font=f_texte,
                    edgecolor="white")
civ = monde.loc[monde["iso3"] == "CIV", "ev"].iloc[0]
m.add_frame(
    "Espérance de vie à la naissance dans le monde",
    subtitle=f"Nombre moyen d'années qu'un nouveau-né peut espérer vivre, en 2023. "
             f"Côte d'Ivoire : {civ:.1f} ans.".replace(f"{civ:.1f}", f"{civ:.1f}".replace(".", ",")),
    source="Source : Banque mondiale, WDI (SP.DYN.LE00.IN), Natural Earth. Projection de Robinson.",
    credit="Carte : A. C. Kambou · cartograpy",
    title_font=f_titre, text_font=f_texte,
)
m.save("esperance-vie-monde.png", dpi=300)
print(monde["ev"].describe(), monde["ev"].isna().sum())
