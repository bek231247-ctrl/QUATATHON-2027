"""Adapter for fraud_engine/ with explainable deterministic 0..100 fallback."""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from backend.communities import detect_communities
from backend.schemas import (
    AccountOut,
    AnalyzeResponse,
    EdgeOut,
    HIGH_RISK_THRESHOLD,
    MEDIUM_RISK_THRESHOLD,
    NormalizedTransaction,
    Reason,
    RiskLevel,
    SummaryOut,
    TransactionOut,
)

SEVERITY_RANK: dict[RiskLevel, int] = {"high": 3, "medium": 2, "low": 1}
VALID_SEVERITIES = frozenset(SEVERITY_RANK.keys())

BASELINE_REASON_CODES = frozenset({"NORMAL_ACTIVITY", "NORMAL_ACCOUNT_ACTIVITY"})

REPO_ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger(__name__)

STRUCTURING_RANGES: tuple[tuple[float, float], ...] = (
    (9500.0, 9999.99),
    (48000.0, 49999.99),
    (95000.0, 99999.99),
    (480000.0, 499999.99),
)


def _get_engine_callable() -> Callable[[list[dict[str, Any]]], Any] | None:
    if (REPO_ROOT / "fraud_engine").is_dir() and str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))

    try:
        module = importlib.import_module("fraud_engine")
    except ImportError:
        return None
    except Exception as exc:
        logger.warning("Failed to import fraud_engine: %s", exc)
        return None

    for attr in ("analyze", "score_transactions"):
        candidate = getattr(module, attr, None)
        if callable(candidate):
            return candidate
    return None


def is_fraud_engine_available() -> bool:
    """Return True when fraud_engine exposes a callable analyze/score_transactions."""
    return _get_engine_callable() is not None


def _normalize_score(raw: int | float) -> int:
    return max(0, min(100, int(round(float(raw)))))


def risk_level_from_score(score: int) -> RiskLevel:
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


def _parse_utc(timestamp: str) -> datetime:
    candidate = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
    parsed = datetime.fromisoformat(candidate)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_structuring_amount(amount: float) -> bool:
    return any(low <= amount <= high for low, high in STRUCTURING_RANGES)


def _baseline_low_score(tx: NormalizedTransaction) -> int:
    payload = f"{tx.tx_id}|{tx.from_account}|{tx.to_account}|{tx.amount:.2f}|{tx.timestamp}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return 3 + (int(digest[:8], 16) % 16)


