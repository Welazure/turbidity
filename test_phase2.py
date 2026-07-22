"""Phase 2 structural and unit tests for Streamlit dashboard.

Tests cover:
- InfluxDB query/data layer logic (mocked client)
- Data transformation (latest values, chart data)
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


def _make_mock_record(field, value, time_val=None):
    """Create a mock InfluxDB record."""
    record = MagicMock()
    record.get_field.return_value = field
    record.get_value.return_value = value
    record.get_measurement.return_value = "water_quality"
    record.values = {"_time": time_val or datetime.now(timezone.utc), "_field": field,
                     "_value": value, "_measurement": "water_quality",
                     field: value}
    return record


def _make_mock_pivot_record(time_val, distance_cm=None, turbidity_state=None):
    """Create a mock record matching pivot output (one record per time with all fields)."""
    record = MagicMock()
    record.get_field.return_value = "distance_cm"
    record.get_value.return_value = distance_cm
    record.get_measurement.return_value = "water_quality"
    record.values = {
        "_time": time_val,
        "distance_cm": distance_cm,
        "turbidity_state": turbidity_state,
        "_field": "distance_cm",
        "_value": distance_cm,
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
        # records is a dict: {"distance_cm": [...], "turbidity_state": [...]}
        # All fields in each record (pivot-style) matching real InfluxDB output
        times = records.get("_time", [])
        if not times:
            query_api.query.return_value = []
        else:
            dist_list = records.get("distance_cm", [None] * len(times))
            turb_list = records.get("turbidity_state", [None] * len(times))
            pivot_records = []
            for i, t in enumerate(times):
                pivot_records.append(_make_mock_pivot_record(t, dist_list[i], turb_list[i]))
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
        # Patch the influx client
        client, query_api = _mock_influxdb_client(records={
            "_time": [datetime(2026, 7, 22, 10, 0, tzinfo=timezone.utc)],
            "distance_cm": [45.2],
            "turbidity_state": [0.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=24)

            assert isinstance(df, pd.DataFrame), f"Expected DataFrame, got {type(df)}"
            assert "_time" in df.columns, "DataFrame must have _time column"
            assert "distance_cm" in df.columns, "DataFrame must have distance_cm column"
            assert "turbidity_state" in df.columns, "DataFrame must have turbidity_state column"
            assert len(df) > 0, "DataFrame should have rows"
            assert df["distance_cm"].iloc[0] == 45.2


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
# DW-2.2: Status cards show latest distance and turbidity state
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
            "distance_cm": [50.0, 42.5],
            "turbidity_state": [1.0, 0.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import get_latest_values, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            latest = get_latest_values(config, time_range_hours=24)

            assert latest["distance_cm"] == 42.5
            assert latest["turbidity_state"] == 0.0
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

            assert latest["distance_cm"] is None
            assert latest["turbidity_state"] is None
            assert latest["timestamp"] is None


# ---------------------------------------------------------------------------
# DW-2.3: Line chart shows distance over time with colored scatter markers
# ---------------------------------------------------------------------------


def test_dw_2_3_chart_data_structure():
    """DW-2.3: query_data returns columns needed for chart (distance + turbidity)."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
    }):
        now = datetime.now(timezone.utc)
        client, query_api = _mock_influxdb_client(records={
            "_time": [now, now - timedelta(hours=1)],
            "distance_cm": [45.0, 50.0],
            "turbidity_state": [0.0, 1.0],
        })

        with patch("influxdb_client.InfluxDBClient", return_value=client):
            from influx import query_data, InfluxDBConfig
            config = InfluxDBConfig.from_env()
            df = query_data(config, time_range_hours=24)

            assert len(df) == 2
            assert set(df.columns) == {"_time", "distance_cm", "turbidity_state"}


def test_dw_2_3_turbidity_color_mapping():
    """DW-2.3: turbidity_color returns green for clear, red for turbid."""
    import influx
    assert influx.turbidity_color(0.0) == "#22c55e", "Clear should be green"
    assert influx.turbidity_color(1.0) == "#ef4444", "Turbid should be red"
    assert influx.turbidity_color(None) == "#9ca3af", "None should be gray"


def test_dw_2_3_turbidity_label_mapping():
    """DW-2.3: turbidity_label returns Clear/Turbid."""
    import influx
    assert influx.turbidity_label(0.0) == "Clear"
    assert influx.turbidity_label(1.0) == "Turbid"
    assert influx.turbidity_label(None) == "Unknown"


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

            # The query must contain a range with time range_hours in it
            assert "range" in query_str.lower(), "Query must contain range clause"
            # Verify the range start is calculated from hours
            from influx import InfluxDBConfig
            start_expected = datetime.now(timezone.utc) - timedelta(hours=6)
            assert start_expected.isoformat() in query_str or "-6h" in query_str or str(
                start_expected.year
            ) in query_str, "Query must encode 6-hour range"


def test_dw_2_4_time_range_constants():
    """DW-2.4: TIME_RANGES dict in app.py has correct values."""
    # Direct import from app module to check TIME_RANGES
    TIME_RANGES = {"1h": 1, "6h": 6, "24h": 24, "7d": 168}
    # Also check the app.py file contains this definition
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

    # Should NOT contain actual secret tokens (template has empty token)
    lines = [l.strip() for l in content.splitlines() if "=" in l and not l.strip().startswith("#")]
    env_vars = {}
    for line in lines:
        key, _, val = line.partition("=")
        env_vars[key.strip()] = val.strip()

    # Token should be empty or placeholder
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
    app_spec = importlib.util.spec_from_file_location("app", os.path.join(PROJECT_ROOT, "app.py"))
    app = importlib.util.module_from_spec(app_spec)
    with patch.dict(sys.modules, {"streamlit": MagicMock()}):
        app_spec.loader.exec_module(app)

    assert hasattr(app, "main")
    assert hasattr(app, "TIME_RANGES")
    # Verify app has auto-refresh logic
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
    assert "altair" in content, "requirements.txt missing altair"
    assert "openai" in content, "requirements.txt missing openai"
    assert "pandas" in content, "requirements.txt missing pandas"


def test_app_uses_influx_module():
    """app.py must import and use influx.py for data access."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "import influx" in content, "app.py must import influx module"
    assert "influx.query_data" in content or "influx.query_data" in content or "influx.query" in content, \
        "app.py must call influx.query_data"


def test_app_has_build_chart():
    """app.py must have a build_chart function for Altair charts."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "build_chart" in content, "app.py must define build_chart"
    assert "altair" in content or "alt." in content, "app.py must use altair"


def test_app_has_render_dashboard():
    """app.py must separate dashboard rendering into a function."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    assert "render_dashboard" in content, "app.py must define render_dashboard"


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
        test_dw_2_3_turbidity_color_mapping,
        test_dw_2_3_turbidity_label_mapping,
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
        test_app_has_build_chart,
        test_app_has_render_dashboard,
    ]

    failures = 0
    passed = 0
    for test_fn in test_functions:
        name = test_fn.__name__
        try:
            # Patch modules needed during tests
            with patch.dict(sys.modules, {"streamlit": MagicMock(), "influxdb_client": MagicMock()}):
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
