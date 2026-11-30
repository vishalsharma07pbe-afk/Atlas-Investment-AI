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

    def test_version_three_income_enum_and_mixed_batches(self):
        income = {**ROW, "kind":"Income", "category":"Review", "incomeCategory":"Salary"}
        self.assertEqual(validate_packet({"schema_version":3,"currency":"INR","entries":[income]})[0]["incomeCategory"], "Salary")
        for invalid in [{**income, "incomeCategory":"employer identity"}, {**ROW, "incomeCategory":"Salary"}]:
            with self.assertRaises(Rejected):
                validate_packet({"schema_version":3,"currency":"INR","entries":[invalid]})
        with tempfile.TemporaryDirectory() as temp:
            source, out = Path(temp)/"source", Path(temp)/"out"
            source.mkdir(mode=0o700); out.mkdir(mode=0o700)
            target = out/"combined.atlas-payments.json"
            for name, payload in [("a",packet([ROW])), ("b",{"schema_version":3,"currency":"INR","entries":[{**income,"id":"00000000-0000-4000-8000-000000000002"}]})]:
                path=source/(name+".atlas-payments.json"); path.write_text(json.dumps(payload)); path.chmod(0o600)
            self.assertTrue(synchronize(source,target))
            merged=json.loads(target.read_text())
            self.assertEqual(merged["schema_version"],3)
            self.assertEqual([e["incomeCategory"] for e in merged["entries"]],[None,"Salary"])
            self.assertFalse(synchronize(source,target))

    def test_version_four_anonymous_evidence(self):
        a = "00000000-0000-4000-8000-000000000010"
        t = "00000000-0000-4000-8000-000000000011"
        row = {**ROW, "category":"Review", "incomeCategory":None, "sourceAlias":a, "transferAlias":t}
        def v4(r):
            return {"schema_version":4,"currency":"INR","entries":[r]}
        self.assertEqual(validate_packet(v4(row))[0], row)
        for bad in [{**row,"sourceAlias":"account123"}, {**row,"sourceAlias":None}, {**row,"transferAlias":a}, {**row,"method":"Credit card UPI"}, {**row,"category":"Food"}, {**row,"receiver":"private"}]:
            with self.assertRaises(Rejected):
                validate_packet(v4(bad))

    def test_large_collection_merges_without_dropping_events(self):
        with tempfile.TemporaryDirectory() as temp:
            source, out = Path(temp)/"source", Path(temp)/"out"
            source.mkdir(mode=0o700); out.mkdir(mode=0o700)
            target = out/"combined.atlas-payments.json"
            rows = [{**ROW, "id":f"00000000-0000-4000-8000-{i:012d}"} for i in range(1,1002)]
            for n, chunk in enumerate([rows[:1000],rows[1000:]]):
                path=source/(str(n)+".atlas-payments.json");path.write_text(json.dumps(packet(chunk)));path.chmod(0o600)
            self.assertTrue(synchronize(source,target))
            merged=json.loads(target.read_text())
            self.assertEqual(merged["schema_version"],5)
            self.assertEqual(len(merged["entries"]),1001)
            self.assertFalse(synchronize(source,target))

    def test_v6_explicit_relations(self):
        row = {**ROW, "kind":"Unclassified credit", "method":"Credit card", "category":"Review", "incomeCategory":None, "sourceAlias":"00000000-0000-4000-8000-000000000010", "transferAlias":"00000000-0000-4000-8000-000000000011", "relation":"Card repayment"}
        def v6(r): return {"schema_version":6,"currency":"INR","entries":[r]}
        self.assertEqual(validate_packet(v6(row)), [row])
        for bad in [{**row,"relation":None},{**row,"relation":"Fee transfer"},{**row,"relation":"private reference"},{**row,"transferAlias":None},{**row,"kind":"Expense"}]:
            with self.assertRaises(Rejected): validate_packet(v6(bad))
