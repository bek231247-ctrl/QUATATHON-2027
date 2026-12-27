"""Deterministic risk rules (standard library only).

Input: list of dicts shaped like ``backend.schemas.NormalizedTransaction``.
Output: the same dicts, same order, plus ``risk_score``, ``risk_level``, ``reasons``.
"""

from __future__ import annotations

import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

ALERT_THRESHOLD = 70
MEDIUM_THRESHOLD = 40

# Each behavioural rule weighs less than ALERT_THRESHOLD, so one signal alone never alerts.
CYCLE_POINTS = 45
TRANSIT_POINTS = 40
TRANSIT_SOURCE_POINTS = 30
SPIKE_HIGH_POINTS = 40
SPIKE_POINTS = 30
THRESHOLD_POINTS = 30
THRESHOLD_REPEAT_POINTS = 40
BURST_POINTS = 35
FAN_IN_POINTS = 30
NIGHT_POINTS = 15
NEW_ACCOUNT_POINTS = 15

ROUND_THRESHOLDS = (50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000)
THRESHOLD_MARGIN = 0.04

CYCLE_MAX_HOPS = 5
CYCLE_WINDOW = timedelta(hours=48)
CYCLE_TOLERANCE = 0.30
CYCLE_SEARCH_LIMIT = 2000  # keeps dense graphs fast

TRANSIT_WINDOW = timedelta(hours=1)
BURST_WINDOW = timedelta(minutes=10)
BURST_MIN = 4
FAN_IN_WINDOW = timedelta(hours=24)
FAN_IN_MIN = 5
SPIKE_MIN_HISTORY = 3
NEW_ACCOUNT_DAYS = 30
NEW_ACCOUNT_AMOUNT = 40_000


def _parse(timestamp: str) -> datetime:
    value = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ")


def _level(score: int) -> str:
    if score >= ALERT_THRESHOLD:
        return "high"
    return "medium" if score >= MEDIUM_THRESHOLD else "low"


class _Index:
    """Time-sorted transfers per account, for fast window lookups."""

    def __init__(self, rows: list[dict[str, Any]], times: list[datetime], key: str) -> None:
        grouped: dict[str, list[tuple[datetime, int]]] = defaultdict(list)
        for i, row in enumerate(rows):
            grouped[row[key]].append((times[i], i))
        self._items = {k: sorted(v) for k, v in grouped.items()}
        self._times = {k: [t for t, _ in v] for k, v in self._items.items()}

    def between(self, account: str, start: datetime, end: datetime) -> list[int]:
        times = self._times.get(account)
        if not times:
            return []
        lo, hi = bisect_left(times, start), bisect_right(times, end)
        return [i for _, i in self._items[account][lo:hi]]

    def all(self, account: str) -> list[int]:
        return [i for _, i in self._items.get(account, [])]


def _find_cycles(
    rows: list[dict[str, Any]], times: list[datetime], outgoing: _Index
) -> dict[int, list[str]]:
    """Money returning to its origin: A -> B -> C -> A, in time order, similar amounts.

    Returns {transaction index: account path} for every transfer on such a ring.
    """
    found: dict[int, list[str]] = {}
    for start in sorted(range(len(rows)), key=lambda i: (times[i], i)):
        origin = rows[start]["from_account"]
        if rows[start]["to_account"] == origin:
            continue
        base = rows[start]["amount"]
        deadline = times[start] + CYCLE_WINDOW
        low, high = base * (1 - CYCLE_TOLERANCE), base * (1 + CYCLE_TOLERANCE)
        stack = [[start]]
        steps = 0
        while stack and steps < CYCLE_SEARCH_LIMIT:
            path = stack.pop()
            last = path[-1]
            node = rows[last]["to_account"]
            visited = {rows[i]["from_account"] for i in path}
            for nxt in outgoing.between(node, times[last], deadline):
                steps += 1
                if not low <= rows[nxt]["amount"] <= high:
                    continue
                target = rows[nxt]["to_account"]
                if target == origin:
                    # A -> B -> A is usually a refund, so require at least 3 hops.
                    if len(path) >= 2:
                        ring = path + [nxt]
                        accounts = [rows[i]["from_account"] for i in ring] + [origin]
                        for i in ring:
                            found.setdefault(i, accounts)
                elif target not in visited and target != node and len(path) < CYCLE_MAX_HOPS - 1:
                    stack.append(path + [nxt])
    return found


def _near_threshold(amount: float) -> int | None:
    for limit in ROUND_THRESHOLDS:
        if limit * (1 - THRESHOLD_MARGIN) <= amount < limit:
            return limit
    return None


