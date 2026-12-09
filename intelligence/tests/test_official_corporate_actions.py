import json,sqlite3,tempfile,unittest
from datetime import datetime,date,timezone
from pathlib import Path
from unittest.mock import patch
from app import official_corporate_actions as a

NOW=datetime(2026,12,9,tzinfo=timezone.utc)
ISIN="INE002A01018"
ROW={"isin":ISIN,"series":"EQ","symbol":"RELIANCE","exDate":"08-Dec-2026","subject":"Bonus 1:1 and Interim Dividend"}

class OfficialCorporateActionTests(unittest.TestCase):
    def test_exact_identity_dates_and_positive_types(self):
        self.assertEqual(a.parse(json.dumps([ROW,ROW]).encode(),date(2026,1,1),date(2026,12,8)),
                         [(ISIN,"2026-12-08","BONUS"),(ISIN,"2026-12-08","DIVIDEND")])
        for change in ({"isin":"INE002A01019"},{"exDate":"09-Dec-2026"},{"subject":None}):
            with self.assertRaises(ValueError):
                a.parse(json.dumps([{**ROW,**change}]).encode(),date(2026,1,1),date(2026,12,8))
    def test_independent_persistent_observations_and_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(a,"permitted",return_value=True):
            connect=lambda:sqlite3.connect(Path(tmp)/"actions.db")
            self.assertTrue(a.refresh(connect,NOW,loader=lambda *_:json.dumps([ROW]).encode()))
            self.assertEqual(len(a.events(connect,[ISIN],NOW)[ISIN]),2)
            self.assertFalse(a.refresh(connect,NOW,loader=lambda *_:self.fail("cooldown ignored")))
            with patch.object(a,"permitted",return_value=False):
                self.assertEqual(a.events(connect,[ISIN],NOW),{})
