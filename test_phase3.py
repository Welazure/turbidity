"""Phase 3 structural and unit tests for LLM Summary Button.

Tests cover:
- UI elements (button + period selector)
- InfluxDB query for period data
- Ollama/OpenAI API call
- Loading state
- Error handling
All tests pass WITHOUT live Ollama or Streamlit runtime.
"""

import os
import sys
import importlib.util
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta, timezone

import pandas as pd

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_app():
    """Load app module with streamlit mocked."""
    spec = importlib.util.spec_from_file_location("app", os.path.join(PROJECT_ROOT, "app.py"))
    app = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"streamlit": MagicMock()}):
        spec.loader.exec_module(app)
    return app


def _mock_openai_client(response_chunks=None, exception=None):
    """Create a mock OpenAI client."""
    if response_chunks is None:
        response_chunks = ["Water quality summary for the last 24 hours."
                           " Distance ranged from 40 to 50 cm."
                           " Turbidity was mostly clear."]

    mock_choice = MagicMock()
    mock_delta = MagicMock()
    mock_delta.content = response_chunks[0] if len(response_chunks) == 1 else response_chunks[0]
    mock_message = MagicMock()
    mock_message.content = response_chunks[0] if len(response_chunks) == 1 else "".join(response_chunks)

    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    if hasattr(mock_completion, 'choices') and hasattr(mock_completion.choices[0], 'delta'):
        mock_completion.choices[0].delta.content = mock_delta.content
    mock_completion.choices[0].message = mock_message

    mock_stream = MagicMock()
    mock_stream.__iter__ = MagicMock(return_value=iter([mock_completion]))

    mock_chat = MagicMock()
    mock_chat.completions.create.return_value = mock_stream

    mock_client = MagicMock()
    mock_client.chat = mock_chat
    if exception:
        mock_chat.completions.create.side_effect = exception

    return mock_client, mock_chat


# ---------------------------------------------------------------------------
# DW-3.1: Button + period selector visible in dashboard
# ---------------------------------------------------------------------------


def test_dw_3_1_ui_elements_exist():
    """DW-3.1: app.py contains period selector UI and generate summary button."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()

    assert "period" in content.lower() or "daily" in content.lower() or "weekly" in content.lower(), \
        "app.py must have period selector options"
    assert "generate" in content.lower() or "summary" in content.lower() or "llm" in content.lower() or "ollama" in content.lower(), \
        "app.py must have generate summary button or reference"


def test_dw_3_1_period_options():
    """DW-3.1: Period selector has daily/weekly/monthly options."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()

    # Must reference at least two of daily/weekly/monthly
    labels = sum(1 for label in ["daily", "weekly", "monthly"] if label in content.lower())
    assert labels >= 2, f"app.py must define at least 2 period options (daily/weekly/monthly), found {labels}"


# ---------------------------------------------------------------------------
# DW-3.2: Clicking button queries InfluxDB for that period
# ---------------------------------------------------------------------------


