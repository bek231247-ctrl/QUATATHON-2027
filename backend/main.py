"""TRACE Lite FastAPI backend entrypoint."""

from __future__ import annotations

import json
import os
from collections import OrderedDict
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from backend.analytics import (
    build_job_analytics,
    build_job_summary_brief,
    compare_jobs,
    count_profile_only_warnings,
)
from backend.assistant import explain_account
from backend.audit import AUDIT_DISCLAIMER, AuditStore, resolve_demo_role
from backend.csv_loader import (
    CSVValidationError,
    extract_multipart_file,
    load_sample_csv_bytes,
    parse_and_validate_csv_with_diagnostics,
)
from backend.engine_adapter import analyze_transactions, is_fraud_engine_available
from backend.results_exporter import format_results_csv, save_results_csv
from backend.schemas import (
    ALERT_THRESHOLD,
    AccountExplainRequest,
    AccountExplainResponse,
    AnalyzeResponse,
    AuditEventCreate,
    AuditEventOut,
    AuditLogResponse,
    CONTRACT_VERSION,
    DemoRole,
    JobAnalyticsResponse,
    JobCompareResponse,
    JobSummaryBrief,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_OUTPUT_PATH = REPO_ROOT / "results.csv"

_MAX_CACHED_JOBS = 20
_JOB_CACHE: OrderedDict[str, AnalyzeResponse] = OrderedDict()
_JOB_SUMMARIES: OrderedDict[str, JobSummaryBrief] = OrderedDict()

AUDIT_STORE = AuditStore(storage_path=REPO_ROOT / "data" / "uploads" / "audit_log.jsonl")

app = FastAPI(
    title="TRACE Lite Backend",
    version=CONTRACT_VERSION,
    description=(
        "CSV ingestion, validation, aggregation, analytics, run comparison, demo audit log, "
        "fraud scoring integration, and results.csv export API for TRACE Lite."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_role(request: Request) -> DemoRole:
    raw = request.headers.get("x-demo-role")
    try:
        return resolve_demo_role(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc


def _require_mutable_role(role: DemoRole) -> None:
    if role == "auditor":
        raise HTTPException(
            status_code=403,
            detail={
                "error": (
                    "Demo role 'auditor' is read-only. "
                    "Use X-Demo-Role: analyst or lead for mutating actions."
                )
            },
        )


def _cache_job(result: AnalyzeResponse) -> None:
    if result.job_id in _JOB_CACHE:
        _JOB_CACHE.move_to_end(result.job_id)
        _JOB_SUMMARIES.move_to_end(result.job_id)
    _JOB_CACHE[result.job_id] = result
    _JOB_SUMMARIES[result.job_id] = build_job_summary_brief(result)
    while len(_JOB_CACHE) > _MAX_CACHED_JOBS:
        oldest_id, _ = _JOB_CACHE.popitem(last=False)
        _JOB_SUMMARIES.pop(oldest_id, None)


def _get_cached_job(job_id: str | None) -> AnalyzeResponse:
    if not _JOB_CACHE:
        raise HTTPException(
            status_code=404,
            detail={"error": "No analysis results available yet. Run POST /api/analyze first."},
        )
    if job_id is None or job_id == "latest":
        return next(reversed(_JOB_CACHE.values()))
    result = _JOB_CACHE.get(job_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail={"error": f"Analysis job '{job_id}' not found."},
        )
    return result


@app.get("/health")
def health() -> dict[str, Any]:
    """Basic readiness and integration status endpoint."""
    return {
        "status": "ok",
        "version": CONTRACT_VERSION,
        "risk_scale": "0-100",
        "alert_threshold": ALERT_THRESHOLD,
        "fraud_engine_connected": is_fraud_engine_available(),
        "sample_file_present": (
            (REPO_ROOT / "contracts" / "sample_transactions.csv").is_file()
            or (REPO_ROOT / "transactions.csv").is_file()
        ),
    }


@app.post(
    "/api/analyze",
    response_model=AnalyzeResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                        },
                    }
                },
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["use_sample"],
                        "properties": {
                            "use_sample": {"type": "boolean", "example": True},
                        },
                    }
                },
            },
        }
    },
)
async def analyze(
    request: Request,
    save_results: bool = Query(
        default=False,
        description="If true, also writes results.csv to the repository root.",
    ),
) -> AnalyzeResponse:
    """Analyze uploaded CSV transactions (CASE.md or legacy schema) or sample dataset."""
    role = _get_role(request)
    if save_results:
        _require_mutable_role(role)

    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()

    if media_type == "application/json":
        body = await request.body()
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "Invalid JSON body."},
            ) from exc

        if not isinstance(payload, dict) or payload.get("use_sample") is not True:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": 'JSON request must be {"use_sample": true}.',
                },
            )

        raw_bytes, _source = load_sample_csv_bytes(REPO_ROOT)

    elif media_type == "multipart/form-data":
        body = await request.body()
        try:
            raw_bytes = extract_multipart_file(body, content_type, field_name="file")
        except CSVValidationError as err:
            raise HTTPException(
                status_code=400,
                detail={"error": err.message, **err.details},
            ) from err

    else:
        raise HTTPException(
            status_code=415,
            detail={
                "error": (
                    "Unsupported Content-Type. Use multipart/form-data with field 'file' "
                    'or application/json with {"use_sample": true}.'
                ),
            },
        )

    try:
        transactions, diagnostics = parse_and_validate_csv_with_diagnostics(raw_bytes)
    except CSVValidationError as err:
        raise HTTPException(
            status_code=400,
            detail={"error": err.message, **err.details},
        ) from err

    response = analyze_transactions(transactions)
    diagnostics = diagnostics.model_copy(
        update={"profile_only_high_risk_count": count_profile_only_warnings(response)}
    )
    response = response.model_copy(update={"diagnostics": diagnostics})
    _cache_job(response)

    if save_results:
        save_results_csv(response, output_path=RESULTS_OUTPUT_PATH)
        AUDIT_STORE.record(
            role=role,
            action="save_results_on_analyze",
            subject_type="export",
            subject_id="results.csv",
            job_id=response.job_id,
            status="saved",
            details=f"rows={len(response.transactions)}, flagged={response.summary.flagged_transactions}",
        )
    return response


