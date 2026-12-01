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

    def test_sandbox_configuration_is_scoped_and_rejects_overlapping_paths(self):
        from scripts.private_source_sandbox import profile, SANDBOX
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source, output, work = [root / n for n in ("source","output","work")]
            for p in (source,output,work):p.mkdir(mode=0o700)
            python=Path("/usr/bin/python3")
            sb=work/"worker.sb"
            text=profile(python,source,output,work,runtime=[Path("/usr")])
            self.assertIn("(deny network*)",text)
            self.assertIn("(deny default)",text)
            self.assertNotIn("(allow default)",text)
            mapping=next(line for line in text.splitlines() if line.startswith("(allow file-map-executable "))
            self.assertNotIn(str(source.resolve()),mapping)
            self.assertNotIn(str(output.resolve()),mapping)
            self.assertNotIn(str(work.resolve()),mapping)
            self.assertIn('(subpath "/usr/lib")',mapping)
            self.assertNotIn("(allow network",text)
            self.assertIn(str(source.resolve()),text)
            self.assertIn(str(output.resolve()),text)
            config=agent_configuration(python,work/"worker.py",source,output/"combined.atlas-payments.json",work/"status.json",60,sandbox_profile=sb)
            self.assertEqual(config["ProgramArguments"][:3],[str(SANDBOX),"-f",str(sb)])
            with self.assertRaises(ValueError):profile(python,source,source,work,runtime=[Path("/usr")])
            with self.assertRaises(ValueError):profile(python,Path.home(),output,work,runtime=[Path("/usr")])

    def test_framework_launcher_resolves_only_known_runtime_executable(self):
        from scripts.private_source_sandbox import worker_python, profile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            prefix = root / "Python.framework" / "Versions" / "3.12"
            launcher = prefix / "bin" / "python3.12"
            launcher.parent.mkdir(parents=True)
            launcher.write_text("synthetic")
            launcher.chmod(0o700)
            actual = prefix / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python"
            actual.parent.mkdir(parents=True)
            actual.write_text("synthetic")
            actual.chmod(0o700)
            self.assertEqual(worker_python(launcher, prefix, "darwin"), actual)
            self.assertEqual(worker_python(launcher, prefix, "linux"), launcher)
            outside = root / "outside"
            outside.write_text("synthetic")
            outside.chmod(0o700)
            self.assertEqual(worker_python(outside, prefix, "darwin"), outside)
            source, output, work = [root / n for n in ("source", "output", "work")]
            for p in (source, output, work): p.mkdir(mode=0o700)
            rule = profile(actual, source, output, work, runtime=[prefix])
            self.assertIn('(allow process-exec (literal "' + str(actual) + '"))', rule)
            self.assertNotIn('(allow process-exec (subpath', rule)
            self.assertIn('(deny network*)', rule)
            actual.unlink()
            actual.symlink_to(outside)
            self.assertEqual(worker_python(launcher, prefix, "darwin"), launcher)
