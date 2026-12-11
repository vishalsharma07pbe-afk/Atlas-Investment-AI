import os
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import portfolio_thesis as thesis, automatic_company_evidence as company
from app.main import app

class PortfolioThesisTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,{"ATLAS_RESEARCH_SNAPSHOT_DB":tmp.name+"/research.sqlite",
            "ATLAS_AUTONOMOUS_RESEARCH_ENABLED":"true","ATLAS_PORTFOLIO_THESIS_ENABLED":"true",
            "INTERNAL_SERVICE_TOKEN":"test-service-token-"+"x"*32})
        env.start()
        self.addCleanup(env.stop)
        self.rows=[{"isin":"INE002A01018","exchange":"NSE","quantity":123,"owner":"private-owner"}]

    def test_selection_strips_private_fields_and_rejects_unmapped_identity(self):
        selection=thesis.selection(self.rows+[{"isin":"bad","exchange":"NSE"}])
        self.assertNotIn("private-owner",str(selection))
        self.assertNotIn("quantity",str(selection))
        self.assertEqual(len(thesis._items(selection)),1)

    def test_local_model_only_and_evidence_hash(self):
        item=thesis._items(thesis.selection(self.rows))[0]
        item["company_evidence"]={"isin":item["isin"],"sections":{"ratios":{"status":"AVAILABLE","data":[{"name":"P/E","company_value":20,"sector_value":15,"unit":"RATIO","sector_unit":"RATIO"},{"name":"Unknown ratio","company_value":999}]}}}
        def runner(prompt,ids,providers):
            self.assertEqual(providers,["OLLAMA"])
            self.assertNotIn("private-owner",prompt)
            self.assertNotIn("999",prompt)
            return {"status":"MODEL_GROUNDED","provider":"OLLAMA","response":{"findings":[{"statement":'{"path":"/RATIOS/PE/company","value":20}',"evidence_ids":["RATIOS"]}]}}
        with patch.object(thesis,"_local_enabled",return_value=True):
            thesis._review([item],thesis.connect,runner,datetime.now(timezone.utc))
            with thesis.connect() as db:
                self.assertEqual(db.execute("SELECT status FROM portfolio_local_ai").fetchone()[0],"AVAILABLE")

    def test_financial_period_gaps_are_grounded_and_owner_inputs_stay_local(self):
        instant=datetime(2026,12,11,10,tzinfo=timezone.utc)
        item={**self.rows[0],"available_cash":"portfolio-cash"}
        endpoint=f"/v2/fundamentals/{item['isin']}/income-statement"
        item["company_evidence"]={"isin":item["isin"],"retrieved_at":instant.isoformat(),"sections":{
            "quarterly_income":{"status":"AVAILABLE","source":{"provider":"UPSTOX","endpoint":endpoint,
                "retrieved_at":instant.isoformat()},"data":{"statement_type":"consolidated","time_period":"quarterly",
                "units":"crore","series":{"net_profit":[{"period":"2026-09-30","value":28}]}}}}}
        def runner(prompt,ids,providers):
            self.assertEqual(providers,["OLLAMA"])
            self.assertIn("FINANCIAL",ids)
            for private in (item["isin"],"private-owner","portfolio-cash","quantity"):
                self.assertNotIn(private,prompt)
            path="/FINANCIAL/QUARTER/NET_PROFIT/has_seasonal_comparison"
            return {"status":"MODEL_GROUNDED","provider":"OLLAMA","response":{"findings":[
                {"statement":f'{{"path":"{path}","value":false}}',"evidence_ids":["FINANCIAL"]},
                {"statement":'{"path":"/FINANCIAL/QUARTER/NET_PROFIT/reported_amount","value":999}',"evidence_ids":["FINANCIAL"]}]}}
        with patch.object(thesis,"_local_enabled",return_value=True),patch.object(company,"permitted",return_value=True):
            thesis._review([item],thesis.connect,runner,instant)
        with thesis.connect() as db:
            status,payload=db.execute("SELECT status,payload FROM portfolio_local_ai").fetchone()
        self.assertEqual(status,"AVAILABLE")
        self.assertIn("false",payload)
        self.assertNotIn("999",payload)

    def test_internal_read_requires_token_and_rejects_private_fields(self):
        client=TestClient(app)
        payload={"identities":[{"isin":"INE002A01018","exchange":"NSE"}]}
        self.assertEqual(client.post("/api/v1/internal/portfolio-thesis",json=payload).status_code,401)
        headers={"X-Atlas-Service-Token":os.environ["INTERNAL_SERVICE_TOKEN"]}
        self.assertEqual(client.post("/api/v1/internal/portfolio-thesis",json={"identities":self.rows},headers=headers).status_code,422)
        with patch.object(thesis,"read",return_value={"items":{}}) as read:
            self.assertEqual(client.post("/api/v1/internal/portfolio-thesis",json=payload,headers=headers).status_code,200)
            read.assert_called_once_with(payload["identities"])

    def test_cache_path_is_not_public_snapshot_db(self):
        from app import autonomous_research
        with thesis.connect() as private,autonomous_research._connect() as public:
            self.assertNotEqual(private.execute("PRAGMA database_list").fetchone()[2],public.execute("PRAGMA database_list").fetchone()[2])

    def test_fund_only_request_strict_schema_and_token(self):
        client=TestClient(app)
        headers={"X-Atlas-Service-Token":os.environ["INTERNAL_SERVICE_TOKEN"]}
        fund={"scheme_code":118955,"isin_growth":"INF179K01BB2","amfi_plan":"REGULAR",
              "amfi_option":"GROWTH","amfi_metadata_date":"2026-11-25","scheme_name":"Example",
              "category":"Open Ended Schemes(Equity Scheme - Large Cap Fund)"}
        payload={"identities":[],"funds":[fund]}
        self.assertEqual(client.post("/api/v1/internal/portfolio-thesis",json=payload).status_code,401)
        self.assertEqual(client.post("/api/v1/internal/portfolio-thesis",json={"identities":[],"funds":[{**fund,"quantity":100}]},headers=headers).status_code,422)
        with patch.object(thesis,"fund_evidence",return_value={"118955":{"status":"SECONDARY_REPORTED_EVIDENCE"}}) as read:
            response=client.post("/api/v1/internal/portfolio-thesis",json=payload,headers=headers)
            self.assertEqual(response.status_code,200)
            self.assertIn("118955",response.json()["fund_items"])
            read.assert_called_once_with([fund])

    def test_held_fund_reads_cache_without_category_sample(self):
        from app import fund_disclosures, fund_portfolios
        instant=datetime(2026,11,25,4,tzinfo=timezone.utc)
        row={"scheme_code":118955,"amfi_option":"GROWTH","amfi_metadata_date":"2026-11-25"}
        disclosure={"scheme_code":"118955","plan":"REGULAR"}
        with patch.object(fund_disclosures,"permitted",return_value=True), \
             patch.object(fund_disclosures,"matched",return_value=[disclosure]) as match, \
             patch.object(fund_portfolios,"matched",return_value=[{"status":"SECONDARY_COMPOSITION_ONLY"}]) as composition:
            result=thesis.fund_evidence([row,row],instant)
            self.assertEqual(result["118955"]["portfolio"]["status"],"SECONDARY_COMPOSITION_ONLY")
            match.assert_called_once()
            composition.assert_called_once_with([disclosure],instant,include_exact_weights=True)
            self.assertEqual(thesis.fund_evidence([{**row,"amfi_metadata_date":"2026-11-01"}],instant),{})
        with patch.object(fund_disclosures,"permitted",return_value=False):
            self.assertEqual(thesis.fund_evidence([row],instant),{})

    def test_local_claims_reject_wrong_value_prose_and_unsafe_units(self):
        item=thesis._items(thesis.selection(self.rows))[0]
        row={"name":"P/E","company_value":20,"sector_value":15,"unit":"RATIO","sector_unit":"RATIO"}
        item["company_evidence"]={"isin":item["isin"],"sections":{"ratios":{"status":"AVAILABLE","data":[row]}}}
        pack=thesis._pack(item)
        self.assertEqual(pack["RATIOS"]["PE"]["company"],20)
        def runner(prompt,ids,providers):
            self.assertEqual(providers,["OLLAMA"])
            self.assertNotIn(item["isin"],prompt)
            return {"status":"MODEL_GROUNDED","provider":"OLLAMA","response":{"findings":[
                {"statement":'{"path":"/RATIOS/PE/company","value":999}',"evidence_ids":["RATIOS"]},
                {"statement":"Unsupported prose","evidence_ids":["RATIOS"]}]}}
        with patch.object(thesis,"_local_enabled",return_value=True):
            thesis._review([item],thesis.connect,runner,datetime.now(timezone.utc))
        with thesis.connect() as db:
            self.assertEqual(tuple(db.execute("SELECT status,payload FROM portfolio_local_ai").fetchone()),("UNAVAILABLE",None))
        item["company_evidence"]["sections"]["ratios"]["data"]=[row,{**row,"name":"PE"}]
        self.assertIsNone(thesis._pack(item))
        item["company_evidence"]["sections"]["ratios"]["data"]=[{**row,"sector_unit":"PRIVATE_TEXT"}]
        self.assertIsNone(thesis._pack(item))

    def test_removed_identity_archive_and_expired_model_cache_are_pruned_only_locally(self):
        from app import autonomous_research as public
        now=datetime.now(timezone.utc)
        with thesis.connect() as db:
            company._table(db)
            thesis._table(db)
            db.execute("INSERT INTO automatic_company_annual_archive VALUES(?,?,?)",(self.rows[0]["isin"],now.isoformat(),"{}"))
            db.execute("INSERT INTO portfolio_local_ai VALUES(?,?,?,?)",("old",(now-timedelta(days=8)).isoformat(),"AVAILABLE","[]"))
        with public._connect() as db:
            company._table(db)
            db.execute("INSERT INTO automatic_company_annual_archive VALUES(?,?,?)",(self.rows[0]["isin"],now.isoformat(),"{}"))
        with patch.object(company,"refresh"),patch.object(thesis.news,"refresh"),patch.object(company,"attach"),patch.object(thesis.news,"attach"),patch.object(thesis,"_review"):
            thesis.refresh(loader=lambda _:[],instant=now)
        with thesis.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM automatic_company_annual_archive").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM portfolio_local_ai").fetchone()[0],0)
        with public._connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM automatic_company_annual_archive").fetchone()[0],1)

    def test_reuses_only_fresh_exact_public_reports_without_public_writes(self):
        from app import autonomous_research as public
        import json
        now=datetime.now(timezone.utc)
        identity=self.rows[0]["isin"]
        def payload(isin,stamp):
            return json.dumps({"isin":isin,"retrieved_at":stamp.isoformat(),"normalization_version":company.NORMALIZATION_VERSION,
                "sections":{"ratios":{"status":"AVAILABLE","data":[{"name":"P/E","company_value":20}]}}})
        with public._connect() as db:
            company._table(db)
            for isin,stamp in ((identity,now-timedelta(hours=1)),("INE009A01021",now-timedelta(days=2)),("INE000A01019",now)):
                db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,?,?)",(isin,stamp.isoformat(),(stamp+timedelta(hours=24)).isoformat(),"AVAILABLE",payload(isin,stamp)))
        with patch.object(company,"permitted",return_value=True):
            self.assertEqual(thesis._reuse_public_company_reports(thesis.connect,{identity,"INE009A01021"},now),1)
            self.assertEqual(thesis._reuse_public_company_reports(thesis.connect,{identity},now),0)
        with thesis.connect() as db:
            rows=db.execute("SELECT isin,status FROM automatic_company_evidence").fetchall()
            self.assertEqual([tuple(r) for r in rows],[(identity,"AVAILABLE")])
        with public._connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM automatic_company_evidence").fetchone()[0],3)

    def test_public_filings_reused_by_exact_isin_without_public_mutation(self):
        from app import autonomous_research as public, nse_pledge_filings as pledge, nse_financial_filings as financial
        import json
        from datetime import date
        now=datetime(2026,11,27,4,tzinfo=timezone.utc)
        isin=self.rows[0]["isin"]
        period="2026-09-30"
        purl="https://nsearchives.nseindia.com/corporate/ixbrl/SHP_SDD_123_17102026230154_iXBRL_WEB.html"
        furl="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_209923_04112026211009_iXBRL_WEB.html"
        with public._connect() as db:
            pledge._table(db);financial._table(db)
            for identity,stamp in ((isin,now),("INE009A01021",now-timedelta(days=8)),("INE000A01019",now)):
                evidence={"isin":identity,"period":period,"source_url":purl,"pledged_shares":20,"total_encumbered_shares":30}
                db.execute("INSERT INTO nse_pledge_filings VALUES(?,?,?,?,?)",(identity,stamp.isoformat(),stamp.isoformat(),"AVAILABLE",json.dumps(evidence)))
            evidence={"isin":isin,"period":period,"source_url":furl,"scope":"CONSOLIDATED","units":"INR_CRORE",
                      "source_sha256":"a"*64,"quarter":{"revenue":100},"audit_opinion":"QUALIFIED_OPINION",
                      "cash_flow_ytd":{"net_profit_cr":20,"operating_cash_flow_cr":-10}}
            db.execute("INSERT INTO nse_financial_filings VALUES(?,?,?,?,?,?,?)",(isin,period,furl,now.isoformat(),now.isoformat(),"AVAILABLE",json.dumps(evidence)))
            before=db.execute("SELECT * FROM nse_pledge_filings ORDER BY isin").fetchall()
        rows=[{"isin":isin,"exchange":"NSE"},{"isin":isin,"exchange":"BSE"},{"isin":"INE009A01021","exchange":"NSE"}]
        with patch.object(pledge,"permitted",return_value=True),patch.object(financial,"permitted",return_value=True), \
             patch.object(financial,"read_manifest",return_value={isin:(date.fromisoformat(period),furl)}), \
             patch.object(company,"attach"),patch.object(thesis.news,"attach"),patch.object(thesis,"_local_enabled",return_value=False):
            result=thesis.read(rows,instant=now)["items"]
            for venue in ("NSE","BSE"):
                g=result[venue+":"+isin]["governance_review"]
                self.assertIn("ISSUER_REPORTED_PROMOTER_PLEDGE_REVIEW",g["findings"])
                self.assertIn("ISSUER_REPORTED_AUDIT_QUALIFICATION_REVIEW",g["findings"])
                self.assertFalse(g["clearance_verified"])
            g=result["NSE:INE009A01021"]["governance_review"]
            self.assertFalse(g["findings"])
            self.assertFalse(g["clearance_verified"])
            self.assertNotIn("NSE:INE000A01019",result)
        with public._connect() as db:
            self.assertEqual([tuple(r) for r in db.execute("SELECT * FROM nse_pledge_filings ORDER BY isin")],[tuple(r) for r in before])
            self.assertEqual(db.execute("SELECT count(*) FROM nse_financial_filings").fetchone()[0],1)

    def test_public_filing_missing_tables_do_not_create_public_records(self):
        from app import autonomous_research as public, nse_pledge_filings as pledge, nse_financial_filings as financial
        with public._connect() as db:
            pass
        snapshot=thesis.selection(self.rows)
        with patch.object(pledge,"permitted",return_value=True),patch.object(financial,"permitted",return_value=True):
            thesis._attach_public_filings(snapshot,datetime.now(timezone.utc))
        with public._connect() as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('nse_pledge_filings','nse_financial_filings')").fetchone())