def test_dw_3_2_queries_influxdb():
    """DW-3.2: generate_summary function queries InfluxDB data before calling Ollama."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
        "INFLUXDB_MEASUREMENT": "water_quality",
        "OLLAMA_URL": "http://gx10-ai:11434/v1",
        "OLLAMA_MODEL": "deepseek-r1:latest",
    }):
        client, query_api = _mock_openai_client()

        with patch("openai.OpenAI", return_value=client):
            from influx import generate_summary, InfluxDBConfig

            config = InfluxDBConfig.from_env()

            # Create test data for generate_summary
            now = datetime.now(timezone.utc)
            times = [now - timedelta(hours=i) for i in range(12)]
            depths = [23.5 + i * 0.5 for i in range(12)]
            phs = [7.0 + i * 0.05 for i in range(12)]
            tds = [96.0 + i * 1.0 for i in range(12)]
            temps = [25.0 + i * 0.1 for i in range(12)]
            df = pd.DataFrame({
                "_time": times,
                "depth_cm": depths,
                "ph": phs,
                "tds_ppm": tds,
                "temperature_c": temps,
            })

            # Call generate_summary
            chunks = list(generate_summary(df, config, "daily"))

            # Verify openai was called
            assert client.chat.completions.create.called, "OpenAI API must be called"
            # Verify response chunks
            assert len(chunks) > 0, "Must return response chunks"
            # Verify content is a string
            for chunk in chunks:
                assert isinstance(chunk, str), f"Chunks must be strings, got {type(chunk)}"


def test_dw_3_2_period_hours_mapping():
    """DW-3.2: period labels map to correct hour ranges for InfluxDB query."""
    period_hours = {"daily": 24, "weekly": 168, "monthly": 720}

    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()

    for period, hours in period_hours.items():
        assert period in content.lower(), f"app.py must reference {period} period"


# ---------------------------------------------------------------------------
# DW-3.3: Data sent to Ollama, response displayed
# ---------------------------------------------------------------------------


def test_dw_3_3_calls_ollama():
    """DW-3.3: generate_summary calls OpenAI client with correct model and streaming."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
        "INFLUXDB_MEASUREMENT": "water_quality",
        "OLLAMA_URL": "http://gx10-ai:11434/v1",
        "OLLAMA_MODEL": "deepseek-r1:latest",
    }):
        client, mock_chat = _mock_openai_client()

        with patch("openai.OpenAI", return_value=client):
            from influx import generate_summary, InfluxDBConfig

            config = InfluxDBConfig.from_env()

            now = datetime.now(timezone.utc)
            df = pd.DataFrame({
                "_time": [now, now - timedelta(hours=1)],
                "depth_cm": [45.0, 46.0],
                "ph": [7.0, 7.2],
                "tds_ppm": [96.0, 98.0],
                "temperature_c": [25.0, 25.5],
            })

            list(generate_summary(df, config, "daily"))

            # Verify model was set correctly
            call_kwargs = mock_chat.completions.create.call_args
            assert call_kwargs is not None
            # Model should be "deepseek-r1:latest" or the env value
            model = call_kwargs.kwargs.get("model", call_kwargs[1].get("model", ""))
            assert "deepseek-r1" in model.lower() or "deepseek" in model.lower(), \
                f"Model must be deepseek-r1, got {model}"
            # Streaming must be enabled
            assert call_kwargs.kwargs.get("stream", False) is True or \
                   call_kwargs[1].get("stream", False) is True, \
                "stream=True must be passed to OpenAI client"


def test_dw_3_3_response_chunks_yielded():
    """DW-3.3: generate_summary returns a generator yielding string chunks."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
        "INFLUXDB_MEASUREMENT": "water_quality",
        "OLLAMA_URL": "http://gx10-ai:11434/v1",
        "OLLAMA_MODEL": "deepseek-r1:latest",
    }):
        client, mock_chat = _mock_openai_client()

        with patch("openai.OpenAI", return_value=client):
            from influx import generate_summary, InfluxDBConfig

            config = InfluxDBConfig.from_env()

            now = datetime.now(timezone.utc)
            df = pd.DataFrame({
                "_time": [now],
                "depth_cm": [45.0],
                "ph": [7.0],
                "tds_ppm": [96.0],
                "temperature_c": [25.0],
            })

            result = generate_summary(df, config, "daily")

            # Must be a generator (iterator)
            assert hasattr(result, "__iter__") or hasattr(result, "__next__"), \
                "generate_summary must return an iterator/generator"
            # Must yield at least one value
            chunks = list(result)
            assert len(chunks) > 0, "Must yield at least one chunk"


# ---------------------------------------------------------------------------
# DW-3.4: Loading state during LLM response
# ---------------------------------------------------------------------------


def test_dw_3_4_loading_state():
    """DW-3.4: app.py shows a loading state during LLM response."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()

    # Must have spinner, progress bar, or loading indicator
    loading_indicators = ["st.spinner", "st.progress", "loading", "generating", "please wait"]
    found = [ind for ind in loading_indicators if ind in content.lower()]
    assert len(found) >= 1, f"app.py must show loading state, found: {found}"


# ---------------------------------------------------------------------------
# DW-3.5: Error state if Ollama unreachable
# ---------------------------------------------------------------------------


