"""
file_io.py
----------
Isolated file I/O layer for the weather service.
Handles CSV read, append, and overwrite operations.

File naming convention:
  historical : {output_dir}/{site_id}_historical.csv
  forecast   : {output_dir}/{site_id}_forecast.csv

Design rules (important):
- CSV stores ONLY tabular data. Schema metadata (dtype/unit/description) lives in src/schema.py.
- We enforce canonical columns and order on every read/write.
- We treat timestamp_utc as a canonical ISO-8601 UTC string: "YYYY-MM-DDTHH:MM:SSZ".
- Deduplication is done on ["site_id", "timestamp_utc"] (safe even if you later batch multiple sites).
- Writes are atomic (write temp file, then replace).
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pandas.errors import EmptyDataError

from src.schema import COLUMN_NAMES, empty_canonical_dataframe

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# File naming
# ---------------------------------------------------------------------------

def historical_path(
    output_dir: str,
    site_id: str,
    start: datetime = None,
    end: datetime = None,
) -> Path:
    """
    Return path for historical data file.
    Start and end parameters are ignored (kept for backward compatibility).
    Filename format: {site_id}_historical.csv
    """
    fname = f"{site_id}_historical.csv"
    return Path(output_dir) / fname


def forecast_path(output_dir: str, site_id: str) -> Path:
    return Path(output_dir) / f"{site_id}_forecast.csv"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ensure_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _to_iso_utc_string(series: pd.Series) -> pd.Series:
    """
    Convert a column to canonical ISO-8601 UTC strings: YYYY-MM-DDTHH:MM:SSZ.

    Accepts:
      - already-ISO strings
      - naive datetime-like strings
      - pandas Timestamp / datetime

    Invalid values become NaN.
    """
    # If it already looks like strings, pd.to_datetime will still handle it.
    dt = pd.to_datetime(series, errors="coerce", utc=True)
    return dt.dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _enforce_canonical_schema(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ensure df has all canonical columns (adds missing as NaN),
    drops non-canonical columns, and orders columns as COLUMN_NAMES.
    Also normalizes timestamp_utc to canonical ISO string format.
    """
    if df is None or df.empty:
        return empty_canonical_dataframe()

    # Normalize timestamp early if present
    if "timestamp_utc" in df.columns:
        df["timestamp_utc"] = _to_iso_utc_string(df["timestamp_utc"])

    # Add missing canonical columns
    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = float("nan")

    # Drop any extra columns not in canonical schema
    df = df[COLUMN_NAMES]

    return df


def _atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """
    Atomic CSV write: write to temp file, then replace target.
    Prevents file corruption on crashes mid-write.
    """
    _ensure_dir(path)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp_path, index=False)
    tmp_path.replace(path)


def _dedupe_and_sort(df: pd.DataFrame) -> pd.DataFrame:
    """
    Deduplicate on ["site_id", "timestamp_utc"] if possible;
    otherwise fall back to ["timestamp_utc"].

    Always sorts by timestamp_utc (and site_id if present).
    """
    if "site_id" in df.columns:
        df = df.drop_duplicates(subset=["site_id", "timestamp_utc"])
        df = df.sort_values(["site_id", "timestamp_utc"])
    else:
        df = df.drop_duplicates(subset=["timestamp_utc"])
        df = df.sort_values(["timestamp_utc"])
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

def read_csv(path: Path) -> pd.DataFrame | None:
    """
    Read an existing CSV and return a DataFrame in canonical schema.
    Returns None if file does not exist.
    """
    if not path.exists():
        logger.info("No existing file at %s", path)
        return None

    try:
        df = pd.read_csv(path)
    except EmptyDataError:
        logger.warning("Existing file is empty (0 bytes): %s", path)
        return empty_canonical_dataframe()
    except Exception as exc:
        logger.warning("Failed to read %s: %s", path, exc)
        return empty_canonical_dataframe()

    df = _enforce_canonical_schema(df)
    df = _dedupe_and_sort(df)
    logger.info("Read %d rows from %s", len(df), path)
    return df


def get_covered_range(df: pd.DataFrame) -> tuple[datetime, datetime] | None:
    """
    Return (min_ts, max_ts) as UTC-aware datetimes based on timestamp_utc column.
    """
    if df is None or df.empty:
        return None

    if "timestamp_utc" not in df.columns:
        return None

    ts = pd.to_datetime(df["timestamp_utc"], errors="coerce", utc=True).dropna()
    if ts.empty:
        return None

    return ts.min().to_pydatetime(), ts.max().to_pydatetime()


def file_age_hours(path: Path) -> float | None:
    if not path.exists():
        return None
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (datetime.now(tz=timezone.utc) - mtime).total_seconds() / 3600.0


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------

def append_to_csv(new_df: pd.DataFrame, path: Path) -> None:
    """
    Append new rows to an existing CSV, enforcing canonical schema,
    removing duplicates, and writing atomically.
    """
    _ensure_dir(path)

    # Enforce schema + normalize timestamp for incoming data
    new_df = _enforce_canonical_schema(new_df)
    if new_df.empty:
        logger.info("append_to_csv: new_df is empty; nothing to write to %s", path)
        return

    existing = read_csv(path) if path.exists() else None

    if existing is None or existing.empty:
        # Create new file
        out = _dedupe_and_sort(new_df)
        _atomic_write_csv(out, path)
        logger.info("Created new file %s with %d rows", path, len(out))
        return

    # Combine then dedupe
    combined = pd.concat([existing, new_df], ignore_index=True)
    combined = _enforce_canonical_schema(combined)
    combined = _dedupe_and_sort(combined)

    before = len(existing)
    after = len(combined)
    appended = max(0, after - before)

    if appended == 0 and after == before:
        logger.info("No new rows to append — duplicates only for %s", path)
        return

    _atomic_write_csv(combined, path)
    logger.info("Appended %d new rows to %s (total: %d)", appended, path, after)


def overwrite_csv(df: pd.DataFrame, path: Path) -> None:
    """
    Overwrite CSV (used for forecast file).
    Enforces canonical schema, removes duplicates, sorts, and writes atomically.
    """
    _ensure_dir(path)

    df = _enforce_canonical_schema(df)
    df = _dedupe_and_sort(df)

    _atomic_write_csv(df, path)
    logger.info("Overwrote file %s with %d rows", path, len(df))
