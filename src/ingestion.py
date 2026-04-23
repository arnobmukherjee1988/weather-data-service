"""
ingestion.py
------------
Production-safe ingestion orchestrator (hybrid of Doc 1 + Doc 2).

What this file guarantees:
- Single entry point: run_ingestion(cfg)
- Per-site exception isolation (one site failing won't stop others)
- Historical gap detection: fetch ONLY missing parts (not the full range every run)
- Forecast staleness check: skip fetching if forecast file is fresh enough
- MESAN supplement isolation: if MESAN fails, Open-Meteo data still gets saved
- Robust merge: supplement overrides primary only where supplement has non-null values
- Canonical schema enforced at ingestion boundary

Assumptions about other modules (based on your project):
- src/date_resolver.py: resolve_historical_range(cfg) -> (start_dt_utc, end_dt_utc)
- src/router.py: resolve_sources(lat, lon, config_sources) -> SourcePlan
- src/file_io.py: historical_path, forecast_path, read_csv, file_age_hours, append_to_csv, overwrite_csv
- src/schema.py: COLUMN_NAMES
- adapters:
    - adapters/open_meteo.py: fetch(lat, lon, start, end, site_id) -> DataFrame
    - adapters/met_norway.py: fetch(lat, lon, site_id) -> DataFrame
    - adapters/mesan.py: fetch_latest(lat, lon, site_id) -> DataFrame
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from src.schema import COLUMN_NAMES
from src.date_resolver import resolve_historical_range
from src.router import resolve_sources, SourcePlan
from src.file_io import (
    historical_path,
    forecast_path,
    read_csv,
    file_age_hours,
    append_to_csv,
    overwrite_csv,
)

from src.adapters.open_meteo import fetch as fetch_open_meteo
from src.adapters.met_norway import fetch as fetch_met_norway
from src.adapters.mesan import fetch_latest as fetch_mesan_latest

logger = logging.getLogger(__name__)


# -----------------------------------------------------------------------------
# Time helpers
# -----------------------------------------------------------------------------

def _utc_midnight(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _utc_end_of_day(dt: datetime) -> datetime:
    """
    Return 23:59:59 UTC for the date of dt (inclusive end-of-day).
    This is safer than adding 23 hours (which would end at 23:00).
    """
    dt0 = _utc_midnight(dt)
    return dt0 + timedelta(days=1) - timedelta(seconds=1)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_utc_series_to_dt(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce", utc=True)


# -----------------------------------------------------------------------------
# Canonical enforcement
# -----------------------------------------------------------------------------

def _ensure_canonical(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure df has all canonical columns and returns in canonical order."""
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUMN_NAMES)

    for c in COLUMN_NAMES:
        if c not in df.columns:
            df[c] = float("nan")

    return df[COLUMN_NAMES].reset_index(drop=True)


def _filter_range(df: pd.DataFrame, start: datetime, end: datetime) -> pd.DataFrame:
    """Filter df rows to [start, end] inclusive using timestamp_utc."""
    df = _ensure_canonical(df)
    if df.empty:
        return df

    ts = _iso_utc_series_to_dt(df["timestamp_utc"])
    mask = (ts >= start) & (ts <= end)
    return df.loc[mask].reset_index(drop=True)


# -----------------------------------------------------------------------------
# Merge: prefer supplement where it has non-null values
# -----------------------------------------------------------------------------

def _merge_prefer_supplement(
    primary: pd.DataFrame,
    supplement: pd.DataFrame,
    key_cols: List[str] = ["site_id", "timestamp_utc"],
) -> pd.DataFrame:
    """
    Robust merge:
    - If supplement has non-null values for a key, overwrite primary.
    - If supplement has extra timestamps, include them.
    """
    primary = _ensure_canonical(primary)
    supplement = _ensure_canonical(supplement)

    if primary.empty:
        return supplement
    if supplement.empty:
        return primary

    p = primary.set_index(key_cols)
    s = supplement.set_index(key_cols)

    # Overwrite where supplement is non-null
    p.update(s)

    out = p.reset_index()

    # Add keys present only in supplement
    missing_idx = s.index.difference(p.index)
    if len(missing_idx) > 0:
        extra = s.loc[missing_idx].reset_index()
        out = pd.concat([out, extra], ignore_index=True)

    out = out.drop_duplicates(subset=key_cols).sort_values(key_cols).reset_index(drop=True)
    return _ensure_canonical(out)


# -----------------------------------------------------------------------------
# Gap detection
# -----------------------------------------------------------------------------