def _score_with_fallback_rules(transactions: list[NormalizedTransaction]) -> list[TransactionOut]:
    parsed_times: list[datetime] = [_parse_utc(tx.timestamp) for tx in transactions]

    outgoing_amounts: dict[str, list[float]] = defaultdict(list)
    incoming_by_account: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    senders_by_receiver: dict[str, set[str]] = defaultdict(set)
    pair_times: dict[tuple[str, str], list[datetime]] = defaultdict(list)

    for tx, dt in zip(transactions, parsed_times):
        outgoing_amounts[tx.from_account].append(tx.amount)
        incoming_by_account[tx.to_account].append((dt, tx.amount))
        senders_by_receiver[tx.to_account].add(tx.from_account)
        pair_times[(tx.from_account, tx.to_account)].append(dt)

    median_outgoing: dict[str, float] = {
        acc: float(statistics.median(amounts))
        for acc, amounts in outgoing_amounts.items()
        if len(amounts) >= 2
    }

    for items in incoming_by_account.values():
        items.sort(key=lambda pair: pair[0])
    for times in pair_times.values():
        times.sort()

    one_hour = timedelta(hours=1)
    scored: list[TransactionOut] = []

    for tx, dt in zip(transactions, parsed_times):
        total_points = 0
        triggered_reasons: list[Reason] = []

        # 1. Structuring just below round thresholds
        if _is_structuring_amount(tx.amount):
            total_points += 35
            triggered_reasons.append(
                Reason(
                    code="STRUCTURING_THRESHOLD",
                    severity="high",
                    message=(
                        f"Сумма {tx.amount:.0f} {tx.currency} находится чуть ниже "
                        "круглого порогового значения"
                    ),
                )
            )

        # 2. Amount spike vs sender median outgoing
        median_amt = median_outgoing.get(tx.from_account)
        if median_amt is not None and median_amt > 0 and tx.amount >= 2.5 * median_amt:
            ratio = tx.amount / median_amt
            total_points += 30
            triggered_reasons.append(
                Reason(
                    code="AMOUNT_SPIKE",
                    severity="high",
                    message=(
                        f"Сумма перевода в {ratio:.1f}x выше обычной для счёта {tx.from_account}"
                    ),
                )
            )

        # 3. Burst of >=3 transfers on same pair within 60-minute window
        p_times = pair_times[(tx.from_account, tx.to_account)]
        burst_count = sum(1 for other_dt in p_times if abs(other_dt - dt) <= one_hour)
        if burst_count >= 3:
            total_points += 30
            triggered_reasons.append(
                Reason(
                    code="BURST_TRANSFERS",
                    severity="high",
                    message=(
                        f"Серия из {burst_count} переводов одному получателю в течение 1 часа"
                    ),
                )
            )

        # 4. Pass-through transit within preceding 60 minutes
        inc_items = incoming_by_account.get(tx.from_account, [])
        has_transit = any(
            timedelta(0) <= (dt - inc_dt) <= one_hour and inc_amt >= 0.7 * tx.amount
            for inc_dt, inc_amt in inc_items
        )
        if has_transit:
            total_points += 30
            triggered_reasons.append(
                Reason(
                    code="PASS_THROUGH_TRANSIT",
                    severity="high",
                    message=(
                        "Транзитный перевод: средства поступили на счёт и ушли дальше в течение 1 часа"
                    ),
                )
            )

        # 5. Fan-in receiver (>=3 distinct senders)
        fan_in_count = len(senders_by_receiver[tx.to_account])
        if fan_in_count >= 3:
            total_points += 25
            triggered_reasons.append(
                Reason(
                    code="FAN_IN_RECEIVER",
                    severity="medium",
                    message=(
                        f"Получатель {tx.to_account} принимает переводы от "
                        f"{fan_in_count} разных отправителей"
                    ),
                )
            )

        # 6. Night operation (00:00..05:59 UTC)
        if 0 <= dt.hour <= 5:
            total_points += 20
            triggered_reasons.append(
                Reason(
                    code="NIGHT_OPERATION",
                    severity="medium",
                    message=f"Операция выполнена в ночное время ({dt.strftime('%H:%M')} UTC)",
                )
            )

        # 7. New account with large transfer (capped so age/city/channel alone never hits high >=70)
        if (
            tx.sender_account_age_days is not None
            and tx.sender_account_age_days <= 14
            and tx.amount >= 15000
        ):
            total_points += 15
            triggered_reasons.append(
                Reason(
                    code="NEW_ACCOUNT_HIGH_VALUE",
                    severity="medium",
                    message=(
                        f"Новый счёт (возраст {tx.sender_account_age_days} дн.) "
                        "совершает крупный перевод"
                    ),
                )
            )

        if triggered_reasons:
            score = min(100, total_points)
            triggered_reasons.sort(key=lambda r: SEVERITY_RANK[r.severity], reverse=True)
            reasons = triggered_reasons[:3]
        else:
            score = _baseline_low_score(tx)
            reasons = [
                Reason(
                    code="NORMAL_ACTIVITY",
                    severity="low",
                    message=(
                        "Операция соответствует обычному профилю активности, "
                        "явных признаков риска не выявлено"
                    ),
                )
            ]

        scored.append(
            TransactionOut(
                tx_id=tx.tx_id,
                transaction_id=tx.transaction_id,
                timestamp=tx.timestamp,
                from_account=tx.from_account,
                to_account=tx.to_account,
                amount=tx.amount,
                currency=tx.currency,
                channel=tx.channel,
                city=tx.city,
                sender_account_age_days=tx.sender_account_age_days,
                risk_score=score,
                risk_level=risk_level_from_score(score),
                reasons=reasons,
            )
        )

    return scored


def _build_account_reasons(
    tx_reasons: list[Reason],
    tags: list[str],
) -> list[Reason]:
    best_by_code: dict[str, Reason] = {}
    for reason in tx_reasons:
        if reason.code in BASELINE_REASON_CODES:
            continue
        existing = best_by_code.get(reason.code)
        if existing is None or SEVERITY_RANK[reason.severity] > SEVERITY_RANK[existing.severity]:
            best_by_code[reason.code] = reason

    ordered = sorted(
        best_by_code.values(),
        key=lambda r: SEVERITY_RANK[r.severity],
        reverse=True,
    )

    if len(ordered) < 3 and "pass_through" in tags and "hub" in tags:
        if "PASS_THROUGH_HUB" not in best_by_code:
            ordered.append(
                Reason(
                    code="PASS_THROUGH_HUB",
                    severity="medium",
                    message=(
                        "Счёт работает как транзитный узел с входящими и исходящими переводами"
                    ),
                )
            )

    if not ordered:
        return [
            Reason(
                code="NORMAL_ACCOUNT_ACTIVITY",
                severity="low",
                message="По счёту не выявлено аномальных паттернов операций",
            )
        ]

    return ordered[:3]


