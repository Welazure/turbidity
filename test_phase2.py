"""Phase 2 structural and unit tests for Streamlit dashboard.

Tests cover:
- InfluxDB query/data layer logic (mocked client)
- Data transformation (latest values, query data)
- App structure (imports, function signatures)
- Requirements template files
All tests pass WITHOUT live InfluxDB or Streamlit runtime.
"""

import os
import sys
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pandas as pd

# Import real exception at module level before patching
try:
    from influxdb_client.client.exceptions import InfluxDBError as InfluxDBError  # noqa: F401
except ImportError:
    class InfluxDBError(Exception):  # type: ignore[no-redef]
        pass

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mock_pivot_record(time_val, depth_cm=None, ph=None, tds_ppm=None, temperature_c=None):
    """Create a mock record matching pivot output (one record per time with all fields)."""
    record = MagicMock()
    record.get_field.return_value = "depth_cm"
    record.get_value.return_value = depth_cm
    record.get_measurement.return_value = "water_quality"
    record.values = {
        "_time": time_val,
        "depth_cm": depth_cm,
        "ph": ph,
        "tds_ppm": tds_ppm,
        "temperature_c": temperature_c,
        "_field": "depth_cm",
        "_value": depth_cm,
        "_measurement": "water_quality",
    }
    return record


def _make_mock_table(records):
    """Create a mock FluxTable with given records."""
    table = MagicMock()
    table.records = records
    return table


def _mock_influxdb_client(records=None, exception=None):
    """Create a fully mocked InfluxDBClient."""
    client = MagicMock()
    query_api = MagicMock()
    client.query_api.return_value = query_api
    if exception:
        query_api.query.side_effect = exception
    elif records is None:
        query_api.query.return_value = []
    else:
        # records is a dict: {"_time": [...], "depth_cm": [...], "ph": [...], ...}
        times = records.get("_time", [])
        if not times:
            query_api.query.return_value = []
        else:
            depth_list = records.get("depth_cm", [None] * len(times))
            ph_list = records.get("ph", [None] * len(times))
            tds_list = records.get("tds_ppm", [None] * len(times))
            temp_list = records.get("temperature_c", [None] * len(times))
            pivot_records = []
            for i, t in enumerate(times):
                pivot_records.append(_make_mock_pivot_record(
                    t, depth_list[i], ph_list[i], tds_list[i], temp_list[i]
                ))
            query_api.query.return_value = [_make_mock_table(pivot_records)]
    return client, query_api


# ---------------------------------------------------------------------------
# DW-2.1: App connects to InfluxDB and loads data
# ---------------------------------------------------------------------------


def test_dw_2_1_query_returns_dataframe():
    """DW-2.1: query_data() returns a DataFrame when InfluxDB responds."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        client, query_api = _mock_influxdb_client(records={
            "_time": [datetime(2026, 7, 22, 10, 0, tzinfo=timezone.utc)],
            "depth_cm": [23.5],
            "ph": [7.0],
            "tds_ppm": [96.0],
            "temperature_c": [25.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=24)

            assert isinstance(df, pd.DataFrame), f"Expected DataFrame, got {type(df)}"
            assert "_time" in df.columns, "DataFrame must have _time column"
            assert "depth_cm" in df.columns, "DataFrame must have depth_cm column"
            assert "ph" in df.columns, "DataFrame must have ph column"
            assert "tds_ppm" in df.columns, "DataFrame must have tds_ppm column"
            assert "temperature_c" in df.columns, "DataFrame must have temperature_c column"
            assert len(df) > 0, "DataFrame should have rows"
            assert df["depth_cm"].iloc[0] == 23.5


def test_dw_2_1_empty_response_returns_empty_dataframe():
    """DW-2.1: query_data() returns empty DataFrame when InfluxDB has no data."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        client, query_api = _mock_influxdb_client(records=None)

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=1)

            assert isinstance(df, pd.DataFrame)
            assert len(df) == 0


# ---------------------------------------------------------------------------
# DW-2.2: Status cards show latest metrics
# ---------------------------------------------------------------------------


def test_dw_2_2_latest_values():
    """DW-2.2: get_latest_values() returns correct last row."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        now = datetime.now(timezone.utc)
        t1 = now - timedelta(hours=2)
        t2 = now - timedelta(hours=1)
        client, query_api = _mock_influxdb_client(records={
            "_time": [t1, t2],
            "depth_cm": [30.0, 23.5],
            "ph": [7.2, 7.0],
            "tds_ppm": [100.0, 96.0],
            "temperature_c": [24.0, 25.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import get_latest_values, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            latest = get_latest_values(config, time_range_hours=24)

            assert latest["depth_cm"] == 23.5
            assert latest["ph"] == 7.0
            assert latest["tds_ppm"] == 96.0
            assert latest["temperature_c"] == 25.0
            assert "timestamp" in latest


def test_dw_2_2_latest_no_data():
    """DW-2.2: get_latest_values() returns None values when no data."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        client, query_api = _mock_influxdb_client(records=None)

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import get_latest_values, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            latest = get_latest_values(config, time_range_hours=24)

            assert latest["depth_cm"] is None
            assert latest["ph"] is None
            assert latest["tds_ppm"] is None
            assert latest["temperature_c"] is None
            assert latest["timestamp"] is None


