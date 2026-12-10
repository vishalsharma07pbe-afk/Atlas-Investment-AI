import importlib.util
from datetime import datetime,timedelta,timezone
from pathlib import Path
import json
import unittest

spec=importlib.util.spec_from_file_location("local_acceptance",Path(__file__).resolve().parents[2]/"scripts"/"local_research_acceptance.py")
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
NOW=datetime(2026,12,9,6,tzinfo=timezone.utc)

def fixture():
    readiness={"actionable_recommendations_enabled":False}
    overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{
        "methodology":"INVESTMENT-ANALYST-1","research_date":"2026-12-09","status":"NO_SUPPORTED_CANDIDATES",
        "stocks":[],"funds":[],"capital_eligibility":{"methodology":"CAPITAL-ELIGIBILITY-1","status":"WITHHELD",
            "issued_at":(NOW-timedelta(seconds=10)).isoformat(),"expires_at":(NOW+timedelta(seconds=100)).isoformat(),"eligible":[]},
        "autonomous_workflow":{"methodology":"AUTONOMOUS-WORKFLOW-1","qualified":False,
            "stages":[{"name":k,"status":"WITHHELD"} for k in sorted(a.WORKFLOW_STAGES)]}}}
    review={"holding_count":0,"holdings":[]}
    capital={"active":False,"plan":{"methodology":"OWNER-CAPITAL-6","status":"MANDATE_REQUIRED","planned":0,"allocations":[]}}
    owner={"methodology":"OWNER_LOCAL_ACCEPTANCE_V2","scope":"OWNER_LOCAL_RESEARCH_ONLY",
        "operating_mode":"MANUAL_HOLDINGS","broker_verification":"DEFERRED_OWNER_AUTHORIZATION",
        "engineering_acceptance":"NOT_EVALUATED_BY_OWNER_REPORT","status":"BLOCKED",
        "generated_at":(NOW-timedelta(seconds=1)).isoformat(),
        "checks":{k:"DEFERRED_OWNER_AUTHORIZATION" if "DEFERRED_OWNER_AUTHORIZATION" in v else "BLOCKED" for k,v in a.OWNER_CHECKS.items()}}
    return readiness,overview,review,capital,owner

