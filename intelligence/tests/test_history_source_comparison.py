import unittest
from datetime import date
from app.history_source_comparison import compare
class SourceComparisonTest(unittest.TestCase):
    def test_gap_and_unknown_basis_never_write(self):
        identity={"isin":"INE002A01018","exchange":"NSE","symbol":"RELIANCE"}
        raw={"instrument":identity,"candles":[{"trade_date":"2026-12-07","close":100,"adjustment_status":"ADJUSTED","source_code":"UPSTOX"}]}
        alt={**identity,"rows":[{"date":"2026-12-07","close":102},{"date":"2026-12-08","close":103}]}
        cal={"exchange":"NSE","days":[{"trade_date":"2026-12-07","state":"REGULAR"},{"trade_date":"2026-12-08","state":"REGULAR"}]}
        r=compare(raw,alt,cal,date(2026,12,7),date(2026,12,8))
        self.assertEqual(r["alternative_gap_candidates"],["2026-12-08"])
        self.assertEqual(r["comparisons"][0]["numeric_difference_percent"],2)
        self.assertFalse(r["canonical_write"]);self.assertFalse(r["qualified"])
        alt["isin"]="INE123A01018"
        self.assertEqual(compare(raw,alt,cal,date(2026,12,7),date(2026,12,8))["status"],"RECONCILIATION_UNAVAILABLE")
