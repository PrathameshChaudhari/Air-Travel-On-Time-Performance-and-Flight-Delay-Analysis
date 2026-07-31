from pathlib import Path
from typing import Optional
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from db.postgres_connection import get_postgres_engine

CLEAN_TABLE = "flights_clean_d1"

def loadCleanD1(limit_rows: Optional[int] = None, rerun_pipeline: bool = False) -> pd.DataFrame:
    # Load Dataset 1 (clean table) from Postgres
    if rerun_pipeline:
        from etl.dataset1_etl import finalDataset1Run
        finalDataset1Run()

    engine = get_postgres_engine()
    sql = f"SELECT * FROM {CLEAN_TABLE} ORDER BY flight_date"
    params = {}

    if limit_rows is not None:
        sql += " LIMIT :limit_rows"
        params["limit_rows"] = limit_rows

    try:
        with engine.connect() as conn:
            df = pd.read_sql(text(sql), conn, params=params)
        print(f"Loaded {len(df)} rows from {CLEAN_TABLE}")
        return df
    except SQLAlchemyError as e:
        print(f"Error reading {CLEAN_TABLE}: {e}")
        raise

def _add_dep_hour(df: pd.DataFrame) -> pd.DataFrame:
    # Convert CRS_DEP_TIME to hour 0..23
    if "crs_dep_time" not in df.columns:
        return df

    tmp = df.copy()
    t = pd.to_numeric(tmp["crs_dep_time"], errors="coerce")
    h = (t // 100).clip(lower=0, upper=23)
    tmp["dep_hour"] = h.round().astype("Int64")
    return tmp

def plotDailyDelayWithMovingAvg(df: pd.DataFrame, windowDays: int = 7):
    # Daily avg arrival delay + rolling average (trend smoothing)
    need = {"flight_date", "arr_delay"}
    if not need.issubset(df.columns):
        raise ValueError(f"Need columns: {need}")

    daily = (
        df.groupby("flight_date")
        .agg(avg_arr_delay=("arr_delay", "mean"), flights=("arr_delay", "size"))
        .reset_index()
        .sort_values("flight_date")
    )

    daily["ma_delay"] = daily["avg_arr_delay"].rolling(window=windowDays, min_periods=2).mean()

    fig = px.line(
        daily,
        x="flight_date",
        y=["avg_arr_delay", "ma_delay"],
        title=f"Daily Avg Arrival Delay + {windowDays}-Day Moving Average",
        labels={"flight_date": "Date", "value": "Delay (minutes)", "variable": ""},
    )
    fig.update_traces(hovertemplate="Date=%{x}<br>Delay=%{y:.2f} min")
    return fig

def plotDelayRateByHour(df: pd.DataFrame):
    # Delay rate (%) by departure hour
    if "is_delayed" not in df.columns:
        raise ValueError("Column 'is_delayed' not found")

    df2 = _add_dep_hour(df)
    if "dep_hour" not in df2.columns:
        raise ValueError("dep_hour not available (check crs_dep_time exists)")

    hourStats = (
        df2.dropna(subset=["dep_hour"])
        .groupby("dep_hour")
        .agg(
            delay_rate=("is_delayed", "mean"),
            flights=("is_delayed", "size"),
        )
        .reset_index()
        .sort_values("dep_hour")
    )

    hourStats["delay_rate_pct"] = hourStats["delay_rate"] * 100.0

    fig = px.line(
        hourStats,
        x="dep_hour",
        y="delay_rate_pct",
        markers=True,
        title="Delay Rate by Departure Hour",
        labels={"dep_hour": "Departure hour (scheduled)", "delay_rate_pct": "Delayed flights (%)"},
    )
    fig.update_traces(hovertemplate="Hour=%{x}<br>Delay rate=%{y:.2f}%")
    return fig

def plotDelayCauseBreakdownByMonth(df: pd.DataFrame):
    # avg delay minutes from each cause by month
    causeCols = ["carrier_delay", "weather_delay", "nas_delay", "security_delay", "late_aircraft_delay"]
    missing = [c for c in causeCols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing delay-cause cols: {missing}")
    if "month" not in df.columns:
        raise ValueError("Missing 'month' column")

    tmp = df.copy()
    for c in causeCols:
        tmp[c] = pd.to_numeric(tmp[c], errors="coerce").fillna(0)

    monthly = tmp.groupby("month")[causeCols].mean().reset_index().sort_values("month")

    melted = monthly.melt(id_vars=["month"], value_vars=causeCols, var_name="cause", value_name="avg_minutes")
    melted["cause"] = melted["cause"].str.replace("_", " ").str.title()

    fig = px.bar(
        melted,
        x="month",
        y="avg_minutes",
        color="cause",
        title="Average Delay Cause Minutes by Month",
        labels={"month": "Month", "avg_minutes": "Average minutes"},
    )
    return fig


def plotHeatmapDayVsHour(df: pd.DataFrame):
    # Heatmap: day_of_week x dep_hour using delay rate
    need = {"day_of_week", "is_delayed"}
    if not need.issubset(df.columns):
        raise ValueError(f"Need columns: {need}")

    df2 = _add_dep_hour(df)
    if "dep_hour" not in df2.columns:
        raise ValueError("dep_hour not available (check crs_dep_time exists)")

    heat = (
        df2.dropna(subset=["dep_hour", "day_of_week"])
        .groupby(["day_of_week", "dep_hour"])
        .agg(delay_rate=("is_delayed", "mean"), flights=("is_delayed", "size"))
        .reset_index()
    )

    heat["delay_rate_pct"] = heat["delay_rate"] * 100.0

    pivot = heat.pivot(index="day_of_week", columns="dep_hour", values="delay_rate_pct").sort_index()
    fig = px.imshow(
        pivot,
        text_auto=False,
        title="Delay Rate Heatmap: Day of Week vs Departure Hour",
        labels={"x": "Departure hour", "y": "Day of week", "color": "Delayed (%)"},
    )
    return fig

def plotTopOriginAirportsDelayRate(df: pd.DataFrame, topN: int = 15):
    # Top origin airports by volume with delay rate comparison
    need = {"origin", "is_delayed", "arr_delay"}
    if not need.issubset(df.columns):
        raise ValueError(f"Need columns: {need}")

    stats = (
        df.groupby("origin")
        .agg(
            flights=("origin", "size"),
            delay_rate=("is_delayed", "mean"),
            avg_arr_delay=("arr_delay", "mean"),
        )
        .reset_index()
    )

    top = stats.sort_values("flights", ascending=False).head(topN).copy()
    top["delay_rate_pct"] = top["delay_rate"] * 100.0
    top = top.sort_values("delay_rate_pct", ascending=False)

    fig = px.bar(
        top,
        x="origin",
        y="delay_rate_pct",
        hover_data=["flights", "avg_arr_delay"],
        title=f"Top {topN} Origin Airports: Delay Rate (%)",
        labels={"origin": "Origin airport", "delay_rate_pct": "Delayed flights (%)"},
    )
    fig.update_layout(xaxis_tickangle=-45)
    return fig

def getTableRowCount(tableName: str) -> int:
    # Fetch total rows from a Postgres table
    engine = get_postgres_engine()
    sql = text(f"SELECT COUNT(*) FROM {tableName};")

    try:
        with engine.connect() as conn:
            cnt = conn.execute(sql).scalar()
        return int(cnt or 0)
    except SQLAlchemyError as e:
        print(f"Error getting row count for {tableName}: {e}")
        return 0

def savePlots(limit_rows: Optional[int] = None, save_html: bool = True):
    # Save plots for report (PNG later). HTML is optional for quick checking.
    baseDir = Path(__file__).resolve().parents[2]
    outDir = baseDir / "dash_eda" / "assets" / "dataset_1_eda"
    outDir.mkdir(parents=True, exist_ok=True)

    if limit_rows is None:
        limit_rows = getTableRowCount(CLEAN_TABLE)
        print(f"Auto-detected {limit_rows} rows in {CLEAN_TABLE}")

    df = loadCleanD1(limit_rows=limit_rows, rerun_pipeline=False)

    figs = {
        "d1_daily_delay_with_moving_avg": plotDailyDelayWithMovingAvg(df, windowDays=7),
        "d1_delay_rate_by_hour": plotDelayRateByHour(df),
        "d1_delay_cause_breakdown_by_month": plotDelayCauseBreakdownByMonth(df),
        "d1_heatmap_day_vs_hour": plotHeatmapDayVsHour(df),
        "d1_top_origin_airports_delay_rate": plotTopOriginAirportsDelayRate(df, topN=15),
    }

    for name, fig in figs.items():
        if save_html:
            htmlPath = outDir / f"{name}.html"
            fig.write_html(str(htmlPath))
            print(f"Saved Visualization : {htmlPath}")

def getAllD1Figures(limit_rows: Optional[int] = None):
    # For Dash later: load once and return figures in a dict
    df = loadCleanD1(limit_rows=limit_rows, rerun_pipeline=False)

    figs = {
        "daily_moving_avg": plotDailyDelayWithMovingAvg(df, windowDays=7),
        "delay_rate_by_hour": plotDelayRateByHour(df),
        "cause_breakdown_month": plotDelayCauseBreakdownByMonth(df),
        "heatmap_day_hour": plotHeatmapDayVsHour(df),
        "top_origin_delay_rate": plotTopOriginAirportsDelayRate(df, topN=15),
    }
    return figs

if __name__ == "__main__":
    print("Generating Dataset 1 EDA plots.")
    savePlots(limit_rows=None)
    print("Analysis Completed.")