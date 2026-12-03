# Design note: data-provider plugins via `entry_points`

Status: proposal, not implemented. Out of scope for 3.1.0.

## Problem

Each data source is a hand-written class in `cartograpy/data/` (`Bound`,
`OSM`, `WorldBank`, `Climate`, `DEM`, `Hydro`, `Gee`, `STAC`, `Geocoder`).
Adding a source (a national statistics office, a regional geoportal, a
WFS/OGC API server) means a pull request to cartograpy, a new optional extra,
and maintenance work for the core team. Institutions that want to publish
their own data through cartograpy have no way to do it from a separate package.

## Proposal

Third-party packages declare providers through a Python entry point group,
`cartograpy.providers`, discovered with `importlib.metadata.entry_points()`.

```toml
# pyproject.toml of a plugin package, e.g. cartograpy-ins-civ
[project.entry-points."cartograpy.providers"]
ins_civ = "cartograpy_ins_civ:INSProvider"
```

### Provider contract

```python
from typing import Protocol, ClassVar
import geopandas as gpd
import pandas as pd

class Provider(Protocol):
    name: ClassVar[str]            # unique id, e.g. "ins_civ"
    title: ClassVar[str]           # human-readable name
    license: ClassVar[str | None]  # default data license
    api_version: ClassVar[int]     # provider API version it targets (starts at 1)

    def sources(self) -> pd.DataFrame: ...          # same table as the built-in classes
    def datasets(self) -> pd.DataFrame: ...         # what can be fetched (id, title, geometry type)
    def fetch(self, dataset: str, **params) -> gpd.GeoDataFrame | pd.DataFrame: ...
```

Rules for `fetch()`:

- the result is stamped with `cartograpy.provenance.stamp()` (provider,
  request URL, parameters, license); the registry checks this and adds a record
  if the plugin forgot, so `Map.save(metadata=True)` keeps working;
- GeoDataFrames carry a CRS;
- network failures raise `cartograpy.data._http.ServiceError` (to be made public
  as `cartograpy.errors.ServiceError`).

### Registry and user API

```python
from cartograpy.data import providers

providers.available()                      # DataFrame: name, package, version (read from metadata, no import)
p = providers.get("ins_civ")               # instantiated, cached
gdf = p.fetch("population_2021", adm=2)
```

- Discovery is lazy (on first call to `providers.*`), so `import cartograpy`
  does not get slower and a broken plugin cannot break the import.
- A plugin that fails to load is reported by `providers.available()` and by
  `cartograpy doctor`, with the exception, and otherwise skipped.
- Name clashes: built-in providers win; two plugins with the same name are both
  reported and neither is loaded until one is uninstalled.
- The CLI gains `cartograpy fetch <provider> <dataset> [--param value ...]`.

### Built-in sources

The existing classes stay as they are (public API, no deprecation). Thin
adapters register them under the same mechanism (`geoboundaries`, `osm`,
`worldbank`, `nasa_power`, ...) so built-in and third-party sources are listed
and fetched the same way. Built-in adapters are declared in cartograpy's own
`pyproject.toml`, which also tests the discovery path.

## Compatibility and versioning

- `api_version` lets the registry refuse plugins written for a future contract
  with a clear message, and lets the contract evolve under the deprecation
  policy in `CONTRIBUTING.md`.
- The contract would be marked provisional for one minor release.

## Testing

- cartograpy ships a `cartograpy.testing.check_provider(provider)` helper that
  plugin authors run in their own CI: contract attributes, provenance on the
  result, CRS present, `ServiceError` on a simulated outage.
- cartograpy's CI installs a tiny dummy plugin from `test/fixtures/` to test
  discovery, the error cases and name clashes.

## Open questions

1. Should plugins be able to add map styles or layers (e.g. a national basemap),
   or only data? This note covers data only.
2. Caching: share cartograpy's `requests-cache` session (consistent offline
   behaviour) or let each plugin manage its own?
3. Security: entry points run code at discovery time. Loading only on explicit
   `providers.get(name)` (not on `available()`) would reduce exposure;
   `available()` can read the metadata without importing.
