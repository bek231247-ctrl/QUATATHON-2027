# HANDOFF.md

## Current State
- Status: Bootstrap / contracts frozen (v0.1.0).
- Sample data: `contracts/sample_transactions.csv` (pending).

## Log
- **[Init]** Created `AGENTS.md`, `contracts/api.json`, and folder boundaries (`frontend/`, `fraud_engine/`, `backend/`).

## Active Risks / Assumptions
- CORS must be enabled on `backend/` for local frontend dev.
- If `fraud_engine/` is not wired yet, `backend/` should return deterministic placeholder scores with `reasons: []` so UI integration never blocks.