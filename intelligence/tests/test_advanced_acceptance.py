import importlib.util
import json
from pathlib import Path
import unittest

SPEC=importlib.util.spec_from_file_location("local_acceptance",Path(__file__).resolve().parents[2]/"scripts"/"local_research_acceptance.py")
a=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(a)

class AdvancedAcceptanceTests(unittest.TestCase):
    def test_stock_batch_audit_empty_and_stale_scans_are_not_observed(self):
        from datetime import datetime,timezone
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        out=a.stock_batch_one_audit({"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"},now)
        self.assertEqual(out["status"],"AWAITING_COMPLETE_STOCK_PATH")
        self.assertEqual(out["runtime"],"BLOCKED")
        self.assertEqual(out["issuer_stage_counts"]["signed_fcff_fcfe"],0)
        self.assertEqual(out["investment_qualification"],"NOT_CERTIFIED")

    def test_stock_batch_audit_requires_same_issuer_signed_path_and_redacts(self):
        from datetime import datetime,timezone
        from copy import deepcopy
        now=datetime(2026,11,27,5,tzinfo=timezone.utc);day="2026-11-26";isin="INE002A01018"
        sections=[{"section":venue,"status":"READY","result":{"universe_size":10,"eligible_count":5,
            "discovery_coverage":{"scan_complete":True,"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":"2026-11-27",
                "expected_session":day,"selected_count":10}}} for venue in ("NSE","BSE")]
        hashes=["a"*64,"b"*64,"c"*64]
        packet={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":isin,
            "acquisition_basis":"NSE-ANNUAL-ARCHIVE-MANIFEST-1","sources":[{"role":k,"sha256":h} for k,h in zip(("AUDITED_ANNUAL","QUARTERLY_CAPITAL","INTERIM_BALANCE"),hashes)],
            "reported_share_checkpoints":{"status":"DATED_REPORTED_CAPITAL_CHECKPOINTS","isin":isin,"qualified":False,"source_hashes":hashes[:2]},
            "reported_cash_debt_checkpoints":{"status":"RECONCILED_REPORTED_PERIOD_CHECKPOINTS","qualified":False,"reference_date":day,
                "fiscal_close":{"source_sha256":hashes[0]},"latest_interim":{"source_sha256":hashes[2]}},
            "issuer_cash_reconciliation":{"methodology":"ISSUER-CASH-RECONCILIATION-1","isin":isin,"qualified":False,"reference_date":day,
                "worksheet_sha256":"d"*64,"sources":[{"sha256":hashes[0]},{"sha256":hashes[2]}],
                "status":"REPORTED_PERIOD_ARITHMETIC_MATCHED"},
            "reported_annual_cash_inputs":{"operating_cash_cr":1},"reported_annual_income":{"revenue":1},
            "raw_close":{"date":day,"status":"PROVIDER_VALIDATED_RAW_CLOSE","price_inr":100}}
        value={"qualified":False,"status":"RECONCILED_CONDITIONAL_SCENARIOS","methodology":"RECONCILED-VALUATION-3","price_date":day,
               "signed_issuer_review_sha256":"e"*64,"assumption_policy":{"sha256":"f"*64},"source_hashes":hashes,
               "source_bound_input_packet":packet,"models":{k:{"qualified":False,"isin":isin,"model":k,"price_date":day,
                   "status":"OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO","source_hashes":hashes,
                   "scenarios":[{"case":case,"conditional_value_per_share":v} for case,v in zip(("BEAR","BASE","BULL"),(80,100,120))}
                   for k in ("FCFF","FCFE")}}
        row={"id":1,"isin":isin,"exchange":"NSE","as_of":day,"qualified":False,"automated_valuation":value}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":sections,
                  "investment_analyst":{"research_date":"2026-11-27","stocks":[row]}}
        result=a.stock_batch_one_audit(overview,now)
        self.assertEqual(result["status"],"SINGLE_STOCK_PATH_OBSERVED")
        self.assertEqual(result["runtime"],"PASS")
        self.assertNotIn(isin,json.dumps(result))
        self.assertEqual(result["issuer_stage_counts"]["document_bound_price_date"],0)
        value["price_date_document_reconciliation"]={"methodology":"DOCUMENT-BOUND-PRICE-DATE-1",
            "status":"DOCUMENT_BOUND_PRICE_DATE_RECONCILED","qualified":False,"isin":isin,"price_date":day,"source_hashes":hashes,
            "signed_issuer_review_sha256":"e"*64,"reconciliation_sha256":"8"*64,"movement_document_hashes":["9"*64],
            "fully_diluted_shares":100,"reference_cash_cr":10,"reference_debt_cr":5}
        self.assertEqual(a.stock_batch_one_audit(overview,now)["issuer_stage_counts"]["document_bound_price_date"],1)
        for field in ("signed_issuer_review_sha256","source_hashes"):
            changed=deepcopy(overview)
            del changed["investment_analyst"]["stocks"][0]["automated_valuation"][field]
            self.assertEqual(a.stock_batch_one_audit(changed,now)["status"],"AWAITING_COMPLETE_STOCK_PATH")
        changed=deepcopy(overview)
        del changed["investment_analyst"]["stocks"][0]["automated_valuation"]["models"]["FCFF"]["scenarios"][0]["conditional_value_per_share"]
        self.assertEqual(a.stock_batch_one_audit(changed,now)["issuer_stage_counts"]["signed_fcff_fcfe"],0)
        changed=deepcopy(overview)
        changed["investment_analyst"]["stocks"][0]["valuation_reference_status"]="CHANGED_FILING_REVIEW_REQUIRED"
        self.assertEqual(a.stock_batch_one_audit(changed,now)["issuer_stage_counts"]["signed_fcff_fcfe"],0)
        changed=deepcopy(overview)
        changed["investment_analyst"]["stocks"][0]["automated_valuation"]["source_bound_input_packet"]["acquisition_basis"]="RECOVERED_ARCHIVE"
        self.assertEqual(a.stock_batch_one_audit(changed,now)["issuer_stage_counts"]["official_annual"],0)

    def fixture(self):
        d={"methodology":"UNIFIED-DECISION-1","status":"RESEARCH_CONTEXT_AVAILABLE","equity_companies":[],
           "equity_company_count":0,"equity_review_count":0,"ai_reviewed_company_count":0,"fund_categories":[],
           "canonical_projection_complete":True,"missing_canonical_watch_count":0}
        overview={"unified_decision":d,"stock_qualification":{"horizons":{h:{"selection":{"watch_refs":[]}} for h in a.DAILY_HORIZONS}},"forward_earnings_validation":{"methodology":"QUARTER-PERSISTENCE-1",
          "status":"AWAITING_PUBLICATIONS","calibrated":False,"quarter_cohorts":[],"pending_count":0},
          "score_calibration":{"calibrated":False,"horizons":{h:{"temporal_diagnostics":{"calibrated":False}} for h in a.DAILY_HORIZONS}}}
        readiness={"research_jobs":{"jobs":[{"job":j,"status":"PENDING"} for j in a.ADVANCED_JOBS]}}
        review={"holding_count":0,"holdings":[],"portfolio_reassessment":{"holding_count":0,"scored_count":0,"reassess_count":0,"monitor_count":0,"evidence_needed_count":0}}
        session={"unified_decision":{"methodology":"UNIFIED-DECISION-1","scope":"CURRENT_SESSION","qualified":False,"state":"AWAITING_EVIDENCE"}}
        return readiness,overview,review,session
    def test_empty_contract_pass_is_not_evidence(self):
        args=self.fixture();out=a.advanced_audit(*args)
        self.assertEqual(out["status"],"PASS")
        self.assertEqual(out["observed_evidence"]["populated_portfolio_contract"],"NOT_OBSERVED")
        self.assertEqual(out["investment_qualification"],"NOT_CERTIFIED")
    def test_invalid_private_state_and_unknown_strings_do_not_leak(self):
        args=self.fixture();review=args[2]
        review.update(holding_count=1,holdings=[{"symbol":"PRIVATE_MARKER","unified_decision":{"scope":"PUBLIC","qualified":True}}])
        out=a.advanced_audit(*args)
        self.assertEqual(out["checks"]["owner_local_reassessment"],"BLOCKED")
        self.assertNotIn("PRIVATE_MARKER",json.dumps(out))
        args[1]["score_calibration"]["calibrated"]=True
        self.assertEqual(a.advanced_audit(*args)["checks"]["temporal_validation_contract"],"BLOCKED")

    def test_missing_canonical_projection_blocks_even_if_self_counts_agree(self):
        args=self.fixture()
        args[1]["stock_qualification"]["horizons"]["SWING"]["selection"]["watch_refs"]=[{
            "exchange":"NSE","id":1,"isin":"INE002A01018"}]
        out=a.advanced_audit(*args)
        self.assertEqual(out["checks"]["canonical_decision_projection"],"BLOCKED")
        self.assertEqual(out["status"],"BLOCKED")
        self.assertNotIn("INE002A01018",json.dumps(out))
