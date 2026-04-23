"""
live_dashboard.py
-----------------
Weather Intelligence Dashboard — Plotly Dash live app.

Features:
  - Live Sweden temperature heatmap (SMHI ~500 stations + RBF interpolation)
  - KPI strip for each configured site (live Open-Meteo current conditions)
  - 7-day temperature + wind forecast
  - Historical data from your fetched CSVs (auto-detected from config)
  - Multi-site temperature comparison
  - Auto-refreshes every 5 minutes

Usage:
    pip install dash scipy
    python live_dashboard.py
    Open http://127.0.0.1:8050 in your browser
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import yaml
from dash import Dash, Input, Output, dcc, html
from plotly.subplots import make_subplots
from scipy.interpolate import RBFInterpolator

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Load config — sites + data dir
# ---------------------------------------------------------------------------

def _load_config(path: str = "config/config.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)

CFG      = _load_config()
SITES    = CFG.get("sites", [])
DATA_DIR = Path(CFG.get("output", {}).get("directory", "./data"))

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------

BG     = "#f0f4f8"
PANEL  = "#ffffff"
BORDER = "#d1dce8"
TEXT   = "#1a2535"
MUTED  = "#6b7f99"
BLUE   = "#0284c7"
GREEN  = "#059669"
ORANGE = "#ea580c"
PURPLE = "#7c3aed"
YELLOW = "#d97706"
RED    = "#dc2626"

PLOTLY_LAYOUT = dict(
    paper_bgcolor=PANEL,
    plot_bgcolor=PANEL,
    font=dict(color=TEXT, family="monospace"),
    margin=dict(l=40, r=20, t=40, b=40),
    xaxis=dict(gridcolor=BORDER, showgrid=True),
    yaxis=dict(gridcolor=BORDER, showgrid=True),
)

# ---------------------------------------------------------------------------
# Data loaders
# ---------------------------------------------------------------------------

def load_historical(site_id: str) -> pd.DataFrame | None:
    """Load the historical CSV for a given site_id."""
    path = DATA_DIR / f"{site_id}_historical.csv"
    if not path.exists():
        logger.warning("Historical file not found: %s", path)
        return None
    df = pd.read_csv(path)
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
    return df.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Live API fetchers
# ---------------------------------------------------------------------------

def fetch_current_all_sites() -> list[dict]:
    """Fetch current conditions for every configured site via Open-Meteo."""
    results = []
    for site in SITES:
        try:
            url = (
                "https://api.open-meteo.com/v1/forecast"
                f"?latitude={site['lat']}&longitude={site['lon']}"
                "&current=temperature_2m,apparent_temperature,wind_speed_10m,"
                "wind_direction_10m,wind_gusts_10m,relative_humidity_2m,"
                "shortwave_radiation,precipitation,cloud_cover"
                "&timezone=UTC"
            )
            d = requests.get(url, timeout=10).json()["current"]
            results.append({**site, **d})
        except Exception as exc:
            logger.warning("Current fetch failed for %s: %s", site["id"], exc)
    return results


def fetch_forecast(lat: float, lon: float) -> dict | None:
    """Fetch 7-day hourly forecast from Open-Meteo."""
    try:
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            "&hourly=temperature_2m,apparent_temperature,wind_speed_10m,"
            "relative_humidity_2m,precipitation,shortwave_radiation"
            "&timezone=UTC&forecast_days=7"
        )
        return requests.get(url, timeout=15).json()
    except Exception as exc:
        logger.warning("Forecast fetch failed: %s", exc)
        return None


def fetch_smhi_temperature() -> pd.DataFrame | None:
    """
    Fetch live temperature observations from all SMHI stations (~500 stations).
    Single API call, no token required.
    """
    url = (
        "https://opendata-download-metobs.smhi.se/api/version/latest"
        "/parameter/1/station-set/all/period/latest-hour/data.json"
    )
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        rows = []
        for s in r.json().get("station", []):
            vals = s.get("value", [])
            if not vals or vals[0]["value"] is None:
                continue
            try:
                temp = float(vals[0]["value"])
            except (TypeError, ValueError):
                continue
            rows.append({
                "name": s.get("name", ""),
                "lat":  float(s["latitude"]),
                "lon":  float(s["longitude"]),
                "temperature_2m": temp,
            })
        df = pd.DataFrame(rows)
        logger.info("SMHI: %d stations loaded", len(df))
        return df if len(df) > 20 else None
    except Exception as exc:
        logger.warning("SMHI fetch failed: %s — falling back to Open-Meteo", exc)
        return None


# ---------------------------------------------------------------------------
# Figure builders
# ---------------------------------------------------------------------------

def make_sweden_map(site_data: list[dict]) -> go.Figure:
    """
    Live temperature heatmap over Sweden.
    Uses SMHI station observations (~500 pts) with RBF interpolation.
    Falls back to Open-Meteo city readings if SMHI is unavailable.
    """
    df_smhi = fetch_smhi_temperature()
    if df_smhi is not None:
        df = df_smhi
        source_label = f"SMHI live observations ({len(df)} stations)"
    else:
        df = pd.DataFrame(site_data)[["name", "lat", "lon", "temperature_2m"]].dropna()
        source_label = "Open-Meteo city readings (SMHI unavailable)"

    lats  = df["lat"].values
    lons  = df["lon"].values
    temps = df["temperature_2m"].values

    LAT_MIN, LAT_MAX = 55.0, 69.5
    LON_MIN, LON_MAX = 10.5, 24.5

    grid_lon = np.linspace(LON_MIN, LON_MAX, 100)
    grid_lat = np.linspace(LAT_MIN, LAT_MAX, 160)
    glon, glat = np.meshgrid(grid_lon, grid_lat)

    rbf   = RBFInterpolator(
        np.column_stack([lons, lats]), temps,
        kernel="thin_plate_spline", smoothing=1.0,
    )
    zgrid = rbf(np.column_stack([glon.ravel(), glat.ravel()])).reshape(glon.shape)

    tmin = float(np.percentile(temps, 2))
    tmax = float(np.percentile(temps, 98))

    fig = go.Figure()

    # Temperature contour surface
    fig.add_trace(go.Contour(
        z=zgrid, x=grid_lon, y=grid_lat,
        colorscale=[
            [0.00, "#1d4ed8"],
            [0.25, "#38bdf8"],
            [0.50, "#34d399"],
            [0.70, "#fbbf24"],
            [0.85, "#f97316"],
            [1.00, "#dc2626"],
        ],
        zmin=tmin, zmax=tmax,
        ncontours=25,
        contours=dict(coloring="fill", showlines=False),
        opacity=0.72,
        colorbar=dict(
            title=dict(text="°C", font=dict(color=TEXT, size=12)),
            tickfont=dict(color=TEXT, size=10),
            thickness=14, len=0.80, x=1.01,
        ),
        hovertemplate="Lat: %{y:.2f}°N  Lon: %{x:.2f}°E  Temp: %{z:.1f}°C<extra></extra>",
    ))

    # Station dots (SMHI only — too dense otherwise)
    if df_smhi is not None:
        fig.add_trace(go.Scatter(
            x=df["lon"], y=df["lat"],
            mode="markers",
            marker=dict(size=3, color="white", opacity=0.4,
                        line=dict(color="#333", width=0.3)),
            hovertext=df.apply(
                lambda r: f"<b>{r['name']}</b><br>{r['temperature_2m']:.1f}°C", axis=1),
            hoverinfo="text",
            showlegend=False,
        ))

    # Sweden border
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search"
            "?country=sweden&polygon_geojson=1&format=json",
            headers={"User-Agent": "weather-data-service/1.0"},
            timeout=10,
        ).json()
        geom   = resp[0]["geojson"]
        coords = (
            max(geom["coordinates"], key=lambda p: len(p[0]))[0]
            if geom["type"] == "MultiPolygon"
            else geom["coordinates"][0]
        )
        coords = coords[::5]  # subsample for performance
        fig.add_trace(go.Scatter(
            x=[c[0] for c in coords],
            y=[c[1] for c in coords],
            mode="lines",
            line=dict(color="black", width=1.8),
            hoverinfo="skip", showlegend=False,
        ))
    except Exception as exc:
        logger.warning("Sweden border fetch failed: %s", exc)

    fig.update_layout(
        paper_bgcolor=PANEL,
        plot_bgcolor="#cfe2f3",
        margin=dict(l=10, r=60, t=30, b=30),
        height=540,
        title=dict(
            text=f"🌡 Live Temperature — {source_label}",
            font=dict(color=TEXT, size=11), x=0.01,
        ),
        xaxis=dict(range=[LON_MIN, LON_MAX],
                   showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(range=[LAT_MIN, LAT_MAX],
                   showgrid=False, zeroline=False, showticklabels=False,
                   scaleanchor="x", scaleratio=1.8),
    )
    return fig


def make_forecast_chart(fcst: dict, site_name: str = "Site") -> go.Figure:
    """7-day temperature + feels-like forecast."""
    times    = [datetime.fromisoformat(t) for t in fcst["hourly"]["time"]]
    temps    = fcst["hourly"]["temperature_2m"]
    apparent = fcst["hourly"].get("apparent_temperature", [])

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=temps, name="Temperature",
        line=dict(color=BLUE, width=1.5),
        fill="tozeroy", fillcolor="rgba(56,189,248,0.07)",
    ))
    if apparent:
        fig.add_trace(go.Scatter(
            x=times, y=apparent, name="Feels like",
            line=dict(color=PURPLE, width=1, dash="dot"),
        ))
    fig.add_hline(y=0, line=dict(color=MUTED, width=0.8, dash="dash"))
    fig.update_layout(
        **PLOTLY_LAYOUT,
        title=dict(text=f"7-Day Temperature Forecast — {site_name.title()}", font=dict(size=13)),
        yaxis_title="°C",
        legend=dict(bgcolor=PANEL, bordercolor=BORDER, font=dict(color=TEXT, size=10)),
        height=300,
    )
    return fig


def make_wind_chart(fcst: dict, site_name: str = "Site") -> go.Figure:
    """7-day wind speed forecast."""
    times = [datetime.fromisoformat(t) for t in fcst["hourly"]["time"]]
    wind  = fcst["hourly"].get("wind_speed_10m", [])

    fig = go.Figure(go.Scatter(
        x=times, y=wind, name="Wind speed",
        line=dict(color=GREEN, width=1.2),
        fill="tozeroy", fillcolor="rgba(52,211,153,0.07)",
    ))
    fig.update_layout(
        **PLOTLY_LAYOUT,
        title=dict(text=f"7-Day Wind Speed Forecast — {site_name.title()}", font=dict(size=13)),
        yaxis_title="m/s",
        height=300,
    )
    return fig


def make_multi_site_comparison(site_dfs: dict[str, pd.DataFrame]) -> go.Figure:
    """Overlay daily mean temperatures for all configured sites."""
    colours = [BLUE, ORANGE, GREEN, PURPLE, RED, YELLOW]
    fig = go.Figure()
    for i, (site_id, df) in enumerate(site_dfs.items()):
        if df is None:
            continue
        daily = (
            df.set_index("timestamp_utc")["temperature_2m"]
            .resample("D").mean()
            .reset_index()
        )
        fig.add_trace(go.Scattergl(
            x=daily["timestamp_utc"],
            y=daily["temperature_2m"],
            name=site_id.title(),
            line=dict(color=colours[i % len(colours)], width=1.2),
        ))
    fig.update_layout(
        **PLOTLY_LAYOUT,
        title=dict(text="Historical Temperature Comparison — All Sites", font=dict(size=13)),
        yaxis_title="°C",
        legend=dict(bgcolor=PANEL, bordercolor=BORDER, font=dict(color=TEXT, size=10)),
        height=300,
    )
    return fig


def make_kpi_card(label: str, value: str, unit: str, color: str = BLUE) -> html.Div:
    return html.Div([
        html.Div(label, style={
            "fontSize": "0.68rem", "color": MUTED,
            "textTransform": "uppercase", "letterSpacing": "0.08em",
            "fontFamily": "monospace", "marginBottom": "8px",
        }),
        html.Div([
            html.Span(value, style={"fontSize": "1.7rem", "fontWeight": "700", "color": color}),
            html.Span(f" {unit}", style={"fontSize": "0.72rem", "color": MUTED}),
        ]),
    ], style={
        "background": PANEL,
        "border": f"1px solid {BORDER}",
        "borderTop": f"3px solid {color}",
        "borderRadius": "10px",
        "padding": "14px 18px",
        "flex": "1",
        "minWidth": "110px",
    })


# ---------------------------------------------------------------------------
# Load historical data once at startup
# ---------------------------------------------------------------------------

logger.info("Loading historical CSVs...")
SITE_DFS = {s["id"]: load_historical(s["id"]) for s in SITES}
for sid, df in SITE_DFS.items():
    if df is not None:
        logger.info("  %s: %d rows loaded", sid, len(df))
    else:
        logger.warning("  %s: no data", sid)

# Primary site for forecast charts (first configured site)
PRIMARY   = SITES[0] if SITES else {"id": "stockholm", "lat": 59.33, "lon": 18.07}
PRIMARY_ID = PRIMARY["id"]

# ---------------------------------------------------------------------------
# App layout
# ---------------------------------------------------------------------------

app = Dash(__name__, title="Weather Intelligence Dashboard")

def _panel(title: str, *children) -> html.Div:
    return html.Div(
        style={
            "background": PANEL, "border": f"1px solid {BORDER}",
            "borderRadius": "14px", "overflow": "hidden",
        },
        children=[
            html.Div(title, style={
                "padding": "14px 20px", "borderBottom": f"1px solid {BORDER}",
                "fontSize": "0.85rem", "fontWeight": "600",
            }),
            *children,
        ],
    )

app.layout = html.Div(
    style={"background": BG, "minHeight": "100vh",
           "fontFamily": "Sora, system-ui, sans-serif", "color": TEXT},
    children=[

        # Header
        html.Div(style={
            "display": "flex", "alignItems": "center", "justifyContent": "space-between",
            "padding": "16px 32px", "borderBottom": f"1px solid {BORDER}",
            "background": "#e2eaf3", "position": "sticky", "top": 0, "zIndex": 100,
        }, children=[
            html.Div(style={"display": "flex", "alignItems": "center", "gap": "12px"}, children=[
                html.Div("⚡", style={
                    "width": "36px", "height": "36px", "borderRadius": "8px",
                    "background": f"linear-gradient(135deg, {BLUE}, {PURPLE})",
                    "display": "flex", "alignItems": "center",
                    "justifyContent": "center", "fontSize": "18px",
                }),
                html.Div([
                    html.Div("Weather Data Service", style={"fontWeight": "600", "fontSize": "0.95rem"}),
                    html.Div("Live Intelligence Dashboard",
                             style={"fontSize": "0.72rem", "color": MUTED, "fontFamily": "monospace"}),
                ]),
            ]),
            html.Div(style={"display": "flex", "alignItems": "center", "gap": "20px"}, children=[
                html.Div(style={"display": "flex", "alignItems": "center", "gap": "6px"}, children=[
                    html.Div(style={
                        "width": "7px", "height": "7px", "borderRadius": "50%",
                        "background": GREEN,
                    }),
                    html.Span("LIVE", style={"fontSize": "0.75rem", "color": GREEN, "fontFamily": "monospace"}),
                ]),
                html.Div(id="last-updated",
                         style={"fontSize": "0.72rem", "color": MUTED, "fontFamily": "monospace"}),
            ]),
        ]),

        dcc.Interval(id="interval", interval=300_000, n_intervals=0),

        # KPI strip
        html.Div(id="kpi-strip", style={"display": "flex", "gap": "16px", "padding": "24px 32px 0"}),

        # Sweden map + wind chart
        html.Div(style={
            "display": "grid", "gridTemplateColumns": "2fr 1fr",
            "gap": "24px", "padding": "24px 32px 0",
        }, children=[
            _panel("🇸🇪 Current Temperature — Sweden (Live SMHI)",
                   dcc.Graph(id="sweden-map", config={"displayModeBar": False})),
            _panel(f"💨 7-Day Wind Forecast — {PRIMARY_ID.title()}",
                   dcc.Graph(id="wind-chart", config={"displayModeBar": False})),
        ]),

        # Forecast (full width)
        html.Div(style={"padding": "24px 32px 0"}, children=[
            _panel(f"📈 7-Day Temperature Forecast — {PRIMARY_ID.title()}",
                   dcc.Graph(id="forecast-chart", config={"displayModeBar": False})),
        ]),

        # Multi-site comparison
        html.Div(style={"padding": "24px 32px 0"}, children=[
            _panel("📊 Historical Temperature Comparison — All Sites",
                   dcc.Graph(
                       id="comparison-chart",
                       config={"displayModeBar": False},
                       figure=make_multi_site_comparison(SITE_DFS),
                   )),
        ]),

        # Footer
        html.Div(style={
            "margin": "24px 32px",
            "background": PANEL, "border": f"1px solid {BORDER}",
            "borderRadius": "10px", "padding": "12px 20px",
            "display": "flex", "justifyContent": "space-between", "alignItems": "center",
            "fontSize": "0.72rem", "fontFamily": "monospace", "color": MUTED,
        }, children=[
            html.Div("Data: Open-Meteo (live) · SMHI (live map) · Your fetched CSVs (historical)"),
            html.Div("Auto-refreshes every 5 minutes"),
        ]),
    ],
)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

@app.callback(
    Output("sweden-map",    "figure"),
    Output("forecast-chart","figure"),
    Output("wind-chart",    "figure"),
    Output("kpi-strip",     "children"),
    Output("last-updated",  "children"),
    Input("interval", "n_intervals"),
)
def refresh(_):
    now       = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    site_data = fetch_current_all_sites()
    fcst      = fetch_forecast(PRIMARY["lat"], PRIMARY["lon"])

    # KPI cards — one card per configured site
    kpi_cards = []
    for s in site_data:
        name = s.get("name") or s.get("id", "?")
        kpi_cards.append(make_kpi_card(
            f"{name} · temp", f"{s.get('temperature_2m', 0):.1f}", "°C", BLUE))
        kpi_cards.append(make_kpi_card(
            f"{name} · wind", f"{s.get('wind_speed_10m', 0):.1f}", "m/s", GREEN))
    kpi_strip = html.Div(kpi_cards, style={"display": "flex", "gap": "12px", "flexWrap": "wrap", "width": "100%"})

    forecast_fig = make_forecast_chart(fcst, PRIMARY_ID) if fcst else go.Figure()
    wind_fig     = make_wind_chart(fcst, PRIMARY_ID)     if fcst else go.Figure()

    return (
        make_sweden_map(site_data),
        forecast_fig,
        wind_fig,
        kpi_strip,
        f"Updated {now}",
    )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import socket
    import threading
    import webbrowser

    def _free_port(preferred: int = 8050) -> int:
        """Return preferred port if free, otherwise let the OS pick one."""
        for port in range(preferred, preferred + 20):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", port)) != 0:
                    return port
        # Fallback: ask the OS for any free port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("", 0))
            return s.getsockname()[1]

    port = _free_port(8050)
    url  = f"http://127.0.0.1:{port}"

    # Open browser after a short delay so the server has time to start
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    sites_str = ", ".join(s["id"] for s in SITES)
    print("\n" + "=" * 52)
    print("  Weather Intelligence Dashboard")
    print(f"  Sites: {sites_str}")
    print(f"  Opening {url} ...")
    print("=" * 52 + "\n")
    app.run(debug=False, port=port)
