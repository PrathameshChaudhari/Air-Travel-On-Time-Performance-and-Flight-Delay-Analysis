import math
import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import text

from db.postgres_connection import get_postgres_engine

D1_TABLE = "flights_clean_d1"
D2_TABLE = "d2_rdu_weather_daily"
D3_TABLE = "airports_clean_d3"
COMBINED_TABLE = "air_travel_combined_datasets_table"

# quick check table exists or not
def table_exists(table_name: str) -> bool:
    eng = get_postgres_engine()
    q = text(""" SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t); """)
    with eng.connect() as conn:
        return bool(conn.execute(q, {"t": table_name}).scalar())


def read_sql_df(sqlText: str, params=None) -> pd.DataFrame:
    eng = get_postgres_engine()
    with eng.connect() as conn:
        return pd.read_sql(text(sqlText), conn, params=params or {})
    
def whitePlot(fig):
    fig.update_layout(template="plotly_white")
    return fig

def run_all_etl():
    # runs your existing ETL files
    from etl.dataset1_etl import finalDataset1Run
    from etl.dataset2_etl import finalDataset2Run
    from etl.dataset3_etl import finalDataset3Run

    st.info("Running D1...")
    finalDataset1Run()
    st.success("D1 done")

    st.info("Running D2...")
    finalDataset2Run()
    st.success("D2 done")

    st.info("Running D3...")
    finalDataset3Run(chunkSize=50000)
    st.success("D3 done")


def build_combined_table():
    # basic validation so we don’t build from missing tables
    missing = [t for t in [D1_TABLE, D2_TABLE, D3_TABLE] if not table_exists(t)]
    if missing:
        raise RuntimeError(f"Missing table(s) in Postgres: {missing}")

    eng = get_postgres_engine()

    ddl = f"""
    DROP TABLE IF EXISTS {COMBINED_TABLE};

    CREATE TABLE {COMBINED_TABLE} AS
    SELECT
        f.flight_date,
        f.year,
        f.month,
        f.day_of_week,
        f.carrier,
        f.flight_number,
        f.origin,
        f.dest,
        f.dep_delay_new AS dep_delay_minutes,
        f.arr_delay_new AS arr_delay_minutes,
        f.is_delayed,
        ao.airport_name  AS origin_airport_name,
        ao.city          AS origin_city,
        ao.country_code  AS origin_country,
        ao.latitude      AS origin_lat,
        ao.longitude     AS origin_lon,
        ad.airport_name  AS dest_airport_name,
        ad.city          AS dest_city,
        ad.country_code  AS dest_country,
        ad.latitude      AS dest_lat,
        ad.longitude     AS dest_lon,
        w.tmin_c,
        w.tmax_c,
        w.tavg_c,
        w.prcp_mm,
        w.awnd_ms,
        CASE WHEN f.origin='RDU' OR f.dest='RDU' THEN TRUE ELSE FALSE END AS is_rdu_related,
        (f.origin || '-' || f.dest) AS route

    FROM {D1_TABLE} f
    LEFT JOIN {D3_TABLE} ao ON ao.iata_code = f.origin
    LEFT JOIN {D3_TABLE} ad ON ad.iata_code = f.dest
    LEFT JOIN {D2_TABLE} w  ON w.obs_date = f.flight_date;
    """

    idx = f"""
    CREATE INDEX IF NOT EXISTS idx_{COMBINED_TABLE}_date    ON {COMBINED_TABLE}(flight_date);
    CREATE INDEX IF NOT EXISTS idx_{COMBINED_TABLE}_month   ON {COMBINED_TABLE}(month);
    CREATE INDEX IF NOT EXISTS idx_{COMBINED_TABLE}_carrier ON {COMBINED_TABLE}(carrier);
    """

    with eng.begin() as conn:
        # run ddl
        for stmt in ddl.split(";"):
            s = stmt.strip()
            if s:
                conn.execute(text(s + ";"))
        # add indexes
        for stmt in idx.split(";"):
            s = stmt.strip()
            if s:
                conn.execute(text(s + ";"))
        rows = conn.execute(text(f"SELECT COUNT(*) FROM {COMBINED_TABLE};")).scalar()
    return int(rows or 0)

