"""Land cover of an area and its changes between dates.

    python examples/land_cover.py                          # Yamoussoukro, 2020-2022-2024
    python examples/land_cover.py CIV --years 2020 2024    # a whole country (about 1 minute per step)

Needs an internet connection and `pip install 'cartograpy[charts]'`. Writes the
maps, charts and tables in land_cover_output/.
"""

import argparse
from pathlib import Path

import cartograpy as cp

YAMOUSSOUKRO = [-5.45, 6.60, -5.10, 6.95]  # west, south, east, north

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("zone", nargs="?", default=YAMOUSSOUKRO, help="country, ISO code or vector file")
parser.add_argument("--years", nargs="+", type=int, default=[2020, 2022, 2024])
parser.add_argument("--out", type=Path, default=Path("land_cover_output"))
args = parser.parse_args()
args.out.mkdir(exist_ok=True)

# Detailed classes, with French names, gathered into the ones that matter here
# (see lc.legend(): values 13 to 26 are the forests and other tree cover)
lc = cp.LandCover("ghlc", level=2, lang="fr").group({
    "Forêts et arbres": [*range(13, 27), "Mangrove"],
    "Cultures pérennes": ["Café", "Cacao", "Hévéa", "Palmier à huile"],
    "Cultures annuelles": ["Soja", "Maïs", "Riz", "Autres cultures annuelles"],
    "Herbages et arbustes": ["Herbage cultivé", "Herbage naturel", "Autres herbages", "Arbustes et landes",
                             "Autres arbustes"],
}, colors={"Forêts et arbres": "#1b7837", "Cultures pérennes": "#a6611a", "Cultures annuelles": "#f6c141",
           "Herbages et arbustes": "#c7e59b"})
lc = lc.group({"Bâti": "Bâti", "Eau": ["Eau permanente", "Eau saisonnière"],
               **{name: name for name in ("Forêts et arbres", "Cultures pérennes", "Cultures annuelles",
                                          "Herbages et arbustes")}}, others="Autres")

last = args.years[-1]
lc.download(args.zone, last, path=args.out / f"land_cover_{last}.tif")
lc.statistics(args.zone, last, output="pie").save(str(args.out / "shares.png"))
lc.plot(args.zone, last, percent=True).save(str(args.out / "map.png"))

change = lc.multitemporal(args.zone, args.years)
print(change.statistics(unit="ha").round(2).to_string(index=False))
change.statistics(unit="ha").to_csv(args.out / "change.csv", index=False)
change.plot(path=args.out / "maps.png")
change.plot_changes(focus="Forêts et arbres", path=args.out / "forest_change.png")
change.chart("sankey", unit="ha").save(str(args.out / "sankey.png"))
change.chart("gain_loss", unit="ha").save(str(args.out / "gain_loss.png"))
