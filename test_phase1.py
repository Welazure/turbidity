"""Phase 1 structural tests: validate scaffolding exists for InfluxDB schema discovery.

These tests pass WITHOUT a live InfluxDB. They verify file structure,
env template fields, and script dry-run output.
"""

import os
import sys
import importlib.util
import json
import subprocess
import re

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
ENV_TEMPLATE_PATH = os.path.join(PROJECT_ROOT, ".env.template")
SCRIPT_PATH = os.path.join(PROJECT_ROOT, "discover_schema.py")
REQUIREMENTS_PATH = os.path.join(PROJECT_ROOT, "requirements.txt")


# ---------------------------------------------------------------------------
# DW-1.4: Org name confirmed
# DW-1.1: Measurement name identified
# ---------------------------------------------------------------------------

def test_dw_1_4_env_template_has_org():
    """DW-1.4: .env.template must include INFLUXDB_ORG."""
    assert os.path.exists(ENV_TEMPLATE_PATH), f".env.template not found at {ENV_TEMPLATE_PATH}"
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    assert "INFLUXDB_ORG" in content, ".env.template missing INFLUXDB_ORG"


def test_dw_1_1_env_template_has_measurement():
    """DW-1.1: .env.template must include INFLUXDB_MEASUREMENT."""
    assert os.path.exists(ENV_TEMPLATE_PATH), f".env.template not found at {ENV_TEMPLATE_PATH}"
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    assert "INFLUXDB_MEASUREMENT" in content, ".env.template missing INFLUXDB_MEASUREMENT"


def test_dw_1_2_env_template_has_distance_field():
    """DW-1.2: .env.template must include distance field name and type."""
    assert os.path.exists(ENV_TEMPLATE_PATH)
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    assert "INFLUXDB_DISTANCE_FIELD" in content, ".env.template missing INFLUXDB_DISTANCE_FIELD"
    assert "INFLUXDB_DISTANCE_TYPE" in content, ".env.template missing INFLUXDB_DISTANCE_TYPE"


def test_dw_1_3_env_template_has_turbidity_field():
    """DW-1.3: .env.template must include turbidity field name, type, possible values."""
    assert os.path.exists(ENV_TEMPLATE_PATH)
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    assert "INFLUXDB_TURBIDITY_FIELD" in content, ".env.template missing INFLUXDB_TURBIDITY_FIELD"
    assert "INFLUXDB_TURBIDITY_TYPE" in content, ".env.template missing INFLUXDB_TURBIDITY_TYPE"
    assert "INFLUXDB_TURBIDITY_VALUES" in content, ".env.template missing INFLUXDB_TURBIDITY_VALUES"


def test_dw_1_5_env_template_connection_vars():
    """DW-1.5: .env.template must also include connection vars for Phase 2."""
    assert os.path.exists(ENV_TEMPLATE_PATH)
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    assert "INFLUXDB_URL" in content
    assert "INFLUXDB_TOKEN" in content
    assert "INFLUXDB_BUCKET" in content


# ---------------------------------------------------------------------------
# DW-1.5: Schema saved to .env.template for use in Phase 2
# ---------------------------------------------------------------------------

REQUIRED_VARS = [
    "INFLUXDB_URL",
    "INFLUXDB_TOKEN",
    "INFLUXDB_ORG",
    "INFLUXDB_BUCKET",
    "INFLUXDB_MEASUREMENT",
    "INFLUXDB_DISTANCE_FIELD",
    "INFLUXDB_DISTANCE_TYPE",
    "INFLUXDB_TURBIDITY_FIELD",
    "INFLUXDB_TURBIDITY_TYPE",
    "INFLUXDB_TURBIDITY_VALUES",
]


def test_dw_1_5_env_template_all_vars_present():
    """DW-1.5: Every required var must appear in .env.template."""
    assert os.path.exists(ENV_TEMPLATE_PATH)
    with open(ENV_TEMPLATE_PATH) as f:
        content = f.read()
    missing = [v for v in REQUIRED_VARS if v not in content]
    assert not missing, f"Missing vars in .env.template: {missing}"


