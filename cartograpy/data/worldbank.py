from __future__ import annotations

from ._optional import _require_wbdata
from cartograpy.provenance import stamp
import pandas as pd
import logging

logger = logging.getLogger(__name__)


class WorldBank:
    def __init__(self):
        self.api_key = ""
        self._wbdata = _require_wbdata()
    
    def get_sources(self):
        # Returns a list of data sources available on the World Bank's site.
        return self._wbdata.get_sources()
    
    def get_indicators(self, source=1, query=None, topic=None):
        """Lists World Bank indicators.

        Parameters
        ----------
        source : int, str or None
            Catalogue to list (1 = Doing Business, 2 = World Development Indicators...,
            see ``get_sources()``). ``None`` searches every catalogue.
        query : str or compiled regex, optional
            Keeps the indicators whose name matches, case-insensitive
            (e.g. ``"population"``, ``"access to electricity"``).
        topic : int, str or None, optional
            Restricts to a topic (e.g. 11 = Poverty, 19 = Climate change).
        """
        kwargs = {"source": source}
        if query is not None:
            import re
            kwargs["query"] = query if isinstance(query, re.Pattern) else re.compile(str(query), re.IGNORECASE)
        if topic is not None:
            kwargs["topic"] = topic
        return self._wbdata.get_indicators(**kwargs)

    def get_countries(self, query=None):
        """Lists the countries and aggregates; ``query`` filters by name."""
        return self._wbdata.get_countries(query=query) if query is not None else self._wbdata.get_countries()
    
    def get_data(self, indicators, country='all', **kwargs):
        df = self._wbdata.get_dataframe(indicators, country, **kwargs)
        codes = ";".join(indicators) if isinstance(indicators, dict) else str(indicators)
        countries = ";".join(country) if isinstance(country, (list, tuple)) else country
        return stamp(
            df, "World Bank Open Data (API v2 via wbdata)",
            f"https://api.worldbank.org/v2/country/{countries}/indicator/{codes}",
            {"indicators": indicators, "country": country, **kwargs},
            license="CC BY 4.0",
        )

    def sources(self) -> pd.DataFrame:
        """Returns a table of the data sources used by this class."""
        return pd.DataFrame([
            {
                "name": "World Bank Open Data",
                "url": "https://data.worldbank.org/",
                "description": "Global development indicators (get_data, get_indicators, get_countries).",
            },
        ])