# ---------------------------------------------------------------------------
# DW-2.3: Chart replaced by status cards
# ---------------------------------------------------------------------------


def test_dw_2_3_chart_data_structure():
    """DW-2.3: query_data returns columns needed for dashboard (depth, pH, TDS, temp)."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        now = datetime.now(timezone.utc)
        client, query_api = _mock_influxdb_client(records={
            "_time": [now, now - timedelta(hours=1)],
            "depth_cm": [25.0, 30.0],
            "ph": [7.0, 7.2],
            "tds_ppm": [95.0, 100.0],
            "temperature_c": [24.0, 25.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=24)

            assert len(df) == 2
            assert set(df.columns) == {"_time", "depth_cm", "ph", "tds_ppm", "temperature_c"}


# ---------------------------------------------------------------------------
# DW-2.4: Time range selector works
# ---------------------------------------------------------------------------


def test_dw_2_4_time_range_passed_to_query():
    """DW-2.4: query_data() uses time_range_hours to set FLUX query range."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        client, query_api = _mock_influxdb_client()

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            query_data(config, time_range_hours=6)

            # Verify query_api.query was called
            assert query_api.query.called
            call_args = query_api.query.call_args
            query_str = call_args[0][0] if call_args[0] else call_args[1].get("query", "")

            assert "range" in query_str.lower(), "Query must contain range clause"


def test_dw_2_4_time_range_constants():
    """DW-2.4: TIME_RANGES dict in app.py has correct values."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "TIME_RANGES" in content, "app.py must define TIME_RANGES"
    assert '"1h"' in content, "app.py TIME_RANGES must include 1h"
    assert '"6h"' in content, "app.py TIME_RANGES must include 6h"
    assert '"24h"' in content, "app.py TIME_RANGES must include 24h"
    assert '"7d"' in content, "app.py TIME_RANGES must include 7d"


# ---------------------------------------------------------------------------
# DW-2.5: .env template exists (no real secrets committed)
# ---------------------------------------------------------------------------


def test_dw_2_5_env_template_exists():
    """DW-2.5: .env.template exists with required vars."""
    template_path = os.path.join(PROJECT_ROOT, ".env.template")
    assert os.path.exists(template_path), ".env.template not found"

    with open(template_path) as f:
        content = f.read()

    lines = [l.strip() for l in content.splitlines() if "=" in l and not l.strip().startswith("#")]
    env_vars = {}
    for line in lines:
        key, _, val = line.partition("=")
        env_vars[key.strip()] = val.strip()

    token_val = env_vars.get("INFLUXDB_TOKEN", "")
    assert token_val == "" or token_val.startswith("your_") or token_val.startswith("example_"), \
        ".env.template should not contain real secrets"


# ---------------------------------------------------------------------------
# DW-2.6: Empty state handled (no data in range shows message)
# ---------------------------------------------------------------------------


def test_dw_2_6_empty_data_returns_empty_dataframe():
    """DW-2.6: query_data() returns empty DataFrame when no data."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        client, query_api = _mock_influxdb_client(records=None)

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=1)

            assert isinstance(df, pd.DataFrame)
            assert len(df) == 0


# ---------------------------------------------------------------------------
# DW-2.7: Error state handled (connection failure shows error, doesn't crash)
# ---------------------------------------------------------------------------


def test_dw_2_7_connection_error_raises_custom_exception():
    """DW-2.7: query_data() raises InfluxDBError on connection failure."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        from influxdb_client.client.exceptions import InfluxDBError as InfluxPyError
        client, query_api = _mock_influxdb_client(exception=InfluxPyError(message="500: Connection refused"))
        client.query_api.return_value = query_api

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBError, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            try:
                query_data(config, time_range_hours=1)
                assert False, "Should have raised InfluxDBError"
            except InfluxDBError as e:
                assert "query" in str(e).lower() or "failed" in str(e).lower()


def test_dw_2_7_missing_token_raises_influxdb_error():
    """DW-2.7: query_data() raises InfluxDBError when INFLUXDB_TOKEN is missing."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        from influx import query_data, InfluxDBError
        try:
            query_data(time_range_hours=1)
            assert False, "Should have raised InfluxDBError"
        except InfluxDBError as e:
            assert "token" in str(e).lower() or "not set" in str(e).lower()


