import unittest
from datetime import date,timedelta
from app.adjustment_reconciliation import audit

class AdjustmentReconciliationTests(unittest.TestCase):
    def fixture(self):
        days=[(date(2026,11,1)+timedelta(days=i)).isoformat() for i in range(21)]
        raw=[];adjusted=[]
        for i,day in enumerate(days):
            value=100 if i<10 else 50
            row={"trade_date":day,"instrument_id":7,"quality_status":"PROVIDER_VALIDATED","revision":1,
                 "open":value,"high":value+2,"low":value-2,"close":value,"volume":1000}
            raw.append({**row,"source_code":"BSE_UDIFF_FINAL","adjustment_status":"RAW_UNADJUSTED","source_sha256":"a"*64})
            factor=.5 if i<10 else 1
            adjusted.append({**row,**{k:row[k]*factor for k in ("open","high","low","close")},"source_code":"UPSTOX","adjustment_status":"ADJUSTED"})
        return days,raw,adjusted,{"id":7,"exchange":"BSE","isin":"INE002A01018"}

    def test_explicit_split_arithmetic_is_not_total_return(self):
        days,raw,adjusted,identity=self.fixture()
        result=audit(raw,adjusted,identity,days[-1],[{"date":days[10],"action_type":"SPLIT","multiplier_exact":"2"}])
        self.assertEqual(result["status"],"PRICE_FACTOR_ARITHMETIC_MATCHED")
        self.assertEqual(result["known_action_matches"],1)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["total_return_status"],"DIVIDEND_REINVESTMENT_NOT_VERIFIED")
        self.assertIn("FACTOR_CHANGE_REQUIRES_ACTION_REVIEW",audit(raw,adjusted,identity,days[-1])["findings"])
        self.assertIn("KNOWN_SPLIT_OR_BONUS_FACTOR_CONFLICT",audit(raw,adjusted,identity,days[-1],[{"date":days[10],"action_type":"SPLIT","multiplier_exact":"3"}])["findings"])

    def test_wrong_identity_or_gaps_rejected(self):
        days,raw,adjusted,identity=self.fixture()
        self.assertIsNone(audit(raw,adjusted,{**identity,"exchange":"NSE"},days[-1]))
        self.assertIsNone(audit(raw,adjusted[:-1],identity,days[-1]))
        adjusted[2]["trade_date"]=days[1]
        self.assertIsNone(audit(raw,adjusted,identity,days[-1]))
