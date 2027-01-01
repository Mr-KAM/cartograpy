# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries before 3.1.0 were reconstructed from the git tags and commit history.

## [Unreleased]

### Added
- `ChainSituationMap.add_legend(highlight_label=...)`: names the entity highlighted in the
  context boxes ("Entité localisée" by default; `None` leaves it out).
- Gallery: two more maps from the thesis, the location of the Téné classified forest and the
  plan of its experimental design.
- `WebApp` (`cartograpy.mapper`): a multi-page mapping application in a single HTML
  file, built from a few lines of Python with Tailwind CSS, Leaflet, Chart.js and Lucide
  icons: sidebar (bottom navigation on phones), top bar with actions, thematic map with
  variable and class pickers, point explorer with cards and a detail panel, KPIs,
  charts, rankings, sortable and downloadable tables, callouts, dialogs, file upload
  (GeoJSON, CSV), linked selection across blocks, animations, and an interface in
  French, English, Spanish, Portuguese and Arabic. Readers choose light, dark or system
  mode and one of eight colour palettes; `css="cdn"`, `"inline"` or `"file"` (an
  editable, commented `.css` sheet written next to the page), `export_css()` and
  `custom_css=` to restyle it.
- `WebMap`: classed choropleths (`scheme="quantiles" | "equal" | "jenks"`, `k`),
  categories with automatic legends, proportional circles (`size=`), plain styles
  (`color=`, `weight=`, `opacity=`), column aliases in tooltips; `add_landcover()`;
  `add_raster()` reprojects to Web Mercator and honours colour tables and nodata;
  `add_minimap()`, `add_mouse_position()`, `add_search()`, `add_locate()`,
  `add_controls()`; `translate()`; `WebMap.basemaps()`, a catalogue of keyless
  basemaps (OpenStreetMap, OpenTopoMap, Esri) with CARTO through `carto_key=`;
  lonboard colours features by `column`.
- Documentation: the web maps page rewritten with rendered outputs, a new web apps page,
  and three interactive gallery examples (a web app, land cover, a translated map).
- `Map.add_frame()`: an editorial frame (title, wrapped subtitle, source and credit
  footer, light, white or dark theme) that keeps the map's position fixed on save.
- `Map.translate()` and `cartograpy.translations`: translate every text of a map into
  English, Spanish, Portuguese or Arabic (right-to-left shaping when arabic-reshaper and
  python-bidi are installed), with exact or phrase overrides through `extra=`, optional
  online translation, cardinal letters of the graticule in the target language, and
  `translate("fr")` to restore the original.
- `add_gridlines(label_color=...)`, and `lang` accepts every language of
  `translations.CARDINALS`.
- Documentation: rendered outputs (tables and figures from real runs) under the code of
  the data, processing and map pages, and icon cards on the data overview.
- Gallery: eleven more examples, now grouped by field in the sidebar, with countries of
  West Africa (Senegal, Burkina Faso), East Africa (Rwanda), South America (Rondônia)
  and the world; an A4 atlas plate, a folium web map, a map translated into four
  languages, and two maps from the author's doctoral thesis on the Téné classified
  forest (topography, soils of the experimental design). Scientific maps carry a
  legend, a north arrow, a scale bar and coordinates on all four sides.

### Changed
- `WebMap` without `location` now fits the first layer instead of opening on (0, 0);
  `split()` keeps the layers added before and uses the same class thresholds on both
  sides; a choropleth on a text column no longer fails; legends are Leaflet controls.
- `WebMap` default basemap is OpenStreetMap; CARTO basemaps (which now show a watermark
  without a key) warn when no key is given, and Stamen names fall back to OpenTopoMap.
- `cartograpy map --column` draws a choropleth with its colour bar (it had no legend),
  and every quick map gets a north arrow and a scale bar; an unknown column is reported
  with the list of columns.
- `WorldBank.get_indicators(query=...)` now filters by name (case-insensitive text or
  regular expression), and accepts `topic=`; `get_countries()` works without `query`.
- Documentation images are served as WebP (40 MB of PNG down to 9 MB).
- `tools/check_doc_examples.py` checks in CI that the documentation examples only call
  functions and methods that cartograpy defines.
- Documentation website reorganized along the cartograpy workflow: project, data
  (overview of data types and formats, local files, then one page per source, vector
  sources first, then tabular and raster), processing (vector, raster, land cover),
  maps (static maps with styling, thematic maps, web maps), command line and sources.
  Quarto sources moved to `website/`; short URLs at the site root, with redirects from
  the old `/site/docs/...` addresses.
- Search engine visibility: sitemap, canonical URLs, Open Graph and Twitter cards,
  SEO titles and descriptions, PyPI keywords and a more specific package description.
