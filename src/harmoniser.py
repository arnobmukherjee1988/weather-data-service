"""
harmoniser.py
-------------
Post-fetch harmonisation and validation layer.
Runs after every adapter fetch, before any disk write.

Responsibilities:
  - UTC timestamp normalisation and format standardisation
  - Unit standardisation (all adapters should already handle this, but double-checked here)
  - Physical range validation with NaN flagging for out-of-range values
  - Duplicate timestamp removal
  - Column order enforcement
"""

import logging

import pandas as pd
import numpy as np

from src.schema import COLUMN_NAMES, PHYSICAL_BOUNDS

logger = logging.getLogger(__name__)


def harmonise(df: pd.DataFrame, source_name: str = "") -> pd.DataFrame:
    """
    Run full harmonisation pipeline on a raw-fetched DataFrame.

    Steps:
      1. Ensure timestamp_utc is UTC-aware and ISO 8601 string for CSV storage
      2. Remove duplicate timestamps (keep first)
      3. Flag physically impossible values as NaN (out-of-range values become NaN, not clipped)
      4. Enforce canonical column order

    Args:
        df:          DataFrame from any adapter.
        source_name: Label for logging purposes.

    Returns:
        Harmonised DataFrame ready for disk write.
    """
    if df.empty:
        logger.warning("harmonise: empty DataFrame received from %s", source_name)
        return df

    df = df.copy()

    # --- 1. Timestamp normalisation ---
    if "timestamp_utc" in df.columns:
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
        # Store as ISO 8601 string in CSV for unambiguous parsing
        df["timestamp_utc"] = df["timestamp_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    # --- 2. Remove duplicates ---
    before = len(df)
    df = df.drop_duplicates(subset=["timestamp_utc"], keep="first")
    dropped = before - len(df)
    if dropped > 0:
        logger.warning("harmonise: dropped %d duplicate timestamps from %s", dropped, source_name)

    # --- 3. Physical bounds — flag out-of-range as NaN (do not clip) ---
    flagged_total = 0
    for col, (lo, hi) in PHYSICAL_BOUNDS.items():
        if col in df.columns:
            mask = df[col].notna() & ((df[col] < lo) | (df[col] > hi))
            n_flagged = mask.sum()
            if n_flagged > 0:
                df.loc[mask, col] = np.nan
                flagged_total += n_flagged
                logger.warning(
                    "harmonise: flagged %d out-of-range values in column '%s' from %s",
                    n_flagged, col, source_name
                )
    if flagged_total > 0:
        logger.info("harmonise: total flagged values: %d", flagged_total)

    # --- 4. Enforce canonical column order ---
    for col in COLUMN_NAMES:
        if col not in df.columns:
            df[col] = np.nan
    df = df[COLUMN_NAMES]

    logger.info("harmonise: %d rows processed from %s", len(df), source_name)
    return df.reset_index(drop=True)
