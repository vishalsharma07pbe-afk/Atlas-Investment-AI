import unittest
from unittest.mock import patch
from datetime import datetime,timezone
from app import publisher_integration as p, decision_quality as q
NOW=datetime(2026,12,9,tzinfo=timezone.utc)
ISIN="INF740K01PR3"
class PublisherIntegrationTests(unittest.TestCase):
    def receipt(self,fee,digest):
        return {"status":"TYPED_FUND_DISCLOSURE_CANDIDATE","sha256":digest,
                "observation":{"scheme_code":119250,"isin_growth":ISIN,"plan":"DIRECT","option":"GROWTH",
                "ter_date":"2026-12-08","ter_percent":fee}}
    def test_fee_fallback_and_same_date_conflict(self):
        row={"identifier":"119250","isin_growth":ISIN,"fund_evidence":{}}
        self.assertFalse(p.fee(row,[self.receipt(.7,"a"*64)],NOW))
        self.assertEqual(row["fund_evidence"]["ter_basis"],p.FEE_BASIS)
        self.assertTrue(p.fee(row,[self.receipt(.8,"b"*64)],NOW))
        self.assertNotIn("ter_percent",row["fund_evidence"])
        self.assertEqual(row["fund_evidence"]["ter_status"],"CONFLICTING_SAME_DATE_TER")
    def test_publisher_fee_checks_live_native_even_without_cached_projection(self):
        row={"identifier":"119250","isin_growth":ISIN,"fund_evidence":{}}
        self.assertTrue(p.fee(row,[self.receipt(.7,"a"*64)],NOW,
            native_candidates=[("2026-12-08","OPERATOR_OFFICIAL_EXPORT",.8)]))
        self.assertEqual(row["fund_evidence"]["ter_status"],"CONFLICTING_SAME_DATE_TER")
        self.assertNotIn("ter_percent",row["fund_evidence"])
        row["fund_evidence"]={}
        self.assertFalse(p.fee(row,[self.receipt(.7,"a"*64)],NOW,
            native_candidates=[("2026-12-09","OPERATOR_OFFICIAL_EXPORT",.8)]))
        self.assertNotIn("ter_percent",row["fund_evidence"])
        self.assertFalse(p.fee(row,[self.receipt(.7,"a"*64)],NOW,
            native_candidates=[("2026-12-08","OPERATOR_OFFICIAL_EXPORT",.7)]))
        self.assertEqual(row["fund_evidence"]["ter_source_sha256"],"a"*64)

    def test_conflicts_reach_decision_quality(self):
        row={"alternate_source_review":{"status":"CONFLICT_REVIEW"}}
        self.assertIn("CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE",q.stock(row,NOW.date())["adverse_findings"])
        self.assertIn("CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE",q.fund(row,NOW.date())["adverse_findings"])
    def test_alternate_filing_conflict_withholds_stale_financial_outputs(self):
        isin="INE002A01018"
        row={"isin":isin,"growth_outlook":{"status":"UNCALIBRATED_EARNINGS_SCENARIO"},
             "valuation_scenario":{"status":"OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO"},
             "personal_cash_scenarios":{"status":"HISTORICAL_CASH_INPUT_SENSITIVITY"}}
        report={"stocks":[row],"funds":[]}
        snapshot={"_trusted_publisher_evidence":{"receipts":[{"identity":isin,"objective":"ANNUAL_AUDITED"}]}}
        with patch.object(p,"select",return_value=[]),patch.object(p.p,"native_observations",return_value=[]), \
                patch.object(p.p,"reconcile",return_value=[]),patch.object(p,"latest_statement",return_value=(None,True)), \
                patch.object(p,"latest_share",return_value=(None,False)), \
                patch("app.publisher_formats.latest_pdf_quarter",return_value=(None,False)), \
                patch("app.publisher_formats.macro_context",return_value={}):
            p.apply(report,snapshot,NOW)
        self.assertIsNone(row["growth_outlook"])
        self.assertNotIn("personal_cash_scenarios",row);self.assertNotIn("valuation_scenario",row)
        self.assertEqual(row["alternate_source_review"]["status"],"CONFLICT_REVIEW")

    def test_feed_parser_only_dated_official_headline(self):
        raw=b"<rss><channel><item><title>Policy release</title><link>https://www.rbi.org.in/a?x=1</link><pubDate>Tue, 08 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>"
        rows=p.parse_rss(raw,"RBI",NOW)
        self.assertEqual(len(rows),1)
        self.assertFalse(rows[0]["qualified"])
        self.assertEqual(p.parse_rss(raw.replace(b"www.rbi.org.in",b"evil.example"),"RBI",NOW),[])
        with self.assertRaises(ValueError):p.parse_rss(b"<!DOCTYPE rss><rss/>","RBI",NOW)
    def test_alternate_transport_cannot_revive_conflicting_series(self):
        with patch.object(p,"select",return_value=[]):
            result=p.combine_tri({"indices":{"BSE 100 TRI":{NOW.date():100}}},{"indices":{},"transport_conflicts":["BSE 100 TRI"]},{},NOW,data={})
        self.assertNotIn("BSE 100 TRI",result["indices"])
        self.assertIn("BSE 100 TRI",result["tri_conflicts"])
    def test_revoked_grant_excludes_receipts(self):
        with patch.object(p.p,"manifest",return_value=[]):
            self.assertEqual(p.select({"receipts":[{"identity":"119250","objective":"SCHEME_TER"}]},"119250","SCHEME_TER",NOW),[])
