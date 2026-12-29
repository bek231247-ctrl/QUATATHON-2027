# HANDOFF.md

## Current State
- Status: Full stack (`backend/` + analytics/compare/audit + `fraud_engine/` v2 + `frontend/` + analyst features) merged into `main` (`fraud_engine_connected: true`, `0..100` risk scale, alert threshold `70`); `contracts/api.json` v0.1.0 untouched. Ready for final frontend test/build on Node.js 22.18+, demo video (≤ 3 min), and PDF (≤ 5 стр.).
- Sample data: official `transactions.csv` in repo root is active first (`transactions.csv` → `contracts/sample_transactions.csv` → `backend/sample_data.py`; `sample_file_present: true`).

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
- **[Frontend + Fraud Engine v2]** (`feat/frontend`)
  - `frontend/`: React + TypeScript + Vite, Tailwind, Framer Motion, react-force-graph-2d, Recharts, TanStack Table + Virtual. Screens: upload, `Обзор`, `Операции`, `Граф`, `Экспорт`, side panel. Run: `npm install && npm run dev` (port 5173, proxies `/api` to 8000) or `npm run dev:mock` without a backend. See `frontend/README.md`.
  - **Contract proposal:** the frontend is written against `{summary{transactions,accounts,total_amount}, transactions[].level/reasons[].text/is_custom, accounts[].id, graph, chains}`. `frontend/src/api/adapter.ts` accepts both this shape and the current v0.1.0 reply, so `backend/` can move whenever it is ready.
  - `fraud_engine/`: new codes `RELAY_CHAIN`, `COLLECT_AND_FORWARD`, `NEW_RECIPIENT`, `MODEL_ANOMALY`; scores above 70 are compressed; `analyze()` now returns `{transactions, accounts}` with role-aware account scores, `score_transactions()` still returns a list. Extra account tags: `cycle`, `transit`, `collector`.
  - Until the backend sends `chains`, the adapter rebuilds them from the text after ": " in `CYCLE_RETURN` / `RELAY_CHAIN` messages, so keep the "A → B → C" format.
  - Root `results.csv` regenerated: 1000 rows, 73 flagged (was 56). No changes to `backend/` or `contracts/api.json`.
  - Open: weights are checked only on synthetic data; rerun `python -m backend.results_exporter transactions.csv` when the organizers' file arrives (`contracts/sample_transactions.csv` takes priority for the demo button).
