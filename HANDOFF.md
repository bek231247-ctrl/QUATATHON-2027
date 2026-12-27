# HANDOFF.md

## Current State
- Status: `fraud_engine/` merged into `main` and connected to `backend/` (`fraud_engine_connected: true`, `0..100` risk scale, alert threshold `70`); `contracts/api.json` v0.1.0 untouched.
- Sample data: official `transactions.csv` in repo root is active first (`transactions.csv` → `contracts/sample_transactions.csv` → `backend/sample_data.py`; `sample_file_present: true`); root `results.csv` generated from it (1000 rows, 24 flagged `>= 70`).

## Log
- **[Init]** Created `AGENTS.md`, `contracts/api.json`, and folder boundaries (`frontend/`, `fraud_engine/`, `backend/`).
- **[Role Swap]** Backend moved to owner (Antigravity); frontend reassigned to Friend 2 (Claude Code).
- **[Backend MVP]**
  - Implemented FastAPI server in `backend/` with `POST /api/analyze` (`multipart/form-data` `file` + JSON `{"use_sample": true}`), `GET /health`, CORS (`*`), strict CSV validation/normalization, and Pydantic validation against `contracts/api.json` v0.1.0.
  - Parses `multipart/form-data` with Python stdlib (`email.parser.BytesParser`), so uploads work even without `python-multipart` installed.
  - Added deterministic fallback scorer (`reasons: []`) and `fraud_engine/` adapter seam (`fraud_engine.analyze` / `fraud_engine.score_transactions`) in `backend/engine_adapter.py`.
  - Since `contracts/sample_transactions.csv` is still pending, `use_sample: true` falls back to `backend/sample_data.py` and switches to `contracts/sample_transactions.csv` automatically once committed.
  - Verified: `python -m pytest backend/tests -v` (11 passed) and live `uvicorn` smoke check on `127.0.0.1:8000` (`job_4ba3f59d4228`, 12 tx, 6 accounts, 10 edges).
  - Run: `python -m uvicorn backend.main:app --reload --port 8000`. No contract changes made.
- **[Backend CASE.md Alignment]**
  - Dual CSV schema auto-detection in `backend/csv_loader.py`: official `CASE.md` columns (`transaction_id`, `timestamp`, `sender_account`, `receiver_account`, `amount`, `channel`, `city`, `sender_account_age_days`, default `KZT`) + full backward compatibility with legacy v0.1.0 columns (`tx_id`, `from_account`, `to_account`, `currency`).
  - Migrated `risk_score` to integer `0..100` (`low 0–39`, `medium 40–69`, `high 70–100`, alert threshold `70`) with 1–3 Russian `reasons` on both transactions and accounts in `backend/engine_adapter.py` (age/city/channel capped so they alone cannot produce `high` risk ≥ 70).
  - Added `results.csv` exporter (`backend/results_exporter.py` CLI + `save_results_csv` helper), `GET /api/results.csv`, `POST /api/results/save`, and `POST /api/analyze?save_results=true` backed by an in-memory job cache (bounded to 20 jobs) so exported scores match UI/API exactly.
  - **Contract note (proposal for `v0.2.0`):** `contracts/api.json` v0.1.0 was NOT edited directly. Backend now emits integer `risk_score` (`0..100`) and additive fields: `summary.total_amount`, `transactions[].transaction_id/channel/city/sender_account_age_days`, and `accounts[].risk_level/reasons`. Frontend/fraud_engine owners should align on these before freezing `v0.2.0`.
  - Updated `backend/sample_data.py` to `CASE.md` format (`use_sample: true` checks `contracts/sample_transactions.csv` → `transactions.csv` → `backend/sample_data.py`).
  - Verified: `python -m pytest backend/tests -v` (15 passed) and live `uvicorn` smoke check (`GET /health`, `POST /api/analyze`, `GET /api/results.csv`).
- **[Docs Sync]** Synced folder ownership in `AGENTS.md` (`backend/` -> Antigravity, `fraud_engine/` -> Friend 1, `frontend/` -> Friend 2) to match `CLAUDE.md` and `HANDOFF.md`. No changes to `contracts/api.json`.
- **[Fraud Engine]** (`feat/fraud-engine`)
  - Done: `fraud_engine/` with `analyze()` / `score_transactions()`, 0–100, alert 70, 1–3 Russian reasons; own rule `CYCLE_RETURN`. Rules and weights: `fraud_engine/README.md`.
  - Contract: no changes to `contracts/api.json` or `backend/`; accounts/edges are still aggregated by backend. New reason codes: `CYCLE_RETURN`, `PASS_THROUGH_SOURCE`.
  - Verified: 8 engine unit tests (Python from Blender 4.5). `backend/tests` NOT run (no FastAPI/pytest on this machine).
  - Open: `transactions.csv` is missing, so `results.csv` is not generated and weights are not tuned on the 1000-row demo file.
