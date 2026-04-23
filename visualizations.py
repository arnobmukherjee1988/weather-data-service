"""
visualizations.py
-----------------
Visualization toolkit for weather data.
Generates interactive dashboards and quality reports.

Usage:
    # Full historical view (daily aggregates — fast)
    python visualizations.py data/stockholm_historical.csv

    # Last 30 days at hourly resolution
    python visualizations.py data/stockholm_historical.csv --days 30
"""

import logging
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data loading & downsampling
# ---------------------------------------------------------------------------

def load_data(file_path: str) -> Optional[pd.DataFrame]:
    """Load a weather CSV and parse timestamps."""
    path = Path(file_path)
    if not path.exists():
        logger.warning("File not found: %s", file_path)
        return None

    df = pd.read_csv(path)
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
    df = df.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc").reset_index(drop=True)
    return df


def _downsample(df: pd.DataFrame) -> pd.DataFrame:
    """
    Resample hourly data to daily aggregates for fast rendering.

    Aggregation rules per variable type:
      - precipitation / snowfall → daily sum
      - everything else          → daily mean
    """
    df = df.set_index("timestamp_utc")

    sum_cols = [c for c in ["precipitation", "snowfall"] if c in df.columns]
    mean_cols = [c for c in df.select_dtypes("number").columns if c not in sum_cols]

    parts = []
    if mean_cols:
        parts.append(df[mean_cols].resample("D").mean())
    if sum_cols:
        parts.append(df[sum_cols].resample("D").sum())

    # Preserve the source column (mode per day) if present
    if "source" in df.columns:
        src = df[["source"]].resample("D").agg(lambda x: x.mode().iloc[0] if len(x) else None)
        parts.append(src)

    daily = pd.concat(parts, axis=1).reset_index()
    return daily


def _prepare(df: pd.DataFrame, days: Optional[int] = None) -> pd.DataFrame:
    """
    Return the right resolution for plotting:
    - If days is set → last N days at original hourly resolution
    - Otherwise      → full history downsampled to daily
    """
    if days is not None:
        cutoff = df["timestamp_utc"].max() - pd.Timedelta(days=days)
        return df[df["timestamp_utc"] >= cutoff].copy()
    return _downsample(df)


# ---------------------------------------------------------------------------
# Main dashboard
# ---------------------------------------------------------------------------

def create_dashboard(data: pd.DataFrame, days: Optional[int] = None) -> go.Figure:
    """
    6-panel interactive dashboard.

    Args:
        data: Full hourly DataFrame from load_data().
        days: If set, show last N days at hourly resolution instead of
              full history at daily resolution.
    """
    plot_df = _prepare(data, days)
    resolution = f"last {days} days (hourly)" if days else "daily aggregates"

    fig = make_subplots(
        rows=3, cols=2,
        subplot_titles=(
            "Temperature & Dew Point",
            "Relative Humidity",
            "Wind Speed",
            "Solar Radiation",
            "Precipitation",
            "Data Source Coverage",
        ),
        vertical_spacing=0.12,
        horizontal_spacing=0.10,
    )

    ts = plot_df["timestamp_utc"]

    # 1. Temperature & Dew Point
    if "temperature_2m" in plot_df.columns:
        fig.add_trace(go.Scattergl(
            x=ts, y=plot_df["temperature_2m"],
            name="Temperature", line=dict(color="#FF6B6B", width=1.5),
        ), row=1, col=1)

    if "dew_point_2m" in plot_df.columns:
        fig.add_trace(go.Scattergl(
            x=ts, y=plot_df["dew_point_2m"],
            name="Dew Point", line=dict(color="#4ECDC4", width=1, dash="dash"),
            opacity=0.7,
        ), row=1, col=1)

    # 2. Humidity
    if "relative_humidity_2m" in plot_df.columns:
        fig.add_trace(go.Scattergl(
            x=ts, y=plot_df["relative_humidity_2m"],
            name="Humidity", line=dict(color="#45B7D1", width=1.5),
            fill="tozeroy", fillcolor="rgba(69,183,209,0.1)",
        ), row=1, col=2)

    # 3. Wind Speed
    if "wind_speed_10m" in plot_df.columns:
        fig.add_trace(go.Scattergl(
            x=ts, y=plot_df["wind_speed_10m"],
            name="Wind Speed", line=dict(color="#96CEB4", width=1.5),
        ), row=2, col=1)

    # 4. Solar Radiation
    if "shortwave_radiation" in plot_df.columns:
        fig.add_trace(go.Scattergl(
            x=ts, y=plot_df["shortwave_radiation"],
            name="Solar Radiation", line=dict(color="#F9CA24", width=1.5),
            fill="tozeroy", fillcolor="rgba(249,202,36,0.15)",
        ), row=2, col=2)

    # 5. Precipitation (bar — daily data keeps this manageable)
    if "precipitation" in plot_df.columns:
        fig.add_trace(go.Bar(
            x=ts, y=plot_df["precipitation"],
            name="Precipitation", marker=dict(color="#74B9FF", opacity=0.7),
        ), row=3, col=1)

    # 6. Source coverage (static count from full dataset)
    if "source" in data.columns:
        counts = data["source"].value_counts()
        fig.add_trace(go.Bar(
            x=counts.index, y=counts.values,
            name="Source Records",
            marker=dict(color=["#FF6B6B", "#4ECDC4", "#45B7D1"][:len(counts)]),
            text=counts.values, textposition="auto",
        ), row=3, col=2)

    fig.update_layout(
        title_text=(
            f"<b>Weather Data Dashboard</b>"
            f"<br><sub>{len(data):,} hourly records — displayed as {resolution}</sub>"
        ),
        height=1100,
        hovermode="x unified",
        template="plotly_white",
        font=dict(family="Arial, sans-serif", size=11),
        legend=dict(orientation="h", y=-0.05),
    )

    fig.update_yaxes(title_text="°C",   row=1, col=1)
    fig.update_yaxes(title_text="%",    row=1, col=2)
    fig.update_yaxes(title_text="m/s",  row=2, col=1)
    fig.update_yaxes(title_text="W/m²", row=2, col=2)
    fig.update_yaxes(title_text="mm",   row=3, col=1)
    fig.update_xaxes(title_text="Date", row=3, col=1)

    return fig


