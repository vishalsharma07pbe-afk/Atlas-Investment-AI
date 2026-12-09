import unittest
from datetime import datetime,timezone
from app import autonomous_workflow as w,decision_quality as q,decision_lifecycle as l,capital_eligibility as c,performance_protection as p

class WorkflowTests(unittest.TestCase):
    def test_current_partial_review_and_no_eligible_cases_are_not_certification(self):
        now=datetime(2026,12,9,6,tzinfo=timezone.utc)
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"status":"READY"},{"status":"FAILED"}]}
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-12-09",
            "decision_quality":{"methodology":q.VERSION,"qualified":False},
            "performance_protection":{"methodology":p.VERSION,"qualified":False,"status":"NO_OBSERVED_HOLD","held_scopes":[]},
            "capital_eligibility":{"methodology":c.VERSION,"status":"EVALUATED","eligible":[]},
            "committee":{"reviewed_providers":4,"coverage":{"packet_candidates":5,"all_configured_review_candidates":1}},
            "lifecycle_review":{"methodology":l.VERSION,"status":"CURRENT_REVIEW","compared":{"STOCK":1,"FUND":2},
              "recovery":[{"status":"WAITING_EVIDENCE"},{"status":"MANUAL_EVIDENCE_REQUIRED"},{"status":"DISABLED_OR_NOT_AUTHORIZED"}]},
            "daily_action_audit":{"status":"OBSERVED_SCHEDULED_DAYS","observed_days":3}}
        result=w.assess(snapshot,report,now)
        self.assertEqual(result["status"],"CURRENT_RESEARCH")
        self.assertFalse(result["qualified"])
        stages={s["name"]:s for s in result["stages"]}
        self.assertEqual(stages["INDEPENDENT_MODEL_REVIEW"]["observed"],1)
        self.assertEqual(stages["CONDITIONAL_CAPITAL_RESEARCH"]["status"],"NO_ELIGIBLE_CASES")
        self.assertEqual(stages["THESIS_REASSESSMENT"]["observed"],3)
        self.assertEqual(result["recovery"],{"scheduled_routes":1,"waiting_or_failed_routes":1,"manual_review_routes":1,"disabled_routes":1})
        report["decision_quality"]["status"]="UNAVAILABLE"
        stages={s["name"]:s for s in w.assess(snapshot,report,now)["stages"]}
        self.assertEqual(stages["CONDITIONAL_CAPITAL_RESEARCH"]["status"],"WITHHELD")
        snapshot["enabled"]=False
        self.assertEqual(w.assess(snapshot,report,now)["status"],"DISABLED")

    def test_stale_or_private_snapshot_is_not_current_workflow(self):
        now=datetime(2026,12,9,6,tzinfo=timezone.utc)
        self.assertEqual(w.assess({"enabled":True,"scope":"OWNER_LOCAL"},{"research_date":"2026-12-09"},now)["stages"],[])
        self.assertEqual(w.assess({"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"},{"research_date":"2026-12-08"},now)["stages"],[])

    def test_complete_no_match_scan_is_not_a_failed_or_positive_decision(self):
        now=datetime(2026,12,9,6,tzinfo=timezone.utc)
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"status":"READY"}]}
        report={"status":"NO_SUPPORTED_CANDIDATES","research_date":"2026-12-09","stocks":[],"funds":[],
            "scan_status":{"stocks":{"state":"COMPLETED_NO_MATCHES"},"core_funds":{"state":"COMPLETED_NO_MATCHES"}},
            "capital_eligibility":{"methodology":c.VERSION,"status":"WITHHELD","eligible":[]}}
        result=w.assess(snapshot,report,now)
        self.assertEqual(result["status"],"CURRENT_NO_MATCHES")
        self.assertEqual(next(s["status"] for s in result["stages"] if s["name"]=="CONDITIONAL_CAPITAL_RESEARCH"),"NO_ELIGIBLE_CASES")
        report["scan_status"]["stocks"]["state"]="PARTIAL"
        self.assertEqual(w.assess(snapshot,report,now)["status"],"AWAITING_CURRENT_RESEARCH")