def haversineKm(lat1, lon1, lat2, lon2):
    # simple distance estimate
    try:
        r = 6371.0
        p1 = math.radians(float(lat1))
        p2 = math.radians(float(lat2))
        dlat = math.radians(float(lat2) - float(lat1))
        dlon = math.radians(float(lon2) - float(lon1))

        a = (math.sin(dlat / 2) ** 2) + math.cos(p1) * math.cos(p2) * (math.sin(dlon / 2) ** 2)
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        return r * c
    except Exception:
        return None

@st.cache_data(ttl=60)
def load_filter_options():
    if not table_exists(COMBINED_TABLE):
        return [], []

    m = read_sql_df(f"SELECT DISTINCT month FROM {COMBINED_TABLE} ORDER BY month;")
    c = read_sql_df(f"SELECT DISTINCT carrier FROM {COMBINED_TABLE} ORDER BY carrier;")

    months = [int(x) for x in m["month"].dropna().tolist() if str(x).isdigit()]
    carriers = [str(x) for x in c["carrier"].dropna().tolist() if str(x).strip()]
    return months, carriers

def load_combined_df(monthSel, carrierSel, rduOnly, rowLimit):
    base = f"""
        SELECT
            flight_date, month, day_of_week, carrier, origin, dest,
            arr_delay_minutes, dep_delay_minutes, is_delayed,
            prcp_mm, tavg_c, awnd_ms,
            origin_lat, origin_lon, dest_lat, dest_lon,
            origin_country, route, is_rdu_related
        FROM {COMBINED_TABLE}
        WHERE 1=1
    """

    params = {"lim": int(rowLimit)}
    whereParts = []

    # months filter
    if monthSel:
        keys = []
        for i, m in enumerate(monthSel):
            k = f"m{i}"
            params[k] = int(m)
            keys.append(f":{k}")
        whereParts.append(f"AND month IN ({', '.join(keys)})")

    # carrier filter
    if carrierSel:
        keys = []
        for i, c in enumerate(carrierSel):
            k = f"c{i}"
            params[k] = str(c)
            keys.append(f":{k}")
        whereParts.append(f"AND carrier IN ({', '.join(keys)})")

    # RDU only
    if rduOnly:
        whereParts.append("AND is_rdu_related = TRUE")

    q = base + "\n".join(whereParts) + "\nORDER BY flight_date\nLIMIT :lim"
    df = read_sql_df(q, params=params)

    if df.empty:
        return df

    df["flight_date"] = pd.to_datetime(df["flight_date"], errors="coerce")

    numCols = ["arr_delay_minutes", "dep_delay_minutes", "prcp_mm", "tavg_c", "awnd_ms"]
    for col in numCols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # add route distance (uses airport lat/lon from D3 join)
    dist_list = []
    for a, b, c, d in zip(df["origin_lat"], df["origin_lon"], df["dest_lat"], df["dest_lon"]):
        dist_list.append(haversineKm(a, b, c, d))
    df["route_km"] = pd.to_numeric(dist_list, errors="coerce")

    return df