def aggregate_response(
    job_id: str,
    scored_transactions: list[TransactionOut],
) -> AnalyzeResponse:
    """Build accounts, edges, and summary aggregates from scored transactions."""
    account_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "in_count": 0,
            "out_count": 0,
            "total_volume": 0.0,
            "risk_score": 0,
            "reasons": [],
        }
    )
    edge_stats: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "total_amount": 0.0, "risk_score": 0}
    )

    for tx in scored_transactions:
        src = account_stats[tx.from_account]
        src["out_count"] += 1
        src["total_volume"] += tx.amount
        if tx.risk_score > src["risk_score"]:
            src["risk_score"] = tx.risk_score
        src["reasons"].extend(tx.reasons)

        dst = account_stats[tx.to_account]
        dst["in_count"] += 1
        dst["total_volume"] += tx.amount
        if tx.risk_score > dst["risk_score"]:
            dst["risk_score"] = tx.risk_score
        dst["reasons"].extend(tx.reasons)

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
        acc_score = _normalize_score(stats["risk_score"])
        accounts.append(
            AccountOut(
                account_id=account_id,
                risk_score=acc_score,
                risk_level=risk_level_from_score(acc_score),
                in_count=stats["in_count"],
                out_count=stats["out_count"],
                total_volume=round(stats["total_volume"], 2),
                tags=tags,
                reasons=_build_account_reasons(stats["reasons"], tags),
            )
        )

    edges: list[EdgeOut] = []
    for source, target in sorted(edge_stats):
        stats = edge_stats[(source, target)]
        edge_score = _normalize_score(stats["risk_score"])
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

    communities, community_map = detect_communities(scored_transactions, accounts)
    accounts = [
        acc.model_copy(update={"community_id": community_map.get(acc.account_id)})
        for acc in accounts
    ]

    summary = SummaryOut(
        total_transactions=len(scored_transactions),
        flagged_transactions=sum(
            1 for tx in scored_transactions if tx.risk_score >= HIGH_RISK_THRESHOLD
        ),
        total_accounts=len(accounts),
        max_risk_score=max((tx.risk_score for tx in scored_transactions), default=0),
        total_amount=round(sum(tx.amount for tx in scored_transactions), 2),
    )

    return AnalyzeResponse(
        job_id=job_id,
        summary=summary,
        transactions=scored_transactions,
        accounts=accounts,
        edges=edges,
        communities=communities,
    )


def _normalize_reasons(
    raw_reasons: Any,
    score: int,
    *,
    is_account: bool = False,
) -> list[Reason]:
    """Normalize arbitrary engine reasons into 1..3 validated Reason entries."""
    best_by_code: dict[str, Reason] = {}
    fallback_severity = risk_level_from_score(score)

    if isinstance(raw_reasons, (list, tuple)):
        for idx, entry in enumerate(raw_reasons):
            reason: Reason | None = None
            if isinstance(entry, Reason):
                reason = entry
            elif isinstance(entry, dict):
                raw_code = entry.get("code")
                code = str(raw_code).strip() if raw_code is not None and str(raw_code).strip() else "RISK_SIGNAL"
                raw_sev = str(entry.get("severity") or "").strip().lower()
                severity: RiskLevel = raw_sev if raw_sev in VALID_SEVERITIES else fallback_severity  # type: ignore[assignment]
                raw_msg = entry.get("message")
                message = str(raw_msg).strip() if raw_msg is not None and str(raw_msg).strip() else code
                reason = Reason(code=code, severity=severity, message=message)
            elif isinstance(entry, str) and entry.strip():
                code = "RISK_SIGNAL" if idx == 0 else f"RISK_SIGNAL_{idx + 1}"
                reason = Reason(code=code, severity=fallback_severity, message=entry.strip())

            if reason is not None:
                existing = best_by_code.get(reason.code)
                if (
                    existing is None
                    or SEVERITY_RANK[reason.severity] > SEVERITY_RANK[existing.severity]
                ):
                    best_by_code[reason.code] = reason

    ordered = sorted(
        best_by_code.values(),
        key=lambda r: SEVERITY_RANK[r.severity],
        reverse=True,
    )
    if ordered:
        return ordered[:3]

    if score >= MEDIUM_RISK_THRESHOLD:
        return [
            Reason(
                code="RISK_SIGNAL_DETECTED",
                severity=fallback_severity,
                message="Выявлен повышенный уровень риска по совокупности признаков",
            )
        ]
    if is_account:
        return [
            Reason(
                code="NORMAL_ACCOUNT_ACTIVITY",
                severity="low",
                message="По счёту не выявлено аномальных паттернов операций",
            )
        ]
    return [
        Reason(
            code="NORMAL_ACTIVITY",
            severity="low",
            message=(
                "Операция соответствует обычному профилю активности, "
                "явных признаков риска не выявлено"
            ),
        )
    ]