- **[Backend Engine Adapter Audit]**
  - Checked `origin/feat/fraud-engine` (`8265d0f`): `fraud_engine/` is not merged into `main` yet (`fraud_engine_connected: false` on `main`), but its `analyze`/`score_transactions` interface (`0..100`, `low`/`medium`/`high`, 1–3 Russian `reasons` including `CYCLE_RETURN`, `PASS_THROUGH_SOURCE`, `NORMAL_ACTIVITY`) is verified compatible with `backend/engine_adapter.py`.
  - Hardened `backend/engine_adapter.py`: `REPO_ROOT` `sys.path` safety, `try/except` fallback on engine import/runtime/shape errors, alias & metadata backfill (`sender_account`/`receiver_account`, `transaction_id`/`tx_id`), `risk_score` clamping + `risk_level` sync, strict 1–3 `reasons` normalization on transactions and accounts, and dict-response normalization.
  - Verified: `python -m pytest backend/tests -v` (19 passed) + live `uvicorn` smoke check (`GET /health` -> `fraud_engine_connected: false`, `POST /api/analyze` `use_sample: true` -> `job_6cae11c23f3a`, 12 tx, 6 accounts, 4 flagged, max_risk=100). No changes to `contracts/api.json`.
- **[Integration: fraud_engine + backend]**
  - Merged `origin/feat/fraud-engine` (`8265d0f`) into `main` (`21c99c9`), preserving full `HANDOFF.md` history from both branches.
  - Verified `fraud_engine` exports (`analyze`, `score_transactions`, `ALERT_THRESHOLD=70`), `python -m pytest backend/tests -v` (19 passed), and `fraud_engine` unit tests (8 passed).
  - Live `uvicorn` smoke check: `GET /health` -> `fraud_engine_connected: true`, `risk_scale: "0-100"`, `alert_threshold: 70`; `POST /api/analyze` (`use_sample: true`) -> `job_6cae11c23f3a`, 12 tx, 6 accounts, 8 flagged, `max_risk=100`, `total_amount=463900.0`, 10 edges, reason codes include `CYCLE_RETURN`, `PASS_THROUGH_SOURCE`, `PASS_THROUGH_TRANSIT`, `STRUCTURING_THRESHOLD`, `NIGHT_OPERATION`, `NEW_ACCOUNT_HIGH_VALUE`, `NORMAL_ACTIVITY`.
  - No changes to `frontend/` or `contracts/api.json`.
- **[Results Export & Core Verification]**
  - Verified live `uvicorn` on real `fraud_engine/`: `GET /health` (`fraud_engine_connected: true`, `risk_scale: "0-100"`, `alert_threshold: 70`), `POST /api/analyze` (`use_sample: true`, `job_6cae11c23f3a`, 12 tx, 6 accounts, 8 flagged), `GET /api/results.csv`, and `POST /api/results/save` (`status: "saved"`, `rows: 12`, `flagged_transactions: 8`, `alert_threshold: 70`).
  - Verified `results.csv` format strictly `transaction_id,risk_score` (UTF-8 without BOM, 158 bytes for sample), 100% 1-to-1 match with `POST /api/analyze` scores and flagged count (`>= 70`); temporary `results.csv` deleted after verification.
  - Verified `python -m pytest backend/tests -v` (19 passed) and synthetic 1000-row `CASE.md` CSV pipeline (`0.081s`, 1000 rows, 119 accounts, 32 flagged, `max_risk=95`, exact `results.csv` match).
  - Final demo file location: place the organizers' 1000-row CSV at root `transactions.csv` (per `CASE.md` §3) or `contracts/sample_transactions.csv`; generate final root `results.csv` with `python -m backend.results_exporter transactions.csv --output results.csv`. No changes to `contracts/api.json` or `frontend/`.
