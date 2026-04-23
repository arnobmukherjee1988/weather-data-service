"""
router.py
---------
Selects the best data source(s) for a given lat/lon coordinate.

Routing logic:
  Historical : Open-Meteo always
               + MESAN additionally if coordinate is within Sweden
  Forecast   : MET Norway if coordinate is within Nordic bounding box
               Open-Meteo otherwise (or as fallback)
"""

from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Bounding boxes (approximate, sufficient for routing purposes)
# ---------------------------------------------------------------------------

# Sweden — MESAN primary domain
# SWEDEN_BBOX = {
#     "lat_min": 55.0, "lat_max": 69.5,
#     "lon_min": 10.5, "lon_max": 24.5,
# }

SWEDEN_BBOX = {
    "lat_min": 55.0, "lat_max": 69.5,
    "lon_min": 11.1, "lon_max": 24.5,
}

# Nordic region — MET Norway coverage
# Covers Norway, Sweden, Finland, Denmark, and Baltic states
NORDIC_BBOX = {
    "lat_min": 54.0, "lat_max": 72.0,
    "lon_min":  3.0, "lon_max": 32.0,
}


@dataclass
class SourcePlan:
    """Describes which sources to use for a given site."""
    # Historical sources (in priority order)
    historical_primary: str        # Always "open_meteo"
    historical_supplement: str | None  # "mesan" if within Sweden, else None

    # Forecast sources (in priority order)
    forecast_primary: str          # "met_norway" if Nordic, else "open_meteo"
    forecast_fallback: str         # Always "open_meteo"

    in_sweden: bool
    in_nordic: bool


def _in_bbox(lat: float, lon: float, bbox: dict) -> bool:
    return (bbox["lat_min"] <= lat <= bbox["lat_max"] and
            bbox["lon_min"] <= lon <= bbox["lon_max"])


def resolve_sources(
    lat: float,
    lon: float,
    config_sources: dict,
) -> SourcePlan:
    """
    Determine the best source plan for the given coordinates.

    Args:
        lat:            Site latitude.
        lon:            Site longitude.
        config_sources: Dict of source enable flags from config.yaml.

    Returns:
        SourcePlan describing which sources to use.
    """
    in_sweden = _in_bbox(lat, lon, SWEDEN_BBOX)
    in_nordic = _in_bbox(lat, lon, NORDIC_BBOX)

    mesan_enabled     = config_sources.get("mesan",      True)
    met_norway_enabled = config_sources.get("met_norway", True)

    historical_supplement = (
        "mesan" if (in_sweden and mesan_enabled) else None
    )

    forecast_primary = (
        "met_norway" if (in_nordic and met_norway_enabled) else "open_meteo"
    )

    plan = SourcePlan(
        historical_primary="open_meteo",
        historical_supplement=historical_supplement,
        forecast_primary=forecast_primary,
        forecast_fallback="open_meteo",
        in_sweden=in_sweden,
        in_nordic=in_nordic,
    )

    return plan