def _normalize_engine_tx_item(
    item: dict[str, Any],
    source_tx: NormalizedTransaction | None = None,
) -> TransactionOut:
    if not isinstance(item, dict):
        raise ValueError(f"Expected transaction dict from fraud_engine, got {type(item).__name__}")

    merged: dict[str, Any] = source_tx.model_dump() if source_tx is not None else {}
    for key, value in item.items():
        if value is not None:
            merged[key] = value

    tx_id = merged.get("tx_id") or merged.get("transaction_id")
    if tx_id is not None:
        tx_id_str = str(tx_id).strip()
        merged["tx_id"] = tx_id_str
        merged["transaction_id"] = tx_id_str

    from_account = merged.get("from_account") or merged.get("sender_account")
    if from_account is not None:
        merged["from_account"] = str(from_account).strip()

    to_account = merged.get("to_account") or merged.get("receiver_account")
    if to_account is not None:
        merged["to_account"] = str(to_account).strip()

    score = _normalize_score(item.get("risk_score", 0))
    merged["risk_score"] = score
    merged["risk_level"] = risk_level_from_score(score)
    merged["reasons"] = _normalize_reasons(item.get("reasons"), score, is_account=False)
    merged.setdefault("currency", "KZT")

    return TransactionOut.model_validate(merged)


