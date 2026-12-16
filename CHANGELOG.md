# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries before 3.1.0 were reconstructed from the git tags and commit history.

## [Unreleased]

### Fixed
- `STACResults.load(bbox=...)`: when the bbox overflowed the scene, the pixels
  read were anchored on the bbox corner instead of the scene corner, so the
  raster was shifted (seen on Sentinel-2 tiles and `io-lulc-annual-v02`). The
  window is now intersected with the scene before reading.
- `RasterTools`: a NaN `nodata` value was never detected (`NaN != NaN`), so
  `band_statistics`, `raster_statistics`, `histogram_raster`, `stretch_contrast`,
  `class_areas`, the classifications and the other nodata-aware methods kept the
  empty pixels. A shared `_is_nodata()` helper now handles NaN nodata and NaN values.
- `Map.add_raster`: a map holding only a raster crashed in `show()`/`save()`
  with "Axis limits cannot be NaN or Inf" in a projected map; the raster
  footprint now feeds the automatic extent.
- `Map.add_raster`: when the map projection equals the raster CRS (e.g.
  `ccrs.UTM(30)` and EPSG:32630) the image is drawn without resampling;
  otherwise it is resampled on a grid as fine as the raster (no more blocky
  rasters from cartopy's 750-pixel default).
- `Map`: the "Geodetic latitude/longitude [degree]" axis titles that
  geopandas >= 1.0 adds are removed when rendering.

### Docs
- Gallery: `edge_color` replaced by `edgecolor` (deprecated in 3.1.0).
- Gallery, CO₂ in Europe and women in agriculture in Africa: the map and the
  class legend now share the same colours (the legend used to be computed
  separately from a continuous colour scale); the Africa map uses a sequential
  palette (`YlOrBr`) instead of the qualitative `atomic_clock`.

## [3.1.0] - 2026-12-08

### Added
- Data provenance (`cartograpy.provenance`): `Bound`/`GeoBoundaries` (and the Natural
  Earth world layers), `OSM`, `WorldBank`, `Climate`, `Geocoder` and `Hydro` attach a
  record to the returned (Geo)DataFrame in `attrs["provenance"]`: provider, request
  URL(s), parameters, UTC access time, cartograpy version and data license when known.
  `DEM.download` and `Gee.download` write a `<file>.provenance.json` sidecar; STAC search
  results and loaded rasters carry a `provenance` attribute.
- `Map.save(..., metadata=True)` writes `<name>.json` next to the image: versions of
  cartograpy and its main dependencies, map projection, CRS of each layer (inset layers
  included) and their provenance. `Map.metadata()` returns the same record. Default is
  `False` (unchanged behavior).
- `examples/civ_districts.py`: reproducible reference map of the 14 districts of Côte
  d'Ivoire (UTM 30N, 600 dpi, metadata), with an `--offline` mode using bundled data
  (`examples/data/`, sources and licenses documented).
- `examples/tonkpi_relief.py`: relief and climate of the Tonkpi region (geoBoundaries ADM-2,
  SRTM elevation, NASA POWER rainfall climatology), with summary statistics and a map.
- `benchmarks/`: three workflows implemented with cartograpy and with plain GeoPandas +
  Cartopy + Matplotlib on the same local data; `benchmarks/run.py` measures lines of
  code, median time and peak memory.
- `Bound.available_levels(country)`: ADM levels published by geoBoundaries.
- `cartograpy.data._http.ServiceError` (a `RuntimeError`) for unreachable services and
  HTTP errors.
- New extras `styling`, `export`, `hexgrid` (see Changed).
- `CITATION.cff` (Zenodo concept DOI 10.5281/zenodo.22432996), `.zenodo.json`, `CHANGELOG.md`,
  `CONTRIBUTING.md` (including the deprecation policy) and a design note for data-provider plugins
  (`docs/design/provider-plugins.md`).
- Tests: offline tests with fixtures for the data classes, a `network` pytest marker
  (deselected by default) for tests against the live services, a guard that blocks
  network access in the other tests, coverage with pytest-cov.

### Changed
- Aesthetic and export libraries are no longer installed by `pip install cartograpy`.
  They moved to new extras, all included in `[all]`:
  - `styling`: seaborn, pypalettes, pyfonts, mplcyberpunk, scienceplots, highlight-text, drawarrow;
  - `export`: reportlab, rlPyCairo, svglib (SVG north arrows, `read_image()` on `.svg`);
  - `hexgrid`: geohexgrid (`make_hex_grid`, `Map.add_hexgrid`).

  `import cartograpy` and basic maps work without them. A function that needs a
  missing extra raises an `ImportError` naming it
  (`pip install 'cartograpy[styling]'`). Without pypalettes, `load_cmap()` and
  `to_cmap()` fall back to Matplotlib colormaps. **Upgrade note:** code using
  Google fonts, pypalettes-only palettes, seaborn/cyberpunk/SciencePlots styles,
  highlighted text, curved arrows, SVG arrows or hexagonal grids needs
  `pip install 'cartograpy[styling,export,hexgrid]'` (or `[all]`).
- `Map` methods use Matplotlib argument names: `edgecolor` instead of `edge_color`
  (`add_points`, `add_polygons`, `add_point`, `add_polygon`, `add_points_choropleth`,
  `add_polygons_choropleth`, `add_swatch_legend`) and `facecolor` instead of `color`
  in `add_polygon`.
- Clearer errors, each saying what to do:
  - Earth Engine initialization failures name `ee.Authenticate()`,
    `ee.Initialize(project=...)` and the missing project; service accounts no longer
    fall back to an interactive browser login;
  - a layer without CRS whose coordinates are not degrees, a layer declaring a
    geographic CRS for metric coordinates, or a layer that cannot be reprojected now
    raise a `ValueError` naming the layer and the CRS expected (previously the layer
    was drawn in the wrong place, or silently skipped);
  - `Bound.get_admin` lists the available ADM levels, the accepted level values, or
    close country names;
  - geoBoundaries, Natural Earth, NASA POWER, HydroSHEDS and AWS Terrain Tiles errors
    give the service, HTTP code, advice for rate limits/outages and how the request
    cache helps.
- Natural Earth layers (`get_continent`, `get_world`) are fetched through the cached
  HTTP session.
- `cartograpy doctor` reports each extra as installed or missing.
- CI: type checking with mypy (realistic baseline, strict on the new helper modules),
  coverage report, and a weekly/manual workflow for the network tests.
- Project URLs use the `Mr-KAM` spelling everywhere.

### Deprecated
- `edge_color=` (all methods above) and `add_polygon(color=...)`: still accepted,
  with a `DeprecationWarning`.

### Fixed
- `Bound.get_admin()` / `adm()` returned GeoDataFrames without CRS; they are now in
  EPSG:4326 (GeoJSON is WGS84).
- `Map(projection=ccrs.UTM(zone=...))` failed when saving a map with a scale bar or
  north arrow (matplotlib-map-utils could not deep-copy `ccrs.UTM`).
- `Map.add_labels()` placed labels in projection units, so on any projected map
  (UTM, Lambert...) they piled up near the origin.
- A geoBoundaries outage (HTTP 5xx/429) was reported as a missing ADM level.
- A failed HydroSHEDS download left an empty folder that skipped the download on the
  next call.

## [3.0.2] - 2026-10-12

### Fixed
- `pip install cartograpy[webmap]` / `[all]` failed on Python 3.13+ while building
  pyarrow for keplergl (sdist only): keplergl is now only required on Python < 3.13.
  `WebMap(engine="kepler.gl")` still raises a clear `ImportError` when it is missing.
- The `webmap` extra declares pyarrow explicitly (needed by lonboard).
- `cartograpy fetch osm` validates `--tag`/`--common` before instantiating `OSM()`.

### Changed
- CI installs the `webmap` extra.

## [3.0.1] - 2026-10-12

### Fixed
- `import cartograpy` printed two Cartopy 0.26 `DeprecationWarning`s: the module-level
  `LONGITUDE_FORMATTER`/`LATITUDE_FORMATTER` are replaced by
  `LongitudeFormatter()`/`LatitudeFormatter()`.

## [3.0.0] - 2026-10-12

Released without a git tag (release commit `b91d1a7`).

### Changed
- **Breaking:** osmnx, wbdata, geemap, pystac-client and planetary-computer are no longer
  core dependencies. New extras: `osm`, `worldbank`, `gee` (adds earthengine-api), `stac`,
  `all`. A missing package raises an `ImportError` naming the extra; `cartograpy doctor`
  reports every extra.
- `GeoBoundaries` and `Climate` cache HTTP responses in the user cache directory instead of
  the current directory.
- Lint with ruff (pyflakes rules) instead of flake8/black.

### Fixed
- `disable_cache()` really disables caching.

### Removed
- Unused dependencies: gpxpy, pykml, tabulate, fiona.
- `cartograpy/svg` (duplicate of `docs/svg`) and the unused `cartograpy/world.csv`.

## [2.1.0] - 2026-09-22

### Added
- `VectorTools`: automatic UTM projection for `buffer()`, `area()`,
  `distance_to_nearest()` (`unit=`, `auto_project=`).
- `RasterTools(lazy=True)`: windowed loading of large rasters.
- `cartograpy.data.STAC` / `STACResults`: search and load bands from STAC catalogs
  (Planetary Computer, AWS Earth Search, Digital Earth Africa, Copernicus Data Space).
- `cartograpy.mapper.Layout`: multi-panel publication plates from seven templates.
- `WebMap` 2.0: folium, lonboard and kepler.gl engines and 13 new methods; `add_cog()` /
  `add_raster()` use rio-tiler.
- `cartograpy` command-line interface: `init`, `fetch <source>`, `inspect`, `convert`,
  `map`, `doctor`.

### Changed
- Docstrings, comments, README and `pyproject.toml` translated to English.

## [2.0.3] - 2026-09-06

### Changed
- jupyter and marimo are no longer mandatory dependencies.

## [2.0.2] - 2026-09-06

### Fixed
- README rendering on PyPI.

[3.1.0]: https://github.com/Mr-KAM/cartograpy/compare/v3.0.2...release/3.1.0
[3.0.2]: https://github.com/Mr-KAM/cartograpy/compare/v3.0.1...v3.0.2
[3.0.1]: https://github.com/Mr-KAM/cartograpy/compare/b91d1a7...v3.0.1
[3.0.0]: https://github.com/Mr-KAM/cartograpy/compare/v2.1.0...b91d1a7
[2.1.0]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.3...v2.1.0
[2.0.3]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.1...v2.0.2
