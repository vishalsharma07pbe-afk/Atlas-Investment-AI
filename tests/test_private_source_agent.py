import json
from pathlib import Path
import tempfile
import unittest

from scripts.private_source_agent import agent_configuration, run_once
from scripts.private_sanitized_source import Rejected


class TestPrivateSourceAgent(unittest.TestCase):
    def test_schedule_is_local_and_health_is_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            source, output, work = [home / name for name in ("source", "out", "work")]
            for path in (source, output, work):
                path.mkdir(mode=0o700)
            target = output / "combined.atlas-payments.json"
            health = work / "status.json"
            config = agent_configuration(Path("/usr/bin/python3"), work / "private_source_agent.py",
                                         source, target, health, 60)
            self.assertTrue(config["RunAtLoad"])
            self.assertEqual(config["StartInterval"], 60)
            self.assertIn("--confirm-presanitized", config["ProgramArguments"])
            self.assertEqual(config["StandardOutPath"], "/dev/null")
            row = {"id":"00000000-0000-4000-8000-000000000001","date":"2025-01-01",
                   "paise":12345,"kind":"Expense","method":"UPI","category":"Food",
                   "source":"Sanitized statement","status":"Confirmed","confidence":"Reported"}
            batch = source / "first.atlas-payments.json"
            batch.write_text(json.dumps({"schema_version":2,"currency":"INR","entries":[row]}))
            batch.chmod(0o600)
            self.assertEqual(run_once(source, target, health), 0)
            self.assertEqual(json.loads(health.read_text())["state"], "UPDATED")
            self.assertEqual(run_once(source, target, health), 0)
            self.assertEqual(json.loads(health.read_text())["state"], "UNCHANGED")
            prior = target.read_bytes()
            batch.write_text(json.dumps({"schema_version":2,"currency":"INR","entries":[{**row,"sender":"private"}]}))
            self.assertEqual(run_once(source, target, health), 1)
            self.assertEqual(target.read_bytes(), prior)
            text = health.read_text()
            self.assertEqual(json.loads(text)["state"], "REJECTED_OR_UNAVAILABLE")
            self.assertNotIn("12345", text)
            self.assertNotIn("sender", text)
            self.assertNotIn(str(source), text)
            self.assertEqual(health.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(Rejected):
                agent_configuration(Path("/usr/bin/python3"), work/"worker.py", source, target, health, 1)
            with self.assertRaises(Rejected):
                agent_configuration(Path("/usr/bin/python3"), work/"worker.py", source, target, output/"status.json", 60)
