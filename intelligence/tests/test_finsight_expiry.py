import io
import zipfile
import unittest
from datetime import date
from app import finsight_expiry as f
NAME="BhavCopy_NSE_FO_0_0_0_20261124_F_0000.csv"
URL="https://nsearchives.nseindia.com/content/fo/"+NAME+".zip"
def payload(actual="2026-11-24",symbol="NIFTY"):
    data=("TradDt,BizDt,Sgmt,Src,FinInstrmTp,TckrSymb,XpryDt,FinInstrmActlXpryDt\n"+
          "2026-11-24,2026-11-24,FO,NSE,IDF,"+symbol+",2026-11-24,"+actual+"\n")
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as archive:archive.writestr(NAME,data)
    return buffer.getvalue()
class ExpiryTests(unittest.TestCase):
    def test_exact_observed_expiry(self):
        self.assertTrue(f.parse(payload(),URL,date(2026,12,10))["observed_expiry"])
        with self.assertRaises(ValueError):f.parse(payload(symbol="OTHER"),URL,date(2026,12,10))
    def test_not_inferred_from_weekday(self):
        with self.assertRaises(ValueError):f.parse(payload(actual="2026-11-25"),URL,date(2026,12,10))
        with self.assertRaises(ValueError):f.parse(payload(),URL,date(2026,11,24))