- **[Full Stack Integration & E2E Check]**
  - Merged `origin/main` (`78b8b27`, PR #2 `origin/feat/frontend` `f71b9e8`: React/Vite/TS `frontend/` + `fraud_engine/` v2) into local `main`, resolving `HANDOFF.md`, `README.md`, and `results.csv` cleanly without losing history (`transactions.csv` priority kept first).
  - Regenerated root `results.csv` (`10,254` bytes, UTF-8 without BOM, strictly `transaction_id,risk_score`, 1000 rows `T000001`..`T001000`) from official `transactions.csv` with `fraud_engine` v2.
  - Official `transactions.csv` v2 stats (`0.373s` live HTTP): **1000** tx, **205** accounts, **800** edges, total volume **`52,570,190.00 KZT`**, `max_risk_score=95`; levels `low=895 (89.5%)`, `medium=60 (6.0%)`, **`high=45 (4.5%)`** (`flagged >= 70`: **45**). Found **2 `CYCLE_RETURN` rings** + **5 `RELAY_CHAIN` mediator chains** (all `" → "` format compatible with `frontend/src/api/adapter.ts`), plus `MODEL_ANOMALY=5`, `FAN_IN_RECEIVER=64`, `AMOUNT_SPIKE=63`, `BURST_TRANSFERS=49`, `NIGHT_OPERATION=37`, `PASS_THROUGH_TRANSIT=24`, `NEW_ACCOUNT_HIGH_VALUE=24`, `RELAY_CHAIN=22`, `STRUCTURING_THRESHOLD=21`, `NEW_RECIPIENT=16`, `PASS_THROUGH_SOURCE=11`, `CYCLE_RETURN=7`, `NORMAL_ACTIVITY=772`. Account tags: `pass_through=165`, `hub=159`, `transit=24`, `cycle=7`, `collector=6`.
  - Verified: `python -m pytest backend/tests -v` (**19 passed**), `fraud_engine/tests` (**13 passed**), live `uvicorn` (`GET /health` `fraud_engine_connected: true`, `sample_file_present: true`, CORS `*` for `localhost:5173`, multipart + `use_sample: true` identical, `GET /api/results.csv` & root `results.csv` 100% 1-to-1 match), ethics audit (`ETHICS_PROFILE_ONLY_HIGH: []`, no «заблокировать/виновен» in `frontend/src/`, has «Отметить для проверки» & `needsEthicsWarning`).
  - Remaining blockers/steps before video (≤ 3 min) & PDF (≤ 5 стр.):
    1. Node.js 22.18+ is NOT installed on this machine — run `cd frontend && npm install && npm test && npm run build` and live UI walkthrough on a machine with Node 22.18+.
    2. `frontend/src/api/mock/analyze.json` was generated on earlier sample data — optionally refresh via `npm run make-mock` against running backend if recording in `dev:mock`.
    3. Decide whether to commit official `transactions.csv` or keep it local, then push final `main` (merge commit + v2 `results.csv` + `HANDOFF.md`) to `origin/main`. No changes to `contracts/api.json` or `frontend/`.
- **[Pre-Submission Polish & Push]**
  - Added `/transactions.csv` to `.gitignore` so the local organizers' input file stays untracked while `results.csv` (1000 rows, 45 flagged `>= 70`) and `contracts/sample_transactions.csv` remain tracked.
  - Documented Node.js 22.18+ `frontend/` verification commands (`npm install`, `npm test`, `npm run build`, optional `npm run make-mock`), repo URL, video timeline (≤ 3 min), and 5-page PDF structure in `README.md`.
  - Re-verified `python -m pytest backend/tests -v` (**19 passed**), `fraud_engine/tests` (**13 passed**), and root `results.csv` integrity (1000 rows, 45 flagged `>= 70`, UTF-8 without BOM).
  - Pushed `main` to `origin/main` (`https://github.com/bek231247-ctrl/QUATATHON-2027`). Remaining only on a Node 22.18+ machine: `cd frontend && npm install && npm test && npm run build` (plus optional `npm run make-mock`), record video, and export PDF.
- **[Analyst Features (`feat/analyst-features`)]**
  - **Communities:** added `backend/communities.py` (BFS connected components over medium/high-risk & chain links: `CYCLE_RETURN`, `RELAY_CHAIN`, `COLLECT_AND_FORWARD`, `PASS_THROUGH_*`, `FAN_IN_RECEIVER`), additive optional `AnalyzeResponse.communities` + `AccountOut.community_id`, frontend fallback `communitiesFromTransactions` in `frontend/src/api/adapter.ts`, and `Сообщества` filter/color-highlight on `GraphScreen.tsx` + `CasePanel.tsx`. Verified on official `transactions.csv`: **9 communities** (`1` with cycle, `5` with relay).
  - **AI Investigation Assistant:** added `backend/assistant.py` + `POST /api/assistant/explain-account` (optional OpenAI-compatible LLM via `LLM_API_KEY` / `OPENAI_API_KEY`, `LLM_API_URL`, `LLM_MODEL` with anonymized payload + ethics guardrail rejecting verdict/blocking words; deterministic Russian draft fallback if unset/offline). Wired «Объясни этот счёт» button in `frontend/src/components/CasePanel.tsx` with draft badge, disclaimer, clickable neighbor accounts & transaction IDs, copy, and local fallback.
  - **Review Statuses & Account Report Export:** added persisted statuses (`Новое` / `На проверке` / `Ложная тревога`) synced with `marks` + short analyst note in `CaseContext.tsx`, shown in `CasePanel.tsx` and `OperationsScreen.tsx`, plus account report exports in `Markdown (.md)`, `JSON (.json)`, and printable PDF view (`Печать / PDF`).
  - **Integrity & Contract:** `contracts/api.json` v0.1.0, `fraud_engine/`, and root `results.csv` untouched. Verified: `python -m pytest backend/tests -v` (**23 passed**), `fraud_engine/tests` (**13 passed**), live `uvicorn` (`results.csv` 1000 rows, **45 flagged `>= 70`**, 100% match with `POST /api/analyze`, `POST /api/assistant/explain-account` OK on `ACC0188`), ethics audit (`ETHICS_FORBIDDEN: NONE`).
  - **To verify on Node.js 22.18+:** run `cd frontend && npm install && npm test && npm run build`, visually check `Сообщества` filter & halo highlight in `Граф`, test `Статус разбора` + `Заметка аналитика` + `Объясни этот счёт` + `.md`/`.json`/`Печать / PDF` export, and optionally run `npm run make-mock`.
- **[Backend Analytics, Compare & Audit (`feat/backend-analytics`)]**
  - **Analytics & CSV diagnostics:** added `backend/analytics.py`, `parse_and_validate_csv_with_diagnostics` in `backend/csv_loader.py`, additive optional `AnalyzeResponse.diagnostics` (`detected_schema`, `had_utf8_bom`, `total_rows_read`, `duplicate_tx_count`/`duplicate_tx_ids`, `normalized_timestamps_count`, `default_currency_applied_count`, `profile_only_high_risk_count`), and `GET /api/jobs/{job_id}/analytics` (`by_day`, `by_hour` 0..23, `by_channel`, `by_city`, `by_rule`, `by_account_tag`, `communities`, explicit `ethics_note`).
  - **Run comparison:** added cached `JobSummaryBrief` list (`GET /api/jobs`) and `GET /api/jobs/compare?base_job_id=...&target_job_id=...` (`flagged_delta`, `max_risk_delta`, `total_transactions_delta`, `newly_flagged_ids`, `no_longer_flagged_ids`, per-transaction `score_diffs`).
  - **Demo roles & draft audit log:** added `backend/audit.py` with optional `X-Demo-Role` header (`analyst` | `lead` | `auditor`; default `analyst`; `403` for `auditor` on mutating endpoints `POST /api/audit`, `POST /api/results/save`, `POST /api/analyze?save_results=true`) and `GET /api/audit` + `POST /api/audit` (draft audit log stored in memory + gitignored `data/uploads/audit_log.jsonl`).
  - **Assistant transparency:** added `mode` (`llm` | `deterministic_fallback`), `features_anonymized: true`, and `anonymization_note` to `POST /api/assistant/explain-account`.
  - **Integrity:** `contracts/api.json`, `fraud_engine/`, `frontend/` source code, and root `results.csv` (1000 rows, **45 flagged `>= 70`**, UTF-8 without BOM) untouched. Verified: `python -m pytest backend/tests -v` (**27 passed**), `fraud_engine/tests` (**13 passed**). Merged into `main` (`--no-ff`), excluding unrelated `frontend/package-lock.json`.

- **[Fraud Engine v2.1]** (`feat/fraud-engine`)
  - Transit/relay window 1 h -> 6 h, mule fee up to 20%, new code `NEW_ACCOUNT_TRANSIT` (new account forwards a large sum). Rent paid hours after a salary is damped. Unseen synthetic sets: recall 0.69 -> 0.94, precision 0.92 unchanged.
  - Contract: unchanged; `RELAY_CHAIN` / `CYCLE_RETURN` texts keep ": A → B → C". `contracts/sample_transactions.csv`: 73 -> 82 flagged (3 slow rings).
  - Verified: `fraud_engine/tests` (16 passed). `backend/tests` NOT run (no FastAPI on this machine).
  - **Bug for `frontend/`:** «Взять демо-набор» (`UploadScreen.tsx`, `takeDemo`) always loads `contracts/sample_transactions.csv`, so the demo never matches root `results.csv`. It should load the official file, which must be in the repo or linked.

- **[Fraud Engine v2.2]** (`feat/fraud-engine`)
  - Checked against the official `transactions.csv`: 47 -> 91 flagged. New codes `SPLIT_AND_MERGE` (second own rule), `COLLECT_SOURCE`, `SPLIT_PAYMENT`, `NIGHT_SERIES`; collector window up to 48 h; scores no longer depend on row order.
  - Root `results.csv` regenerated by calling the engine directly (the previous engine reproduced the previous file 1000/1000 this way). `fraud_engine/tests`: 22 passed. `backend/tests` NOT run, please run them and re-export once through the backend to confirm the same file.
  - **For root `README.md` / PDF / video:** "45 сработок" is now 91; findings are listed in `fraud_engine/README.md`.
  - **For `frontend/`:** `npm run make-mock` is needed (stored demo reply is from the old engine).
- **[Frontend design pass]** (`feat/design`, on top of `feat/fraud-engine`)
  - Overview: new «Что нашли» block (`src/lib/schemes.ts`, one scheme per flagged operation, click opens the filtered list) replaces the risk distribution chart. `SPLIT_AND_MERGE` is drawn as a route and carries «Признак команды»; collectors show all payers (up to 48 h).
  - Side panel: reasons come right after the score, short scale instead of the gauge. Community rings no longer use risk colours. Phone (375 px): every screen fits the width, routes are drawn without sideways scrolling, filters start closed; only the operations table scrolls sideways.
  - Contract and scores unchanged. `npm test` 19 passed, `npm run build` ok; checked in the browser on `transactions.csv` with the real engine behind a stand-in server, not with FastAPI.
- **[Integration & Sync (`origin/main` + `feat/fraud-engine` v2.2 + `feat/design`)]**
  - Fast-forwarded `main` to `origin/main` (`c1a90f0`), then merged `origin/feat/fraud-engine` (`c786f1d` -> `a9e439c`) and `origin/feat/design` (`aa6cd00` -> `250929e`) cleanly with `--no-ff` and zero conflicts (`contracts/api.json` unchanged). Local untracked `transactions.csv` matched `c786f1d:transactions.csv` byte-for-byte (SHA-256 `f57d66c7ef8f...`) before merging.
  - **Tests & metrics:** `python -m pytest backend/tests -v` (**27 passed**), `fraud_engine/tests` (**22 OK**), `python -m fraud_engine.evaluate` (Precision `0.957`, Recall `0.951`, F1 `0.954`, AP `0.972`, `false_alerts: 65`).
  - **`results.csv` parity:** root `results.csv` (1000 rows `T000001..T001000`, UTF-8 without BOM, CRLF, **91 flagged `>= 70`**, `29` medium, `880` low, `max=95`, `8` communities) matches `POST /api/analyze` (both upload and `use_sample=true`), `GET /api/results.csv`, and `backend/results_exporter.py` **1000/1000** in exact order.
  - **Frontend sync:** switched `UploadScreen.tsx` (`takeDemo`) and `frontend/scripts/make-mock.ts` to prefer official `transactions.csv` with fallback to `contracts/sample_transactions.csv`; regenerated `frontend/src/api/mock/analyze.json` via live `uvicorn` (`Saved 1000 transactions, 10 chains`); aligned `lib.test.ts` demo summary and chain-kind assertions (`split`); verified `npm.cmd test` (**19 passed**) and `npm.cmd run build` (OK).
  - **Docs:** updated `README.md` (`45` -> `91` flagged, v2.2 rules + both custom features `CYCLE_RETURN` & `SPLIT_AND_MERGE`, updated test counts and `evaluate.py` metrics). Note: root `results.csv` uses CRLF while `backend/results_exporter.py` emits LF (scores/IDs/order are 100% identical).

## Active Risks / Assumptions
- CORS must be enabled on `backend/` for local frontend dev.
- `fraud_engine/` is now wired into `main`; `backend/engine_adapter.py` retains a deterministic explainable fallback only if engine execution fails or returns invalid data.

## Node.js 22.18+ required
Node.js / npm is not installed on the current Windows environment, so `frontend/` install/tests/build were NOT executed here. Run these commands on a machine with **Node.js 22.18+** before recording the final demo video:

```powershell
cd frontend
npm install
npm test
npm run build
# Опционально (при запущенном uvicorn на порту 8000): обновить мок для npm run dev:mock
npm run make-mock
```