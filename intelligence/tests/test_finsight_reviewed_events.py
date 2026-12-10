import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from app import finsight_reviewed_events as r,finsight_disclosures as d
ISIN="INE002A01018"
NOW=datetime(2026,12,10,12,tzinfo=timezone.utc)
URL="https://nsearchives.nseindia.com/corporate/report.pdf"
DOC={"isin":ISIN,"qualified":False,"document_date":"2026-12-09","source_sha256":"a"*64,"publisher":"NSE","source_url":URL,"topics":["AUDITOR"]}
ARTICLE={"id":"b"*40,"headline":"Company auditor disclosure","url":URL,"published_at":(NOW-timedelta(hours=12)).isoformat()}
def disclosures(rows):return {"groups":{"COMPANY_ANNOUNCEMENT":{"receipts":rows}}}
def news(a):return {"isin":ISIN,"articles":[a]}
class ReviewedEventTests(unittest.TestCase):
    def test_exact_document_link_and_revision(self):
        c=r.candidates(ISIN,disclosures([DOC]),news(ARTICLE),NOW)[0]
        self.assertEqual(c["source_sha256"],"a"*64)
        self.assertEqual(r.candidates(ISIN,disclosures([DOC,{**DOC,"source_sha256":"c"*64}]),news(ARTICLE),NOW),[])
        self.assertEqual(r.candidates(ISIN,disclosures([DOC]),news({**ARTICLE,"url":URL+"?different"}),NOW),[])
        body={"schema":r.VERSION,**{k:c[k] for k in ("isin","source_sha256","article_id","article_sha256")},"event_category":"AUDITOR","assessment":"MIXED","reviewed_on":"2026-12-10","expires_on":"2026-12-12"}
        self.assertTrue(r.valid(body,c,NOW.date()))
        self.assertFalse(r.valid({**body,"article_sha256":"c"*64},c,NOW.date()))
        with patch.object(r,"bounded_read",return_value=b"{}"),patch.object(r,"verify_envelope",return_value=body):
            self.assertEqual(r.assess(ISIN,disclosures([DOC]),news(ARTICLE),NOW)["status"],"INDEPENDENT_EVENT_ASSESSMENTS")
        with patch.object(r,"bounded_read",side_effect=FileNotFoundError):
            self.assertEqual(r.assess(ISIN,disclosures([DOC]),news(ARTICLE),NOW)["status"],"INDEPENDENT_REVIEW_REQUIRED")
    def test_nse_cover_requires_exact_addressee(self):
        text="National Stock Exchange of India Limited\n09 December 2026\nISIN: "+ISIN+"\nSubject: Resignation of statutory auditor"
        self.assertEqual(d.bse_pdf_text(text,ISIN,NOW.date(),"NSE")["semantic_leads"][0]["kind"],"AUDITOR_RESIGNATION_SUBJECT")
        with self.assertRaises(ValueError):d.bse_pdf_text(text,ISIN,NOW.date(),"BSE")
