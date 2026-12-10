import unittest
from datetime import date,datetime,timezone
from app import structured_filing as s, trusted_publisher_recovery as recovery

ISIN="INE002A01018"
TODAY=date(2026,12,10)

def fixture(identity=ISIN,extra=""):
    return ('''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ind="urn:test:ind-as">
    <xbrli:context id="annual"><xbrli:entity><xbrli:identifier scheme="urn:test:isin">'''+identity+'''</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startDate>2025-04-01</xbrli:startDate><xbrli:endDate>2026-03-31</xbrli:endDate></xbrli:period></xbrli:context>
    <xbrli:unit id="money"><xbrli:measure>INR</xbrli:measure></xbrli:unit>
    <ind:RevenueFromOperations contextRef="annual" unitRef="money">12345</ind:RevenueFromOperations>
    '''+extra+'''</xbrli:xbrl>''').encode()

class StructuredFilingTest(unittest.TestCase):
    def test_receipt_remains_unqualified(self):
        row={"objective":"ANNUAL_AUDITED","identity":ISIN,"url":"https://www.bseindia.com/example.xml","publisher":"BSE"}
        receipt=recovery.receipt(fixture(),row,datetime(2026,12,10,tzinfo=timezone.utc),{})
        self.assertEqual(receipt["status"],"DOCUMENT_RECEIPT_ONLY")
        self.assertFalse(receipt["financial_facts_verified"])
        lead=receipt["structured_filing_lead"]
        self.assertEqual(lead["concept_candidates"][0]["reported_lexical_value"],"12345")
        self.assertFalse(lead["normalized_units_verified"])
        self.assertFalse(lead["scope_verified"])

    def test_identity_doctype_and_duplicates_fail_closed(self):
        with self.assertRaises(ValueError):s.inventory(fixture("INE009A01021"),ISIN,TODAY)
        with self.assertRaises(ValueError):s.inventory(b'<!DOCTYPE x [<!ENTITY a "1">]>'+fixture(),ISIN,TODAY)
        with self.assertRaises(ValueError):s.inventory(fixture(extra='<ind:RevenueFromOperations contextRef="annual" unitRef="money">7</ind:RevenueFromOperations>'),ISIN,TODAY)
