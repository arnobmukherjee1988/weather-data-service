# Weather Data Service

**Harmonised weather data pipeline for fetching, merging, and visualising historical and forecast data across Nordic and European locations.**

Fetch hourly historical and forecast weather data from multiple sources, automatically selecting the best data for your location. Data is cached, de-duplicated, and validated against physical bounds. Perfect for energy systems, meteorological research, or any application needing reliable Nordic weather data.

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

---

## Quick Start

### 1️⃣ **Option A: Python Package** (Recommended for developers)

```bash
# Install directly from GitHub
pip install git+https://github.com/arnobmukherjee1988/weather-data-service.git

# Use in Python
from weather_service import run_pipeline

config = {
    "sites": [
        {"id": "STOCKHOLM-SE", "lat": 59.3293, "lon": 18.0686},
    ],
    "historical": {"start_date": "2020-01-01", "end_date": "today"},
    "forecast": {"horizon_days": 7, "staleness_threshold_hours": 6},
    "sources": {"open_meteo": True, "met_norway": True, "mesan": True},
    "output": {"dir": "./data"},
}

run_pipeline(config)
# Data saved to: ./data/STOCKHOLM-SE_*_historical.csv
```

### 2️⃣ **Option B: REST API** (For web applications)

```bash
# Install with API support
pip install "weather-service[api]"

# Start server
export API_KEY="your-secret-key"
python api.py
# Server running on http://127.0.0.1:8000
# Docs available at http://127.0.0.1:8000/docs
```

```bash
# Fetch data via HTTP
curl -H "X-API-Key: your-secret-key" \
  "http://127.0.0.1:8000/data/historical?site_id=STOCKHOLM-SE&lat=59.3293&lon=18.0686&start_date=2020-01-01&end_date=today"
```

### 3️⃣ **Option C: Command Line**

```bash
# Edit config/config.yaml with your sites and date range
python main.py
# or
python main.py --config path/to/custom/config.yaml --log-level DEBUG
```

---

## Key Features

✨ **Smart Data Management**
- Automatic gap detection: only fetches missing data on repeat runs
- Forecast freshness checking: skips re-fetches if data is recent enough
- Per-site error isolation: one site failing won't stop others

🌍 **Multiple Data Sources**
- **Open-Meteo ERA5** (global, historical)
- **Open-Meteo IFS** (global, 2017+)
- **MET Norway** (Nordic, high-res forecast)
- **SMHI MESAN** (Swedish, real-time analysis)

📊 **Professional Data**
- 30+ meteorological variables (temperature, wind, solar radiation, etc.)
- Automatic source selection based on coordinates
- UTC normalization, bounds checking, and validation
- Hourly resolution

📈 **Interactive Visualizations**
- Time series analysis dashboards
- Data quality reports (coverage, missing values, freshness)
- Seasonal pattern analysis
- Source distribution maps

---

## Installation

### System Dependencies

Prepare your system first:

| OS | Command |
|---|---|
| **macOS** | `brew install eccodes hdf5 netcdf pkg-config` |
| **Ubuntu/Debian** | `sudo apt-get install libeccodes-dev libhdf5-dev libnetcdf-dev pkg-config` |
| **Arch Linux** | `sudo pacman -S eccodes hdf5 netcdf pkg-config` |

**macOS only** — Add to `~/.zshrc`:
```bash
export ECCODES_DIR=$(brew --prefix eccodes)
export HDF5_DIR=$(brew --prefix hdf5)
```

### Python Package

```bash
# Install directly from GitHub
pip install git+https://github.com/arnobmukherjee1988/weather-data-service.git

# With REST API support
pip install "git+https://github.com/arnobmukherjee1988/weather-data-service.git#egg=weather-data-service[api]"

# Development installation (from source)
git clone https://github.com/arnobmukherjee1988/weather-data-service.git
cd weather-data-service
pip install -e ".[dev]"
```

### Verify Installation

```bash
python -c "from weather_service import run_pipeline; print('✓ Installation successful')"
```

---

## Configuration

Edit `config/config.yaml` to define your sites and date range:

```yaml
# Define weather stations / substations
sites:
  - id: "STOCKHOLM-SE"         # Human-readable identifier
    lat: 59.3293             # Latitude (WGS84)
    lon: 18.0686             # Longitude (WGS84)
  - id: "OSLO-NO"
    lat: 59.9139
    lon: 10.7522

# Historical data date range
historical:
  start_date: "2020-01-01"   # YYYY-MM-DD or "today"
  end_date:   "today"        # YYYY-MM-DD or "today"

# Forecast settings
forecast:
  horizon_days: 7            # Days ahead to forecast
  staleness_threshold_hours: 6  # Skip re-fetch if file is fresher than this

# Data source preferences
sources:
  open_meteo: true           # ERA5 / IFS historical + forecast
  met_norway: true           # Nordic high-res forecast
  mesan: true                # Swedish real-time (SMHI MESAN)

# Output
output:
  directory: "./data"        # Where to save CSV files
```

---

## Usage Patterns

### Pattern 1: One-Time Fetch

```python
from weather_service import run_pipeline

run_pipeline({
    "sites": [{"id": "test", "lat": 60, "lon": 15}],
    "historical": {"start_date": "2023-01-01", "end_date": "2023-12-31"},
    "forecast": {"horizon_days": 0, "staleness_threshold_hours": 999},
    "sources": {"open_meteo": True, "met_norway": False, "mesan": False},
    "output": {"dir": "./data"},
})
```

### Pattern 2: Scheduled Updates (Forecast + Recent Historical)

```python
from weather_service import run_pipeline

run_pipeline({
    "sites": [{"id": "production", "lat": 55.5, "lon": 13.0}],
    "historical": {"start_date": "2024-01-01", "end_date": "today"},
    "forecast": {"horizon_days": 14, "staleness_threshold_hours": 6},
    "sources": {"open_meteo": True, "met_norway": True, "mesan": True},
    "output": {"dir": "./data"},
})
# Run this daily via cron/scheduler — pipeline skips fetches if data is fresh
```

### Pattern 3: Data Analysis

```python
import pandas as pd
from weather_service import read_csv

# Read historical data
df = read_csv("data/STOCKHOLM-SE_*_historical.csv")

# Basic analysis
print(f"Records: {len(df)}")
print(f"Date range: {df['timestamp_utc'].min()} to {df['timestamp_utc'].max()}")
print(f"\nTemperature stats (°C):")
print(df['temperature_2m'].describe())

# Filter to a date range
mask = df['timestamp_utc'] >= "2024-01-01"
winter_data = df[mask]
```

### Pattern 4: REST API

See `examples/README.md` for curl and Python examples.

---

## Output Format

The pipeline writes CSV files to the output directory:

| File | Meaning | Notes |
|---|---|---|
| `{site_id}_historical.csv` | Historical weather | Rows appended, never overwritten |
| `{site_id}_forecast.csv` | Weather forecast | Overwritten when fetched |

Both files contain the same 30+ columns (see `src/schema.py` for complete list):

| Column | Unit | Description |
|---|---|---|
| `timestamp_utc` | UTC | ISO 8601 timestamp |
| `source` | - | `open_meteo`, `met_norway`, or `mesan` |
| `temperature_2m` | °C | Air temperature at 2m height |
| `relative_humidity_2m` | % | Humidity at 2m |
| `wind_speed_10m` | m/s | Wind speed at 10m (convective cooling driver) |
| `shortwave_radiation` | W/m² | Global horizontal irradiance |
| `precipitation` | mm | Total precipitation |
| `cloud_cover` | % | Total cloud cover |
| `dew_point_2m` | °C | Dew point (condensation risk) |
| ... | ... | 20+ more variables |

---

## Data Sources & Routing

The service automatically selects the best sources based on location:

### Geographic Routing

| Location | Historical | Forecast | Rationale |
|---|---|---|---|
| **Sweden** | Open-Meteo + SMHI MESAN | MET Norway | MESAN is more accurate for recent hours in Sweden |
| **Other Nordic** | Open-Meteo | MET Norway | MET Norway has better Nordic forecast coverage |
| **Global** | Open-Meteo | Open-Meteo | Fallback for non-Nordic locations |

### Source Details

**Open-Meteo** (open-source, free)
- ERA5 reanalysis: global, 1940–2016, ~25 km resolution
- IFS forecasts: global, hourly, ~9 km resolution
- Ideal for: historical analysis, long time series

**MET Norway** (Norwegian Meteorological Institute)
- Forecast only: Nordic focus, 2.5 km resolution
- Updated 4× daily
- Ideal for: short-term forecasting