def _normalize_engine_dict_response(
    raw_result: dict[str, Any],
    job_id: str,
    transactions: list[NormalizedTransaction],
) -> AnalyzeResponse:
    raw_txs = raw_result.get("transactions")
    if not isinstance(raw_txs, list) or len(raw_txs) != len(transactions):
        raise ValueError("fraud_engine dict response must include 'transactions' matching input length")

    source_by_id = {tx.tx_id: tx for tx in transactions}
    scored_transactions: list[TransactionOut] = []
    for idx, item in enumerate(raw_txs):
        if not isinstance(item, dict):
            raise ValueError("Each item in fraud_engine 'transactions' must be a dict")
        item_id = str(item.get("tx_id") or item.get("transaction_id") or "").strip()
        source_tx = source_by_id.get(item_id) or transactions[idx]
        scored_transactions.append(_normalize_engine_tx_item(item, source_tx))

    resolved_job_id = str(raw_result.get("job_id") or job_id)
    base_response = aggregate_response(resolved_job_id, scored_transactions)

    raw_accounts = raw_result.get("accounts")
    if isinstance(raw_accounts, list) and raw_accounts:
        agg_accounts = {acc.account_id: acc for acc in base_response.accounts}
        normalized_accounts: list[AccountOut] = []
        for raw_acc in raw_accounts:
            if not isinstance(raw_acc, dict):
                continue
            acc_id = str(raw_acc.get("account_id") or "").strip()
            if not acc_id:
                continue
            base_acc = agg_accounts.get(acc_id)
            acc_score = _normalize_score(
                raw_acc.get("risk_score", base_acc.risk_score if base_acc else 0)
            )
            acc_tags = (
                list(raw_acc["tags"])
                if isinstance(raw_acc.get("tags"), list)
                else (list(base_acc.tags) if base_acc else [])
            )
            acc_reasons = _normalize_reasons(raw_acc.get("reasons"), acc_score, is_account=True)
            normalized_accounts.append(
                AccountOut(
                    account_id=acc_id,
                    risk_score=acc_score,
                    risk_level=risk_level_from_score(acc_score),
                    in_count=int(
                        raw_acc.get("in_count", base_acc.in_count if base_acc else 0)
                    ),
                    out_count=int(
                        raw_acc.get("out_count", base_acc.out_count if base_acc else 0)
                    ),
                    total_volume=round(
                        float(
                            raw_acc.get(
                                "total_volume",
                                base_acc.total_volume if base_acc else 0.0,
                            )
                        ),
                        2,
                    ),
                    tags=acc_tags,
                    reasons=acc_reasons,
                )
            )
        accounts = normalized_accounts if normalized_accounts else base_response.accounts
    else:
        accounts = base_response.accounts

    raw_edges = raw_result.get("edges")
    if isinstance(raw_edges, list) and raw_edges:
        agg_edges = {(e.source, e.target): e for e in base_response.edges}
        normalized_edges: list[EdgeOut] = []
        for raw_edge in raw_edges:
            if not isinstance(raw_edge, dict):
                continue
            source = str(raw_edge.get("source") or "").strip()
            target = str(raw_edge.get("target") or "").strip()
            if not source or not target:
                continue
            base_edge = agg_edges.get((source, target))
            edge_score = _normalize_score(
                raw_edge.get("risk_score", base_edge.risk_score if base_edge else 0)
            )
            normalized_edges.append(
                EdgeOut(
                    source=source,
                    target=target,
                    tx_count=int(
                        raw_edge.get("tx_count", base_edge.tx_count if base_edge else 0)
                    ),
                    total_amount=round(
                        float(
                            raw_edge.get(
                                "total_amount",
                                base_edge.total_amount if base_edge else 0.0,
                            )
                        ),
                        2,
                    ),
                    risk_score=edge_score,
                    is_suspicious=edge_score >= HIGH_RISK_THRESHOLD,
                )
            )
        edges = normalized_edges if normalized_edges else base_response.edges
    else:
        edges = base_response.edges

    communities, community_map = detect_communities(scored_transactions, accounts)
    accounts = [
        acc.model_copy(update={"community_id": community_map.get(acc.account_id)})
        for acc in accounts
    ]

    summary = SummaryOut(
        total_transactions=len(scored_transactions),
        flagged_transactions=sum(
            1 for tx in scored_transactions if tx.risk_score >= HIGH_RISK_THRESHOLD
        ),
        total_accounts=len(accounts),
        max_risk_score=max((tx.risk_score for tx in scored_transactions), default=0),
        total_amount=round(sum(tx.amount for tx in scored_transactions), 2),
    )

    return AnalyzeResponse(
        job_id=resolved_job_id,
        summary=summary,
        transactions=scored_transactions,
        accounts=accounts,
        edges=edges,
        communities=communities,
    )


def analyze_transactions(transactions: list[NormalizedTransaction]) -> AnalyzeResponse:
    """Run fraud_engine if connected, otherwise return explainable deterministic 0..100 scores."""
    job_id = compute_job_id(transactions)
    engine_fn = _get_engine_callable()

    if engine_fn is not None:
        try:
            raw_result = engine_fn([tx.model_dump() for tx in transactions])
            if isinstance(raw_result, dict):
                return _normalize_engine_dict_response(raw_result, job_id, transactions)
            if isinstance(raw_result, list):
                if len(raw_result) != len(transactions):
                    raise ValueError(
                        f"fraud_engine returned {len(raw_result)} rows for {len(transactions)} inputs"
                    )
                source_by_id = {tx.tx_id: tx for tx in transactions}
                scored: list[TransactionOut] = []
                for idx, item in enumerate(raw_result):
                    if not isinstance(item, dict):
                        raise ValueError("fraud_engine list items must be dicts")
                    item_id = str(item.get("tx_id") or item.get("transaction_id") or "").strip()
                    source_tx = source_by_id.get(item_id) or transactions[idx]
                    scored.append(_normalize_engine_tx_item(item, source_tx))
                return aggregate_response(job_id, scored)
            raise TypeError(
                f"Unsupported fraud_engine return type: {type(raw_result).__name__}"
            )
        except Exception as exc:
            logger.warning(
                "fraud_engine execution failed; using deterministic fallback: %s",
                exc,
            )

    scored_fallback = _score_with_fallback_rules(transactions)
    return aggregate_response(job_id, scored_fallback)
