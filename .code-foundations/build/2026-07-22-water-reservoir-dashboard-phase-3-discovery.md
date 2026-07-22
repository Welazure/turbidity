# Discovery + Design: Phase 3 - LLM Summary Button

## Files Found
- `app.py` — Streamlit dashboard (149 lines, existing Phase 2)
- `influx.py` — InfluxDB data layer (140 lines, existing Phase 2)
- `requirements.txt` — already includes `openai`
- `.env.template` — already has `OLLAMA_URL` and `OLLAMA_MODEL`
- `test_phase2.py` — existing tests (500 lines, reference pattern)
- No `test_phase3.py` exists yet

## Current State
Phase 1 discovered schema (water_quality, distance_cm, turbidity_state).
Phase 2 built dashboard with status cards, Altair chart, time range selector, auto-refresh.
`openai` package already in requirements.txt.
`.env.template` already has OLLAMA_URL (http://gx10-ai:11434/v1) and OLLAMA_MODEL (deepseek-r1:latest).
No LLM module exists — nothing to extend, only add.

## Gaps
- No `influx.py` function for LLM summary generation — needs new `generate_summary()` or similar
- No UI controls in app.py for summary generation — needs button + period selector
- No test file for Phase 3 — needs `test_phase3.py`

## Code Standards
- From codebase patterns: use `@st.cache_data`, separate concerns, mock external deps in tests
- Test pattern: mock external HTTP calls (influxdb_client, openai), no live dependencies
- Structure: tests reference DW-IDs in names, use `unittest.mock.patch`

## Test Infrastructure
- pytest-style manual runner in `test_phase2.py` with `unittest.mock`
- External deps mocked via `patch.dict` on env + `patch` on module imports
- No live InfluxDB or Ollama in tests

## DW Verification

| DW-ID | Done-When Item | Status | Test Cases |
|-------|---------------|--------|------------|
| DW-3.1 | Button + period selector visible in dashboard | COVERED | `test_dw_3_1_ui_elements_exist` — checks app.py source for period selector UI code and generate button |
| DW-3.2 | Clicking button queries InfluxDB for that period | COVERED | `test_dw_3_2_queries_influxdb` — mocks openai, verifies influx query is called with correct period hours |
| DW-3.3 | Data sent to Ollama, response displayed | COVERED | `test_dw_3_3_calls_ollama` — verifies openai client is called with correct model and prompt, streaming is enabled |
| DW-3.4 | Loading state during LLM response | COVERED | `test_dw_3_4_loading_state` — checks app.py source for st.spinner or loading indicator around LLM call |
| DW-3.5 | Error state if Ollama unreachable | COVERED | `test_dw_3_5_error_handling` — verifies openai APIConnectionError is caught and error message displayed |

**All items COVERED:** YES

## Design Decisions

### Decision: Where to put LLM generation logic?
**Two approaches considered:**

1. **Single function in influx.py** — add `generate_summary()` that takes data + period_label, builds prompt, calls OpenAI client, returns generator of chunks. Simplest: one function, one import.
2. **New module `summary.py`** — separate module with `build_prompt()`, `call_ollama()`, `render_summary()`. More modular but adds a file.

**Chosen: Approach 1 — single function in influx.py.**
Rationale: Phase 3 is a single feature addition. `influx.py` already has the config/data flow. The function is ~20 lines. Adding a module is over-engineering for a one-shot dashboard feature. The function takes data and config, returns a generator — clean interface.

**Interface:**
```python
def generate_summary(dataframe, config, period_label):
    """Query Ollama for summary. Returns generator of response chunks."""
```

### Decision: Period mapping
Daily = 24h, Weekly = 168h, Monthly = 720h (30 days). Reuse TIME_RANGES for daily/weekly, add MONTHLY for monthly. Simple dict lookup in UI.

### Decision: UI placement
Add a new section after the chart in `render_dashboard()`. One row with:
- `st.selectbox` for period selector
- `st.button` to trigger generation
- `st.expander` or conditional section for the response
- Use `st.write_stream` for streaming display
- `st.spinner` for loading state

### Decision: Data sent to LLM
Limit data points to 50 most recent rows (avoid prompt bloat). Include:
- Period label
- Summary stats: min/max/mean distance, turbidity clear/turbid counts/events
- Last 50 data points as formatted text

## Prerequisites
- [x] InfluxDBConfig available for config
- [x] query_data available for fetching data
- [x] openai library in requirements.txt
- [x] .env.template has OLLAMA_URL and OLLAMA_MODEL

## Recommendation
BUILD
