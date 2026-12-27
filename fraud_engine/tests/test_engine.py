"""Engine tests. Run: python -m unittest discover -s fraud_engine/tests -t ."""

import random
import time
import unittest

from fraud_engine import ALERT_THRESHOLD, score_transactions


def tx(n, stamp, src, dst, amount, age=365):
    return {
        "tx_id": f"T{n}",
        "transaction_id": f"T{n}",
        "timestamp": f"2026-11-14T{stamp}Z",
        "from_account": src,
        "to_account": dst,
        "amount": float(amount),
        "currency": "KZT",
        "channel": "web",
        "city": "Алматы",
        "sender_account_age_days": age,
    }


def codes(result):
    return {reason["code"] for reason in result["reasons"]}


class EngineTest(unittest.TestCase):
    def test_ring_is_found_and_alerts_with_transit(self):
        out = score_transactions([
            tx(1, "10:00:00", "A", "B", 80000),
            tx(2, "10:20:00", "B", "C", 79000),
            tx(3, "10:40:00", "C", "A", 78000),
        ])
        for row in out:
            self.assertIn("CYCLE_RETURN", codes(row))
        self.assertGreaterEqual(out[1]["risk_score"], ALERT_THRESHOLD)

    def test_refund_is_not_a_ring(self):
        out = score_transactions([
            tx(1, "10:00:00", "A", "B", 8000),
            tx(2, "15:00:00", "B", "A", 8000),
        ])
        self.assertFalse(any("CYCLE_RETURN" in codes(row) for row in out))

    def test_ring_must_follow_time_order(self):
        out = score_transactions([
            tx(1, "12:00:00", "A", "B", 8000),
            tx(2, "11:00:00", "B", "C", 8000),
            tx(3, "10:00:00", "C", "A", 8000),
        ])
        self.assertFalse(any("CYCLE_RETURN" in codes(row) for row in out))

    def test_profile_alone_never_alerts(self):
        [row] = score_transactions([tx(1, "14:00:00", "A", "B", 900000, age=1)])
        self.assertLess(row["risk_score"], 40)

    def test_single_behaviour_signal_does_not_alert(self):
        [row] = score_transactions([tx(1, "14:00:00", "A", "B", 49900)])
        self.assertLess(row["risk_score"], ALERT_THRESHOLD)

    def test_amount_spike(self):
        rows = [tx(n, f"1{n}:00:00", "A", f"B{n}", 1000) for n in range(3)]
        out = score_transactions(rows + [tx(9, "15:00:00", "A", "C", 9000)])
        self.assertIn("AMOUNT_SPIKE", codes(out[-1]))

    def test_order_shape_and_determinism(self):
        rows = [tx(2, "11:00:00", "B", "C", 10), tx(1, "10:00:00", "A", "B", 10)]
        first = score_transactions(rows)
        self.assertEqual([r["tx_id"] for r in first], ["T2", "T1"])
        self.assertEqual(first, score_transactions(rows))
        self.assertNotIn("risk_score", rows[0])
        for row in first:
            self.assertTrue(1 <= len(row["reasons"]) <= 3)
        self.assertEqual(score_transactions([]), [])

    def test_thousand_rows_are_fast(self):
        rng = random.Random(7)
        rows = [
            tx(
                n,
                f"{rng.randrange(24):02d}:{rng.randrange(60):02d}:00",
                f"A{rng.randrange(60)}",
                f"B{rng.randrange(20)}" if n % 2 else f"A{rng.randrange(60)}",
                rng.randrange(1000, 100000),
            )
            for n in range(1000)
        ]
        started = time.perf_counter()
        self.assertEqual(len(score_transactions(rows)), 1000)
        self.assertLess(time.perf_counter() - started, 5)


if __name__ == "__main__":
    unittest.main()
