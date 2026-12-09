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
