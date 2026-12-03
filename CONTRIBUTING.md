# Contributing to cartograpy

Thanks for your interest in improving cartograpy. Bug reports and feature
requests go to the [issue tracker](https://github.com/Mr-KAM/cartograpy/issues);
code and documentation changes go through pull requests.

## Development setup

cartograpy uses [uv](https://docs.astral.sh/uv/) and a committed `uv.lock`.

```bash
git clone https://github.com/Mr-KAM/cartograpy.git
cd cartograpy
uv sync --extra dev --extra styling --extra export --extra hexgrid --extra stac --extra webmap
```

GDAL, PROJ and GEOS come with the rasterio/pyproj/shapely wheels on most
platforms. `uv run cartograpy doctor` checks the environment and lists the
installed and missing extras.

When you change dependencies in `pyproject.toml`, regenerate the lock file with
`uv lock`; never edit `uv.lock` by hand.

## Running the tests

```bash
uv run pytest test/                                   # offline suite
uv run pytest test/ --cov=cartograpy --cov-report=term  # with coverage
```

Tests must not need the network by default. A test that calls a real remote
service (geoBoundaries, OpenStreetMap, World Bank, NASA POWER, STAC, geocoding,
Earth Engine) is marked `@pytest.mark.network` and skipped unless you ask for it:

```bash
uv run pytest test/ -m network
```

For data-access code, prefer an offline test with a mocked response and a small
fixture in `test/fixtures/`.

## Code style

```bash
uv run ruff check cartograpy test
uv run mypy cartograpy
```

CI runs the same commands and fails on any finding. The mypy configuration in
`pyproject.toml` is a realistic baseline for a mostly unannotated code base;
new helper modules are checked with `disallow_untyped_defs` (see the
`[[tool.mypy.overrides]]` list) and modules can be added to it as they get
annotated. Keep public functions
documented (NumPy-style docstrings) and use Matplotlib argument names
(`facecolor`, `edgecolor`, `linewidth`) for styling parameters.

## Pull requests

- Branch from `master`; one topic per pull request.
- Add or update tests for every behavior change; `ruff` and `pytest` must pass.
- Add an entry to the `Unreleased` (or upcoming version) section of
  `CHANGELOG.md`.
- Describe what changed and why in the pull request; link the related issue.
- New heavy or niche dependencies go into an optional extra, imported lazily,
  with an `ImportError` that names the extra to install.

## Deprecation policy

The public API (everything exported by `cartograpy`, its subpackages, and the
`cartograpy` CLI) does not break without warning:

1. A renamed or removed function, method, argument or behavior keeps working and
   emits a `DeprecationWarning` that names the replacement. For renamed keyword
   arguments, use `cartograpy._deprecation.renamed_kwargs`.
2. The deprecation is listed under **Deprecated** in `CHANGELOG.md`.
3. The old name is removed no earlier than the next minor release after the one
   that introduced the warning (for example, deprecated in 3.1 → removable in
   3.2 at the earliest), and the removal is listed under **Removed**.
