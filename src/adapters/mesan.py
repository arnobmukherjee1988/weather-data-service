"""
adapters/mesan.py
-----------------
Adapter for SMHI's MESAN analysis product.

Provides observationally-constrained near-real-time weather at ~2.5 km resolution
for Sweden and surrounding areas.

Uses the SMHI MESAN JSON point API — no GRIB parsing required.

IMPORTANT BEHAVIOR:
- We return the latest available analysis only (single snapshot row).
- Output is aligned to the canonical schema in src/schema.py.
- timestamp_utc is returned as an ISO UTC string (schema expects object/string).
"""

import logging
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

BASE_URL = (
    "https://opendata-download-metanalys.smhi.se/api/category/mesan2g/version/1"
    "/geotype/point/lon/{lon}/lat/{lat}/data.json"
)

# SMHI doesn't always require a User-Agent, but it's good practice.
USER_AGENT = "weather-data-service/1.0"

# Mapping: canonical name -> MESAN JSON parameter name
# Source parameter names come from SMHI MESAN point API.
MESAN_PARAM_MAP: dict[str, str] = {
    "temperature_2m":       "t",       # °C
    "relative_humidity_2m": "r",       # %
    "wind_speed_10m":       "ws",      # m/s
    "wind_direction_10m":   "wd",      # degrees
    "precipitation":        "prec1h",  # mm (last hour)
    "snow_depth":           "sn",      # m  (NOTE: schema expects meters)
    "cloud_cover":          "tcc",     # octas (0–8) -> convert to %
    "visibility":           "vis",     # m
    "pressure_msl":         "msl",     # hPa
}

# Unit conversions needed for some MESAN parameters to match canonical schema units
UNIT_CONVERSIONS: dict[str, Any] = {
    "cloud_cover": lambda x: (x / 8.0) * 100.0,  # octas → %
    # Do NOT convert snow_depth: schema unit is meters ("m"), MESAN gives meters.
}


def fetch_latest(lat: float, lon: float, site_id: str) -> pd.DataFrame:
    """
    Fetch the latest MESAN analysis snapshot for a point location.

    Args:
        lat: Site latitude.
        lon: Site longitude.
        site_id: Site label.

    Returns:
        Single-row DataFrame in canonical schema, or empty canonical DataFrame on failure.
    """
    url = BASE_URL.format(lon=round(lon, 4), lat=round(lat, 4))
    logger.info("MESAN fetch: lat=%.4f lon=%.4f (latest analysis)", lat, lon)

    headers = {"User-Agent": USER_AGENT}

    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        raw = response.json()
    except requests.RequestException as exc:
        logger.warning("MESAN: request failed: %s", exc)
        return empty_canonical_dataframe()
    except ValueError as exc:
        logger.warning("MESAN: invalid JSON: %s", exc)
        return empty_canonical_dataframe()

    return _parse_latest(raw, lat, lon, site_id)


def _parse_latest(raw: dict[str, Any], lat: float, lon: float, site_id: str) -> pd.DataFrame:
    """
    Parse MESAN JSON point response into canonical schema.
    Returns ONLY the latest time step (single row).
    """
    if not isinstance(raw, dict):
        logger.warning("MESAN: unexpected payload type: %s", type(raw))
        return empty_canonical_dataframe()

    ts_list = raw.get("timeSeries", [])
    if not isinstance(ts_list, list) or len(ts_list) == 0:
        logger.warning("MESAN: no timeSeries entries in response")
        return empty_canonical_dataframe()

    # Choose latest entry by validTime (robust even if list order changes)
    latest_entry = None
    latest_ts = None

    for entry in ts_list:
        if not isinstance(entry, dict):
            continue
        vt = entry.get("validTime")
        ts = pd.to_datetime(vt, utc=True, errors="coerce")
        if pd.isna(ts):
            continue
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
            latest_entry = entry

    if latest_entry is None or latest_ts is None:
        logger.warning("MESAN: could not parse any validTime timestamps")
        return empty_canonical_dataframe()

    # Schema expects timestamp_utc as an ISO string (object)
    row: dict[str, Any] = {
        "timestamp_utc": latest_ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    }

    # Build a simple dict {param_name: value} for this time step
    params = {}
    for p in latest_entry.get("parameters", []) if isinstance(latest_entry.get("parameters", []), list) else []:
        if not isinstance(p, dict):
            continue
        name = p.get("name")
        values = p.get("values")
        if not name or not isinstance(values, list) or len(values) == 0:
            continue
        params[name] = values[0]

    # Fill canonical fields from MESAN params
    for canonical, mesan_key in MESAN_PARAM_MAP.items():
        if mesan_key not in params:
            continue
        try:
            val = float(params[mesan_key])
        except (TypeError, ValueError):
            continue

        # Unit conversion (only where needed)
        if canonical in UNIT_CONVERSIONS:
            try:
                val = float(UNIT_CONVERSIONS[canonical](val))
            except Exception:
                # If conversion fails, skip rather than crashing
                continue

        # Physical bounds (clip)
        if canonical in PHYSICAL_BOUNDS:
            lo, hi = PHYSICAL_BOUNDS[canonical]
            if val < lo:
                val = lo
            elif val > hi:
                val = hi

        row[canonical] = val

    # Add required metadata
    row["schema_version"] = SCHEMA_VERSION
    row["site_id"] = site_id
    row["source"] = "mesan"
    row["lat"] = lat
    row["lon"] = lon

    # Create DataFrame (single row) and ensure all canonical columns exist
    df = pd.DataFrame([row])

    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = float("nan")

    # Optional: enforce numeric conversion + clipping for any columns present
    # (helps if some values come in as strings)
    for col, (lo, hi) in PHYSICAL_BOUNDS.items():
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").clip(lo, hi)

    return df[COLUMN_NAMES].reset_index(drop=True)
