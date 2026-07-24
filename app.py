"""Streamlit dashboard for water reservoir monitoring.

Shows four status cards (depth, pH, TDS, temperature) with time range selector,
auto-refresh toggle, and LLM-generated water quality summaries.
"""

from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

import influx

import altair as alt


TIME_RANGES = {"1m": 1/60, "5m": 5/60, "15m": 15/60, "30m": 30/60, "1h": 1, "6h": 6, "24h": 24, "7d": 168}
REFRESH_INTERVALS = [5, 15, 30, 60, 120]


@st.cache_data(ttl=60)
def cached_query(time_range_hours: int):
    """Cached query wrapper for Streamlit."""
    config = influx.InfluxDBConfig.from_env()
    return influx.query_data(config, time_range_hours)


LATEST_WINDOW_HOURS = 2


@st.cache_data(ttl=60)
def cached_latest(_unused_time_range_hours: int):
    """Cached latest values wrapper — always queries the last 2h regardless of chart window."""
    config = influx.InfluxDBConfig.from_env()
    return influx.get_latest_values(config, LATEST_WINDOW_HOURS)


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
        with st.form("refresh_form", border=False):
            st.form_submit_button("⟳")

    if auto_refresh and "refresh_interval" in st.session_state:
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

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        dist = latest["depth_cm"]
        if dist is not None:
            st.metric("Depth", f"{dist:.1f} cm")
        else:
            st.metric("Depth", "N/A")
    with c2:
        ph = latest["ph"]
        if ph is not None:
            st.metric("pH", f"{ph:.2f}")
        else:
            st.metric("pH", "N/A")
    with c3:
        tds = latest["tds_ppm"]
        if tds is not None:
            st.metric("TDS", f"{tds:.1f} ppm")
        else:
            st.metric("TDS", "N/A")
    with c4:
        temp = latest["temperature_c"]
        if temp is not None:
            st.metric("Temperature", f"{temp:.1f} °C")
        else:
            st.metric("Temperature", "N/A")

    # --- Chart: four metrics over time ---
    try:
        chart_df = cached_query(hours)
    except influx.InfluxDBError as e:
        st.error(f"Connection failed: {e}")
        return

    if not chart_df.empty and not chart_df["_time"].isna().all():
        st.subheader("Metrics Over Time")
        st.altair_chart(render_metrics_chart(chart_df), use_container_width=True)
    else:
        st.info("No data available for the selected time range.")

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


def render_metrics_chart(df):
    """Render a single graph with four lines, each on its own y-axis scale."""
    df = df.dropna(subset=["_time"])

    base = alt.Chart(df).encode(
        x=alt.X("_time:T", title="Time", axis=alt.Axis(format="%H:%M")),
    )

    chart = base.mark_line(interpolate="monotone").encode(
        color=alt.value("#3b82f6"),
    )

    # Depth line
    depth_line = base.mark_line(interpolate="monotone").encode(
        y=alt.Y("depth_cm:Q", axis=alt.Axis(title="Depth (cm)")),
        color=alt.value("#3b82f6"),
    )

    # pH line — second y-axis
    ph_line = base.mark_line(interpolate="monotone").encode(
        y=alt.Y("ph:Q", axis=alt.Axis(title="pH", grid=False)),
        color=alt.value("#a855f7"),
    )

    # TDS line — third y-axis
    tds_line = base.mark_line(interpolate="monotone").encode(
        y=alt.Y("tds_ppm:Q", axis=alt.Axis(title="TDS (ppm)", grid=False)),
        color=alt.value("#10b981"),
    )

    # Temperature line — fourth y-axis
    temp_line = base.mark_line(interpolate="monotone").encode(
        y=alt.Y("temperature_c:Q", axis=alt.Axis(title="Temp (°C)", grid=False)),
        color=alt.value("#f59e0b"),
    )

    # Tooltip showing all four metrics on hover
    hover = alt.selection_point(
        fields=["_time"], nearest=True, on="mouseover", empty="none"
    )
    point = base.mark_point().add_params(hover).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
    )

    return (depth_line + ph_line + tds_line + temp_line + point
            ).configure_view(strokeWidth=0).configure_axis(
        labelFontSize=10
    ).properties(height=300)


if __name__ == "__main__":
    main()
