import json,sqlite3,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from app import trusted_publisher_recovery as p

NOW=datetime(2026,12,9,tzinfo=timezone.utc)
ISIN="INE002A01018"
ROOT={"publisher":"RELIANCE","objective":"ANNUAL_AUDITED","identity":ISIN,
      "url":"https://www.ril.com/investors/financial-reporting","kind":"INDEX","valid_until":"2027-01-01T00:00:00Z"}

class TrustedPublisherRecoveryTests(unittest.TestCase):
    def test_exact_open_macro_publications_do_not_require_a_manifest(self):
        import os
        with patch.dict(os.environ,{"MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"true",
                "ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED":"true"},clear=False),patch.object(p,"enabled",return_value=False):
            grants,state,expired=p._manifest_state(NOW)
            self.assertEqual(state,"PUBLISHED_TERMS_SOURCES")
            self.assertEqual(len(grants),2)
            self.assertEqual(expired,0)
            for g in grants:
                self.assertNotIn("valid_until",g)
                self.assertEqual(g["publisher"],"MOSPI")
                self.assertEqual(g["policy_url"],p.OPEN_POLICY)
                row={**g,"root_url":g["url"]}
                self.assertTrue(p.active(row,grants))
                self.assertFalse(p.active({**row,"url":"https://mospi.gov.in/other.pdf"},grants))
                self.assertFalse(p.active({**row,"kind":"INDEX"},grants))
            self.assertEqual(p.manifest(NOW+timedelta(days=101)),[])
            with patch.dict(os.environ,{"ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED":"false"}):
                self.assertEqual(p.manifest(NOW),[])
            with patch.dict(os.environ,{"MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"false"}):
                self.assertEqual(p.manifest(NOW),[])

    def test_configured_unattempted_roots_are_pending(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=[ROOT]):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            coverage=p.current(connect,NOW)["objective_coverage"]["ANNUAL_AUDITED"]
            self.assertEqual(coverage["configured_roots"],1)
            self.assertEqual(coverage["pending"],1)
            self.assertEqual(coverage["fresh_typed"],0)
    def test_expiry_scope_and_domain(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"enabled",return_value=True):
            path=Path(tmp)/"sources.json"
            row={**ROOT,"permission_reference":"private-permission"}
            def write(r):path.write_text(json.dumps({"schema":p.VERSION,"sources":[r]}))
            write(row);self.assertEqual(len(p.manifest(NOW,path)),1)
            self.assertNotIn("permission_reference",p.manifest(NOW,path)[0])
            for change in ({"identity":"INE000000000"},{"url":"https://www.ril.com.evil.example/a"},
                           {"url":"https://www.ril.com/%2e%2e/a"},{"valid_until":NOW.isoformat()}):
                write({**row,**change});self.assertEqual(p.manifest(NOW,path),[])
    def test_scoped_index_and_durable_recovery_without_ai(self):
        html=b'<a href="/annual-report.pdf">Annual Report</a><a href="https://evil.example/annual.pdf">Annual Report</a><a href="/other.pdf">Other</a>'
        self.assertEqual(p.discover(html,ROOT),["https://www.ril.com/annual-report.pdf"])
        report={"status":"RESEARCH_AVAILABLE","stocks":[{"isin":ISIN,"qualified":False}],"funds":[]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=[ROOT]):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            self.assertTrue(p.refresh(report,connect,NOW,loader=lambda *_:html))
            self.assertFalse(p.refresh(report,connect,NOW,loader=lambda *_:self.fail("cooldown ignored")))
            later=NOW+timedelta(hours=7)
            self.assertTrue(p.refresh(report,connect,later,loader=lambda *_:b"%PDF-1.4 synthetic receipt"))
            self.assertEqual(p.current(connect,later)["receipts"][0]["status"],"DOCUMENT_RECEIPT_ONLY")
            with patch.object(p,"manifest",return_value=[]):self.assertEqual(p.current(connect,later)["receipts"],[])
    def test_exact_scheme_holding_identity_and_weight(self):
        raw=("scheme_code,isin_growth,portfolio_date,security_isin,weight_percent\n119250,INF740K01PR3,2026-11-30,"+ISIN+",5.5\n").encode()
        value=p.fund_csv(raw,"SCHEME_HOLDINGS","119250","INF740K01PR3",NOW.date())
        self.assertFalse(value["complete_portfolio_verified"])
        with self.assertRaises(ValueError):p.fund_csv(raw,"SCHEME_HOLDINGS","119250","INF740K01XX9",NOW.date())
        with self.assertRaises(ValueError):p.fund_csv(raw.replace(b"5.5",b"105.5"),"SCHEME_HOLDINGS","119250","INF740K01PR3",NOW.date())
    def test_bse_price_index_cannot_be_gross_tri(self):
        with self.assertRaises(ValueError):
            p.parse_tri(b"IndexName,Date,Close\nBSE 100,2026-12-08,5000\n",NOW.date())


    def test_cross_publisher_fields_are_compared_without_upgrading_qualification(self):
        def fee(digest,value,day="2026-12-08"):
            return {"publisher":"DSP","objective":"SCHEME_TER","identity":"119250","sha256":digest,
                    "qualified":False,"observation":{"scheme_code":119250,"isin_growth":"INF740K01PR3",
                    "ter_date":day,"ter_percent":value}}
        first=fee("a"*64,.7);same=fee("b"*64,.7001)
        self.assertEqual(p.reconcile([first,same])[0]["status"],"MATCHED_REPORTED_FIELDS")
        self.assertFalse(p.reconcile([first,same])[0]["qualified"])
        self.assertEqual(p.reconcile([first,fee("c"*64,.8)])[0]["status"],"CONFLICT_REVIEW")
        self.assertEqual(p.reconcile([first,fee("a"*64,.7)])[0]["status"],"AWAITING_COMPARABLE_SOURCE")
        self.assertTrue(all(v["status"]=="AWAITING_COMPARABLE_SOURCE" for v in p.reconcile([first,fee("b"*64,.8,"2026-12-07")])))

    def test_shared_index_routes_only_unique_exact_watch_identity(self):
        root={"publisher":"BSE","objective":"QUARTERLY_FILING","identity":p.WATCH_SCOPE,
              "url":"https://www.bseindia.com/financial-results","kind":"INDEX","valid_until":"2027-01-01T00:00:00Z"}
        targets={"INE002A01018":["RELIANCE"],"INE009A01021":["INFOSYS"]}
        html=b'<a href="/reliance-results.pdf">RELIANCE financial results</a><a href="/unassigned.pdf">financial results</a><a href="/both.pdf">RELIANCE INFOSYS financial results</a>'
        self.assertEqual(p.discover_group(html,root,targets),[("INE002A01018","https://www.bseindia.com/reliance-results.pdf")])
        child={**root,"identity":"INE002A01018","kind":"DOCUMENT","root_url":root["url"],"url":"https://www.bseindia.com/reliance-results.pdf"}
        self.assertTrue(p.active(child,[root]))
        self.assertFalse(p.active({**child,"identity":"119250"},[root]))
        self.assertFalse(p.active(child,[{**root,"url":"https://www.bseindia.com/other"}]))
        self.assertFalse(p.active(child,[]))

    def test_scoped_announcement_csv_index_routes_exact_pdf_attachments(self):
        root={"publisher":"NSE","objective":"COMPANY_ANNOUNCEMENT","identity":p.WATCH_SCOPE,
              "url":"https://www.nseindia.com/authorized-announcement-export.csv",
              "kind":"INDEX","valid_until":"2027-01-01T00:00:00Z"}
        other="INE009A01021";url="https://nsearchives.nseindia.com/corporate/exact.pdf"
        raw=("SYMBOL,COMPANY NAME,SUBJECT,DETAILS,ATTACHMENT,XBRL,BROADCAST DATE/TIME,ISIN\n"
            f"RELIANCE,Reliance,Auditor update,,{url},,08-Dec-2026 12:00:00,{ISIN}\n"
            f"INFY,Infosys,Financial results,,https://evil.example/no.pdf,,08-Dec-2026 12:00:00,{other}\n"
            "TEST,Test,Other,,https://www.nseindia.com/unbound.pdf,,08-Dec-2026 12:00:00,\n").encode()
        report={"stocks":[{"isin":ISIN,"symbol":"RELIANCE","qualified":False},
                          {"isin":other,"symbol":"INFY","qualified":False}],"funds":[]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=[root]), \
                patch("app.dated_source_identity.read",return_value={}):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            self.assertTrue(p.refresh(report,connect,NOW,loader=lambda *_:raw))
            work=p.claim(connect,[root],NOW+timedelta(minutes=6))
            self.assertEqual((work["identity"],work["url"],work["root_url"],work["kind"]),(ISIN,url,root["url"],"DOCUMENT"))
            with connect() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM trusted_publisher_work").fetchone()[0],2)
            self.assertFalse(p.active(work,[]))

    def test_revoked_receipts_do_not_hide_current_authorized_evidence(self):
        root={**ROOT,"kind":"DOCUMENT","url":"https://www.ril.com/annual.pdf"}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=[root]):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            self.assertTrue(p.refresh({"stocks":[],"funds":[]},connect,NOW,
                loader=lambda *_:b"%PDF-1.4 fixture"))
            with connect() as db:
                db.executemany("""INSERT INTO trusted_publisher_work
                    (publisher,objective,identity,url,root_url,kind,due,attempted,status)
                    VALUES(?,?,?,?,?,?,?,?,'UNAVAILABLE')""",
                    [("RELIANCE","ANNUAL_AUDITED",ISIN,
                      f"https://www.ril.com/old{i:05d}.pdf","https://www.ril.com/revoked",
                      "DOCUMENT",0,NOW.timestamp()+1) for i in range(4001)])
            value=p.current(connect,NOW+timedelta(minutes=1))
            self.assertEqual(len(value["receipts"]),1)
            self.assertEqual(value["receipts"][0]["url"],root["url"])
            self.assertEqual(value["objective_coverage"]["ANNUAL_AUDITED"]["receipt_only"],1)

    def test_revoked_queue_rows_do_not_starve_authorized_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            with connect() as db:
                p.table(db)
                db.executemany("""INSERT INTO trusted_publisher_work
                    (publisher,objective,identity,url,root_url,kind,due,status)
                    VALUES(?,?,?,?,?,?,?,'PENDING')""",
                    [("RELIANCE","ANNUAL_AUDITED",ISIN,
                      f"https://www.ril.com/a{i:05d}.pdf",
                      "https://www.ril.com/revoked","DOCUMENT",0)
                     for i in range(4001)])
            work=p.claim(connect,[ROOT],NOW)
            self.assertEqual(work["root_url"],ROOT["url"])
            self.assertEqual(work["kind"],"INDEX")

    def test_rejected_document_does_not_delay_other_authorized_documents(self):
        roots=[{**ROOT,"kind":"DOCUMENT","url":f"https://www.ril.com/{name}.pdf"}
               for name in ("a","b")]
        report={"status":"RESEARCH_AVAILABLE","stocks":[],"funds":[]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=roots), \
                patch.object(p,"receipt",side_effect=[ValueError("DOCUMENT_REJECTED"),
                    {"sha256":"a"*64,"qualified":False,"status":"DOCUMENT_RECEIPT_ONLY"}]):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            self.assertFalse(p.refresh(report,connect,NOW,loader=lambda *_:b"fixture"))
            self.assertFalse(p.refresh(report,connect,NOW+timedelta(minutes=1),
                loader=lambda *_:self.fail("pace ignored")))
            self.assertTrue(p.refresh(report,connect,NOW+timedelta(minutes=6),
                loader=lambda *_:b"fixture"))
            with connect() as db:
                states=dict(db.execute("SELECT url,status FROM trusted_publisher_work"))
            self.assertEqual(states[roots[0]["url"]],"UNAVAILABLE")
            self.assertEqual(states[roots[1]["url"]],"AVAILABLE")

    def test_success_pacing_does_not_block_other_authorized_documents_for_six_hours(self):
        html=b'<a href="/annual-report.pdf">Annual Report</a>'
        report={"status":"RESEARCH_AVAILABLE","stocks":[{"isin":ISIN,"qualified":False}],"funds":[]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"manifest",return_value=[ROOT]):
            connect=lambda:sqlite3.connect(Path(tmp)/"publisher.db")
            self.assertTrue(p.refresh(report,connect,NOW,loader=lambda *_:html))
            self.assertFalse(p.refresh(report,connect,NOW+timedelta(seconds=60),loader=lambda *_:self.fail("pace ignored")))
            self.assertTrue(p.refresh(report,connect,NOW+timedelta(minutes=6),loader=lambda *_:b"%PDF-1.4 synthetic receipt"))
            result=p.current(connect,NOW+timedelta(minutes=6))
            self.assertEqual(result["objective_coverage"]["ANNUAL_AUDITED"]["receipt_only"],1)
