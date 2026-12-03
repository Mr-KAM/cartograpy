# Benchmarks

Compares cartograpy with the same figure written directly with GeoPandas +
Cartopy + Matplotlib, on three representative workflows:

| Workflow | cartograpy | Plain stack |
|---|---|---|
| Base map of boundaries (districts, names, graticule, title) | `workflows/boundaries_cartograpy.py` | `workflows/boundaries_baseline.py` |
| Choropleth (boundaries joined to an indicator table) | `workflows/choropleth_cartograpy.py` | `workflows/choropleth_baseline.py` |
| Situation map (UTM 30N, north arrow, scale bar, circular Africa inset) | `workflows/situation_cartograpy.py` | `workflows/situation_baseline.py` |

Both implementations of a workflow read the **same local files**, so no
network access is involved:

- `examples/data/civ_districts.gpkg`: 14 districts of Côte d'Ivoire
  (geoBoundaries ADM-1) and the Africa outline (Natural Earth), see
  `examples/data/README.md`;
- `benchmarks/data/civ_district_area.csv`: the indicator, i.e. the area of each
  district in km², computed from those boundaries in an equal-area projection
  (EPSG:6933). It is derived data, chosen so the benchmark needs no third-party
  statistics.
- Natural Earth 1:110m layers drawn by Cartopy in the insets come from
  `examples/data/cartopy/`.

## Running

```bash
uv run python benchmarks/run.py            # 5 timed runs per implementation
uv run python benchmarks/run.py --runs 10
```

Outputs: `results/benchmark.csv`, `results/benchmark.md` (table + software
versions + machine), `results/environment.json`, and the figures in `output/`
(not versioned) to check that both implementations draw the same map.

## What is measured

- **LOC**: logical lines of the workflow file (blank lines, comments and
  docstrings excluded, imports included).
- **Median time**: wall-clock time of `run()` (read data, build the map, save a
  150 dpi PNG), median of N runs after one warm-up run, each implementation in
  its own Python process.
- **Peak memory**: peak of Python allocations during one run (`tracemalloc`).
  It does not count memory allocated by C libraries (GEOS, PROJ, Agg).
- **Import time**: cold import of the workflow module, for information
  (cartograpy imports its whole API, including GeoPandas, Cartopy, rasterio).

## Reading the results

The committed run (`results/benchmark.md`) shows cartograpy needing roughly
half the lines of code (38 % to 53 % of the plain-stack version), with similar
peak memory. It is slower: about 1.4–1.9× for the first two workflows (the
generic layer, legend and extent machinery), and about 9× for the situation
map. Profiling that workflow attributes most of the time to the
matplotlib-map-utils scale bar, which compares Cartopy CRS objects 75 times,
each comparison rebuilding a pyproj CRS (≈6.8 s of 9.3 s in a profiled run).
This cost comes from that dependency, not from data handling.

Absolute timings depend on the machine and its load: two runs on the same
laptop the same day differed by a factor of about 3, while the ratios between
implementations stayed similar. Compare ratios, not seconds.
