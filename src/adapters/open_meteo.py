"""
adapters/open_meteo.py
----------------------
Adapter for the Open-Meteo API.

Implements a three-tier strategy:
  Tier 1 — ERA5 archive (pre-2017): https://archive-api.open-meteo.com/v1/archive
  Tier 2 — Historical Forecast (2017 → yesterday): https://historical-forecast-api.open-meteo.com/v1/forecast
  Tier 3 — Forecast (today onwards): https://api.open-meteo.com/v1/forecast

The fetch() function automatically splits a requested date range across tiers
and concatenates the results into the canonical schema.
"""

import logging
import time
from datetime import date, datetime, timedelta, timezone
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

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HIST_FCST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Tier 2 starts from this date (IFS historical archive begins 2017-01-01)
HIST_FCST_START = date(2017, 1, 1)

# Mapping: canonical name -> Open-Meteo variable name
# (Only include canonical fields that Open-Meteo can provide.)
OPEN_METEO_VAR_MAP: dict[str, str] = {
    "temperature_2m": "temperature_2m",
    "apparent_temperature": "apparent_temperature",
    "dew_point_2m": "dew_point_2m",
    "relative_humidity_2m": "relative_humidity_2m",
    "wind_speed_10m": "wind_speed_10m",
    "wind_direction_10m": "wind_direction_10m",
    "wind_gusts_10m": "wind_gusts_10m",
    "shortwave_radiation": "shortwave_radiation",
    "direct_radiation": "direct_radiation",
    "diffuse_radiation": "diffuse_radiation",
    "precipitation": "precipitation",
    "snowfall": "snowfall",
    "cloud_cover": "cloud_cover",
    "cloud_cover_low": "cloud_cover_low",
    "cloud_cover_mid": "cloud_cover_mid",
    "cloud_cover_high": "cloud_cover_high",
    "surface_pressure": "surface_pressure",
    "pressure_msl": "pressure_msl",
    "vapour_pressure_deficit": "vapour_pressure_deficit",
    "et0_fao_evapotranspiration": "et0_fao_evapotranspiration",
    "snow_depth": "snow_depth",
    "soil_temperature_0cm": "soil_temperature_0cm",
    "visibility": "visibility",
    "thunder_probability": "thunderstorm_probability",
}


