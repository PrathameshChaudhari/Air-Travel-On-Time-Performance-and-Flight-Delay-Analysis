from pathlib import Path
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from config.settings import DATASET_DIR
from db.postgres_connection import get_postgres_engine

CSV_FILENAME = "T_ONTIME_REPORTING.csv"
TARGET_TABLE = "flights_clean_d1"

def get_csv_path() -> Path:
    csvPath = DATASET_DIR / CSV_FILENAME
    if not csvPath.exists():
        raise FileNotFoundError(f"CSV file not found: {csvPath}")
    return csvPath


def readRawCsv() -> pd.DataFrame:
    # Read the raw CSV into a DataFrame
    try:
        csvPath = get_csv_path()
        print(f"Reading CSV file: {csvPath}")
        raw_df = pd.read_csv(csvPath, low_memory=False)
        print(f"Loaded {len(raw_df)} rows from CSV")
        return raw_df
    except FileNotFoundError as e:
        print(f"File error: {e}")
        raise
    except pd.errors.ParserError as e:
        print(f"Problem parsing CSV: {e}")
        raise


def clean_flights(rawDf: pd.DataFrame) -> pd.DataFrame:
    # Basic cleaning and feature prep for Dataset 1
    df = rawDf.copy()

    # Standardise column names to snake_case
    df = df.rename(
        columns={
            "YEAR": "year",
            "MONTH": "month",
            "DAY_OF_MONTH": "day_of_month",
            "DAY_OF_WEEK": "day_of_week",
            "FL_DATE": "flight_date",
            "OP_UNIQUE_CARRIER": "carrier",
            "OP_CARRIER_AIRLINE_ID": "carrier_airline_id",
            "TAIL_NUM": "tail_num",
            "OP_CARRIER_FL_NUM": "flight_number",
            "ORIGIN_AIRPORT_ID": "origin_airport_id",
            "ORIGIN": "origin",
            "ORIGIN_CITY_NAME": "origin_city_name",
            "ORIGIN_STATE_ABR": "origin_state_abr",
            "ORIGIN_STATE_NM": "origin_state_nm",
            "DEST_AIRPORT_ID": "dest_airport_id",
            "DEST": "dest",
            "DEST_CITY_NAME": "dest_city_name",
            "DEST_STATE_ABR": "dest_state_abr",
            "CRS_DEP_TIME": "crs_dep_time",
            "DEP_TIME": "dep_time",
            "DEP_DELAY": "dep_delay",
            "DEP_DELAY_NEW": "dep_delay_new",
            "DEP_DEL15": "dep_del15",
            "ARR_TIME": "arr_time",
            "ARR_DELAY": "arr_delay",
            "ARR_DELAY_NEW": "arr_delay_new",
            "ARR_DEL15": "arr_del15",
            "CANCELLED": "cancelled",
            "CANCELLATION_CODE": "cancellation_code",
            "DIVERTED": "diverted",
            "CRS_ELAPSED_TIME": "crs_elapsed_time",
            "ACTUAL_ELAPSED_TIME": "actual_elapsed_time",
            "AIR_TIME": "air_time",
            "DISTANCE": "distance",
            "CARRIER_DELAY": "carrier_delay",
            "WEATHER_DELAY": "weather_delay",
            "NAS_DELAY": "nas_delay",
            "SECURITY_DELAY": "security_delay",
            "LATE_AIRCRAFT_DELAY": "late_aircraft_delay",
        }
    )

    # Date and calendar fields
    df["flight_date"] = pd.to_datetime(df["flight_date"], errors="coerce")

    for col_name in ["year", "month", "day_of_month", "day_of_week"]:
        df[col_name] = pd.to_numeric(df[col_name], errors="coerce")

    # Convert numeric-style fields
    numericCols = [
        "carrier_airline_id",
        "origin_airport_id",
        "dest_airport_id",
        "crs_dep_time",
        "dep_time",
        "dep_delay",
        "dep_delay_new",
        "dep_del15",
        "arr_time",
        "arr_delay",
        "arr_delay_new",
        "arr_del15",
        "cancelled",
        "diverted",
        "crs_elapsed_time",
        "actual_elapsed_time",
        "air_time",
        "distance",
        "carrier_delay",
        "weather_delay",
        "nas_delay",
        "security_delay",
        "late_aircraft_delay",
    ]

    for col in numericCols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Normalise 0/1 style flags
    for flag_col in ["dep_del15", "arr_del15", "cancelled", "diverted"]:
        if flag_col in df.columns:
            df[flag_col] = df[flag_col].fillna(0).astype(int)

    # Target column for models and dashboard
    df["is_delayed"] = (df["arr_delay"] >= 15) | (df["arr_del15"] == 1)

    # Focus on flights that actually operated
    df = df[(df["cancelled"] == 0) & (df["diverted"] == 0)]

    # Remove rows missing key identifiers
    df = df.dropna(
        subset=[
            "flight_date",
            "carrier",
            "flight_number",
            "origin",
            "dest",
            "distance",
        ]
    )

    # Final column set we want to keep
    selected_cols = [
        "flight_date",
        "year",
        "month",
        "day_of_month",
        "day_of_week",
        "carrier",
        "carrier_airline_id",
        "tail_num",
        "flight_number",
        "origin_airport_id",
        "origin",
        "origin_city_name",
        "origin_state_abr",
        "origin_state_nm",
        "dest_airport_id",
        "dest",
        "dest_city_name",
        "dest_state_abr",
        "crs_dep_time",
        "dep_time",
        "dep_delay",
        "dep_delay_new",
        "dep_del15",
        "arr_time",
        "arr_delay",
        "arr_delay_new",
        "arr_del15",
        "crs_elapsed_time",
        "actual_elapsed_time",
        "air_time",
        "distance",
        "carrier_delay",
        "weather_delay",
        "nas_delay",
        "security_delay",
        "late_aircraft_delay",
        "is_delayed",
    ]

    clean_df = df[selected_cols].copy()
    print(f"Cleaned dataset has {len(clean_df)} rows")
    return clean_df