@st.cache_resource
def train_small_model(sampleRows=200000):
    from sklearn.model_selection import train_test_split
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    df = read_sql_df(f"""
        SELECT month, day_of_week, carrier, prcp_mm, tavg_c, awnd_ms,
               origin_lat, origin_lon, dest_lat, dest_lon, is_delayed
        FROM {COMBINED_TABLE}
        WHERE is_delayed IS NOT NULL
        ORDER BY flight_date
        LIMIT :n;
    """, {"n": int(sampleRows)})

    if df.empty:
        return None, None
    
    # route distance proxy
    d = []
    for a, b, c, e in zip(df["origin_lat"], df["origin_lon"], df["dest_lat"], df["dest_lon"]):
        d.append(haversineKm(a, b, c, e))
    df["route_km"] = pd.to_numeric(d, errors="coerce")

    y = df["is_delayed"].astype(int)
    X = df[["month", "day_of_week", "carrier", "prcp_mm", "tavg_c", "awnd_ms", "route_km"]].copy()

    numCols = ["month", "day_of_week", "prcp_mm", "tavg_c", "awnd_ms", "route_km"]
    catCols = ["carrier"]

    prep = ColumnTransformer(
        [
            ("num", Pipeline([("imp", SimpleImputer(strategy="median"))]), numCols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                              ("oh", OneHotEncoder(handle_unknown="ignore"))]), catCols),
        ],
        remainder="drop"
    )

    clf = Pipeline([("prep", prep), ("lr", LogisticRegression(max_iter=350))])

    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)
    clf.fit(Xtr, ytr)

    prob = clf.predict_proba(Xte)[:, 1]
    auc = roc_auc_score(yte, prob)

    return clf, float(auc)


def show_dataset1(monthSel, carrierSel):
    from dash_eda.visualizations import dataset1_viz as d1viz
    df = d1viz.loadCleanD1(limit_rows=None)
    if df.empty:
        st.info("Dataset 1 not loaded.")
        return

    if monthSel and "month" in df.columns:
        df = df[df["month"].isin(monthSel)]
    if carrierSel and "carrier" in df.columns:
        df = df[df["carrier"].isin(carrierSel)]

    st.subheader("Dataset 1 — Flights")

    figs = [
        d1viz.plotDailyDelayWithMovingAvg(df, windowDays=7),
        d1viz.plotDelayRateByHour(df),
        d1viz.plotDelayCauseBreakdownByMonth(df),
        d1viz.plotHeatmapDayVsHour(df),
        d1viz.plotTopOriginAirportsDelayRate(df, topN=12),
    ]

    for f in figs:
        st.plotly_chart(whitePlot(f), use_container_width=True)

def show_dataset2():
    from dash_eda.visualizations import dataset2_viz as d2viz

    df = d2viz.loadWeatherD2(limit_rows=None)
    if df.empty:
        st.info("Dataset 2 not loaded.")
        return

    st.subheader("Dataset 2 — Weather (NOAA)")

    figs = d2viz.getAllD2Figures(limit_rows=None) if hasattr(d2viz, "getAllD2Figures") else {}
    if not figs:
        st.info("No figures returned from dataset2_viz.")
        return

    for k in list(figs.keys())[:4]:
        st.plotly_chart(whitePlot(figs[k]), use_container_width=True)

def show_dataset3():
    from dash_eda.visualizations import dataset3_viz as d3viz

    df = d3viz.loadAirportsD3(limit_rows=None)
    if df.empty:
        st.info("Dataset 3 not loaded.")
        return

    st.subheader("Dataset 3 — Airports")

    figs = d3viz.getAllD3Figures(limit_rows=None) if hasattr(d3viz, "getAllD3Figures") else {}
    if not figs:
        st.info("No figures returned from dataset3_viz.")
        return

    for k in list(figs.keys())[:5]:
        st.plotly_chart(whitePlot(figs[k]), use_container_width=True)

# Streamlit page
st.set_page_config(page_title="Air Delay Analysis", layout="wide")
st.title("Air Travel Delay Analysis")

with st.sidebar:
    st.header("Run steps")

    run_pipeline = st.button(
        "Run ETL + Build Combined",
        help="Runs ETL for all 3 datasets, then creates the combined table for the dashboard."
    )

    rebuild_only = st.button(
        "Build Combined Only",
        help="If ETL tables already exist, this rebuilds only the combined table."
    )

    st.divider()
    st.header("Filters")

    monthsList, carrierList = load_filter_options()
    monthSel = st.multiselect(
        "Month",
        monthsList,
        default=monthsList,
        help="Pick months to compare. Example: Jan vs Feb delay change."
    )

    carrierSel = st.multiselect(
        "Carrier",
        carrierList,
        default=carrierList[:6] if carrierList else [],
        help="Compare airlines side-by-side (delay rate / trend)."
    )

    rduOnly = st.checkbox(
        "Only RDU flights",
        value=False,
        help="Useful because NOAA weather is based on RDU station."
    )

    rowLimit = st.slider(
        "Row limit",
        100000, 450000, step=50000,
        help="Lower this if dashboard gets slow."
    )

