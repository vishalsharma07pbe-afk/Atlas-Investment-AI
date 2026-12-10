import unittest
from datetime import date,timedelta
from math import exp
from random import Random
from app import reviewed_joint_forecast as j

class JointForecastTest(unittest.TestCase):
    def data(self):
        rng=Random(61);pe=3;eps=10;prices=[];earnings=[]
        for i in range(100):
            pe=3+.7*(pe-3)+rng.gauss(0,.08)
            if i%3==0:eps*=exp(.02+rng.gauss(0,.015))
            earnings.append(eps);prices.append(eps*exp(pe))
        return prices,earnings
    def test_joint_fit_and_reproducibility(self):
        p,e=self.data();model=j.fit_joint(p,e)
        self.assertIsNotNone(model)
        a=j.distributions(model,12,12,128)
        self.assertEqual(a,j.distributions(model,12,12,128))
        self.assertEqual(len(a["EQUAL_WEIGHT_MIXTURE"]),256)
        self.assertIsNone(j.fit_joint(p,[10.]*len(p)))
        review=j._review(p,e,3)
        self.assertGreaterEqual(review["PRICE_ONLY"]["windows"],12)
        self.assertFalse(review["EQUAL_WEIGHT_MIXTURE"]["qualified"])
    def test_preparation_uses_only_known_earlier_eps(self):
        today=date(2026,12,10);start=today-timedelta(days=1500)
        hashes={k:str(i)*64 for i,k in enumerate(("PRICE","EPS","CALENDAR","SHARE_BASIS"),1)}
        rows=[];cal=[];vintages=[];close=100
        for i in range(1500):
            stamp=start+timedelta(days=i)
            if stamp.weekday()<5:
                close*=1.0001;rows.append({"date":stamp.isoformat(),"close":close,"source_sha256":hashes["PRICE"]});cal.append({"date":stamp.isoformat(),"source_sha256":hashes["CALENDAR"]})
            if i%60==0:
                vintages.append({"period_end":(stamp-timedelta(days=30)).isoformat(),"published_on":stamp.isoformat(),"diluted_ttm_eps":5+i/1000,"source_sha256":hashes["EPS"]})
        body={"schema":j.VERSION,"isin":"INE002A01018","exchange":"NSE","basis":j.BASIS,"reviewed_on":"2026-12-10","expires_on":"2027-01-01","receipts":[{"file":k+".txt","sha256":v,"role":k} for k,v in hashes.items()],"calendar_sessions":cal,"prices":rows,"eps_vintages":vintages,"share_basis_sha256":hashes["SHARE_BASIS"]}
        p=j.prepare(body,body["isin"],"NSE",today)
        self.assertGreaterEqual(len(p["monthly"]["observations"]),36)
        self.assertTrue(all(x["earnings_published_on"]<x["price_date"] for x in p["monthly"]["observations"]))
        body["calendar_sessions"].pop(1)
        with self.assertRaises(ValueError):j.prepare(body,body["isin"],"NSE",today)