**SMHI MESAN** (Swedish Meteorological & Hydrological Institute)
- Real-time analysis: Sweden only, ~2.5 km
- Latest ~24 hours (observationally constrained)
- Ideal for: recent data in Sweden

---

## Visualizations

Generate interactive dashboards and reports from your data:

```bash
python visualizations.py "data/STOCKHOLM-SE_*_historical.csv"
```

Generates:
- `dashboard.html` — Interactive time series with multiple variables
- `data_quality_report.html` — Coverage, missing values, freshness
- `seasonal_patterns.html` — Monthly and hourly patterns

---

## REST API Reference

All endpoints require authentication via `X-API-Key` header.

**Health check:**
```bash
curl http://127.0.0.1:8000/health
```

**Fetch historical data:**
```bash
curl -H "X-API-Key: your-key" \
  "http://127.0.0.1:8000/data/historical?site_id=STOCKHOLM-SE&lat=59.33&lon=18.07&start_date=2020-01-01&end_date=today"
```

**Fetch forecast:**
```bash
curl -H "X-API-Key: your-key" \
  "http://127.0.0.1:8000/data/forecast?site_id=STOCKHOLM-SE&lat=59.33&lon=18.07&horizon_days=7"
```

**Fetch both:**
```bash
curl -H "X-API-Key: your-key" \
  "http://127.0.0.1:8000/data/combined?site_id=STOCKHOLM-SE&lat=59.33&lon=18.07&start_date=2020-01-01&end_date=today"
```

**Interactive API docs:**
Open http://127.0.0.1:8000/docs in your browser for Swagger UI.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│ User Interface Layer                                         │
├─────────────────────────────────────────────────────────────┤
│ • Python Package (weather_service.py)                       │
│ • REST API (api.py with FastAPI)                            │
│ • CLI (main.py)                                             │
│ • Visualizations (visualizations.py)                        │
├─────────────────────────────────────────────────────────────┤
│ Core Pipeline (src/ingestion.py)                            │
├─────────────────────────────────────────────────────────────┤
│ • Router: Select sources by geography                       │
│ • Gap Detection: Only fetch missing data                    │
│ • Harmoniser: UTC normalization, bounds checking            │
│ • Merge Logic: Combine multiple sources intelligently       │
├─────────────────────────────────────────────────────────────┤
│ Data Adapters (src/adapters/)                               │
├─────────────────────────────────────────────────────────────┤
│ • Open-Meteo: HTTP requests, JSON parsing                   │
│ • MET Norway: HTTP requests, JSON parsing                   │
│ • SMHI MESAN: Grib file handling (cfgrib)                   │
├─────────────────────────────────────────────────────────────┤
│ External APIs & Data Sources                                │
├─────────────────────────────────────────────────────────────┤
│ • api.open-meteo.com                                        │
│ • api.yr.no / api.frost.met.no (MET Norway)                 │
│ • OpenDataCommon.org (SMHI MESAN)                           │
└─────────────────────────────────────────────────────────────┘
```

---

## Performance & Reliability

**Gap Detection**
- Scans existing files for min/max timestamp
- Only fetches missing head/tail gaps
- On repeat runs: ~100× faster (no re-fetching)

**Error Handling**
- Per-site exception isolation (one failure ≠ all fail)
- MESAN supplement failures don't block primary data
- Automatic retries with exponential backoff

**Data Validation**
- Physical bounds checking (e.g., temperature -80°C to +60°C)
- Schema enforcement (all columns, correct dtypes)
- UTF-8 and timezone normalization

---

## Contributing

We welcome contributions! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

Quick start:
```bash
git clone https://github.com/arnobmukherjee1988/weather-data-service.git
cd weather-data-service
pip install -e ".[dev]"
python main.py --log-level DEBUG
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Support & Questions

- **Issues & bugs:** [GitHub Issues](https://github.com/arnobmukherjee1988/weather-data-service/issues)
- **Discussions:** [GitHub Discussions](https://github.com/arnobmukherjee1988/weather-data-service/discussions)

---

## Roadmap

- [ ] PostgreSQL output support (streaming large datasets)
- [ ] Caching layer for repeated requests
- [ ] Multi-region deployment templates (Docker Compose)
- [ ] Machine learning-ready feature engineering
- [ ] Real-time WebSocket subscription API
- [ ] Web UI dashboard

---

[//]: <> (**Built with ❤️ for the Nordic energy community.**)
