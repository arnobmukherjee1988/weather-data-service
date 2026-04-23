"""
adapters/met_norway.py
----------------------
Adapter for the MET Norway Locationforecast 2.0 API (api.met.no).

- No API key required, but a proper User-Agent is mandatory.
- Returns a DataFrame in the canonical schema defined in src/schema.py.
- IMPORTANT: timestamp_utc is returned as an ISO-8601 UTC string (matches schema).
"""

import logging
from datetime import timezone
from typing import Any

import pandas as pd
import requests

from src.schema import (
    SCHEMA_VERSION,
    COLUMN_NAMES,
    PHYSICAL_BOUNDS,
    empty_canonical_dataframe,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"

# Use a real contact email for polite API usage (MET Norway explicitly asks for this).
USER_AGENT = "weather-data-service/1.0 (arnobmukherjee1988@gmail.com)"

# Mapping: canonical column -> MET Norway variable key inside:
# entry["data"]["instant"]["details"]
#
# NOTE:
# - MET Norway provides sea-level pressure (air_pressure_at_sea_level). That maps to pressure_msl.
# - Do NOT map that same value to surface_pressure; that would be incorrect.
MET_NORWAY_INSTANT_MAP: dict[str, str] = {
    "temperature_2m":       "air_temperature",
    "dew_point_2m":         "dew_point_temperature",
    "relative_humidity_2m": "relative_humidity",
    "wind_speed_10m":       "wind_speed",
    "wind_direction_10m":   "wind_from_direction",
    "wind_gusts_10m":       "wind_speed_of_gust",
    "pressure_msl":         "air_pressure_at_sea_level",
    "cloud_cover":          "cloud_area_fraction",
    "cloud_cover_low":      "cloud_area_fraction_low",
    "cloud_cover_mid":      "cloud_area_fraction_medium",
    "cloud_cover_high":     "cloud_area_fraction_high",
    "visibility":           "visibility",  # present for some responses; safe to attempt
}

# Mapping: canonical column -> MET Norway variable key inside:
# entry["data"]["next_1_hours"]["details"]
MET_NORWAY_NEXT1H_MAP: dict[str, str] = {
    "precipitation":       "precipitation_amount",
    "thunder_probability": "probability_of_thunder",
    # NOTE: We do NOT map shortwave_radiation here.
    # MET Norway's UV index is not the same quantity as W/m² radiation.
}


def fetch(lat: float, lon: float, site_id: str) -> pd.DataFrame:
    """
    Fetch ~9-day forecast from MET Norway for given coordinates.
    Returns a DataFrame in the canonical schema.
    """
    headers = {"User-Agent": USER_AGENT}
    params = {"lat": round(lat, 4), "lon": round(lon, 4)}

    logger.info("MET Norway fetch: lat=%.4f lon=%.4f site_id=%s", lat, lon, site_id)

    try:
        response = requests.get(BASE_URL, params=params, headers=headers, timeout=30)
        response.raise_for_status()
        raw = response.json()
    except requests.RequestException as exc:
        logger.warning("MET Norway request failed: %s", exc)
        return empty_canonical_dataframe()
    except ValueError as exc:
        logger.warning("MET Norway returned invalid JSON: %s", exc)
        return empty_canonical_dataframe()

    return _parse(raw, lat, lon, site_id)


def _parse(raw: dict[str, Any], lat: float, lon: float, site_id: str) -> pd.DataFrame:
    """Transform MET Norway JSON response into the canonical schema."""
    if not isinstance(raw, dict):
        logger.warning("MET Norway: unexpected payload type: %s", type(raw))
        return empty_canonical_dataframe()

    props = raw.get("properties")
    if not isinstance(props, dict):
        logger.warning("MET Norway: missing or invalid 'properties' block.")
        return empty_canonical_dataframe()

    timeseries = props.get("timeseries")
    if not isinstance(timeseries, list):
        logger.warning("MET Norway: missing or invalid 'properties.timeseries'.")
        return empty_canonical_dataframe()

    rows: list[dict[str, Any]] = []

    for entry in timeseries:
        if not isinstance(entry, dict):
            continue

        # Timestamp as ISO string (schema wants object/string)
        t = entry.get("time")
        ts = pd.to_datetime(t, utc=True, errors="coerce")
        if pd.isna(ts):
            continue

        row: dict[str, Any] = {
            "timestamp_utc": ts.tz_convert(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        }

        data = entry.get("data", {}) if isinstance(entry.get("data", {}), dict) else {}

        # Instant variables
        instant_details = (
            data.get("instant", {})
            .get("details", {})
            if isinstance(data.get("instant", {}), dict)
            else {}
        )
        if not isinstance(instant_details, dict):
            instant_details = {}

        for canonical, met_key in MET_NORWAY_INSTANT_MAP.items():
            row[canonical] = instant_details.get(met_key, float("nan"))

        # Next 1-hour accumulated variables (may be absent for some hours)
        next1_details = (
            data.get("next_1_hours", {})
            .get("details", {})
            if isinstance(data.get("next_1_hours", {}), dict)
            else {}
        )
        if not isinstance(next1_details, dict):
            next1_details = {}

        for canonical, met_key in MET_NORWAY_NEXT1H_MAP.items():
            row[canonical] = next1_details.get(met_key, float("nan"))

        rows.append(row)

    if not rows:
        return empty_canonical_dataframe()

    df = pd.DataFrame(rows)

    # Apply physical bounds safely (convert to numeric first)
    for col, (lo, hi) in PHYSICAL_BOUNDS.items():
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").clip(lo, hi)

    # Add metadata
    df["schema_version"] = SCHEMA_VERSION
    df["site_id"] = site_id
    df["source"] = "met_norway"
    df["lat"] = lat
    df["lon"] = lon

    # IMPORTANT: MET Norway does NOT provide true surface pressure (in this endpoint).
    # Keep surface_pressure as NaN rather than duplicating sea-level pressure.
    if "surface_pressure" not in df.columns:
        df["surface_pressure"] = float("nan")

    # Ensure all canonical columns exist
    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = float("nan")

    # Return in canonical order
    return df[COLUMN_NAMES].reset_index(drop=True)
