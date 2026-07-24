"""Streamlit dashboard for water reservoir monitoring.

Shows distance (water level) chart with turbidity overlay,
status cards, time range selector, and auto-refresh toggle.
"""

from datetime import datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

import influx


TIME_RANGES = {"1m": 1/60, "5m": 5/60, "15m": 15/60, "30m": 30/60, "1h": 1, "6h": 6, "24h": 24, "7d": 168}
REFRESH_INTERVALS = [5, 15, 30, 60, 120]


@st.cache_data(ttl=60)
def cached_query(time_range_hours: int):
    """Cached query wrapper for Streamlit."""
    config = influx.InfluxDBConfig.from_env()
    return influx.query_data(config, time_range_hours)


@st.cache_data(ttl=60)
def cached_latest(time_range_hours: int):
    """Cached latest values wrapper for Streamlit."""
    config = influx.InfluxDBConfig.from_env()
    return influx.get_latest_values(config, time_range_hours)


def build_chart(df):
    """Build Altair layered chart: line + colored scatter."""
    if df.empty:
        return None

    chart_df = df.copy()
    # Convert UTC to local time; Altair doesn't handle timezone-aware datetimes well
    if "_time" in chart_df.columns:
        offset = datetime.now().astimezone().utcoffset()
        if offset.total_seconds() != 0:
            chart_df["_time"] = chart_df["_time"] + pd.Timedelta(seconds=offset.total_seconds())
        chart_df["_time"] = chart_df["_time"].dt.tz_localize(None)

    # Line layer: distance over time (only rows where distance exists)
    line_df = chart_df.dropna(subset=["distance_cm"]).copy()

    line = alt.Chart(line_df).mark_line(interpolate="monotone", strokeWidth=2).encode(
        x=alt.X("_time:T", title="Time"),
        y=alt.Y("distance_cm:Q", title="Distance (cm)"),
    )

    # Scatter layer: turbidity overlay
    scatter_df = chart_df.dropna(subset=["turbidity_state"]).copy()
    scatter_df["turb_label"] = scatter_df["turbidity_state"].apply(influx.turbidity_label)

    scatter = alt.Chart(scatter_df).mark_point(size=80, filled=True).encode(
        x=alt.X("_time:T", title="Time"),
        y=alt.Y("distance_cm:Q"),
        color=alt.Color(
            "turbidity_state:Q",
            scale=alt.Scale(domain=[0, 1], range=["#22c55e", "#ef4444"]),
            legend=None,
            title=None,
        ),
        tooltip=["_time:T", "distance_cm:Q", "turb_label:N"],
    )

    chart = (line + scatter).properties(
        width=700,
        height=400,
    )
    return chart


def main():
    st.set_page_config(page_title="Reservoir Monitor", layout="wide")
    st.title("Water Reservoir Dashboard")

    # --- Controls row ---
    if "refresh_time" not in st.session_state:
        st.session_state.refresh_time = datetime.now()

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        time_range = st.radio(
            "Time Range",
            options=list(TIME_RANGES.keys()),
            horizontal=True,
            label_visibility="collapsed",
        )
    with col2:
        auto_refresh = st.toggle("Auto-refresh", value=False)
    with col3:
        if auto_refresh:
            if "refresh_interval" not in st.session_state:
                st.session_state.refresh_interval = 30
            interval = st.selectbox(
                "Interval",
                options=REFRESH_INTERVALS,
                index=REFRESH_INTERVALS.index(st.session_state.refresh_interval),
                label_visibility="collapsed",
            )
            if interval != st.session_state.refresh_interval:
                st.session_state.refresh_interval = interval
                st.session_state.refresh_time = datetime.now()
        else:
            st.markdown("")
    with col4:
        if auto_refresh:
            elapsed = (datetime.now() - st.session_state.refresh_time).total_seconds()
            if elapsed >= st.session_state.refresh_interval:
                st.session_state.refresh_time = datetime.now()
            else:
                st.markdown(f"**Next refresh in {max(0, int(st.session_state.refresh_interval - elapsed))}s**")
        else:
            st.markdown("")
    with col5:
        st.button("⟳", on_click=st.rerun)
    with col6:
        st.markdown("")

    st_autorefresh(interval=st.session_state.refresh_interval * 1000, key="auto-refresh")

    with st.container():
        render_dashboard(time_range, auto_refresh)


def render_dashboard(time_range, auto_refresh):
    """Render all dashboard panels."""
    hours = TIME_RANGES[time_range]

    # --- Status cards ---
    try:
        latest = cached_latest(hours)
    except influx.InfluxDBError as e:
        st.error(f"Connection failed: {e}")
        return

    if latest["distance_cm"] is None:
        st.warning("No data in selected time range.")
        return

    c1, c2 = st.columns(2)
    with c1:
        dist = latest["distance_cm"]
        if dist is not None:
            st.metric("Distance (water level)", f"{dist:.1f} cm")
        else:
            st.metric("Distance (water level)", "N/A")
    with c2:
        turb = latest["turbidity_state"]
        label = influx.turbidity_label(turb)
        color = influx.turbidity_color(turb)
        if turb is not None:
            st.metric("Turbidity State", f"{label}", delta_color="off")
        else:
            st.metric("Turbidity State", "N/A")

    # --- Chart ---
    try:
        df = cached_query(hours)
    except influx.InfluxDBError as e:
        st.error(f"Connection failed: {e}")
        return

    if df.empty:
        st.info("No data in selected time range. Try a wider time range.")
        return

    chart = build_chart(df)
    if chart:
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info("No chart data available.")

    # --- LLM Summary ---
    st.divider()
    st.subheader("LLM Summary")

    period_options = ["daily", "weekly", "monthly"]
    period_hours_map = {"daily": 24, "weekly": 168, "monthly": 720}

    # Initialize session state keys if missing
    if "summary_period" not in st.session_state:
        st.session_state.summary_period = "daily"
    if "summary_result" not in st.session_state:
        st.session_state.summary_result = None

    selected_period = st.session_state.summary_period
    summary_period = st.selectbox(
        "Period",
        period_options,
        index=period_options.index(selected_period),
        label_visibility="collapsed",
        key="summary_period_select",
    )
    if summary_period != selected_period:
        st.session_state.summary_result = None
        st.session_state.summary_period = summary_period

    col_s1, col_s2 = st.columns([2, 1])
    with col_s1:
        st.text(f"{st.session_state.summary_period} period")
    with col_s2:
        generate_btn = st.button("Generate Summary", use_container_width=True)

    if generate_btn:
        with st.spinner("Generating summary..."):
            try:
                summary_df = cached_query(period_hours_map[st.session_state.summary_period])
            except influx.InfluxDBError as e:
                st.error(f"Failed to fetch data for summary: {e}")
                summary_df = None

            if summary_df is not None:
                try:
                    config = influx.InfluxDBConfig.from_env()
                    content = ""
                    for chunk in influx.generate_summary(summary_df, config, st.session_state.summary_period):
                        content += chunk
                    st.session_state.summary_result = content
                except Exception as e:
                    st.error(f"Failed to generate summary: {e}")
            else:
                st.warning("No data available for the selected period.")

    if st.session_state.summary_result:
        st.markdown(st.session_state.summary_result)


if __name__ == "__main__":
    main()
