from pathlib import Path
from typing import Optional, Dict
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from db.postgres_connection import get_postgres_engine

D3_TABLE = "airports_clean_d3"

def getRowCount(tableName: str) -> int:
    engine = get_postgres_engine()
    try:
        with engine.connect() as conn:
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM {tableName};")).scalar()
        return int(cnt or 0)
    except SQLAlchemyError as e:
        print(f"Row count failed for {tableName}: {e}")
        return 0


def loadAirportsD3(limit_rows: Optional[int] = None) -> pd.DataFrame:
    engine = get_postgres_engine()

    sql = f"""
        SELECT
            iata_code, airport_name, airport_type,
            city, region_code, country_code,
            latitude, longitude, elevation_ft
        FROM {D3_TABLE}
        ORDER BY country_code, region_code, iata_code
    """

    params = {}
    if limit_rows is not None:
        sql += " LIMIT :limit_rows"
        params["limit_rows"] = limit_rows

    try:
        with engine.connect() as conn:
            df = pd.read_sql(text(sql), conn, params=params)
    except SQLAlchemyError as e:
        print(f"Read failed for {D3_TABLE}: {e}")
        raise

    # basic types for plotting
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df["elevation_ft"] = pd.to_numeric(df["elevation_ft"], errors="coerce")
    df["Airport type (airport_type)"] = df["airport_type"].fillna("Unknown")
    df["Country (country_code)"] = df["country_code"].fillna("??")
    df["Region (region_code)"] = df["region_code"].fillna("Unknown")
    df["Airport name (airport_name)"] = df["airport_name"].fillna("Airport")
    df["IATA code (iata_code)"] = df["iata_code"].fillna("")

    return df

def plotIndicatorSummary(df: pd.DataFrame):
    totalAirports = len(df)
    countries = df["Country (country_code)"].nunique()

    fig = go.Figure()
    fig.add_trace(
        go.Indicator(
            mode="number",
            value=totalAirports,
            title={"text": "Airports with IATA codes (count)"},
        )
    )
    fig.add_trace(
        go.Indicator(
            mode="number",
            value=countries,
            title={"text": "Countries covered (unique)"},
            domain={"x": [0.55, 1], "y": [0, 1]},
        )
    )
    fig.update_layout(title="Dataset 3 EDA")
    return fig


def plotAirportsTreemap(df: pd.DataFrame, topCountries: int = 25):
    # Treemap to show composition (country share)
    counts = (
        df.groupby("Country (country_code)")
        .size()
        .reset_index(name="Airports (count)")
        .sort_values("Airports (count)", ascending=False)
        .head(topCountries)
    )

    fig = px.treemap(
        counts,
        path=["Country (country_code)"],
        values="Airports (count)",
        title=f"Airports by Country (Top {topCountries})",
        labels={"Country (country_code)": "Country", "Airports (count)": "Airports"},
    )
    return fig


def plotSunburstCountryType(df: pd.DataFrame, topCountries: int = 15):
    # Sunburst - drill-down view (country -> type)
    countryCounts = (
        df.groupby("Country (country_code)")
        .size()
        .reset_index(name="Airports (count)")
        .sort_values("Airports (count)", ascending=False)
        .head(topCountries)
    )

    keep = df[df["Country (country_code)"].isin(countryCounts["Country (country_code)"])].copy()

    grouped = (
        keep.groupby(["Country (country_code)", "Airport type (airport_type)"])
        .size()
        .reset_index(name="Airports (count)")
    )

    fig = px.sunburst(
        grouped,
        path=["Country (country_code)", "Airport type (airport_type)"],
        values="Airports (count)",
        title=f"Airport Composition (Top {topCountries} Countries)",
        labels={
            "Country (country_code)": "Country",
            "Airport type (airport_type)": "Airport type",
            "Airports (count)": "Airports",
        },
    )
    return fig


def plotElevationBoxByType(df: pd.DataFrame):
    # Box plot for a strong statistical view (spread + outliers)
    tmp = df.dropna(subset=["elevation_ft"]).copy()
    tmp["Elevation (ft) (elevation_ft)"] = tmp["elevation_ft"]

    fig = px.box(
        tmp,
        x="Airport type (airport_type)",
        y="Elevation (ft) (elevation_ft)",
        title="Elevation Distribution by Airport Type",
        labels={
            "Airport type (airport_type)": "Airport type",
            "Elevation (ft) (elevation_ft)": "Elevation (feet)",
        },
    )
    fig.update_layout(xaxis_tickangle=-25)
    return fig


def plotAirportGeoMap(df: pd.DataFrame):
    # Geo route map
    tmp = df.dropna(subset=["latitude", "longitude"]).copy()

    fig = px.scatter_geo(
        tmp,
        lat="latitude",
        lon="longitude",
        color="Airport type (airport_type)",
        hover_name="Airport name (airport_name)",
        hover_data={
            "IATA code (iata_code)": True,
            "Country (country_code)": True,
            "city": True,
            "Region (region_code)": True,
        },
        title="Airport Locations (Interactive Map)",
    )
    return fig

def getAllD3Figures(limit_rows: Optional[int] = None) -> Dict[str, object]:
    df = loadAirportsD3(limit_rows=limit_rows)

    return {
        "Coverage snapshot": plotIndicatorSummary(df),
        "Treemap by country": plotAirportsTreemap(df, topCountries=25),
        "Sunburst country -> type": plotSunburstCountryType(df, topCountries=15),
        "Elevation by type (box)": plotElevationBoxByType(df),
        "Airport geo map": plotAirportGeoMap(df),
    }

def savePlots(limit_rows: Optional[int] = None):
    baseDir = Path(__file__).resolve().parents[2]
    outDir = baseDir / "dash_eda" / "assets" / "dataset_3_eda"
    outDir.mkdir(parents=True, exist_ok=True)

    if limit_rows is None:
        limit_rows = getRowCount(D3_TABLE)
        print(f"Auto rows for {D3_TABLE}: {limit_rows}")

    figs = getAllD3Figures(limit_rows=limit_rows)

    for title, fig in figs.items():
        fileName = (
            title.lower()
            .replace(" ", "_")
            .replace("/", "_")
            .replace("->", "to")
        )
        htmlPath = outDir / f"{fileName}.html"
        fig.write_html(str(htmlPath))
        print(f"Saved HTML: {htmlPath}")

if __name__ == "__main__":
    print("Generating Dataset 3 EDA.")
    savePlots(limit_rows=None)
    print("Completed.")