if run_pipeline:
    try:
        run_all_etl()
        rows = build_combined_table()
        st.success(f"Combined table created: {rows} rows")
        load_filter_options.clear()
    except Exception as e:
        st.error(f"Pipeline failed: {e}")

if rebuild_only:
    try:
        rows = build_combined_table()
        st.success(f"Combined table rebuilt: {rows} rows")
        load_filter_options.clear()
    except Exception as e:
        st.error(f"Build failed: {e}")

st.markdown("## Combined Insights of All Datasets")

if not table_exists(COMBINED_TABLE):
    st.warning(f"Table `{COMBINED_TABLE}` not found.")
    st.info("Use the sidebar button: **Run ETL + Build Combined**")
    st.stop()

df = load_combined_df(monthSel, carrierSel, rduOnly, rowLimit)

if df.empty:
    st.info("No data for current filters.")
else:
    # 1) delay trend
    daily = (
        df.groupby("flight_date")
        .agg(avg_delay=("arr_delay_minutes", "mean"), flights=("route", "size"))
        .reset_index()
        .sort_values("flight_date")
    )

    figA = px.line(
        daily,
        x="flight_date",
        y="avg_delay",
        title="Daily average arrival delay (avg_delay)",
        labels={"flight_date": "Date", "avg_delay": "Average delay (minutes)"},
    )
    st.plotly_chart(whitePlot(figA), use_container_width=True)

    # 2) carrier delay rate
    carr = (
        df.groupby("carrier")
        .agg(delay_rate=("is_delayed", "mean"), flights=("carrier", "size"))
        .reset_index()
        .sort_values("flights", ascending=False)
        .head(20)
    )
    carr["delay_rate_pct"] = carr["delay_rate"] * 100.0

    figB = px.bar(
        carr,
        x="carrier",
        y="delay_rate_pct",
        hover_data=["flights"],
        title="Delay rate by carrier (delay_rate_pct)",
        labels={"carrier": "Carrier", "delay_rate_pct": "Delayed flights (%)", "flights": "Flights"},
    )
    figB.update_layout(xaxis_tickangle=-35)
    st.plotly_chart(whitePlot(figB), use_container_width=True)

    # 3) rainfall vs delay (only meaningful for RDU subset)
    rdu_df = df[df["is_rdu_related"] == True].dropna(subset=["prcp_mm", "arr_delay_minutes"])
    if rdu_df.empty:
        st.info("No RDU-related rows for Rainfall vs Delay plot (try turning off filters).")
    else:
        figC = px.scatter(
            rdu_df,
            x="prcp_mm",
            y="arr_delay_minutes",
            title="RDU flights: rainfall vs arrival delay",
            labels={"prcp_mm": "Rainfall (mm)", "arr_delay_minutes": "Arrival delay (minutes)"},
        )
        st.plotly_chart(whitePlot(figC), use_container_width=True)

    # 4) delay vs distance (uses airports geo = D3)
    distDf = df.dropna(subset=["route_km", "arr_delay_minutes"])
    if not distDf.empty:
        figD = px.scatter(
            distDf,
            x="route_km",
            y="arr_delay_minutes",
            title="Route distance vs arrival delay",
            labels={"route_km": "Route distance (km)", "arr_delay_minutes": "Arrival delay (minutes)"},
        )
        st.plotly_chart(whitePlot(figD), use_container_width=True)

st.markdown("### RDU: delay distribution by rainfall bucket")

rdu_df = df[df["is_rdu_related"] == True].dropna(subset=["prcp_mm", "arr_delay_minutes"])
if rdu_df.empty:
    st.info("No RDU rows for rainfall buckets.")
