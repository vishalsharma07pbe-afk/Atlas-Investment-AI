import unittest
from datetime import date,timedelta
from math import exp
from app import stock_price_experiment as s

class PriceExperimentTest(unittest.TestCase):
    def test_holdout_reports_mean_and_median_on_same_cases_as_unchanged(self):
        errors=s.holdout_price_errors([(1.1,1.1),(1.1,1.1),(1.1,1.7)])
        self.assertEqual(errors["median_absolute_error_pp"],0)
        self.assertEqual(errors["mean_absolute_error_pp"],20)
        self.assertEqual(errors["unchanged_baseline_median_absolute_error_pp"],10)
        self.assertEqual(errors["unchanged_baseline_error_pp"],30)

    def test_fit_and_reproducibility(self):
        returns=[.002 if i%2 else -.001 for i in range(252)]
        prices=[100.]
        for v in returns:prices.append(prices[-1]*exp(v))
        m=s.fit(prices)
        self.assertIsNotNone(m)
        a=s.distribution(m,63,42,paths=256)
        self.assertEqual(a,s.distribution(m,63,42,paths=256))
        self.assertLess(a["p10_factor"],a["p50_factor"])
        self.assertLess(a["p50_factor"],a["p90_factor"])
        self.assertIsNone(s.distribution(m,63,42,jump=True))
        self.assertIsNone(s.fit([100.]*253))
        self.assertIsNone(s.fit([100.]*252))
    def test_jump_requires_observed_tail(self):
        prices=[100.]
        for i in range(252):
            v=.08 if i%40==0 else (.005 if i%2 else -.005)
            prices.append(prices[-1]*exp(v))
        m=s.fit(prices)
        self.assertGreaterEqual(m["jump"]["observations"],5)
        self.assertIsNotNone(s.distribution(m,1260,1,jump=True,paths=128))
    def test_exact_identity_and_adjustment_gate(self):
        identity={"id":1,"exchange":"NSE","isin":"INE002A01018","active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY"}
        today=date(2026,12,10)
        self.assertEqual(s.report({"instrument":identity},None,today,1)["blockers"],["MINIMUM_ADJUSTED_HISTORY_REQUIRED"])
        rows=[{"trade_date":(today-timedelta(days=253-i)).isoformat(),"adjustment_status":"RAW_UNADJUSTED"} for i in range(253)]
        self.assertEqual(s.report({"instrument":identity,"candles":rows},None,today,1)["blockers"],["SINGLE_SOURCE_COMPLETED_ADJUSTED_HISTORY_REQUIRED"])
        self.assertFalse(s.report({"instrument":identity},None,today,2)["qualified"])
    def test_report_uses_exact_calendar_and_provenance(self):
        today=date(2026,12,10);first=today-timedelta(days=400)
        days=[];rows=[];close=100.
        for i in range(400):
            day=first+timedelta(days=i);regular=day.weekday()<5
            # Explicit documented BSE live special session, not a regular day.
            special=day==date(2026,2,1)
            days.append({"trade_date":day.isoformat(),"state":"SPECIAL_SESSION_UNSUPPORTED" if special else "REGULAR" if regular else "CLOSED"})
            if regular or special:
                close*=exp(.002 if i%2 else -.001)
                rows.append({"trade_date":day.isoformat(),"open":close,"high":close,"low":close,"close":close,"volume":100,"adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":"TEST","revision":1})
        identity={"id":1,"exchange":"BSE","isin":"INE002A01018","active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY","symbol":"RELIANCE","corporate_action_context":"[]","latest_action_date":None,"action_context_through":(today-timedelta(days=1)).isoformat()}
        raw={"instrument":identity,"candles":rows}
        calendar={"exchange":"BSE","through":(today-timedelta(days=1)).isoformat(),"days":days}
        out=s.report(raw,calendar,today,1)
        self.assertEqual(out["status"],"CONDITIONAL_PRICE_DISTRIBUTIONS")
        self.assertEqual(len(out["horizons"]),6)
        self.assertFalse(out["qualified"])
        self.assertEqual(out["source"],"TEST")
        from app.replay_evidence import DAILY_SPECIAL_MATCH
        self.assertEqual(out["calendar_status"],DAILY_SPECIAL_MATCH)
        missing={**raw,"candles":[r for r in rows if r["trade_date"]!="2026-02-01"]}
        self.assertEqual(s.report(missing,calendar,today,1)["blockers"],["MATCHED_HISTORICAL_SESSIONS_REQUIRED"])
        self.assertEqual(s.report(raw,None,today,1)["status"],"WITHHELD")
