"""
api.py
------
FastAPI REST API wrapper for the weather service.
Provides easy HTTP access to weather data fetching without requiring code changes.

Usage:
    pip install fastapi uvicorn
    python api.py
    Open http://127.0.0.1:8000/docs for Swagger UI

Environment variables:
    API_KEY: Comma-separated list of valid API keys (default: "dev-key")
    API_PORT: Server port (default: 8000)
    API_HOST: Server host (default: 127.0.0.1)
"""

import logging
import os
from datetime import datetime, timezone
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Depends, Header, Query
from fastapi.responses import JSONResponse
import pandas as pd

from src.ingestion import run_ingestion
from src.file_io import read_csv, historical_path, forecast_path

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("api")

# API configuration from environment
_api_key_env = os.getenv("API_KEY", "").strip()
if not _api_key_env:
    import warnings
    warnings.warn(
        "API_KEY environment variable is not set. Falling back to insecure 'dev-key'. "
        "Set API_KEY before deploying to production.",
        stacklevel=1,
    )
    _api_key_env = "dev-key"
VALID_API_KEYS = set(_api_key_env.split(","))
API_PORT = int(os.getenv("API_PORT", 8000))
API_HOST = os.getenv("API_HOST", "127.0.0.1")
DATA_DIR = os.getenv("DATA_DIR", "./data")

app = FastAPI(
    title="Weather Data Service API",
    description="Fetch harmonised weather data from multiple sources for any location.",
    version="1.0.0",
)


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def verify_api_key(x_api_key: str = Header(...)) -> str:
    """
    Verify API key from X-API-Key header.
    """
    if x_api_key not in VALID_API_KEYS:
        logger.warning("Invalid API key attempt")
        raise HTTPException(status_code=403, detail="Invalid API key")
    return x_api_key


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

class WeatherRequest:
    """Represents a weather data fetch request."""
    def __init__(self, site_id: str, lat: float, lon: float, start_date: str, end_date: str):
        self.site_id = site_id
        self.lat = lat
        self.lon = lon
        self.start_date = start_date
        self.end_date = end_date


# ---------------------------------------------------------------------------
# Health & Info
# ---------------------------------------------------------------------------

@app.get("/health", tags=["System"])
def health_check():
    """
    Health check endpoint.
    """
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "1.0.0",
    }


@app.get("/info", tags=["System"])
def api_info():
    """
    API information and available endpoints.
    """
    return {
        "name": "Weather Data Service API",
        "version": "1.0.0",
        "description": "Harmonised weather data from multiple sources for any location",
        "endpoints": {
            "historical": "GET /data/historical - Fetch historical weather data",
            "forecast": "GET /data/forecast - Fetch weather forecast",
            "combined": "GET /data/combined - Fetch both historical and forecast",
        },
        "data_sources": [
            "Open-Meteo (ERA5, IFS)",
            "MET Norway (Nordic forecast)",
            "SMHI MESAN (Swedish real-time)",
        ],
        "authentication": "Include X-API-Key header in all data requests",
    }


# ---------------------------------------------------------------------------
# Data endpoints
# ---------------------------------------------------------------------------

@app.get("/data/historical", tags=["Data"])
def fetch_historical(
    site_id: str = Query(..., description="Site identifier (e.g., 'stockholm')"),
    lat: float = Query(..., description="Latitude (WGS84)"),
    lon: float = Query(..., description="Longitude (WGS84)"),
    start_date: str = Query(..., description="Start date (YYYY-MM-DD or 'today')"),
    end_date: str = Query(..., description="End date (YYYY-MM-DD or 'today')"),
    api_key: str = Depends(verify_api_key),
):
    """
    Fetch historical weather data for a given site and date range.

    Returns hourly data with temperature, humidity, wind, radiation, and more.
    The service automatically manages gaps — on repeated calls, only missing
    periods are re-fetched.

    **Parameters:**
    - `site_id`: Human-readable site label (used in file naming)
    - `lat`, `lon`: Location coordinates
    - `start_date`, `end_date`: Date range (supports 'today')

    **Response:** CSV data as JSON (array of records)
    """
    try:
        logger.info("Historical data request: %s (%f, %f) %s → %s", site_id, lat, lon, start_date, end_date)

        # Build minimal config for ingestion
        config = {
            "sites": [{"id": site_id, "lat": lat, "lon": lon}],
            "historical": {
                "start_date": start_date,
                "end_date": end_date,
            },
            "forecast": {"horizon_days": 0, "staleness_threshold_hours": 999},  # Skip forecast
            "sources": {"open_meteo": True, "met_norway": False, "mesan": False},
            "output": {"dir": DATA_DIR},
        }

        # Run ingestion
        run_ingestion(config)

        # Read and return the data
        hist_start = datetime.strptime(start_date.replace("today", datetime.now().strftime("%Y-%m-%d")), "%Y-%m-%d")
        hist_file = historical_path(DATA_DIR, site_id, hist_start, hist_start)

        df = read_csv(hist_file)
        if df is None or df.empty:
            raise HTTPException(status_code=404, detail="No data found for the given parameters")

        return {
            "site_id": site_id,
            "lat": lat,
            "lon": lon,
            "rows": len(df),
            "columns": list(df.columns),
            "data": df.to_dict(orient="records"),
        }

    except Exception as exc:
        logger.exception("Historical fetch failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to fetch data: {str(exc)}")


