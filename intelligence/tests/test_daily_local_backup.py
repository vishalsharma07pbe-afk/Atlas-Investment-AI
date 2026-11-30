from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve().parents[2]/"scripts"/"daily-local-backup.py"
spec = importlib.util.spec_from_file_location("daily_local_backup", SCRIPT)
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)
NOW = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)

class DailyLocalBackupTests(unittest.TestCase):
    def test_verified_once_per_day(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            verify = Mock(return_value={"status":"VERIFIED"})
            def create(path):
                out = path/"20261130T060000Z"
                out.mkdir()
                (out/"MANIFEST.txt").write_text("ATLAS local backup\n")
                return 0
            runner = Mock(side_effect=create)
            self.assertEqual(backup.run_daily(root,NOW,verify,runner),"DAILY_BACKUP_VERIFIED")
            self.assertEqual(backup.run_daily(root,NOW,verify,runner),"DAILY_BACKUP_VERIFIED")
            runner.assert_called_once()
    def test_invalid_backup_not_success(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            self.assertEqual(backup.run_daily(root,NOW,Mock(),Mock(return_value=0)),"BACKUP_NOT_VERIFIED")
            self.assertEqual(backup.run_daily(root,NOW,Mock(),Mock(return_value=1)),"BACKUP_FAILED")
    def test_shared_directory_rejected(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            root.chmod(0o755)
            with self.assertRaises(ValueError):
                backup.run_daily(root,NOW,Mock(),Mock())
