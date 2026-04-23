# Examples

This directory contains example scripts showing how to use the weather service in different ways.

## Quick Start Examples

### 1. Simple Pipeline Run

Fetch weather data for multiple sites using the Python API:

```python
from weather_service import run_pipeline

config = {
    "sites": [
        {"id": "STOCKHOLM-SE", "lat": 59.3293, "lon": 18.0686},
        {"id": "OSLO-NO", "lat": 59.9139, "lon": 10.7522},
    ],
    "historical": {
        "start_date": "2020-01-01",
        "end_date": "today",
    },
    "forecast": {
        "horizon_days": 7,
        "staleness_threshold_hours": 6,
    },
    "sources": {
        "open_meteo": True,
        "met_norway": True,
        "mesan": True,
    },
    "output": {
        "dir": "./data",
    },
}

run_pipeline(config)
# Data saved to: ./data/STOCKHOLM-SE_historical.csv
```

### 2. Using the REST API

Start the API server:
```bash
export API_KEY="your-secret-key"
python api.py
```

Then fetch data via HTTP:
```bash
curl -H "X-API-Key: your-secret-key" \
  "http://127.0.0.1:8000/data/historical?site_id=STOCKHOLM-SE&lat=59.3293&lon=18.0686&start_date=2020-01-01&end_date=today"
```

Or use the Swagger UI at http://127.0.0.1:8000/docs

### 3. Reading and Processing Data

```python
import pandas as pd
from weather_service import read_csv

# Read historical data
df_hist = read_csv("data/STOCKHOLM-SE_*_historical.csv")

# Basic analysis
print(f"Data shape: {df_hist.shape}")
print(f"Date range: {df_hist['timestamp_utc'].min()} to {df_hist['timestamp_utc'].max()}")
print(f"Mean temperature: {df_hist['temperature_2m'].mean():.2f}°C")
print(f"Missing values: {df_hist.isnull().sum()}")

# Plot temperature over time
df_hist['timestamp_utc'] = pd.to_datetime(df_hist['timestamp_utc'])
df_hist.set_index('timestamp_utc')['temperature_2m'].plot()
```

### 4. Accessing Schema Information

```python
from weather_service import COLUMN_NAMES, COLUMN_UNITS

# List all available weather variables
print("Available columns:")
for col in COLUMN_NAMES:
    unit = COLUMN_UNITS.get(col, "-")
    print(f"  {col} ({unit})")
```

## Data Sources

The service automatically selects the best data sources based on location:

| Location | Historical | Forecast |
|---|---|---|
| **Sweden** | Open-Meteo + SMHI MESAN | MET Norway |
| **Nordic (not Sweden)** | Open-Meteo | MET Norway |
| **Elsewhere** | Open-Meteo | Open-Meteo |

- **Open-Meteo**: ERA5 (before 2017), IFS (2017+), global coverage
- **MET Norway**: High-resolution Nordic forecast
- **SMHI MESAN**: Real-time observational analysis (Sweden, ~24h)

## Configuration

See `config/config.yaml` for all configuration options.

## Further Reading

- See main README.md for setup instructions
- API documentation: run `python api.py` and visit http://127.0.0.1:8000/docs