# ---------------------------------------------------------------------------
# Data quality report
# ---------------------------------------------------------------------------

def plot_data_quality(data: pd.DataFrame) -> go.Figure:
    """
    Data quality report: coverage, missing values, source distribution.
    """
    fig = make_subplots(
        rows=2, cols=2,
        subplot_titles=(
            "Daily Record Count",
            "Missing Values by Variable",
            "Records Per Month",
            "Records by Source",
        ),
        specs=[
            [{"type": "scatter"}, {"type": "bar"}],
            [{"type": "bar"},     {"type": "pie"}],
        ],
        vertical_spacing=0.18,
        horizontal_spacing=0.12,
    )

    # 1. Daily record count (coverage gaps appear as dips to 0)
    daily_counts = (
        data.set_index("timestamp_utc")
        .resample("D")
        .size()
        .rename("count")
        .reset_index()
    )
    fig.add_trace(go.Scattergl(
        x=daily_counts["timestamp_utc"],
        y=daily_counts["count"],
        name="Records/Day",
        line=dict(color="#3498DB", width=1.5),
        fill="tozeroy",
        fillcolor="rgba(52,152,219,0.15)",
    ), row=1, col=1)

    # 2. Missing values per column (top 15 worst)
    numeric_cols = data.select_dtypes("number").columns.tolist()
    missing = data[numeric_cols].isnull().mean().mul(100).sort_values(ascending=False)
    missing = missing[missing > 0].head(15)
    if len(missing):
        fig.add_trace(go.Bar(
            y=missing.index,
            x=missing.values,
            orientation="h",
            marker=dict(color="#E74C3C"),
            name="% Missing",
            text=[f"{v:.1f}%" for v in missing.values],
            textposition="auto",
        ), row=1, col=2)

    # 3. Monthly record counts
    monthly = (
        data.set_index("timestamp_utc")
        .resample("ME")
        .size()
        .rename("count")
        .reset_index()
    )
    fig.add_trace(go.Bar(
        x=monthly["timestamp_utc"].dt.strftime("%Y-%m"),
        y=monthly["count"],
        name="Records/Month",
        marker=dict(color="#2ECC71", opacity=0.8),
    ), row=2, col=1)

    # 4. Source distribution
    if "source" in data.columns:
        sources = data["source"].value_counts()
        palette = {"open_meteo": "#3498DB", "met_norway": "#2ECC71", "mesan": "#E74C3C"}
        fig.add_trace(go.Pie(
            labels=sources.index,
            values=sources.values,
            marker=dict(colors=[palette.get(s, "#95A5A6") for s in sources.index]),
            name="Source",
        ), row=2, col=2)

    date_range = (
        f"{data['timestamp_utc'].min().date()} → {data['timestamp_utc'].max().date()}"
    )
    fig.update_layout(
        title_text=f"<b>Data Quality Report</b><br><sub>{date_range} · {len(data):,} records</sub>",
        height=850,
        template="plotly_white",
        font=dict(family="Arial, sans-serif", size=11),
        showlegend=False,
    )
    fig.update_xaxes(title_text="Date",         row=1, col=1)
    fig.update_xaxes(title_text="% Missing",    row=1, col=2)
    fig.update_xaxes(title_text="Month",        row=2, col=1)
    fig.update_yaxes(title_text="Records",      row=1, col=1)
    fig.update_xaxes(tickangle=-45,             row=2, col=1)

    return fig


