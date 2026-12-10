import unittest
from datetime import date,timedelta
from math import exp
from app import finsight_research as f
from app import shareholding_research as s

class FinSightTests(unittest.TestCase):
    def test_bounded_and_invalid_inputs(self):
        self.assertEqual(f.describe([])["status"],"WITHHELD")
        self.assertFalse(f.describe([{"close":float("nan"),"volume":10}]*253)["qualified"])

    def test_history_no_qualification_and_suppression(self):
        price=100.
        rows=[]
        for i in range(300):
            price*=exp(.001 if i%2 else -.001)
            rows.append({"close":price,"volume":100,"trade_date":(date(2025,1,1)+timedelta(days=i)).isoformat()})
        result=f.describe(rows)
        self.assertEqual(result["status"],"HISTORICAL_OBSERVATIONS")
        self.assertEqual(result["prediction"]["status"],"SUPPRESSED")
        self.assertFalse(result["qualified"])
        self.assertEqual(result,f.describe(rows))

    def test_regime_requires_training_and_constant_features_withheld(self):
        current=(0.,0.,0.,1.,0.)
        self.assertIsNone(f._fit_predict([(current,1)]*100,current))
        self.assertIsNone(f._fit_predict([((0.,0.,.01,1.,.06),2)]*100,current))

    def test_headline_dedup_not_corroboration(self):
        isin="INE002A01018"
        news={"isin":isin,"articles":[{"id":"a","headline":"Auditor resigns!","topics":["MANAGEMENT"]},
              {"id":"b","headline":"AUDITOR resigns","topics":["MANAGEMENT"]}]}
        out=f.company_context(isin,[],news,{},{"reviews":[{"provider":"OLLAMA"}]},set())
        self.assertEqual(len(out["news_clusters"]),1)
        self.assertEqual(out["news_clusters"][0]["article_ids"],["a","b"])
        self.assertEqual(out["status"],"INCOMPLETE_EVIDENCE")
        self.assertFalse(out["qualified"])
        self.assertEqual(f.company_context("OTHER",[],news,{},None,set())["news_clusters"],[])

    def test_contiguous_ownership(self):
        labels=["Sep 2026","Jun 2026","Mar 2026","Dec 2025","Sep 2025"]
        series=[[48,49,50,51,52],[20,19,18,17,16],[11]*5,[10]*5,[11]*5]
        report={"sections":{"shareholding":{"status":"AVAILABLE","data":[
            {"name":k,"history":[{"period":p,"value":v} for p,v in zip(labels,values)]}
            for k,values in zip(s.CATEGORIES,series)]}}}
        out=s.summarize(report,date(2026,11,25))["historical_velocity"]
        self.assertEqual(out["status"],"FOUR_QUARTER_VELOCITY")
        self.assertEqual(out["categories"][0]["rolling_four_quarter_change_pp"],-4)
        self.assertIsNone(out["categories"][0]["latest_acceleration_z"])
        report["sections"]["shareholding"]["data"][0]["history"].pop(2)
        self.assertEqual(s.summarize(report,date(2026,11,25))["historical_velocity"]["status"],"INSUFFICIENT_CONTIGUOUS_QUARTERS")
