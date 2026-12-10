import unittest
from datetime import date,timedelta
from math import exp
from app import finsight_comparison as c

TODAY=date(2026,12,10)
def fixture(n,isin):
    start=TODAY-timedelta(days=100);rows=[];days=[];price=100.
    for j in range(100):
        day=start+timedelta(days=j);regular=day.weekday()<5
        days.append({"trade_date":day.isoformat(),"state":"REGULAR" if regular else "CLOSED"})
        if regular:
            price*=exp(.001 if j%2 else -.001)
            rows.append({"trade_date":day.isoformat(),"open":price,"high":price,"low":price,"close":price,"volume":100,
                         "adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":"TEST","revision":1})
    i={"id":n,"isin":isin,"symbol":"TEST"+str(n),"exchange":"BSE","active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY",
       "corporate_action_context":"[]","latest_action_date":None,"action_context_through":(TODAY-timedelta(days=1)).isoformat()}
    return {"instrument":i,"candles":rows},{"exchange":"BSE","through":(TODAY-timedelta(days=1)).isoformat(),"days":days}
class ComparisonTests(unittest.TestCase):
    def test_matched_and_same_company(self):
        a,cal=fixture(1,"INE002A01018");b,_=fixture(2,"INE467B01029")
        out=c.compare([1,2],{1:a,2:b},{"BSE":cal},TODAY)
        self.assertEqual(out["status"],"AVAILABLE")
        self.assertEqual(out["pairs"][0]["correlation"],1.)
        b["instrument"]["isin"]=a["instrument"]["isin"]
        self.assertEqual(c.compare([1,2],{1:a,2:b},{"BSE":cal},TODAY)["pairs"][0]["status"],"SAME_COMPANY")
    def test_raw_and_missing_do_not_fill(self):
        a,cal=fixture(1,"INE002A01018");b,_=fixture(2,"INE467B01029")
        b["candles"][-1]["adjustment_status"]="RAW_UNADJUSTED"
        self.assertEqual(c.compare([1,2],{1:a,2:b},{"BSE":cal},TODAY)["status"],"UNAVAILABLE")
        with self.assertRaises(ValueError):c.compare([1,1],{}, {},TODAY)
