"""
schema.py
---------
Single source of truth for the canonical weather data schema.
All source adapters must transform their raw output into this structure.
Columns are fixed at file creation and never change — only rows are appended.
"""

#from dataclasses import dataclass, field
from typing import Any
import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Schema version — bump this only when the column set changes in a future
# major release. Existing files retain their version; new files get the latest.
# ---------------------------------------------------------------------------
SCHEMA_VERSION = 1


# ---------------------------------------------------------------------------
# Canonical column definitions
# (name, dtype, unit, description)
# ---------------------------------------------------------------------------
CANONICAL_COLUMNS: list[tuple[str, str, str, str]] = [
    # --- Metadata ---
    ("schema_version",              "int8",    "-",      "Schema version for forward compatibility"),
    ("site_id",                     "object",  "-",      "Human-readable site label from config"),
    ("timestamp_utc",               "object",  "UTC",    "ISO 8601 timestamp, always UTC"),
    ("source",                      "object",  "-",      "Data source name: open_meteo | met_norway | mesan"),
    ("lat",                         "float64", "deg",    "Latitude (WGS84)"),
    ("lon",                         "float64", "deg",    "Longitude (WGS84)"),

    # --- Temperature ---
    ("temperature_2m",              "float64", "°C",     "Air temperature at 2m height"),
    ("apparent_temperature",        "float64", "°C",     "Feels-like temperature"),
    ("dew_point_2m",                "float64", "°C",     "Dew point at 2m — condensation risk indicator"),

    # --- Humidity ---
    ("relative_humidity_2m",        "float64", "%",      "Relative humidity at 2m"),

    # --- Wind ---
    ("wind_speed_10m",              "float64", "m/s",    "Wind speed at 10m — convective cooling driver"),
    ("wind_direction_10m",          "float64", "deg",    "Wind direction at 10m (0–360°)"),
    ("wind_gusts_10m",              "float64", "m/s",    "Wind gusts at 10m"),

    # --- Radiation ---
    ("shortwave_radiation",         "float64", "W/m²",   "Global horizontal irradiance"),
    ("direct_radiation",            "float64", "W/m²",   "Direct normal irradiance"),
    ("diffuse_radiation",           "float64", "W/m²",   "Diffuse horizontal irradiance"),

    # --- Precipitation & Cloud ---
    ("precipitation",               "float64", "mm",     "Total precipitation"),
    ("snowfall",                    "float64", "cm",     "Snowfall amount"),
    ("cloud_cover",                 "float64", "%",      "Total cloud cover"),
    ("cloud_cover_low",             "float64", "%",      "Low-level cloud cover"),
    ("cloud_cover_mid",             "float64", "%",      "Mid-level cloud cover"),
    ("cloud_cover_high",            "float64", "%",      "High-level cloud cover"),

    # --- Pressure & Atmosphere ---
    ("surface_pressure",            "float64", "hPa",    "Atmospheric pressure at surface"),
    ("pressure_msl",                "float64", "hPa",    "Mean sea-level pressure"),

    # --- Derived / Supplementary ---
    ("vapour_pressure_deficit",     "float64", "kPa",    "VPD — insulation stress indicator"),
    ("et0_fao_evapotranspiration",  "float64", "mm",     "Reference evapotranspiration"),
    ("snow_depth",                  "float64", "m",      "Snow depth on ground"),
    ("soil_temperature_0cm",        "float64", "°C",     "Soil surface temperature"),
    ("visibility",                  "float64", "m",      "Horizontal visibility"),
    ("thunder_probability",         "float64", "%",      "Probability of thunderstorm — lightning risk"),
]

COLUMN_NAMES: list[str] = [c[0] for c in CANONICAL_COLUMNS]
COLUMN_DTYPES: dict[str, str] = {c[0]: c[1] for c in CANONICAL_COLUMNS}
COLUMN_UNITS: dict[str, str] = {c[0]: c[2] for c in CANONICAL_COLUMNS}

# Physical plausibility bounds for validation (min, max)
PHYSICAL_BOUNDS: dict[str, tuple[float, float]] = {
    "temperature_2m":             (-80.0,  60.0),
    "apparent_temperature":       (-80.0,  70.0),
    "dew_point_2m":               (-80.0,  40.0),
    "relative_humidity_2m":       (  0.0, 100.0),
    "wind_speed_10m":             (  0.0, 120.0),
    "wind_direction_10m":         (  0.0, 360.0),
    "wind_gusts_10m":             (  0.0, 180.0),
    "shortwave_radiation":        (  0.0, 1400.0),
    "direct_radiation":           (  0.0, 1400.0),
    "diffuse_radiation":          (  0.0, 1000.0),
    "precipitation":              (  0.0, 500.0),
    "snowfall":                   (  0.0, 200.0),
    "cloud_cover":                (  0.0, 100.0),
    "cloud_cover_low":            (  0.0, 100.0),
    "cloud_cover_mid":            (  0.0, 100.0),
    "cloud_cover_high":           (  0.0, 100.0),
    "surface_pressure":           (850.0, 1084.0),
    "pressure_msl":               (850.0, 1084.0),
    "vapour_pressure_deficit":    (  0.0,  10.0),
    "snow_depth":                 (  0.0,  20.0),
    "soil_temperature_0cm":       (-60.0,  70.0),
    "visibility":                 (  0.0, 100000.0),
    "thunder_probability":        (  0.0, 100.0),
}


def empty_canonical_dataframe() -> pd.DataFrame:
    """Return an empty DataFrame with the full canonical schema applied."""
    df = pd.DataFrame(columns=COLUMN_NAMES)
    for col, dtype in COLUMN_DTYPES.items():
        if dtype == "object":
            df[col] = df[col].astype("object")
        elif dtype == "int8":
            df[col] = pd.array([], dtype="Int8")  # nullable int
        else:
            df[col] = pd.array([], dtype="float64")
    return df


def make_canonical_row(overrides: dict[str, Any]) -> dict[str, Any]:
    """
    Return a dict representing one canonical row.
    All columns present; missing values default to NaN (or schema_version default).
    """
    row: dict[str, Any] = {col: np.nan for col in COLUMN_NAMES}
    row["schema_version"] = SCHEMA_VERSION
    row.update(overrides)
    return row
