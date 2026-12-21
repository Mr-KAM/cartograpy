from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Union
import numpy as np
import pandas as pd
import rasterio
import rasterio.windows
import rasterio.warp

from . import _grid
from ._types import BBox
from ._optional import _require_pystac_client, _require_planetary_computer
from cartograpy.provenance import stamp
from ..processing.raster import RasterTools

if TYPE_CHECKING:
    import pystac

import logging

logger = logging.getLogger(__name__)


class STACResults:
    """
    Result of a STAC search: a list of matched items, with helpers to
    inspect, narrow down, and load them as raster data.
    """

    # Set by STAC.search(): provider, search URL and parameters (cartograpy.provenance)
    provenance: Optional[dict] = None

    def __init__(self, items: List["pystac.Item"]):
        self.items = list(items)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __repr__(self) -> str:
        return f"STACResults({len(self.items)} item(s))"

    def to_dataframe(self) -> pd.DataFrame:
        """Summarizes the matched items as a DataFrame (id, datetime, cloud cover, collection)."""
        return pd.DataFrame([
            {
                "id": item.id,
                "datetime": item.datetime,
                "cloud_cover": item.properties.get("eo:cloud_cover"),
                "collection": item.collection_id,
            }
            for item in self.items
        ])

    def best(self, sort_by: str = "eo:cloud_cover") -> "STACResults":
        """
        Returns a new STACResults containing only the single item with
        the lowest `sort_by` property (lowest cloud cover by default).
        Items missing that property are ranked last.
        """
        if not self.items:
            raise ValueError(
                "Aucun élément à trier : la recherche n'a retourné aucun résultat."
            )
        ranked = sorted(
            self.items,
            key=lambda it: (
                it.properties.get(sort_by) is None,
                it.properties.get(sort_by, float("inf")),
            ),
        )
        best = STACResults([ranked[0]])
        best.provenance = self.provenance
        return best

    def assets(self) -> pd.DataFrame:
        """
        Lists the assets (bands/files) available on the first item:
        asset key, common name (from the STAC `eo` extension, if any),
        media type, and href.
        """
        if not self.items:
            raise ValueError(
                "Aucun élément : la recherche n'a retourné aucun résultat."
            )
        item = self.items[0]
        rows = []
        for key, asset in item.assets.items():
            eo_bands = asset.extra_fields.get("eo:bands") or []
            common_name = eo_bands[0].get("common_name") if eo_bands else None
            rows.append({
                "key": key,
                "common_name": common_name,
                "media_type": getattr(asset, "media_type", None),
                "href": asset.href,
            })
        return pd.DataFrame(rows)

    def filter_year(self, year: int) -> "STACResults":
        """
        Keeps the items describing one year.

        STAC searches return every item whose period touches the requested
        dates: annual products of 2022 end on 2023-01-01 and are also found
        when searching 2023. The start date of the items decides here.
        """
        def start(item) -> str:
            return str(item.properties.get("start_datetime") or item.datetime or "")

        kept = STACResults([item for item in self.items if start(item).startswith(str(year))])
        kept.provenance = self.provenance
        return kept

    def classes(self, band: Optional[str] = None) -> pd.DataFrame:
        """
        Legend of a categorical asset (land cover...), read from the STAC
        metadata: columns ``code``, ``name`` and ``color`` (hex or None).

        Args:
            band: Asset key; default: the first asset that publishes classes.
        """
        if not self.items:
            raise ValueError("Aucun élément : la recherche n'a retourné aucun résultat.")
        item = self.items[0]
        candidates = {band: self._resolve_asset(item, band)} if band else dict(item.assets)
        for asset in candidates.values():
            fields = asset.extra_fields
            rows = [
                {"code": c.get("value"),
                 "name": c.get("title") or c.get("description") or c.get("name"),
                 "color": f"#{c['color_hint'].lstrip('#').lower()}" if c.get("color_hint") else None}
                for c in fields.get("classification:classes") or []
            ] or [
                {"code": value, "name": c.get("summary"), "color": None}
                for c in fields.get("file:values") or [] for value in c.get("values", [])
            ]
            if rows:
                return pd.DataFrame(rows)
        raise ValueError("Aucune légende (classification:classes, file:values) publiée pour cet élément.")

    def _resolve_asset(self, item: "pystac.Item", band: str):
        """Resolves `band` to an asset, by exact key or `eo:bands` common name."""
        if band in item.assets:
            return item.assets[band]
        for asset in item.assets.values():
            eo_bands = asset.extra_fields.get("eo:bands") or []
            if eo_bands and eo_bands[0].get("common_name") == band:
                return asset
        raise ValueError(
            f"Bande '{band}' introuvable parmi les assets: {list(item.assets)}"
        )

    def load(self, bands: List[str], bbox: Optional[BBox] = None, mosaic: bool = False,
             crs: Optional[str] = None, resolution: Optional[float] = None,
             resampling: str = "nearest") -> RasterTools:
        """
        Loads the given bands of the selected item as a RasterTools,
        stacking them in the requested order via rasterio (bands are
        read directly from their (remote) href, no local download).

        Requires exactly one item — call `.best()` first if the search
        matched several. `bands` accepts exact asset keys (e.g. "B04")
        or common names from the STAC `eo` extension (e.g. "red",
        "nir"). `bbox` optionally restricts the read to a
        [xmin, ymin, xmax, ymax] window instead of the full scene.
        Bands must share the same grid (shape/transform); mixing bands
        of different native resolutions will raise — reproject/resample
        them to a common grid first if needed.

        With ``mosaic=True``, all the items are assembled into one raster
        covering ``bbox`` (required), reprojected on the fly when tiles have
        different CRSs; tiles that do not actually cover the area are ignored.
        ``crs``: output CRS (default: the CRS shared by the tiles, else
        EPSG:4326); ``resolution``: output pixel size in units of ``crs``
        (default: native); ``resampling``: "nearest" (default, the only safe
        choice with "mode" for class codes), "bilinear", "cubic"...
        """
        if mosaic:
            return self._load_mosaic(bands, bbox, crs, resolution, resampling)
        if len(self.items) != 1:
            raise ValueError(
                f"load() nécessite un seul élément (obtenu: {len(self.items)}). "
                "Appelez .best() pour sélectionner le meilleur élément, ou "
                "load(..., bbox=..., mosaic=True) pour assembler les tuiles."
            )
        item = self.items[0]
        hrefs = [self._resolve_asset(item, band).href for band in bands]

        arrays = []
        profile: Optional[dict] = None
        for href in hrefs:
            with rasterio.open(href) as src:
                if bbox is not None:
                    # `bbox` is EPSG:4326 (STAC convention); reproject it to
                    # the asset's native CRS before turning it into a window.
                    native_bbox = rasterio.warp.transform_bounds(
                        "EPSG:4326", src.crs, *bbox
                    )
                    window = rasterio.windows.from_bounds(
                        *native_bbox, transform=src.transform
                    )
                    data = src.read(1, window=window)
                    transform = src.window_transform(window)
                else:
                    data = src.read(1)
                    transform = src.transform
                if profile is None:
                    profile = dict(src.profile)
            arrays.append(data)
        stacked = np.stack(arrays, axis=0)
        assert profile is not None  # set by the first band read above
        profile.update(
            transform=transform,
            count=stacked.shape[0],
            height=stacked.shape[1],
            width=stacked.shape[2],
        )
        search = self.provenance or {}
        return stamp(
            RasterTools((stacked, profile)), search.get("provider", "STAC"),
            # signed hrefs (Planetary Computer) carry a SAS token: keep the path only
            [href.split("?")[0] for href in hrefs],
            {"item_id": item.id, "collection": getattr(item, "collection_id", None), "bands": bands,
             "bbox": bbox, "search": search.get("parameters")},
        )


    def _load_mosaic(self, bands: List[str], bbox: Optional[BBox], crs: Optional[str],
                     resolution: Optional[float], resampling: str) -> RasterTools:
        if bbox is None:
            raise ValueError("mosaic=True nécessite bbox=[xmin, ymin, xmax, ymax].")
        if not self.items:
            raise ValueError("Aucun élément : la recherche n'a retourné aucun résultat.")
        years = {str(it.properties.get("start_datetime") or it.datetime or "")[:4] for it in self.items}
        if len(years) > 1:
            raise ValueError(
                f"Les éléments couvrent plusieurs années ({', '.join(sorted(years))}) : "
                "choisissez-en une avec .filter_year(année) avant load(mosaic=True)."
            )
        grids = []
        with rasterio.Env(**_grid.GDAL_OPTIONS):
            for item in self.items:
                with rasterio.open(self._resolve_asset(item, bands[0]).href) as src:
                    whole = _grid.make_grid((bbox[0], bbox[1], bbox[2], bbox[3]), abs(bbox[2] - bbox[0]))
                    if _grid._overlap_window(src, *whole, "EPSG:4326") is not None:
                        grids.append((item, src.crs, src.transform, src.nodata, src.dtypes[0]))
        if not grids:
            raise ValueError("Aucune tuile ne couvre réellement cette zone.")
        items = [g[0] for g in grids]
        _, src_crs, src_transform, nodata, dtype = grids[0]
        same_crs = len({g[1].to_string() for g in grids}) == 1
        out_crs = rasterio.crs.CRS.from_user_input(crs) if crs else (src_crs if same_crs else
                                                                    rasterio.crs.CRS.from_epsg(4326))
        native = out_crs == src_crs
        if resolution is None:
            resolution = src_transform.a
            if not native and out_crs.is_geographic and not src_crs.is_geographic:
                resolution /= _grid.M_PER_DEGREE
            elif not native and src_crs.is_geographic and not out_crs.is_geographic:
                resolution *= _grid.M_PER_DEGREE
        bounds = rasterio.warp.transform_bounds("EPSG:4326", out_crs, *bbox)
        origin = (src_transform.c, src_transform.f) if native else (0.0, 0.0)
        transform, height, width = _grid.make_grid(bounds, resolution, origin)
        fill = 0 if nodata is None else nodata
        hrefs = {band: [self._resolve_asset(it, band).href for it in items] for band in bands}
        stacked = np.stack([
            _grid.mosaic(hrefs[band], transform, height, width, out_crs, fill, dtype, resampling)[0]
            for band in bands
        ])
        profile = dict(driver="GTiff", dtype=dtype, count=len(bands), height=height, width=width,
                       crs=out_crs, transform=transform, nodata=fill)
        search = self.provenance or {}
        return stamp(
            RasterTools((stacked, profile)), search.get("provider", "STAC"),
            [href.split("?")[0] for band in bands for href in hrefs[band]],
            {"item_id": [it.id for it in items], "bands": bands, "bbox": bbox, "mosaic": True,
             "search": search.get("parameters")},
        )


