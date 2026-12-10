import unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import investment_analyst as a

TODAY=date(2026,11,28)
def snapshot():
    r={"id":1,"isin":"INE002A01018","symbol":"RELIANCE","exchange":"NSE","as_of":"2026-11-27",
       "close":100,"atr_percent":2,"adjustment_status":"ADJUSTED","reasons":["Positive momentum"]}
    return {"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":TODAY.isoformat(),"sections":[
        {"section":"NSE","status":"READY","result":{"discovery_coverage":{"calendar_checked_on":TODAY.isoformat(),
        "calendar_status":"PUBLISHED_SESSION","expected_session":"2026-11-27"},"horizons":{"SWING":{"status":"TECHNICAL_WATCH_ONLY","candidates":[r]}}}}]}
def fund():
    return {"section":"LARGE_CAP","status":"READY","result":{"category":"LARGE_CAP",
      "historical_research_shortlist":{"methodology":"MF-MATCHED-PEER-1","status":"HISTORICAL_SHORTLIST_AVAILABLE","category":"LARGE_CAP",
        "last_date":"2026-11-27","items":[{"identifier":"123456","name":"Fund A","nav_date":"2026-11-27","qualified":False,"status":"HISTORICAL_RESEARCH_ONLY","score":85,"weekly_cagr_percent":12}]},
      "growth_driver_review":{"methodology":"MF-QUARTERLY-DRIVERS-1","items":[{"identifier":"123456","qualified":False,"nav_date":"2026-11-27",
      "portfolio_date":"2026-10-31","quarter":"2026-09-30","joint_coverage_weight_percent":80,"joint_growth_weight_percent":65,"review_weight_percent":5,"state":"POSITIVE_HISTORICAL_DRIVERS_ONLY"}]}}}
