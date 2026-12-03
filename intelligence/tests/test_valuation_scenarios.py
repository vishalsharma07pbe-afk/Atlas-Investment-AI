import unittest
from datetime import datetime,timezone,timedelta
from app import valuation_scenarios as v
from tests.test_integrated_valuation import inputs as valuation_inputs
NOW=datetime(2026,11,27,5,tzinfo=timezone.utc)
ISIN="INE002A01018"
def fixture():
    def block(key,metric,values):
        return {"status":"AVAILABLE","source":{"provider":"UPSTOX","endpoint":f"/v2/fundamentals/{ISIN}/"+key.replace("_","-"),"retrieved_at":NOW.isoformat()},
            "data":{"statement_type":"consolidated","time_period":"yearly","units":"crore","rows":[{"name":metric,
            "history":[{"period":f"Mar {year}","value":value} for year,value in zip(range(2023,2027),values)]}]}}
    return {"isin":ISIN,"retrieved_at":NOW.isoformat(),"sections":{"income_statement":block("income_statement","net_profit",[80,90,100,110]),
            "cash_flow":block("cash_flow","operating",[90,100,110,120])}}
class ValuationScenariosTest(unittest.TestCase):
    def annual(self):
        _,annual,_,_=valuation_inputs()
        return {**annual,"board_approval_date":"2026-05-15","retrieved_at":NOW.isoformat(),
                "status":"REPORTED_ANNUAL_FILING","qualified":False,
                "audit_opinion":"ISSUER_DECLARED_UNMODIFIED_NOT_SIGNED_REPORT_VERIFIED"}

    def test_official_annual_cash_stream_reconciles_reported_totals_and_capex(self):
        annual=self.annual()
        report=v.reported_annual(annual,NOW)
        self.assertEqual(report["status"],"ILLUSTRATIVE_POST_CAPEX_CASH_STREAM")
        self.assertEqual(report["reported_post_capex_cash_cr"],80)
        self.assertEqual(report["reported_cash_movement_cr"],85)
        self.assertEqual(report["source_sha256"],annual["source_sha256"])
        self.assertFalse(report["qualified"])
        self.assertNotIn("conditional_value_per_share",report)
        self.assertEqual([case["case"] for case in report["scenarios"]],["BEAR","BASE","BULL"])
        self.assertEqual(report["scenarios"][1]["hypothetical_cash_stream_pv_cr"],v.pv(80,.05,.12,.03)["hypothetical_cash_stream_pv_cr"])

    def test_official_annual_withholds_incomplete_and_wrong_basis(self):
        annual=self.annual()
        receipt=annual["cash_flow_ytd"]["reported_components_cr"]
        receipt["ppe_purchases_cr"]=200
        nonpositive=v.reported_annual(annual,NOW)
        self.assertEqual(nonpositive["status"],"NONPOSITIVE_REPORTED_POST_CAPEX_CASH")
        self.assertEqual(nonpositive["reported_post_capex_cash_cr"],-100)
        self.assertFalse(nonpositive["scenarios"])
        annual["annual_balance_sheet"]={"cash_equivalents_cr":116}
        self.assertEqual(v.reported_annual(annual,NOW)["status"],"REPORTED_CASH_BASIS_CONFLICT")
        annual.pop("annual_balance_sheet")
        receipt["fx_cash_effect_cr"]=10
        self.assertEqual(v.reported_annual(annual,NOW)["status"],"REPORTED_CASH_RECONCILIATION_REQUIRED")
        del receipt["fx_cash_effect_cr"]
        self.assertEqual(v.reported_annual(annual,NOW)["status"],"REPORTED_CASH_RECONCILIATION_REQUIRED")
        self.assertIsNone(v.reported_annual({**annual,"scope":"Standalone"},NOW))
        self.assertIsNone(v.reported_annual(annual,NOW+timedelta(days=31)))
        self.assertEqual(v.reported_annual({**annual,"audit_opinion":"QUALIFIED_OPINION"},NOW)["status"],"ANNUAL_AUDIT_EVIDENCE_REVIEW")

    def test_official_annual_reaches_analyst_without_a_stock_watch(self):
        import json,sqlite3,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from app import independent_valuation,investment_analyst,nse_financial_filings as filings
        annual={**self.annual(),"acquisition_method":filings.ANNUAL_ARCHIVE_METHOD}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":NOW.date().isoformat(),"sections":[]}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"financial-links.json"
            path.with_name("annual-financial-links.json").write_text(json.dumps([
                {"isin":annual["isin"],"period":annual["period"],"url":annual["source_url"]}]))
            def connect():
                db=sqlite3.connect(Path(folder)/"state.db")
                db.row_factory=sqlite3.Row
                return db
            with connect() as db:
                filings._table(db)
                db.execute("INSERT INTO nse_annual_financial_filings VALUES (?,?,?,?,?,'AVAILABLE',?)",
                           (annual["isin"],annual["period"],annual["source_url"],NOW.isoformat(),
                            (NOW+timedelta(days=7)).isoformat(),json.dumps(annual)))
            with (patch.object(filings,"permitted",return_value=True),patch.object(filings,"index_permitted",return_value=False),
                  patch.object(independent_valuation,"permitted",return_value=True)):
                filings.attach(snapshot,connect,NOW,path=path)
                report=investment_analyst.analyze(snapshot,NOW.date(),NOW)
                observed=report["reported_cash_flow_research"]
                self.assertEqual(observed["authorized_annual_filings"],1)
                self.assertEqual(len(observed["items"]),1)
                self.assertEqual(report["stocks"],[])
                self.assertEqual(report["status"],"NO_SUPPORTED_CANDIDATES")
                path.with_name("annual-financial-links.json").unlink()
                filings.attach(snapshot,connect,NOW,path=path)
                revoked=investment_analyst.analyze(snapshot,NOW.date(),NOW)["reported_cash_flow_research"]
                self.assertEqual(revoked["items"],[])

    def test_constant_perpetuity_and_bad_rates(self):
        self.assertAlmostEqual(v.pv(10,0,.1,0)["hypothetical_cash_stream_pv_cr"],100,places=4)
        with self.assertRaises(ValueError):v.pv(10,.1,.1,.1)
        with self.assertRaises(ValueError):v.pv(float("nan"),0,.1,0)
    def test_history_and_assumptions_are_separate(self):
        result=v.summarize(fixture(),NOW)
        self.assertEqual(result["status"],"HYPOTHETICAL_CASH_STREAM_ONLY")
        self.assertEqual(result["operating_cash_anchor_cr"],105)
        self.assertEqual(len(result["scenarios"]),3)
        self.assertEqual(len(result["discount_sensitivity"]),4)
        self.assertGreater(result["discount_sensitivity"][0]["values"][2]["hypothetical_cash_stream_pv_cr"],result["discount_sensitivity"][-1]["values"][2]["hypothetical_cash_stream_pv_cr"])
        self.assertIsNone(result["intrinsic_value"]);self.assertIsNone(result["margin_of_safety_percent"]);self.assertFalse(result["qualified"])
        self.assertLess(result["scenarios"][0]["hypothetical_cash_stream_pv_cr"],result["scenarios"][2]["hypothetical_cash_stream_pv_cr"])
    def test_negative_stale_mismatched_scope_and_source(self):
        report=fixture();report["sections"]["cash_flow"]["data"]["rows"][0]["history"][0]["value"]=-1
        result=v.summarize(report,NOW)
        self.assertEqual(result["status"],"HISTORICAL_DETERIORATION_REVIEW");self.assertFalse(result["scenarios"])
        report=fixture();report["sections"]["cash_flow"]["source"]["retrieved_at"]=(NOW-timedelta(hours=2)).isoformat()
        self.assertFalse(v.summarize(report,NOW)["scenarios"])
        self.assertFalse(v.summarize(fixture(),NOW+timedelta(hours=25))["scenarios"])
        report=fixture();report["sections"]["cash_flow"]["data"]["statement_type"]="standalone"
        self.assertFalse(v.summarize(report,NOW)["scenarios"])

    def test_fund_coverage_keeps_unassessed_weights_and_never_aggregates_values(self):
        other="INE009A01021"
        rows=[{"isin":ISIN,"weight_percent":60},{"isin":other,"weight_percent":20}]
        result=v.fund_coverage(rows,{ISIN:fixture()},NOW)
        self.assertEqual(result["positive_history_weight_percent"],60)
        self.assertEqual(result["unassessed_fund_weight_percent"],40)
        self.assertIsNone(result["intrinsic_valuation_weight_percent"])
        self.assertEqual(v.fund_coverage([rows[0],rows[0]],{},NOW)["status"],"INVALID_HOLDING_IDENTITIES")

    def test_tiny_profit_outlier_does_not_publish_a_cash_scenario(self):
        report=fixture()
        for point in report["sections"]["income_statement"]["data"]["rows"][0]["history"]:
            point["value"]=1e-100
        result=v.summarize(report,NOW)
        self.assertEqual(result["status"],"CASH_CONVERSION_OUTLIER_REVIEW")
        self.assertFalse(result["scenarios"])
        self.assertIsNone(result["intrinsic_value"])
