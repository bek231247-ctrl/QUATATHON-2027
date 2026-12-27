# HANDOFF.md

## Current State
- Status: Backend MVP ready (`POST /api/analyze`, `GET /health`); contracts frozen (v0.1.0).
- Sample data: `contracts/sample_transactions.csv` (pending; backend falls back to `backend/sample_data.py` automatically).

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

## Active Risks / Assumptions
- CORS must be enabled on `backend/` for local frontend dev.
- If `fraud_engine/` is not wired yet, `backend/` should return deterministic placeholder scores with `reasons: []` so UI integration never blocks.