import json,sqlite3,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from app import fund_holdings_binding as b,fund_disclosures as d,fund_portfolios as p
from test_fund_growth_drivers import report,A,NOW

CODE="123456";ISIN="INF179K01BB2"
def fixture():
    item={"scheme_code":CODE,"isin":ISIN,"fund_id":"fund:123","source":d.SOURCE,"plan":"DIRECT","category":"large cap fund"}
    equity={"isin":A,"name":"Synthetic","weight_percent":80}
    portfolio={"source":"TIGZIG_AMC_DERIVED","fund_id":"fund:123","portfolio_date":"2026-10-31",
        "reported_weight_total_percent":100,"asset_allocation_percent":{"Equity":80,"Cash":20},
        "exact_equity_count":1,"exact_listed_equity_weight_percent":80,"top_10_exact_equity_weight_percent":80,
        "equities":[equity]}
    company=report(A)
    company["sections"]["quarterly_income"]["source"]["retrieved_at"]=NOW.isoformat()
    return item,portfolio,company
class BindingTests(unittest.TestCase):
    def test_exact_binding_local_read_and_same_date_correction(self):
        item,portfolio,company=fixture()
        saved=b.pin(item,portfolio,portfolio["equities"],{A:company},NOW,"LARGE_CAP")
        self.assertTrue(b.valid_pin(saved))
        with tempfile.TemporaryDirectory() as tmp:
            dbpath=Path(tmp)/"nav.db";research=Path(tmp)/"research.db"
            def connect():
                db=sqlite3.connect(dbpath);db.row_factory=sqlite3.Row;return db
            with connect() as db:
                db.execute("CREATE TABLE fund_disclosure_snapshot(scheme_code TEXT,payload TEXT,collected_at TEXT)")
                db.execute("CREATE TABLE fund_portfolio_snapshot(fund_id TEXT,payload TEXT,collected_at TEXT)")
                db.execute("INSERT INTO fund_disclosure_snapshot VALUES(?,?,?)",(CODE,json.dumps(item),NOW.isoformat()))
                db.execute("INSERT INTO fund_portfolio_snapshot VALUES(?,?,?)",(item["fund_id"],json.dumps(portfolio),NOW.isoformat()))
            with sqlite3.connect(research) as db:
                db.execute("CREATE TABLE automatic_company_evidence(isin TEXT,payload TEXT,status TEXT,attempted_at TEXT)")
                db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,'AVAILABLE',?)",(A,json.dumps(company),NOW.isoformat()))
            from app import automatic_company_evidence as c
            with patch.object(p,"permitted",return_value=True),patch.object(c,"permitted",return_value=True),patch.object(b.nav_catalog,"_connect",side_effect=connect),patch.dict("os.environ",{"ATLAS_RESEARCH_SNAPSHOT_DB":str(research)}):
                def current(at=NOW):return b.CurrentHoldings(at).current("LARGE_CAP",CODE,ISIN)
                self.assertEqual(current(),saved)
                self.assertIsNone(b.CurrentHoldings(NOW).current("MID_CAP",CODE,ISIN))
                self.assertIsNone(b.CurrentHoldings(NOW).current("LARGE_CAP",CODE,"INF179K01BB3"))
                company["sections"]["quarterly_income"]["data"]["series"]["net_profit"][-1]["value"]=1
                with sqlite3.connect(research) as db:
                    db.execute("UPDATE automatic_company_evidence SET payload=?",(json.dumps(company),))
                self.assertNotEqual(current()["quarterly_sha256"],saved["quarterly_sha256"])
                self.assertIsNone(current(NOW+timedelta(hours=25)))
                portfolio["equities"][0]["weight_percent"]=79
                portfolio["exact_listed_equity_weight_percent"]=79;portfolio["top_10_exact_equity_weight_percent"]=79
                with connect() as db:
                    db.execute("UPDATE fund_portfolio_snapshot SET payload=?",(json.dumps(portfolio),))
                self.assertNotEqual(current()["composition_sha256"],saved["composition_sha256"])

    def test_withdrawn_driver_preserves_nav_only_research(self):
        item,portfolio,company=fixture()
        saved=b.pin(item,portfolio,portfolio["equities"],{A:company},NOW,"LARGE_CAP")
        row={"identifier":CODE,"portfolio_date":portfolio["portfolio_date"],"nav_date":"2026-11-26","holdings_binding":saved}
        result={"historical_research_shortlist":{"items":[{"identifier":CODE,"isin_growth":ISIN,"nav_date":row["nav_date"]}]},
            "growth_driver_review":{"items":[row],"status":"MATCHED_HISTORICAL_DRIVERS"}}
        sources=b.CurrentHoldings(NOW)
        with patch.object(sources,"current",return_value=saved):
            b.revalidate("LARGE_CAP",result,sources)
            self.assertEqual(result["growth_driver_review"]["items"],[row])
        with patch.object(sources,"current",return_value=None):
            b.revalidate("LARGE_CAP",result,sources)
            self.assertFalse(result["growth_driver_review"]["items"])
            self.assertEqual(result["holdings_source_revalidation"]["identifiers"],[CODE])
            self.assertEqual(len(result["historical_research_shortlist"]["items"]),1)

    def test_incremental_report_cannot_redate_quarter(self):
        item,portfolio,company=fixture()
        company["sections"]["quarterly_income"]["source"]["retrieved_at"]=(NOW-timedelta(days=2)).isoformat()
        self.assertIsNone(b.pin(item,portfolio,portfolio["equities"],{A:company},NOW,"LARGE_CAP"))
