# Flight Delay Analysis
Flight delays are a common issue that affect both passengers and airlines. In this project, I explored what causes these delays by combining flight records, weather data, and airport information from public sources. The data is cleaned and merged into a single database, analyzed using interactive visualizations.

## Data Sources

### Dataset 1 (D1) — Flights (CSV) -  explains delay patterns across time/carriers/routes
- **Link :** https://transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FGJ&QO_fu146_anzr=b0-gvzr
- **File :** `dataset/T_ONTIME_REPORTING.csv`
- **Time range :** Jan–Feb 2023 
- **ETL outputs (Postgres) - Clean table :** `flights_clean_d1`

---

### Dataset 2 (D2) — Weather (NOAA API) - adds weather context (temperature, rainfall, wind)
- **Link :** https://www.ncdc.noaa.gov/cdo-web/api/v2
- **Source :** NOAA / NCEI daily observations (API)
- **Postgres table :** `d2_rdu_weather_daily`

---

### Dataset 3 (D3) — Airports metadata (CSV) - dds geography/context (city/country/lat/lon)
- **Link :** https://ourairports.com/airports.csv 
- **File :** `dataset/raw/airports.csv`
- **Used for :** airport location context + route distance proxy (lat/lon)
- **Output :** `airports_clean_d3` in Postgres

---

## Tech Stack
- **Python** for ETL + analysis code
- **PostgreSQL** for cleaned, analysis-ready tables and joins
- **MongoDB** to store raw NOAA JSON responses before processing
- **Plotly** for interactive charts
- **Streamlit** for the final dashboard UI
- **Docker + Docker Compose** for a reproducible environment 
---

## Main Project Structure (main folders)

- `config/`
    - `settings.py`
- `db/`
  - `postgres_connection.py`, 
  - `db/mongo_connection.py`
- `etl/`
  - `dataset1_etl.py`
  - `dataset2_etl.py`
  - `dataset3_etl.py`
- `dash_eda/`
  - `visualization/`
    - `dataset1_viz.py`, 
    - `dataset2_viz.py`, 
    - `dataset3_viz.py`
  - `assets/`
    - `dataset_1_eda/`
        - `d1_daily_delay_with_moving_avg.html`, 
        - `d1_delay_cause_breakdown_by_month.html`, 
        - `d1_delay_rate_by_hour.html`, 
        - `d1_heatmap_day_vs_hour.html`, 
        - `d1_top_origin_airports_delay_rate.html`
    - `dataset_2_eda/`
        - `monthly_rainfall_summary.html`, 
        - `temperature_range_distribution.html`, 
        - `temperature_trend_(daily_plus_moving_average).html`, 
        - `weather_correlation_heatmap.html`
    - `dataset_3_eda/`
        - `airport_geo_map.html`, 
        - `coverage_snapshot.html`, 
        - `elevation_by_type_(box).html`, 
        - `sunburst_country_to_type.html`,
        - `treemap_by_country.html`
- `dataset/`
  - `airports.csv`,
  - `T_ONTIME_REPORTING.csv`
- `docker-compose.yml`
- `Dockerfile`
- `README.md`
- `requirements.txt`
- `dashboard.py`

---

## Environment Setup

### Docker

You need:
- Docker Desktop (Windows/Mac) or Docker Engine (Linux)

From the project root:

```bash
docker compose up -d --build
```

Build app

````bash 
docker-compose build --no-cache app
````

Check containers:

```bash
docker ps
```

If your compose exposes Streamlit on **8501**, open:
- http://localhost:8501

pgAdmin is exposed on **5050**, connect with:
- http://localhost:5050

---

## Configure `.env`
Create a `.env` file in the project root:

```
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB={DB_NAME}
POSTGRES_USER={USERNAME}
POSTGRES_PASSWORD={PASSWORD}

MONGO_HOST=localhost
MONGO_PORT=27017
MONGO_DB={DB_NAME}

NOAA_TOKEN={TOKEN}
NOAA_BASE_URL=https://www.ncdc.noaa.gov/cdo-web/api/v2
NOAA_STATION_ID=GHCND:USW00093721
NOAA_START_DATE=2023-01-01
NOAA_END_DATE=2023-02-28
```

Notes:
- `NOAA_TOKEN` is required for dataset 2 ETL.
- Dates should match your D1 timeframe (Jan–Feb 2023) for best alignment.

---

## How to run the project (single entry point)

### Streamlit Dashboard (recommended)
From the project root:

```bash
streamlit run dash_eda/dashboard_ui_streamlit.py --server.address 0.0.0.0 --server.port 8501
```

Inside the dashboard:
1. Click **Run ETL + Build Combined** (runs D1, D2, D3 and then builds the combined table)
2. Use the filters (Month / Carrier / RDU only / Row limit)
3. Explore:
   - Combined trends + correlations
   - Individual dataset charts (loaded live from `*_viz.py`)

---

## Dashboard

### Combined table (Postgres)
The dashboard creates/uses:

- **`air_travel_combined_datasets_table`**

It joins:
- `flights_clean_d1` (D1)
- `rdu_weather_daily` (D2) on date
- `airports_clean_d3` (D3) on origin/dest IATA codes

This is used for:
- Delay trend over time
- Carrier delay rate comparison
- Weather vs delay correlation (RDU‑related)
- Distance vs delay trend (route_km from airport lat/lon)
- A small baseline “delay risk” model (logistic regression)

---

## Run ETL scripts manually (optional)
If you want to run a single dataset pipeline:

```bash
python etl/dataset1_etl.py
python etl/dataset2_etl.py
python etl/dataset3_etl.py
```

## Run Each dataset EDA manually (optional) - saved plots/chart in *.html format inside dash_eda/assets/dataset_{}_eda
If you want to run a single dataset EDA:

```bash
python dash_eda/assets/dataset_1_eda.py
python dash_eda/assets/dataset_2_eda.py
python dash_eda/assets/dataset_3_eda.py
```

## Then build the combined table from inside Streamlit (button)

---

## requirements.txt

- `This file lists all Python packages needed by the project.`

### What’s included

- `streamlit → final interactive dashboard UI`
- `psycopg2-binary + SQLAlchemy → PostgreSQL connectivity`
- `pymongo → MongoDB connectivity`
- `numpy, pandas → cleaning + transformation + EDA`
- `plotly → interactive charts (works perfectly inside Streamlit)`
- `python-dotenv → read .env variables cleanly`
- `pyyaml → config support (if needed later)`
- `scikit-learn → basic prediction model (delay risk)`