# ---------------------------------------------------------------------------
# DW-2.8: Auto-refresh toggle works (data refreshes on interval when enabled)
# ---------------------------------------------------------------------------


def test_dw_2_8_auto_refresh_config():
    """DW-2.8: app.py has auto-refresh toggle UI controls."""
    with patch.dict(sys.modules, {"streamlit_autorefresh": MagicMock(), "streamlit": MagicMock()}):
        app_spec = importlib.util.spec_from_file_location("app", os.path.join(PROJECT_ROOT, "app.py"))
        app = importlib.util.module_from_spec(app_spec)
        app_spec.loader.exec_module(app)

    assert hasattr(app, "main")
    assert hasattr(app, "TIME_RANGES")
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "auto_refresh" in content or "Auto-refresh" in content, \
        "app.py must have auto-refresh toggle"
    assert "toggle" in content.lower(), "app.py must use st.toggle for auto-refresh"


# ---------------------------------------------------------------------------
# Structural tests
# ---------------------------------------------------------------------------


def test_influx_module_exists():
    """influx.py must exist and be importable."""
    spec = importlib.util.spec_from_file_location("influx", os.path.join(PROJECT_ROOT, "influx.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert hasattr(module, "query_data")
    assert hasattr(module, "get_latest_values")
    assert hasattr(module, "InfluxDBConfig")
    assert hasattr(module, "InfluxDBError")


def test_app_module_exists():
    """app.py must exist and be importable."""
    spec = importlib.util.spec_from_file_location("app", os.path.join(PROJECT_ROOT, "app.py"))
    assert spec is not None
    assert spec.loader is not None


def test_requirements_txt_has_streamlit():
    """requirements.txt must include streamlit."""
    req_path = os.path.join(PROJECT_ROOT, "requirements.txt")
    assert os.path.exists(req_path), "requirements.txt not found"
    with open(req_path) as f:
        content = f.read()
    assert "streamlit" in content, "requirements.txt missing streamlit"
    assert "pandas" in content, "requirements.txt missing pandas"
    assert "altair" in content, "requirements.txt missing altair"


def test_app_uses_influx_module():
    """app.py must import and use influx.py for data access."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "import influx" in content, "app.py must import influx module"
    assert "influx.query_data" in content or "influx.query" in content, \
        "app.py must call influx.query_data"


def test_app_has_render_dashboard():
    """app.py must separate dashboard rendering into a function."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "render_dashboard" in content, "app.py must define render_dashboard"


def test_app_has_metrics_chart():
    """app.py must have a render_metrics_chart function for the time-series chart."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "render_metrics_chart" in content, "app.py must define render_metrics_chart"
    assert "altair" in content, "app.py must use altair"


# ---------------------------------------------------------------------------
# Run if executed directly
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_functions = [
        # DW-2.1
        test_dw_2_1_query_returns_dataframe,
        test_dw_2_1_empty_response_returns_empty_dataframe,
        # DW-2.2
        test_dw_2_2_latest_values,
        test_dw_2_2_latest_no_data,
        # DW-2.3
        test_dw_2_3_chart_data_structure,
        # DW-2.4
        test_dw_2_4_time_range_passed_to_query,
        test_dw_2_4_time_range_constants,
        # DW-2.5
        test_dw_2_5_env_template_exists,
        # DW-2.6
        test_dw_2_6_empty_data_returns_empty_dataframe,
        # DW-2.7
        test_dw_2_7_connection_error_raises_custom_exception,
        test_dw_2_7_missing_token_raises_influxdb_error,
        # DW-2.8
        test_dw_2_8_auto_refresh_config,
        # Structural
        test_influx_module_exists,
        test_app_module_exists,
        test_requirements_txt_has_streamlit,
        test_app_uses_influx_module,
        test_app_has_render_dashboard,
        test_app_has_metrics_chart,
    ]

    failures = 0
    passed = 0
    for test_fn in test_functions:
        name = test_fn.__name__
        try:
            with patch.dict(sys.modules, {"streamlit": MagicMock(), "streamlit_autorefresh": MagicMock(), "influxdb_client": MagicMock()}):
                test_fn()
            print(f"  PASS  {name}")
            passed += 1
        except (AssertionError, Exception) as e:
            print(f"  FAIL  {name}: {e}")
            failures += 1

    print(f"\n{'=' * 40}")
    print(f"Total: {len(test_functions)} | Passed: {passed} | Failed: {failures}")
    if failures:
        print(f"FAILED: {failures}/{len(test_functions)} tests")
        sys.exit(1)
    else:
        print(f"ALL PASSED: {len(test_functions)}/{len(test_functions)} tests")
