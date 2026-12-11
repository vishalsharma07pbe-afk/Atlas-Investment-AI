from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import research_display_archive as archive


def section(session, day, matching, eligible):
    return {"section": "NSE", "status": "READY", "result": {
        "discovery_coverage": {"expected_session": session, "calendar_checked_on": day,
            "calendar_status": "PUBLISHED_SESSION", "scan_complete": True,
            "expected_session_count": matching, "recent_registry_count": 100},
        "eligible_count": eligible,
        "momentum_leaders": [{"exchange": "NSE", "symbol": "TEST", "as_of": session,
                              "momentum_20d_percent": 12.5}] if eligible else [],
    }}


class StockContinuityTests(unittest.TestCase):
    def test_partial_new_session_keeps_last_session_available_for_display_only(self):
        past = datetime(2026, 12, 10, 6, tzinfo=timezone.utc)
        current = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)
        prior = section("2026-12-09", "2026-12-10", 100, 80)
        pending = section("2026-12-10", "2026-12-11", 0, 0)
        refreshing = section("2026-12-10", "2026-12-11", 5, 4)
        with TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder)/"research.sqlite3")
                db.row_factory = sqlite3.Row
                return db

            with patch.object(archive, "permitted", return_value=True) as authorized:
                with closing(connect()) as db, db:
                    for saved, stamp in ((prior, past), (pending, current), (refreshing, current)):
                        archive.capture(db, "NSE", saved["result"], stamp, True)
                snapshot = {"enabled": True, "sections": [pending]}
                initial, = archive.stock_continuity(connect, snapshot, current)
                self.assertEqual(initial["state"], "AWAITING_SESSION_HISTORY")
                snapshot["sections"] = [refreshing]
                observed, = archive.stock_continuity(connect, snapshot, current)
                self.assertEqual(observed["state"], "PARTIAL_SESSION_COVERAGE")
                self.assertEqual(observed["previous"]["session"], "2026-12-09")
                self.assertEqual(observed["previous"]["generated_at"], past.isoformat())
                self.assertFalse(observed["previous"]["qualification_eligible"])
                self.assertNotIn("instrument_id", observed["previous"]["observations"][0])
                snapshot["sections"] = [prior]
                rolled, = archive.stock_continuity(connect, snapshot, current)
                self.assertEqual(rolled["state"], "AWAITING_CURRENT_SWEEP")
                authorized.return_value = False
                self.assertEqual(archive.stock_continuity(connect, snapshot, current), [])
