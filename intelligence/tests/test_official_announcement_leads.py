import csv
import io
import unittest
from datetime import datetime,timezone
from app import official_announcement_leads as a

ISIN="INE002A01018"
NOW=datetime(2026,12,10,10,tzinfo=timezone.utc)
def payload(ident=True,day="10-Dec-2026 11:00:00"):
    buffer=io.StringIO()
    writer=csv.writer(buffer)
    columns=["SYMBOL","COMPANY NAME","SUBJECT","DETAILS","ATTACHMENT","XBRL","BROADCAST DATE/TIME"]
    values=["RELIANCE","Reliance Industries","Auditor resignation","unverified","https://nsearchives.nseindia.com/a.pdf","-",day]
    writer.writerow(columns+(["ISIN"] if ident else []))
    writer.writerow(values+([ISIN] if ident else []))
    return buffer.getvalue().encode()

class AnnouncementTests(unittest.TestCase):
    def test_exact_and_symbol_only(self):
        out=a.parse(payload(),ISIN,NOW)
        self.assertEqual(out["events"][0]["topics"],["AUDITOR"])
        self.assertFalse(out["qualified"])
        self.assertEqual(a.parse(payload(),"INE467B01029",NOW)["events"],[])
        out=a.parse(payload(False),ISIN,NOW)
        self.assertEqual(out["events"],[])
        self.assertEqual(out["unattributed_row_count"],1)

    def test_future_and_unknown_schema(self):
        with self.assertRaises(ValueError):a.parse(payload(day="11-Dec-2026 11:00:00"),ISIN,NOW)
        with self.assertRaises(ValueError):a.parse(b"symbol,subject\nABC,auditor",ISIN,NOW)

    def test_stale_is_not_current(self):
        self.assertEqual(a.parse(payload(day="01-Oct-2026 11:00:00"),ISIN,NOW)["events"],[])
