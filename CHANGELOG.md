# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries before 3.1.0 were reconstructed from the git tags and commit history.

## [3.1.0] - 2026-12-03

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
- `cartograpy doctor` reports each extra as installed or missing.
- Project URLs use the `Mr-KAM` spelling everywhere.

### Deprecated
- `edge_color=` (all methods above) and `add_polygon(color=...)`: still accepted,
  with a `DeprecationWarning`.

### Added
- `CITATION.cff`, `.zenodo.json`, `CHANGELOG.md` and `CONTRIBUTING.md`
  (including the deprecation policy).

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
