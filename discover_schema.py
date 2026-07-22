#!/usr/bin/env python3
"""Discover InfluxDB schema for water reservoir monitoring.

Queries InfluxDB (hp2:8086) to find measurement names, field names,
field types, and sample values for distance and turbidity sensors.

Usage:
    python discover_schema.py --dry-run        # Print planned queries (default)
    python discover_schema.py --execute        # Run against live InfluxDB
"""

import argparse
import json
import os
import sys
from pathlib import Path


def load_env_vars():
    """Load env vars from .env file or os.environ."""
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(env_path)
        except ImportError:
            print("[WARN] python-dotenv not installed, reading os.environ only")
    else:
        print("  [WARN] No .env file found.")
        print("  [INFO] Copy .env.template to .env and fill in values, then re-run.")

    return {
        "url": os.environ.get("INFLUXDB_URL", "http://hp2:8086"),
        "token": os.environ.get("INFLUXDB_TOKEN", ""),
        "org": os.environ.get("INFLUXDB_ORG", ""),
        "bucket": os.environ.get("INFLUXDB_BUCKET", "my-bucket"),
    }


def print_schema_suggestions(schema):
    """Print instructions for updating .env.template with discovered values."""
    print("\n" + "=" * 50)
    print("  DISCOVERED SCHEMA")
    print("=" * 50)

    measurements = schema.get("measurements", [])
    sample_fields = schema.get("sample_fields", {})

    print(f"\n  Measurements found: {len(measurements)}")
    for m in measurements:
        print(f"    - {m}")

    print(f"\n  Fields from sample data:")
    for field in sample_fields:
        print(f"      {field['key']}: {field['type']}")

    print("\n  Next steps:")
    print("  1. Fill in .env.template with the discovered values")
    print("  2. Copy .env.template -> .env for the dashboard")
    print("=" * 50)


def dry_run(args):
    """Print what would be queried without making network calls."""
    env_vars = load_env_vars()
    print("=" * 50)
    print("  DRY RUN - Schema Discovery Plan")
    print("=" * 50)
    print(f"\n  Target: {env_vars['url']}")
    print(f"  Bucket: {env_vars['bucket']}")
    print(f"  Token:  {'[SET]' if env_vars['token'] else '[MISSING]'}")
    if not env_vars["token"]:
        print("\n  [!] Set INFLUXDB_TOKEN in .env before --execute")
    if not env_vars["org"]:
        print("\n  [!] Set INFLUXDB_ORG in .env before --execute")
    print("\n  FLUX queries that will run:")
    print(f'  from(bucket: "{env_vars["bucket"]}")')
    print("    |> range(start: -24h)")
    print("    |> limit(n: 10)")
    print("\n  Output: measurement names, field keys, types, sample values")
    print("=" * 50)


def execute(args):
    """Run actual FLUX queries against InfluxDB."""
    env_vars = load_env_vars()

    if not env_vars["token"]:
        print("[ERROR] INFLUXDB_TOKEN not set. Fill .env or env vars first.")
        sys.exit(1)
    if not env_vars["org"]:
        print("[ERROR] INFLUXDB_ORG not set. Fill .env or env vars first.")
        sys.exit(1)

    print("=" * 50)
    print("  EXECUTE - Schema Discovery")
    print("=" * 50)

    try:
        from influxdb_client import InfluxDBClient
    except ImportError:
        print("[ERROR] influxdb-client not installed.")
        print("[INFO]  Run: pip install -r requirements.txt")
        sys.exit(1)

    client = InfluxDBClient(url=env_vars["url"], token=env_vars["token"])
    query_api = client.query_api()
    org = env_vars["org"]
    bucket = env_vars["bucket"]

    results = {
        "measurements": [],
        "sample_fields": {},
        "sample_rows": [],
        "errors": [],
    }

    # 1. Sample data (last 24h, 10 rows) to see ALL fields at once
    print("\n  [1/3] Sampling data from bucket...")
    sample_query = f'''from(bucket: "{bucket}")
  |> range(start: -24h)
  |> limit(n: 10, offset: 0)'''
    try:
        tables = query_api.query(sample_query, org=org)
        all_field_keys = set()
        field_types = {}
        measurements = set()
        for table in tables:
            for row in table.records:
                field = row.get_field()
                measurements.add(row.get_measurement())
                all_field_keys.add(field)
                field_types[field] = type(row.get_value()).__name__

        results["measurements"] = sorted(measurements)
        results["sample_fields"] = [
            {"key": k, "type": t} for k, t in field_types.items()
        ]
        results["sample_rows"] = sorted(all_field_keys)
        print(f"    Measurements: {results['measurements']}")
        print(f"    Fields: {list(field_types.keys())}")
        print(f"    Types: {field_types}")
    except Exception as e:
        err_msg = f"Query failed: {e}"
        print(f"    [ERROR] {err_msg}")
        results["errors"].append(err_msg)

    # 2. Unique measurement names via FLUX
    print("\n  [2/3] Listing all unique measurements...")
    meas_query = f'''from(bucket: "{bucket}")
  |> range(start: -7d)
  |> keep(columns: ["_measurement"])
  |> distinct(column: "_measurement")'''
    try:
        tables = query_api.query(meas_query, org=org)
        measurements_list = set()
        for table in tables:
            for row in table.records:
                measurements_list.add(str(row.get_value()))
        if measurements_list:
            results["measurements"] = sorted(measurements_list)
        print(f"    Measurements: {results['measurements']}")
    except Exception as e:
        results["errors"].append(f"Measurement listing failed: {e}")
        print(f"    [ERROR] {e}")

    # 3. Unique field values (e.g. turbidity states)
    print("\n  [3/3] Checking field value samples...")
    type_query = f'''from(bucket: "{bucket}")
  |> range(start: -24h)
  |> keep(columns: ["_field", "_value"])
  |> limit(n: 20)'''
    try:
        tables = query_api.query(type_query, org=org)
        value_counts = {}
        for table in tables:
            for row in table.records:
                field = row.get_field()
                value_counts.setdefault(field, []).append((
                    row.get_value(), type(row.get_value()).__name__
                ))
        results["field_value_samples"] = {
            k: list(set((str(v), t) for v, t in vals))[:5]
            for k, vals in value_counts.items()
        }
        print(f"    Field samples: {results['field_value_samples']}")
    except Exception as e:
        results["errors"].append(f"Type check failed: {e}")
        print(f"    [ERROR] {e}")
    finally:
        client.close()

    # Print results
    print_schema_suggestions(results)
    print("\n  JSON output:")
    print(json.dumps(results, indent=2, default=str))

    # Write findings to a file for reference
    output_path = Path(__file__).parent / "discovered_schema.json"
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\n  Saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Discover InfluxDB schema for water reservoir")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned queries without network calls (default)",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Run queries against live InfluxDB",
    )
    args = parser.parse_args()

    if args.execute:
        execute(args)
    else:
        dry_run(args)


if __name__ == "__main__":
    main()
