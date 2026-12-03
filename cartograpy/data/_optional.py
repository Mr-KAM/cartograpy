from __future__ import annotations

from importlib import import_module
from types import ModuleType
from typing import Optional
import logging

logger = logging.getLogger(__name__)


def _import_optional_dependency(module_name: str, extra: str, package_name: Optional[str] = None) -> ModuleType:
    """Imports an optional dependency with an explicit error message."""
    try:
        return import_module(module_name)
    except ImportError as e:
        install_name = package_name or module_name
        raise ImportError(
            f"Cette fonction nécessite l'extra '{extra}' : pip install 'cartograpy[{extra}]' "
            f"(paquet manquant : '{install_name}')"
        ) from e


def _require_wbdata() -> ModuleType:
    return _import_optional_dependency("wbdata", "worldbank")


def _require_osmnx() -> ModuleType:
    return _import_optional_dependency("osmnx", "osm")


def _require_ee() -> ModuleType:
    return _import_optional_dependency("ee", "gee", "earthengine-api")


def _require_geemap() -> ModuleType:
    return _import_optional_dependency("geemap", "gee")


def _require_pystac_client() -> ModuleType:
    return _import_optional_dependency("pystac_client", "stac", "pystac-client")


def _require_planetary_computer() -> ModuleType:
    return _import_optional_dependency("planetary_computer", "stac", "planetary-computer")
