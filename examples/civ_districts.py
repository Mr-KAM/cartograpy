"""Reference map of the 14 districts of Côte d'Ivoire (reproducible version of
the gallery example "civ-districts-reference").

    python examples/civ_districts.py                 # live data (geoBoundaries + Natural Earth)
    python examples/civ_districts.py --offline       # bundled copy in examples/data/
    python examples/civ_districts.py --refresh-data  # re-download the bundled copy

Writes a 600 dpi PNG and, next to it, a JSON file with the software versions,
projection, layer CRS and data provenance (Map.save(metadata=True)).

Unlike the gallery version, it only needs the core install
(`pip install cartograpy`): default fonts, and the north arrow and scale bar
from matplotlib-map-utils instead of Google fonts and SVG icons.
"""

import argparse
import json
from pathlib import Path

import cartopy
import cartopy.crs as ccrs
import geopandas as gpd

from cartograpy import provenance
from cartograpy.data import Bound
from cartograpy.mapper import Map

HERE = Path(__file__).parent
DATA = HERE / "data" / "civ_districts.gpkg"
# UTM zone 30N (EPSG:32630): Transverse Mercator centred on 3°W, which keeps
# distortion low over Côte d'Ivoire (8.6°W–2.5°W). Spelled out rather than
# ccrs.epsg(32630), whose domain is cut at the official zone edge (6°W) and
# would crop the west of the country, or ccrs.UTM(30), which the
# matplotlib-map-utils scale bar cannot deep-copy.
PROJECTION = ccrs.TransverseMercator(
    central_longitude=-3, central_latitude=0, false_easting=500_000, false_northing=0,
    scale_factor=0.9996, globe=ccrs.Globe(datum="WGS84", ellipse="WGS84"),
)


def download():
    bound = Bound()
    return bound.get_admin("CIV", adm=1), bound.get_continent("Africa")


def save_offline_copy(districts, africa):
    DATA.parent.mkdir(exist_ok=True)
    districts.to_file(DATA, layer="districts", driver="GPKG")
    africa.to_file(DATA, layer="africa", driver="GPKG")
    # GeoPackage does not keep GeoDataFrame.attrs: keep the original download
    # record (with its access time) in a sidecar per layer
    for layer, gdf in (("districts", districts), ("africa", africa)):
        side = provenance.sidecar_path(DATA.with_name(f"{DATA.stem}_{layer}"))
        side.write_text(json.dumps(gdf.attrs["provenance"], indent=2, ensure_ascii=False), encoding="utf-8")


def load_offline_copy():
    layers = []
    for layer in ("districts", "africa"):
        gdf = gpd.read_file(DATA, layer=layer)
        rec = provenance.get(DATA.with_name(f"{DATA.stem}_{layer}"))
        if rec:  # original download record + where this copy comes from
            gdf.attrs["provenance"] = {**rec, "local_copy": DATA.relative_to(HERE.parent).as_posix()}
        layers.append(gdf)
    return layers


def make_map(districts, africa, output):
    m = Map(figsize=(10, 10), projection=PROJECTION, basemap=False, dpi=600)
    m.set_background_color("white")
    m.add_polygons(districts, facecolor="lightyellow", edgecolor="black", alpha=1, label="Districts")
    m.add_gridlines()
    m.add_labels(districts, label_column="shapeName", fontsize=8)
    m.add_north_arrow(location="upper right")
    m.add_scale_bar(style="ticks")
    m.add_inset(data=districts, on=africa, zoom_to_on=True, circular=True, to="fig",
                position=(0.70, 0.20), box_color="black", box_linewidth=1)
    m.add_title("Districts de Côte d'Ivoire (geoBoundaries ADM-1)")
    m.save(output, dpi=600, legend=False, metadata=True)
    return m


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="use the bundled copy in examples/data/")
    parser.add_argument("--refresh-data", action="store_true", help="re-download examples/data/civ_districts.gpkg")
    parser.add_argument("--output", default=str(HERE / "output" / "civ_districts.png"))
    args = parser.parse_args(argv)

    if args.offline:
        districts, africa = load_offline_copy()
        # Natural Earth 1:110m layers drawn by Cartopy in the inset (land,
        # ocean, coastline, borders): bundled copy instead of a download
        cartopy.config["pre_existing_data_dir"] = str(HERE / "data" / "cartopy")
    else:
        districts, africa = download()
        if args.refresh_data:
            save_offline_copy(districts, africa)
    assert len(districts) == 14, f"expected 14 districts, got {len(districts)}"

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    make_map(districts, africa, args.output)
    print(f"{args.output} (+ {Path(args.output).with_suffix('.json').name})")


if __name__ == "__main__":
    main()
