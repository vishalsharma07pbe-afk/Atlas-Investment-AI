import unittest
from datetime import date,timedelta
from unittest.mock import patch
from app import automatic_strategy_validation as av
from app import publisher_integration as pub
from app import valuation_multiple_experiment as multiple
from app import qsa_financial_reconciliation as qsa
from app import quant_stock_review as q
from app.replay_evidence import DAILY_SPECIAL_MATCH

I="INE002A01018";TODAY=date(2026,12,10)

class ConsolidatedRecoveryTests(unittest.TestCase):
    def test_daily_history_requires_actual_full_audit_and_current_identity(self):
        from datetime import timedelta
        dates=[(TODAY-timedelta(days=i)).isoformat() for i in range(253,0,-1)]
        m={"version":"FULL-REPLAY-1","first_date":dates[0],"last_date":dates[-1],
           "digest":"a"*64,"observations":dict.fromkeys(dates,"b"*64)}
        audit={"history_fingerprint":m["digest"],"history_observations":253,"status":"OVERLAP_UNCHANGED",
            "corporate_action_status":"NO_RECORDED_CROSSING_ACTION","listing_evidence":{"status":"RECORDED_LISTING_DATES_CONSISTENT"},
            "calendar_continuity":{"status":DAILY_SPECIAL_MATCH,"missing_sessions":0,"unexpected_observations":0,"unknown_days":0,"special_days":0}}
        p={"isin":I,"as_of":dates[-1],"_history_manifest":m,"horizons":{"SWING":{"status":"REPLAY_OBSERVED","history_provenance":audit}}}
        r={"instrument_id":1,"status":"HISTORICAL_REPLAY_ONLY"};hints={1:(I,dates[-1])}
        self.assertEqual(av.daily_history_sample(p,r,TODAY,hints),"OFFICIAL_SPECIAL")
        self.assertIsNone(av.daily_history_sample(p,r,TODAY,{}))
        self.assertIsNone(av.daily_history_sample({**p,"calendar_basis":"FIXED_RECENT_316_DESCRIPTIVE"},r,TODAY,hints))
        audit["corporate_action_status"]="REPORTED_ACTION_RECONCILIATION_REQUIRED"
        self.assertIsNone(av.daily_history_sample(p,r,TODAY,hints))

    def test_authorized_alternate_aggregate_without_capital_and_conflict(self):
        v={"isin":I,"period":"2026-09-30","promoter_shares":100}
        for k,n in (("pledged",20),("non_disposal",10),("other_encumbrance",0),("total_encumbered",30)):
            v[k+"_shares"]=n;v[k+"_percent_of_promoter_shares"]=n
        r={"identity":I,"objective":"SHARE_CAPITAL","publisher":"BSE","url":"https://www.bseindia.com/a.html",
           "sha256":"a"*64,"retrieved_at":"2026-12-10T00:00:00+00:00","qualified":False,
           "status":"TYPED_OWNERSHIP_AGGREGATE_RESEARCH_ONLY","observation":v}
        out,conflict=pub.latest_pledge([r],I,TODAY)
        self.assertFalse(conflict);self.assertEqual(out["total_encumbered_shares"],30)
        self.assertNotIn("share_capital",out)
        bad={**v,"pledged_shares":None}
        self.assertEqual(pub.latest_pledge([{**r,"observation":bad}],I,TODAY),(None,False))
        v2={**v,"pledged_shares":21,"pledged_percent_of_promoter_shares":21,"total_encumbered_shares":31,"total_encumbered_percent_of_promoter_shares":31}
        self.assertEqual(pub.latest_pledge([r,{**r,"sha256":"b"*64,"observation":v2}],I,TODAY),(None,True))

    def test_separate_daily_multiple_does_not_change_monthly_model(self):
        rows=[]
        for i in range(36):
            y,m=2023+(i+11)//12,(i+11)%12+1
            stamp=date(y,m,1).isoformat()
            rows.append({"price_date":stamp,"earnings_published_on":(date.fromisoformat(stamp)-timedelta(days=1)).isoformat(),"raw_close":100,
                "diluted_ttm_eps":10,"price_source_sha256":"a"*64,"earnings_source_sha256":"b"*64})
        body={"schema":multiple.VERSION,"isin":I,"exchange":"NSE","reviewed_on":"2026-12-09","expires_on":"2026-12-31",
            "basis":"REVIEWED_POINT_IN_TIME_CONSOLIDATED_DILUTED_TTM_SAME_SHARE_BASIS","observations":rows}
        # 36 consecutive months Dec 2023 to Nov 2026; the daily anchor is
        # separate and not appended to the fitted observations.
        anchor={**rows[-1],"price_date":"2026-12-09","earnings_published_on":"2026-11-01","raw_close":120}
        body["current_observation"]=anchor
        with patch.object(multiple,"fit",return_value=None) as fit:
            result=multiple.assess(body,I,"NSE",TODAY)
            self.assertEqual(result["dated_comparison"]["as_of"],"2026-12-09")
            self.assertEqual(result["dated_comparison"]["current_multiple"],12)
            self.assertEqual(result["dated_comparison"]["historical_median_multiple"],10)
            fit.assert_called_once_with([10.0]*36)
            anchor["earnings_published_on"]=anchor["price_date"]
            self.assertNotIn("dated_comparison",multiple.assess(body,I,"NSE",TODAY))

    def test_factor_can_use_signed_daily_comparison_without_forecast_fit(self):
        domains=[q._domain(k,w,[q._test("OBSERVED",1,True,"TEST")]) for k,w in (("SOLVENCY",25),("VALUATION",20),("BUSINESS_QUALITY",20),("TECHNICAL",20),("OWNERSHIP",15))]
        base={"domains":domains,"venue_technical_criteria":[{"id":1,"exchange":"NSE","as_of":"2026-12-09","horizon":120,"criteria":[q._test("MOMENTUM",2,True,"TEST")]}]}
        rec={"status":"ISSUER_REPORTED_ONLY","issuer_source_sha256":"a"*64,"period":"2026-03-31","issuer_facts":{"TOTAL_EQUITY":100,"BORROWINGS_PLUS_LEASES":50,"OPERATING_CASH_FLOW":20}}
        sector={"sector":"NON_FINANCIAL","period":rec["period"],"annual_source_sha256":"a"*64}
        comparison={"status":"REVIEWED_DATED_MULTIPLE_COMPARISON","qualified":False,"as_of":"2026-12-09","current_multiple":15,"historical_median_multiple":20,"historical_observations":36,"evidence_sha256":"a"*64}
        args=(base,rec,{"isin":I},[],TODAY,sector)
        self.assertEqual(qsa.complete(*args,lambda *a:{"status":"WITHHELD","dated_comparison":comparison})[0]["total_score"],100)
        comparison["as_of"]="2026-12-08"
        self.assertIsNone(qsa.complete(*args,lambda *a:{"status":"WITHHELD","dated_comparison":comparison})[0]["total_score"])
