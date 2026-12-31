# cartograpy – Python cartography toolkit
# Public API

import logging
import sys
from importlib.metadata import version as _pkg_version, PackageNotFoundError

try:
    __version__ = _pkg_version("cartograpy")
except PackageNotFoundError:  # running from source, package not installed
    __version__ = "0.0.0+unknown"

# Messages visible by default (like print()), no configuration required.
# `logging.getLogger("cartograpy").setLevel(logging.WARNING)` (or higher)
# to silence them; remove the handler to redirect them elsewhere.
_logger = logging.getLogger(__name__)
if not _logger.handlers:
    _handler = logging.StreamHandler(stream=sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False

from .iso_code import countries_iso3 as COUNTRY_ISO3

from .data import (
    load, save, describe, list_geofiles,
    GeoBoundaries, Bound, Geocoder,
    OSM, Hydro, DEM, DEMDownloadError,
    WorldBank, Climate, Gee,
    STAC, STACResults,
    LandCover, LandCoverChange, LandCoverMap, ROI,
)

from .processing import (
    centroids,
    join,
    fusion,
    add_column,
    split_multipolygon,
    VectorTools,
    RasterTools,
)

from .mapper import (
    Map,
    Map2D,
    WebMap,
    WebApp,
    SituationMap,
    ChainSituationMap,
    Layout,
    plot_choropleth,
    read_image,
    plot_bivariate_choropleth,
    plot_bivariate_legend,
    assign_bivariate_classes,
    classify_variable,
    get_bivariate_palette,
    generate_bivariate_palette,
    list_bivariate_palettes,
    preview_bivariate_palette,
    BIVARIATE_PALETTES,
    make_hex_grid,
    aggregate_to_hex,
    plot_hexgrid_choropleth,
)

from .styling import (
    get_fonts,
    google_font,
    path_font,
    local_font,
    get_available_palettes,
    color_palettes,
    custom_palettes,
    load_cmap,
    to_cmap,
    show_palette,
    show_palette_details,
    palettes_by_popularity,
    palettes_with_color,
    preview_multiple_palettes,
    set_style,
    list_all_styles,
)

from .project import Project, init_project


__all__ = [
    "__version__",
    # data
    "load", "save", "describe", "list_geofiles", "GeoBoundaries", "Bound",
    "Geocoder", "OSM", "Hydro", "DEM", "DEMDownloadError", "WorldBank", "Climate", "Gee",
    "STAC", "STACResults",
    "LandCover", "LandCoverChange", "LandCoverMap", "ROI",
    # processing
    "centroids", "join", "fusion", "add_column", "split_multipolygon", "VectorTools", "RasterTools",
    # mapper
    "Map", "Map2D", "WebMap", "WebApp", "SituationMap", "ChainSituationMap", "Layout",
    "plot_choropleth", "read_image",
    "plot_bivariate_choropleth", "plot_bivariate_legend",
    "assign_bivariate_classes", "classify_variable", "get_bivariate_palette",
    "generate_bivariate_palette",
    "list_bivariate_palettes", "preview_bivariate_palette",
    "BIVARIATE_PALETTES",
    "make_hex_grid", "aggregate_to_hex", "plot_hexgrid_choropleth",
    # styling
    "get_fonts", "google_font", "path_font", "local_font", "get_available_palettes",
    "color_palettes", "custom_palettes", "load_cmap", "to_cmap",
    "show_palette", "show_palette_details", "palettes_by_popularity",
    "palettes_with_color", "preview_multiple_palettes",
    "set_style", "list_all_styles",
    # iso
    "COUNTRY_ISO3",
    # project
    "Project", "init_project",
]

