import unittest
from datetime import date
from app import dated_source_identity as d
from app import finsight_disclosures as f
ISIN="INE009A01021"
TODAY=date(2026,12,10)
class DatedIdentityTests(unittest.TestCase):
    def test_conflicting_hash_and_scope(self):
        r={"isin":ISIN,"symbol":"INFY","trade_date":"2026-12-08","source_sha256":"a"*64}
        def loader(rows):
            return lambda _:{"status":"DATED_ARCHIVE_IDENTITIES","isin":ISIN,"items":rows}
        self.assertEqual(d.read(ISIN,TODAY,loader([r])),{("2026-12-08","INFY"):"a"*64})
        self.assertEqual(d.read(ISIN,TODAY,loader([r,{**r,"source_sha256":"b"*64}])),{})
        self.assertEqual(d.read(ISIN,TODAY,loader([{**r,"trade_date":"2026-12-10"}])),{})
    def test_symbol_only_deals_require_same_day(self):
        data=("Date of Trade,Symbol,Scrip Name,Client Name,Buy (B) / Sell (S),Quantity Traded,Trade Price / Weighted average trade price\n"
              "08-Dec-2026,INFY,Infosys,Client,B,100,1000").encode()
        self.assertEqual(f.deals_csv(data,ISIN,TODAY,"BLOCK",{("2026-12-07","INFY"):"a"*64})["rows"],[])
        self.assertEqual(f.deals_csv(data,ISIN,TODAY,"BLOCK",{("2026-12-08","INFY"):"a"*64})["rows"][0]["identity_source_sha256"],"a"*64)
