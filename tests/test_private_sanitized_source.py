import json
import os
from pathlib import Path
import tempfile
import unittest

from scripts.private_sanitized_source import Rejected, synchronize, validate_packet

ROW = {"id":"00000000-0000-4000-8000-000000000001", "date":"2025-01-01",
       "paise":12345, "kind":"Expense", "method":"UPI", "category":"Food",
       "source":"Sanitized payment notice", "status":"Pending", "confidence":"Reported"}


def packet(rows):
    return {"schema_version":2,"currency":"INR","entries":rows}


class TestStrictSource(unittest.TestCase):
    def test_restart_idempotency_lifecycle_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            source, out = Path(temp)/"source", Path(temp)/"out"
            source.mkdir(mode=0o700)
            out.mkdir(mode=0o700)
            first = source/"a.atlas-payments.json"
            target = out/"combined.atlas-payments.json"
            def write(path, value):
                path.write_text(json.dumps(value))
                path.chmod(0o600)
            write(first, packet([ROW]))
            self.assertTrue(synchronize(source, target))
            self.assertFalse(synchronize(source, target))
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            second = source/"b.atlas-payments.json"
            write(second, packet([{**ROW, "status":"Confirmed"}]))
            self.assertTrue(synchronize(source, target))
            self.assertEqual(json.loads(target.read_text())["entries"][0]["status"], "Confirmed")
            self.assertFalse(synchronize(source, target))
            old = target.read_bytes()
            write(second, packet([{**ROW, "sender":"not permitted"}]))
            with self.assertRaises(Rejected):
                synchronize(source, target)
            self.assertEqual(target.read_bytes(), old)
            second.unlink()
            os.symlink(first, second)
            with self.assertRaises(OSError):
                synchronize(source, target)
            self.assertEqual(target.read_bytes(), old)

    def test_exact_schema_and_payment_types(self):
        for row in [{**ROW,"paise":True},{**ROW,"date":"2025-02-30"},
                    {**ROW,"method":"Credit card","kind":"Income"},{**ROW,"source":"raw email"}]:
            with self.assertRaises(Rejected):
                validate_packet(packet([row]))
