import unittest,json,sqlite3,tempfile
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from app import nse_corporate_actions as a

ISIN="INE002A01018"
def payload(subject="Face Value Split (Sub-Division) - From Rs10/- Per Share To Rs 5/- Per Share",day="07-Dec-2026"):
    return json.dumps([{"isin":ISIN,"symbol":"TEST","series":"EQ","subject":subject,"exDate":day}]).encode()

class OfficialActionTests(unittest.TestCase):
    def test_exact_ratio_and_unknown_convention(self):
        self.assertEqual(a.classify("Face Value Split (Sub-Division) - From Rs10/- Per Share To Rs 5/- Per Share"),("SPLIT","2"))
        self.assertEqual(a.classify("Bonus 1:1"),("BONUS","2"))
        self.assertEqual(a.classify("Bonus 2:3"),("BONUS",None))
        self.assertEqual(a.classify("Rights 1:15 @ Premium Rs 1247"),("RIGHTS",None))
        self.assertEqual(a.classify("Demerger"),("OTHER",None))

    def test_wrong_period_and_identity_rejected(self):
        first,last=date(2026,12,1),date(2026,12,9)
        self.assertEqual(a.parse(payload(),first,last),[(ISIN,"2026-12-07","SPLIT",{"multiplier_exact":"2"})])
        for raw in (payload(day="07-Nov-2026"),payload().replace(ISIN.encode(),b"INVALID"),b"{}"):
            with self.assertRaises(ValueError):a.parse(raw,first,last)

    def test_durable_backfill_and_revocation(self):
        now=datetime(2026,12,9,6,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            def connect():return sqlite3.connect(Path(folder)/"actions.db")
            with patch.object(a,"permitted",return_value=True):
                self.assertTrue(a.refresh(connect,now,lambda *args:payload()))
                self.assertFalse(a.refresh(connect,now+timedelta(minutes=1),lambda *args:self.fail("paced")))
                self.assertEqual(a.current(connect,{ISIN},now)[ISIN][0]["multiplier_exact"],"2")
                self.assertEqual(a.current(connect,{ISIN},now-timedelta(seconds=1)),{})
                self.assertTrue(a.refresh(connect,now+timedelta(minutes=15),lambda first,last: b"[]"))
                with connect() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM nse_corporate_action_windows").fetchone()[0],2)
            with patch.object(a,"permitted",return_value=False):
                self.assertEqual(a.current(lambda:self.fail("revoked"),{ISIN},now),{})