@app.get("/api/jobs", response_model=list[JobSummaryBrief])
def list_jobs() -> list[JobSummaryBrief]:
    """Return brief summaries for cached analysis jobs (newest first)."""
    return list(reversed(_JOB_SUMMARIES.values()))


@app.get("/api/jobs/compare", response_model=JobCompareResponse)
def compare_jobs_endpoint(
    base_job_id: str = Query(..., description="Baseline job_id."),
    target_job_id: str = Query(..., description="Target job_id to compare against baseline."),
) -> JobCompareResponse:
    """Compare two cached analysis runs by flagged delta and per-transaction risk_score diffs."""
    base = _get_cached_job(base_job_id)
    target = _get_cached_job(target_job_id)
    return compare_jobs(base, target)


@app.get("/api/jobs/{job_id}/analytics", response_model=JobAnalyticsResponse)
def job_analytics_endpoint(job_id: str) -> JobAnalyticsResponse:
    """Return descriptive analytics (day, hour, channel, city, rule, tag, communities) and CSV diagnostics."""
    result = _get_cached_job(job_id)
    return build_job_analytics(result)


@app.get("/api/results.csv")
def download_results_csv(
    job_id: str | None = Query(
        default=None,
        description="Optional job_id from POST /api/analyze; defaults to latest job.",
    ),
) -> Response:
    """Download results.csv (transaction_id,risk_score) for the latest or specified job."""
    result = _get_cached_job(job_id)
    csv_text = format_results_csv(result)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="results.csv"'},
    )


@app.post("/api/results/save")
async def save_results_endpoint(
    request: Request,
    job_id: str | None = Query(
        default=None,
        description="Optional job_id from POST /api/analyze; defaults to latest job.",
    ),
) -> dict[str, Any]:
    """Save results.csv for the latest or specified job into the repository root."""
    role = _get_role(request)
    _require_mutable_role(role)

    resolved_job_id = job_id
    if resolved_job_id is None:
        raw_body = await request.body()
        if raw_body.strip():
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise HTTPException(
                    status_code=400,
                    detail={"error": "Invalid JSON body."},
                ) from exc
            if isinstance(payload, dict) and payload.get("job_id") is not None:
                if not isinstance(payload["job_id"], str):
                    raise HTTPException(
                        status_code=400,
                        detail={"error": "Field 'job_id' must be a string."},
                    )
                resolved_job_id = payload["job_id"]

    result = _get_cached_job(resolved_job_id)
    saved_path = save_results_csv(result, output_path=RESULTS_OUTPUT_PATH)
    AUDIT_STORE.record(
        role=role,
        action="save_results_csv",
        subject_type="export",
        subject_id=saved_path.name,
        job_id=result.job_id,
        status="saved",
        details=f"rows={len(result.transactions)}, flagged={result.summary.flagged_transactions}",
    )
    return {
        "status": "saved",
        "job_id": result.job_id,
        "path": saved_path.name,
        "rows": len(result.transactions),
        "flagged_transactions": result.summary.flagged_transactions,
        "alert_threshold": ALERT_THRESHOLD,
    }


@app.get("/api/audit", response_model=AuditLogResponse)
def list_audit_events(
    request: Request,
    job_id: str | None = Query(default=None),
    role: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> AuditLogResponse:
    """List draft audit log entries (newest first)."""
    active_role = _get_role(request)
    total, events = AUDIT_STORE.list_events(job_id=job_id, role=role, limit=limit)
    return AuditLogResponse(
        is_draft_log=True,
        disclaimer=AUDIT_DISCLAIMER,
        active_role=active_role,
        total=total,
        events=events,
    )


@app.post("/api/audit", response_model=AuditEventOut, status_code=201)
def create_audit_event(
    request: Request,
    payload: AuditEventCreate,
) -> AuditEventOut:
    """Append an analyst/export action to the draft audit log (blocked for auditor role)."""
    role = _get_role(request)
    _require_mutable_role(role)
    return AUDIT_STORE.record(
        role=role,
        action=payload.action,
        subject_type=payload.subject_type,
        subject_id=payload.subject_id,
        job_id=payload.job_id,
        status=payload.status,
        details=payload.details,
    )


@app.post("/api/assistant/explain-account", response_model=AccountExplainResponse)
def explain_account_endpoint(payload: AccountExplainRequest) -> AccountExplainResponse:
    """Return an ethical draft investigation summary for an account (LLM or deterministic fallback)."""
    result = _get_cached_job(payload.job_id)
    account_id = payload.account_id.strip()
    if not account_id:
        raise HTTPException(
            status_code=400,
            detail={"error": "Field 'account_id' must be non-empty."},
        )
    try:
        return explain_account(
            result,
            account_id=account_id,
            analyst_status=payload.analyst_status,
            analyst_note=payload.analyst_note,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={"error": f"Account '{account_id}' not found in analysis job."},
        ) from exc


if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