def createCleanTableIfNeeded(dropIfExists: bool = False) -> None:
    # Create the clean flights table if not present
    ddlStatements = []

    if dropIfExists:
        ddlStatements.append(f"DROP TABLE IF EXISTS {TARGET_TABLE};")

    ddlStatements.append(
        f"""
        CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
            id                   BIGSERIAL PRIMARY KEY,
            flight_date          DATE,
            year                 SMALLINT,
            month                SMALLINT,
            day_of_month         SMALLINT,
            day_of_week          SMALLINT,
            carrier              TEXT,
            carrier_airline_id   INTEGER,
            tail_num             TEXT,
            flight_number        INTEGER,
            origin_airport_id    INTEGER,
            origin               CHAR(3),
            origin_city_name     TEXT,
            origin_state_abr     CHAR(2),
            origin_state_nm      TEXT,
            dest_airport_id      INTEGER,
            dest                 CHAR(3),
            dest_city_name       TEXT,
            dest_state_abr       CHAR(2),
            crs_dep_time         INTEGER,
            dep_time             INTEGER,
            dep_delay            NUMERIC,
            dep_delay_new        NUMERIC,
            dep_del15            INTEGER,
            arr_time             INTEGER,
            arr_delay            NUMERIC,
            arr_delay_new        NUMERIC,
            arr_del15            INTEGER,
            crs_elapsed_time     NUMERIC,
            actual_elapsed_time  NUMERIC,
            air_time             NUMERIC,
            distance             NUMERIC,
            carrier_delay        NUMERIC,
            weather_delay        NUMERIC,
            nas_delay            NUMERIC,
            security_delay       NUMERIC,
            late_aircraft_delay  NUMERIC,
            is_delayed           BOOLEAN
        );
        """
    )

    engine = get_postgres_engine()
    try:
        with engine.begin() as conn:
            for stmt in ddlStatements:
                conn.execute(text(stmt))
        print(f"Table {TARGET_TABLE} is ready")
    except SQLAlchemyError as e:
        print(f"Error creating table {TARGET_TABLE}: {e}")
        raise


def insertCleanData(cleanDf: pd.DataFrame) -> None:
    # Insert the cleaned DataFrame into PostgreSQL
    if cleanDf.empty:
        print("Cleaned DataFrame is empty, nothing to insert")
        return

    engine = get_postgres_engine()
    try:
        cleanDf.to_sql(
            TARGET_TABLE,
            engine,
            if_exists="append",
            index=False,
            method="multi",
        )
        print(f"Inserted {len(cleanDf)} rows into {TARGET_TABLE}")
    except SQLAlchemyError as e:
        print(f"Error inserting data into {TARGET_TABLE}: {e}")
        raise


def runDataset1CleanLoad(dropTable: bool = False) -> None:
    # Glue function: read CSV, clean, and load into Postgres
    print("Starting Dataset 1 clean and load")
    try:
        rawDf = readRawCsv()
        cleanDf = clean_flights(rawDf)
        createCleanTableIfNeeded(dropIfExists=dropTable)
        insertCleanData(cleanDf)
        print("Dataset 1 clean and load completed")
    except Exception as e:
        print(f"Dataset 1 pipeline failed: {e}")
        raise


if __name__ == "__main__":
    # Set dropTable=True if you want a fresh table on each run
    runDataset1CleanLoad(dropTable=True)