class STAC:
    """
    High-level interface for searching STAC (SpatioTemporal Asset
    Catalog) catalogs and loading the matched imagery.

    Quick example
    --------------
    >>> stac = STAC("planetary-computer")
    >>> images = stac.search(
    ...     collection="sentinel-2-l2a",
    ...     bbox=[-4.05, 5.28, -3.95, 5.38],
    ...     start="2024-01-01",
    ...     end="2024-03-01",
    ...     cloud_cover=20,
    ... )
    >>> best = images.best()
    >>> best.assets()
    >>> rt = best.load(["red", "nir"])
    >>> ndvi = rt.ndvi()
    """

    CATALOGS = {
        "planetary-computer": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "earth-search": "https://earth-search.aws.element84.com/v1",
        "aws-earth-search": "https://earth-search.aws.element84.com/v1",
        "element84": "https://earth-search.aws.element84.com/v1",
        "digital-earth-africa": "https://explorer.digitalearth.africa/stac",
        "copernicus-dataspace": "https://catalogue.dataspace.copernicus.eu/stac",
    }

    def __init__(self, catalog: str = "planetary-computer"):
        """
        Parameters
        ----------
        catalog : name of a preset catalog (see `STAC.CATALOGS` for the
                  available keys) or a direct STAC API root URL.
                  "planetary-computer" automatically signs asset hrefs
                  (required to read Planetary Computer assets) via the
                  `planetary-computer` package.
        """
        pystac_client = _require_pystac_client()
        self.catalog_name = catalog
        self.url = self.CATALOGS.get(catalog, catalog)
        modifier = None
        if catalog == "planetary-computer":
            modifier = _require_planetary_computer().sign_inplace
        self._client = pystac_client.Client.open(self.url, modifier=modifier)

    def search(
        self,
        collection: Union[str, List[str]],
        bbox: BBox,
        start: str,
        end: str,
        cloud_cover: Optional[float] = None,
        limit: int = 100,
        **kwargs,
    ) -> STACResults:
        """
        Searches the catalog.

        Parameters
        ----------
        collection  : collection id, or list of ids (e.g. "sentinel-2-l2a")
        bbox        : [xmin, ymin, xmax, ymax] (EPSG:4326)
        start, end  : "YYYY-MM-DD" bounds of the search window
        cloud_cover : maximum cloud cover percentage (0-100), if the
                      collection publishes an `eo:cloud_cover` property
        limit       : maximum number of items to fetch
        kwargs      : forwarded to `pystac_client.Client.search`
                      (e.g. `query` for additional filters, `sortby`)

        Returns
        -------
        STACResults
        """
        collections = [collection] if isinstance(collection, str) else list(collection)
        query = kwargs.pop("query", {}) or {}
        if cloud_cover is not None:
            query.setdefault("eo:cloud_cover", {"lt": cloud_cover})
        search = self._client.search(
            collections=collections,
            bbox=list(bbox),
            datetime=f"{start}/{end}",
            query=query or None,
            max_items=limit,
            **kwargs,
        )
        return stamp(
            STACResults(list(search.items())), f"STAC API ({self.catalog_name})", f"{self.url}/search",
            {"collections": collections, "bbox": list(bbox), "datetime": f"{start}/{end}",
             "query": query or None, "limit": limit},
        )

    def sources(self) -> pd.DataFrame:
        """Returns a table of the preset STAC catalogs known to this class."""
        return pd.DataFrame([
            {
                "name": "Microsoft Planetary Computer",
                "url": self.CATALOGS["planetary-computer"],
                "description": "Open geospatial data catalog (Sentinel, Landsat, MODIS...); asset hrefs require signing (handled automatically).",
            },
            {
                "name": "AWS Earth Search (Element 84)",
                "url": self.CATALOGS["earth-search"],
                "description": "STAC API of public datasets hosted on AWS (Sentinel-2, Landsat, NAIP...).",
            },
            {
                "name": "Digital Earth Africa",
                "url": self.CATALOGS["digital-earth-africa"],
                "description": "STAC API for Digital Earth Africa's continental Earth observation datasets.",
            },
            {
                "name": "Copernicus Data Space Ecosystem",
                "url": self.CATALOGS["copernicus-dataspace"],
                "description": "ESA's Copernicus Data Space STAC catalog (Sentinel missions).",
            },
        ])

    def __repr__(self) -> str:
        return f"STAC(catalog={self.catalog_name!r}, url={self.url!r})"
