"""Engine tests. Run: python -m unittest discover -s fraud_engine/tests -t ."""

import random
import time
import unittest

from fraud_engine import ALERT_THRESHOLD, analyze, score_transactions
from fraud_engine.evaluate import evaluate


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

    def test_collector_cash_out_is_found(self):
        rows = [tx(n, f"10:{n}0:00", f"P{n}", "HUB", 49000 + n * 100) for n in range(5)]
        out = score_transactions(rows + [tx(9, "13:00:00", "HUB", "X", 245000)])
        self.assertIn("COLLECT_AND_FORWARD", codes(out[-1]))
        # The first payer is as suspicious as the last one.
        self.assertIn("FAN_IN_RECEIVER", codes(out[0]))
        self.assertEqual(out[0]["risk_level"], out[4]["risk_level"])

    def test_three_leg_chain_alerts_but_salary_and_rent_do_not(self):
        chain = score_transactions([
            tx(1, "10:00:00", "A", "B", 300000),
            tx(2, "10:30:00", "B", "C", 297000),
            tx(3, "11:00:00", "C", "D", 294000),
        ])
        for row in chain:
            self.assertIn("RELAY_CHAIN", codes(row))
            self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)
        rent = score_transactions([
            tx(1, "10:00:00", "EMPLOYER", "A", 260000),
            tx(2, "10:30:00", "A", "LANDLORD", 240000),
        ])
        for row in rent:
            self.assertLess(row["risk_score"], ALERT_THRESHOLD)

    def test_slow_chain_and_fee_taking_chain_alert(self):
        slow = [tx(1, "08:00:00", "A", "B", 300000), tx(2, "11:00:00", "B", "C", 297000), tx(3, "14:00:00", "C", "D", 294000)]
        fee = [tx(1, "10:00:00", "A", "B", 300000), tx(2, "10:30:00", "B", "C", 255000), tx(3, "11:00:00", "C", "D", 217000)]
        for rows in (slow, fee):
            for row in score_transactions(rows):
                self.assertIn("RELAY_CHAIN", codes(row))
                self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)

    def test_new_account_forwarding_a_large_sum_alerts(self):
        out = score_transactions([
            tx(1, "10:00:00", "A", "NEW", 900000), tx(2, "13:00:00", "NEW", "Z", 880000, age=3),
        ])
        self.assertIn("NEW_ACCOUNT_TRANSIT", codes(out[1]))
        self.assertGreaterEqual(out[1]["risk_score"], ALERT_THRESHOLD)

    def test_rent_hours_after_salary_does_not_alert(self):
        usual = [tx(n, f"0{n + 6}:00:00", "A", f"S{n}", 9000) for n in range(3)]
        out = score_transactions(usual + [
            tx(8, "10:00:00", "EMPLOYER", "A", 260000), tx(9, "14:00:00", "A", "LANDLORD", 240000),
        ])
        self.assertIn("AMOUNT_SPIKE", codes(out[-1]))
        self.assertLess(out[-1]["risk_score"], ALERT_THRESHOLD)

    def test_split_payment_to_one_recipient_alerts(self):
        out = score_transactions([tx(n, f"{10 + n}:00:00", "A", "B", 49700 + n) for n in range(4)])
        for row in out:
            self.assertIn("SPLIT_PAYMENT", codes(row))
            self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)
        self.assertLess(score_transactions([tx(1, "10:00:00", "A", "B", 49900)])[0]["risk_score"], 40)

    def test_night_series_alerts_but_day_payroll_does_not(self):
        def series(hour):
            return score_transactions([tx(n, f"{hour}:{n * 4:02d}:00", "A", f"R{n}", 60000 + n) for n in range(5)])
        for row in series("03"):
            self.assertIn("NIGHT_SERIES", codes(row))
            self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)
        for row in series("10"):
            self.assertLess(row["risk_score"], ALERT_THRESHOLD)

    def test_split_and_merged_sum_alerts_on_every_leg(self):
        rows = [tx(0, "10:00:00", "S", "HUB", 900000)]
        for n, x in enumerate((268000, 295000, 310000), 1):
            rows += [tx(n, f"10:1{n}:00", "HUB", f"M{n}", x), tx(n + 5, f"10:4{n}:00", f"M{n}", "END", x * 0.97)]
        for row in score_transactions(rows):
            self.assertIn("SPLIT_AND_MERGE", codes(row))
            self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)

    def test_staff_paying_the_same_landlord_is_not_a_split(self):
        rows = []
        for n in range(4):
            rows += [tx(n, f"10:0{n}:00", "EMPLOYER", f"P{n}", 260000), tx(n + 5, f"12:0{n}:00", f"P{n}", "LANDLORD", 240000)]
        for row in score_transactions(rows):
            self.assertNotIn("SPLIT_AND_MERGE", codes(row))
            self.assertLess(row["risk_score"], ALERT_THRESHOLD)

    def test_collector_alerts_only_when_the_money_leaves(self):
        paid = [tx(n, f"{8 + n:02d}:00:00", f"P{n}", "HUB", 20000 + n) for n in range(6)]
        for row in score_transactions(paid):
            self.assertLess(row["risk_score"], ALERT_THRESHOLD)
        for row in score_transactions(paid + [tx(9, "20:00:00", "HUB", "END", 118000, age=7)]):
            self.assertGreaterEqual(row["risk_score"], ALERT_THRESHOLD)

    def test_row_order_does_not_change_scores(self):
        rows = [tx(n, f"{n % 24:02d}:{n % 60:02d}:00", f"A{n % 7}", f"B{n % 5}", 1000 * (n % 13 + 1)) for n in range(60)]
        scores = {row["tx_id"]: row["risk_score"] for row in score_transactions(rows)}
        self.assertEqual(scores, {row["tx_id"]: row["risk_score"] for row in score_transactions(rows[::-1])})

    def test_city_and_channel_never_change_scores(self):
        rows = [tx(n, f"0{n % 6}:00:00", f"A{n % 5}", f"B{n % 7}", 1000 * n + 500) for n in range(40)]
        moved = [{**row, "city": "Актобе", "channel": "atm"} for row in rows]
        self.assertEqual(
            [r["risk_score"] for r in score_transactions(rows)],
            [r["risk_score"] for r in score_transactions(moved)],
        )

    def test_counterparty_does_not_inherit_full_risk(self):
        rows = [tx(n, f"1{n}:00:00", "A", f"B{n}", 1000) for n in range(4)]
        result = analyze(rows + [tx(9, "02:00:00", "A", "SHOP", 49900)])
        accounts = {a["account_id"]: a for a in result["accounts"]}
        self.assertLess(accounts["SHOP"]["risk_score"], accounts["A"]["risk_score"])
        for account in accounts.values():
            self.assertTrue(1 <= len(account["reasons"]) <= 3)

    def test_quality_does_not_regress(self):
        result = evaluate(seeds=range(500, 503))
        self.assertGreater(result["precision"], 0.85)
        self.assertGreater(result["recall"], 0.85)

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
