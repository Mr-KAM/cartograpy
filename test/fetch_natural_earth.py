"""Download the Natural Earth layers Cartopy draws in the offline tests.

``Map`` adds coastlines, borders, land and ocean, which Cartopy fetches on
first use. Run this once (CI does it before pytest) so the offline suite,
where conftest.py blocks the network, finds them in Cartopy's cache.
"""

from cartopy.io import shapereader

LAYERS = [
    ("physical", "coastline"),
    ("physical", "land"),
    ("physical", "ocean"),
    ("cultural", "admin_0_boundary_lines_land"),
]

for category, name in LAYERS:
    for resolution in ("10m", "50m", "110m"):
        print(shapereader.natural_earth(resolution, category, name))
