"""InfluxDB data layer for water reservoir dashboard.

Query and transform water quality data for Streamlit consumption.
"""

import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd
from dotenv import load_dotenv

load_dotenv()


@dataclass
class InfluxDBConfig:
    url: str
    token: str
    org: str
    bucket: str
    measurement: str

    @classmethod
    def from_env(cls):
        return cls(
            url=os.environ.get("INFLUXDB_URL", "http://hp2:8086"),
            token=os.environ.get("INFLUXDB_TOKEN", ""),
            org=os.environ.get("INFLUXDB_ORG", "my-org"),
            bucket=os.environ.get("INFLUXDB_BUCKET", "my-bucket"),
            measurement=os.environ.get("INFLUXDB_MEASUREMENT", "water_quality"),
        )


class InfluxDBError(Exception):
    """Raised when InfluxDB operations fail."""


def query_data(config: InfluxDBConfig = None, time_range_hours: int = 24):
    """Query InfluxDB for distance and turbidity data.

    Returns:
        DataFrame with columns: _time, distance_cm, turbidity_state
        Empty DataFrame if no data.
    """
    if config is None:
        config = InfluxDBConfig.from_env()

    if not config.token:
        raise InfluxDBError("INFLUXDB_TOKEN not set in environment")

    from influxdb_client import InfluxDBClient
    from influxdb_client.client.exceptions import InfluxDBError as InfluxPyError

    client = InfluxDBClient(url=config.url, token=config.token)
    query_api = client.query_api()

    start = datetime.now(timezone.utc) - timedelta(hours=time_range_hours)
    start_str = start.isoformat()

    query = f'''from(bucket: "{config.bucket}")
  |> range(start: {start_str})
  |> filter(fn: (r) => r["_measurement"] == "{config.measurement}")
  |> filter(fn: (r) => r["_field"] == "distance_cm" or r["_field"] == "turbidity_state")
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> keep(columns: ["_time", "distance_cm", "turbidity_state"])
  |> sort(columns: ["_time"])'''

    try:
        tables = query_api.query(query, org=config.org)
        records = []
        for table in tables:
            for record in table.records:
                records.append(record.values)

        if not records:
            return pd.DataFrame(columns=["_time", "distance_cm", "turbidity_state"])

        df = pd.DataFrame(records)

        # Normalize column names: InfluxDB uses _time, keep as-is
        if "_time" in df.columns:
            df["_time"] = pd.to_datetime(df["_time"], utc=True)

        # Keep only needed columns
        needed = ["_time", "distance_cm", "turbidity_state"]
        for col in needed:
            if col not in df.columns:
                df[col] = None

        return df[needed]
    except InfluxPyError as e:
        raise InfluxDBError(f"InfluxDB query failed: {e}")
    finally:
        client.close()


def get_latest_values(config: InfluxDBConfig = None, time_range_hours: int = 24):
    """Get the latest distance and turbidity state.

    Returns:
        dict with keys: distance_cm, turbidity_state, timestamp
        Values are None if no data available.
    """
    if config is None:
        config = InfluxDBConfig.from_env()

    df = query_data(config, time_range_hours)

    if df.empty:
        return {"distance_cm": None, "turbidity_state": None, "timestamp": None}

    last = df.iloc[-1]
    return {
        "distance_cm": last.get("distance_cm"),
        "turbidity_state": last.get("turbidity_state"),
        "timestamp": last.get("_time"),
    }


TURBIDITY_LABELS = {0.0: "Clear", 1.0: "Turbid"}
TURBIDITY_COLORS = {0.0: "#22c55e", 1.0: "#ef4444"}


def turbidity_label(state):
    """Convert turbidity float to human label."""
    if state is None:
        return "Unknown"
    key = round(state)
    return TURBIDITY_LABELS.get(key, "Unknown")


def turbidity_color(state):
    """Convert turbidity float to hex color."""
    if state is None:
        return "#9ca3af"
    key = round(state)
    return TURBIDITY_COLORS.get(key, "#9ca3af")


def generate_summary(df, config, period_label):
    """Query Ollama for water quality summary.

    Yields string chunks from the LLM response stream.

    Args:
        df: DataFrame with _time, distance_cm, turbidity_state columns.
        config: InfluxDBConfig with OLLAMA_URL/OLLAMA_MODEL env support.
        period_label: Human-readable period string (e.g. "daily", "weekly").

    Returns:
        Generator of response string chunks.
    """
    if df.empty:
        yield "No data available for the selected period."
        return

    # Build prompt from summary stats + sample data
    n_points = len(df)
    sample = df.tail(50)

    dist_vals = sample["distance_cm"].dropna()
    turb_vals = sample["turbidity_state"].dropna()

    if not dist_vals.empty:
        dist_min = dist_vals.min()
        dist_max = dist_vals.max()
        dist_mean = dist_vals.mean()
    else:
        dist_min = dist_max = dist_mean = None

    turb_count = 0
    if not turb_vals.empty:
        turb_count = int(turb_vals.round().sum())

    # Format sample rows for LLM
    rows = []
    for _, row in sample.iterrows():
        t = row.get("_time")
        if hasattr(t, "isoformat"):
            t = t.isoformat()
        d = row.get("distance_cm", "")
        tb = row.get("turbidity_state", "")
        rows.append(f"  {t} | dist={d} | turbidity={tb}")
    sample_text = "\n".join(rows)

    prompt = (
        f"Analyze the following water reservoir data for the period: {period_label}.\n\n"
        f"Stats:\n"
        f"  Data points: {n_points}\n"
        f"  Distance (cm): min={dist_min:.1f} max={dist_max:.1f} mean={dist_mean:.1f}"
        f"{' (no distance data)' if dist_min is None else ''}\n"
        f"  Turbidity events (turbid): {turb_count}\n\n"
        f"Sample data (last 50 points):\n{sample_text}\n\n"
        f"Provide: water level trend, turbidity anomaly alerts, overall health assessment."
    )

    ollama_url = os.environ.get("OLLAMA_URL", "http://gx10-ai:11434/v1")
    ollama_model = os.environ.get("OLLAMA_MODEL", "deepseek-r1:latest")

    try:
        from openai import OpenAI
        client = OpenAI(base_url=ollama_url, api_key="ollama")

        stream = client.chat.completions.create(
            model=ollama_model,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
        )

        for chunk in stream:
            content = chunk.choices[0].delta.content if chunk.choices and chunk.choices[0].delta else None
            if content is not None:
                yield content

    except Exception as e:
        yield f"[Error connecting to Ollama: {e}]"
