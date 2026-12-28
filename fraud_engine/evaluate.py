"""Quality check on labelled synthetic data: python -m fraud_engine.evaluate

The labels come from this generator, so the numbers compare engine versions with each other.
They are not an estimate of accuracy on real bank data.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Callable

from fraud_engine.engine import ALERT_THRESHOLD, score_transactions

START = datetime(2026, 11, 1)


def generate(seed: int, background: int = 850) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return (transactions, {tx_id: scenario}) where only suspicious rows have a scenario."""
    rng = random.Random(seed)
    raw: list[tuple[datetime, str, str, float, int, str | None]] = []
    ages = defaultdict(lambda: rng.randrange(40, 2500))
    fresh = iter(range(10_000))

    def day(hour_from: int, hour_to: int) -> datetime:
        return START + timedelta(
            days=rng.randrange(55), hours=rng.randrange(hour_from, hour_to),
            minutes=rng.randrange(60), seconds=rng.randrange(60),
        )

    def add(when, src, dst, amount, label=None):
        raw.append((when, src, dst, float(round(amount)), ages[src], label))

    def drop() -> str:
        name = f"M{next(fresh):04d}"
        ages[name] = rng.choice([rng.randrange(3, 30), rng.randrange(30, 600)])
        return name

    people = [f"P{i:03d}" for i in range(90)]
    shops = [f"S{i:02d}" for i in range(12)]
    typical = {p: rng.uniform(4_000, 45_000) for p in people}

    # Ordinary life, including lookalikes that should NOT alert.
    for _ in range(background):
        p = rng.choice(people)
        dst = rng.choice(shops) if rng.random() < 0.6 else rng.choice([q for q in people if q != p])
        hours = (0, 6) if rng.random() < 0.05 else (7, 24)
        add(day(*hours), p, dst, typical[p] * rng.lognormvariate(0, 0.45))
    for _ in range(12):  # "49 900" price tags
        add(day(9, 22), rng.choice(people), rng.choice(shops), rng.choice([49_900, 99_900, 48_990]))
    for _ in range(6):  # refunds
        a, b, t, x = rng.choice(people), rng.choice(shops), day(9, 20), rng.uniform(5e3, 6e4)
        add(t, a, b, x)
        add(t + timedelta(hours=rng.uniform(1, 40)), b, a, x)
    for _ in range(5):  # salary in, rent out
        p, t = rng.choice(people), day(9, 20)
        add(t, "EMPLOYER", p, 260_000)
        add(t + timedelta(minutes=rng.randrange(10, 55)), p, "LANDLORD", 235_000)
    for _ in range(3):  # gift collection that stays with the organiser
        host, t = rng.choice(people), day(10, 18)
        for p in rng.sample(people, 7):
            add(t + timedelta(minutes=rng.randrange(300)), p, host, 5_000)

    # Suspicious scenarios with varied size, speed and time of day.
    for _ in range(4):
        ring = [drop() for _ in range(rng.randrange(3, 6))]
        t, x = day(0, 24), rng.uniform(80_000, 600_000)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            add(t, a, b, x, "ring")
            t += timedelta(minutes=rng.randrange(8, 58))
            x *= rng.uniform(0.95, 0.995)
    for _ in range(4):
        chain = [drop() for _ in range(rng.randrange(4, 6))]
        t, x = day(0, 24), rng.choice([49_900, 99_500, 198_000, rng.uniform(1e5, 7e5)])
        for a, b in zip(chain, chain[1:]):
            add(t, a, b, x, "relay")
            t += timedelta(minutes=rng.randrange(5, 50))
            x *= rng.uniform(0.96, 0.995)
    for _ in range(4):
        hub, t, pot = drop(), day(0, 20), 0.0
        for _ in range(rng.randrange(5, 9)):
            x = rng.uniform(48_600, 49_950)
            add(t, drop(), hub, x, "collect")
            pot += x
            t += timedelta(minutes=rng.randrange(10, 50))
        add(t + timedelta(minutes=rng.randrange(20, 240)), hub, drop(), pot * 0.97, "collect")
    for _ in range(3):
        a, b, t = drop(), drop(), day(0, 24)
        for _ in range(rng.randrange(4, 7)):
            add(t, a, b, rng.uniform(96_500, 99_900), "burst")
            t += timedelta(seconds=rng.randrange(40, 130))
    for _ in range(4):
        victim = rng.choice(people)
        add(day(0, 5), victim, drop(), typical[victim] * rng.uniform(9, 20), "takeover")

    # Harder cases: mules who wait, mules who keep a fee, fresh accounts used once.
    for label, gap, keep in (("slow_relay", (61, 330), (0.95, 0.995)), ("fee_relay", (5, 50), (0.81, 0.90))):
        for _ in range(3):
            chain = [drop() for _ in range(rng.randrange(4, 6))]
            t, x = day(0, 24), rng.uniform(1e5, 7e5)
            for a, b in zip(chain, chain[1:]):
                add(t, a, b, x, label)
                t += timedelta(minutes=rng.randrange(*gap))
                x *= rng.uniform(*keep)
    for _ in range(4):
        mule, t, x = drop(), day(7, 18), rng.uniform(2e5, 9e5)
        ages[mule] = rng.randrange(1, 20)
        add(t, drop(), mule, x, "fresh_mule")
        add(t + timedelta(minutes=rng.randrange(20, 300)), mule, drop(), x * rng.uniform(0.92, 0.98), "fresh_mule")
    # Their innocent lookalikes.
    for _ in range(5):  # rent paid hours after the salary
        p, t = rng.choice(people), day(9, 16)
        add(t, "EMPLOYER", p, 260_000)
        add(t + timedelta(minutes=rng.randrange(61, 350)), p, "LANDLORD", rng.uniform(215_000, 250_000))
    for _ in range(6):  # a friend pays back, the money is spent the same day
        p, t, x = rng.choice(people), day(9, 18), rng.uniform(15_000, 60_000)
        add(t, rng.choice([q for q in people if q != p]), p, x)
        add(t + timedelta(minutes=rng.randrange(20, 340)), p, rng.choice(shops), x * rng.uniform(0.80, 1.0))
    for n in range(4):  # new customers with a first salary
        p, t = f"N{n}", day(9, 16)
        ages[p] = rng.randrange(3, 30)
        add(t, "EMPLOYER", p, 240_000)
        add(t + timedelta(minutes=rng.randrange(20, 340)), p, rng.choice(shops + ["LANDLORD"]), rng.uniform(40_000, 220_000))

    raw.sort(key=lambda r: r[0])
    rows, labels = [], {}
    for n, (when, src, dst, amount, age, label) in enumerate(raw):
        tx_id = f"E{n:05d}"
        rows.append({
            "tx_id": tx_id, "transaction_id": tx_id, "timestamp": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "from_account": src, "to_account": dst, "amount": amount, "currency": "KZT",
            "sender_account_age_days": age,
        })
        if label:
            labels[tx_id] = label
    return rows, labels


