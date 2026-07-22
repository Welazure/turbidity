# Discovery + Design: Phase 2 - Build Streamlit Dashboard

## Files Found
- `.env` — Connection secrets (already populated)
- `.env.template` — Schema + template vars (from Phase 1)
- `requirements.txt` — Has influxdb-client, python-dotenv
- `test_phase1.py` — Structural tests for Phase 1
- `discover_schema.py` — Schema discovery script (Phase 1)

## Current State
- Schema discovered: measurement=`water_quality`, fields=`distance_cm` (float), `turbidity_state` (float: 0.0=clear, 1.0=turbid)
- No Streamlit app exists
- requirements.txt missing streamlit, altair, openai
- No data access layer separated from UI

## Gaps
- No testable separation between InfluxDB queries and Streamlit UI
- No pandas dependency declared (needed for data manipulation)
- Altair chart overlay logic needs design

## Code Standards
No code-standards.md found. Project conventions from Phase 1:
- Python with minimal deps
- .env for secrets
- Test files use assert-based test runner (no pytest)

## Test Infrastructure
Test pattern from Phase 1: standalone `test_phase*.py` with `__main__` runner using assert statements. No pytest. Tests work without live InfluxDB (mock client).

**Decision:** Follow same pattern. Mock `influxdb_client.InfluxDBClient` to test query logic and data transformation. Streamlit UI logic tested for structural wiring only (cannot test st.* calls in headless mode easily).

## DW Verification

| DW-ID | Done-When Item | Status | Test Cases |
|-------|---------------|--------|------------|
| DW-2.1 | App connects to InfluxDB and loads data | COVERED | `test_dw_2_1_query_returns_dataframe`: Mock InfluxDB returns FluxTable, `query_data()` returns non-empty DataFrame with expected columns |
| DW-2.2 | Status cards show latest distance and turbidity state | COVERED | `test_dw_2_2_latest_values`: `get_latest_values()` returns correct last row dict with `distance_cm` and `turbidity_state` |
| DW-2.3 | Line chart shows distance over time with colored scatter markers overlaying turbidity state (green=clear, red=turbid) | COVERED | `test_dw_2_3_chart_data_structure`: DataFrame columns include distance_cm and turbidity_state, chart_data() properly separates null turbidity rows |
| DW-2.4 | Time range selector works | COVERED | `test_dw_2_4_time_range_passed_to_query`: `query_data()` passes time range as `range()` argument in FLUX query |
| DW-2.5 | .env template exists (no real secrets committed) | COVERED | `test_dw_2_5_env_template_exists`: `.env.template` file exists, contains required vars |
| DW-2.6 | Empty state handled (no data in range shows message) | COVERED | `test_dw_2_6_empty_data_returns_empty_dataframe`: query returns no records, `query_data()` returns empty DataFrame |
| DW-2.7 | Error state handled (connection failure shows error, doesn't crash) | COVERED | `test_dw_2_7_connection_error_raises_custom_exception`: InfluxDBClient init raises, `query_data()` raises `InfluxDBError` |
| DW-2.8 | Auto-refresh toggle works (data refreshes on interval when enabled) | COVERED | `test_dw_2_8_auto_refresh_config`: Config dict exported with refresh_interval_secs and default state |

**All items COVERED:** YES

## Design Decisions

### Architecture: Separate Data Layer from UI
Two modules instead of monolithic app.py:

- **`influx.py`** — Data layer: InfluxDB queries, data transformation, error wrapping. Testable without Streamlit.
- **`app.py`** — UI layer: Streamlit components, status cards, chart, controls. Uses influx.py.

**Why not one file?** Tests can mock influx.py's queries. Streamlit's `st.*` calls are hard to test outside Streamlit. Separation lets tests cover 100% of data logic without Streamlit runtime.

### Query Strategy: FLUX pivot
Use FLUX `pivot()` to reshape InfluxDB rows into columns in one query:
```
from(bucket)
  |> range(start: $time_range)
  |> filter(measurement + fields)
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> keep(columns: ["_time", "distance_cm", "turbidity_state"])
  |> sort(columns: ["_time"])
```
Simpler than post-query pivot. Single network call. DataFrame-ready.

### Chart: Altair layered chart
Line for distance + scatter for turbidity overlay. Altair handles color scale mapping: 0.0->green, 1.0->red.

### Auto-refresh: Streamlit st.autorefresh
`st.markdown('<meta http-equiv="refresh" ...>')` is fragile. Use `st.empty()` container + `time.sleep()` loop with toggle check, or `experimental_autorefresh`. For simplicity, use a toggle that controls a st.empty() with st.rerun() calling time.sleep().

### Error Handling Chain
- `InfluxDBClient()` init caught -> `InfluxDBError`
- `query_api.query()` call caught -> `InfluxDBError`
- `app.py` wraps calls in try/except -> `st.error()` display
- No Streamlit runtime crash on any InfluxDB failure

## Prerequisites
- [x] .env exists with real InfluxDB credentials
- [x] .env.template exists with schema vars
- [x] influxdb-client, python-dotenv installed
- [ ] streamlit, pandas, altair, openai need pip install (added to requirements.txt)

## Recommendation
BUILD
- Create `influx.py` — data layer with query_data(), get_latest_values()
- Create `app.py` — Streamlit dashboard with all UI components
- Create `test_phase2.py` — tests mocking InfluxDB client
- Update `requirements.txt` — add streamlit, pandas, altair, openai
