"""Relief and climate of the Tonkpi region (Man, western Côte d'Ivoire).

Worked example combining three providers in one script, with the core install:
geoBoundaries (ADM-2 boundary), SRTM elevation (AWS Terrain Tiles) and NASA
POWER (rainfall climatology). The DEM is clipped to the region, shaded and
summarised (elevation range, share of slopes steeper than 15°), then mapped with a
scale bar, north arrow and a situation inset. The map stays in geographic
coordinates (EPSG:4326) so the 30 m raster is drawn without resampling;
reprojecting it (e.g. UTM) makes Cartopy warp the image onto a coarser grid.

    python examples/tonkpi_relief.py [--output examples/output/tonkpi_relief.png]

Writes the map (300 dpi), its metadata JSON (Map.save(metadata=True)), the DEM
with its .provenance.json sidecar, and prints the summary statistics.
"""

import argparse
from pathlib import Path

import numpy as np

from cartograpy.data import DEM, Bound, Climate
from cartograpy.mapper import Map
from cartograpy.processing import RasterTools

HERE = Path(__file__).parent


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", default=str(HERE / "output" / "tonkpi_relief.png"))
    out = Path(parser.parse_args(argv).output)
    out.parent.mkdir(parents=True, exist_ok=True)

    # 1. Boundaries: Tonkpi region (ADM-2) and the country, from geoBoundaries
    bound = Bound()
    country = bound.get_admin("CIV", adm=0)
    regions = bound.get_admin("CIV", adm=2)
    zone = regions[regions["shapeName"] == "Tonkpi"]

    # 2. SRTM DEM (~30 m) over the region, clipped to its outline
    w, s, e, n = zone.total_bounds
    tif = DEM(work_dir=out.parent / "_dem").download((w - 0.02, s - 0.02, e + 0.02, n + 0.02),
                                                     out_tif=out.parent / "tonkpi_srtm.tif")
    rt = RasterTools(str(tif)).mask_raster(zone)
    elev = rt.data[0].astype("float32")
    elev[elev == rt.profile.get("nodata")] = np.nan
    left, bottom, right, top = rt.get_raster_info()["bounds"]
    extent = [left, right, bottom, top]

    # 3. Terrain derivatives
    shade = DEM.hillshade(tif, azimuth=315, altitude=30, z_factor=3)
    slope = DEM.slope(tif)
    shade[np.isnan(elev)] = np.nan
    slope[np.isnan(elev)] = np.nan

    # 4. Climate: 1991-2020 mean monthly rainfall at the region centroid (NASA POWER)
    c = zone.to_crs(32629).centroid.to_crs(4326).iloc[0]
    rain = Climate().get_point(c.x, c.y, 1991, 2020, ["PRECTOTCORR"], temporal="climatology")

    # 5. Map: elevation tinted and shaded, outline, scale, north arrow, inset
    m = Map(figsize=(8, 8), basemap=False)
    m.add_raster(raster_array=elev, extent=extent, cmap="terrain", alpha=1.0,
                 vmin=np.nanpercentile(elev, 2), vmax=np.nanpercentile(elev, 99.5), title="Elevation (m)")
    m.add_raster(raster_array=shade, extent=extent, cmap="gray", alpha=0.35, show_colorbar=False)
    m.add_polygons(zone, facecolor="none", edgecolor="black", linewidth=1.2, alpha=1, label="Tonkpi")
    m.set_extent([w - 0.05, e + 0.05, s - 0.05, n + 0.05])
    m.add_gridlines(top_right=False)
    m.add_north_arrow(location="upper left")
    m.add_scale_bar(style="ticks", location="lower left")
    m.add_inset(data=zone, on=country, zoom_to_on=True, location="lower right", box_color="red")
    m.add_title("Tonkpi region: SRTM relief")
    m.save(str(out), dpi=300, legend=False, metadata=True)

    # 6. Summary
    rain = rain["PRECTOTCORR"]  # mm/day; index JAN..DEC + ANN (annual mean)
    months = rain.drop("ANN")
    print(f"Area: {zone.to_crs(32629).area.iloc[0] / 1e6:,.0f} km2")
    print(f"Elevation: {np.nanmin(elev):.0f}-{np.nanmax(elev):.0f} m (median {np.nanmedian(elev):.0f} m)")
    steep = (slope[~np.isnan(slope)] > 15).mean() * 100
    print(f"Slopes > 15 deg: {steep:.1f} % of the region")
    print(f"Mean annual rainfall at centroid (1991-2020): {rain['ANN'] * 365.25:,.0f} mm")
    print(f"Wettest month: {months.idxmax()} ({months.max():.1f} mm/day); driest: {months.idxmin()}")
    print(f"-> {out} (+ {out.with_suffix('.json').name})")


if __name__ == "__main__":
    main()