def _to_utc(dt: datetime) -> datetime:
    """Ensure datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def fetch(
    lat: float,
    lon: float,
    start: datetime,
    end: datetime,
    site_id: str,
) -> pd.DataFrame:
    """
    Fetch hourly weather from Open-Meteo for [start, end] (inclusive by date).

    Returns a canonical DataFrame with COLUMN_NAMES.
    """
    start = _to_utc(start)
    end = _to_utc(end)

    today = datetime.now(tz=timezone.utc).date()
    start_d = start.date()
    end_d = end.date()

    segments: list[tuple[date, date, str, str]] = []

    # Tier 1: ERA5 archive (pre-2017)
    if start_d < HIST_FCST_START:
        tier1_end = min(end_d, HIST_FCST_START - timedelta(days=1))
        segments.append((start_d, tier1_end, ARCHIVE_URL, "archive/ERA5"))

    # Tier 2: Historical Forecast API (2017 → yesterday)
    tier2_start = max(start_d, HIST_FCST_START)
    tier2_end = min(end_d, today - timedelta(days=1))
    if tier2_start <= tier2_end:
        segments.append((tier2_start, tier2_end, HIST_FCST_URL, "historical-forecast/IFS"))

    # Tier 3: Forecast API (today onwards)
    if end_d >= today:
        tier3_start = max(start_d, today)
        segments.append((tier3_start, end_d, FORECAST_URL, "forecast"))

    if not segments:
        logger.warning("Open-Meteo: no segments to fetch for %s → %s", start_d, end_d)
        return empty_canonical_dataframe()

    frames: list[pd.DataFrame] = []
    for seg_start, seg_end, url, label in segments:
        logger.info("Open-Meteo fetch: %s → %s (%s)", seg_start, seg_end, label)
        df = _fetch_segment(lat, lon, seg_start, seg_end, url, site_id, label)
        if not df.empty:
            frames.append(df)

    if not frames:
        return empty_canonical_dataframe()

    combined = pd.concat(frames, ignore_index=True)

    # Safer duplicate handling (even if you later batch multiple sites)
    combined = combined.drop_duplicates(subset=["site_id", "timestamp_utc"]).sort_values(
        ["site_id", "timestamp_utc"]
    )
    return combined.reset_index(drop=True)


def _fetch_segment(
    lat: float,
    lon: float,
    start_d: date,
    end_d: date,
    url: str,
    site_id: str,
    label: str,
) -> pd.DataFrame:
    """Fetch a single date-range segment from the given Open-Meteo endpoint."""
    om_variables = list(OPEN_METEO_VAR_MAP.values())

    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join(om_variables),
        "timezone": "UTC",
        "start_date": start_d.strftime("%Y-%m-%d"),
        "end_date": end_d.strftime("%Y-%m-%d"),
        # IMPORTANT: keep wind speeds consistent across ALL tiers
        # Open-Meteo forecast defaults can differ (often km/h).
        "wind_speed_unit": "ms",
    }

    _retry_delays = [5, 15, 30]  # seconds between retries on 429
    for attempt, delay in enumerate([0] + _retry_delays):
        if delay:
            logger.info("Open-Meteo [%s] rate-limited (429); retrying in %ds (attempt %d/4)...", label, delay, attempt + 1)
            time.sleep(delay)
        try:
            response = requests.get(url, params=params, timeout=60)
            if response.status_code == 429:
                if attempt < len(_retry_delays):
                    continue
                logger.warning("Open-Meteo [%s] still rate-limited after retries; skipping segment.", label)
                return empty_canonical_dataframe()
            response.raise_for_status()
            raw = response.json()
            break
        except requests.RequestException as exc:
            logger.warning("Open-Meteo [%s] request failed: %s", label, exc)
            return empty_canonical_dataframe()
        except ValueError as exc:
            logger.warning("Open-Meteo [%s] invalid JSON: %s", label, exc)
            return empty_canonical_dataframe()
    else:
        return empty_canonical_dataframe()

    return _parse(raw, lat, lon, site_id, label)


def _parse(
    raw: dict,
    lat: float,
    lon: float,
    site_id: str,
    label: str = "open_meteo",
) -> pd.DataFrame:
    """Transform Open-Meteo JSON response into the canonical schema."""
    # Open-Meteo can return error payloads; handle gracefully.
    if not isinstance(raw, dict):
        logger.warning("Open-Meteo [%s] unexpected payload type: %s", label, type(raw))
        return empty_canonical_dataframe()

    if raw.get("error") is True:
        logger.warning("Open-Meteo [%s] API error: %s", label, raw.get("reason", "unknown"))
        return empty_canonical_dataframe()

    hourly = raw.get("hourly")
    if not isinstance(hourly, dict):
        logger.warning("Open-Meteo [%s] missing or invalid 'hourly' block.", label)
        return empty_canonical_dataframe()

    times = hourly.get("time")
    if times is None:
        logger.warning("Open-Meteo [%s] missing 'hourly.time'.", label)
        return empty_canonical_dataframe()

    # timestamp_utc is stored as an ISO 8601 string per the canonical schema.
    ts = pd.Series(pd.to_datetime(times, utc=True, errors="coerce"))
    if ts.isna().all():
        logger.warning("Open-Meteo [%s] could not parse any timestamps.", label)
        return empty_canonical_dataframe()

    df = pd.DataFrame({"timestamp_utc": ts.dt.strftime("%Y-%m-%dT%H:%M:%SZ")})

    # Fill data columns that are present in the response
    reverse_map = {v: k for k, v in OPEN_METEO_VAR_MAP.items()}  # open-meteo var -> canonical var
    for om_var, canonical_var in reverse_map.items():
        if om_var in hourly:
            df[canonical_var] = hourly[om_var]

    # Apply physical bounds (simple clipping)
    for col, (lo, hi) in PHYSICAL_BOUNDS.items():
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").clip(lo, hi)

    # Add metadata
    df["schema_version"] = SCHEMA_VERSION
    df["site_id"] = site_id
    df["source"] = f"open_meteo/{label}"
    df["lat"] = lat
    df["lon"] = lon

    # Ensure all canonical columns exist
    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = float("nan")

    # Return in canonical order
    return df[COLUMN_NAMES].reset_index(drop=True)