- The documentation is built and deployed by a GitHub Actions workflow (`docs.yml`).
- Gallery: eight new examples by field (public health, hydrology, climate,
  agriculture, urban planning, energy, terrain, study-area location map), each with
  its full script, links to the open data and the research papers that use the same
  data or method. Gallery pages now carry categories (field and kind: short,
  technical, beautiful) and the index can be filtered by them. Scripts are in
  `examples/gallery/`.
- Responsive documentation: no page overflows horizontally at 360, 768 or 1024 px.
  Wide tables scroll inside their own frame (with an edge shadow), long links and DOIs
  wrap, the breadcrumb stays on one line, the sidebar uses short labels, API signature
  headings are smaller on phones, code blocks show a scroll shadow and the workflow
  diagram of the static-maps page is vertical. Applied to the French and English sites.
- English version of the whole documentation website under `/en/` (sources in
  `website-en/`), linked page by page to the French version (`hreflang`, language
  switch in the navigation bar); `website/build.py` builds both languages and a
  single sitemap.

### Fixed
- Terrain derivatives on a DEM in degrees (EPSG:4326): `RasterTools.compute_slope`,
  `compute_aspect`, `compute_hillshade` and `compute_curvature` used the cell size in
  degrees as metres (slopes near 90°); they now convert it at the grid's latitude and
  ignore nodata. `DEM.slope`, `DEM.aspect` and `DEM.hillshade` no longer apply that
  conversion to projected DEMs, and the north–south spacing no longer shrinks with
  latitude.
- `LandCover.plot`: larger legend sized on the classes shown; a class under 0.1 % reads
  "< 0.1 %" instead of "0.0 %".
- Scale bar: `add_scale_bar(length=...)` now sets the bar's length in map units; it was
  read as inches and ignored.
- Natural Earth countries whose `ISO_A3` is "-99" (France, Norway) get their code from
  `ISO_A3_EH` or `ADM0_A3`.

- `Hydro.rivers()` now returns the HydroRIVERS river network, as its name says
  (same result as `download()`). Up to 3.2.0 it returned the HydroSHEDS v1 beta basin
  archive; that layer is now `Hydro.basins_archive()`. `rivers(resolution=30)` raises
  a `ValueError` pointing to `basins_archive()`.
- `Bound` decodes geoBoundaries GeoJSON as UTF-8 (the files are served without a
  charset) and repairs names that are double-encoded in the source files, such as
  "OumÃ©" for "Oumé" in the Côte d'Ivoire ADM3 layer.
- Documentation that no longer matched the package: core dependencies and extras
  (`styling`, `hexgrid`, `export`), `load()` returns a `DataFrame` for CSV and
  Parquet, the DOI of version 3.2.0.
- Documentation examples that did not match the API: `DEM.download()` requires
  `out_tif`; `Gee.get_sentinel2()` takes `start` and `end`; `Gee.zonal_stats()` takes a
  bounding box; World Bank data are joined to boundaries through country names converted
  to ISO3.

### Removed
- The "known gaps" documentation page and the Google Translate widget.

## [3.2.0] - 2026-12-22

### Added
- `LandCover` (`cartograpy.data`, also exported at top level): global land cover maps
  without account or key, from four products with their official classes and colors:
  GHLC v1.2 (30 m, 2020-2024, with cocoa, rubber and oil palm; 10 m in 2020), Esri /
  Impact Observatory (10 m, 2017-2025), ESA WorldCover (10 m, 2020 and 2021) and ESA
  CCI (300 m, 1992-2020). `download()`, `statistics()` (table, pie or bar chart) and
  `plot()` take a country, a vector file, a GeoDataFrame, a geometry or a bounding box.
  Class names in English or French; `group()`, `rename()` and `set_colors()` merge,
  rename and recolor classes.
- `LandCover.multitemporal()` compares 2 or 3 dates (`LandCoverChange`): side by side
  maps, maps of the changes, net change, speed, annual rate, gains and losses,
  transition matrix, and Sankey, bar, line, gain/loss and rate charts. Optional filters
  against false changes: `min_patch` (hectares) and `temporal_filter` (3 dates).
- `LandCover.from_image()`: land cover map of a satellite image (one or several bands)
  from training areas, with random forest, SVM, gradient boosting or any scikit-learn
  classifier, spectral indices and local texture. Read and classified by blocks. Whole
  areas are kept for validation: `accuracy()` gives producer's and user's accuracy, F1,
  overall accuracy, kappa and the confusion matrix. `LandCover.from_raster()` opens a
  classified raster and `LandCover.compare()` compares 2 or 3 maps made from images.
