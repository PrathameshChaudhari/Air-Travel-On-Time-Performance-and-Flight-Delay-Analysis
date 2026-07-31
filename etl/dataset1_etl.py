from pathlib import Path
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from config.settings import DATASET_DIR
from db.postgres_connection import get_postgres_engine

CSV_FILENAME = "T_ONTIME_REPORTING.csv"
RAW_TABLE = "flights_raw_d1"
CLEAN_TABLE = "flights_clean_d1"

def getCsvPath():
    # Build the full CSV path and make sure it exists
    csvPath = DATASET_DIR / CSV_FILENAME
    if not csvPath.exists():
        raise FileNotFoundError(f"CSV file not found: {csvPath}")
    return csvPath

def table_exists(table_name: str) -> bool:
    # Check if a table already exists in the public schema
    engine = get_postgres_engine()
    query = text(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = :tbl
        );
        """
    )
    with engine.connect() as conn:
        result = conn.execute(query, {"tbl": table_name})
        return bool(result.scalar())

def create_raw_table():
    # Drop RAW table if it exists, then create it again
    engine = get_postgres_engine()

    ddl_create = f"""
        CREATE TABLE {RAW_TABLE} (
            year                 SMALLINT,
            month                SMALLINT,
            day_of_month         SMALLINT,
            day_of_week          SMALLINT,
            fl_date              DATE,
            op_unique_carrier    TEXT,
            op_carrier_airline_id INTEGER,
            tail_num             TEXT,
            op_carrier_fl_num    INTEGER,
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
            dep_del15            NUMERIC,
            arr_time             INTEGER,
            arr_delay            NUMERIC,
            arr_delay_new        NUMERIC,
            arr_del15            NUMERIC,
            cancelled            NUMERIC,
            cancellation_code    TEXT,
            diverted             NUMERIC,
            crs_elapsed_time     NUMERIC,
            actual_elapsed_time  NUMERIC,
            air_time             NUMERIC,
            distance             NUMERIC,
            carrier_delay        NUMERIC,
            weather_delay        NUMERIC,
            nas_delay            NUMERIC,
            security_delay       NUMERIC,
            late_aircraft_delay  NUMERIC
        );
    """

    with engine.begin() as conn:
        if table_exists(RAW_TABLE):
            print(f"Table {RAW_TABLE} already exists, dropping it first...")
            conn.execute(text(f"DROP TABLE {RAW_TABLE};"))
        else:
            print(f"Table {RAW_TABLE} does not exist, creating it fresh...")

        conn.execute(text(ddl_create))

    print(f"{RAW_TABLE} is ready")

def loadCsvToRaw(chunk_size=100_000):
    # Read the CSV in chunks and push it into the RAW table
    csv_path = getCsvPath()
    engine = get_postgres_engine()
    totalRows = 0
    print(f"Loading CSV into {RAW_TABLE} from: {csv_path}")
    try:
        for idx, chunk_df in enumerate(
            pd.read_csv(csv_path, chunksize=chunk_size, low_memory=False), start=1
        ):
            # Align column names with the RAW table schema
            chunk_df = chunk_df.rename(
                columns={
                    "YEAR": "year",
                    "MONTH": "month",
                    "DAY_OF_MONTH": "day_of_month",
                    "DAY_OF_WEEK": "day_of_week",
                    "FL_DATE": "fl_date",
                    "OP_UNIQUE_CARRIER": "op_unique_carrier",
                    "OP_CARRIER_AIRLINE_ID": "op_carrier_airline_id",
                    "TAIL_NUM": "tail_num",
                    "OP_CARRIER_FL_NUM": "op_carrier_fl_num",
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

            chunk_df.to_sql(
                RAW_TABLE,
                engine,
                if_exists="append",
                index=False,
                method="multi",
            )

            totalRows += len(chunk_df)
            print(f"Chunk {idx}: inserted {len(chunk_df)} rows (total {totalRows})")

    except (pd.errors.ParserError, SQLAlchemyError) as e:
        # If anything breaks stop the pipeline
        print(f"Error while loading CSV into {RAW_TABLE}: {e}")
        raise

    print(f"Finished loading {totalRows} rows into {RAW_TABLE}")
    return totalRows

def loadRawFromDb():
    # Pull the full RAW table back from Postgres for cleaning
    engine = get_postgres_engine()
    query = f"SELECT * FROM {RAW_TABLE} ORDER BY fl_date"

    with engine.connect() as conn:
        df = pd.read_sql(text(query), conn)

    print(f"Loaded {len(df)} rows from {RAW_TABLE} for cleaning")
    return df

def cleanFlights(raw_df: pd.DataFrame) -> pd.DataFrame:
    # Basic cleaning for Dataset 1
    df = raw_df.copy()

    # Make some column names a bit nicer for analysis
    df = df.rename(
        columns={
            "fl_date": "flight_date",
            "op_unique_carrier": "carrier",
            "op_carrier_airline_id": "carrier_airline_id",
            "op_carrier_fl_num": "flight_number",
        }
    )

    # Handle date and calendar fields
    df["flight_date"] = pd.to_datetime(df["flight_date"], errors="coerce")

    for col_name in ["year", "month", "day_of_month", "day_of_week"]:
        df[col_name] = pd.to_numeric(df[col_name], errors="coerce")

    # Convert numeric-style columns to use them
    num_cols = [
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

    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Normalise flag-style columns to 0/1 ints
    for flag in ["dep_del15", "arr_del15", "cancelled", "diverted"]:
        if flag in df.columns:
            df[flag] = df[flag].fillna(0).astype(int)

    # Simple target for - is this flight significantly delayed on arrival?
    df["is_delayed"] = (df["arr_delay"] >= 15) | (df["arr_del15"] == 1)

    # Only keep flights that actually operated
    df = df[(df["cancelled"] == 0) & (df["diverted"] == 0)]

    # Drop rows that are missing very basic info
    df = df.dropna(
        subset=["flight_date", "carrier", "flight_number", "origin", "dest", "distance"]
    )

    # Columns for analysis and modelling
    keepCols = [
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

    clean_df = df[keepCols].copy()
    print(f"Cleaned dataset has {len(clean_df)} rows")
    return clean_df


def createCleanTable():
    # Drop CLEAN table if it exists, then create it again
    engine = get_postgres_engine()

    ddl_create = f"""
        CREATE TABLE {CLEAN_TABLE} (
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

    with engine.begin() as conn:
        if table_exists(CLEAN_TABLE):
            print(f"Table {CLEAN_TABLE} already exists, dropping it first...")
            conn.execute(text(f"DROP TABLE {CLEAN_TABLE};"))
        else:
            print(f"Table {CLEAN_TABLE} does not exist, creating it fresh...")

        conn.execute(text(ddl_create))

    print(f"{CLEAN_TABLE} is ready")

def addCleanIndexes():
    # Simple indexes for faster filtering in dashboard (date, carrier, origin, dest)
    engine = get_postgres_engine()
    idx_sql = [
        f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_flight_date ON {CLEAN_TABLE} (flight_date);",
        f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_carrier ON {CLEAN_TABLE} (carrier);",
        f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_origin ON {CLEAN_TABLE} (origin);",
        f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_dest ON {CLEAN_TABLE} (dest);",
        f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_month ON {CLEAN_TABLE} (month);",
    ]

    try:
        with engine.begin() as conn:
            for q in idx_sql:
                conn.execute(text(q))
        print(f"Indexes created for {CLEAN_TABLE}")
    except SQLAlchemyError as e:
        print(f"Index creation failed for {CLEAN_TABLE}: {e}")
        raise

def insert_clean_data(clean_df: pd.DataFrame, chunk_size=50_000):
    # Push cleaned data into the CLEAN table in chunks
    if clean_df.empty:
        print("Clean DataFrame is empty, nothing to insert")
        return

    engine = get_postgres_engine()
    total_rows = len(clean_df)
    total_chunks = (total_rows + chunk_size - 1) // chunk_size

    start_idx = 0
    inserted = 0

    for i in range(total_chunks):
        end_idx = start_idx + chunk_size
        chunk = clean_df.iloc[start_idx:end_idx]

        try:
            chunk.to_sql(
                CLEAN_TABLE,
                engine,
                if_exists="append",
                index=False,
                method="multi",
            )
        except SQLAlchemyError as e:
            print(f"Error inserting chunk {i + 1} into {CLEAN_TABLE}: {e}")
            raise

        inserted += len(chunk)
        print(
            f"Inserted {len(chunk)} rows into {CLEAN_TABLE} "
            f"(chunk {i + 1}/{total_chunks}), total {inserted}"
        )

        start_idx = end_idx

    print(f"Finished inserting {total_rows} rows into {CLEAN_TABLE}")


def finalDataset1Run():
    # End-to-end pipeline: CSV -> RAW table -> CLEAN table
    print("Starting Dataset 1 pipeline: CSV -> RAW -> CLEAN")

    create_raw_table()
    raw_rows = loadCsvToRaw()
    print(f"Raw load completed, approx rows: {raw_rows}")

    raw_df = loadRawFromDb()
    clean_df = cleanFlights(raw_df)
    createCleanTable()
    insert_clean_data(clean_df)
    addCleanIndexes()
    print("Dataset 1 pipeline finished")

if __name__ == "__main__":
    finalDataset1Run()