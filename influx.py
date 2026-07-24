"""InfluxDB data layer for water reservoir dashboard.

Query and transform water quality data for Streamlit consumption.
"""

import os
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
    """Query InfluxDB for water quality metrics.

    Returns:
        DataFrame with columns: _time, depth_cm, ph, tds_ppm, temperature_c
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
  |> filter(fn: (r) => r["_field"] == "depth_cm" or r["_field"] == "ph" or r["_field"] == "tds_ppm" or r["_field"] == "temperature_c")
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> keep(columns: ["_time", "depth_cm", "ph", "tds_ppm", "temperature_c"])
  |> sort(columns: ["_time"])'''

    try:
        tables = query_api.query(query, org=config.org)
        records = []
        for table in tables:
            for record in table.records:
                records.append(record.values)

        if not records:
            return pd.DataFrame(columns=["_time", "depth_cm", "ph", "tds_ppm", "temperature_c"])

        df = pd.DataFrame(records)

        if "_time" in df.columns:
            df["_time"] = pd.to_datetime(df["_time"], utc=True)

        needed = ["_time", "depth_cm", "ph", "tds_ppm", "temperature_c"]
        for col in needed:
            if col not in df.columns:
                df[col] = None

        return df[needed]
    except InfluxPyError as e:
        raise InfluxDBError(f"InfluxDB query failed: {e}")
    finally:
        client.close()


def get_latest_values(config: InfluxDBConfig = None, time_range_hours: int = 24):
    """Get the latest water quality metrics.

    Returns:
        dict with keys: depth_cm, ph, tds_ppm, temperature_c, timestamp
        Values are None if no data available.
    """
    if config is None:
        config = InfluxDBConfig.from_env()

    df = query_data(config, time_range_hours)

    if df.empty:
        return {"depth_cm": None, "ph": None, "tds_ppm": None, "temperature_c": None, "timestamp": None}

    last = df.iloc[-1]
    return {
        "depth_cm": last.get("depth_cm"),
        "ph": last.get("ph"),
        "tds_ppm": last.get("tds_ppm"),
        "temperature_c": last.get("temperature_c"),
        "timestamp": last.get("_time"),
    }


def generate_summary(df, config, period_label, time_range_hours=24):
    """Query Ollama for water quality summary.

    Yields string chunks from the LLM response stream.

    Args:
        df: DataFrame with _time, depth_cm, ph, tds_ppm, temperature_c columns.
        config: InfluxDBConfig with OLLAMA_URL/OLLAMA_MODEL env support.
        period_label: Human-readable period string (e.g. "daily", "weekly").
        time_range_hours: Actual hour window for the prompt.

    Returns:
        Generator of response string chunks.
    """
    if df.empty:
        yield "No data available for the selected period."
        return

    n_points = len(df)
    sample = df.tail(50)

    dist_vals = sample["depth_cm"].dropna()
    ph_vals = sample["ph"].dropna()
    tds_vals = sample["tds_ppm"].dropna()
    temp_vals = sample["temperature_c"].dropna()

    if not dist_vals.empty:
        dist_min = dist_vals.min()
        dist_max = dist_vals.max()
        dist_mean = dist_vals.mean()
    else:
        dist_min = dist_max = dist_mean = None

    if not ph_vals.empty:
        ph_min = ph_vals.min()
        ph_max = ph_vals.max()
        ph_mean = ph_vals.mean()
    else:
        ph_min = ph_max = ph_mean = None

    if not tds_vals.empty:
        tds_min = tds_vals.min()
        tds_max = tds_vals.max()
        tds_mean = tds_vals.mean()
    else:
        tds_min = tds_max = tds_mean = None

    if not temp_vals.empty:
        temp_min = temp_vals.min()
        temp_max = temp_vals.max()
        temp_mean = temp_vals.mean()
    else:
        temp_min = temp_max = temp_mean = None

    # Format sample rows for LLM
    rows = []
    for _, row in sample.iterrows():
        t = row.get("_time")
        if hasattr(t, "isoformat"):
            t = t.isoformat()
        d = row.get("depth_cm", "")
        p = row.get("ph", "")
        td = row.get("tds_ppm", "")
        tm = row.get("temperature_c", "")
        rows.append(f"  {t} | depth={d} | pH={p} | TDS={td} | temp={tm}")
    sample_text = "\n".join(rows)

    time_min = sample["_time"].min()
    time_max = sample["_time"].max()
    if time_min == time_max:
        time_span = ""
    else:
        time_span = f" ({time_min.strftime('%H:%M')} to {time_max.strftime('%H:%M')} UTC, {n_points} points in {time_range_hours}h window)"

    prompt = (
        f"Analyze the following water reservoir data for the last {time_range_hours} hours ({period_label}).{time_span}\n\n"
        f"Stats:\n"
        f"  Data points: {n_points}\n"
        f"  Depth (cm): min={dist_min:.1f} max={dist_max:.1f} mean={dist_mean:.1f}"
        f"{' (no depth data)' if dist_min is None else ''}\n"
        f"  pH: min={ph_min:.2f} max={ph_max:.2f} mean={ph_mean:.2f}"
        f"{' (no pH data)' if ph_min is None else ''}\n"
        f"  TDS (ppm): min={tds_min:.1f} max={tds_max:.1f} mean={tds_mean:.1f}"
        f"{' (no TDS data)' if tds_min is None else ''}\n"
        f"  Temperature (°C): min={temp_min:.1f} max={temp_max:.1f} mean={temp_mean:.1f}"
        f"{' (no temp data)' if temp_min is None else ''}\n\n"
        f"Sample data (last 50 points):\n{sample_text}\n\n"
        f"Provide: trends, anomaly alerts, overall water quality assessment."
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
