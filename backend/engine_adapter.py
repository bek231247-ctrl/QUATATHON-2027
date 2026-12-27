"""Adapter for fraud_engine/ with deterministic fallback matching contracts/api.json."""

from __future__ import annotations

import hashlib
import importlib
import json
from collections import defaultdict
from typing import Any, Callable

from backend.schemas import (
    AccountOut,
    AnalyzeResponse,
    EdgeOut,
    HIGH_RISK_THRESHOLD,
    MEDIUM_RISK_THRESHOLD,
    NormalizedTransaction,
    RiskLevel,
    SummaryOut,
    TransactionOut,
)


def _get_engine_callable() -> Callable[[list[dict[str, Any]]], Any] | None:
    try:
        module = importlib.import_module("fraud_engine")
    except ImportError:
        return None

    for attr in ("analyze", "score_transactions"):
        candidate = getattr(module, attr, None)
        if callable(candidate):
            return candidate
    return None


def is_fraud_engine_available() -> bool:
    """Return True when fraud_engine exposes a callable analyze/score_transactions."""
    return _get_engine_callable() is not None


def risk_level_from_score(score: float) -> RiskLevel:
    if score >= HIGH_RISK_THRESHOLD:
        return "high"
    if score >= MEDIUM_RISK_THRESHOLD:
        return "medium"
    return "low"


def compute_job_id(transactions: list[NormalizedTransaction]) -> str:
    """Deterministic job_id derived from normalized transaction payloads."""
    canonical = json.dumps(
        [tx.model_dump() for tx in transactions],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"job_{digest[:12]}"


def aggregate_response(
    job_id: str,
    scored_transactions: list[TransactionOut],
) -> AnalyzeResponse:
    """Build accounts, edges, and summary aggregates from scored transactions."""
    account_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"in_count": 0, "out_count": 0, "total_volume": 0.0, "risk_score": 0.0}
    )
    edge_stats: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "total_amount": 0.0, "risk_score": 0.0}
    )

    for tx in scored_transactions:
        src = account_stats[tx.from_account]
        src["out_count"] += 1
        src["total_volume"] += tx.amount
        if tx.risk_score > src["risk_score"]:
            src["risk_score"] = tx.risk_score

        dst = account_stats[tx.to_account]
        dst["in_count"] += 1
        dst["total_volume"] += tx.amount
        if tx.risk_score > dst["risk_score"]:
            dst["risk_score"] = tx.risk_score

        edge = edge_stats[(tx.from_account, tx.to_account)]
        edge["tx_count"] += 1
        edge["total_amount"] += tx.amount
        if tx.risk_score > edge["risk_score"]:
            edge["risk_score"] = tx.risk_score

    accounts: list[AccountOut] = []
    for account_id in sorted(account_stats):
        stats = account_stats[account_id]
        tags: list[str] = []
        if stats["in_count"] > 0 and stats["out_count"] > 0:
            tags.append("pass_through")
        if stats["in_count"] + stats["out_count"] >= 5:
            tags.append("hub")
        accounts.append(
            AccountOut(
                account_id=account_id,
                risk_score=round(stats["risk_score"], 4),
                in_count=stats["in_count"],
                out_count=stats["out_count"],
                total_volume=round(stats["total_volume"], 2),
                tags=tags,
            )
        )

    edges: list[EdgeOut] = []
    for source, target in sorted(edge_stats):
        stats = edge_stats[(source, target)]
        edge_score = round(stats["risk_score"], 4)
        edges.append(
            EdgeOut(
                source=source,
                target=target,
                tx_count=stats["tx_count"],
                total_amount=round(stats["total_amount"], 2),
                risk_score=edge_score,
                is_suspicious=edge_score >= HIGH_RISK_THRESHOLD,
            )
        )

    summary = SummaryOut(
        total_transactions=len(scored_transactions),
        flagged_transactions=sum(
            1 for tx in scored_transactions if tx.risk_score >= HIGH_RISK_THRESHOLD
        ),
        total_accounts=len(accounts),
        max_risk_score=round(
            max((tx.risk_score for tx in scored_transactions), default=0.0),
            4,
        ),
    )

    return AnalyzeResponse(
        job_id=job_id,
        summary=summary,
        transactions=scored_transactions,
        accounts=accounts,
        edges=edges,
    )


def _deterministic_fallback_score(tx: NormalizedTransaction) -> float:
    payload = f"{tx.tx_id}|{tx.from_account}|{tx.to_account}|{tx.amount:.2f}|{tx.timestamp}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return round((int(digest[:8], 16) % 100) / 100.0, 2)


def analyze_transactions(transactions: list[NormalizedTransaction]) -> AnalyzeResponse:
    """Run fraud_engine if connected, otherwise return deterministic placeholder scores."""
    job_id = compute_job_id(transactions)
    engine_fn = _get_engine_callable()

    if engine_fn is not None:
        raw_result = engine_fn([tx.model_dump() for tx in transactions])
        if isinstance(raw_result, dict):
            return AnalyzeResponse.model_validate(raw_result)
        if isinstance(raw_result, list):
            scored = [TransactionOut.model_validate(item) for item in raw_result]
            return aggregate_response(job_id, scored)

    scored_fallback = [
        TransactionOut(
            tx_id=tx.tx_id,
            timestamp=tx.timestamp,
            from_account=tx.from_account,
            to_account=tx.to_account,
            amount=tx.amount,
            currency=tx.currency,
            risk_score=(score := _deterministic_fallback_score(tx)),
            risk_level=risk_level_from_score(score),
            reasons=[],
        )
        for tx in transactions
    ]
    return aggregate_response(job_id, scored_fallback)
