import unittest
import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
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

    def test_ranking_requires_identical_observed_criteria_and_venue(self):
        other_isin = "INE009A01021"
        other = deepcopy(self.company)
        other["isin"] = other_isin
        other["company_evidence"]["isin"] = other_isin
        other["observations"][0].update(id=2,symbol="OTHER")
        for block in other["company_evidence"]["sections"].values():
            block["source"]["endpoint"] = block["source"]["endpoint"].replace(self.isin,other_isin)
        self.snapshot["company_reports"]["items"][other_isin] = other
        for issuer in (self.company,other):
            observed = issuer["observations"][0]
            observed["adjustment_status"] = "ADJUSTED"
            issuer["quantitative_factor_review"]["venue_technical_criteria"] = [{**observed,"criteria":[
                {"criterion":"POSITIVE_HORIZON_MOMENTUM","observed":4 if issuer is self.company else -1,"basis":"DATED_ADJUSTED_TECHNICAL"},
                {"criterion":"ATR_AT_MOST_FIVE_PERCENT","observed":3,"basis":"DATED_ADJUSTED_TECHNICAL"}]}]
        with patch.object(a,"permitted",return_value=True):
            self.assertEqual([row["comparison_rank"] for row in f.summarize(self.snapshot,self.instant)["items"]],[1,2])
            other["quantitative_factor_review"]["venue_technical_criteria"][0]["criteria"].pop()
            self.assertTrue(all(row["comparison_rank"] is None for row in f.summarize(self.snapshot,self.instant)["items"]))

    def test_current_cached_peer_outside_watchlist_joins_read_only_comparison(self):
        other_isin = "INE009A01021"
        peer = deepcopy(self.provider)
        peer["isin"] = other_isin
        for section in peer["sections"].values():
            section["source"]["endpoint"] = section["source"]["endpoint"].replace(self.isin,other_isin)
        peer["sections"]["income_statement"]["data"]["rows"][1]["history"][1]["value"] = 9
        observed = self.company["observations"][0]
        observed["adjustment_status"] = "ADJUSTED"
        self.company["quantitative_factor_review"]["venue_technical_criteria"] = [{**observed,"criteria":[
            {"criterion":"POSITIVE_HORIZON_MOMENTUM","observed":4,"basis":"DATED_ADJUSTED_TECHNICAL"},
            {"criterion":"ATR_AT_MOST_FIVE_PERCENT","observed":3,"basis":"DATED_ADJUSTED_TECHNICAL"}]}]
        sample = {"id":2,"isin":other_isin,"exchange":"NSE","symbol":"OTHER","as_of":observed["as_of"],
                  "qsa_horizon_sample":{"price_basis":"ADJUSTED","close":101,"history_fingerprint":"b"*64,
                    "matches":{"SWING":{"momentum_percent":3,"atr_percent":3}}}}
        self.snapshot["sections"][0]["result"]["company_research_universe"] = [sample]
        with TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder)/"research.sqlite3")
                db.row_factory = sqlite3.Row
                return db
            with closing(connect()) as db, db:
                a._table(db)
                stamp = self.instant.isoformat()
                db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,'PARTIAL',?)",
                           (other_isin,stamp,stamp,json.dumps(peer)))
            with patch.object(a,"permitted",return_value=True):
                saved = deepcopy(self.snapshot)
                peers = f.comparable_reports(self.snapshot,connect,self.instant)
                ranked = f.summarize(self.snapshot,self.instant,supplemental=peers)["items"]
                self.assertEqual([(row["isin"],row["comparison_rank"]) for row in ranked],[(self.isin,1),(other_isin,2)])
                self.assertTrue(all(not row["qualified"] for row in ranked))
                self.assertEqual(self.snapshot,saved)
                self.company["observations"].append(deepcopy(observed))
                duplicate = f.summarize(self.snapshot,self.instant)["items"]
                self.assertTrue(all(row["comparison_rank"] is None for row in duplicate))
                sample["as_of"] = "2026-12-08"
                self.assertEqual(f.comparable_reports(self.snapshot,connect,self.instant),{})
            with patch.object(a,"permitted",return_value=False):
                self.assertEqual(f.comparable_reports(self.snapshot,connect,self.instant),{})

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

    def test_statement_research_survives_rollover_revalidates_sources_and_withdraws_expired_quarter(self):
        from app import nse_financial_filings as filings
        from test_integrated_valuation import inputs
        _, annual, _, _ = inputs()
        annual.update(acquisition_method=filings.ANNUAL_ARCHIVE_METHOD, year_to_date={"revenue":120})
        quarter_url = annual["source_url"].replace("_123_", "_456_")
        quarter = {"isin":self.isin,"source_url":quarter_url,"period":"2026-09-30",
                   "source_sha256":"b"*64,"scope":"CONSOLIDATED","units":"INR_CRORE","quarter":{"revenue":42}}
        instant = self.instant
        with TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder)/"research.sqlite3")
                db.row_factory = sqlite3.Row
                return db

            with closing(connect()) as db, db:
                filings._table(db)
                for table, row in (("nse_annual_financial_filings",annual),("nse_financial_filings",quarter)):
                    db.execute(f"INSERT INTO {table} VALUES(?,?,?,?,?,'AVAILABLE',?)", (self.isin,row["period"],
                        row["source_url"],instant.isoformat(),instant.isoformat(),json.dumps(row)))
            # The issuer does not appear in any current price section or watch.
            snapshot = {**self.snapshot,"sections":[],"company_reports":{}}
            with (patch.object(filings,"permitted",return_value=True) as permission,
                  patch.object(filings,"index_permitted",return_value=False),
                  patch.object(filings,"read_manifest",return_value={self.isin:(date(2026,9,30),quarter_url)}),
                  patch.object(filings,"annual_manifest",return_value={self.isin:(date(2026,3,31),annual["source_url"])})):
                self.assertEqual(f.summarize(snapshot,instant)["items"],[])
                result, = f.statement_research(snapshot,connect,instant)
                self.assertEqual(result["annual"]["facts_cr"]["REVENUE"],120)
                self.assertEqual(result["quarter"]["facts_cr"]["revenue"],42)
                self.assertFalse(result["qualified"])
                self.assertIsNone(f.statement_research(snapshot,connect,instant+timedelta(days=8))[0]["quarter"])
                permission.return_value = False
                self.assertEqual(f.statement_research(snapshot,connect,instant),[])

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

    def test_partial_refresh_retains_only_fresh_exact_sections(self):
        self.provider["retrieved_at"]=(self.instant-timedelta(hours=25)).isoformat()
        self.provider["last_refresh_at"]=self.instant.isoformat()
        self.provider["sections"]["ratios"]["source"]["retrieved_at"]=self.provider["retrieved_at"]
        with patch.object(a,"permitted",return_value=True):
            report=f.provider_report(self.provider,self.isin,self.instant)
            self.assertEqual(set(report["sections"]),{"profile","income_statement"})
            self.assertEqual(f.provider_report(report,self.isin,self.instant),report)
            self.provider["last_refresh_at"]=(self.instant+timedelta(seconds=1)).isoformat()
            self.assertEqual(f.provider_report(self.provider,self.isin,self.instant)["sections"],{})

    def test_broad_peers_reuse_native_pledge_receipts_without_imputation(self):
        from app import nse_pledge_filings as pledge
        from app import publisher_integration as pub
        stamp=self.instant.isoformat()
        receipt={"isin":self.isin,"period":"2026-09-30",
            "source_url":"https://nsearchives.nseindia.com/corporate/ixbrl/SHP_RELIANCE_123_iXBRL_WEB.html",
            "source_sha256":"a"*64,"promoter_shares":1000}
        for k in pub.PLEDGE_COUNTS:
            receipt[k+"_shares"]=0
            receipt[k+"_percent_of_promoter_shares"]=0
        self.snapshot["sections"][0]["result"]["company_research_universe"]=[{
            "id":1,"isin":self.isin,"exchange":"NSE","symbol":"RELIANCE","as_of":"2026-12-09",
            "qsa_horizon_sample":{"price_basis":"ADJUSTED","close":100,"history_fingerprint":"b"*64,
                "matches":{"SWING":{"momentum_percent":3,"atr_percent":3}}}}]
        with TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"research.sqlite3")
                db.row_factory=sqlite3.Row
                return db
            with closing(connect()) as db, db:
                a._table(db)
                pledge._table(db)
                db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,'PARTIAL',?)",
                    (self.isin,stamp,stamp,json.dumps(self.provider)))
                db.execute("INSERT INTO nse_pledge_filings VALUES(?,?,?,'AVAILABLE',?)",
                    (self.isin,stamp,stamp,json.dumps(receipt)))
            with patch.object(a,"permitted",return_value=True),patch.object(pledge,"permitted",return_value=True) as allowed:
                peers=f.comparable_reports(self.snapshot,connect,self.instant)
                self.assertEqual(peers[self.isin]["independent_pledge_evidence"]["total_encumbered_shares"],0)
                allowed.return_value=False
                self.assertIsNone(f.comparable_reports(self.snapshot,connect,self.instant)[self.isin]["independent_pledge_evidence"])
                allowed.return_value=True
                receipt.pop("pledged_shares")
                with closing(connect()) as db, db:
                    db.execute("UPDATE nse_pledge_filings SET payload=?",(json.dumps(receipt),))
                self.assertIsNone(f.comparable_reports(self.snapshot,connect,self.instant)[self.isin]["independent_pledge_evidence"])
