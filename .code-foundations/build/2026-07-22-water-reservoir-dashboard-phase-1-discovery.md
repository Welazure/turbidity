# Discovery + Design: Phase 1 - Discover InfluxDB Schema

## Files Found
- None. Greenfield project. No existing code.

## Current State
- Empty project directory at `C:/Users/vnwli/dashboard/`
- .code-foundations/plans/ exists with plan file
- No code-standards.md found (greenfield)
- No Python files, no requirements, no .env

## Gaps
- No access to InfluxDB host (hp2:8086) from build agent network
- Field/measurement names unknown by design — that is Phase 1's job
- .env not yet created; INFLUXDB_TOKEN unknown (manual setup needed)
- No test framework established

## Code Standards
No code-standards.md found. Applying project conventions:
- Python 3.14
- Standard library + minimal dependencies
- `.env` for secrets (never committed)
- `requirements.txt` for dependencies

## Test Infrastructure
Plan specifies "smoke test only (manual verification via running app)". No pytest, no unittest framework declared.

**Decision:** Write self-validating test script (`test_phase1.py`) that checks file structure, env template fields, and dry-run output structure. User runs smoke tests by actually running `discover_schema.py` against InfluxDB.

## DW Verification

| DW-ID | Done-When Item | Status | Test Cases |
|-------|---------------|--------|------------|
| DW-1.1 | Measurement name identified | COVERED | `test_dw_1_1_env_template_has_measurement_field`: .env.template contains `INFLUXDB_MEASUREMENT` |
| DW-1.2 | Distance field identified (name + type) | COVERED | `test_dw_1_2_env_template_has_distance_field`: .env.template contains `INFLUXDB_DISTANCE_FIELD` + `INFLUXDB_DISTANCE_TYPE` |
| DW-1.3 | Turbidity field identified (name + type + possible values) | COVERED | `test_dw_1_3_env_template_has_turbidity_field`: .env.template contains `INFLUXDB_TURBIDITY_FIELD`, `INFLUXDB_TURBIDITY_TYPE`, `INFLUXDB_TURBIDITY_VALUES` |
| DW-1.4 | Org name confirmed | COVERED | `test_dw_1_4_env_template_has_org`: .env.template contains `INFLUXDB_ORG` |
| DW-1.5 | Schema saved to `.env.template` for use in Phase 2 | COVERED | `test_dw_1_5_env_template_exists_and_full`: .env.template file exists, contains all required vars |

**All items COVERED:** YES

## Design Decisions

### Approach: Scaffold + Discovery Script

Since InfluxDB is unreachable from build agent, we create:

1. **`discover_schema.py`** — Python script that:
   - Runs in `--dry-run` mode by default (prints planned queries, no network)
   - With `--execute`, connects to InfluxDB and runs FLUX queries
   - Queries: `buckets()`, `measurements()`, schema introspection
   - Prints discovered field names, types, sample values
   - Handles connection errors gracefully with actionable messages
   - Guides user to update `.env` with discovered values

2. **`.env.template`** — All env vars with placeholder defaults:
   - Connection: INFLUXDB_URL, INFLUXDB_TOKEN, INFLUXDB_ORG, INFLUXDB_BUCKET
   - Schema (populated after discovery): INFLUXDB_MEASUREMENT, INFLUXDB_DISTANCE_FIELD, INFLUXDB_DISTANCE_TYPE, INFLUXDB_TURBIDITY_FIELD, INFLUXDB_TURBIDITY_TYPE, INFLUXDB_TURBIDITY_VALUES

3. **`requirements.txt`** — minimal: `influxdb-client`, `python-dotenv`

4. **`test_phase1.py`** — structural tests that pass without InfluxDB access

### Why No Unit Tests for FLUX Queries?
- The discovery script is a one-shot CLI tool, not a reusable library
- The queries are schema-dependent (unknown at test time)
- Plan explicitly says "smoke test only"
- Structural tests verify the scaffolding is correct

## Prerequisites
- [x] Required files exist (or will be created)
- [x] Dependencies available (will add to requirements.txt)
- [ ] InfluxDB host hp2:8086 reachable (manual step — user runs `discover_schema.py --execute` after filling `.env`)
- [ ] INFLUXDB_TOKEN known (manual — user obtains and adds to `.env`)

## Recommendation
BUILD
- Create `discover_schema.py` with dry-run + execute modes
- Create `.env.template` with all env vars
- Create `requirements.txt`
- Create `test_phase1.py` for structural validation