def evaluate(scorer: Callable = score_transactions, seeds: range = range(500, 510)) -> dict[str, Any]:
    tp = fp = fn = 0
    ap_total = 0.0
    recall: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for seed in seeds:
        rows, labels = generate(seed)
        scored = scorer(rows)
        for row in scored:
            hit, bad = row["risk_score"] >= ALERT_THRESHOLD, row["tx_id"] in labels
            tp += hit and bad
            fp += hit and not bad
            fn += bad and not hit
            if bad:
                recall[labels[row["tx_id"]]][0] += hit
                recall[labels[row["tx_id"]]][1] += 1
        # Average precision with ties resolved pessimistically (ordinary rows first).
        ranked = sorted(scored, key=lambda r: (-r["risk_score"], r["tx_id"] in labels))
        seen, ap = 0, 0.0
        for place, row in enumerate(ranked, 1):
            if row["tx_id"] in labels:
                seen += 1
                ap += seen / place
        ap_total += ap / len(labels)
    precision, rec = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {
        "precision": precision,
        "recall": rec,
        "f1": 2 * precision * rec / max(1e-9, precision + rec),
        "average_precision": ap_total / len(seeds),
        "false_alerts": fp,
        "recall_by_scenario": {k: a / b for k, (a, b) in sorted(recall.items())},
    }


if __name__ == "__main__":
    result = evaluate()
    print("10 синтетических наборов, порог", ALERT_THRESHOLD)
    for key in ("precision", "recall", "f1", "average_precision"):
        print(f"  {key:18} {result[key]:.3f}")
    print(f"  {'false_alerts':18} {result['false_alerts']}")
    for name, value in result["recall_by_scenario"].items():
        print(f"    recall/{name:11} {value:.3f}")
