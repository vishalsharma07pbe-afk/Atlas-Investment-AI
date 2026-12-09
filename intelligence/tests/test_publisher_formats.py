import io,unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import publisher_formats as f,trusted_publisher_recovery as p,integrated_valuation as v

TODAY=date(2026,12,9)
NOW=datetime(2026,12,9,12,tzinfo=timezone.utc)

class PublisherFormatTests(unittest.TestCase):
    def test_registry_and_restricted_real_publisher_urls(self):
        self.assertTrue(p.compatible("INFOSYS","QUARTERLY_FILING","INE009A01021"))
        self.assertFalse(p.compatible("INFOSYS","QUARTERLY_FILING","INE002A01018"))
        self.assertTrue(p.valid_url("https://rbi.org.in/scriptS/BS_PressReleaseDisplay.aspx?prid=64116","RBI"))
        self.assertTrue(p.valid_url("https://www.rbi.org.in/scripts/bs_pressreleasedisplay.aspx/BS_PressReleaseDisplay.aspx?prid=64116","RBI"))
        self.assertFalse(p.valid_url("https://www.rbi.org.in/scripts/bs_pressreleasedisplay.aspx/other.aspx?prid=64116","RBI"))
        self.assertTrue(p.valid_url("https://mospi.gov.in/uploads/Press%20Release%2C%202026.pdf","MOSPI"))
        for url in ("https://mospi.gov.in/%2e%2e/a.pdf","https://mospi.gov.in/a%2fb.pdf","https://mospi.gov.in/a.pdf?next=x"):
            self.assertFalse(p.valid_url(url,"MOSPI"))
    def test_rbi_announced_rate_not_forecast(self):
        raw=b"""<p>Date : Dec 04, 2026</p><h1>Monetary Policy Statement, 2026-27 Resolution of the Monetary Policy Committee</h1><p>the MPC voted to increase the policy repo rate under the liquidity adjustment facility (LAF) by 50 bps to 6.00 per cent. Consequently, the standing deposit facility (SDF) rate stands adjusted at 5.75 per cent and the marginal standing facility (MSF) rate and the Bank Rate at 6.25 per cent.</p>"""
        result=f.rbi_policy(raw,NOW)
        self.assertEqual({r["key"]:r["value"] for r in result},{"IN_REPO":6,"IN_SDF":5.75,"IN_MSF":6.25,"IN_BANK_RATE":6.25})
        with self.assertRaises(ValueError):f.rbi_policy(raw.replace(b"5.75",b"7.75"),NOW)
    def test_cpi_exact_base_period_and_revision(self):
        text="""MINISTRY OF STATISTICS AND PROGRAMME IMPLEMENTATION NATIONAL STATISTICS OFFICE
        Dated 12th November, 2026 PRESS RELEASE OF CONSUMER PRICE INDEX ON BASE 2024=100 FOR OCTOBER, 2026
        Year-on-year inflation rate based on All India Consumer Price Index (CPI) with base year 2024 for the month of October, 2026 over October, 2025 is 6.09%(Provisional).
        Year-on-year inflation rate based on All India Consumer Food Price Index (CFPI) for the month of October, 2026 over October, 2025 is 8.94% (Provisional)."""
        result=f.mospi_cpi(text,TODAY)
        self.assertEqual([x["value"] for x in result],[6.09,8.94])
        self.assertEqual(result[0]["basis"],"ALL_INDIA_COMBINED_BASE_2024")
        with self.assertRaises(ValueError):f.mospi_cpi(text.replace("October, 2025","August, 2025"),TODAY)
    def test_exact_workbook_holdings_and_formula_rejection(self):
        from openpyxl import Workbook
        wb=Workbook();ws=wb.active
        ws.append(["scheme_code","isin_growth","portfolio_date","security_isin","weight_percent"])
        ws.append([119250,"INF740K01PR3",date(2026,11,30),"INE002A01018",.055])
        ws["E2"].number_format="0.00%"
        target={"scheme_code":"119250","isin_growth":"INF740K01PR3","scheme_name":"ITI Large Cap Fund - Direct Plan - Growth","base_name":"ITI Large Cap Fund"}
        def raw():
            buf=io.BytesIO();wb.save(buf);return buf.getvalue()
        result=f.workbook(raw(),"SCHEME_HOLDINGS",target,TODAY)
        self.assertEqual(result["holdings"][0]["weight_percent"],5.5)
        self.assertFalse(result["complete_portfolio_verified"])
        ws["E2"]="=1+1"
        with self.assertRaises(ValueError):f.workbook(raw(),"SCHEME_HOLDINGS",target,TODAY)
    def test_alternate_share_cannot_use_legacy_review(self):
        result=v.calculate({"operator_reviewed":True,"_basis_version":v.BRIDGE_VERSION},{},{},{},[],TODAY,alternate_share=True)
        self.assertEqual(result["reason"],"INDEPENDENT_ISSUER_REVIEW_REQUIRED")

    def test_gdp_levels_units_base_and_growth_reconciliation(self):
        text="""GOVERNMENT OF INDIA MINISTRY OF STATISTICS AND PROGRAMME IMPLEMENTATION
        QUARTERLY ESTIMATES OF GROSS DOMESTIC PRODUCT FOR THE SECOND QUARTER (JULY-SEPTEMBER) OF 2026-27
        embargoed against publication, telecast or circulation on internet till 4:00 PM of 30th November, 2026
        Constant (2022-23) and Current prices.
        Real GDP or GDP at Constant Prices in Q2 of FY 2026-27 is estimated at ₹80.00 lakh crore,
        against ₹75.00 lakh crore in Q2 of FY 2025-26, showing a growth rate of 6.7%.
        Nominal GDP or GDP at Current Prices in Q2 of FY 2026-27 is estimated at ₹90.00 lakh crore,
        against ₹80.00 lakh crore in Q2 of FY 2025-26, showing a growth rate of 12.5%.
        Real GVA in Q2 of FY 2026-27 is estimated at ₹70.00 lakh crore,
        against ₹65.00 lakh crore in Q2 of FY 2025-26, showing a growth rate of 7.7%.
        Nominal GVA in Q2 of FY 2026-27 is estimated at ₹80.00 lakh crore,
        against ₹70.00 lakh crore in Q2 of FY 2025-26, showing a growth rate of 14.3%."""
        rows=f.mospi_gdp([text],TODAY)
        self.assertEqual(len(rows),8)
        self.assertEqual(rows[0]["basis"],"CONSTANT_2022-23")
        self.assertEqual(rows[0]["unit"],"INR_LAKH_CRORE")
        self.assertEqual(rows[1]["value"],6.7)
        self.assertEqual(f.mospi_gdp([text.replace("30th","30ᵗʰ").replace("2026-27","2026–27")],TODAY),rows)
        # Published 2026-11-30 levels and rates, exercised through the same reconciliation.
        published=text.replace("80.00 lakh crore,\n        against ₹75.00","81.39 lakh crore,\n        against ₹75.41").replace("6.7%","7.9%")
        published=published.replace("90.00 lakh crore,\n        against ₹80.00","89.84 lakh crore,\n        against ₹79.86")
        published=published.replace("70.00 lakh crore,\n        against ₹65.00","74.03 lakh crore,\n        against ₹68.67").replace("7.7%","7.8%")
        published=published.replace("80.00 lakh crore,\n        against ₹70.00","82.04 lakh crore,\n        against ₹72.64").replace("14.3%","12.9%")
        observed=f.mospi_gdp([published],TODAY)
        self.assertEqual([r["value"] for r in observed],[81.39,7.9,89.84,12.5,74.03,7.8,82.04,12.9])
        with self.assertRaises(ValueError):f.mospi_gdp([text.replace("6.7%","30.0%")],TODAY)

    def test_infosys_pdf_quarter_requires_reconciled_exact_columns(self):
        text="""Infosys Limited CIN L85110KA1981PLC013115
        Statement of Consolidated Audited Results of Infosys Limited and its subsidiaries for the quarter and half-year ended September 30, 2026
        Indian Accounting Standards (Ind-AS)
        (in ₹ crore, except per equity share data)
        September 30, June 30, September 30, September 30, September 30, March 31,
        2026 2026 2025 2026 2025 2026
        Audited Audited Audited Audited Audited Audited
        Revenue from operations 100 90 80 190 160 350
        Other income, net 10 10 10 20 20 40
        Total Income 110 100 90 210 180 390
        Total expenses 80 75 70 155 140 300
        Profit before tax 30 25 20 55 40 90
        Current tax 8 7 5 15 10 25
        Deferred tax (1) (1) (1) (2) (2) (4)
        Profit for the period 23 19 16 42 32 69
        Profit attributable to:
        Owners of the company 22 18 15 40 30 65
        Non-controlling interests 1 1 1 2 2 4
        Total comprehensive income attributable to:
        meeting held on October 23, 2026."""
        row=f.infosys_quarter(text,TODAY)
        self.assertEqual(row["quarter"]["revenue"],100)
        self.assertEqual(row["prior_year_quarter"]["net_profit"],16)
        self.assertFalse(row["qualified"])
        with self.assertRaises(ValueError):f.infosys_quarter(text.replace("110 100 90 210","120 100 90 210"),TODAY)