# ---------------------------------------------------------------------------
# Seasonal patterns
# ---------------------------------------------------------------------------

def plot_seasonal_patterns(data: pd.DataFrame) -> go.Figure:
    """
    Monthly and hourly temperature averages (already aggregated — always fast).
    """
    df = data.copy()
    df["month"] = df["timestamp_utc"].dt.month
    df["hour"]  = df["timestamp_utc"].dt.hour

    MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=(
            "Average Temperature by Month",
            "Average Temperature by Hour of Day (UTC)",
        ),
    )

    if "temperature_2m" in df.columns:
        monthly = df.groupby("month")["temperature_2m"].agg(["mean", "std"]).reindex(range(1, 13))
        fig.add_trace(go.Scatter(
            x=MONTH_LABELS,
            y=monthly["mean"].values,
            error_y=dict(type="data", array=monthly["std"].fillna(0).values, visible=True),
            name="Monthly Avg ± std",
            line=dict(color="#E74C3C", width=3),
            mode="lines+markers",
            marker=dict(size=8),
        ), row=1, col=1)

        hourly = df.groupby("hour")["temperature_2m"].agg(["mean", "std"])
        fig.add_trace(go.Scatter(
            x=hourly.index,
            y=hourly["mean"].values,
            error_y=dict(type="data", array=hourly["std"].fillna(0).values, visible=True),
            name="Hourly Avg ± std",
            line=dict(color="#3498DB", width=3),
            mode="lines+markers",
            marker=dict(size=6),
            fill="tozeroy",
            fillcolor="rgba(52,152,219,0.08)",
        ), row=1, col=2)

    fig.update_layout(
        title_text="<b>Seasonal Patterns</b>",
        height=480,
        template="plotly_white",
        hovermode="x",
        font=dict(family="Arial, sans-serif", size=11),
    )
    fig.update_xaxes(title_text="Month",            row=1, col=1)
    fig.update_xaxes(title_text="Hour (UTC)",       row=1, col=2)
    fig.update_yaxes(title_text="Temperature (°C)", row=1, col=1)
    fig.update_yaxes(title_text="Temperature (°C)", row=1, col=2)

    return fig


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    parser = argparse.ArgumentParser(description="Generate weather visualizations")
    parser.add_argument("file", help="Path to historical CSV (e.g. data/stockholm_historical.csv)")
    parser.add_argument(
        "--days", type=int, default=None,
        help="Show last N days at hourly resolution (default: full history at daily aggregates)",
    )
    parser.add_argument(
        "--out", default=".", help="Output directory for HTML files (default: current dir)"
    )
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    data = load_data(args.file)
    if data is None:
        print(f"Error: no data found at {args.file}")
        sys.exit(1)

    print(f"Loaded {len(data):,} records  ({data['timestamp_utc'].min().date()} → {data['timestamp_utc'].max().date()})")

    resolution = f"last {args.days} days (hourly)" if args.days else "daily aggregates (full history)"
    print(f"Rendering as: {resolution}")

    print("Generating dashboard...")
    dashboard = create_dashboard(data, days=args.days)
    dashboard.write_html(out_dir / "dashboard.html")
    print("  ✓  dashboard.html")

    print("Generating quality report...")
    quality = plot_data_quality(data)
    quality.write_html(out_dir / "data_quality_report.html")
    print("  ✓  data_quality_report.html")

    print("Generating seasonal patterns...")
    seasonal = plot_seasonal_patterns(data)
    seasonal.write_html(out_dir / "seasonal_patterns.html")
    print("  ✓  seasonal_patterns.html")

    print(f"\nDone. Open the HTML files in {out_dir.resolve()}")
