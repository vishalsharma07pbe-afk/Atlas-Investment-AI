import unittest
from datetime import date
from math import exp
from random import Random
from unittest.mock import patch
from app.valuation_multiple_experiment import assess,fit,project,VERSION

class MultipleExperimentTest(unittest.TestCase):
    def sample(self):
        rng=Random(3);x=3;rows=[]
        for i in range(48):
            x=3+.7*(x-3)+rng.gauss(0,.1)
            year,month=2022+i//12,1+i%12
            d=f"{year}-{month:02d}-20"
            rows.append(dict(price_date=d,raw_close=exp(x)*10,diluted_ttm_eps=10,earnings_published_on=f"{year}-{month:02d}-19",price_source_sha256="a"*64,earnings_source_sha256="b"*64))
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
    def test_no_date_only_same_day_earnings_in_either_comparison_or_fit(self):
        b=self.sample();b["observations"][12]["earnings_published_on"]=b["observations"][12]["price_date"]
        result=assess(b,b["isin"],"NSE",date(2025,12,23))
        self.assertEqual(result["status"],"WITHHELD")
        self.assertEqual(result["horizons"],[])
        self.assertNotIn("dated_comparison",result)
    def test_no_assumed_mean_reversion(self):
        self.assertIsNone(fit([20]*36))

    def test_holdout_uses_true_median_and_mean_on_matched_folds(self):
        body=self.sample()
        for i,row in enumerate(body["observations"]):
            multiple={26:11,29:11,47:30}.get(i,10)
            row["raw_close"]=multiple*row["diluted_ttm_eps"]
        with (patch("app.valuation_multiple_experiment.fit",return_value=(.7,3,.1)),
              patch("app.valuation_multiple_experiment.project",return_value=[9,10,11])):
            result=assess(body,body["isin"],"NSE",date(2025,12,23))
        review=result["horizons"][0]["historical_review"]
        self.assertEqual(review["windows"],8)
        self.assertEqual(review["median_absolute_error"],0)
        self.assertEqual(review["mean_absolute_error"],2.75)
        self.assertEqual(review["unchanged_absolute_error"],2.75)
