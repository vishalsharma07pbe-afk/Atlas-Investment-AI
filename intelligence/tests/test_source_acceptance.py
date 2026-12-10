import sys
import unittest
import json,stat
from tempfile import TemporaryDirectory
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from source_acceptance import assess_sources,collect_sources
from public_source_acceptance import run,REPORT_NAME

class IndependentSourceAcceptanceTests(unittest.TestCase):
    def fixtures(self):
        return ({"actionable_recommendations_enabled":False,"provider_mode":"MANUAL_CSV"},
                {"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True,"investment_analyst":{
                    "trusted_publisher_recovery":{"status":"RESEARCH_RECEIPTS_AVAILABLE","manifest_status":"ACTIVE_DECLARATIONS",
                      "objective_coverage":{"SCHEME_TER":{"configured_roots":1,"receipt_only":1},
                                            "QUARTERLY_FILING":{"configured_roots":1,"fresh_typed":1}}},
                    "official_corporate_action_recovery":{"status":"OBSERVATIONS_AVAILABLE","windows":[{"status":"AVAILABLE","observations":0}]} }},
                {"scope":"RAW_DAILY_RESEARCH_ONLY","live_market_data_connected":False,"exchanges":[
                    {"exchange":"NSE","configured":True,"sessions":[{"status":"SUCCESS","sessions":1,"matched":5,"written":0}]},
                    {"exchange":"BSE","configured":False,"sessions":[]}]})
    def test_raw_is_not_adjusted_and_receipt_is_not_typed(self):
        result=assess_sources(*self.fixtures())
        self.assertEqual(result["runtime"],"PASS")
        self.assertEqual(result["lanes"]["NSE_RAW_DAILY"]["state"],"RAW_SESSION_SAMPLE_OBSERVED")
        self.assertEqual(result["lanes"]["SCHEME_TER"]["state"],"DOCUMENT_FORMAT_OR_IDENTITY_REVIEW")
        self.assertEqual(result["lanes"]["NSE_CORPORATE_ACTIONS"]["state"],"AWAITING_POSITIVE_EVIDENCE")
        self.assertFalse(result["adjusted_history_verified"])
        self.assertEqual(result["status"],"CAPABILITY_AUDIT_COMPLETED")
        self.assertEqual(result["independent_source_coverage"],"NOT_ALL_LANE_SAMPLES_OBSERVED")
    def test_project3_diagnostics_separate_depth_calendar_and_stale_samples(self):
        from source_acceptance import project3_diagnostics
        result={"discovery_coverage":{"expected_session_count":100},"annual_depth_count":70,
                "company_research_universe":[{"isin":"INE002A01018","multi_strategy_price":{"adjustment_status":"ADJUSTED","calendar_matched":False}},
                    {"isin":"INE467B01029","multi_strategy_price":{"adjustment_status":"ADJUSTED","calendar_matched":True}}],
                "replay_research_universe":[{}],"skipped":{"ADJUSTED_ACTION_RECONCILIATION":12}}
        overview={"sections":[{"section":"NSE","status":"READY","result":result},
                    {"section":"BSE","status":"STALE","error_code":"NEW_REPORTED_ACTION_RESCAN_REQUIRED","result":result}]}
        out=project3_diagnostics(overview,{})
        self.assertEqual(out["venues"]["NSE"]["adjusted_price_feature_samples"],2)
        self.assertEqual(out["venues"]["NSE"]["strict_calendar_matched_adjusted_features"],1)
        self.assertEqual(out["venues"]["BSE"]["current_company_candidates"],0)
        self.assertTrue(out["venues"]["BSE"]["action_rescan_required"])
        self.assertNotIn("INE002A01018",str(out))
        self.assertFalse(out["qualified"])

    def test_project3_checks_are_stock_only_and_never_certify(self):
        from source_acceptance import project3_acceptance
        positive={"state":"RESEARCH_SAMPLE_OBSERVED","observations":1,"conflicts":0,"qualified":False}
        caps={"methodology":"CAPABILITY-EVIDENCE-1","status":"CURRENT_SAMPLE_AUDIT",
              "stocks":{"adjusted_technical_by_venue":{"NSE":positive,"BSE":positive},
                **{k:positive for k in ("annual_financials","quarterly_financials","ownership","conditional_factor_score","conditional_valuation","predictive_holdouts")}},
              "funds":{"LARGE_CAP":{"matched_ter":{"state":"EVIDENCE_REQUIRED"}}}}
        result=project3_acceptance(caps,True)
        self.assertEqual(result["runtime"],"PASS")
        self.assertEqual(result["evidence_status"],"SAMPLES_OBSERVED")
        self.assertFalse(result["qualified"])
        self.assertEqual(result["investment_qualification"],"NOT_CERTIFIED")
        caps["stocks"]["quarterly_financials"]={**positive,"conflicts":1}
        self.assertEqual(project3_acceptance(caps,True)["pending_evidence"],["QUARTERLY_FINANCIALS"])
        self.assertEqual(project3_acceptance(caps,False)["runtime"],"BLOCKED")

    def test_attachment_counts_are_distinct_and_empty_rows_do_not_count(self):
        a,b,c=self.fixtures();i="INE002A01018"
        doc={"isin":i,"qualified":False,"source_sha256":"a"*64,"document_date":"2026-12-09","subject":"Auditor update","publisher":"NSE"}
        b["company_reports"]={"items":{i:{"isin":i,"qualified":False,"finsight_research":{"official_disclosures":{"groups":{"COMPANY_ANNOUNCEMENT":{"receipts":[doc]},"BULK_DEALS":{"receipts":[{**doc,"rows":[]}]}}}}}}}
        result=assess_sources(a,b,c)["finsight_observations"]
        self.assertEqual(result["nse_attachment_issuers"],1)
        self.assertEqual(result["bse_attachment_issuers"],0)
        self.assertEqual(result["bulk_deal_issuers"],0)
    def test_ter_watch_funnel_reports_consistent_aggregate_only(self):
        a,b,c=self.fixtures()
        watch={"target_count":15,"mapped_count":3,"current_count":1,
               "unmapped_count":12,"mapped_without_current_count":2}
        a["research_jobs"]={"official_fund_acquisition":{"ter":{"watch_coverage":{**watch,"unexpected":"not public"}}}}
        self.assertEqual(assess_sources(a,b,c)["native_acquisition_observations"]["ter_watch_coverage"],watch)
        watch["current_count"]=4
        a["research_jobs"]["official_fund_acquisition"]["ter"]["watch_coverage"]=watch
        self.assertIsNone(assess_sources(a,b,c)["native_acquisition_observations"]["ter_watch_coverage"])

    def test_only_public_read_endpoints(self):
        a,b,c=self.fixtures();calls=[]
        payloads=iter((a,b,c))
        def request(path):calls.append(path);return next(payloads)
        collect_sources(request)
        self.assertEqual(calls,["/intelligence/api/v1/intelligence/data-readiness",
            "/intelligence/api/v1/intelligence/research/overview","/api/v1/data-health/exchange-archive"])
    def test_disabled_and_failed_are_not_success(self):
        a,b,c=self.fixtures();c["exchanges"][0]["blocked"]=True
        result=assess_sources(a,b,c)
        self.assertEqual(result["lanes"]["NSE_RAW_DAILY"]["state"],"ACCESS_OR_TRANSPORT_FAILURE")
        self.assertEqual(result["lanes"]["BSE_RAW_DAILY"]["state"],"AUTHORIZATION_OR_CONFIGURATION_REQUIRED")

    def test_partial_evidence_and_unavailable_action_not_success(self):
        a,b,c=self.fixtures()
        a1=b["investment_analyst"]
        a1["trusted_publisher_recovery"]["objective_coverage"]["SHARE_CAPITAL"]={"configured_roots":1,"partial_typed":1}
        a1["official_corporate_action_recovery"]["windows"]=[{"status":"UNAVAILABLE","observations":0}]
        result=assess_sources(a,b,c)
        self.assertEqual(result["lanes"]["SHARE_CAPITAL"]["state"],"PARTIAL_EVIDENCE_REVIEW_REQUIRED")
        self.assertEqual(result["lanes"]["NSE_CORPORATE_ACTIONS"]["state"],"ACQUISITION_FAILURE")

    def test_credentials_and_untrusted_strings_never_reach_generated_report(self):
        secret="CREDENTIAL_LIKE_VALUE_DO_NOT_EXPORT"
        a,b,c=self.fixtures()
        a["access_token"]=secret
        b["password"]=secret
        publisher=b["investment_analyst"]["trusted_publisher_recovery"]
        publisher["manifest_status"]=secret
        publisher["expired_declarations"]=secret
        publisher["objective_coverage"]["SCHEME_TER"]["fresh_typed"]=secret
        c["exchanges"][0]["sessions"][0]["written"]=secret
        class Session:
            token=secret
            def request(self,path,method="GET"):
                return {"/api/v1/auth/me":{"access_token":secret},
                        "/api/v1/auth/logout":{"access_token":secret},
                        "/intelligence/api/v1/intelligence/data-readiness":a,
                        "/intelligence/api/v1/intelligence/research/overview":b,
                        "/api/v1/data-health/exchange-archive":c}[path]
        with TemporaryDirectory() as d:
            session=Session()
            passed,written=run(session,directory=Path(d))
            self.assertTrue(passed);self.assertTrue(written)
            self.assertIsNone(session.token)
            path=Path(d)/REPORT_NAME
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            raw=path.read_text()
            self.assertNotIn(secret,raw)
            report=json.loads(raw)
            self.assertEqual(report["manifest_status"],"UNKNOWN")
            self.assertEqual(report["expired_declarations"],0)
            self.assertEqual(report["lanes"]["SCHEME_TER"]["fresh_typed"],0)
            self.assertEqual(report["lanes"]["NSE_RAW_DAILY"]["written_rows"],0)
            # A subsequent diagnostic atomically replaces the generated report.
            publisher["manifest_status"]="ACTIVE_DECLARATIONS"
            self.assertEqual(run(Session(),directory=Path(d)),(True,True))
            self.assertEqual(json.loads(path.read_text())["manifest_status"],"ACTIVE_DECLARATIONS")

    def test_failed_current_request_replaces_stale_positive_report(self):
        class Session:
            token="PRIVATE_TOKEN"
            def request(self,path,method="GET"):
                if path.endswith("/overview"):
                    raise RuntimeError("PRIVATE_ERROR")
                return {}
        with TemporaryDirectory() as d:
            directory=Path(d)
            path=directory/REPORT_NAME
            path.write_text(json.dumps({"runtime":"PASS","lanes":{"stale":1}}))
            self.assertEqual(run(Session(),directory=directory),(False,True))
            report=json.loads(path.read_text())
            self.assertEqual(report["runtime"],"BLOCKED")
            self.assertEqual(report["status"],"SOURCE_DIAGNOSTIC_FAILED")
            self.assertEqual(report["lanes"],{})
            self.assertIn("generated_at",report)
            self.assertNotIn("PRIVATE",path.read_text())

    def test_native_receipts_are_separate_from_alternate_manifest_and_revoked_actions(self):
        a,b,c=self.fixtures()
        a["research_jobs"]={"official_company_acquisition":{"lanes":{"annual":{"enabled":True,"fresh_receipts":24}}},
                            "official_fund_acquisition":{"tri":{"available_chunk_count":0,"expected_chunk_count":15}}}
        b["investment_analyst"]["official_corporate_action_recovery"]={"status":"DISABLED_OR_NOT_AUTHORIZED",
            "windows":[{"status":"AVAILABLE","observations":17}]}
        result=assess_sources(a,b,c)
        self.assertEqual(result["native_acquisition_observations"]["filings"]["annual"]["fresh_receipts"],24)
        self.assertEqual(result["lanes"]["ANNUAL_AUDITED"]["state"],"AUTHORIZATION_OR_CONFIGURATION_REQUIRED")
        self.assertEqual(result["lanes"]["NSE_CORPORATE_ACTIONS"]["positive_observations"],0)
        self.assertEqual(result["status"],"CAPABILITY_AUDIT_COMPLETED")
        self.assertEqual(result["independent_source_coverage"],"NOT_ALL_LANE_SAMPLES_OBSERVED")

    def test_manual_tri_and_online_tri_remain_distinct(self):
        a,b,c=self.fixtures()
        a["research_jobs"]={"official_fund_acquisition":{"tri":{"available_chunk_count":0,"expected_chunk_count":15},
            "local_tri":{"status":"LOCAL_CSV_AVAILABLE","valid_index_count":3,"invalid_count":0,
                "core_categories":{"LARGE_CAP":{"observations":744,"validated":True},
                                   "MID_CAP":{"observations":744,"validated":True},
                                   "SMALL_CAP":{"observations":744,"validated":True}},
                "qualified":False,"source_url":"PRIVATE_UNTRUSTED"}}}
        result=assess_sources(a,b,c)
        native=result["native_acquisition_observations"]
        self.assertEqual(native["tri_available_chunks"],0)
        self.assertEqual(native["local_tri"]["valid_index_count"],3)
        self.assertEqual(native["local_tri"]["core_categories"]["MID_CAP"]["observations"],744)
        self.assertFalse(native["local_tri"]["qualified"])
        self.assertNotIn("PRIVATE_UNTRUSTED",json.dumps(result))
        self.assertEqual(result["decision_outputs"]["matched_mandate_tri"]["LARGE_CAP"],0)

    def test_archive_conflict_blocks_even_when_prior_success_exists(self):
        a,b,c=self.fixtures()
        c["exchanges"][0]["failures"]=[
            {"error_code":"ARCHIVE_RAW_OVERLAP_CONFLICT","sessions":2},
            {"error_code":"UNTRUSTED_PRIVATE_STRING","sessions":1}]
        result=assess_sources(a,b,c)
        lane=result["lanes"]["NSE_RAW_DAILY"]
        self.assertEqual(lane["state"],"RAW_PRICE_RECONCILIATION_REQUIRED")
        self.assertEqual(lane["raw_overlap_conflict_sessions"],2)
        self.assertNotIn("UNTRUSTED_PRIVATE_STRING",json.dumps(result))
        self.assertEqual(result["status"],"CAPABILITY_AUDIT_COMPLETED")
        self.assertEqual(result["independent_source_coverage"],"NOT_ALL_LANE_SAMPLES_OBSERVED")

    def test_archive_revision_and_registry_replay_are_distinct_blockers(self):
        a,b,c=self.fixtures()
        lane=c["exchanges"][0]
        lane["pending_registry_replay"]=3
        result=assess_sources(a,b,c)["lanes"]["NSE_RAW_DAILY"]
        self.assertEqual(result["state"],"REGISTRY_REPLAY_PENDING")
        self.assertEqual(result["pending_registry_replay"],3)
        lane["failures"]=[{"error_code":"ARCHIVE_ARTIFACT_REVISION_CONFLICT","sessions":1}]
        result=assess_sources(a,b,c)["lanes"]["NSE_RAW_DAILY"]
        self.assertEqual(result["state"],"ARCHIVE_REVISION_REVIEW_REQUIRED")
        self.assertEqual(result["artifact_revision_conflict_sessions"],1)

    def test_functional_acceptance_is_redacted_and_does_not_certify(self):
        from source_acceptance import project3_functional
        f={"methodology":"ATLAS-QSA-FUNCTIONAL-1","qualified":False,"items":[{"qualified":False,"isin":"INE002A01018","exchange":"NSE","observed_weight":23.3,"earned_weight":10}],"daily_adjusted_samples":[{"exchange":"NSE","qualified":False,"observations":253}]}
        overview={"investment_analyst":{"qsa_functional":f}}
        result=project3_functional(overview,True)
        self.assertEqual(result["observations"]["partial_factor_outputs"],1)
        self.assertEqual(result["observations"]["nse_matched_daily_research"],1)
        self.assertEqual(result["observations"]["bse_matched_daily_research"],0)
        self.assertNotIn("INE002A01018",str(result))
        self.assertFalse(result["qualified"])
        self.assertEqual(project3_functional(overview,False)["runtime"],"BLOCKED")
