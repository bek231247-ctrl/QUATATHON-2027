"""Deterministic graph community detection over elevated-risk and chain links."""

from __future__ import annotations

from collections import defaultdict, deque

from backend.schemas import (
    AccountOut,
    CommunityOut,
    HIGH_RISK_THRESHOLD,
    MEDIUM_RISK_THRESHOLD,
    RiskLevel,
    TransactionOut,
)

COMMUNITY_REASON_CODES = frozenset(
    {
        "CYCLE_RETURN",
        "RELAY_CHAIN",
        "COLLECT_AND_FORWARD",
        "PASS_THROUGH_TRANSIT",
        "PASS_THROUGH_SOURCE",
        "FAN_IN_RECEIVER",
    }
)

BASELINE_REASON_CODES = frozenset({"NORMAL_ACTIVITY", "NORMAL_ACCOUNT_ACTIVITY"})


def _level(score: int) -> RiskLevel:
    if score >= HIGH_RISK_THRESHOLD:
        return "high"
    if score >= MEDIUM_RISK_THRESHOLD:
        return "medium"
    return "low"


def _is_community_tx(tx: TransactionOut) -> bool:
    if tx.from_account == tx.to_account:
        return False
    if tx.risk_score >= MEDIUM_RISK_THRESHOLD:
        return True
    return any(r.code in COMMUNITY_REASON_CODES for r in tx.reasons)


def detect_communities(
    transactions: list[TransactionOut],
    accounts: list[AccountOut],
) -> tuple[list[CommunityOut], dict[str, str]]:
    """Group connected accounts linked by medium/high-risk or chain transfers (BFS)."""
    adj: dict[str, set[str]] = defaultdict(set)
    relevant_txs: list[TransactionOut] = []

    for tx in transactions:
        if not _is_community_tx(tx):
            continue
        relevant_txs.append(tx)
        adj[tx.from_account].add(tx.to_account)
        adj[tx.to_account].add(tx.from_account)

    visited: set[str] = set()
    raw_groups: list[list[str]] = []

    for node in sorted(adj):
        if node in visited:
            continue
        queue: deque[str] = deque([node])
        visited.add(node)
        component: list[str] = []
        while queue:
            current = queue.popleft()
            component.append(current)
            for neighbor in sorted(adj[current]):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        if len(component) >= 2:
            raw_groups.append(sorted(component))

    account_scores = {acc.account_id: acc.risk_score for acc in accounts}
    candidates: list[dict[str, object]] = []

    for members in raw_groups:
        member_set = set(members)
        tx_count = 0
        total_volume = 0.0
        max_risk = max((account_scores.get(m, 0) for m in members), default=0)
        reason_codes: set[str] = set()

        for tx in relevant_txs:
            if tx.from_account in member_set and tx.to_account in member_set:
                tx_count += 1
                total_volume += tx.amount
                if tx.risk_score > max_risk:
                    max_risk = tx.risk_score
                for reason in tx.reasons:
                    if reason.code not in BASELINE_REASON_CODES:
                        reason_codes.add(reason.code)

        has_cycle = "CYCLE_RETURN" in reason_codes
        has_relay = "RELAY_CHAIN" in reason_codes
        if has_cycle:
            label = "Кольцо и связи"
        elif has_relay:
            label = "Цепочка посредников"
        elif max_risk >= HIGH_RISK_THRESHOLD:
            label = "Группа повышенного риска"
        else:
            label = "Связанная группа"

        candidates.append(
            {
                "label": label,
                "accounts": members,
                "size": len(members),
                "tx_count": tx_count,
                "total_volume": round(total_volume, 2),
                "max_risk_score": int(max_risk),
                "risk_level": _level(int(max_risk)),
                "has_cycle": has_cycle,
                "has_relay": has_relay,
                "reason_codes": sorted(reason_codes),
            }
        )

    candidates.sort(
        key=lambda g: (
            -int(g["max_risk_score"]),
            -int(bool(g["has_cycle"])),
            -int(bool(g["has_relay"])),
            -int(g["size"]),
            str(g["accounts"][0]),  # type: ignore[index]
        )
    )

    communities: list[CommunityOut] = []
    account_to_community: dict[str, str] = {}
    for idx, group in enumerate(candidates, start=1):
        comm_id = f"COMM_{idx:02d}"
        members = group["accounts"]
        communities.append(
            CommunityOut(
                community_id=comm_id,
                label=str(group["label"]),
                accounts=list(members),  # type: ignore[arg-type]
                size=int(group["size"]),
                tx_count=int(group["tx_count"]),
                total_volume=float(group["total_volume"]),
                max_risk_score=int(group["max_risk_score"]),
                risk_level=group["risk_level"],  # type: ignore[arg-type]
                has_cycle=bool(group["has_cycle"]),
                has_relay=bool(group["has_relay"]),
                reason_codes=list(group["reason_codes"]),  # type: ignore[arg-type]
            )
        )
        for acc_id in members:  # type: ignore[union-attr]
            account_to_community[acc_id] = comm_id

    return communities, account_to_community
