"""
weather_service.py
------------------
Public API for the weather service.

This module exposes the main functionality for fetching weather data
without requiring knowledge of the internal package structure.

Usage:
    from weather_service import fetch_data, run_pipeline

    # Simple usage: fetch data for a single site
    config = {
        "sites": [{"id": "STOCKHOLM-SE", "lat": 59.3293, "lon": 18.0686}],
        "historical": {"start_date": "2020-01-01", "end_date": "today"},
        "forecast": {"horizon_days": 7, "staleness_threshold_hours": 6},
        "sources": {"open_meteo": True, "met_norway": True, "mesan": True},
        "output": {"dir": "./data"},
    }

    run_pipeline(config)

    # Now read the data from disk
    import pandas as pd
    df = pd.read_csv("./data/STOCKHOLM-SE_historical.csv")
"""

from src.ingestion import run_ingestion
from src.file_io import read_csv, historical_path, forecast_path
from src.schema import CANONICAL_COLUMNS, COLUMN_NAMES, COLUMN_UNITS

__version__ = "1.0.0"
__author__ = "Arnob Mukherjee"

__all__ = [
    "run_pipeline",
    "read_csv",
    "historical_path",
    "forecast_path",
    "CANONICAL_COLUMNS",
    "COLUMN_NAMES",
    "COLUMN_UNITS",
]


def run_pipeline(config: dict) -> None:
    """
    Run the full weather data ingestion pipeline.

    This is the main entry point for fetching weather data. It handles:
    - Automatic gap detection (only fetches missing data)
    - Multiple data sources (Open-Meteo, MET Norway, SMHI MESAN)
    - Geographic routing (selects best sources for given coordinates)
    - Forecast staleness checking (avoids unnecessary re-fetches)

    Args:
        config: Configuration dictionary with keys:
            - sites: List of site dicts with 'id', 'lat', 'lon'
            - historical: Dict with 'start_date', 'end_date' (supports 'today')
            - forecast: Dict with 'horizon_days', 'staleness_threshold_hours'
            - sources: Dict with 'open_meteo', 'met_norway', 'mesan' booleans
            - output: Dict with 'dir' for output directory

    Example:
        >>> config = {
        ...     "sites": [{"id": "STOCKHOLM-SE", "lat": 59.33, "lon": 18.07}],
        ...     "historical": {"start_date": "2020-01-01", "end_date": "today"},
        ...     "forecast": {"horizon_days": 7, "staleness_threshold_hours": 6},
        ...     "sources": {"open_meteo": True, "met_norway": True, "mesan": True},
        ...     "output": {"dir": "./data"},
        ... }
        >>> run_pipeline(config)
    """
    run_ingestion(config)
