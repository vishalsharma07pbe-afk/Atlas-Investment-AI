import unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import issuer_fiscal_pdf as f,trusted_publisher_recovery as p,publisher_integration as pi

TODAY=date(2026,12,11)
NOW=datetime(2026,12,11,3,tzinfo=timezone.utc)
# Numerical layout transcription of published FY26 pages 198 and 202;
# not a downloaded PDF or live receipt.
AUDIT="Independent Auditor's Report. We have audited consolidated financial statements of Reliance Industries Limited as at 31st March, 2026. true and fair view."
INCOME="""Reliance Industries Limited
Consolidated Statement of Profit and Loss
For the year ended 31st March, 2026
(₹ in crore) 2025-26 2024-25
Revenue from Operations 25 10,75,675 9,80,136
Other Income 26 28,962 17,978
Total Income 11,04,637 9,98,114
Finance Costs 29 27,061 24,269
Depreciation / Amortisation and Depletion Expense 1 57,688 53,136
Total Expenses 9,81,475 8,92,097
Profit Before Share of Profit / (Loss) of Associates / Joint Ventures and Tax 1,23,162 1,06,017
Current Tax 13 9,736 12,758
Deferred Tax 13 17,816 12,472
Profit After Tax 95,610 80,787
Share of Profit / (Loss) of Associate and Joint Ventures 144 522
Profit for the year 95,754 81,309
"""
CASH="""Reliance Industries Limited
Consolidated Statement of Cash Flows
For the year ended 31st March, 2026
(₹ in crore) 2025-26 2024-25
Depreciation / Amortisation and Depletion Expense 57,688 53,136
Finance Costs 27,061 24,269
Sub-Total 66,062 60,887
Operating Profit before Working Capital Changes 1,89,224 1,66,904
Adjusted for:
Trade and Other Receivables (53,322) (17,837)
Inventories (20,790) 3,134
Trade and Other Payables 86,609 38,427
Sub-Total 12,497 23,724
Cash Generated from Operations 2,01,721 1,90,628
Taxes Paid (Net) (9,608) (11,925)
Net Cash Flow from Operating Activities * 1,92,113 1,78,703
Expenditure for Property, Plant and Equipment, Spectrum and Other Intangible Assets (1,22,916) (1,39,967)
"""

class IssuerFiscalPdfTests(unittest.TestCase):
    def test_actual_report_arithmetic(self):
        value=f.fiscal_reliance(AUDIT,INCOME,CASH,TODAY)
        self.assertEqual(value["facts"]["wc_total"],12497)
        self.assertEqual(value["prior_year_facts"]["wc_total"],23724)
        self.assertEqual(value["facts"]["operating_ebit_arithmetic_cr"],121261)
        self.assertFalse(value["qualified"])
        with patch("app.publisher_formats.extract_document",return_value=value):
            receipt=p.receipt(b"%PDF-fixture",{"publisher":"RELIANCE","identity":f.ISIN,"objective":"ANNUAL_AUDITED","url":f.URL},NOW,{})
        result=f.sensitivity(receipt,TODAY)
        self.assertGreater(result["models"]["FCFF"]["cash_base_cr"],0)
        self.assertFalse(result["qualified"])
        self.assertFalse(result["independently_reviewed"])
        self.assertIsNone(pi.statement(receipt,TODAY))
        self.assertIsNone(f.sensitivity(receipt,TODAY,[{"period":"2026-03-31","year_to_date":{"revenue":1}}]))
        self.assertIsNone(f.sensitivity({**receipt,"url":"https://www.ril.com/other.pdf"},TODAY))
        self.assertIsNone(f.sensitivity(receipt,TODAY,[{"period":"2027-03-31"}]))

    def test_missing_mismatched_or_wrong_scope_withheld(self):
        for data in (CASH.replace("12,497","12,498"),CASH.replace("86,609",""),CASH.replace("1,22,916","0"),
                     CASH.replace("23,724","23,725"),CASH.replace("Consolidated Statement","Standalone Statement")):
            with self.assertRaises(ValueError):f.fiscal_reliance(AUDIT,INCOME,data,TODAY)
        with self.assertRaises(ValueError):f.fiscal_reliance(AUDIT+" Qualified opinion",INCOME,CASH,TODAY)

    def test_exact_publisher_grant_discovery(self):
        root={"publisher":"RELIANCE","objective":"ANNUAL_AUDITED","identity":f.ISIN,"url":"https://www.ril.com/investors/financial-reporting","kind":"INDEX"}
        raw=('<a href="'+f.URL+'">Consolidated Financial Statements</a>').encode()
        self.assertEqual(p.discover(raw,root),[f.URL])
        self.assertFalse(p.discover(raw,{**root,"identity":"INE009A01021"}))
        self.assertFalse(p.active({**root,"root_url":root["url"],"url":f.URL,"kind":"DOCUMENT"},[]))