def score_transactions(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score every transaction 0..100 and attach 1..3 Russian reasons."""
    rows = [dict(tx) for tx in transactions]
    times = [_parse(row["timestamp"]) for row in rows]
    outgoing = _Index(rows, times, "from_account")
    incoming = _Index(rows, times, "to_account")
    cycles = _find_cycles(rows, times, outgoing)

    for i, row in enumerate(rows):
        now = times[i]
        sender, receiver = row["from_account"], row["to_account"]
        amount = row["amount"]
        signals: list[tuple[int, str, str]] = []

        if i in cycles:
            signals.append((
                CYCLE_POINTS,
                "CYCLE_RETURN",
                "Деньги вернулись по кругу: " + " → ".join(cycles[i]),
            ))

        # Transit: the sender forwards money it has just received.
        received = [
            j
            for j in incoming.between(sender, now - TRANSIT_WINDOW, now)
            if j != i and rows[j]["from_account"] != sender
        ]
        total_in = sum(rows[j]["amount"] for j in received)
        if amount > 0 and (
            any(0.90 * rows[j]["amount"] <= amount <= 1.05 * rows[j]["amount"] for j in received)
            or (total_in > 0 and 0.80 * total_in <= amount <= 1.05 * total_in)
        ):
            signals.append((
                TRANSIT_POINTS,
                "PASS_THROUGH_TRANSIT",
                "Транзит: счёт получил деньги и менее чем за час отправил их дальше",
            ))
        else:
            # The incoming leg: this receiver moves (almost) the same amount onward.
            if any(
                j != i
                and rows[j]["to_account"] != receiver
                and 0.90 * amount <= rows[j]["amount"] <= 1.05 * amount
                for j in outgoing.between(receiver, now, now + TRANSIT_WINDOW)
            ):
                signals.append((
                    TRANSIT_SOURCE_POINTS,
                    "PASS_THROUGH_SOURCE",
                    "Получатель в течение часа переслал почти всю эту сумму дальше",
                ))

        history = [rows[j]["amount"] for j in outgoing.all(sender) if j != i]
        if len(history) >= SPIKE_MIN_HISTORY:
            usual = statistics.median(history)
            if usual > 0 and amount >= 3 * usual:
                ratio = amount / usual
                signals.append((
                    SPIKE_HIGH_POINTS if ratio >= 5 else SPIKE_POINTS,
                    "AMOUNT_SPIKE",
                    f"Сумма в {ratio:.1f} раза выше обычной для этого счёта",
                ))

        limit = _near_threshold(amount)
        if limit is not None:
            similar = sum(
                1
                for j in outgoing.between(sender, now - FAN_IN_WINDOW, now + FAN_IN_WINDOW)
                if _near_threshold(rows[j]["amount"]) == limit
            )
            message = f"Сумма чуть ниже круглого порога {_money(limit)}"
            if similar > 1:
                message += f", таких переводов за сутки: {similar}"
            signals.append((
                THRESHOLD_REPEAT_POINTS if similar > 1 else THRESHOLD_POINTS,
                "STRUCTURING_THRESHOLD",
                message,
            ))

        # Largest number of the sender's transfers in any 10-minute window containing this one.
        burst = max(
            len(outgoing.between(sender, times[j], times[j] + BURST_WINDOW))
            for j in outgoing.between(sender, now - BURST_WINDOW, now)
        )
        if burst >= BURST_MIN:
            signals.append((
                BURST_POINTS,
                "BURST_TRANSFERS",
                f"Серия из {burst} переводов со счёта за 10 минут",
            ))

        senders = {
            rows[j]["from_account"]
            for j in incoming.between(receiver, now - FAN_IN_WINDOW, now)
        }
        if len(senders) >= FAN_IN_MIN:
            signals.append((
                FAN_IN_POINTS,
                "FAN_IN_RECEIVER",
                f"Получатель за сутки принял деньги от {len(senders)} разных отправителей",
            ))

        if now.hour <= 5:
            signals.append((
                NIGHT_POINTS,
                "NIGHT_OPERATION",
                f"Перевод ночью, в {now:%H:%M}",
            ))

        # Account age only adds weight to a large amount; city and channel are never scored.
        age = row.get("sender_account_age_days")
        if age is not None and age <= NEW_ACCOUNT_DAYS and amount >= NEW_ACCOUNT_AMOUNT:
            signals.append((
                NEW_ACCOUNT_POINTS,
                "NEW_ACCOUNT_HIGH_VALUE",
                f"Крупный перевод с нового счёта (возраст в днях: {age})",
            ))

        score = min(100, sum(points for points, _, _ in signals))
        signals.sort(key=lambda s: s[0], reverse=True)
        reasons = [
            {
                "code": code,
                "severity": "high" if points >= 40 else "medium" if points >= 25 else "low",
                "message": message,
            }
            for points, code, message in signals[:3]
        ] or [{
            "code": "NORMAL_ACTIVITY",
            "severity": "low",
            "message": "Явных признаков риска не выявлено",
        }]

        row["risk_score"] = score
        row["risk_level"] = _level(score)
        row["reasons"] = reasons

    return rows


analyze = score_transactions
