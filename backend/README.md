# TRACE Lite — Backend

FastAPI service implementing `contracts/api.json` v0.1.0 for CSV transaction ingestion, validation, normalization, aggregation, and fraud scoring integration.

## Quick Start

From the repository root:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

> Note: `multipart/form-data` parsing uses Python's standard library (`email.parser.BytesParser`), so CSV upload works even without `python-multipart` installed.

## Endpoints

### `GET /health`
Returns server status, contract version, whether `fraud_engine/` is connected, and whether `contracts/sample_transactions.csv` exists.

### `POST /api/analyze`
Accepts either:
- `application/json`: `{"use_sample": true}`
  - Reads `contracts/sample_transactions.csv` if present, otherwise falls back to `backend/sample_data.py`.
- `multipart/form-data`: field `file` containing a UTF-8 CSV with required columns:
  `tx_id`, `timestamp`, `from_account`, `to_account`, `amount`, `currency`
  (optional: `channel`, `mcc`, `description`).

Returns `job_id`, `summary`, `transactions`, `accounts`, and `edges` strictly matching `contracts/api.json`.

## Example Requests

```powershell
# Sample dataset
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/analyze -ContentType "application/json" -Body '{"use_sample": true}'

# CSV upload (curl.exe)
curl.exe -X POST http://127.0.0.1:8000/api/analyze -F "file=@path/to/transactions.csv"
```

## `fraud_engine/` Integration Hook

`backend/engine_adapter.py` automatically connects to `fraud_engine` when it exposes either:
- `fraud_engine.analyze(transactions: list[dict]) -> dict` (full `AnalyzeResponse` payload), or
- `fraud_engine.analyze(transactions: list[dict]) -> list[dict]` (scored transaction objects aggregated by the backend), or
- `fraud_engine.score_transactions(...)` with the same signature.

When `fraud_engine/` is not present, the backend returns deterministic SHA-256 placeholder risk scores with `reasons: []`.

## Tests

```powershell
python -m pytest backend/tests -v
```