def _compute_gaps_from_disk(
    existing_df: Optional[pd.DataFrame],
    desired_start: datetime,
    desired_end: datetime,
) -> List[Tuple[datetime, datetime]]:
    """
    Compute missing gaps in [desired_start, desired_end] based on what's already on disk.

    This is a pragmatic, production-safe "range gap" detector:
    - If file is empty/missing -> one big gap (desired_start, desired_end)
    - Otherwise uses min/max timestamp coverage and requests missing head/tail.

    It does NOT scan for missing hours inside the covered range (that would be more expensive).
    For most pipelines, min/max gap detection is the big win.
    """
    desired_start = _to_utc(desired_start)
    desired_end = _to_utc(desired_end)

    if existing_df is None or existing_df.empty:
        return [(desired_start, desired_end)]

    existing_df = _ensure_canonical(existing_df)
    ts = _iso_utc_series_to_dt(existing_df["timestamp_utc"]).dropna()
    if ts.empty:
        return [(desired_start, desired_end)]

    covered_start = ts.min().to_pydatetime()
    covered_end = ts.max().to_pydatetime()

    gaps: List[Tuple[datetime, datetime]] = []

    # Head gap
    if desired_start < covered_start:
        gaps.append((desired_start, min(desired_end, covered_start - timedelta(hours=1))))

    # Tail gap
    if desired_end > covered_end:
        gaps.append((max(desired_start, covered_end + timedelta(hours=1)), desired_end))

    # Filter out invalid gaps
    gaps = [(a, b) for a, b in gaps if a <= b]
    return gaps


# -----------------------------------------------------------------------------
# Fetchers
# -----------------------------------------------------------------------------

def _fetch_open_meteo_range(lat: float, lon: float, site_id: str, start: datetime, end: datetime) -> pd.DataFrame:
    df = fetch_open_meteo(lat=lat, lon=lon, start=start, end=end, site_id=site_id)
    return _ensure_canonical(df)


def _fetch_mesan_supplement_isolated(lat: float, lon: float, site_id: str) -> pd.DataFrame:
    """
    MESAN is isolated: failures never block saving Open-Meteo.
    Returns empty canonical df on failure.
    """
    try:
        df = fetch_mesan_latest(lat=lat, lon=lon, site_id=site_id)
        return _ensure_canonical(df)
    except Exception as exc:
        logger.warning("MESAN supplement failed for %s (ignored): %s", site_id, exc)
        return pd.DataFrame(columns=COLUMN_NAMES)


def _fetch_forecast_by_source(
    source: str,
    lat: float,
    lon: float,
    site_id: str,
    fc_start: datetime,
    fc_end: datetime,
) -> pd.DataFrame:
    if source == "met_norway":
        df = fetch_met_norway(lat=lat, lon=lon, site_id=site_id)
        df = _ensure_canonical(df)
        return _filter_range(df, fc_start, fc_end)

    if source == "open_meteo":
        df = fetch_open_meteo(lat=lat, lon=lon, start=fc_start, end=fc_end, site_id=site_id)
        df = _ensure_canonical(df)
        return _filter_range(df, fc_start, fc_end)

    raise ValueError(f"Unknown forecast source '{source}'")


# -----------------------------------------------------------------------------
# Orchestration
# -----------------------------------------------------------------------------