class AnalystTest(unittest.TestCase):
    def test_current_technical_fallback_and_risk_scenario(self):
        s=snapshot()
        r=a.analyze(s,TODAY)
        pick=r["stocks"][0]
        self.assertEqual(pick["tier"],"TECHNICAL_LEAD")
        self.assertFalse(pick["qualified"])
        self.assertEqual(pick["price_plan"]["stop_scenario"],96)
        self.assertEqual(pick["price_plan"]["target_scenario"],108)
        row=s["sections"][0]["result"]["horizons"]["SWING"]["candidates"][0]
        row["adjustment_status"]="RAW_UNADJUSTED"
        self.assertIsNone(a.analyze(s,TODAY)["stocks"][0]["price_plan"])
        row["governance_review"]={"findings":["REVIEW"]}
        self.assertEqual(a.analyze(s,TODAY)["stocks"],[])
    def test_exact_raw_valuation_reference_never_uses_adjusted_close(self):
        from datetime import datetime,timezone
        from app import company_venues as cv
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        s=snapshot();result=s["sections"][0]["result"]
        row=result["horizons"]["SWING"]["candidates"][0]
        bar={"instrument_id":1,"trade_date":row["as_of"],"source_code":"UPSTOX","quality_status":"PROVIDER_VALIDATED","adjustment_status":"RAW_UNADJUSTED","revision":1,"close":120}
        raw=cv.raw_price_observation(row,[bar],date(2026,11,27))
        self.assertIsNotNone(raw)
        for change in ({"adjustment_status":"ADJUSTED"},{"instrument_id":2},{"quality_status":"VALIDATED_MANUAL"},{"trade_date":"2026-11-26"}):
            self.assertIsNone(cv.raw_price_observation(row,[{**bar,**change}],date(2026,11,27)))
        result["venue_observations"]=[{**row,"valuation_reference_price":raw}]
        pick=a.analyze(s,TODAY,now)["stocks"][0]
        self.assertEqual(pick["close"],100)
        self.assertEqual(pick["valuation_reference_price"]["price_inr"],120)
        self.assertFalse(pick["valuation_reference_price"]["qualified"])
        result["venue_observations"][0]["valuation_reference_price"]={**raw,"id":2}
        self.assertNotIn("valuation_reference_price",a.analyze(s,TODAY,now)["stocks"][0])

    def test_reviewed_qsa_conflict_withholds_financial_outputs_even_after_publisher_projection(self):
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        s=snapshot();i="INE002A01018"
        s["company_reports"]={"items":{i:{"isin":i,"qualified":False,
            "observations":[{"as_of":"2026-11-27"}],
            "quantitative_factor_review":{"methodology":"ATLAS-QSA-FACTOR-REVIEW-1","qualified":False,
                "financial_reconciliation":{"qualified":False,"status":"ISSUER_REPORTED_ONLY"},
                "quarterly_reconciliation":[{"qualified":False,"status":"CONFLICT_REVIEW"}]}}}}
        s["_trusted_publisher_evidence"]={"receipts":[{}]}
        def enrich(report,*_):
            row=report["stocks"][0]
            row["growth_outlook"]={"status":"UNCALIBRATED_EARNINGS_SCENARIO"}
            row["valuation_scenario"]={"status":"OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO"}
            row["personal_cash_scenarios"]={"status":"HISTORICAL_CASH_INPUT_SENSITIVITY"}
        with patch("app.publisher_integration.apply",side_effect=enrich):
            row=a.analyze(s,TODAY,now)["stocks"][0]
            self.assertEqual(row["qsa_financial_review"]["codes"],["QSA_QUARTERLY_RECONCILIATION_CONFLICT"])
            self.assertIsNone(row["growth_outlook"])
            self.assertNotIn("valuation_scenario",row);self.assertNotIn("personal_cash_scenarios",row)
            self.assertEqual(row["action"],"WATCH_FOR_CONFIRMATION")
            s["company_reports"]["items"][i]["observations"]=[{"as_of":"2026-11-20"}]
            row=a.analyze(s,TODAY,now)["stocks"][0]
            self.assertNotIn("qsa_financial_review",row)

    def test_missing_row_growth_uses_current_exact_issuer_cache(self):
        from app import forward_earnings as f
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        s=snapshot()
        points={date(2025,9,30):100,date(2025,12,31):120,date(2026,9,30):110}
        b=f.baseline_from_series("INE002A01018",now,date(2026,9,30),
            {k:dict(points) for k in f.METRICS},now)
        s["_provider_earnings_baselines"]={b["isin"]:b}
        row=a.analyze(s,TODAY,now)["stocks"][0]
        self.assertEqual(row["growth_outlook"]["source_basis"],"UPSTOX_REPORTED_QUARTERS")
        self.assertEqual(row["growth_outlook"]["amount_scenarios"][1]["revenue_amount_cr"],132)
        self.assertFalse(row["growth_outlook"]["qualified"])
        s["_provider_earnings_baselines"]={}
        from app import official_earnings_validation as official
        native={**b,"official_basis":official.VERSION,"anchor_hashes":{d.isoformat():"a"*64 for d in points}}
        s["_official_earnings_baselines"]={b["isin"]:native}
        with patch.object(official,"permitted",return_value=True):
            row=a.analyze(s,TODAY,now)["stocks"][0]
            self.assertEqual(row["growth_outlook"]["source_basis"],official.VERSION)
            self.assertFalse(row["growth_outlook"]["qualified"])
            native["anchor_hashes"]={}
            self.assertIsNone(a.analyze(s,TODAY,now)["stocks"][0]["growth_outlook"])

    def test_native_quarter_freshness_matches_filing_cache_not_provider_window(self):
        from datetime import timedelta
        from app import forward_earnings as f,official_earnings_validation as official
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        s=snapshot()
        points={date(2025,9,30):100,date(2025,12,31):120,date(2026,9,30):110}
        b=f.baseline_from_series("INE002A01018",now-timedelta(days=3),date(2026,9,30),
            {k:dict(points) for k in f.METRICS},now)
        s["_provider_earnings_baselines"]={b["isin"]:b}
        self.assertIsNone(a.analyze(s,TODAY,now)["stocks"][0]["growth_outlook"])
        native={**b,"official_basis":official.VERSION,"anchor_hashes":{d.isoformat():"a"*64 for d in points}}
        s["_official_earnings_baselines"]={b["isin"]:native}
        with patch.object(official,"permitted",return_value=True):
            self.assertEqual(a.analyze(s,TODAY,now)["stocks"][0]["growth_outlook"]["source_basis"],official.VERSION)
            native["capture_at"]=(now-timedelta(days=8)).isoformat()
            self.assertIsNone(a.analyze(s,TODAY,now)["stocks"][0]["growth_outlook"])
        with patch.object(official,"permitted",return_value=False):
            native["capture_at"]=(now-timedelta(days=3)).isoformat()
            self.assertIsNone(a.analyze(s,TODAY,now)["stocks"][0]["growth_outlook"])

    def test_financial_only_watch_can_show_separate_adjusted_risk_sensitivity(self):
        s=snapshot()
        risk={"method":"ADJUSTED_ATR_RESEARCH_SENSITIVITY_V1","reference":100,
              "stop_scenario":96,"target_scenario":108,"reward_risk":2,"n_or_atr":2,
              "risk_per_share":4,"qualified":False,"notice":"Research sensitivity only"}
        row={"id":1,"isin":"INE002A01018","symbol":"RELIANCE","exchange":"NSE","as_of":"2026-11-27",
             "close":100,"qualified":False,"adjustment_verified_for_screen":True,"strategies":["QUALITY_PROXY"],
             "families":["QUALITY"],"observed_facts":{},"price_plan":None,"risk_sensitivity":risk}
        s["multi_strategy"]={"methodology":"MULTI-STRATEGY-1","items":[row]}
        pick=a.analyze(s,TODAY)["stocks"][0]
        self.assertEqual(pick["price_plan"]["method"],risk["method"])
        self.assertEqual(pick["action"],"WATCH_FOR_CONFIRMATION")
        self.assertFalse(pick["qualified"])
        risk["target_scenario"]=120
        self.assertIsNone(a.analyze(s,TODAY)["stocks"][0]["price_plan"])
        risk["target_scenario"]=108;row["adjustment_verified_for_screen"]=False
        self.assertIsNone(a.analyze(s,TODAY)["stocks"][0]["price_plan"])

    def test_fund_driver_join_does_not_certify(self):
        s=snapshot();s["sections"].append(fund())
        p=a.analyze(s,TODAY)["funds"][0]["items"][0]
        self.assertEqual(p["tier"],"DRIVER_SUPPORTED")
        self.assertFalse(p["qualified"])
        d=s["sections"][1]["result"]["growth_driver_review"]["items"][0]
        d["review_weight_percent"]=25
        self.assertEqual(a.analyze(s,TODAY)["funds"][0]["items"][0]["tier"],"DRIVER_REVIEW")
        d["nav_date"]="2026-11-26"
        self.assertEqual(a.analyze(s,TODAY)["funds"][0]["items"][0]["tier"],"HISTORICAL_ONLY")
    def test_stale_and_disabled_not_reused(self):
        s=snapshot();s["sections"].append(fund());s["research_date"]="2026-11-27"
        self.assertEqual(a.analyze(s,TODAY)["stocks"],[])
        self.assertEqual(a.analyze(s,TODAY)["funds"],[])
        s["enabled"]=False
        self.assertEqual(a.analyze(s,TODAY)["status"],"DISABLED")

    def test_alternate_strategy_plan_requires_validated_geometry(self):
        s=snapshot()
        row={"id":1,"isin":"INE002A01018","symbol":"RELIANCE","exchange":"NSE","as_of":"2026-11-27",
             "close":100,"qualified":False,"adjustment_verified_for_screen":True,
             "strategies":["TURTLE_LONG_BREAKOUT"],"families":["MOMENTUM"],"observed_facts":{},
             "price_plan":{"reference":100,"stop_scenario":96,"target_scenario":108,"reward_risk":2,
                           "method":"STRATEGY_RISK_GEOMETRY_V1","strategy":"TURTLE_LONG_BREAKOUT",
                           "qualified":False,"notice":"Illustrative scenario"}}
        s["multi_strategy"]={"methodology":"MULTI-STRATEGY-1","items":[row]}
        pick=a.analyze(s,TODAY)["stocks"][0]
        self.assertEqual(pick["tier"],"MULTI_STRATEGY_RESEARCH")
        self.assertEqual(pick["price_plan"]["stop_scenario"],96)
        self.assertFalse(pick["qualified"])
        row["adjustment_verified_for_screen"]=False
        self.assertIsNone(a.analyze(s,TODAY)["stocks"][0]["price_plan"])
        row["as_of"]="2026-11-26"
        self.assertEqual(a.analyze(s,TODAY)["stocks"][0]["tier"],"TECHNICAL_LEAD")
        row["as_of"]="2026-11-27"
        row["adjustment_verified_for_screen"]=True
        row["price_plan"]["reward_risk"]=None
        self.assertIsNone(a.analyze(s,TODAY)["stocks"][0]["price_plan"])

    def test_exact_strategy_filing_evidence_reaches_valuation_reconciliation(self):
        s=snapshot();section=s["sections"][0]["result"]
        section["company_research_universe"]=[{"id":2,"isin":"INE002A01018","exchange":"NSE","as_of":"2026-11-27"}]
        watch={"id":2,"isin":"INE002A01018","symbol":"RELIANCE","exchange":"NSE","as_of":"2026-11-27",
               "close":100,"qualified":False,"adjustment_verified_for_screen":True,"strategies":["QUALITY_PROXY"],
               "families":["QUALITY"],"observed_facts":{},"independent_annual_financial_evidence":{"source_sha256":"official-annual"}}
        s["multi_strategy"]={"methodology":"MULTI-STRATEGY-1","status":"RESEARCH_AVAILABLE","qualified":False,"items":[watch]}
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        seen=[]
        with patch("app.integrated_valuation.attach",side_effect=lambda stocks,evidence,snapshot,at:seen.extend(evidence)):
            a.analyze(s,TODAY,instant)
        self.assertIn(("STRATEGY",watch),seen)
        watch["id"]=3
        seen.clear()
        with patch("app.integrated_valuation.attach",side_effect=lambda stocks,evidence,snapshot,at:seen.extend(evidence)):
            a.analyze(s,TODAY,instant)
        self.assertNotIn(("STRATEGY",watch),seen)
