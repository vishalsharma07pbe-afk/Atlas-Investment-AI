import unittest

from scripts.held_stock_automation_acceptance import accept


def reply(events=(), health="OK", matured=0, verdict="INSUFFICIENT_SAMPLE"):
    data = {
        "/api/v1/portfolio/held-stock-automation": {
            "scope": "OWNER_LOCAL_EQUITY_HOLDINGS", "research_only": True,
            "automation": {"health": health},
            "preferences": {"immediate_enabled": True, "daily_briefing_enabled": True, "weekly_summary_enabled": False},
            "events": list(events), "briefings": []},
        "/api/v1/portfolio/held-stock-automation/outcomes": {
            "promotion": "NONE_AUTOMATIC", "limitation": "price only", "matured_outcomes": matured,
            "minimum_sample": 30, "verdict": verdict}}
    return data.__getitem__


class AutomationAcceptanceTest(unittest.TestCase):
    def test_quiet_portfolio_passes(self):
        self.assertEqual(accept(reply())["runtime"], "PASS")

    def test_duplicate_event_blocks(self):
        e = {"identity_key": "A", "kind": "VALUATION", "signature": "s", "state": "OPEN", "severity": "MATERIAL"}
        self.assertEqual(accept(reply([e, dict(e)]))["runtime"], "BLOCKED")

    def test_trade_instruction_blocks(self):
        e = {"identity_key": "A", "kind": "VALUATION", "signature": "s", "state": "OPEN", "severity": "MATERIAL",
             "summary": "Buy now"}
        self.assertEqual(accept(reply([e]))["runtime"], "BLOCKED")

    def test_unknown_health_blocks(self):
        self.assertEqual(accept(reply(health="??"))["runtime"], "BLOCKED")

    def test_small_sample_must_say_insufficient(self):
        self.assertEqual(accept(reply(matured=3, verdict="DESCRIPTIVE_ONLY"))["runtime"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
