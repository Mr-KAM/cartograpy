"""Land cover map of Yamoussoukro from a Sentinel-2 image and training areas.

    python examples/classify_image.py                  # opens a window to draw the areas
    python examples/classify_image.py --roi roi.gpkg   # areas already drawn

Needs an internet connection the first time (Sentinel-2, Planetary Computer) and
`pip install 'cartograpy[classification,stac,charts]'`. In a notebook, use
`roi.edit()` instead of `roi.gui()`.
"""

import argparse
from pathlib import Path

import cartograpy as cp

ZONE = [-5.42, 6.68, -5.13, 6.95]  # west, south, east, north
BANDS = {"blue": 1, "green": 2, "red": 3, "nir": 4, "swir1": 5, "swir2": 6}

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--roi", type=Path, help="training areas (GeoPackage, GeoJSON, Shapefile or CSV)")
parser.add_argument("--out", type=Path, default=Path("classification_output"))
args = parser.parse_args()
args.out.mkdir(exist_ok=True)

image = args.out / "sentinel2_2023-12-18.tif"
if not image.exists():
    found = cp.STAC("planetary-computer").search("sentinel-2-l2a", bbox=ZONE, start="2023-12-18", end="2023-12-19")
    bands = found.load(["B02", "B03", "B04", "B08", "B11", "B12"], bbox=ZONE, mosaic=True, crs="EPSG:32630",
                       resolution=10)
    bands.export_geotiff(str(image))

if args.roi:
    roi = cp.ROI.from_file(args.roi)
else:
    roi = cp.ROI(str(image), bands=(3, 2, 1), classes={
        "Bâti": "#d7191c", "Eau": "#2b83ba", "Forêt et arbres": "#1b7837", "Cultures": "#f6c141",
        "Herbages et arbustes": "#c7e59b"}).gui()
    roi.save(args.out / "roi.gpkg")

land = cp.LandCover.from_image(str(image), roi, indices=["ndvi", "mndwi", "ndbi"], band_names=BANDS, buffer=15,
                               year=2023, title="Sentinel-2", lang="fr")
scores = land.accuracy()
print(scores.round(1).to_string(index=False))
print(f"Précision globale : {scores.attrs['overall_accuracy']:.1f} % ; kappa : {scores.attrs['kappa']:.2f}")
print(land.statistics().round(1).to_string(index=False))
land.save(args.out / "land_cover.tif")
land.plot(percent=True).save(str(args.out / "land_cover.png"))
land.statistics(output="pie").save(str(args.out / "shares.png"))
