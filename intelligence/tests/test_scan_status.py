from datetime import date
from unittest import TestCase

from app import scan_status as scan

DAY = date(2026, 11, 30)


def source_snapshot():
    coverage = {"scan_complete": True, "calendar_checked_on": DAY.isoformat(),
                "expected_session": "2026-11-27", "calendar_status": "PUBLISHED_SESSION",
                "expected_session_count": 7, "annual_depth_count": 4}
    sections = [{"section": name, "status": "READY", "result": {"discovery_coverage": coverage.copy()}}
                for name in scan.STOCK_VENUES]
    for name in scan.CORE_FUNDS:
        shortlist = {"category": name, "methodology": "MF-MATCHED-PEER-1",
                     "status": "NO_HISTORICAL_MATCHES", "last_date": "2026-11-27", "matched_count": 6}
        sections.append({"section": name, "status": "READY",
                         "result": {"category": name, "historical_research_shortlist": shortlist}})
    return {"enabled": True, "research_date": DAY.isoformat(), "sections": sections,
            "multi_strategy": {"status": "NO_SUPPORTED_MATCHES"}, "steady_momentum": {"status": "NO_SCREEN_MATCHES"}}


class ScanStatusTests(TestCase):
    def test_completed_empty_and_partial_scans(self):
        snapshot = source_snapshot()
        report = {"status": "NO_SUPPORTED_CANDIDATES", "stocks": [], "funds": []}
        states = scan.summarize(snapshot, report, DAY)
        self.assertEqual({s["state"] for s in states.values()}, {"COMPLETED_NO_MATCHES"})
        snapshot["sections"][1]["status"] = "FAILED"
        self.assertEqual(scan.summarize(snapshot, report, DAY)["stocks"]["state"], "PARTIAL")
        snapshot["sections"][0]["result"]["discovery_coverage"]["annual_depth_count"] = 0
        report["funds"] = [{"items": [{}]}]
        self.assertEqual(scan.summarize(snapshot, report, DAY)["stocks"]["state"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(scan.summarize(snapshot, report, DAY)["core_funds"]["state"], "WATCHES_AVAILABLE")

    def test_missing_evidence_is_not_successful_no_action(self):
        snapshot = source_snapshot()
        snapshot["multi_strategy"]["status"] = "AWAITING_EVIDENCE"
        snapshot["sections"][-1]["result"]["historical_research_shortlist"]["status"] = "AWAITING_MATCHED_HISTORY"
        states = scan.summarize(snapshot, {"status": "NO_SUPPORTED_CANDIDATES"}, DAY)
        self.assertEqual(states["stocks"]["state"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(states["core_funds"]["state"], "PARTIAL")
