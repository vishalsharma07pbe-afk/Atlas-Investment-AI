import sqlite3,unittest
from datetime import date,datetime,timedelta,timezone
from app import issuer_filing_lifecycle as life,nse_financial_filings as f,decision_quality as q
from test_nse_financial_filings import html,ISIN,PERIOD,TODAY,URL

class IssuerFilingLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.t=datetime(2026,11,27,5,tzinfo=timezone.utc)
        self.first={**f.parse(html(),ISIN,PERIOD,TODAY),"source_url":URL,"source_sha256":"a"*64}
    def tearDown(self):self.db.close()
    def test_repeat_and_changed_receipt_not_relabelled_as_announcement(self):
        self.assertTrue(life.retain(self.db,self.first,"QUARTER",self.t))
        self.assertFalse(life.retain(self.db,self.first,"QUARTER",self.t+timedelta(hours=1)))
        second={**self.first,"source_sha256":"b"*64,"quarter":{**self.first["quarter"],"net_profit":1}}
        later=self.t+timedelta(days=1)
        self.assertTrue(life.retain(self.db,second,"QUARTER",later))
        event=life.current(self.db,second,"QUARTER",later)
        self.assertEqual(event["status"],"CHANGED_FILING_DOCUMENT")
        self.assertEqual(event["previous_source_sha256"],"a"*64)
        self.assertEqual(event["changes"][0]["metric"],"net_profit")
        self.assertFalse(event["qualified"])
        self.assertIsNone(life.current(self.db,self.first,"QUARTER",later))
        self.assertEqual(self.db.execute("SELECT count(*) FROM issuer_filing_versions").fetchone()[0],2)
    def test_parser_change_never_claims_financial_restatement(self):
        life.retain(self.db,self.first,"QUARTER",self.t)
        changed={**self.first,"source_sha256":"c"*64,"parser_revision":"different-parser",
                 "quarter":{**self.first["quarter"],"revenue":42}}
        later=self.t+timedelta(days=1)
        self.assertTrue(life.retain(self.db,changed,"QUARTER",later))
        self.assertEqual(life.current(self.db,changed,"QUARTER",later)["changes"],[])
    def test_same_document_reparsed_under_new_revision_is_not_a_restatement(self):
        self.assertTrue(life.retain(self.db,self.first,"QUARTER",self.t))
        later=self.t+timedelta(days=1)
        changed={**self.first,"parser_revision":"updated-parser","quarter":{**self.first["quarter"],"revenue":42}}
        self.assertTrue(life.retain(self.db,changed,"QUARTER",later))
        event=life.current(self.db,changed,"QUARTER",later)
        self.assertEqual(event["status"],"REPARSED_FILING_OBSERVATION")
        self.assertEqual(event["changes"],[])
        self.assertIsNone(life.current(self.db,self.first,"QUARTER",later))
        self.assertFalse(life.retain(self.db,changed,"QUARTER",later+timedelta(hours=1)))

    def test_old_valuation_cannot_clear_changed_receipt(self):
        life.retain(self.db,self.first,"QUARTER",self.t)
        second={**self.first,"source_sha256":"b"*64}
        later=self.t+timedelta(days=1)
        life.retain(self.db,second,"QUARTER",later)
        event=life.current(self.db,second,"QUARTER",later)
        row={"isin":ISIN,"as_of":"2026-11-26","issuer_filing_events":[event],
             "valuation_scenario":{"source_hashes":["a"*64]}}
        result=q.stock(row,date(2026,11,28))
        self.assertIn("CHANGED_FILING_REVIEW_REQUIRED",result["adverse_findings"])
        row["valuation_scenario"]["source_hashes"]=["b"*64]
        self.assertNotIn("CHANGED_FILING_REVIEW_REQUIRED",q.stock(row,date(2026,11,28))["adverse_findings"])
