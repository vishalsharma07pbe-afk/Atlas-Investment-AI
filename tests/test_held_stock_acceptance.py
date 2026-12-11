from collections import Counter
from copy import deepcopy
import unittest

from scripts.local_research_acceptance import HELD_DOMAINS, held_stock_acceptance


class HeldStockAcceptanceTest(unittest.TestCase):
    def result(self, reports):
        positions = [{"id": row["id"], "quantity": 1, "average_cost": 100, "asset_type": "EQUITY"}
                     for row in reports]
        coverage = {key: Counter(row["evidence_status"][key] for row in reports) for key in HELD_DOMAINS}
        marked = [row for row in reports if row["market_value_inr"] is not None]
        totals = {"invested_inr": 100 * len(reports), "verified_market_value_inr": 110 * len(marked) or None,
                  "covered_unrealized_pl_inr": 10 * len(marked) or None,
                  "covered_day_change_inr": 2 * len(marked) or None}
        response = {"methodology": "HELD-STOCK-RESEARCH-1", "scope": "OWNER_LOCAL_HELD_EQUITY_ONLY",
                    "holdings": reports, "coverage": coverage, "summary": totals}
        return held_stock_acceptance({"/api/v1/portfolio/holdings": positions,
                                      "/api/v1/portfolio/held-stock-research": response}.__getitem__)

    def holding(self, position):
        return {"id": position, "quantity": 1, "instrument_id": position + 10, "isin": "INE000A01018",
                "exchange": "NSE", "invested_inr": 100, "market_value_inr": None,
                "evidence_status": dict.fromkeys(HELD_DOMAINS, "PENDING")}

    def test_all_pending_can_pass_runtime_but_blocks_research(self):
        report = self.result([self.holding(position) for position in range(9)])
        self.assertEqual(report["runtime"], "PASS")
        self.assertTrue(all(report["checks"].values()))
        research = report["research_readiness"]
        self.assertEqual(research["status"], "BLOCKED")
        self.assertFalse(research["foundation_ready"])
        self.assertEqual(research["domain_status_totals"], {"PENDING": 126})
        self.assertEqual(research["profiles_delivered"], 0)

    def test_authenticated_coverage_distinguishes_market_readiness_from_source_gaps(self):
        row = self.holding(1)
        identity = {k: row[k] for k in ("isin", "exchange", "instrument_id")}
        domains = {key: {"status": "MISSING"} for key in HELD_DOMAINS}
        provenance = {"status": "FRESH", "source": "DISPOSABLE_FIXTURE", "as_of": "2026-12-10",
                      "retrieved_at": "2026-12-11T08:00:00Z"}
        domains["history"] = {**provenance, "data": {"contiguous_bar_count": 253}}
        domains["technical"] = {**provenance, "data": {"indicators":
            {"sma_200": 100, "rsi_14": 50, "atr_14": 2, "relative_volume_20": 1}}}
        domains["price"] = {**provenance, "data": {"amount_inr": 110, "previous_close_inr": 108}}
        row.update(research_delivery={"status": "DELIVERED"}, research={**identity, "domains": domains},
                   price_evidence=domains["price"], market_value_inr=110, unrealized_pl_inr=10,
                   unrealized_return_pct=10, day_change_inr=2, day_change_pct=100*2/108, equity_weight_pct=100,
                   evidence_status={k: v["status"] for k, v in domains.items()})
        report = self.result([row])
        self.assertTrue(report["research_readiness"]["foundation_ready"])
        self.assertEqual(report["research_readiness"]["status"], "PARTIAL_EVIDENCE")
        self.assertEqual(report["research_readiness"]["domains_with_evidence"], 3)
        self.assertEqual(report["research_readiness"]["market_ready_positions"], 1)

        malformed = deepcopy(row)
        malformed["research"]["domains"]["history"]["data"] = {}
        self.assertEqual(self.result([malformed])["research_readiness"]["market_ready_positions"], 0)


if __name__ == "__main__":
    unittest.main()