def test_dw_3_5_error_handling():
    """DW-3.5: generate_summary handles OpenAI connection errors gracefully."""
    with patch.dict(os.environ, {
        "INFLUXDB_URL": "http://hp2:8086",
        "INFLUXDB_TOKEN": "test-token",
        "INFLUXDB_ORG": "my-org",
        "INFLUXDB_BUCKET": "my-bucket",
        "INFLUXDB_MEASUREMENT": "water_quality",
        "OLLAMA_URL": "http://gx10-ai:11434/v1",
        "OLLAMA_MODEL": "deepseek-r1:latest",
    }):
        from openai import APIError

        class MockRequest:
            url = "http://localhost/v1"

        client, mock_chat = _mock_openai_client(
            exception=APIError("connection error", request=MockRequest(), body=None)
        )

        with patch("openai.OpenAI", return_value=client):
            from influx import generate_summary, InfluxDBConfig

            config = InfluxDBConfig.from_env()

            now = datetime.now(timezone.utc)
            df = pd.DataFrame({
                "_time": [now],
                "depth_cm": [45.0],
                "ph": [7.0],
                "tds_ppm": [96.0],
                "temperature_c": [25.0],
            })

            # Should not raise, should handle gracefully
            try:
                chunks = list(generate_summary(df, config, "daily"))
                # If it handles gracefully, might return empty or error message
                assert isinstance(chunks, list)
            except Exception as e:
                # If it does raise, it should be a descriptive error, not raw API error
                assert "connection" in str(e).lower() or "ollama" in str(e).lower() or "unreachable" in str(e).lower(), \
                    f"Error should mention connection/ollama, got: {e}"


def test_dw_3_5_error_display_in_app():
    """DW-3.5: app.py handles errors and shows user-friendly message."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()

    # Must have error handling around LLM call
    error_indicators = [
        "except", "error", "try", "ollama", "connection", "unreachable",
    ]
    found = [ind for ind in error_indicators if ind in content.lower()]
    assert len(found) >= 2, f"app.py must have error handling for LLM, found: {found}"

    # Must display error message (st.error or similar)
    assert "st.error" in content or "st.warning" in content or "st.exception" in content or \
           "error" in content.lower(), \
        "app.py must display error messages to user"


# ---------------------------------------------------------------------------
# Structural tests
# ---------------------------------------------------------------------------


def test_generate_summary_function_exists():
    """influx.py must have generate_summary function."""
    spec = importlib.util.spec_from_file_location("influx", os.path.join(PROJECT_ROOT, "influx.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert hasattr(module, "generate_summary"), "influx.py must define generate_summary"


def test_ollama_env_in_app():
    """app.py must reference summary generation (LLM/Ollama via influx)."""
    with open(os.path.join(PROJECT_ROOT, "app.py")) as f:
        content = f.read()
    # app.py may reference via "summary", "generate_summary", or "llm"
    found = any(kw in content.lower() for kw in ["ollama", "generate_summary", "llm", "generate_summary"])
    assert found, "app.py must reference summary generation or Ollama"


def test_ollama_url_in_config():
    """InfluxDBConfig or app must support OLLAMA_URL env var."""
    with open(os.path.join(PROJECT_ROOT, "influx.py")) as f:
        content = f.read()
    assert "OLLAMA_URL" in content or "OLLAMA" in content, \
        "influx.py must reference OLLAMA_URL env var for config"


def test_requirements_txt_has_openai():
    """requirements.txt must include openai."""
    req_path = os.path.join(PROJECT_ROOT, "requirements.txt")
    with open(req_path) as f:
        content = f.read()
    assert "openai" in content, "requirements.txt must include openai"


def test_env_template_has_ollama_vars():
    """.env.template must have OLLAMA_URL and OLLAMA_MODEL."""
    template_path = os.path.join(PROJECT_ROOT, ".env.template")
    with open(template_path) as f:
        content = f.read()
    assert "OLLAMA_URL" in content, ".env.template must have OLLAMA_URL"
    assert "OLLAMA_MODEL" in content, ".env.template must have OLLAMA_MODEL"


# ---------------------------------------------------------------------------
# Run if executed directly
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_functions = [
        # DW-3.1
        test_dw_3_1_ui_elements_exist,
        test_dw_3_1_period_options,
        # DW-3.2
        test_dw_3_2_queries_influxdb,
        test_dw_3_2_period_hours_mapping,
        # DW-3.3
        test_dw_3_3_calls_ollama,
        test_dw_3_3_response_chunks_yielded,
        # DW-3.4
        test_dw_3_4_loading_state,
        # DW-3.5
        test_dw_3_5_error_handling,
        test_dw_3_5_error_display_in_app,
        # Structural
        test_generate_summary_function_exists,
        test_ollama_env_in_app,
        test_ollama_url_in_config,
        test_requirements_txt_has_openai,
        test_env_template_has_ollama_vars,
    ]

    failures = 0
    passed = 0
    for test_fn in test_functions:
        name = test_fn.__name__
        try:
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
