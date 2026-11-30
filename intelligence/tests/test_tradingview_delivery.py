from datetime import date
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app.tradingview_delivery import Queue, section_name, strict_symbols

TODAY = date(2026, 11, 30)
SESSION = "2026-11-27"

def report():
    row = dict(id=1, isin="INE002A01018", exchange="NSE", symbol="RELIANCE",
               status="SCREEN_MATCH_ONLY", as_of=SESSION, adjustment_status="ADJUSTED",
               strict_fip_evidence=dict(status="FIP_PRICE_MATCH", adjustment_status="ADJUSTED",
                                        calendar_status="STORED_SESSIONS_MATCHED", as_of=SESSION),
               governance_review=dict(findings=[]), company_venue_context=dict(review_findings=[]))
    return dict(status="JOINT_SCREEN_MATCHES", qualification_eligible=False, matched_count=2,
                items=[row, {**row, "id": 2, "isin": "INE009A01021", "symbol": "INFY"}])

class TradingViewDeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp_path = Path(directory.name)

    def test_gate(self):
        r = report()
        assert strict_symbols(r, TODAY, SESSION) == ["NSE:RELIANCE", "NSE:INFY"]
        assert section_name(TODAY) == "30th November 2026"
        assert section_name(date(2026, 9, 21)) == "21st September 2026"
        with self.assertRaises(ValueError):
            strict_symbols(r, TODAY, "2026-11-26")
        r["items"][1]["isin"] = r["items"][0]["isin"]
        with self.assertRaises(ValueError):
            strict_symbols(r, TODAY, SESSION)
        r = report()
        r["items"][0].pop("governance_review")
        with self.assertRaises(ValueError):
            strict_symbols(r, TODAY, SESSION)

    def test_restart_throttle_and_recovery(self):
        tmp_path = self.tmp_path
        path = tmp_path / "queue.db"
        q = Queue(path)
        assert q.enqueue(report(), TODAY, SESSION) == 2
        assert q.enqueue(report(), TODAY, SESSION) == 2
        calls = []
        def adapter(*args):
            calls.append(args)
            return {"status": "RATE_LIMITED", "retry_after_seconds": 600} if len(calls)==1 else {"status": "PRESENT"}
        assert q.step(None, 1000, TODAY, SESSION, elapsed_clock=lambda: 0) == "ADAPTER_NOT_CONFIGURED"
        assert q.step(adapter, 1000, TODAY, SESSION, elapsed_clock=lambda: 0) == "RATE_LIMITED"
        q = Queue(path)
        assert q.step(adapter, 1599, TODAY, SESSION, elapsed_clock=lambda: 0) == "THROTTLED"
        assert q.step(adapter, 1600, TODAY, SESSION, elapsed_clock=lambda: 0) == "PRESENT"
        assert q.step(adapter, 1659, TODAY, SESSION, elapsed_clock=lambda: 0) == "THROTTLED"
        assert q.step(adapter, 1660, TODAY, SESSION, elapsed_clock=lambda: 0) == "PRESENT"
        assert q.step(adapter, 1720, TODAY, SESSION, elapsed_clock=lambda: 0) == "NO_DUE_WORK"
        assert [r["state"] for r in q.status()] == ["DELIVERED", "DELIVERED"]
        assert calls[0] == calls[1] == ("TV-Suggestion", "30th November 2026", "NSE:RELIANCE")

    def test_snapshot_denial_and_expiry(self):
        tmp_path = self.tmp_path
        q = Queue(tmp_path / "queue.db")
        q.enqueue(report(), TODAY, SESSION)
        r = report()
        r["items"].reverse()
        with self.assertRaises(ValueError):
            q.enqueue(r, TODAY, SESSION)
        assert q.step(lambda *_: {"status": "DENIED"}, 1000, TODAY, SESSION, elapsed_clock=lambda: 0) == "DENIED"
        assert all(r["state"] == "BLOCKED" for r in q.status())
        q2 = Queue(tmp_path / "second.db")
        q2.enqueue(report(), TODAY, SESSION)
        assert q2.step(lambda *_: self.fail("stale delivery"), 2000, date(2026,12,1), "2026-11-30") == "NO_CURRENT_BATCH"
        assert all(r["state"] == "EXPIRED" for r in q2.status())
