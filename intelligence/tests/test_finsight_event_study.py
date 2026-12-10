import unittest
from datetime import datetime,date,timedelta,timezone
import sqlite3
from app import finsight_event_study as s, finsight_material_review as m,shareholding_research as o
ISIN="INE009A01021"
NOW=datetime(2026,12,10,10,tzinfo=timezone.utc)
class EventStudyTests(unittest.TestCase):
    def test_first_observation_not_quarter_end(self):
        rows=[{"trade_date":(date(2026,10,1)+timedelta(days=i)).isoformat(),"close":100+i} for i in range(60)]
        stamp=datetime(2026,10,10,10,tzinfo=timezone.utc)
        out=s.forward(rows,stamp,20)
        self.assertEqual(out["first_date"],"2026-10-11")
        self.assertEqual(out["last_date"],"2026-10-31")
        self.assertIsNone(s.forward(rows,datetime(2026,11,20,10,tzinfo=timezone.utc),20))
    def test_capture_only_latest_reconciled_quarter(self):
        db=sqlite3.connect(":memory:")
        shares=[{"name":k,"history":[{"period":"Sep 2026","value":20},{"period":"Jun 2026","value":20}]} for k in o.CATEGORIES]
        r={"isin":ISIN,"sections":{"shareholding":{"status":"AVAILABLE","data":shares,"source":{"provider":"UPSTOX","retrieved_at":NOW.isoformat()}}}}
        self.assertTrue(s.retain(db,r,ISIN,NOW));self.assertTrue(s.retain(db,r,ISIN,NOW))
        self.assertEqual(db.execute("SELECT period,first_observed FROM finsight_ownership_vintages").fetchall(),[("2026-09-30",NOW.isoformat())])
    def test_material_topics_not_sentiment(self):
        a={"events":[{"isin":ISIN,"published_at":NOW.isoformat(),"topics":["AUDITOR"],"source_url":"https://example.org/a","attachment":None}]}
        out=m.assess(ISIN,a,{},None,NOW)
        self.assertEqual(out["status"],"REVIEW_REQUIRED")
        self.assertEqual(out["sentiment_status"],"NOT_INDEPENDENTLY_ESTABLISHED")
        self.assertFalse(out["qualified"])
        self.assertEqual(m.assess("INE002A01018",a,{},None,NOW)["review_codes"],[])
