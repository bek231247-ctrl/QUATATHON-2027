# TRACE Lite — Backend

FastAPI service aligned with `CASE.md` and backward compatible with `contracts/api.json` v0.1.0 for CSV transaction ingestion, validation, normalization, aggregation, explainable risk scoring (`0..100`), and `results.csv` export.

## Quick Start

From the repository root:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

> Note: `multipart/form-data` parsing uses Python's standard library (`email.parser.BytesParser`), so CSV upload works even without `python-multipart` installed.

## Risk Scale & Levels (`CASE.md`)

- `risk_score`: integer `0..100`
- `risk_level`:
  - `low`: `0–39`
  - `medium`: `40–69`
  - `high`: `70–100`
- Alert threshold: `70` (`flagged_transactions` and `edges[].is_suspicious`)
- Every transaction and every account includes **1–3** human-readable `reasons` (`code`, `severity`, `message`).

## Supported Input CSV Formats

1. **Official `CASE.md` schema** (auto-detected):
   - Required columns: `transaction_id`, `timestamp`, `sender_account`, `receiver_account`, `amount`, `channel`, `city`, `sender_account_age_days`
   - `currency` defaults to `KZT` if omitted.
   - `timestamp` supports both `YYYY-MM-DD HH:MM:SS` and ISO-8601 (`...Z` / `+05:00`).
2. **Legacy `contracts/api.json` v0.1.0 schema** (backward compatible):
   - Required columns: `tx_id`, `timestamp`, `from_account`, `to_account`, `amount`, `currency`
   - Optional columns: `channel`, `mcc`, `description`, `city`, `sender_account_age_days`.

## Endpoints

### `GET /health`
Returns server status, contract version, `risk_scale` (`"0-100"`), `alert_threshold` (`70`), whether `fraud_engine/` is connected, and whether a sample CSV file (`contracts/sample_transactions.csv` or root `transactions.csv`) exists.

### `POST /api/analyze[?save_results=true]`
Accepts either:
- `application/json`: `{"use_sample": true}`
  - Loads in order: `transactions.csv` (repo root) → `contracts/sample_transactions.csv` → built-in `backend/sample_data.py`.
- `multipart/form-data`: field `file` containing a UTF-8 CSV.

Returns `job_id`, `summary` (including `total_amount`), `transactions`, `accounts` (including `risk_level` and `reasons`), and `edges`. Caches the job in memory so `results.csv` exports match the API scores verbatim.

### `GET /api/results.csv[?job_id=...]`
Downloads `results.csv` with exact header `transaction_id,risk_score` for the latest (or specified) analysis job.

### `POST /api/results/save[?job_id=...]`
Also accepts optional JSON body `{"job_id": "..."}`. Writes `results.csv` into the repository root and returns saved metadata (`status`, `job_id`, `path`, `rows`, `flagged_transactions`, `alert_threshold`).

## CLI Export (`results.csv`)

```powershell
# Use default sample source (transactions.csv -> contracts/sample_transactions.csv -> fallback)
python -m backend.results_exporter

# Or specify an explicit CSV and output path
python -m backend.results_exporter transactions.csv --output results.csv
```

## Example Requests

```powershell
# Sample dataset
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/analyze -ContentType "application/json" -Body '{"use_sample": true}'

# Download results.csv
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8000/api/results.csv

# Save results.csv to repo root
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/results/save

# CSV upload (curl.exe)
curl.exe -X POST http://127.0.0.1:8000/api/analyze -F "file=@transactions.csv"
```

## `fraud_engine/` Integration Hook

`backend/engine_adapter.py` automatically connects to `fraud_engine` when it exposes either:
- `fraud_engine.analyze(transactions: list[dict]) -> dict` (full `AnalyzeResponse` payload), or
- `fraud_engine.analyze(transactions: list[dict]) -> list[dict]` (scored transaction objects aggregated by the backend), or
- `fraud_engine.score_transactions(...)` with the same signature.

When `fraud_engine/` is not present, the backend runs deterministic explainable rules on the `0..100` scale (with `sender_account_age_days` capped so age/city/channel alone never produces `high` risk ≥ 70).

## Tests

```powershell
python -m pytest backend/tests -v
```
