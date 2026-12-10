import unittest
from datetime import date
from app import qsa_xbrl_statement as q, structured_filing as x

class BroaderXbrlTests(unittest.TestCase):
    def test_custom_taxonomy_alias_and_exact_units(self):
        raw=b'''<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:c="urn:test:custom" xmlns:i="http://www.xbrl.org/2003/iso4217">
        <x:context id="q"><x:entity><x:identifier scheme="urn:test:cin">CIN123</x:identifier></x:entity><x:period><x:startDate>2026-07-01</x:startDate><x:endDate>2026-09-30</x:endDate></x:period></x:context>
        <x:unit id="m"><x:measure>i:INR</x:measure></x:unit><x:unit id="e"><x:divide><x:unitNumerator><x:measure>i:INR</x:measure></x:unitNumerator><x:unitDenominator><x:measure>x:shares</x:measure></x:unitDenominator></x:divide></x:unit>
        <c:CustomSales contextRef="q" unitRef="m">100000000</c:CustomSales><c:CustomProfit contextRef="q" unitRef="m">20000000</c:CustomProfit><c:CustomDilutedEPS contextRef="q" unitRef="e">1.5</c:CustomDilutedEPS></x:xbrl>'''
        today=date(2026,12,10);isin="INE002A01018";digest="a"*64
        entity={"scheme":"urn:test:cin","value":"CIN123"}
        mappings={k:{"namespace":"urn:test:custom","concept":name,"context_id":"q","unit_id":unit} for k,name,unit in (("REVENUE","CustomSales","m"),("NET_PROFIT","CustomProfit","m"),("DILUTED_EPS","CustomDilutedEPS","e"))}
        inventory=x.inventory(raw,isin,today,entity=entity,selectors=mappings.values())
        receipt={"identity":isin,"publisher":"NSE","objective":"QUARTERLY_FILING","status":"DOCUMENT_RECEIPT_ONLY","qualified":False,"sha256":digest,"url":"https://example.test/report.xml","structured_filing_lead":inventory}
        review={"schema":q.VERSION,"isin":isin,"publisher":"NSE","source_sha256":digest,"period":"2026-09-30","published_on":"2026-10-15","reviewed_on":"2026-11-01","expires_on":"2026-12-31","scope":"CONSOLIDATED","audit_status":"Unaudited","audit_opinion":"NOT_ESTABLISHED","period_basis":"QUARTER","entity":entity,"scope_dimensions":[],"mappings":mappings}
        out=q.normalize(receipt,review,today)
        self.assertEqual(out["facts"],{"REVENUE":10.,"NET_PROFIT":2.,"DILUTED_EPS":1.5})
        self.assertEqual(out["units"]["DILUTED_EPS"],"INR_PER_SHARE")
        self.assertIsNone(q.normalize(receipt,{**review,"period_basis":"YTD"},today))
        self.assertIsNone(q.normalize(receipt,{**review,"entity":{"scheme":"urn:test:cin","value":"OTHER"}},today))
        other={**out,"source_sha256":"b"*64,"facts":{**out["facts"],"DILUTED_EPS":1.6}}
        self.assertEqual(q.quarterly([out,other],[])[0]["conflicting_metrics"],["DILUTED_EPS"])
        self.assertEqual(len(q.quarterly([out,{**other,"period_basis":"YTD"}],[])),2)
