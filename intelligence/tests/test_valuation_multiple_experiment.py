import unittest
from datetime import date
from math import exp
from random import Random
from app.valuation_multiple_experiment import assess,fit,project,VERSION

class MultipleExperimentTest(unittest.TestCase):
    def sample(self):
        rng=Random(3);x=3;rows=[]
        for i in range(48):
            x=3+.7*(x-3)+rng.gauss(0,.1)
            year,month=2022+i//12,1+i%12
            d=f"{year}-{month:02d}-20"
            rows.append(dict(price_date=d,raw_close=exp(x)*10,diluted_ttm_eps=10,earnings_published_on=d,price_source_sha256="a"*64,earnings_source_sha256="b"*64))
        return dict(schema=VERSION,isin="INE002A01018",exchange="NSE",reviewed_on="2025-12-22",expires_on="2026-01-31",basis="REVIEWED_POINT_IN_TIME_CONSOLIDATED_DILUTED_TTM_SAME_SHARE_BASIS",observations=rows)
    def test_fit_and_report(self):
        b=self.sample();r=assess(b,b["isin"],"NSE",date(2025,12,23))
        self.assertEqual(r["status"],"CONDITIONAL_MULTIPLE_EXPERIMENT")
        self.assertEqual(len(r["horizons"]),6);self.assertFalse(r["qualified"])
        for h in r["horizons"]:self.assertLess(h["p10_multiple"],h["p90_multiple"])
    def test_no_future_earnings_or_zero_eps(self):
        b=self.sample();b["observations"][0]["earnings_published_on"]="2023-01-01"
        self.assertEqual(assess(b,b["isin"],"NSE",date(2025,12,23))["status"],"WITHHELD")
        b=self.sample();b["observations"][0]["diluted_ttm_eps"]=0
        self.assertEqual(assess(b,b["isin"],"NSE",date(2025,12,23))["status"],"WITHHELD")
    def test_no_assumed_mean_reversion(self):
        self.assertIsNone(fit([20]*36))