def run_ingestion(cfg: Dict[str, Any]) -> None:
    """
    Entry point.

    Minimal expected config keys:
      cfg["output"]["dir"] -> output directory
      cfg["sources"] -> {"open_meteo": bool, "met_norway": bool, "mesan": bool}
      cfg["sites"] -> list of {"id": "...", "lat": float, "lon": float}

    Optional:
      cfg["forecast"]["horizon_days"] -> int (default 7)
      cfg["forecast"]["staleness_threshold_hours"] -> int (default 6)
    """
    output_dir = cfg.get("output", {}).get("dir", "data")
    config_sources = cfg.get("sources", {}) or {}
    sites = cfg.get("sites", []) or []

    if not sites:
        raise ValueError("No sites configured (cfg['sites'] is empty).")

    # Historical range from date_resolver (UTC midnights, inclusive by date)
    hist_start_raw, hist_end_raw = resolve_historical_range(cfg)
    hist_start = _utc_midnight(hist_start_raw)
    hist_end = _utc_end_of_day(hist_end_raw)  # inclusive end-of-day: 23:59:59

    # Forecast range
    horizon_days = int(cfg.get("forecast", {}).get("horizon_days", 7))
    refresh_hours = float(cfg.get("forecast", {}).get("staleness_threshold_hours", 6))

    today = _utc_midnight(datetime.now(timezone.utc))
    fc_start = today
    fc_end = _utc_end_of_day(today + timedelta(days=horizon_days))  # inclusive end-of-day

    logger.info("Historical desired (UTC): %s → %s", hist_start.isoformat(), hist_end.isoformat())
    logger.info("Forecast desired (UTC):   %s → %s", fc_start.isoformat(), fc_end.isoformat())
    logger.info("Forecast staleness_threshold_hours: %s", refresh_hours)
    logger.info("Output dir:               %s", output_dir)

    for site in sites:
        site_id = site.get("id") or site.get("site_id")
        lat = float(site["lat"])
        lon = float(site["lon"])

        if not site_id:
            logger.error("Site missing 'id': %s", site)
            continue

        # Per-site isolation wrapper
        try:
            plan = resolve_sources(lat=lat, lon=lon, config_sources=config_sources)
            logger.info("Routing for %s: %s", site_id, asdict(plan))
        except Exception as exc:
            logger.exception("Routing failed for %s: %s", site_id, exc)
            continue

        # -------------------------
        # Historical with gap detection
        # -------------------------
        try:
            # Filenames should reflect dates, not "23:59:59"
            hist_file_start = _utc_midnight(hist_start_raw)
            hist_file_end = _utc_midnight(hist_end_raw)

            hist_file = historical_path(
                output_dir=output_dir,
                site_id=site_id,
                start=hist_file_start,
                end=hist_file_end,
            )

            existing = read_csv(hist_file)
            gaps = _compute_gaps_from_disk(existing, hist_start, hist_end)

            if not gaps:
                logger.info("Historical up-to-date for %s (no gaps) -> %s", site_id, hist_file)
            else:
                logger.info("Historical gaps for %s: %s", site_id, [(a.isoformat(), b.isoformat()) for a, b in gaps])

            for gap_start, gap_end in gaps:
                # Primary: Open-Meteo for the missing range
                primary = _fetch_open_meteo_range(lat, lon, site_id, gap_start, gap_end)
                primary = _filter_range(primary, gap_start, gap_end)

                # Optional supplement: MESAN (isolated), only if router says so
                if plan.historical_supplement == "mesan":
                    supp = _fetch_mesan_supplement_isolated(lat, lon, site_id)
                    # Merge (MESAN may or may not fall into this gap)
                    merged = _merge_prefer_supplement(primary, supp)
                else:
                    merged = primary

                merged = _filter_range(merged, gap_start, gap_end)
                merged = _ensure_canonical(merged)

                if merged.empty:
                    logger.info("Historical gap fetched empty for %s: %s → %s", site_id, gap_start, gap_end)
                    continue

                append_to_csv(merged, hist_file)
                logger.info(
                    "Historical appended for %s: %s (rows=%d) gap=%s→%s",
                    site_id, hist_file, len(merged), gap_start.isoformat(), gap_end.isoformat()
                )

        except Exception as exc:
            logger.exception("Historical ingestion failed for %s: %s", site_id, exc)

        # -------------------------
        # Forecast with staleness check
        # -------------------------
        try:
            fc_file = forecast_path(output_dir=output_dir, site_id=site_id)
            age = file_age_hours(fc_file)

            if age is not None and age <= refresh_hours:
                logger.info(
                    "Forecast is fresh for %s (age=%.2fh <= %.2fh). Skipping fetch: %s",
                    site_id, age, refresh_hours, fc_file
                )
                continue

            # Fetch primary
            fc = _fetch_forecast_by_source(plan.forecast_primary, lat, lon, site_id, fc_start, fc_end)

            # Fallback if primary empty
            if fc.empty and plan.forecast_fallback:
                logger.info("Forecast primary empty for %s; trying fallback=%s", site_id, plan.forecast_fallback)
                fc = _fetch_forecast_by_source(plan.forecast_fallback, lat, lon, site_id, fc_start, fc_end)

            fc = _ensure_canonical(fc)

            if fc.empty or not fc.notna().any().any():
                logger.warning(
                    "Forecast fetch returned empty/all-NaN data for %s; keeping existing file.",
                    site_id
                )
            else:
                overwrite_csv(fc, fc_file)
                logger.info(
                    "Forecast overwritten for %s: %s (rows=%d, age_before=%s)",
                    site_id, fc_file, len(fc), f"{age:.2f}h" if age is not None else "N/A"
                )

        except Exception as exc:
            logger.exception("Forecast ingestion failed for %s: %s", site_id, exc)