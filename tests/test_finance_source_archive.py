import datetime as dt
import tempfile
import unittest
from pathlib import Path

from scripts.finance_message_publisher import collect, Rejected
from scripts.finance_observation_spool import ObservationSpool
from scripts.finance_source_archive import make_backup, verify_backup, restore_backup
from scripts.finance_source_sync import SourceSync, DAY

KEY=bytes(range(32))
DATE=dt.date(2026,11,30)
START=1794000000
RULE={"sender":"synthetic@example.test","template":"INR {amount} debited on {date}.","direction":"debit","method":"UPI"}
CONFIG={"gmail":{"folder":"Label_42","rules":[RULE]}}
MESSAGE={"id":"synthetic-private-id","sender":RULE["sender"],"subject":"Synthetic","body":"INR 150.25 debited on 2026-11-29."}

class ArchiveTests(unittest.TestCase):
    def test_recover_exact_observations_and_checkpoint_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            spool=ObservationSpool(root/"source",KEY,"a"*64)
            backups=root/"backups";backups.mkdir(mode=0o700)
            runner=SourceSync(spool,CONFIG,START,START+DAY,namespace="gmail")
            packet=collect({"sms":{"rules":[RULE]}},KEY,{},[MESSAGE],today=DATE)
            runner.cycle(START+DAY,lambda *_:packet,lambda _:None,DATE)
            (spool.directory/"gmail.grant.enc").write_bytes(b"synthetic-private-token")
            bundle=backups/"recovery.enc"
            self.assertEqual(make_backup(spool,bundle,DATE),{"observations":1,"checkpoints":1})
            self.assertEqual(bundle.stat().st_mode&0o077,0)
            for marker in [b"15025",b"Label_42",b"synthetic-private-token",b"synthetic-private-id"]:
                self.assertNotIn(marker,bundle.read_bytes())
            original=bundle.read_bytes()
            with self.assertRaises(FileExistsError):make_backup(spool,bundle,DATE)
            self.assertEqual(original,bundle.read_bytes())
            restored=root/"restored"
            self.assertEqual(restore_backup(spool,bundle,restored,DATE),{"files":2})
            self.assertFalse((restored/"gmail.grant.enc").exists())
            copy=ObservationSpool(restored,KEY,"a"*64)
            recovered=SourceSync(copy,CONFIG,START,START+DAY,namespace="gmail")
            self.assertEqual(copy.load(DATE),spool.load(DATE))
            self.assertEqual(recovered.load(),runner.load())
            with self.assertRaises(FileExistsError):restore_backup(spool,bundle,restored,DATE)
            self.assertEqual(copy.load(DATE),spool.load(DATE))
            wrong=ObservationSpool(root/"wrong",KEY,"b"*64)
            with self.assertRaises(Rejected):verify_backup(wrong,bundle,DATE)
            wrong_key=ObservationSpool(root/"wrong-key",b"x"*32,"a"*64)
            with self.assertRaises(Rejected):verify_backup(wrong_key,bundle,DATE)
            bundle.write_bytes(original[:-1]+bytes([original[-1]^1]))
            with self.assertRaises(Rejected):restore_backup(spool,bundle,root/"bad",DATE)
            self.assertFalse((root/"bad").exists())
            self.assertEqual(copy.load(DATE),spool.load(DATE))

if __name__=="__main__":unittest.main()
