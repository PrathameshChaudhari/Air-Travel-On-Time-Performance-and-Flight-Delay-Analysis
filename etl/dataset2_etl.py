import os
import time
from typing import Dict, Any, List, Optional
import pandas as pd
import requests
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from pymongo.errors import PyMongoError

from db.mongo_connection import get_mongo_db
from db.postgres_connection import get_postgres_engine

# API config
NOAA_TOKEN = os.getenv("NOAA_TOKEN", "EFkCkgFOMvYitEqZhEMBJJFKcbYCfAFn").strip()
NOAA_BASE_URL = os.getenv("NOAA_BASE_URL", "https://www.ncdc.noaa.gov/cdo-web/api/v2").strip()
NOAA_STATION_ID = os.getenv("NOAA_STATION_ID", "GHCND:USW00013722").strip()

RAW_COLL = "rdu_weather_raw"
TARGET_TABLE = "d2_rdu_weather_daily"

DATASET_ID = "GHCND"
DATA_TYPES = ["PRCP", "TMAX", "TMIN", "AWND"]

START_DATE = os.getenv("NOAA_START_DATE", "2023-01-01")
END_DATE = os.getenv("NOAA_END_DATE", "2023-12-31")

PAGE_LIMIT = int(os.getenv("NOAA_PAGE_LIMIT", "1000"))
SLEEP_SEC = float(os.getenv("NOAA_SLEEP_SEC", "0.25"))

def _headers() -> Dict[str, str]:
    if not NOAA_TOKEN:
        raise ValueError("NOAA_TOKEN is missing. Add it in .env.")
    return {"token": NOAA_TOKEN}

def fetchPage(limit: int, offset: int,start_date: str = START_DATE, end_date: str = END_DATE, datatypeids: List[str] = DATA_TYPES,) -> Dict[str, Any]:
    #Fetching a page of NOAA data with proper data handling
    url = f"{NOAA_BASE_URL}/data"
    params = [
        ("datasetid", DATASET_ID),
        ("stationid", NOAA_STATION_ID),
        ("startdate", start_date),
        ("enddate", end_date),
        ("units", "metric"),
        ("limit", limit),
        ("offset", offset)]

    # Correctly add multiple datatypeid parameters
    for dt in datatypeids:
        params.append(("datatypeid", dt))

    try:
        r = requests.get(url, headers=_headers(), params=params, timeout=60)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.HTTPError as e:
        print(f"[ERROR] HTTPError: {e} | Params: {params}")
        raise
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] Request failed: {e}")
        raise

def resetMongoRaw() -> int:
    db = get_mongo_db()
    col = db[RAW_COLL]

    # drop and reset
    col.drop()
    print(f"Dropped Mongo collection: {RAW_COLL}")

    inserted = 0
    offset = 1
    expected_total = None

    try:
        while True:
            payload = fetchPage(limit=PAGE_LIMIT, offset=offset)
            meta = payload.get("metadata", {}).get("resultset", {})
            expected_total = expected_total or int(meta.get("count", 0))

            rows = payload.get("results", [])
            if not rows:
                break

            col.insert_many(rows, ordered=False)
            inserted += len(rows)

            pageNo = (offset - 1) // PAGE_LIMIT + 1
            print(f"Mongo inserted: {inserted} rows (page {pageNo})")

            offset += PAGE_LIMIT
            if inserted >= expected_total:
                break

            time.sleep(SLEEP_SEC)

        # Creating indexes for faster loading and optimization
        col.create_index("date")
        col.create_index("datatype")
        print(f"Mongo raw done. inserted={inserted}, expected={expected_total}")
        return inserted

    except (requests.RequestException, PyMongoError) as e:
        print(f"D2 raw load failed: {e}")
        raise

def createWeatherTable(drop_if_exists: bool = True):
    engine = get_postgres_engine()
    ddl = []

    if drop_if_exists:
        ddl.append(f"DROP TABLE IF EXISTS {TARGET_TABLE};")

    ddl.append(
        f"""
        CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
            obs_date   DATE PRIMARY KEY,
            tmax_c     NUMERIC,
            tmin_c     NUMERIC,
            prcp_mm    NUMERIC,
            awnd_ms    NUMERIC,
            tavg_c     NUMERIC
        );
        """
    )

    try:
        with engine.begin() as conn:
            for q in ddl:
                conn.execute(text(q))
        print(f"Postgres ready: {TARGET_TABLE}")
    except SQLAlchemyError as e:
        print(f"Postgres table create failed: {e}")
        raise


def _tenths(series: pd.Series, div: float) -> pd.Series:
    # Storing values in tenths
    num = pd.to_numeric(series, errors="coerce")
    return (num / div).round(2)

def buildDailyFromMongo() -> pd.DataFrame:
    db = get_mongo_db()
    col = db[RAW_COLL]

    docs = list(col.find({}, {"_id": 0}))
    if not docs:
        raise RuntimeError("No raw weather docs found in Mongo. Run the loader step first.")

    df = pd.DataFrame(docs)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date

    # date + datatype -> wide table
    wide = (
        df.pivot_table(index="date", columns="datatype", values="value", aggfunc="mean")
        .reset_index()
        .rename(columns={"date": "obs_date"})
    )

    # convert into columns
    if "TMAX" in wide.columns:
        wide["tmax_c"] = _tenths(wide["TMAX"], 10.0)
    if "TMIN" in wide.columns:
        wide["tmin_c"] = _tenths(wide["TMIN"], 10.0)
    if "PRCP" in wide.columns:
        wide["prcp_mm"] = _tenths(wide["PRCP"], 10.0)
    if "AWND" in wide.columns:
        wide["awnd_ms"] = _tenths(wide["AWND"], 10.0)

    if "tmax_c" in wide.columns and "tmin_c" in wide.columns:
        wide["tavg_c"] = ((wide["tmax_c"] + wide["tmin_c"]) / 2.0).round(2)

    keep = ["obs_date", "tmax_c", "tmin_c", "tavg_c", "prcp_mm", "awnd_ms"]
    out = wide[keep].sort_values("obs_date")
    return out


def insertDailyToPostgres(daily_df: pd.DataFrame):
    engine = get_postgres_engine()

    try:
        daily_df.to_sql(TARGET_TABLE, engine, if_exists="append", index=False, method="multi")
        print(f"Postgres inserted: {len(daily_df)} rows into {TARGET_TABLE}")

        # Indexing for fast loading
        with engine.begin() as conn:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{TARGET_TABLE}_obs_date ON {TARGET_TABLE}(obs_date);"))
        print("Postgres indexes done.")
    except SQLAlchemyError as e:
        print(f"Postgres insert failed: {e}")
        raise

def finalDataset2Run():
    print("D2: NOAA API -> Mongo raw")
    mongo_rows = resetMongoRaw()
    if mongo_rows == 0:
        print("No rows pulled from NOAA. Check token/station/date range.")
        return

    print("D2: Mongo raw -> Postgres daily")
    createWeatherTable(drop_if_exists=True)
    daily = buildDailyFromMongo()
    insertDailyToPostgres(daily)
    print("D2 pipeline completed.")

if __name__ == "__main__":
    finalDataset2Run()