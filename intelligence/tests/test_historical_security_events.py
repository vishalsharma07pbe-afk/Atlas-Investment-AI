import unittest
from datetime import date, timedelta

from app import historical_security_events as events


class HistoricalSecurityEventsTest(unittest.TestCase):
    def test_reviewed_exit_boundaries_and_distinct_equity_ids(self):
        events.validate_catalog()
        self.assertEqual(len(events.BY_ISIN), 6)
        for item in events.EVENTS:
            start = date.fromisoformat(item.suspended_from)
            events.assert_tradable(item.isin, start - timedelta(days=1))
            with self.assertRaisesRegex(ValueError, "KNOWN_SUSPENDED_SECURITY_TRADE"):
                events.assert_tradable(item.isin, start)
            with self.assertRaisesRegex(ValueError, "KNOWN_SUSPENDED_SECURITY_TRADE"):
                events.assert_tradable(item.isin, start + timedelta(days=90))
            if item.successor_isin:
                self.assertNotEqual(item.successor_isin, item.isin)
                events.assert_tradable(item.successor_isin, start)
        # No guarantee of trading availability for an unreviewed security.
        events.assert_tradable("INE999A01010", date(2024, 1, 1))

    def test_as_issued_replay_rejects_post_suspension_execution_marks(self):
        from app import policy_replay
        with self.assertRaisesRegex(ValueError, "KNOWN_SUSPENDED_SECURITY_TRADE"):
            policy_replay._mark("S:INE018I01017", {}, date(2022, 11, 23))

    def test_share_swap_does_not_assume_cash_or_settlement(self):
        cases = [
            ("INE018I01017", 101, 73, 73, 100),
            ("INE312H01016", 11, 3, 3, 10),
            ("INE001A01036", 26, 43, 17, 25),
            ("INE824B01021", 16, 1, 1, 15),
            ("INE674A01014", 11, 73, 7, 10),
        ]
        for isin, quantity, whole, numerator, denominator in cases:
            result = events.share_entitlement(isin, quantity)
            self.assertEqual(result["whole_shares"], whole)
            self.assertEqual(result["fraction_numerator"], numerator)
            self.assertEqual(result["fraction_denominator"], denominator)
            self.assertEqual(result["settlement_status"], "UNVERIFIED")
            self.assertIsNone(result["cash_proceeds"])
        with self.assertRaisesRegex(ValueError, "MERGER_TERMS_UNAVAILABLE"):
            events.share_entitlement("INE202B01012", 100)
        for value in (True, -1, 1.5):
            with self.assertRaisesRegex(ValueError, "SHARE_QUANTITY"):
                events.share_entitlement("INE018I01017", value)

    def test_corpus_review_counts_terminal_marks_without_authenticating(self):
        key = "INE018I01017"
        parsed = ([date(2022, 11, 22), date(2022, 11, 23), date(2022, 11, 24)],
                  [{key: [100, 10]}, {key: [100, 0]}, {key: [75, 0]}],
                  [[key], [], []], [set(), set(), {key}], [100, 100, 100], 0)
        out = events.review_corpus(parsed)
        row = next(x for x in out["events"] if x["isin"] == key)
        self.assertEqual(row["pre_suspension_observations"], 1)
        self.assertEqual(row["post_suspension_nonterminal_observations"], 1)
        self.assertEqual(row["supplied_terminal_dates"], ["2022-11-24"])
        self.assertFalse(row["terminal_mark_verified"])
        self.assertFalse(out["qualified"])
        report = events.research_report()
        self.assertEqual(report["merger_count"], 5)
        self.assertEqual(report["insolvency_delisting_count"], 1)
        self.assertEqual(events.share_entitlement("INE824B01021", 15)["successor_isin"], "INE081A01012")
        self.assertEqual(events.share_entitlement("INE674A01014", 10)["successor_isin"], "INE081A01020")
        self.assertEqual(report["verified_terminal_return_marks"], 0)
        self.assertEqual(report["verified_daily_price_histories"], 0)
        self.assertFalse(report["qualified"])


if __name__ == "__main__":
    unittest.main()
