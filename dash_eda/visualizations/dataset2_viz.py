from pathlib import Path
from typing import Optional, Dict
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from db.postgres_connection import get_postgres_engine

D2_TABLE = "d2_rdu_weather_daily"

def getRowCount(tableName: str) -> int:
    engine = get_postgres_engine()
    try:
        with engine.connect() as conn:
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM {tableName};")).scalar()
        return int(cnt or 0)
    except SQLAlchemyError as e:
        print(f"Row count failed for {tableName}: {e}")
        return 0


def loadWeatherD2(limit_rows: Optional[int] = None) -> pd.DataFrame:
    engine = get_postgres_engine()

    sql = f"""
        SELECT
            obs_date,
            tmax_c, tmin_c, tavg_c,
            prcp_mm, awnd_ms
        FROM {D2_TABLE}
        ORDER BY obs_date
    """

    params = {}
    if limit_rows is not None:
        sql += " LIMIT :limit_rows"
        params["limit_rows"] = limit_rows

    try:
        with engine.connect() as conn:
            df = pd.read_sql(text(sql), conn, params=params)
    except SQLAlchemyError as e:
        print(f"Failed reading {D2_TABLE}: {e}")
        raise

    df["obs_date"] = pd.to_datetime(df["obs_date"], errors="coerce")
    df = df.dropna(subset=["obs_date"]).sort_values("obs_date").reset_index(drop=True)

    df["prcp_mm"] = pd.to_numeric(df["prcp_mm"], errors="coerce").fillna(0)
    df["awnd_ms"] = pd.to_numeric(df["awnd_ms"], errors="coerce")

    tmax = pd.to_numeric(df["tmax_c"], errors="coerce")
    tmin = pd.to_numeric(df["tmin_c"], errors="coerce")
    df["temp_range_c"] = (tmax - tmin).round(2)

    df["month_num"] = df["obs_date"].dt.month
    df["month_name"] = df["obs_date"].dt.strftime("%b")
    df["rain_day"] = df["prcp_mm"] > 0

    return df

def plotTempTrend(df: pd.DataFrame, windowDays: int = 7):
    tmp = df[["obs_date", "tavg_c"]].copy()
    tmp["tavg_c"] = pd.to_numeric(tmp["tavg_c"], errors="coerce")
    tmp["ma_tavg"] = tmp["tavg_c"].rolling(windowDays, min_periods=2).mean()

    tmp["Daily average temperature (tavg_c)"] = tmp["tavg_c"]
    tmp[f"Moving average ({windowDays}d) (ma_tavg)"] = tmp["ma_tavg"]

    fig = px.line(
        tmp,
        x="obs_date",
        y=["Daily average temperature (tavg_c)", f"Moving average ({windowDays}d) (ma_tavg)"],
        title="RDU Temperature Trend: Daily Avg vs Moving Average",
        labels={
            "obs_date": "Date",
            "value": "Temperature (°C)",
            "variable": "",
        },
    )
    fig.update_traces(hovertemplate="Date=%{x}<br>Temp=%{y:.2f} °C")
    return fig


def plotMonthlyRainAndDays(df: pd.DataFrame):
    tmp = df.copy()

    monthly = (
        tmp.groupby(["month_num", "month_name"])
        .agg(
            total_rain_mm=("prcp_mm", "sum"),
            rainy_days=("rain_day", "sum"),
            days=("rain_day", "size"),
        )
        .reset_index()
        .sort_values("month_num")
    )

    monthly["Rainy days (%)"] = (monthly["rainy_days"] / monthly["days"] * 100).round(1)
    monthly["Total precipitation (mm) (total_rain_mm)"] = monthly["total_rain_mm"]

    fig = px.bar(
        monthly,
        x="month_name",
        y="Total precipitation (mm) (total_rain_mm)",
        title="Monthly Rainfall Summary (RDU) - 2023",
        labels={
            "month_name": "Month",
            "Total precipitation (mm) (total_rain_mm)": "Total precipitation (mm)",
        },
        hover_data={
            "rainy_days": True,
            "Rainy days (%)": True,
            "days": True,
            "month_num": False,
            "total_rain_mm": False,
        },
    )
    return fig


def plotTempRangeHist(df: pd.DataFrame):
    tmp = df.copy()
    tmp["Daily temperature range (°C) (temp_range_c)"] = tmp["temp_range_c"]

    fig = px.histogram(
        tmp,
        x="Daily temperature range (°C) (temp_range_c)",
        nbins=30,
        title="Distribution of Daily Temperature Range (RDU)",
        labels={
            "Daily temperature range (°C) (temp_range_c)": "Daily temperature range (°C)",
            "count": "Number of days",
        },
    )
    return fig


def plotWeatherCorrelation(df: pd.DataFrame):
    # Correlation heatmap with readable feature names + original column in brackets
    baseCols = ["tmax_c", "tmin_c", "tavg_c", "prcp_mm", "awnd_ms", "temp_range_c"]
    tmp = df[baseCols].apply(pd.to_numeric, errors="coerce")

    corr = tmp.corr(numeric_only=True).round(2)

    rename = {
        "tmax_c": "Max temp (°C) (tmax_c)",
        "tmin_c": "Min temp (°C) (tmin_c)",
        "tavg_c": "Avg temp (°C) (tavg_c)",
        "prcp_mm": "Precipitation (mm) (prcp_mm)",
        "awnd_ms": "Wind speed (m/s) (awnd_ms)",
        "temp_range_c": "Temp range (°C) (temp_range_c)",
    }
    corr.index = [rename.get(x, x) for x in corr.index]
    corr.columns = [rename.get(x, x) for x in corr.columns]

    fig = px.imshow(
        corr,
        title="Weather Feature Correlation (RDU)",
        labels={"x": "Weather feature", "y": "Weather feature", "color": "Correlation"},
        text_auto=True,
    )
    return fig

def getAllD2Figures(limit_rows: Optional[int] = None) -> Dict[str, object]:
    df = loadWeatherD2(limit_rows=limit_rows)

    return {
        "Temperature trend (daily + moving average)": plotTempTrend(df, windowDays=7),
        "Monthly rainfall summary": plotMonthlyRainAndDays(df),
        "Temperature range distribution": plotTempRangeHist(df),
        "Weather correlation heatmap": plotWeatherCorrelation(df),
    }


def savePlots(limit_rows: Optional[int] = None):
    # Save HTML
    baseDir = Path(__file__).resolve().parents[2]
    outDir = baseDir / "dash_eda" / "assets" / "dataset_2_eda"
    outDir.mkdir(parents=True, exist_ok=True)

    if limit_rows is None:
        limit_rows = getRowCount(D2_TABLE)
        print(f"Auto rows for {D2_TABLE}: {limit_rows}")

    figs = getAllD2Figures(limit_rows=limit_rows)

    for cleanName, fig in figs.items():
        fileName = cleanName.lower().replace(" ", "_").replace("+", "plus").replace("/", "_")
        htmlPath = outDir / f"{fileName}.html"
        fig.write_html(str(htmlPath))
        print(f"Saved HTML: {htmlPath}")

if __name__ == "__main__":
    print("Generating Dataset 2 EDA plots.")
    savePlots(limit_rows=None)
    print("Done.")