- **[Root README]** Created root `README.md` covering architecture (`backend/`, `fraud_engine/`, `frontend/` pending integration), zero-to-running setup & tests, demo data priority and exact `results.csv` generation commands (UTF-8 without BOM, threshold 70), ethics/limitations, and the Dec 29 23:59 submission checklist. No changes to `backend/`, `fraud_engine/`, `frontend/`, or `contracts/api.json`.
- **[Demo Dataset: sample_transactions.csv]**
  - Created `contracts/sample_transactions.csv` (1000 synthetic `CASE.md` rows `T000001`..`T001000`, 75,579 bytes, UTF-8 without BOM, `YYYY-MM-DD HH:MM:SS`, Nov–Dec 2026, Kazakhstan cities, channels `mobile/card/web/atm`).
  - Stats via `backend/csv_loader.py` + real `fraud_engine/` (`0.038s`): 1000 tx, 160 accounts, 920 edges, total volume `28,289,750.00 KZT`, `max_risk_score=100`; levels `low=915 (91.5%)`, `medium=29 (2.9%)`, `high=56 (5.6%)`; `NORMAL_ACTIVITY=888 (88.8%)`.
  - All 9 `fraud_engine` rules covered: `STRUCTURING_THRESHOLD=68`, `NIGHT_OPERATION=60`, `CYCLE_RETURN=21`, `AMOUNT_SPIKE=21`, `BURST_TRANSFERS=19`, `PASS_THROUGH_TRANSIT=17`, `NEW_ACCOUNT_HIGH_VALUE=16`, `FAN_IN_RECEIVER=10`, `PASS_THROUGH_SOURCE=7` (plus benign false-positive & 2-hop refund examples).
  - Verified: `load_sample_csv_bytes` selects `contracts/sample_transactions.csv`, `GET /health` reports `sample_file_present: true` & `fraud_engine_connected: true`, `python -m pytest backend/tests -v` (19 passed). No changes to `backend/`, `fraud_engine/`, `frontend/`, or `contracts/api.json`.
- **[Root results.csv Generated]**
  - Generated root `results.csv` (`10,162` bytes, UTF-8 without BOM) from `contracts/sample_transactions.csv` via `python -m backend.results_exporter contracts/sample_transactions.csv --output results.csv`.
  - Verified format strictly `transaction_id,risk_score`, `1000` rows (`T000001`..`T001000`), `flagged >= 70`: **56**, `max_risk_score`: **100**, and **100% 1-to-1 match** with `POST /api/analyze` (`use_sample: true`) across all 1000 rows (e.g., `T000001=0`, `T000131=45`, `T000061=90`, `T000062=100`).
  - Core stack (`backend/` + `fraud_engine/` + 1000-row `contracts/sample_transactions.csv` + root `results.csv` + root `README.md`) is ready for `frontend/` merge/integration. No changes to `backend/`, `fraud_engine/`, `frontend/`, or `contracts/api.json`.
- **[Official transactions.csv & Final results.csv]**
  - Switched sample priority to official root `transactions.csv` first (`transactions.csv` → `contracts/sample_transactions.csv` → `backend/sample_data.py`) in `backend/csv_loader.py`, `backend/results_exporter.py`, `backend/README.md`, and `README.md`.
  - Generated final root `results.csv` (`10,230` bytes, UTF-8 without BOM, strictly `transaction_id,risk_score`, 1000 rows `T000001`..`T001000`) from official `transactions.csv` via `python -m backend.results_exporter transactions.csv --output results.csv`.
  - Official `transactions.csv` stats (`73,725` bytes, `2026-11-01 00:25:07`..`2026-11-30 21:55:05`, `0.116s`): **1000** tx, **205** accounts, **800** edges, total volume **`52,570,190.00 KZT`**, `max_risk_score=100`; levels `low=912 (91.2%)`, `medium=64 (6.4%)`, `high=24 (2.4%)` (`flagged >= 70`: **24**).
  - All 9 `fraud_engine` rules hit on official data: `AMOUNT_SPIKE=63`, `BURST_TRANSFERS=49`, `NIGHT_OPERATION=37`, `FAN_IN_RECEIVER=32`, `PASS_THROUGH_TRANSIT=24`, `NEW_ACCOUNT_HIGH_VALUE=24`, `STRUCTURING_THRESHOLD=21`, `PASS_THROUGH_SOURCE=11`, `CYCLE_RETURN=7` (detected 2 real rings: `ACC0071→ACC0144→ACC0066→ACC0071` on `T000367/T000380/T000381` and `ACC0188→ACC0007→ACC0018→ACC0005→ACC0188` on `T000755/T000758/T000762/T000768`), `NORMAL_ACTIVITY=800`.
  - Verified: 100% 1-to-1 match across all 1000 rows between `results.csv`, `POST /api/analyze` (`{"use_sample": true}`), and multipart upload of `transactions.csv`; `python -m pytest backend/tests -v` (**19 passed**), `fraud_engine/tests` (**8 passed**). No changes to `contracts/api.json`, `frontend/`, or `fraud_engine/`. Ready for `frontend/` merge/integration.

## Active Risks / Assumptions
- CORS must be enabled on `backend/` for local frontend dev.
- `fraud_engine/` is now wired into `main`; `backend/engine_adapter.py` retains a deterministic explainable fallback only if engine execution fails or returns invalid data.