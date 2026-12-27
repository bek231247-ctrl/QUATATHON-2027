# AGENTS.md — TRACE Lite (Hackathon)

## Goal
Web prototype for a bank analyst: upload CSV transactions, detect suspicious operations, explain risk factors, and visualize an account relationship graph.

## Repository Layout & Ownership (STRICT)
- `frontend/` — Owner: **You (Antigravity)**. CSV upload UI, suspicious transactions table, risk explanation drawer, interactive graph, filters, export.
- `fraud_engine/` — Owner: **Friend 1 (Claude Code)**. Anomaly scoring, rules/heuristics (fan-in/fan-out, structuring/splitting, cycles, spikes), human-readable risk reasons.
- `backend/` — Owner: **Friend 2 (Claude Code)**. CSV validation & normalization, account/edge aggregation, REST API endpoints, startup/demo wiring.
- `contracts/` — Shared schemas & sample data (`api.json`, `sample_transactions.csv`). **Do not break existing fields without updating `HANDOFF.md` and notifying the team.**
- `HANDOFF.md` — Short status log updated after each milestone.

## Rules for All Agents
1. **Stay in your folder.** Do not edit another owner's code unless explicitly asked in the task; propose contract changes in `HANDOFF.md`.
2. **Contract-first.** Match `contracts/api.json` field names and types. Frontend may use mocks until backend/engine endpoints are ready, behind a single API client module.
3. **No secrets or huge dumps** in Git.
4. **Explainable output.** Every flagged transaction or account must include structured `reasons` (code, severity, human-readable text, metric values).
5. **Working demo > over-engineering.** Prefer clean, runnable MVP slices and deterministic fallbacks over fragile external dependencies.

## Sync Workflow
Before starting a task: `git pull` -> read `HANDOFF.md` and `contracts/api.json`.
After finishing a task: update `HANDOFF.md` (3–6 bullets: done, changed contracts, open issues/assumptions).