import datetime as dt
import tempfile
import unittest
from pathlib import Path
from scripts.finance_message_publisher import collect, Rejected
from scripts.finance_observation_spool import ObservationSpool
DAY = dt.date(2026, 11, 30)
KEY = bytes(range(32))
RULE = {"sender": "test@example.test", "template": "INR {amount} debited on {date}.", "direction": "debit", "method": "UPI"}
MESSAGE = {"id": "synthetic-event", "sender": RULE["sender"], "subject": "Test payment", "body": "INR 150.25 debited on 2026-11-29."}

class ObservationSpoolTest(unittest.TestCase):
    def packet(self, rows):
        return collect({"sms": {"rules": [RULE]}}, KEY, {}, rows, today=DAY)

    def test_failed_publication_restart_and_empty_scan_retain_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool = ObservationSpool(tmp, KEY, "a"*64)
            def failed(packet):
                raise RuntimeError("network")
            with self.assertRaises(RuntimeError):
                spool.retain_and_publish(self.packet([MESSAGE]), failed, DAY)
            self.assertNotIn(b"15025", Path(tmp, "observations.enc").read_bytes())
            restarted = ObservationSpool(tmp, KEY, "a"*64)
            seen = []
            restarted.retain_and_publish(self.packet([]), seen.append, DAY)
            self.assertEqual(len(seen[0]["entries"]), 1)
            new = {**MESSAGE, "id": "synthetic-second"}
            restarted.retain_and_publish(self.packet([new]), seen.append, DAY)
            self.assertEqual(len(seen[-1]["entries"]), 2)
            restarted.retain_and_publish(self.packet([MESSAGE]), seen.append, DAY)
            self.assertEqual(len(seen[-1]["entries"]), 2)
            with self.assertRaises(Rejected):
                ObservationSpool(tmp, KEY, "b"*64).load(DAY)
            original = Path(tmp, "observations.enc").read_bytes()
            changed = {**MESSAGE, "body": "INR 151 debited on 2026-11-29."}
            with self.assertRaises(Rejected):
                restarted.retain_and_publish(self.packet([changed]), seen.append, DAY)
            self.assertEqual(original, Path(tmp, "observations.enc").read_bytes())
            Path(tmp, "observations.enc").write_bytes(original[:-1])
            with self.assertRaises(Rejected):
                restarted.retain_and_publish(self.packet([new]), seen.append, DAY)
            self.assertEqual(original[:-1], Path(tmp, "observations.enc").read_bytes())

if __name__ == "__main__":
    unittest.main()
