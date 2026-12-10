import sqlite3,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from app import official_bse_actions as actions, trusted_publisher_recovery as publisher, automatic_company_evidence as company

NOW=datetime(2026,12,10,6,tzinfo=timezone.utc)
ISIN="INE002A01018"
OTHER="INE009A01021"
RAW=b"Security Code,ISIN,Ex Date,Purpose\n500325,INE002A01018,08-Dec-2026,Bonus 1:1\n"
GRANT={"publisher":"BSE","objective":"CORPORATE_ACTION","identity":ISIN,
       "url":"https://www.bseindia.com/synthetic-test-export.csv","kind":"DOCUMENT",
       "valid_until":"2027-01-01T00:00:00Z"}

class BseActionEvidenceTests(unittest.TestCase):
    def test_exact_dated_identity_and_no_qualification(self):
        result=actions.parse(RAW,ISIN,NOW.date())
        event=result["events"][0]
        self.assertEqual(result["isin"],ISIN)
        self.assertEqual(event["security_code"],"500325")
        self.assertEqual(event["action_types"],["BONUS"])
        self.assertFalse(event["adjustment_eligible"])
        self.assertFalse(result["coverage_verified"])
        for invalid in (RAW.replace(b"ISIN",b"Company"),RAW.replace(b"INE002A01018",b"INE002A01019"),
                        RAW+b"500325,INE009A01021,08-Dec-2026,Dividend\n",
                        RAW+b"500326,INE002A01018,08-Dec-2026,Dividend\n"):
            with self.assertRaises(ValueError):actions.parse(invalid,ISIN,NOW.date())
        with self.assertRaises(ValueError):actions.parse(RAW,OTHER,NOW.date())

    def test_authorized_receipt_survives_failed_layout_and_is_revocable(self):
        with TemporaryDirectory() as tmp,patch.object(publisher,"manifest",return_value=[GRANT]):
            connect=lambda:sqlite3.connect(Path(tmp)/"bse.db")
            report={"stocks":[],"funds":[]}
            self.assertTrue(publisher.refresh(report,connect,NOW,loader=lambda *_:RAW))
            expected={ISIN:[{"date":"2026-12-08","action_type":"BONUS"}]}
            self.assertEqual(actions.events(connect,[ISIN,OTHER],NOW),expected)
            self.assertEqual(publisher.current(connect,NOW)["objective_coverage"]["CORPORATE_ACTION"]["fresh_typed"],1)
            later=NOW+timedelta(hours=13)
            self.assertTrue(publisher.refresh(report,connect,later,loader=lambda *_:b"Security Code,Ex Date,Purpose\n500325,08-Dec-2026,Bonus\n"))
            self.assertEqual(actions.events(connect,[ISIN],later),expected)
            with patch.object(company,"permitted",return_value=False):
                self.assertEqual(company.cached_action_events(connect,[ISIN],later),expected)
            with patch.object(publisher,"manifest",return_value=[]):
                self.assertEqual(actions.events(connect,[ISIN],later),{})
