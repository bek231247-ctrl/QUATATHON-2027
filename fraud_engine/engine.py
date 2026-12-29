"""Deterministic risk rules plus a capped anomaly model (standard library only).

Input: list of dicts shaped like ``backend.schemas.NormalizedTransaction``.
``score_transactions`` returns the same dicts, same order, plus ``risk_score``,
``risk_level``, ``reasons``. ``analyze`` also returns role-aware account scores.
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fraud_engine.anomaly import isolation_scores

ALERT_THRESHOLD = 70
MEDIUM_THRESHOLD = 40

# Each behavioural rule weighs less than ALERT_THRESHOLD, so one signal alone never alerts.
CYCLE_POINTS = 45
COLLECT_POINTS = 45
SPLIT_MERGE_POINTS = 45
CHAIN_POINTS = 40
TRANSIT_POINTS = 40
TRANSIT_SLOW_POINTS = 30  # forwarded within hours, not within the hour
TRANSIT_SOURCE_POINTS = 30
TRANSIT_SOURCE_SLOW_POINTS = 20
SPIKE_HIGH_POINTS = 40
SPIKE_POINTS = 30
SPIKE_EXPLAINED_POINTS = 15  # the money had just arrived, e.g. rent paid out of a salary
THRESHOLD_POINTS = 10  # one price like 49 900 is weak evidence; repeats are not
THRESHOLD_PAIR_POINTS = 20
THRESHOLD_REPEAT_POINTS = 40
SPLIT_PAYMENT_POINTS = 30  # on top of the line above: the repeats all go to one recipient
BURST_POINTS = 35
NIGHT_SERIES_POINTS = 55  # replaces BURST_POINTS at night
FAN_IN_POINTS = 30
NIGHT_POINTS = 15
NEW_RECIPIENT_POINTS = 15  # only on top of a sharp amount spike
NEW_ACCOUNT_POINTS = 15
NEW_ACCOUNT_TRANSIT_POINTS = 40  # replaces the line above when the account also forwards money
MODEL_MAX_POINTS = 12  # the model orders the queue; rules alone decide an alert
MODEL_REASON_POINTS = 9

# Raw points above the alert line are compressed, so strong cases stay ordered below 100.
SATURATION = 40

ROUND_THRESHOLDS = (50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000)
THRESHOLD_MARGIN = 0.04

CYCLE_MAX_HOPS = 5
CYCLE_WINDOW = timedelta(hours=48)
CYCLE_TOLERANCE = 0.30
CYCLE_SEARCH_LIMIT = 2000  # keeps dense graphs fast

TRANSIT_FAST = timedelta(hours=1)
TRANSIT_WINDOW = timedelta(hours=6)
FORWARD_MIN, FORWARD_MAX = 0.80, 1.05  # a mule may keep a fee of up to 20%
TRANSIT_MIN_AMOUNT = 10_000  # small sums match by coincidence
CHAIN_MIN_LEGS = 3
CHAIN_MAX_LEGS = 12
BURST_WINDOW = timedelta(minutes=10)
BURST_MIN = 4
NIGHT_SERIES_WINDOW = timedelta(minutes=30)
THRESHOLD_REPEAT_MIN = 3
FAN_IN_WINDOW = timedelta(hours=24)
FAN_IN_MIN = 5
COLLECT_WINDOWS = (timedelta(hours=24), timedelta(hours=48))
COLLECT_MIN_SENDERS = 4
COLLECT_MIN_TOTAL = 50_000
SMURF_MIN_SENDERS = 3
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
    return f"{value:,.0f}".replace(",", "\u00a0")  # non-breaking, so sums never wrap


def _gap(delta: timedelta) -> str:
    minutes = round(delta.total_seconds() / 60)
    if minutes < 1:
        return "несколько секунд"
    hours, rest = divmod(minutes, 60)
    return " ".join(([f"{hours} ч"] if hours else []) + ([f"{rest} мин"] if rest else []))


def _forwards(received: float, sent: float) -> bool:
    """True when ``sent`` is (almost) the whole of ``received``."""
    return received >= TRANSIT_MIN_AMOUNT and FORWARD_MIN * received <= sent <= FORWARD_MAX * received


def _level(score: int) -> str:
    if score >= ALERT_THRESHOLD:
        return "high"
    return "medium" if score >= MEDIUM_THRESHOLD else "low"


def _squash(points: float) -> int:
    """Linear up to the alert line, then approaches 100 without ever tying everything there."""
    if points <= ALERT_THRESHOLD:
        return round(points)
    room = 100 - ALERT_THRESHOLD
    return round(ALERT_THRESHOLD + room * (1 - math.exp(-(points - ALERT_THRESHOLD) / SATURATION)))


def _times(ratio: float) -> str:
    """Russian "в N раз(а)" with the right ending."""
    if ratio < 10 and round(ratio, 1) != int(round(ratio, 1)):
        return f"{ratio:.1f}".replace(".", ",") + " раза"
    n = round(ratio)
    few = n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    return f"{n} {'раза' if few else 'раз'}"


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


def _find_chains(
    rows: list[dict[str, Any]], times: list[datetime], outgoing: _Index
) -> dict[int, list[str]]:
    """Intermediary chains: A -> B -> C -> D, each account forwarding within hours.

    Salary in and rent out is two legs, so three are required.
    """
    order = sorted(range(len(rows)), key=lambda i: (times[i], i))
    onward: dict[int, int] = {}
    before: dict[int, int] = {}
    for i in order:
        amount, receiver = rows[i]["amount"], rows[i]["to_account"]
        options = [
            j
            for j in outgoing.between(receiver, times[i], times[i] + TRANSIT_WINDOW)
            if j != i
            and j not in before
            and rows[j]["to_account"] not in (rows[i]["from_account"], receiver)
            and _forwards(amount, rows[j]["amount"])
        ]
        if options:  # the closest amount is the likeliest continuation, then the earliest
            j = min(options, key=lambda j: (abs(rows[j]["amount"] - amount), times[j], j))
            onward[i], before[j] = j, i
    found: dict[int, list[str]] = {}
    for i in order:
        if i in before or i not in onward:
            continue
        legs = [i]
        while legs[-1] in onward and len(legs) < CHAIN_MAX_LEGS and onward[legs[-1]] not in legs:
            legs.append(onward[legs[-1]])
        if len(legs) >= CHAIN_MIN_LEGS:
            path = [rows[j]["from_account"] for j in legs] + [rows[legs[-1]]["to_account"]]
            for j in legs:
                found[j] = path
    return found


def _find_collectors(
    rows: list[dict[str, Any]], times: list[datetime], outgoing: _Index, incoming: _Index
) -> tuple[dict[int, tuple[float, int, timedelta]], dict[int, int]]:
    """Many people pay in, then one transfer empties the account.

    Returns {emptying transfer: (total, payers, time taken)} and {paying-in transfer: payers}.
    """
    emptied: dict[int, tuple[float, int, timedelta]] = {}
    paid_in: dict[int, int] = {}
    for i, row in enumerate(rows):
        for window in COLLECT_WINDOWS:
            legs = [
                j
                for j in incoming.between(row["from_account"], times[i] - window, times[i])
                if j != i and rows[j]["from_account"] not in (row["from_account"], row["to_account"])
            ]
            payers = {rows[j]["from_account"] for j in legs}
            total = sum(rows[j]["amount"] for j in legs)
            if (
                len(payers) >= COLLECT_MIN_SENDERS
                and total >= COLLECT_MIN_TOTAL
                and _forwards(total, row["amount"])
            ):
                emptied[i] = (total, len(payers), times[i] - times[legs[0]])
                for j in legs:
                    paid_in[j] = max(paid_in.get(j, 0), len(payers))
                break
    return emptied, paid_in


def _find_split_merges(
    rows: list[dict[str, Any]], times: list[datetime], outgoing: _Index, incoming: _Index
) -> dict[int, tuple[str, int, str]]:
    """One sum is split between several accounts and gathered again on another one.

    Returns {transfer: (splitting account, number of branches, gathering account)}.
    The splitting account must itself have just received the money: an employer whose staff
    all pay the same landlord does not match.
    """
    found: dict[int, tuple[str, int, str]] = {}
    for source, row in enumerate(rows):
        hub, start = row["to_account"], times[source]
        branches: dict[str, dict[str, tuple[int, int]]] = defaultdict(dict)
        for out in outgoing.between(hub, start, start + TRANSIT_WINDOW):
            middle = rows[out]["to_account"]
            if middle in (hub, row["from_account"]):
                continue
            for last in outgoing.between(middle, times[out], times[out] + TRANSIT_WINDOW):
                target = rows[last]["to_account"]
                if target not in (hub, middle) and _forwards(rows[out]["amount"], rows[last]["amount"]):
                    branches[target].setdefault(middle, (out, last))
        for target, legs in branches.items():
            if len(legs) >= 2 and _forwards(row["amount"], sum(rows[o]["amount"] for o, _ in legs.values())):
                for i in (source, *(i for pair in legs.values() for i in pair)):
                    found.setdefault(i, (hub, len(legs), target))
    return found


def _model_points(
    rows: list[dict[str, Any]], times: list[datetime], outgoing: _Index, incoming: _Index
) -> list[float]:
    """0..MODEL_MAX_POINTS per transfer from an Isolation Forest over behaviour features."""
    features = []
    seen_pairs: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        seen_pairs[(row["from_account"], row["to_account"])] += 1
    day = timedelta(hours=24)
    medians = {
        account: statistics.median(rows[j]["amount"] for j in outgoing.all(account))
        for account in {row["from_account"] for row in rows}
    }
    for i, row in enumerate(rows):
        sender, receiver, now = row["from_account"], row["to_account"], times[i]
        amount = max(row["amount"], 0.0)
        senders = {rows[j]["from_account"] for j in incoming.between(receiver, now - day, now + day)}
        features.append([
            math.log1p(amount),
            math.log1p(amount) - math.log1p(medians[sender]),
            float(now.hour <= 5),
            math.log1p(len(outgoing.between(sender, now - day, now + day))),
            math.log1p(len(senders)),
            math.log1p(len(incoming.between(sender, now - day, now))),
            math.log1p(seen_pairs[(sender, receiver)]),
        ])
    # The forest samples by position, so fix the order: a re-sorted file gets the same scores.
    order = sorted(range(len(rows)), key=lambda i: (times[i], str(rows[i].get("tx_id")), i))
    points = [0.0] * len(rows)
    for i, score in zip(order, isolation_scores([features[i] for i in order])):
        points[i] = MODEL_MAX_POINTS * min(1.0, max(0.0, (score - 0.40) / 0.30))
    return points


def _max_distinct_senders(
    rows: list[dict[str, Any]], times: list[datetime], arrivals: list[int], window: timedelta
) -> dict[int, int]:
    """For each arrival, the most distinct senders in any window that contains it.

    Looking both ways matters: the first transfers to a collector account are as suspicious
    as the last ones, even though nothing was visible yet when they were made.
    """
    best = {i: 0 for i in arrivals}
    lo = 0
    counts: dict[str, int] = defaultdict(int)
    for hi, last in enumerate(arrivals):
        counts[rows[last]["from_account"]] += 1
        while times[last] - times[arrivals[lo]] > window:
            sender = rows[arrivals[lo]]["from_account"]
            counts[sender] -= 1
            if not counts[sender]:
                del counts[sender]
            lo += 1
        for i in arrivals[lo:hi + 1]:
            best[i] = max(best[i], len(counts))
    return best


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
    chains = _find_chains(rows, times, outgoing)
    emptied, paid_in = _find_collectors(rows, times, outgoing, incoming)
    split_merges = _find_split_merges(rows, times, outgoing, incoming)
    model = _model_points(rows, times, outgoing, incoming)
    fan_in: dict[int, int] = {}
    for account in {row["to_account"] for row in rows}:
        fan_in.update(_max_distinct_senders(rows, times, incoming.all(account), FAN_IN_WINDOW))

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

        elif i in chains:  # a ring already covers its own legs
            signals.append((
                CHAIN_POINTS,
                "RELAY_CHAIN",
                "Цепочка посредников, каждый быстро переслал деньги дальше: "
                + " → ".join(chains[i]),
            ))

        if i in split_merges:
            hub, count, target = split_merges[i]
            signals.append((
                SPLIT_MERGE_POINTS,
                "SPLIT_AND_MERGE",
                f"{hub} разделил сумму на {count} счёта, и она снова собралась у {target}"
                if count < 5 else
                f"{hub} разделил сумму на {count} счетов, и она снова собралась у {target}",
            ))

        if i in emptied:
            total, count, span = emptied[i]
            signals.append((
                COLLECT_POINTS,
                "COLLECT_AND_FORWARD",
                f"Счёт собрал {_money(total)} от {count} отправителей за {_gap(span)} "
                "и отправил почти всё одним переводом",
            ))
        elif i in paid_in:
            signals.append((
                COLLECT_POINTS,
                "COLLECT_SOURCE",
                f"Получатель собрал деньги от {paid_in[i]} отправителей и вывел почти всё одним переводом",
            ))

        # Transit: the sender forwards money it has just received.
        received = [
            j
            for j in incoming.between(sender, now - TRANSIT_WINDOW, now)
            if j != i and rows[j]["from_account"] != sender
        ]
        waits = [now - times[j] for j in received if _forwards(rows[j]["amount"], amount)]
        # Several payments forwarded as one: the wait is counted from the last of them.
        for window in (TRANSIT_FAST, TRANSIT_WINDOW):
            pooled = [j for j in received if now - times[j] <= window]
            if _forwards(sum(rows[j]["amount"] for j in pooled), amount):
                waits.append(now - max(times[j] for j in pooled))
        if waits:
            wait = min(waits)
            signals.append((
                TRANSIT_POINTS if wait <= TRANSIT_FAST else TRANSIT_SLOW_POINTS,
                "PASS_THROUGH_TRANSIT",
                f"Транзит: счёт получил деньги и отправил их дальше через {_gap(wait)}",
            ))
        else:
            # The incoming leg: this receiver moves (almost) the same amount onward.
            onward = [
                times[j] - now
                for j in outgoing.between(receiver, now, now + TRANSIT_WINDOW)
                if j != i and rows[j]["to_account"] != receiver and _forwards(amount, rows[j]["amount"])
            ]
            if i in split_merges and split_merges[i][0] == receiver:
                signals.append((
                    TRANSIT_SOURCE_POINTS,
                    "PASS_THROUGH_SOURCE",
                    "Получатель переслал почти всю эту сумму дальше по частям",
                ))
            elif onward:
                wait = min(onward)
                quick = wait <= TRANSIT_FAST or i in chains
                signals.append((
                    TRANSIT_SOURCE_POINTS if quick else TRANSIT_SOURCE_SLOW_POINTS,
                    "PASS_THROUGH_SOURCE",
                    f"Получатель переслал почти всю эту сумму дальше через {_gap(wait)}",
                ))

        history = [rows[j]["amount"] for j in outgoing.all(sender) if j != i]
        if len(history) >= SPIKE_MIN_HISTORY:
            usual = statistics.median(history)
            if usual > 0 and amount >= 3 * usual:
                ratio = amount / usual
                explained = bool(waits) and min(waits) > TRANSIT_FAST
                signals.append((
                    SPIKE_EXPLAINED_POINTS if explained
                    else SPIKE_HIGH_POINTS if ratio >= 5 else SPIKE_POINTS,
                    "AMOUNT_SPIKE",
                    f"Сумма в {_times(ratio)} выше обычной для этого счёта",
                ))

                earlier = [j for j in outgoing.all(sender) if times[j] < now]
                if (
                    ratio >= 5
                    and not explained
                    and len(earlier) >= SPIKE_MIN_HISTORY
                    and all(rows[j]["to_account"] != receiver for j in earlier)
                ):
                    signals.append((
                        NEW_RECIPIENT_POINTS,
                        "NEW_RECIPIENT",
                        "Раньше этот счёт никогда не переводил деньги этому получателю",
                    ))

        limit = _near_threshold(amount)
        if limit is not None:
            similar = sum(
                1
                for j in outgoing.between(sender, now - FAN_IN_WINDOW, now + FAN_IN_WINDOW)
                if _near_threshold(rows[j]["amount"]) == limit
            )
            same_pair = [
                rows[j]["amount"]
                for j in outgoing.between(sender, now - FAN_IN_WINDOW, now + FAN_IN_WINDOW)
                if rows[j]["to_account"] == receiver and _near_threshold(rows[j]["amount"]) == limit
            ]
            message = f"Сумма чуть ниже круглого порога {_money(limit)}"
            if similar > 1:
                message += f", таких переводов за сутки: {similar}"
            # Smurfing: different senders, one receiver, the same threshold dodged.
            smurfs = {
                rows[j]["from_account"]
                for j in incoming.between(receiver, now - FAN_IN_WINDOW, now + FAN_IN_WINDOW)
                if _near_threshold(rows[j]["amount"]) == limit
            }
            coordinated = len(smurfs) >= SMURF_MIN_SENDERS
            if coordinated:
                message = (
                    f"Сумма чуть ниже порога {_money(limit)}, получателю за сутки "
                    f"пришли такие же от разных счетов: {len(smurfs)}"
                )
            signals.append((
                THRESHOLD_REPEAT_POINTS if similar >= THRESHOLD_REPEAT_MIN or coordinated
                else THRESHOLD_PAIR_POINTS if similar > 1 else THRESHOLD_POINTS,
                "STRUCTURING_THRESHOLD",
                message,
            ))
            if len(same_pair) >= THRESHOLD_REPEAT_MIN:
                signals.append((
                    SPLIT_PAYMENT_POINTS,
                    "SPLIT_PAYMENT",
                    f"Похоже на дробление: {len(same_pair)} таких переводов одному получателю, "
                    f"вместе {_money(sum(same_pair))}",
                ))

        # Largest number of the sender's transfers in any 10-minute window containing this one.
        burst = max(
            len(outgoing.between(sender, times[j], times[j] + BURST_WINDOW))
            for j in outgoing.between(sender, now - BURST_WINDOW, now)
        )
        series = max(
            (
                [k for k in outgoing.between(sender, times[j], times[j] + NIGHT_SERIES_WINDOW)
                 if times[k].hour <= 5]
                for j in outgoing.between(sender, now - NIGHT_SERIES_WINDOW, now)
            ),
            key=lambda found: len({rows[k]["to_account"] for k in found}),
        ) if now.hour <= 5 else []
        people = len({rows[k]["to_account"] for k in series})
        if people >= BURST_MIN:
            span = times[series[-1]] - times[series[0]]
            signals.append((
                NIGHT_SERIES_POINTS,
                "NIGHT_SERIES",
                f"Ночная серия: деньги ушли на {people} разных счетов за {_gap(span)}",
            ))
        elif burst >= BURST_MIN:
            signals.append((
                BURST_POINTS,
                "BURST_TRANSFERS",
                f"Серия из {burst} переводов со счёта за 10 минут",
            ))

        if fan_in[i] >= FAN_IN_MIN:
            signals.append((
                FAN_IN_POINTS,
                "FAN_IN_RECEIVER",
                f"Получатель за сутки принял деньги от {fan_in[i]} разных отправителей",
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
            if waits or i in emptied:
                signals.append((
                    NEW_ACCOUNT_TRANSIT_POINTS,
                    "NEW_ACCOUNT_TRANSIT",
                    f"Новый счёт (возраст в днях: {age}) сразу отправил дальше крупную сумму",
                ))
            else:
                signals.append((
                    NEW_ACCOUNT_POINTS,
                    "NEW_ACCOUNT_HIGH_VALUE",
                    f"Крупный перевод с нового счёта (возраст в днях: {age})",
                ))

        rule_points = sum(points for points, _, _ in signals)
        score = _squash(rule_points + model[i])
        if rule_points < ALERT_THRESHOLD:
            score = min(score, ALERT_THRESHOLD - 1)
        if model[i] >= MODEL_REASON_POINTS:
            signals.append((
                round(model[i]),
                "MODEL_ANOMALY",
                "Сочетание суммы, времени и частоты редкое для этой выборки (оценка модели)",
            ))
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


# Codes that say something about the receiving account too. Everything else describes the
# sender, so a shop or a victim's counterparty does not inherit the full score.
RECEIVER_CODES = frozenset({
    "CYCLE_RETURN", "RELAY_CHAIN", "PASS_THROUGH_SOURCE", "FAN_IN_RECEIVER",
    "COLLECT_SOURCE", "SPLIT_AND_MERGE",
})
# The same signals, worded for the account on the receiving end.
RECEIVER_WORDING = {
    "PASS_THROUGH_TRANSIT": "Получил деньги от транзитного счёта",
    "COLLECT_AND_FORWARD": "Получил деньги от счёта, который собрал их у многих отправителей",
    "AMOUNT_SPIKE": "Получил перевод, необычно крупный для отправителя",
    "NEW_RECIPIENT": "Получил крупный перевод от счёта, с которым раньше не был связан",
    "STRUCTURING_THRESHOLD": "Получил сумму чуть ниже круглого порога",
    "BURST_TRANSFERS": "Получил серию переводов за 10 минут",
    "NIGHT_OPERATION": "Получил перевод ночью",
    "SPLIT_PAYMENT": "Получил несколько таких переводов подряд, похоже на дробление суммы",
    "NIGHT_SERIES": "Получил один из ночной серии переводов на разные счета",
    "NEW_ACCOUNT_HIGH_VALUE": "Получил крупную сумму с нового счёта",
    "NEW_ACCOUNT_TRANSIT": "Получил деньги, которые новый счёт сразу переслал",
}
RECEIVER_SHARE = 0.6
REPEAT_BONUS = 3
REPEAT_BONUS_MAX = 9

ROLE_TAGS = {
    ("CYCLE_RETURN", "out"): "cycle",
    ("CYCLE_RETURN", "in"): "cycle",
    ("PASS_THROUGH_TRANSIT", "out"): "transit",
    ("PASS_THROUGH_SOURCE", "in"): "transit",
    ("COLLECT_AND_FORWARD", "out"): "collector",
    ("COLLECT_SOURCE", "in"): "collector",
    ("FAN_IN_RECEIVER", "in"): "collector",
}
HUB_MIN_TRANSFERS = 5


def score_accounts(scored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score accounts from their transfers, weighing which side of the transfer they were on."""
    legs: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for row in scored:
        legs[row["from_account"]].append(("out", row))
        if row["to_account"] != row["from_account"]:
            legs[row["to_account"]].append(("in", row))

    accounts = []
    for account in sorted(legs):
        best = 0.0
        alerts = 0
        tags: set[str] = set()
        found: dict[str, dict[str, Any]] = {}
        for side, row in legs[account]:
            codes = {reason["code"] for reason in row["reasons"]}
            involved = side == "out" or bool(codes & RECEIVER_CODES)
            if side == "out" and "COLLECT_SOURCE" in codes:
                involved = False  # people who paid a collector may well be its victims
            value = row["risk_score"] * (1.0 if involved else RECEIVER_SHARE)
            best = max(best, value)
            alerts += involved and row["risk_score"] >= ALERT_THRESHOLD
            for reason in row["reasons"]:
                code = reason["code"]
                if (code, side) in ROLE_TAGS:
                    tags.add(ROLE_TAGS[(code, side)])
                if code in ("NORMAL_ACTIVITY", "MODEL_ANOMALY"):
                    continue
                own = side == "out" or code in RECEIVER_CODES
                entry = found.setdefault(code, {"own": 0, "seen": 0, "rank": (-1, -1), "reason": reason})
                entry["own" if own else "seen"] += 1
                rank = (int(own), row["risk_score"])
                if rank > entry["rank"]:
                    message = reason["message"]
                    if not own:
                        message = RECEIVER_WORDING.get(code, message)
                    entry["rank"] = rank
                    entry["reason"] = {
                        "code": code,
                        "severity": reason["severity"] if own else "low",
                        "message": message,
                    }
        # Contract tags keep their v0.1.0 meaning; the ones above describe a suspicious role.
        if len({side for side, _ in legs[account]}) == 2:
            tags.add("pass_through")
        if len(legs[account]) >= HUB_MIN_TRANSFERS:
            tags.add("hub")
        # Repeats raise an account that already alerts; they never create an alert.
        if best >= ALERT_THRESHOLD and alerts > 1:
            best = min(100.0, best + min(REPEAT_BONUS_MAX, REPEAT_BONUS * (alerts - 1)))
        score = round(best)
        if best < ALERT_THRESHOLD:
            score = min(score, ALERT_THRESHOLD - 1)

        order = {"high": 2, "medium": 1, "low": 0}
        ranked = list(found.values())
        # Count only the side the reason describes, not both halves of a chain.
        for entry in found.values():
            entry["count"] = entry["own"] or entry["seen"]
        ranked.sort(
            key=lambda e: (order[e["reason"]["severity"]], *e["rank"], e["count"]), reverse=True
        )
        reasons = [
            {
                **entry["reason"],
                "message": entry["reason"]["message"]
                + (f" (операций: {entry['count']})" if entry["count"] > 1 else ""),
            }
            for entry in ranked[:3]
        ] or [{
            "code": "NORMAL_ACCOUNT_ACTIVITY",
            "severity": "low",
            "message": "По счёту не выявлено необычных операций",
        }]
        accounts.append({
            "account_id": account,
            "risk_score": score,
            "risk_level": _level(score),
            "tags": sorted(tags),
            "reasons": reasons,
        })
    return accounts


def analyze(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Backend entry point: scored transactions plus role-aware account scores."""
    scored = score_transactions(transactions)
    return {"transactions": scored, "accounts": score_accounts(scored)}