class FinalEngineAcceptanceTests(unittest.TestCase):
    def test_contract_pass_is_not_evidence_or_product_certification(self):
        result=a.final_engine_audit(*fixture(),instant=NOW)
        self.assertEqual(result["contract_status"],"PASS")
        self.assertEqual(result["evidence_status"],"BLOCKED")
        self.assertEqual(result["product_acceptance"],"NOT_CERTIFIED")
        self.assertIn("COMPLETE_FOUR_PROVIDER_PACKET_REVIEW_REQUIRED",result["blockers"])

    def test_personal_sensitivity_is_not_reviewed_valuation_evidence(self):
        args=fixture()
        a0=args[1]["investment_analyst"]
        model={"scenarios":[{"case":name,"discounted_cash_stream_cr":value}
            for name,value in (("LOW",100),("MIDDLE",200),("HIGH",300))]}
        cash={"methodology":"PERSONAL-CASH-SENSITIVITY-1","status":"HISTORICAL_CASH_INPUT_SENSITIVITY",
              "qualified":False,"independently_reviewed":False,"source_sha256":"a"*64,"models":{"FCFE":model}}
        a0["stocks"]=[{"isin":"INE002A01018","qualified":False,"personal_cash_scenarios":cash}]
        out=a.final_engine_audit(*args,instant=NOW)
        self.assertEqual(out["personal_research_readiness"]["reported_cash_sensitivity_models"],{"FCFF":0,"FCFE":1})
        self.assertEqual(out["observations"]["source_bound_fcff_and_fcfe"],"NOT_OBSERVED")
        self.assertIn("SOURCE_RECONCILED_VALUATIONS_REQUIRED",out["blockers"])
        self.assertEqual(out["product_acceptance"],"NOT_CERTIFIED")
        self.assertNotIn("INE002A01018",json.dumps(out))

    def test_unsupported_eligibility_stale_owner_and_incomplete_workflow_are_blocked(self):
        args=fixture();analyst=args[1]["investment_analyst"];owner=args[4]
        analyst["capital_eligibility"]["eligible"]=["S:INE002A01018"]
        owner["generated_at"]=(NOW-timedelta(minutes=6)).isoformat()
        analyst["autonomous_workflow"]["stages"].pop()
        owner["private_balance"]=99999999
        out=a.final_engine_audit(*args,instant=NOW)
        for name in ("public_capital_gate","redacted_manual_owner_report","autonomous_workflow_contract"):
            self.assertEqual(out["checks"][name],"BLOCKED")
        self.assertNotIn("INE002A01018",json.dumps(out))
        self.assertNotIn("99999999",json.dumps(out))

    def test_expired_positive_plan_and_false_tax_promotion_fail(self):
        args=fixture();capital=args[3];owner=args[4]
        capital.update(active=True,expiresAt=(NOW-timedelta(seconds=1)).isoformat())
        capital["plan"].update(planned=100,allocations=[{"amount":100,"identity":"PRIVATE_ID"}])
        owner["checks"]["statutory_tax_lots"]="PASS"
        out=a.final_engine_audit(*args,instant=NOW)
        self.assertEqual(out["checks"]["owner_capital_plan_contract"],"BLOCKED")
        self.assertEqual(out["checks"]["redacted_manual_owner_report"],"BLOCKED")
        self.assertNotIn("PRIVATE_ID",json.dumps(out))

    def test_chronological_overlap_is_not_an_observed_validation(self):
        args=fixture();analyst=args[1]["investment_analyst"]
        chron={"qualified":False,"status":"DESCRIPTIVE_FROZEN_POLICY_EVALUATION","complete_windows":2,
            "selected_policy":"CASH","selection":{"start":"2026-01-01","end":"2026-03-31"},
            "evaluation":[{"start":"2026-03-31","end":"2026-06-30"}]}
        analyst["multi_strategy"]={"historical_validation":{"shared_cash_fixed_lane_replay":{
            "methodology":"SHARED-CASH-FIXED-LANES-2","qualified":False,"chronological_validation":chron}}}
        out=a.final_engine_audit(*args,instant=NOW)
        self.assertEqual(out["checks"]["chronological_replay_contract"],"BLOCKED")
        self.assertEqual(out["observations"]["shared_capital_chronological_validation"],"NOT_OBSERVED")
        chron["evaluation"][0]["start"]="2026-04-01"
        out=a.final_engine_audit(*args,instant=NOW)
        self.assertEqual(out["checks"]["chronological_replay_contract"],"PASS")
        self.assertEqual(out["observations"]["shared_capital_chronological_validation"],"OBSERVED")


class AcceptanceTransportTests(unittest.TestCase):
    def test_large_overview_is_read_with_endpoint_specific_bound(self):
        from unittest.mock import MagicMock
        session=a.LocalSession(a.BASES[0])
        response=MagicMock()
        response.read.return_value=b'{"research":"'+b'x'*13_000_000+b'"}'
        session.opener=MagicMock()
        session.opener.open.return_value.__enter__.return_value=response
        result=session.request("/intelligence/api/v1/intelligence/research/overview")
        self.assertEqual(len(result["research"]),13_000_000)
        response.read.assert_called_once_with(64_000_001)
        response.read.reset_mock()
        with self.assertRaisesRegex(RuntimeError,"LOCAL_RESPONSE_UNAVAILABLE"):
            session.request("/api/v1/portfolio/review")
        response.read.assert_called_once_with(8_000_001)

    def test_overview_remains_bounded(self):
        from unittest.mock import MagicMock
        session=a.LocalSession(a.BASES[0])
        response=MagicMock()
        response.read.return_value=b'x'*64_000_001
        session.opener=MagicMock()
        session.opener.open.return_value.__enter__.return_value=response
        with self.assertRaisesRegex(RuntimeError,"LOCAL_RESPONSE_UNAVAILABLE"):
            session.request("/intelligence/api/v1/intelligence/research/overview")
        response.read.assert_called_once_with(64_000_001)
