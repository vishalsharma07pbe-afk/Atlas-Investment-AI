import tempfile, sqlite3, unittest
from pathlib import Path
from datetime import date, datetime, timezone, timedelta
from unittest.mock import patch
from app import nse_listing_dates as n

class ListingDatesTest(unittest.TestCase):
    def test_exact_match_without_inventing_historical_membership(self):
        raw=b"SYMBOL, SERIES, DATE OF LISTING, ISIN NUMBER\nTEST,EQ,10-OCT-2010,INE002A01018\n"
        today=date(2026,11,29)
        data=n.parse(raw,today)
        identity={"id":1,"exchange":"NSE","symbol":"TEST","isin":"INE002A01018","series":"EQ",
                  "instrument_type":"EQUITY","active":True,"listing_status":"ACTIVE","listed_on":None,"delisted_on":None}
        audit={"status":"LISTING_EVIDENCE_UNAVAILABLE","historical_universe_verified":False}
        capture={"items":data,"source":n.URL,"source_sha256":"a"*64,"retrieved_at":"2026-11-29T00:00:00+00:00"}
        result=n.corroborate(audit,identity,identity,{"first_date":"2025-01-01"},today,capture)
        self.assertEqual(result["status"],"OFFICIAL_NSE_LISTING_DATE_CONSISTENT")
        self.assertFalse(result["historical_universe_verified"])
        self.assertEqual(n.corroborate(audit,identity,identity,{"first_date":"2009-01-01"},today,capture)["status"],"LISTING_CONTEXT_CONTRADICTION")
        other={**identity,"symbol":"OTHER"}
        self.assertEqual(n.corroborate(audit,other,other,{"first_date":"2025-01-01"},today,capture),audit)
        with self.assertRaises(ValueError):n.parse(raw+raw.splitlines()[1]+b"\n",today)

    def test_capture_respects_permission_and_failure_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"test.sqlite")
            now=datetime(2026,11,29,tzinfo=timezone.utc)
            with patch.object(n,"permitted",return_value=False),patch.object(n,"download") as fetch:
                self.assertFalse(n.refresh(connect,now,fetch))
                fetch.assert_not_called()
            with patch.object(n,"permitted",return_value=True):
                fetch=lambda:b"not a CSV"
                self.assertFalse(n.refresh(connect,now,fetch))
                with patch.object(n,"download") as later:
                    self.assertFalse(n.refresh(connect,now+timedelta(minutes=1),later))
                    later.assert_not_called()
                self.assertEqual(n.read(connect,now),{})
