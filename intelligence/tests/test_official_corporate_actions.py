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

    def test_explicit_terms_are_not_adjustment_approval(self):
        bonus=a.terms("Bonus 1:1")
        self.assertEqual((bonus["post_shares"],bonus["pre_shares"]),(2,1))
        split=a.terms("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share")
        self.assertEqual((split["post_shares"],split["pre_shares"]),(5,1))
        self.assertEqual(a.terms("Interim Dividend - Rs 1.25 Per Share")["gross_cash_per_share"],"1.25")
        for text in ("Bonus 1:0","Bonus 0:1","AGM/Dividend- 6%","Bonus 1:1 and Interim Dividend"):
            self.assertEqual(a.terms(text)["status"],"UNPARSED_OR_AMBIGUOUS_TERMS")
        for text,kind in (("Demerger 1:1","DEMERGER"),("Rights 1:4","RIGHTS"),
                          ("Buy Back","BUYBACK"),("Proposed Bonus 1:1","CONDITIONAL_OR_REVISED")):
            self.assertIn(kind,a.terms(text)["reported_complex_kinds"])

    def test_term_receipts_distinguish_conflicting_notices_and_revoked_access(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(a,"permitted",return_value=True):
            connect=lambda:sqlite3.connect(Path(tmp)/"terms.db")
            single={**ROW,"subject":"Bonus 1:1","recDate":"08-Dec-2026"}
            self.assertTrue(a.refresh(connect,NOW,loader=lambda *_:json.dumps([single,single]).encode()))
            group=a.term_candidates(connect,[ISIN],NOW)[ISIN][0]
            self.assertEqual(group["status"],"EXPLICIT_REPORTED_TERMS")
            self.assertEqual(len(group["notices"]),1)
            self.assertEqual(group["notices"][0]["record_date"],"2026-12-08")
            self.assertFalse(group["adjustment_eligible"])
            self.assertFalse(group["settlement_verified"])
            self.assertEqual(a.diagnostics(connect,NOW)["reported_terms_counts"],{"EXPLICIT_REPORTED_TERMS":1})
            from datetime import timedelta
            later=NOW+timedelta(days=2)
            changed={**single,"subject":"Bonus 2:1"}
            # Make the previously captured current-year window due without
            # introducing a second market-wide source request in the fixture.
            with connect() as db:
                db.execute("UPDATE official_action_windows SET attempted=0,due=0")
            # Other years are preferred by the scheduler when all are due;
            # mark them processed to isolate this revision test.
            with connect() as db:
                for start,end in a.windows(later.date()):
                    if start.year!=later.year:
                        db.execute("INSERT OR REPLACE INTO official_action_windows(start_day,end_day,attempted,due,status) VALUES(?,?,0,?,'AVAILABLE')",
                                   (start.isoformat(),end.isoformat(),later.timestamp()+86400))
            self.assertTrue(a.refresh(connect,later,loader=lambda *_:json.dumps([single,changed]).encode()))
            group=a.term_candidates(connect,[ISIN],later)[ISIN][0]
            self.assertEqual(group["status"],"MULTIPLE_NOTICES_REVIEW_REQUIRED")
            self.assertEqual(len(group["notices"]),2)
            self.assertFalse(group["adjustment_eligible"])
            with patch.object(a,"permitted",return_value=False):
                self.assertEqual(a.term_candidates(connect,[ISIN],later),{})

    def test_current_ex_date_not_delayed_until_next_calendar_day(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(a,"permitted",return_value=True):
            connect=lambda:sqlite3.connect(Path(tmp)/"today.db")
            row={**ROW,"exDate":"09-Dec-2026","subject":"Bonus 1:1"}
            self.assertTrue(a.refresh(connect,NOW,loader=lambda start,end:
                                      json.dumps([row]).encode()))
            self.assertEqual(a.events(connect,[ISIN],NOW)[ISIN],
                             [{"date":"2026-12-09","action_type":"BONUS"}])
            self.assertEqual(a.windows(NOW.date())[-1][1],NOW.date())

    def test_positive_action_sample_does_not_imply_full_requested_history(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(a,"permitted",return_value=True):
            connect=lambda:sqlite3.connect(Path(tmp)/"coverage.db")
            self.assertTrue(a.refresh(connect,NOW,loader=lambda *_:json.dumps([ROW]).encode()))
            report=a.diagnostics(connect,NOW)
            self.assertEqual(report["successful_exact_windows"],1)
            self.assertGreater(report["expected_windows"],1)
            self.assertFalse(report["qualified"])