- `ROI`: training areas (classes, colors, points and polygons) drawn on the image in a
  notebook (`edit()`) or in a tkinter window (`gui()`, `cartograpy roi`), or imported from
  GeoPackage, GeoJSON, Shapefile or CSV.
- Extra `classification` (scikit-learn, ipyleaflet, ipywidgets).
- Extra `charts` (plutovizu), only needed for the charts of `LandCover`.
- `cartograpy fetch landcover`.
- `STACResults.load(mosaic=True)` assembles tiles, also across UTM zones;
  `STACResults.classes()` (published legend) and `STACResults.filter_year()`.
- `Gee.download(reducer=...)`: `"mode"` or `"mosaic"` for categorical images.
- `Map(ax=...)` draws in an existing GeoAxes; `Map.add_gridlines(lang="fr")` (8°O).
- `RasterTools.create_overview(resampling="mode")` for rasters of classes.
- `examples/land_cover.py` and a land cover guide.
- `ChainSituationMap` (`cartograpy.mapper.situation_chain`, also exported at top level):
  chained location map with 1 to 4 context boxes linked by arrows and a large main
  map (`add_context`, `add_main_layer`, `add_north_arrow`, `add_scale_bar`,
  `add_legend`, `add_source`). Boxes on the `left`, `right`, `top` or `bottom`;
  straight or elbow arrows; main map reprojected to its UTM zone by default.
  By default each box highlights the geometry of the next box (the last one, the
  main map's area), so the chain needs no `highlight` argument (`auto_highlight`).
  Straight arrows centered between facing box edges by default (`arrow_from="box"`;
  `"highlight"` starts them from the highlighted entity); boxes aligned in a row or
  a column (`context_orientation`); `add_gridlines()` draws a graticule labelled in
  degrees-minutes on the main map, whatever its CRS.
  `figsize` takes a paper format (`"A4"`, `{"paper": "A4", "orientation": "portrait"}`)
  as in `Map`, for `ChainSituationMap` and `SituationMap`.
  Maps widen their limits to fill their cells (`fit_layout`), so the main map spans
  the height of a column (or width of a row) of boxes; margins are fitted so the
  content fills the figure (`fill_figure`, `figure_pad`); same layout at any dpi.
  All texts are sized from `base_fontsize` (10 pt by default); grid labels on the
  four edges by default, a label under an arrow is hidden.
  `SituationMap(layout="chain")` returns one.
- `SituationMap(inset_extent=(xmin, xmax, ymin, ymax))` crops the inset (whole world
  before).
- `examples/civ_chain_situation.py`: Africa -> West Africa -> Côte d'Ivoire ->
  District Autonome de Yamoussoukro.

### Changed
- `RasterTools.class_areas()` gives geodesic areas for rasters in degrees (it raised a
  `ValueError` asking for a reprojection).
- `RasterTools.post_classification_comparison()` returns `-1` where a date has no data,
  and raises an error for rasters on different grids.

### Fixed
- `RasterTools.supervised_classification()`, `train_classifier()` and
  `accuracy_assessment()` accept class names (they raised an error) and reproject the
  samples to the CRS of the raster; samples that cannot be used are reported instead of
  being silently skipped, and an unknown `method` raises an error instead of running a
  random forest. A point is now always the pixel that contains it.
- `RasterTools.post_classification_comparison()` gave the same code to different
  transitions when a class code exceeded 99 (10 -> 190 and 11 -> 90): the base is now
  1000 in that case (`result.transition_base`).
- `Map` no longer shows the axis titles that GeoPandas adds ("Geodetic longitude").
- `Bound.get_iso3` matched short codes inside country names: `"ESH"` returned `BGD`
  (in "Bangladesh") and ISO2 codes returned the first such match (`"SN"` -> `BIH`,
  `"CI"` -> `TCD`). Codes of 3 letters or fewer are now matched exactly.
- `Bound.get_countries_by_continent("Africa")` included Bangladesh (through `ESH`);
  codes unknown to geoBoundaries are now skipped and logged.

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

[Unreleased]: https://github.com/Mr-KAM/cartograpy/compare/v3.2.0...HEAD
[3.2.0]: https://github.com/Mr-KAM/cartograpy/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/Mr-KAM/cartograpy/compare/v3.0.2...v3.1.0
[3.0.2]: https://github.com/Mr-KAM/cartograpy/compare/v3.0.1...v3.0.2
[3.0.1]: https://github.com/Mr-KAM/cartograpy/compare/b91d1a7...v3.0.1
[3.0.0]: https://github.com/Mr-KAM/cartograpy/compare/v2.1.0...b91d1a7
[2.1.0]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.3...v2.1.0
[2.0.3]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/Mr-KAM/cartograpy/compare/v2.0.1...v2.0.2
