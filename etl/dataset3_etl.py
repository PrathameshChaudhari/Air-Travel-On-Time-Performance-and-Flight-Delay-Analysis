from pathlib import Path
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from config.settings import DATASET_DIR
from db.postgres_connection import get_postgres_engine

CSV_NAME = "airports.csv"
RAW_TABLE = "airports_raw_d3"
CLEAN_TABLE = "airports_clean_d3"

def getCsvPath() -> Path:
    # Creating CSV Path
    csvPath = DATASET_DIR / CSV_NAME
    if not csvPath.exists():
        raise FileNotFoundError(f"Missing file: {csvPath}")
    return csvPath

def createRawTable(dropTable: bool = True) -> None:
    engine = get_postgres_engine()

    ddl = []
    if dropTable:
        ddl.append(f"DROP TABLE IF EXISTS {RAW_TABLE};")

    ddl.append(
        f"""
        CREATE TABLE IF NOT EXISTS {RAW_TABLE} (
            ident           TEXT,
            type            TEXT,
            name            TEXT,
            latitude_deg    DOUBLE PRECISION,
            longitude_deg   DOUBLE PRECISION,
            elevation_ft    DOUBLE PRECISION,
            iso_country     CHAR(2),
            iso_region      TEXT,
            municipality    TEXT,
            gps_code        TEXT,
            iata_code       CHAR(3)
        );
        """ )

    try:
        with engine.begin() as conn:
            for q in ddl:
                conn.execute(text(q))
        print(f"Raw table ready: {RAW_TABLE}")
    except SQLAlchemyError as e:
        print(f"Raw table create failed: {e}")
        raise


def insertCsvToRaw(csvPath: Path, chunkSize: int = 50000) -> None:
    engine = get_postgres_engine()

    keepCols = [
        "ident", "type", "name", "latitude_deg", "longitude_deg", "elevation_ft", "iso_country", "iso_region", 
        "municipality","gps_code", "iata_code",
    ]

    total = 0
    for chunkNo, chunk in enumerate(pd.read_csv(csvPath, chunksize=chunkSize, low_memory=False), start=1):
        # Just keep the useful columns
        chunk = chunk[[c for c in keepCols if c in chunk.columns]].copy()

        # Quick cleanup for joins work
        chunk["iata_code"] = chunk["iata_code"].astype("string").str.upper().str.strip()
        chunk["iso_country"] = chunk["iso_country"].astype("string").str.upper().str.strip()
        chunk["iso_region"] = chunk["iso_region"].astype("string").str.strip()

        chunk.to_sql(RAW_TABLE, engine, if_exists="append", index=False, method="multi")
        total += len(chunk)
        print(f"{len(chunk)} rows inserted (chunk {chunkNo}), total={total}")

    print(f"Raw insert completed. Total rows: {total}")

def createCleanTable(dropTable: bool = True) -> None:
    engine = get_postgres_engine()
    ddl = []
    if dropTable:
        ddl.append(f"DROP TABLE IF EXISTS {CLEAN_TABLE};")

    ddl.append(
        f"""
        CREATE TABLE IF NOT EXISTS {CLEAN_TABLE} (
            airport_key      BIGSERIAL PRIMARY KEY,
            iata_code        CHAR(3) UNIQUE,
            airport_name     TEXT,
            airport_type     TEXT,
            city             TEXT,
            region_code      TEXT,
            country_code     CHAR(2),
            latitude         DOUBLE PRECISION,
            longitude        DOUBLE PRECISION,
            elevation_ft     DOUBLE PRECISION
        );
        """
    )

    try:
        with engine.begin() as conn:
            for q in ddl:
                conn.execute(text(q))

            # indexes for optimizing data performance
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_iata ON {CLEAN_TABLE}(iata_code);"))
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_country ON {CLEAN_TABLE}(country_code);"))
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{CLEAN_TABLE}_region ON {CLEAN_TABLE}(region_code);"))

        print(f"Clean table ready: {CLEAN_TABLE}")
    except SQLAlchemyError as e:
        print(f"Clean table create failed: {e}")
        raise


def cleanRawToClean() -> None:
    # keep only 1 best record per IATA code to join on dataset 1 flights
    engine = get_postgres_engine()

    sql = f"""
        WITH ranked AS (
            SELECT
                UPPER(TRIM(iata_code)) AS iata_code,
                name AS airport_name,
                type AS airport_type,
                municipality AS city,
                iso_region AS region_code,
                iso_country AS country_code,
                latitude_deg AS latitude,
                longitude_deg AS longitude,
                elevation_ft AS elevation_ft,

                ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(iata_code))
                    ORDER BY
                        CASE
                            WHEN type = 'large_airport' THEN 1
                            WHEN type = 'medium_airport' THEN 2
                            WHEN type = 'small_airport' THEN 3
                            ELSE 9
                        END,
                        CASE
                            WHEN latitude_deg IS NOT NULL AND longitude_deg IS NOT NULL THEN 0
                            ELSE 1
                        END,
                        name
                ) AS pick_one
            FROM {RAW_TABLE}
            WHERE iata_code IS NOT NULL
              AND TRIM(iata_code) <> '')

        INSERT INTO {CLEAN_TABLE} (
            iata_code, airport_name, airport_type,
            city, region_code, country_code,
            latitude, longitude, elevation_ft)

        SELECT
            iata_code, airport_name, airport_type,
            city, region_code, country_code,
            latitude, longitude, elevation_ft
        FROM ranked
        WHERE pick_one = 1
        ON CONFLICT (iata_code) DO NOTHING;
    """

    try:
        with engine.begin() as conn:
            conn.execute(text(sql))
        print(f"Clean insert done (unique IATA): {CLEAN_TABLE}")
    except SQLAlchemyError as e:
        print(f"Clean insert failed: {e}")
        raise


def finalDataset3Run(chunkSize: int = 50000) -> None:
    csvPath = getCsvPath()
    createRawTable(dropTable=True)
    insertCsvToRaw(csvPath, chunkSize=chunkSize)
    createCleanTable(dropTable=True)
    cleanRawToClean()
    print("Dataset 3 load and clean completed.")

if __name__ == "__main__":
    finalDataset3Run(chunkSize=50000)