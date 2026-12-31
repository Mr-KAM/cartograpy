from __future__ import annotations

import pandas as pd
import geopandas as gpd
import requests
import zipfile
import io
import os
import glob
import shutil
import logging

from cartograpy.provenance import stamp
from . import _http

_HYDROSHEDS_LICENSE = "HydroSHEDS license (free, attribution required)"

logger = logging.getLogger(__name__)


class Hydro :
    def __init__(self,output_dir="data/hydro"):
        
        self.output_dir=output_dir
        self.valid_regions=['af', 'as', 'au', 'eu', 'na', 'sa']


    def download(self,region: str, output_dir: str = "hydrorivers_data") -> gpd.GeoDataFrame:
        """
        Downloads and loads the HydroRIVERS data for a given region.

        Parameters:
            region (str): Region code (e.g. 'af', 'as', 'eu', 'na', 'sa', 'au').
            output_dir (str): Local folder where the files will be extracted.

        Returns:
            gpd.GeoDataFrame: The HydroRIVERS data as a GeoDataFrame.
        """
        self.output_dir=output_dir
        region = region.lower()
        valid_regions = self.valid_regions
        
        if region not in valid_regions:
            raise ValueError(f"Région invalide. Utilisez l’un de ces codes : {valid_regions}")
        
        url = f"https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10_{region}_shp.zip"
        region_dir = os.path.join(output_dir, region)

        if not os.path.exists(region_dir):
            os.makedirs(region_dir, exist_ok=True)
            try:
                response = _http.check_response(_http.get(requests, url, "HydroSHEDS", timeout=600), "HydroSHEDS")
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    z.extractall(region_dir)
            except (_http.ServiceError, zipfile.BadZipFile):
                # don't leave an empty folder that would skip the download next time
                shutil.rmtree(region_dir, ignore_errors=True)
                raise

        # Load the shapefile

        shapefile_path = os.path.join(region_dir, f'HydroRIVERS_v10_{region}_shp', f'HydroRIVERS_v10_{region}.shp')
        if not os.path.exists(shapefile_path):
            raise FileNotFoundError(f"Fichier {shapefile_path} introuvable après extraction.")

        rivers = stamp(gpd.read_file(shapefile_path), "HydroSHEDS HydroRIVERS v1.0", url,
                       {"region": region}, license=_HYDROSHEDS_LICENSE)
        self.rivers_data = rivers
        return rivers
    
    def rivers(self, region: str, resolution: int = 15, output_dir: str = "hydrorivers_data") -> gpd.GeoDataFrame:
        """
        Downloads and loads the HydroRIVERS river network for a given region.

        Same result as :meth:`download`. Up to version 3.2.0 this method returned
        the HydroSHEDS beta basin archive despite its name; that layer is now
        :meth:`basins_archive`.

        Parameters:
            region (str): Region code (e.g. 'af', 'as', 'eu', 'na', 'sa', 'au').
            resolution (int): Kept for compatibility. HydroRIVERS exists only at
                15 arc-seconds, so any other value raises ``ValueError``.
            output_dir (str): Local folder where the files will be extracted.

        Returns:
            gpd.GeoDataFrame: River reaches (lines), with ``ORD_STRA``,
            ``DIS_AV_CMS`` and the other HydroRIVERS attributes.
        """
        if resolution != 15:
            raise ValueError(
                "HydroRIVERS n'existe qu'à 15 secondes d'arc. Pour l'archive des "
                "bassins à 30 secondes, utilisez basins_archive(region, resolution=30)."
            )
        return self.download(region, output_dir=output_dir)

    def basins_archive(self, region: str, resolution: int = 15, output_dir: str = "hydrorivers_data") -> gpd.GeoDataFrame:
        """
        Downloads and loads the HydroSHEDS v1 beta basin archive for a region.

        This is what ``rivers()`` returned up to version 3.2.0. For hierarchical
        watersheds by level, prefer :meth:`basins` (HydroBASINS).

        Parameters:
            region (str): Region code (e.g. 'af', 'as', 'eu', 'na', 'sa', 'au').
            resolution (int): Data resolution, 15 or 30 (arc-seconds).
            output_dir (str): Local folder where the files will be extracted.

        Returns:
            gpd.GeoDataFrame: The basins data as a GeoDataFrame.
        """
        if resolution not in (15, 30):
            raise ValueError("La résolution doit être 15 ou 30.")

        region = region.lower()
        valid_regions = self.valid_regions

        if region not in valid_regions:
            raise ValueError(f"Région invalide. Utilisez l’un de ces codes : {valid_regions}")

        url = (
            f"https://data.hydrosheds.org/file/hydrosheds-v1-archive/SHP/"
            f"bas_{resolution}s_shp/{region}_bas_{resolution}s_beta.zip"
        )
        region_dir = os.path.join(output_dir, f"{region}_bas_{resolution}s")

        if not os.path.exists(region_dir):
            os.makedirs(region_dir, exist_ok=True)
            try:
                response = _http.check_response(_http.get(requests, url, "HydroSHEDS", timeout=600), "HydroSHEDS")
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    z.extractall(region_dir)
            except (_http.ServiceError, zipfile.BadZipFile):
                # don't leave an empty folder that would skip the download next time
                shutil.rmtree(region_dir, ignore_errors=True)
                raise

        shapefiles = glob.glob(os.path.join(region_dir, "**", "*.shp"), recursive=True)
        if not shapefiles:
            raise FileNotFoundError(f"Aucun fichier .shp trouvé dans {region_dir} après extraction.")

        basins = stamp(gpd.read_file(shapefiles[0]), "HydroSHEDS", url,
                       {"region": region, "resolution": resolution}, license=_HYDROSHEDS_LICENSE)
        self.basins_data = basins
        return basins

    def basins(self, region: str, level: str = "01", output_dir: str = "hydrorivers_data") -> gpd.GeoDataFrame:
        """
        Downloads and loads the HydroBASINS watersheds for a given region.

        Parameters:
            region (str): Region code (e.g. 'af', 'as', 'eu', 'na', 'sa', 'au').
            level (str): Basin delineation level, from "01" to "12".
            output_dir (str): Local folder where the files will be extracted.

        Returns:
            gpd.GeoDataFrame: The watershed data as a GeoDataFrame.
        """
        try:
            level_int = int(level)
        except (TypeError, ValueError):
            raise ValueError("Le niveau doit être un nombre entre 01 et 12.")
        if not 1 <= level_int <= 12:
            raise ValueError("Le niveau doit être compris entre 01 et 12.")
        level = f"{level_int:02d}"

        region = region.lower()
        valid_regions = self.valid_regions

        if region not in valid_regions:
            raise ValueError(f"Région invalide. Utilisez l’un de ces codes : {valid_regions}")

        url = f"https://data.hydrosheds.org/file/HydroBASINS/standard/hybas_{region}_lev{level}_v1c.zip"
        region_dir = os.path.join(output_dir, f"{region}_hybas_lev{level}")

        if not os.path.exists(region_dir):
            os.makedirs(region_dir, exist_ok=True)
            try:
                response = _http.check_response(_http.get(requests, url, "HydroSHEDS", timeout=600), "HydroSHEDS")
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    z.extractall(region_dir)
            except (_http.ServiceError, zipfile.BadZipFile):
                # don't leave an empty folder that would skip the download next time
                shutil.rmtree(region_dir, ignore_errors=True)
                raise

        shapefiles = glob.glob(os.path.join(region_dir, "**", "*.shp"), recursive=True)
        if not shapefiles:
            raise FileNotFoundError(f"Aucun fichier .shp trouvé dans {region_dir} après extraction.")

        basins = stamp(gpd.read_file(shapefiles[0]), "HydroSHEDS HydroBASINS v1c", url,
                       {"region": region, "level": level}, license=_HYDROSHEDS_LICENSE)
        self.hydrobasins_data = basins
        return basins

    def sources(self) -> pd.DataFrame:
        """
        Returns a table of the data sources used by this class.

        Returns:
            pd.DataFrame: Columns 'name', 'url', 'description'.
        """
        return pd.DataFrame([
            {
                "name": "HydroRIVERS",
                "url": "https://www.hydrosheds.org/products/hydrorivers",
                "description": "Global river network (used by download() and rivers()).",
            },
            {
                "name": "HydroSHEDS - basins (v1 archive)",
                "url": "https://www.hydrosheds.org/hydrosheds-core-downloads",
                "description": "Hydrographic basins, beta archive (used by basins_archive()).",
            },
            {
                "name": "HydroBASINS",
                "url": "https://www.hydrosheds.org/products/hydrobasins",
                "description": "Hierarchical watersheds by level (used by basins()).",
            },
        ])

    def describe_variables(self) -> str:
        """
        Returns a text description of the main variables in the HydroRIVERS data.
        """
        description = """
    📘 Description des variables HydroRIVERS :
| Nom          | Signification                    | Unité / Type         |
| ------------ | -------------------------------- | -------------------- |
| `HYRIV_ID`   | ID du tronçon                    | entier               |
| `NEXT_DOWN`  | ID du tronçon aval               | entier               |
| `MAIN_RIV`   | ID du fleuve principal           | entier               |
| `LENGTH_KM`  | Longueur du segment              | km (float)           |
| `DIST_DN_KM` | Distance jusqu'à l'embouchure    | km (float)           |
| `DIST_UP_KM` | Distance depuis la source        | km (float)           |
| `CATCH_SKM`  | Surface locale du bassin versant | km² (float)          |
| `UPLAND_SKM` | Surface totale en amont          | km² (float)          |
| `ENDORHEIC`  | 1 = bassin fermé, 0 = ouvert     | booléen (int)        |
| `DIS_AV_CMS` | Débit moyen                      | m³/s (float)         |
| `ORD_STRA`   | Ordre de Strahler                | entier               |
| `ORD_CLAS`   | Classe hiérarchique simplifiée   | entier               |
| `ORD_FLOW`   | Ordre de flux                    | entier               |
| `HYBAS_L12`  | Code du bassin de niveau 12      | entier (catégorique) |
  """
        return description
