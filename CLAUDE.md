# CLAUDE.md — TRACE Lite (Claude Code Rules)

Read `AGENTS.md`, `HANDOFF.md`, `contracts/api.json`, and `CASE.md` (if present) before editing anything.

## Ownership & Boundaries
- **Friend 1 (`fraud_engine/`):** anomaly scoring, >= 3 risk rules (at least 1 original rule), 0–100 risk score, 1–3 human-readable reasons per transaction and account.
- **Friend 2 (`frontend/`):** CSV upload, tabs/tables (`Данные`, `Риски`, `Граф`), risk explanation drawer, interactive graph, export/download trigger.
- **Do NOT edit `backend/`** unless explicitly asked in a task.
- **Do NOT silently break `contracts/api.json`.** Backend already supports CASE.md fields (`transaction_id`, `timestamp`, `sender_account`, `receiver_account`, `amount`, `channel`, `city`, `sender_account_age_days`), 0–100 scale (`low` 0–39, `medium` 40–69, `high` 70–100, alert threshold 70), and `summary.total_amount`.

## Contract with `backend/engine_adapter.py`
- Expose `analyze(transactions)` or `score_transactions(transactions)` in `fraud_engine/__init__.py`.
- Keep scoring deterministic and fast on 1,000+ rows.
- Every flagged transaction/account must have 1–3 concise Russian `reasons` (`code`, `severity`, `message`).

## Ethics & Guardrails
- Risk score is an analyst hint, never an accusation. No "block" or "guilty" actions/labels; use "отметить для проверки".
- Never rely solely on `city`, `channel`, or `sender_account_age_days` to push a score to `high` (>= 70).
- Use only synthetic/demo data; no PII or real bank dumps.

## Git & Handoff Discipline
1. Before work: `git pull origin main` -> work in your branch (`feat/fraud-engine` or `feat/frontend`).
2. After work: update `HANDOFF.md` (3–6 lines: what is done, contract/fallback notes, remaining blockers).
3. Never commit huge dumps or secrets.