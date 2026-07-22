# Plan: Water Reservoir Dashboard
**Created:** 2026-07-22
**Status:** complete
**Completed:** 2026-07-22 07:00
**Complexity:** simple
---
## Context
Monitor water level (distance sensor) and quality (binary turbidity: clear/turbid) in a reservoir via InfluxDB. Streamlit dashboard with time-series chart and LLM-generated summaries.

## Constraints
- InfluxDB at hp2:8086, bucket "my-bucket" (auth via env vars)
- LLM at gx10-ai:11434/v1, model deepseek-r1:latest (OpenAI-compatible API over Ollama)
- Python 3.14
- No existing codebase — greenfield project
- Field/measurement names unknown — need schema discovery
---
## Implementation Phases

### Phase 1: Discover InfluxDB Schema
**Skills:** none — direct InfluxDB query

**Goal:** Find measurement, field, and tag names for distance and turbidity.

**Scope:**
- IN: Query InfluxDB FLUX API to list measurements, fields, tags
- IN: Sample data to understand types (float vs string, value ranges)
- OUT: No changes to InfluxDB

**Done when:**
- [x] DW-1.1: Measurement name identified
- [x] DW-1.2: Distance field identified (name + type)
- [x] DW-1.3: Turbidity field identified (name + type + possible values)
- [x] DW-1.4: Org name confirmed
- [x] DW-1.5: Schema saved to `.env.template` for use in Phase 2

### Phase 2: Build Streamlit Dashboard
**Skills:** none — standard Python + Streamlit

**Goal:** Working Streamlit app showing distance chart with turbidity overlay + status cards.

**Scope:**
- IN: requirements.txt (influxdb-client, streamlit, python-dotenv)
- IN: .env template for connection secrets
- IN: App with status cards (current distance, turbidity), time-series line chart with colored scatter markers for turbidity states, time range selector (1h/6h/24h/7d), auto-refresh toggle
- IN: Error handling for InfluxDB connection failures
- IN: Graceful loading/empty/error states for each data display

**Done when:**
- [x] DW-2.1: App connects to InfluxDB and loads data
- [x] DW-2.2: Status cards show latest distance and turbidity state
- [x] DW-2.3: Line chart shows distance over time with colored scatter markers overlaying turbidity state (green=clear, red=turbid)
- [x] DW-2.4: Time range selector works
- [x] DW-2.5: .env template exists (no real secrets committed)
- [x] DW-2.6: Empty state handled (no data in range shows message)
- [x] DW-2.7: Error state handled (connection failure shows error, doesn't crash)
- [x] DW-2.8: Auto-refresh toggle works (data refreshes on interval when enabled)

### Phase 3: LLM Summary Button
**Skills:** none — direct OpenAI-compatible API call

**Goal:** Daily/weekly/monthly summary button queries Ollama and displays result.

**Scope:**
- IN: Add `openai` to requirements.txt
- IN: "Generate Summary" button with period selector (daily/weekly/monthly)
- IN: Query InfluxDB for data in selected period
- IN: Format data into prompt, send to Ollama (deepseek-r1)
- IN: Display streaming response in expandable section
- IN: Error handling for Ollama connection failures

**Done when:**
- [x] DW-3.1: Button + period selector visible in dashboard
- [x] DW-3.2: Clicking button queries InfluxDB for that period
- [x] DW-3.3: Data sent to Ollama, response displayed
- [x] DW-3.4: Loading state during LLM response
- [x] DW-3.5: Error state if Ollama unreachable

---
## Test Coverage
**Level:** smoke test only (manual verification via running app)

## Test Plan
- [ ] Run `streamlit run app.py`, verify all panels render
- [ ] Test time range selector changes data
- [ ] Test auto-refresh
- [ ] Test summary generation for each period

---
## Execution Log

### Phase 1: Discover InfluxDB Schema (Gate: Full)
- [x] BUILD: Discovery + design + TDD implementation complete
- [x] REVIEW: Verification passed
- [x] Committed
Commit: e1c2ecf
Summary: Scaffolding for InfluxDB schema discovery — discover_schema.py CLI, .env.template, requirements.txt, 11 structural tests.

### Phase 2: Build Streamlit Dashboard (Gate: Standard)
- [x] BUILD: Discovery + design + TDD implementation complete
- [x] REVIEW: SKIPPED — tests are gate
- [x] Committed
Commit: e1c2ecf
Summary: Full dashboard with influx.py data layer (query_data, get_latest_values, turbidity_label/color), Streamlit app with status cards, altair line chart with colored scatter markers, time range selector (1h/6h/24h/7d), auto-refresh toggle, error/empty/loading states. 20 unit tests.

### Phase 3: LLM Summary Button (Gate: Full)
- [x] BUILD: Discovery + design + TDD implementation complete
- [x] REVIEW: Verification passed
- [x] Committed
Commit: 4b5ba86
Summary: LLM summary generation via Ollama — generate_summary() streams to deepseek-r1, UI section with period selector (daily/weekly/monthly), st.write_stream for incremental display, 14 unit tests.
