from datetime import date
import unittest
from app.private_research_pack import project

class PrivateResearchPackTests(unittest.TestCase):
    def test_missing_or_watch_evidence_is_never_promoted(self):
        today=date(2026,11,30)
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":str(today),"sections":[{"section":"LARGE_CAP","status":"READY","result":{"category":"LARGE_CAP","recommendation_status":"QUALIFIED_RESEARCH_AVAILABLE","filters":{"horizon_months":60,"risk_tolerance":"MODERATE"},"top_performers":[{"fund":{"identifier":"123","name":"Incomplete fund"},"rank":1,"score":99}]}}]}
        self.assertEqual(project(snapshot,today)["funds"],[])
        self.assertEqual(project(snapshot,today)["stockStatus"],"WITHHELD_FINAL_VALIDATION")
        self.assertEqual(project({"enabled":False},today)["funds"],[])
