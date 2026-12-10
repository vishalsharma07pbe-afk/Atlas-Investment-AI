import sqlite3,unittest,json
from datetime import datetime,timezone,timedelta,date
from fractions import Fraction
from app import capital_reconciliation as c
from test_integrated_valuation import inputs,ISIN

class CapitalReconciliationTests(unittest.TestCase):
    def test_retained_quarterly_counts_remain_dated(self):
        _,_,share,price=inputs()
        t=datetime(2026,11,29,5,tzinfo=timezone.utc)
        first={**share,"period":"2026-06-30","source_sha256":"c"*64,
               "share_capital":{**share["share_capital"],"outstanding_shares":50000000,
                   "fully_paid_shares":50000000,"fully_diluted_shares":50000000}}
        db=sqlite3.connect(":memory:")
        try:
            self.assertTrue(c.retain(db,first,t-timedelta(days=60)))
            self.assertTrue(c.retain(db,share,t))
            self.assertFalse(c.retain(db,share,t+timedelta(hours=1)))
            share["capital_observations"]=c.history(db,share,t)
            self.assertEqual(len(share["capital_observations"]),2)
            events=[{"date":"2026-08-01","action_type":"SPLIT","multiplier_exact":"2"}]
            sheet=c.worksheet(share,events,price)
            self.assertEqual(sheet["bridges"][0]["status"],"REPORTED_COUNTS_MATCH_KNOWN_ACTIONS")
            self.assertFalse(sheet["qualified"])
            self.assertEqual(sheet["unreviewed_tail_days"],58)
            self.assertEqual(c.worksheet(share,[],price)["bridges"][0]["status"],"ACTION_REVIEW_REQUIRED")
            changed={**share,"source_sha256":"d"*64,"share_capital":{**share["share_capital"],
                     "outstanding_shares":100000001,"fully_paid_shares":100000001,"fully_diluted_shares":100000001}}
            self.assertTrue(c.retain(db,changed,t+timedelta(hours=1)))
            share["capital_observations"]=c.history(db,share,t+timedelta(hours=1))
            self.assertEqual(c.worksheet(share,events,price)["same_period_conflicts"],["2026-09-30"])
        finally:db.close()

    def test_explicit_local_action_ratios_conflict_across_venues(self):
        action={"ex_date":"2026-11-01","action_type":"SPLIT","ratio":"2",
                "ratio_basis":"POST_SHARES_PER_PRE_SHARE","isin":ISIN,"source_revision":"test-1","cash_amount":None}
        registry={"isin":ISIN,"action_context_through":"2026-11-28","corporate_action_context":json.dumps([action])}
        a=c.local_events(registry)
        self.assertEqual(a,[{"date":"2026-11-01","action_type":"SPLIT","multiplier_exact":"2"}])
        registry["corporate_action_context"]=json.dumps([{**action,"ratio":"3"}])
        b=c.local_events(registry)
        events=c.merge_events([], [{"recorded_capital_actions":a},{"recorded_capital_actions":b}],date(2026,11,27))
        self.assertTrue(events[0]["multiplier_conflict"])
        self.assertFalse(c.matches_ratio(events[0],Fraction(2)))
        self.assertEqual(c.merge_events([{"date":"2026-11-01","action_type":"SPLIT"}],
            [{"recorded_capital_actions":a}],date(2026,11,27)),a)


    def test_fiscal_bridge_uses_outstanding_not_weighted_eps_shares(self):
        capital={"status":"DATED_REPORTED_CAPITAL_CHECKPOINTS","qualified":False,"isin":ISIN,
                 "audited_period":"2026-03-31","quarterly_period":"2026-09-30",
                 "audited_fiscal_close_shares":50,"audited_weighted_diluted_shares":49,
                 "quarterly_outstanding_shares":100,"source_hashes":["a"*64,"b"*64]}
        event={"date":"2026-08-01","action_type":"SPLIT","multiplier_exact":"2"}
        result=c.fiscal_bridge(capital,[event])
        self.assertEqual(result["status"],"REPORTED_OUTSTANDING_MATCHED")
        self.assertEqual(result["unexplained_outstanding_change"],"0")
        self.assertFalse(result["qualified"])
        self.assertEqual(c.fiscal_bridge(capital,[])["unexplained_outstanding_change"],"50")
        ambiguous=c.fiscal_bridge(capital,[event,{**event,"action_type":"BONUS"}])
        self.assertEqual(ambiguous["status"],"CAPITAL_MOVEMENT_REVIEW_REQUIRED")
        self.assertIsNone(ambiguous["unexplained_outstanding_change"])

    def test_invalid_explicit_action_ratio_is_not_silently_discarded(self):
        bad={"date":"2026-08-01","action_type":"BONUS","multiplier_exact":"1/2"}
        events=c.merge_events([bad],[],date(2026,11,27))
        self.assertTrue(events[0]["multiplier_conflict"])
        self.assertFalse(c.matches_ratio(events[0],Fraction(2)))