else:
    buckets = pd.cut(
        rdu_df["prcp_mm"],
        bins=[-0.01, 0, 2, 10, 1000],
        labels=["No rain (0)", "Light (0–2)", "Moderate (2–10)", "Heavy (10+)"]
    )
    rdu_df = rdu_df.copy()
    rdu_df["Rain bucket"] = buckets.astype(str)

    figE = px.box(
        rdu_df,
        x="Rain bucket",
        y="arr_delay_minutes",
        title="RDU flights: delay distribution by rainfall bucket",
        labels={"arr_delay_minutes": "Arrival delay (minutes)", "Rain bucket": "Rainfall bucket"},
    )
    st.plotly_chart(whitePlot(figE), use_container_width=True)

st.markdown("### Delay vs route distance bucket")

distDf = df.dropna(subset=["route_km", "arr_delay_minutes"]).copy()
if distDf.empty:
    st.info("No rows for distance bucket plot.")
else:
    distDf["Distance bucket"] = pd.cut(
        distDf["route_km"],
        bins=[0, 300, 800, 1500, 5000],
        labels=["Short (0–300)", "Medium (300–800)", "Long (800–1500)", "Very long (1500+)"]
    ).astype(str)

    bucketStats = (
        distDf.groupby("Distance bucket")
        .agg(avg_delay=("arr_delay_minutes", "mean"), flights=("route_km", "size"))
        .reset_index()
    )

    figF = px.bar(
        bucketStats,
        x="Distance bucket",
        y="avg_delay",
        hover_data=["flights"],
        title="Average arrival delay by route distance bucket",
        labels={"avg_delay": "Average delay (minutes)", "Distance bucket": "Route distance bucket"},
    )
    st.plotly_chart(whitePlot(figF), use_container_width=True)


st.markdown("## Delay risk (small baseline model)")

mdl, aucVal = train_small_model(sampleRows=200000)
if mdl is None:
    st.info("Not enough rows to train model yet.")
else:
    st.caption(f"AUC score : {aucVal:.3f}")
    # small what-if test
    col1, col2 = st.columns([1, 2])
    with col1:
        rain = st.slider("Rainfall (mm) (prcp_mm)", 0.0, 40.0, 2.0, 0.5)
        temp = st.slider("Avg temp (°C) (tavg_c)", -10.0, 35.0, 10.0, 0.5)
        wind = st.slider("Wind (m/s) (awnd_ms)", 0.0, 20.0, 3.0, 0.5)
        routeKm = st.slider("Route distance (km) (route_km)", 50, 4500, 800, 50)

        carrierPick = st.selectbox("Carrier (carrier)", carrierSel if carrierSel else (carrierList or ["NA"]))
        monthPick = st.selectbox("Month (month)", monthSel if monthSel else (monthsList or [1]))
        dowPick = st.selectbox("Day of week (day_of_week)", [1, 2, 3, 4, 5, 6, 7])

    X = pd.DataFrame([{
        "month": int(monthPick),
        "day_of_week": int(dowPick),
        "carrier": str(carrierPick),
        "prcp_mm": float(rain),
        "tavg_c": float(temp),
        "awnd_ms": float(wind),
        "route_km": float(routeKm),
    }])

    prob = float(mdl.predict_proba(X)[0, 1])

    with col2:
        figP = px.bar(
            x=["Delay risk"],
            y=[prob * 100.0],
            title="Estimated probability of delay",
            labels={"x": "", "y": "Probability (%)"},
        )
        figP.update_yaxes(range=[0, 100])
        st.plotly_chart(whitePlot(figP), use_container_width=True)
        st.write(f"Estimated delay probability: **{prob:.2%}**")

st.markdown("## Individual Dataset Visualizations")
with st.expander("Dataset 1 charts", expanded=False):
    show_dataset1(monthSel, carrierSel)
with st.expander("Dataset 2 charts", expanded=False):
    show_dataset2()
with st.expander("Dataset 3 charts", expanded=False):
    show_dataset3()