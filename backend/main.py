"""TRACE Lite FastAPI backend entrypoint."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.csv_loader import (
    CSVValidationError,
    extract_multipart_file,
    load_sample_csv_bytes,
    parse_and_validate_csv,
)
from backend.engine_adapter import analyze_transactions, is_fraud_engine_available
from backend.schemas import AnalyzeResponse, CONTRACT_VERSION

REPO_ROOT = Path(__file__).resolve().parent.parent

app = FastAPI(
    title="TRACE Lite Backend",
    version=CONTRACT_VERSION,
    description="CSV ingestion, validation, aggregation, and fraud scoring API for TRACE Lite.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    """Basic readiness and integration status endpoint."""
    return {
        "status": "ok",
        "version": CONTRACT_VERSION,
        "fraud_engine_connected": is_fraud_engine_available(),
        "sample_file_present": (REPO_ROOT / "contracts" / "sample_transactions.csv").is_file(),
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
async def analyze(request: Request) -> AnalyzeResponse:
    """Analyze uploaded CSV transactions or sample dataset."""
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
        transactions = parse_and_validate_csv(raw_bytes)
    except CSVValidationError as err:
        raise HTTPException(
            status_code=400,
            detail={"error": err.message, **err.details},
        ) from err

    return analyze_transactions(transactions)


if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