@app.get("/data/forecast", tags=["Data"])
def fetch_forecast(
    site_id: str = Query(..., description="Site identifier (e.g., 'stockholm')"),
    lat: float = Query(..., description="Latitude (WGS84)"),
    lon: float = Query(..., description="Longitude (WGS84)"),
    horizon_days: int = Query(7, description="Forecast horizon in days (1–14)"),
    api_key: str = Depends(verify_api_key),
):
    """
    Fetch weather forecast for a given site.

    Returns hourly forecast data for the next N days. Data is refreshed
    when older than the staleness threshold (default 6 hours).

    **Parameters:**
    - `site_id`: Human-readable site label
    - `lat`, `lon`: Location coordinates
    - `horizon_days`: Forecast length (default 7)

    **Response:** CSV data as JSON (array of records)
    """
    try:
        logger.info("Forecast request: %s (%f, %f) horizon=%d days", site_id, lat, lon, horizon_days)

        if not 1 <= horizon_days <= 14:
            raise ValueError("horizon_days must be between 1 and 14")

        # Build minimal config for forecast-only
        config = {
            "sites": [{"id": site_id, "lat": lat, "lon": lon}],
            "historical": {"start_date": "today", "end_date": "today"},  # Dummy
            "forecast": {"horizon_days": horizon_days, "staleness_threshold_hours": 6},
            "sources": {"open_meteo": True, "met_norway": True, "mesan": False},
            "output": {"dir": DATA_DIR},
        }

        # Run ingestion
        run_ingestion(config)

        # Read and return the data
        fc_file = forecast_path(DATA_DIR, site_id)
        df = read_csv(fc_file)

        if df is None or df.empty:
            raise HTTPException(status_code=404, detail="No forecast data found")

        return {
            "site_id": site_id,
            "lat": lat,
            "lon": lon,
            "horizon_days": horizon_days,
            "rows": len(df),
            "columns": list(df.columns),
            "data": df.to_dict(orient="records"),
        }

    except Exception as exc:
        logger.exception("Forecast fetch failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to fetch forecast: {str(exc)}")


@app.get("/data/combined", tags=["Data"])
def fetch_combined(
    site_id: str = Query(..., description="Site identifier"),
    lat: float = Query(..., description="Latitude (WGS84)"),
    lon: float = Query(..., description="Longitude (WGS84)"),
    start_date: str = Query(..., description="Historical start date (YYYY-MM-DD or 'today')"),
    end_date: str = Query(..., description="Historical end date (YYYY-MM-DD or 'today')"),
    forecast_horizon_days: int = Query(7, description="Forecast horizon in days"),
    api_key: str = Depends(verify_api_key),
):
    """
    Fetch both historical data and forecast in a single request.

    This is a convenience endpoint that combines historical and forecast
    into one response.

    **Response:** JSON with separate "historical" and "forecast" keys
    """
    try:
        logger.info("Combined request: %s (%f, %f) hist: %s→%s, fc: %d days",
                    site_id, lat, lon, start_date, end_date, forecast_horizon_days)

        # Build full config
        config = {
            "sites": [{"id": site_id, "lat": lat, "lon": lon}],
            "historical": {
                "start_date": start_date,
                "end_date": end_date,
            },
            "forecast": {"horizon_days": forecast_horizon_days, "staleness_threshold_hours": 6},
            "sources": {"open_meteo": True, "met_norway": True, "mesan": False},
            "output": {"dir": DATA_DIR},
        }

        # Run ingestion
        run_ingestion(config)

        # Read both files
        hist_start = datetime.strptime(start_date.replace("today", datetime.now().strftime("%Y-%m-%d")), "%Y-%m-%d")
        hist_file = historical_path(DATA_DIR, site_id, hist_start, hist_start)
        fc_file = forecast_path(DATA_DIR, site_id)

        df_hist = read_csv(hist_file)
        df_fc = read_csv(fc_file)

        return {
            "site_id": site_id,
            "lat": lat,
            "lon": lon,
            "historical": {
                "rows": len(df_hist) if df_hist is not None else 0,
                "columns": list(df_hist.columns) if df_hist is not None else [],
                "data": df_hist.to_dict(orient="records") if df_hist is not None else [],
            },
            "forecast": {
                "rows": len(df_fc) if df_fc is not None else 0,
                "columns": list(df_fc.columns) if df_fc is not None else [],
                "data": df_fc.to_dict(orient="records") if df_fc is not None else [],
            },
        }

    except Exception as exc:
        logger.exception("Combined fetch failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to fetch data: {str(exc)}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def _free_port(preferred: int, host: str = "127.0.0.1") -> int:
    """Return preferred port if free, otherwise scan upward then let the OS pick."""
    import socket
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        return s.getsockname()[1]


if __name__ == "__main__":
    port = _free_port(API_PORT, API_HOST)
    if port != API_PORT:
        logger.warning("Port %d in use — binding to %d instead", API_PORT, port)

    logger.info("Starting API server on %s:%d", API_HOST, port)
    logger.info("API docs available at http://%s:%d/docs", API_HOST, port)
    logger.info("Loaded %d valid API keys", len(VALID_API_KEYS))

    uvicorn.run(
        app,
        host=API_HOST,
        port=port,
        log_level="info",
    )
