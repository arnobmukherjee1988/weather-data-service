"""
src/date_resolver.py
--------------------
Resolves the historical date range from config.

Supports manual mode:
  - Uses start_date / end_date from config directly
  - end_date can be "today" for the current date

Notes (important for correctness):
- All returned datetimes are timezone-aware UTC.
- Returned start/end are normalized to 00:00:00 UTC (date boundaries).
- We validate that start <= end and fail fast if not.
"""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def resolve_historical_range(cfg: dict) -> tuple[datetime, datetime]:
    """
    Return (start, end) datetimes for the historical fetch from config.

    Args:
        cfg: Full parsed config dict with historical.start_date and historical.end_date.

    Returns:
        Tuple of (start_datetime_utc, end_datetime_utc).

    Raises:
        ValueError: If required fields are missing or date range is invalid.
    """
    hist = cfg.get("historical", {}) or {}
    start, end = _resolve_manual(hist)

    if start > end:
        raise ValueError(
            f"Invalid historical range: start ({start.isoformat()}) is after "
            f"end ({end.isoformat()}). Check your config."
        )

    return start, end


# ---------------------------------------------------------------------------
# Mode: manual
# ---------------------------------------------------------------------------

def _resolve_manual(hist: dict) -> tuple[datetime, datetime]:
    if "start_date" not in hist or "end_date" not in hist:
        raise ValueError("historical.start_date and historical.end_date must be set in manual mode.")

    start = _parse_date(hist["start_date"])
    end = _parse_date(hist["end_date"])

    logger.info("Date range (manual, UTC midnights): %s → %s", start.date(), end.date())
    return start, end


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _at_utc_midnight(dt: datetime) -> datetime:
    """Return dt converted to UTC and snapped to 00:00:00."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _parse_date(date_str: str) -> datetime:
    """
    Parse config date strings.

    Supported:
    - "YYYY-MM-DD"
    - "today" (UTC)
    """
    s = str(date_str).strip().lower()
    if s == "today":
        return _at_utc_midnight(datetime.now(timezone.utc))

    # Treat manual dates as UTC dates at midnight
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return _at_utc_midnight(dt)