# ---------------------------------------------------------------------------
# discover_schema.py structure
# ---------------------------------------------------------------------------

def test_discover_script_exists():
    """discover_schema.py must exist and be syntactically valid Python."""
    assert os.path.exists(SCRIPT_PATH), f"discover_schema.py not found at {SCRIPT_PATH}"
    # Use run() on the file directly to avoid Windows backslash escaping issues
    result = subprocess.run(
        [sys.executable, "-m", "py_compile", SCRIPT_PATH],
        capture_output=True, text=True, cwd=PROJECT_ROOT
    )
    assert result.returncode == 0, f"Syntax error in discover_schema.py: {result.stderr}"


def test_discover_script_dry_run_flag():
    """discover_schema.py must support --dry-run flag (default behavior)."""
    assert os.path.exists(SCRIPT_PATH)
    with open(SCRIPT_PATH) as f:
        content = f.read()
    assert "--dry-run" in content, "discover_schema.py must accept --dry-run flag"
    assert "--execute" in content, "discover_schema.py must accept --execute flag"


def test_discover_script_dry_run_output():
    """Running discover_schema.py --dry-run must print planned queries without error."""
    assert os.path.exists(SCRIPT_PATH)
    result = subprocess.run(
        [sys.executable, SCRIPT_PATH, "--dry-run"],
        capture_output=True, text=True, cwd=PROJECT_ROOT
    )
    assert result.returncode == 0, f"dry-run exited {result.returncode}: {result.stderr}"
    assert "DRY RUN" in result.stdout or "dry-run" in result.stdout.lower(), \
        "dry-run output must indicate dry-run mode"
    # Should mention what it will query
    assert any(term in result.stdout.lower() for term in [
        "measurement", "field", "bucket", "schema"
    ]), "dry-run output must describe planned queries"


def test_discover_script_handles_missing_env():
    """Running discover_schema.py without .env must print guidance, not crash."""
    # Temporarily rename .env if it exists
    env_path = os.path.join(PROJECT_ROOT, ".env")
    had_env = os.path.exists(env_path)
    if had_env:
        os.rename(env_path, env_path + ".bak")
    try:
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH, "--dry-run"],
            capture_output=True, text=True, cwd=PROJECT_ROOT
        )
        assert result.returncode == 0, f"Missing .env caused crash: {result.stderr}"
        # Should print guidance
        assert ".env" in result.stdout or "env" in result.stdout.lower(), \
            "Should mention .env file when missing"
    finally:
        if had_env:
            os.rename(env_path + ".bak", env_path)


# ---------------------------------------------------------------------------
# requirements.txt
# ---------------------------------------------------------------------------

def test_requirements_txt_exists():
    """requirements.txt must exist with influxdb-client and python-dotenv."""
    assert os.path.exists(REQUIREMENTS_PATH), f"requirements.txt not found"
    with open(REQUIREMENTS_PATH) as f:
        content = f.read()
    assert "influxdb-client" in content, "requirements.txt missing influxdb-client"
    assert "python-dotenv" in content, "requirements.txt missing python-dotenv"


# ---------------------------------------------------------------------------
# Run if executed directly
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_functions = [
        test_dw_1_4_env_template_has_org,
        test_dw_1_1_env_template_has_measurement,
        test_dw_1_2_env_template_has_distance_field,
        test_dw_1_3_env_template_has_turbidity_field,
        test_dw_1_5_env_template_connection_vars,
        test_dw_1_5_env_template_all_vars_present,
        test_discover_script_exists,
        test_discover_script_dry_run_flag,
        test_discover_script_dry_run_output,
        test_discover_script_handles_missing_env,
        test_requirements_txt_exists,
    ]

    failures = 0
    for test_fn in test_functions:
        name = test_fn.__name__
        try:
            test_fn()
            print(f"  PASS  {name}")
        except (AssertionError, Exception) as e:
            print(f"  FAIL  {name}: {e}")
            failures += 1

    print(f"\n{'=' * 40}")
    if failures:
        print(f"FAILED: {failures}/{len(test_functions)} tests")
        sys.exit(1)
    else:
        print(f"ALL PASSED: {len(test_functions)}/{len(test_functions)} tests")
