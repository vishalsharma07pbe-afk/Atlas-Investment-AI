from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from app.tradingview_delivery import Queue
from scripts.tradingview_worker import cycle, current_report
from test_tradingview_delivery import report

NOW = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)

def snapshot():
    return {"enabled": True, "sections": [
        {"section": venue, "status": "READY", "generated_at": NOW.isoformat(),
         "result": {"discovery_coverage": {"calendar_status": "PUBLISHED_SESSION",
                    "calendar_checked_on": "2026-11-30", "expected_session": "2026-11-27"}}}
        for venue in ("NSE", "BSE")],
        "steady_momentum": {"strict_suggestions": report()}}

class TradingViewWorkerTests(unittest.TestCase):
    def test_cross_venue_current_report(self):
        value = snapshot()
        self.assertEqual(current_report(value, NOW)[2], "2026-11-27")
        value["sections"][1]["result"]["discovery_coverage"]["expected_session"] = "2026-11-26"
        with self.assertRaises(ValueError):
            current_report(value, NOW)

    def test_no_writes_without_adapter_and_changed_source_holds(self):
        with TemporaryDirectory() as directory:
            q = Queue(Path(directory)/"queue.sqlite3")
            self.assertEqual(cycle(q, None, snapshot(), NOW), "ADAPTER_NOT_CONFIGURED")
            adapter = Mock(return_value={"status": "PRESENT"})
            changed = snapshot()
            changed["steady_momentum"]["strict_suggestions"]["items"].reverse()
            self.assertEqual(cycle(q, adapter, changed, NOW), "SOURCE_NOT_READY_OR_CHANGED")
            adapter.assert_not_called()
            self.assertEqual(cycle(q, adapter, snapshot(), NOW), "PRESENT")
            adapter.assert_called_once()
