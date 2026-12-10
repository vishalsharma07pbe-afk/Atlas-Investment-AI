import unittest
from datetime import date
from app import quant_stock_review as q

class QuantStockReviewTests(unittest.TestCase):
    def test_missing_does_not_award_points(self):
        out=q.summarize({},None,[],date(2026,12,10))
        self.assertIsNone(out["total_score"]);self.assertFalse(out["qualified"])
        self.assertEqual(sum(d["weight"] for d in out["domains"]),100)
        self.assertTrue(all(d["points"] is None for d in out["domains"]))
    def test_reported_growth_and_cash_not_qualification(self):
        base={"period_basis":"DECLARED_ANNUAL_MONTH_END","statement_type":"consolidated","latest_period_may_be_stale":False,"unit":"crore","previous_period":"2025-03","latest_period":"2026-03"}
        report={"isin":"INE002A01018","financial_trends":{"items":[{**base,"metric":"REVENUE","previous_value":100,"latest_value":110,"change_percent":10},{**base,"metric":"NET_PROFIT","previous_value":20,"latest_value":22,"change_percent":10},{**base,"metric":"OPERATING_CASH_FLOW","previous_value":20,"latest_value":25}]}}
        out=q.summarize(report,None,[],date(2026,12,10))
        by={x["domain"]:x for x in out["domains"]}
        self.assertEqual(by["BUSINESS_QUALITY"]["points"],20)
        self.assertIsNone(by["SOLVENCY"]["points"])
        self.assertIsNone(out["total_score"])
        report["financial_trends"]["items"][-1]["latest_period"]="2025-03"
        self.assertIsNone(q.summarize(report,None,[],date(2026,12,10))["domains"][2]["points"])
    def test_shrinkage_requires_comparable_peer_sample(self):
        base={"period_basis":"DECLARED_ANNUAL_MONTH_END","statement_type":"consolidated","latest_period_may_be_stale":False,"unit":"crore","previous_period":"2025-03","latest_period":"2026-03"}
        rev={**base,"metric":"REVENUE","previous_value":130,"latest_value":140,"annual_observations":[{"period":"2023-03","value":100},{"period":"2024-03","value":110},{"period":"2025-03","value":130},{"period":"2026-03","value":140}]}
        peers=[{"isin":"INE"+str(i).zfill(9),"value":v} for i,v in enumerate([3,5,7,9,11])]
        report={"isin":"INE002A01018","financial_trends":{"items":[rev]},"industry_sample":{"status":"CACHED_INDUSTRY_COMPARISON","classification_verified":True,"metrics":[{"metric":"REVENUE_GROWTH","period":"2025-03 / 2026-03","unit":"PERCENT","peers":peers}]}}
        out=q._growth_research(report)
        self.assertEqual(out["status"],"CONDITIONAL_EMPIRICAL_SHRINKAGE")
        self.assertTrue(0<out["company_weight"]<1)
        peers.pop()
        self.assertEqual(q._growth_research(report)["status"],"INSUFFICIENT_MATCHED_GROWTH_EVIDENCE")
