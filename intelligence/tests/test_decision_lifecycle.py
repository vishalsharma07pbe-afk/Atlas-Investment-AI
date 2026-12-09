import unittest
from app import decision_lifecycle as l,decision_quality as q
class LifecycleTest(unittest.TestCase):
    def test_missing_is_not_adverse_and_routes_use_existing_jobs(self):
        isin="INE002A01018"
        previous={isin:{"state":"PRIORITY_RESEARCH","published_at":"2026-10-01T06:00:00+00:00","outcome_status":"PENDING"},
                  "INE467B01029":{"state":"PRIORITY_RESEARCH","published_at":"2026-10-01T06:00:00+00:00","outcome_status":"PENDING"}}
        row={"isin":isin,"exchange":"NSE","decision_quality":{"methodology":q.VERSION,"state":"EVIDENCE_INCOMPLETE",
             "missing_checks":["CURRENT_QUARTER_SCENARIO","REPORTED_EARNINGS_AND_EPS_GROWTH"],"adverse_findings":[]}}
        report={"status":"RESEARCH_AVAILABLE","stocks":[row],"funds":[]}
        result=l.attach(report,previous,{"jobs":[{"job":"COMPANY_EVIDENCE","status":"WAITING_EVIDENCE","next_due_at":"2026-11-28T14:00:00Z"}]})
        self.assertEqual(row["lifecycle"]["status"],"EVIDENCE_LOST_REVIEW")
        self.assertEqual(result["changes"],{"EVIDENCE_LOST_REVIEW":1})
        self.assertEqual(result["recovery"][0]["affected_candidates"],1)
        self.assertEqual(result["recovery"][0]["status"],"WAITING_EVIDENCE")
        self.assertNotIn("INE467B01029",str(result))

    def test_missing_valuation_inputs_route_to_workers_and_manual_review(self):
        row={"isin":"INE002A01018","exchange":"NSE","automated_valuation":{
            "status":"AWAITING_EVIDENCE","reason":"ANNUAL_FILING_REQUIRED",
            "missing_dependencies":["ANNUAL_FILING_REQUIRED","EXACT_SHARE_FILING_REQUIRED",
                "CURRENT_RAW_PRICE_REQUIRED","REVIEWED_SOURCE_BASIS_REQUIRED"]},
            "decision_quality":{"methodology":q.VERSION,"state":"EVIDENCE_INCOMPLETE",
                "missing_checks":["SOURCE_BOUND_VALUE_SCENARIO"],"adverse_findings":[]}}
        result=l.attach({"status":"RESEARCH_AVAILABLE","stocks":[row],"funds":[]},{},{"jobs":[]})
        routes={r["job"]:r for r in result["recovery"]}
        self.assertEqual(set(routes),{"NSE_FINANCIAL_FILINGS","NSE_PLEDGE_FILINGS",
            "NSE_FINAL_CLOSE","SECTION:NSE","TRUSTED_PUBLISHER_RECOVERY","OPERATOR_REVIEW_REQUIRED"})
        self.assertEqual(routes["OPERATOR_REVIEW_REQUIRED"]["status"],"MANUAL_EVIDENCE_REQUIRED")
        self.assertEqual(routes["TRUSTED_PUBLISHER_RECOVERY"]["affected_candidates"],1)
        self.assertNotIn(row["isin"],str(result))

    def test_fund_lifecycle_uses_exact_growth_identity_and_routes_recovery(self):
        fund={"identifier":"123456","isin_growth":"INF123A01012",
              "decision_quality":{"methodology":q.VERSION,"state":"REVIEW_REQUIRED",
                "missing_checks":["MATCHED_TRI_HISTORY"],"adverse_findings":["CONFLICTING_DATED_BENCHMARK_MANDATE"]}}
        previous={("LARGE_CAP","123456","INF123A01012"):{"state":"PRIORITY_RESEARCH",
                  "published_at":"2026-10-01T06:00:00+00:00","outcome_status":"PENDING"}}
        report={"status":"RESEARCH_AVAILABLE","stocks":[],"funds":[{"category":"LARGE_CAP","items":[fund]}]}
        result=l.attach(report,{},{"jobs":[]},previous_funds=previous)
        self.assertEqual(result["compared"],{"STOCK":0,"FUND":1})
        self.assertEqual(fund["lifecycle"]["status"],"ADVERSE_CHANGE_REVIEW")
        self.assertEqual({r["job"] for r in result["recovery"]},{"OFFICIAL_TRI_DOWNLOAD","OFFICIAL_AMC_FACTSHEETS"})
        fund.pop("lifecycle")
        fund["isin_growth"]="INF123A01013"
        self.assertEqual(l.attach(report,{},{"jobs":[]},previous_funds=previous)["compared"]["FUND"],0)
        self.assertNotIn("lifecycle",fund)

    def test_caution_and_forecast_anchor_do_not_disappear_from_recovery(self):
        report={"status":"RESEARCH_AVAILABLE","stocks":[{"isin":"INE002A01018","exchange":"NSE",
            "allocation_evidence_hold":"CURRENT_FORECAST_ANCHOR_FILING_REQUIRED",
            "decision_quality":{"methodology":q.VERSION,"state":"REVIEW_REQUIRED","missing_checks":[],
             "adverse_findings":["INDEPENDENT_REVIEW_CAUTION","CONFLICTING_REPORTED_CAPITAL"]}}],"funds":[]}
        result=l.attach(report,{},{"jobs":[]})
        routes={r["job"]:r for r in result["recovery"]}
        self.assertEqual(routes["THESIS_REVIEW_REQUIRED"]["status"],"HUMAN_THESIS_REVIEW_REQUIRED")
        self.assertIn("CURRENT_FORECAST_ANCHOR_FILING_REQUIRED",routes["NSE_FINANCIAL_FILINGS"]["missing_codes"])

    def test_original_fund_publication_is_read_without_mutation(self):
        import sqlite3,tempfile,json
        from pathlib import Path
        from datetime import datetime,timezone
        from app import fund_prospective
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"funds.sqlite")
            with connect() as db:
                fund_prospective._table(db)
                db.execute("""INSERT INTO mf_prospective_watch(isin,observed_date,category,scheme_code,published_date,published_at,maturity_date,evidence)
                  VALUES(?,?,?,?,?,?,?,?)""",("INF123A01012","2026-12-01","LARGE_CAP","123456","2026-12-02","2026-12-02T06:00:00+00:00","2027-03-02",
                  json.dumps({"methodology":fund_prospective.VERSION,"decision_policy":q.VERSION,"decision_state":"PRIORITY_RESEARCH"})))
            result=l.original_funds(connect,datetime(2026,12,9,6,tzinfo=timezone.utc))
            self.assertEqual(result[("LARGE_CAP","123456","INF123A01012")]["state"],"PRIORITY_RESEARCH")
