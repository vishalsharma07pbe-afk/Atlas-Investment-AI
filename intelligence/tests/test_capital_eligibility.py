from copy import deepcopy
from datetime import datetime, timezone
from unittest import TestCase

from app import capital_eligibility as eligibility

NOW = datetime(2026, 11, 28, 8, tzinfo=timezone.utc)
ISIN = "INE002A01018"
CHECKS = ["CURRENT_COMPLETED_SESSION", "ADJUSTED_JOINT_SCREEN", "SOURCE_BOUND_VALUE_SCENARIO",
          "REPORTED_EARNINGS_AND_EPS_GROWTH", "REPORTED_RELATIVE_VALUATION",
          "OBSERVED_LIQUIDITY", "VALID_PRICE_RISK_SCENARIO", "CURRENT_QUARTER_SCENARIO"]


def report():
    quality = {"methodology":"FINAL-DECISION-QUALITY-1","state":"PRIORITY_RESEARCH","qualified":False,
               "supported_checks":CHECKS[:],"missing_checks":[],"adverse_findings":[],
               "evidence_checks_total":8,"evidence_checks_met":8}
    return {"methodology":"INVESTMENT-ANALYST-1","research_date":"2026-11-28","status":"RESEARCH_AVAILABLE",
            "decision_quality":{"methodology":"FINAL-DECISION-QUALITY-1","qualified":False,
                                "counts":{"PRIORITY_RESEARCH":1,"EVIDENCE_INCOMPLETE":0,"REVIEW_REQUIRED":0}},
            "performance_protection":{"methodology":"ALLOCATION-PROTECTION-1","status":"NO_OBSERVED_HOLD",
                                      "qualified":False,"held_scopes":[]},
            "stocks":[{"isin":ISIN,"tier":"ADJUSTED_JOINT","action":"RESEARCH_FOR_ENTRY","qualified":False,
                       "decision_quality":quality}], "funds":[]}


class CapitalEligibilityTests(TestCase):
    def test_missing_unknown_partial_hold_and_expiry(self):
        source = report()
        result = eligibility.evaluate(source, NOW)
        self.assertEqual(result["eligible"], ["S:" + ISIN])
        self.assertEqual(result["expires_at"], "2026-11-28T08:10:00+00:00")
        for key in ("decision_quality", "performance_protection"):
            for bad in (None, {}, {"methodology":"UNKNOWN"}):
                self.assertEqual(eligibility.evaluate({**source,key:bad}, NOW)["eligible"], [])
        for key, value in (("research_date","2026-11-27"), ("status","DISABLED")):
            self.assertEqual(eligibility.evaluate({**source,key:value},NOW)["eligible"], [])
        for scope in ("STOCK","EARNINGS","UNKNOWN"):
            changed = deepcopy(source)
            changed["performance_protection"].update(status="ACTIVE_HOLDS",held_scopes=[scope])
            self.assertEqual(eligibility.evaluate(changed,NOW)["eligible"],[])
        changed = deepcopy(source)
        changed["stocks"][0]["decision_quality"]["supported_checks"].pop()
        self.assertEqual(eligibility.evaluate(changed,NOW)["eligible"],[])
        changed = deepcopy(source)
        changed["decision_quality"]["counts"]["PRIORITY_RESEARCH"] = 2
        self.assertEqual(eligibility.evaluate(changed,NOW)["eligible"],[])
