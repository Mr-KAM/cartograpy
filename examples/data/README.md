# Data bundled with the examples

Used by `python examples/civ_districts.py --offline`, so the example can be
reproduced without network access and with the exact boundaries used for the
published figure.

## `civ_districts.gpkg`

GeoPackage with two layers, both in EPSG:4326.

| Layer | Content | Source | License | Accessed (UTC) |
|---|---|---|---|---|
| `districts` | 14 ADM-1 districts of Côte d'Ivoire (simplified geometry) | geoBoundaries gbOpen, `CIV-ADM1-83157122` (World Bank Group, OCHA Côte d'Ivoire), via `Bound().get_admin("CIV", adm=1)` | CC BY 4.0 | 2026-12-03T18:49:38 |
| `africa` | Africa outline (countries dissolved by continent) | Natural Earth 1:110m Admin 0 countries, via `Bound().get_continent("Africa")` | Public domain | 2026-12-03T18:50:35 |

The full download records (URLs, parameters, access time, cartograpy version)
are in `civ_districts_districts.provenance.json` and
`civ_districts_africa.provenance.json`; the example re-attaches them to the
layers, so they end up in the map's metadata file.

geoBoundaries: Runfola, D. et al. (2020) *geoBoundaries: A global database of
political administrative boundaries*. PLoS ONE 15(4): e0231866.
https://www.geoboundaries.org

To refresh the copy: `python examples/civ_districts.py --refresh-data`
(then update the dates above).

## `cartopy/`

Natural Earth 1:110m layers that Cartopy draws in the inset map (land, ocean,
coastline, land boundaries), in Cartopy's directory layout. In `--offline`
mode the example points `cartopy.config["pre_existing_data_dir"]` here instead
of letting Cartopy download them. Source: https://www.naturalearthdata.com
(public domain).
