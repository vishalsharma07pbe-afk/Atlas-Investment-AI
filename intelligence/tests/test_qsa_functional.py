import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from app import qsa_functional as f, automatic_company_evidence as a

class FunctionalQsaTests(unittest.TestCase):
    def setUp(self):
        self.instant=datetime(2026,12,10,12,tzinfo=timezone.utc)
        self.isin="INE002A01018"
        def section(key,data):
            return {"status":"AVAILABLE","data":data,"source":{"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+self.isin+"/"+key,"retrieved_at":self.instant.isoformat()}}
        def history(a,b):
            return [{"period":"Mar 2025","value":a},{"period":"Mar 2026","value":b}]
        self.provider={"isin":self.isin,"retrieved_at":self.instant.isoformat(),"sections":{
            "profile":section("profile",{"sector":"Energy"}),
            "income_statement":section("income-statement",{"statement_type":"consolidated","time_period":"yearly","units":"crore","rows":[{"name":"revenue","history":history(100,120)},{"name":"net_profit","history":history(10,15)}],"detail_rows":[{"name":"profit before tax","history":history(12,18)}]}),
            "ratios":section("key-ratios",[{"name":"PE","company_value":12,"sector_value":20,"unit":"RATIO","sector_unit":"RATIO"}])}}
        self.company={"isin":self.isin,"qualified":False,"company_evidence":self.provider,"observations":[{"id":1,"symbol":"RELIANCE","exchange":"NSE","as_of":"2026-12-09","horizon":"SWING","adjustment_status":"RAW_UNADJUSTED","close":100}],"review_findings":[],"quantitative_factor_review":{}}
        self.snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{"discovery_coverage":{"calendar_checked_on":"2026-12-10","calendar_status":"PUBLISHED_SESSION","expected_session":"2026-12-09"}}}],"company_reports":{"items":{self.isin:self.company}}}

    def test_partial_points_no_rescaling_or_raw_adjustment_promotion(self):
        with patch.object(a,"permitted",return_value=True):
            item=f.summarize(self.snapshot,self.instant)["items"][0]
        self.assertEqual(item["price_basis"],"RAW_UNADJUSTED")
        self.assertAlmostEqual(item["earned_weight"],10+40/3,places=3)
        self.assertEqual(item["earned_weight"],item["observed_weight"])
        self.assertLess(item["observed_weight"],100)
        self.assertIsNone(item["comparison_rank"])
        self.assertFalse(item["qualified"])
        self.assertEqual(len(item["annual_metrics"]),2)
        self.assertEqual(item["detail_rows"][0]["metric"],"profit before tax")
        self.assertEqual(next(d for d in item["domains"] if d["domain"]=="TECHNICAL")["observed_weight"],0)

    def test_revocation_stale_or_conflict_withholds_financial_points(self):
        with patch.object(a,"permitted",return_value=False):
            self.assertEqual(f.summarize(self.snapshot,self.instant)["items"][0]["observed_weight"],0)
        with patch.object(a,"permitted",return_value=True):
            self.company["review_findings"]=["CONFLICTING_COMPANY_SOURCE_CAPTURE"]
            item=f.summarize(self.snapshot,self.instant)["items"][0]
            self.assertTrue(item["financial_conflict"])
            self.assertEqual(item["observed_weight"],0)
            self.company["review_findings"]=[]
            self.provider["sections"]["ratios"]["source"]["retrieved_at"]="2026-12-08T12:00:00+00:00"
            self.assertAlmostEqual(f.summarize(self.snapshot,self.instant)["items"][0]["observed_weight"],40/3,places=3)
            self.snapshot["sections"][0]["status"]="STALE"
            self.assertEqual(f.summarize(self.snapshot,self.instant)["items"],[])

    def test_cash_sensitivity_needs_actual_annual_and_no_price(self):
        from app import integrated_valuation as iv,nse_financial_filings as filings
        annual={"isin":self.isin,"period":"2026-03-31","retrieved_at":self.instant.isoformat(),"source_sha256":"a"*64}
        rec={"status":"ISSUER_REPORTED_ONLY","period":"2026-03-31","issuer_source_sha256":"a"*64}
        packet={"reported_annual_cash_inputs":{"capex_cr":10,"depreciation_cr":5},"reported_operating_candidates":{"operating_ebit_arithmetic_candidate_cr":100,"working_capital_increase_arithmetic_candidate_cr":5},"reported_annual_income":{"profit_before_tax":80,"total_tax":20}}
        with patch.object(f.recon,"valid_annual",return_value=True),patch.object(filings,"permitted",return_value=True),patch.object(iv,"source_bound_input_packet",return_value=packet) as build,patch.object(iv,"personal_cash_scenarios",return_value={"qualified":False}) as calc:
            self.assertEqual(f.cash_sensitivity([annual],rec,self.isin,self.instant),{"qualified":False})
            self.assertIsNone(build.call_args.args[2])
            self.assertEqual(calc.call_args.args[0]["annual_fcff_arithmetic_candidate"]["cash_flow_cr"],65)
            self.assertIsNone(f.cash_sensitivity([annual],{**rec,"status":"ISSUER_SOURCE_CONFLICT"},self.isin,self.instant))

    def test_actual_cash_sensitivity_without_price_or_share_review(self):
        from app import integrated_valuation as iv,nse_financial_filings as filings
        from test_integrated_valuation import inputs
        _,annual,_,_=inputs()
        annual.update(retrieved_at=self.instant.isoformat(),qualified=False)
        rec={"status":"ISSUER_REPORTED_ONLY","period":annual["period"],"issuer_source_sha256":annual["source_sha256"]}
        with patch.object(f.recon,"valid_annual",return_value=True),patch.object(filings,"permitted",return_value=True),patch.object(filings,"annual_document_valid",return_value=True):
            result=f.cash_sensitivity([annual],rec,self.isin,self.instant)
            self.assertEqual(result["models"]["FCFE"]["cash_base_cr"],85)
            self.assertNotIn("conditional_value_per_share",result["models"]["FCFE"]["scenarios"][0])
            self.assertFalse(result["qualified"])

    def test_detailed_normalization_retains_documented_fields_without_imputation(self):
        raw={"isin":self.isin,"sections":{"cash_flow":{"status":"AVAILABLE","source":{"endpoint":"/v2/fundamentals/"+self.isin+"/cash-flow"},"data":{"type":"consolidated","time_period":"yearly","units_in":"crore","cash_flow":[{"category":"operating","history":[{"period":"Mar 2026","value":100}]}],"full_statement":[{"particular":"Change in WC","history":[{"period":"Mar 2026","value":-5}]},{"particular":"Unknown arbitrary field","history":[{"period":"Mar 2026","value":1}]}]}}}}
        result=a.normalize(raw,self.isin,self.instant)
        fields=result["sections"]["cash_flow"]["data"]["detail_rows"]
        self.assertEqual([r["name"] for r in fields],["Change in WC"])
        self.assertEqual(fields[0]["history"][0]["value"],-5)

    def test_daily_metrics_preserve_calendar_basis_and_reject_mismatched_dates(self):
        from datetime import date,timedelta
        day=date(2026,12,9)
        dates=[(day-timedelta(days=315-i)).isoformat() for i in range(316)]
        payload={"isin":self.isin,"as_of":dates[-1],"_history_manifest":{"observations":{d:"a"*64 for d in dates},"digest":"b"*64},"_portfolio_channel_history":[[d,100+i,102+i,98+i,101+i,100] for i,d in enumerate(dates)]}
        row={"instrument_id":1,"exchange":"NSE","symbol":"RELIANCE"}
        result=f.daily_metrics(payload,row,self.instant.date(),"OFFICIAL_SPECIAL")
        self.assertEqual(result["observations"],253)
        self.assertEqual(result["calendar_basis"],"OFFICIAL_SPECIAL")
        self.assertGreater(result["return_252_percent"],0)
        self.assertFalse(result["qualified"])
        payload["_history_manifest"]["observations"].pop(dates[0])
        self.assertIsNone(f.daily_metrics(payload,row,self.instant.date(),"OFFICIAL_SPECIAL"))
