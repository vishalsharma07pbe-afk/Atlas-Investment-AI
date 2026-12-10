import unittest
from unittest.mock import patch
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import httpx
from app import analyst_source_discovery as d,chatgpt_plan as p,ai_failover as ai
from app import research_documents

class SourceDiscoveryTests(unittest.TestCase):
    def test_public_planner_covers_all_current_eligible_stocks_and_fund_items(self):
        stocks=[{"isin":f"INE{i:09d}","qualified":False} for i in range(8)]
        funds=[{"items":[{"identifier":f"{120000+i:06d}","qualified":False}
                         for i in range(3)]}]
        report={"status":"RESEARCH_AVAILABLE","stocks":stocks,"funds":funds}
        planned=d.targets(report)
        self.assertEqual(len(planned),22)
        self.assertIn((stocks[-1]["isin"],"QUARTERLY_FILING"),planned)
        self.assertIn((stocks[-1]["isin"],"ANNUAL_AUDITED"),planned)
        self.assertIn((funds[0]["items"][-1]["identifier"],"SCHEME_MANDATE"),planned)
        self.assertIn((funds[0]["items"][-1]["identifier"],"SCHEME_TER"),planned)
        self.assertEqual(d.targets({**report,"status":"NO_SUPPORTED_CANDIDATES"}),{})

    def test_missing_annual_remains_planned_when_quarterly_is_also_missing(self):
        isin="INE002A01018"
        row={"isin":isin,"qualified":False,"filing_context":{}}
        report={"status":"RESEARCH_AVAILABLE","stocks":[row],"funds":[]}
        self.assertEqual(set(d.targets(report)),{(isin,"ANNUAL_AUDITED"),(isin,"QUARTERLY_FILING")})
        row["filing_context"]={"status":"CORROBORATED_REPORTED_QUARTER"}
        self.assertEqual(set(d.targets(report)),{(isin,"ANNUAL_AUDITED")})
        row["filing_context"]["annual_valuation_inputs"]={"source":"audited"}
        self.assertEqual(d.targets(report),{})
        row["filing_context"]["status"]="CONFLICT_REVIEW"
        self.assertEqual(set(d.targets(report)),{(isin,"PUBLISHER_CORRECTION")})

    def test_capital_discovery_targets_exact_explicit_valuation_gaps(self):
        isin="INE002A01018"
        row={"isin":isin,"qualified":False,"filing_context":{
            "status":"CORROBORATED_REPORTED_QUARTER","annual_valuation_inputs":{"source":"audited"}},
            "automated_valuation":{"missing_dependencies":["EXACT_SHARE_FILING_REQUIRED"],
                "source_bound_input_packet":{"missing_reviews":["RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED"]}}}
        report={"status":"RESEARCH_AVAILABLE","stocks":[row],"funds":[]}
        self.assertEqual(d.targets(report),{(isin,"SHARE_CAPITAL"):1,(isin,"VALUATION_CAPITAL"):1})
        row["automated_valuation"]["missing_dependencies"]=[]
        row["automated_valuation"]["source_bound_input_packet"]["missing_reviews"]=[]
        self.assertEqual(d.targets(report),{})

    def test_native_annual_packet_avoids_redundant_annual_search_without_quarter(self):
        from app import nse_financial_filings as filings,filing_recovery
        isin="INE002A01018"
        source={"role":"AUDITED_ANNUAL","period":"2026-03-31","sha256":"a"*64,
            "url":"https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_123_04112026211009_iXBRL_WEB.html"}
        packet={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":isin,
                "annual_period":"2026-03-31","acquisition_basis":filings.ANNUAL_ARCHIVE_METHOD,
                "sources":[source],"reported_annual_income":{"revenue":100},
                "reported_annual_cash_inputs":{"operating_cash_cr":10}}
        row={"isin":isin,"qualified":False,"automated_valuation":{"source_bound_input_packet":packet}}
        report={"status":"RESEARCH_AVAILABLE","stocks":[row],"funds":[]}
        with patch.object(filings,"permitted",return_value=True):
            self.assertEqual(d.targets(report),{(isin,"QUARTERLY_FILING"):1})
            packet["acquisition_basis"]=filing_recovery.STATEMENT_VERSION
            self.assertEqual(d.targets(report),{(isin,"ANNUAL_AUDITED"):1,(isin,"QUARTERLY_FILING"):1})
            row["automated_valuation"]["reason"]="CONFLICTING_ARCHIVE_FILING_EVIDENCE"
            self.assertEqual(d.targets(report),{(isin,"ANNUAL_AUDITED"):0,(isin,"QUARTERLY_FILING"):0})

    def test_long_scheme_document_is_receipt_only_not_a_mandate(self):
        from pypdf import PdfWriter
        from io import BytesIO
        from hashlib import sha256
        url="https://amc.ppfas.com/downloads/notice/scheme-information.pdf"
        instant=datetime(2026,12,10,tzinfo=timezone.utc)
        writer=PdfWriter()
        for _ in range(5):writer.add_blank_page(width=72,height=72)
        out=BytesIO();writer.write(out);raw=out.getvalue()
        with patch("app.official_amc_factsheet.permitted",return_value=True):
            value=d.document_receipt(url,["119250"],instant,
                loader=lambda _:("application/pdf",raw))
        self.assertEqual(value["status"],"PDF_BYTES_ONLY")
        self.assertEqual(value["sha256"],sha256(raw).hexdigest())
        self.assertFalse(value["financial_facts_verified"])
        self.assertNotIn("mandate_change",value)

    def test_publisher_change_links_only_one_exact_direct_growth_scheme(self):
        url="https://www.dspim.com/media/pages/downloads/1b7885e7cb-1778074198/20.-notice-cum-addendum-to-sid-kim-change-in-benchmark-and-fund-manager.pdf"
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp,patch("app.official_amc_factsheet.permitted",return_value=True):
            def connect():return sqlite3.connect(Path(tmp)/"research.sqlite")
            research_documents.remember(connect,["119250"],[url],instant)
            change={"scheme_name":"DSP Large Cap Fund","published_on":"2026-05-06","source_url":url,"source_sha256":"a"*64,
                    "effective_on":"2026-05-16","old_benchmark":"BSE 100 TRI","new_benchmark":"NIFTY 100 TRI","qualified":False}
            receipt={"status":"PUBLISHER_REPORTED_MANDATE_CHANGE_UNLINKED","url":url,"sha256":"a"*64,"mandate_change":change}
            row={"identifier":"119250","name":"DSP Large Cap Fund - Direct Plan - Growth","isin_growth":"INF740K01PR3","qualified":False}
            report={"funds":[{"items":[row]}]}
            linked=d.linked_mandates([receipt],report,connect,instant)
            self.assertEqual((linked[0]["scheme_code"],linked[0]["isin_growth"],linked[0]["qualified"]),
                             ("119250","INF740K01PR3",False))
            self.assertEqual(d.linked_mandates([],report,connect,instant),linked)
            self.assertEqual(report["funds"][0]["items"][0]["fund_evidence"]["reported_mandate_changes"],linked)
            # The same immutable key may not be silently overwritten with a
            # contradictory benchmark. A valid old ledger does not hide the
            # failed new receipt from the final fund decision.
            changed={**receipt,"mandate_change":{**change,"new_benchmark":"NIFTY 500 TRI"}}
            self.assertEqual(d.linked_mandates([changed],report,connect,instant),linked)
            self.assertEqual(row["fund_evidence"]["mandate_notice_read_status"],"UNAVAILABLE")
            self.assertEqual(d.linked_mandates([receipt],report,connect,instant),linked)
            self.assertEqual(row["fund_evidence"]["mandate_notice_read_status"],"AVAILABLE")
            self.assertEqual(d.linked_mandates([receipt],{"funds":[{"items":[{**row,"name":"DSP Value Fund - Direct Plan - Growth"}]}]},connect,instant),[])
            self.assertEqual(d.linked_mandates([receipt],{"funds":[{"items":[{**row,"identifier":"119251"}]}]},connect,instant),[])
            self.assertEqual(d.linked_mandates([receipt],{"funds":[{"items":[row,row]}]},connect,instant),[])

    def test_ppfas_notice_links_only_to_exact_public_watch(self):
        url="https://amc.ppfas.com/downloads/notice/benchmark-change.pdf"
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        with TemporaryDirectory() as tmp,patch("app.official_amc_factsheet.permitted",return_value=True):
            def connect():return sqlite3.connect(Path(tmp)/"research.sqlite")
            research_documents.remember(connect,["120001"],[url],instant)
            change={"scheme_name":"Parag Parikh Large Cap Fund","published_on":"2026-05-06","source_url":url,"source_sha256":"a"*64,
                    "effective_on":"2026-05-16","old_benchmark":"NIFTY 50 TRI","new_benchmark":"NIFTY 100 TRI"}
            receipt={"status":"PUBLISHER_REPORTED_MANDATE_CHANGE_UNLINKED","url":url,"sha256":"a"*64,"mandate_change":change}
            row={"identifier":"120001","name":"Parag Parikh Large Cap Fund - Direct Plan - Growth",
                 "isin_growth":"INF123456789","qualified":False}
            linked=d.linked_mandates([receipt],{"funds":[{"items":[row]}]},connect,instant)
            self.assertEqual(len(linked),1)
            self.assertEqual(linked[0]["scheme_code"],"120001")
            self.assertFalse(linked[0]["qualified"])

    def test_saved_public_document_resumes_without_chatgpt_allowance(self):
        now=datetime(2026,11,28,1,tzinfo=timezone.utc)
        identity="INE002A01018"
        url="https://www.nseindia.com/filing.html"
        with TemporaryDirectory() as tmp,patch.object(d,"enabled",return_value=False),patch.object(d,"document_permitted",return_value=True):
            path=Path(tmp)/"research.sqlite"
            def connect():return sqlite3.connect(path)
            research_documents.remember(connect,[identity],[url],now)
            self.assertTrue(d.work_available(connect,now))
            report={"status":"NO_SUPPORTED_CANDIDATES","research_date":now.date().isoformat(),"stocks":[],"funds":[]}
            self.assertTrue(d.refresh(report,connect,now,runner=lambda *a,**k: self.fail("AI called"),
                                      loader=lambda _: ("text/html",f"<p>{identity}</p>".encode())))
            saved=research_documents.current(connect,[identity],now)
            self.assertEqual(saved[0][2],"RETRIEVED")
            self.assertEqual(saved[0][5] is not None,True)
            d.attach(report,connect,now)
            self.assertEqual(report["source_discovery"]["document_receipts"][0]["status"],"HTML_IDENTITY_MENTION_ONLY")

    def test_amc_notice_search_requires_official_source_grant(self):
        official="https://www.dspim.com/media/pages/downloads/1b7885e7cb-1778074198/20.-notice-cum-addendum-to-sid-kim-change-in-benchmark-and-fund-manager.pdf"
        with patch("app.official_amc_factsheet.permitted",return_value=False):
            self.assertNotIn("dspim.com",d.source_domains("SCHEME_MANDATE"))
            self.assertFalse(d.document_url(official))
        with patch("app.official_amc_factsheet.permitted",return_value=True):
            self.assertIn("dspim.com",d.source_domains("SCHEME_MANDATE"))
            self.assertNotIn("dspim.com",d.source_domains("ANNUAL_AUDITED"))
            self.assertTrue(d.document_url(official))
            self.assertFalse(d.document_url("https://www.dspim.com/other.pdf"))

    def test_allowlisted_links_only(self):
        self.assertEqual(d.links(["https://www.nseindia.com/filing.pdf","https://nseindia.com.evil.test/a",
            "https://amfiindia.com@evil.test/a","http://sebi.gov.in/a","https://sebi.gov.in/a?token=secret",
            "https://www.nseindia.com/filing.pdf"]),["https://www.nseindia.com/filing.pdf"])
        approved="https://nsearchives.nseindia.in/corporate/filing.html"
        self.assertTrue(d.document_url(approved))
        self.assertFalse(d.document_url(approved.replace("nsearchives","private")))
        self.assertFalse(d.document_url(approved.replace(".in/",".in.evil.test/")))

    def test_multi_amc_notice_domains_require_official_source_grant(self):
        ppfas="https://amc.ppfas.com/downloads/notice/benchmark-change.pdf"
        iti="https://www.itiamc.com/downloads/benchmark-change.pdf"
        with patch("app.official_amc_factsheet.permitted",return_value=False):
            self.assertFalse(d.document_url(ppfas))
            self.assertFalse(d.document_url(iti))
        with patch("app.official_amc_factsheet.permitted",return_value=True):
            self.assertTrue(d.document_url(ppfas))
            self.assertTrue(d.document_url(iti))
            self.assertIn("amc.ppfas.com",d.source_domains("SCHEME_MANDATE"))
            self.assertIn("itiamc.com",d.source_domains("SCHEME_MANDATE"))
            self.assertFalse(d.document_url(ppfas.replace(".com/",".com.evil.test/")))
    def test_only_citations_from_complete_response(self):
        links=[]
        p.parse_stream(['data: {"type":"response.output_text.delta","delta":"ok"}',
            'data: {"type":"response.completed","response":{"output":[{"type":"message","content":[{"type":"output_text","annotations":[{"type":"url_citation","url":"https://sebi.gov.in/filing.pdf"}]}]}]}}'],source_links=links)
        self.assertEqual(links,["https://sebi.gov.in/filing.pdf"])
    def test_included_only_overrides_paid_switch_and_requires_free_confirmation(self):
        with patch.dict("os.environ",{"ATLAS_AI_INCLUDED_ONLY":"true","ATLAS_EXTERNAL_AI_ALLOWED":"true","ATLAS_GEMINI_ENABLED":"true",
            "ATLAS_GEMINI_FREE_TIER_CONFIRMED":"false","ATLAS_OPENAI_ENABLED":"true","ATLAS_OPENAI_RPM":"1","ATLAS_OPENAI_RPD":"1","ATLAS_PAID_AI_ALLOWED":"true"}):
            self.assertEqual(ai._configuration_status("GEMINI"),"FREE_TIER_CONFIRMATION_REQUIRED")
            self.assertEqual(ai._configuration_status("OPENAI"),"PAID_DISABLED")

    def test_receipt_records_exact_visible_identity_without_verifying_figures(self):
        from datetime import datetime,timezone
        now=datetime(2026,11,28,tzinfo=timezone.utc)
        url="https://www.nseindia.com/filing.html"
        ids=["INE002A01018","123456","789012"]
        data=b"<script>789012</script><p>INE002A01018 1234567</p>"
        v=d.document_receipt(url,ids,now,lambda u:("text/html",data))
        self.assertEqual(v["mentioned_identities"],["INE002A01018"])
        self.assertFalse(v["financial_facts_verified"])
        self.assertEqual(v["bytes"],len(data))
        self.assertIsNone(d.document_receipt("https://private.nseindia.com/filing.pdf",ids,now,lambda u:("application/pdf",b"%PDF-1.4")))
        self.assertIsNone(d.document_receipt(url,ids,now,lambda u:("application/pdf",b"not a pdf")))
        v=d.document_receipt(url,ids,now,lambda u:("application/pdf",b"%PDF-1.4"))
        self.assertEqual(v["status"],"PDF_BYTES_ONLY")
        self.assertFalse(v["financial_facts_verified"])

    def test_partial_document_search_reuses_leads_and_tries_next_document(self):
        import tempfile, sqlite3
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        now=datetime(2026,11,28,1,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
                "stocks":[{"isin":"INE002A01018","qualified":False}],"funds":[]}
        first="https://www.nseindia.com/filing.pdf"
        second="https://portal.amfiindia.com/spages/123.pdf"
        calls=[]
        def runner(*args,source_links,allowed_domains):
            source_links.extend([first,second]);calls.append("SEARCH")
        def loader(url):
            calls.append(url)
            return ("application/pdf",b"%PDF-1.4") if url==second else ("text/html",b"")
        with tempfile.TemporaryDirectory() as tmp,patch.object(d,"enabled",return_value=True),patch.object(d,"document_permitted",return_value=True),patch.object(d.ai_budgets,"reserve",return_value=True):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(d.refresh(report,connect,now,runner,loader))
            d.attach(report,connect,now)
            self.assertEqual(report["source_discovery"]["document_status"],"AWAITING_DOCUMENT_RECEIPT")
            self.assertTrue(d.refresh(report,connect,now+timedelta(minutes=15),runner,loader))
            self.assertEqual(calls,["SEARCH",first,second])
            d.attach(report,connect,now+timedelta(minutes=15))
            self.assertEqual(report["source_discovery"]["document_receipts"][0]["url"],second)
            self.assertFalse(report["source_discovery"]["document_receipts"][0]["financial_facts_verified"])

    def test_publisher_cooldown_crosses_date_and_falls_back_to_other_publisher(self):
        start=datetime(2026,11,28,23,tzinfo=timezone.utc)
        first="https://www.nseindia.com/first.pdf"
        duplicate="https://www.nseindia.in/second.pdf"
        fallback="https://sebi.gov.in/fallback.pdf"
        recognized="https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_1_01012026101010_iXBRL_WEB.html"
        identity="INE002A01018"
        calls=[]
        def runner(*args,source_links,allowed_domains):
            source_links.extend([first,duplicate,recognized,fallback]);calls.append("SEARCH")
        def loader(url):
            calls.append(url)
            if url==first:
                request=httpx.Request("GET",url)
                response=httpx.Response(429,request=request,headers={"Retry-After":"86400"})
                response.raise_for_status()
            return "text/html",f"<p>{identity}</p>".encode()
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
                "stocks":[{"isin":identity,"qualified":False}],"funds":[]}
        with TemporaryDirectory() as tmp,patch.object(d,"enabled",return_value=True),patch.object(d,"document_permitted",return_value=True),patch.object(d.ai_budgets,"reserve",side_effect=[True,False]):
            db_path=Path(tmp)/"queue.sqlite"
            def connect():return sqlite3.connect(db_path)
            self.assertTrue(d.refresh(report,connect,start,runner,loader))
            report["research_date"]="2026-11-29"
            later=start+timedelta(hours=6)
            self.assertTrue(d.refresh(report,connect,later,runner,loader))
            self.assertEqual(calls,["SEARCH",first,fallback])
            d.attach(report,connect,later)
            output=report["source_discovery"]
            self.assertEqual(output["workflow"]["publisher_blocked"],4)
            self.assertEqual(output["workflow"]["delegated"],1)
            self.assertEqual(output["document_receipts"][0]["mentioned_identities"],[identity])
            with patch.object(d,"document_permitted",return_value=False):
                d.attach(report,connect,later)
                self.assertEqual(report["source_discovery"]["links"],[])

    def test_queue_reclaims_interrupted_work_and_records_document_revision(self):
        start=datetime(2026,11,28,23,tzinfo=timezone.utc)
        url="https://sebi.gov.in/filing.pdf"
        ids=["INE002A01018"]
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"queue.sqlite"
            def connect():return sqlite3.connect(path)
            research_documents.remember(connect,ids,[url],start)
            lost=research_documents.claim(connect,ids,start,d.generic_permitted)
            self.assertIsNone(research_documents.claim(connect,ids,start+timedelta(minutes=1),d.generic_permitted))
            later=start+research_documents.LEASE
            active=research_documents.claim(connect,ids,later,d.generic_permitted)
            receipt=d.document_receipt(url,ids,later,lambda _: ("application/pdf",b"%PDF-first"))
            self.assertFalse(research_documents.finish(connect,lost,later,receipt))
            self.assertTrue(research_documents.finish(connect,active,later,receipt))
            revision_day=later+timedelta(days=1)
            revision=research_documents.claim(connect,ids,revision_day,d.generic_permitted)
            new=d.document_receipt(url,ids,revision_day,lambda _: ("application/pdf",b"%PDF-changed"))
            self.assertTrue(research_documents.finish(connect,revision,revision_day,new))
            with closing(connect()) as db:
                rows=db.execute("SELECT sha256 FROM public_research_document_versions").fetchall()
            self.assertCountEqual(rows,[(receipt["sha256"],),(new["sha256"],)])

    def test_document_pacing_is_per_publisher_with_short_global_spacing(self):
        start=datetime(2026,11,28,23,tzinfo=timezone.utc)
        first="https://sebi.gov.in/first.pdf"
        same="https://sebi.gov.in/second.pdf"
        other="https://amfiindia.com/third.pdf"
        ids=["INE002A01018"]
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"queue.sqlite"
            def connect():return sqlite3.connect(path)
            research_documents.remember(connect,ids,[first,same,other],start)
            work=research_documents.claim(connect,ids,start,d.generic_permitted)
            self.assertEqual(work[0],first)
            receipt=d.document_receipt(first,ids,start,lambda _: ("application/pdf",b"%PDF-first"))
            self.assertTrue(research_documents.finish(connect,work,start,receipt))
            self.assertIsNone(research_documents.claim(connect,ids,start+timedelta(seconds=30),d.generic_permitted))
            next_work=research_documents.claim(connect,ids,start+timedelta(minutes=1),d.generic_permitted)
            self.assertEqual(next_work[0],other)
            self.assertTrue(research_documents.finish(connect,next_work,start+timedelta(minutes=1),
                d.document_receipt(other,ids,start,lambda _: ("application/pdf",b"%PDF-other"))))
            self.assertIsNone(research_documents.claim(connect,ids,start+timedelta(minutes=2),d.generic_permitted))
            self.assertEqual(research_documents.claim(connect,ids,start+timedelta(hours=6),d.generic_permitted)[0],same)

    def test_document_claim_reaches_permitted_lead_beyond_display_limit(self):
        start=datetime(2026,11,28,23,tzinfo=timezone.utc)
        identity="INE002A01018"
        denied=[f"https://sebi.gov.in/denied-{i:03d}.pdf" for i in range(130)]
        eligible="https://amfiindia.com/eligible.pdf"
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"queue.sqlite"
            def connect():return sqlite3.connect(path)
            research_documents.remember(connect,[identity],[*denied,eligible],start)
            self.assertEqual(len(research_documents.current(connect,[identity],start)),120)
            work=research_documents.claim(connect,[identity],start,lambda url:url==eligible)
            self.assertIsNotNone(work)
            self.assertEqual(work[0],eligible)
            receipt=d.document_receipt(eligible,[identity],start,lambda _: ("text/html",f"<p>{identity}</p>".encode()))
            self.assertTrue(research_documents.finish(connect,work,start,receipt))
            report={"status":"NO_SUPPORTED_CANDIDATES","research_date":start.date().isoformat(),"stocks":[],"funds":[]}
            with patch.object(d,"enabled",return_value=False),patch.object(d,"document_permitted",return_value=True):
                d.attach(report,connect,start)
            attached=report["source_discovery"]
            self.assertIn(eligible,attached["links"])
            self.assertEqual(attached["document_receipts"][0]["url"],eligible)

    def test_saved_research_resumes_beyond_first_120_identities(self):
        start=datetime(2026,11,28,23,tzinfo=timezone.utc)
        older=[f"INE{i:09d}" for i in range(1000)]
        last="INE999999999"
        blocked="https://sebi.gov.in/api/delegated"
        eligible="https://amfiindia.com/eligible.pdf"
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"queue.sqlite"
            def connect():return sqlite3.connect(path)
            research_documents.remember(connect,older,[blocked],start)
            research_documents.remember(connect,[last],[eligible],start)
            self.assertEqual(len(research_documents.pending_identities(connect,start)),1001)
            report={"status":"NO_SUPPORTED_CANDIDATES","research_date":start.date().isoformat(),"stocks":[],"funds":[]}
            with patch.object(d,"enabled",return_value=False),patch.object(d,"document_permitted",return_value=True):
                self.assertTrue(d.refresh(report,connect,start,loader=lambda _: ("text/html",f"<p>{last}</p>".encode())))
                d.attach(report,connect,start)
            self.assertEqual(report["source_discovery"]["document_receipts"][0]["mentioned_identities"],[last])

    def test_search_batch_keeps_citations_with_one_exact_identity(self):
        now=datetime(2026,11,28,1,tzinfo=timezone.utc)
        first="119250"
        second="122639"
        url="https://amfiindia.com/disclosure.pdf"
        targets={(first,"SCHEME_TER"):0,(first,"SCHEME_MANDATE"):1,
                 (second,"SCHEME_TER"):2}
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"batch.sqlite"
            def connect():return sqlite3.connect(path)
            batch=research_documents.claim_search_batch(connect,targets,now)
            self.assertEqual({w[0] for w in batch},{first})
            self.assertEqual({w[1] for w in batch},{"SCHEME_TER","SCHEME_MANDATE"})
            for work in batch:
                self.assertTrue(research_documents.finish_search(connect,work,now,"LEADS_FOUND",[url],[url]))
            self.assertEqual(research_documents.targets_for_url(connect,url,now),[first])
            other=research_documents.claim_search_batch(connect,targets,now)
            self.assertEqual(len(other),1)
            self.assertEqual(other[0][0],second)

    def test_stock_filing_objectives_remain_individually_attributed(self):
        now=datetime(2026,11,28,1,tzinfo=timezone.utc)
        identity="INE002A01018"
        targets={(identity,"ANNUAL_AUDITED"):0,(identity,"QUARTERLY_FILING"):1}
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"filings.sqlite"
            def connect():return sqlite3.connect(path)
            first=research_documents.claim_search_batch(connect,targets,now)
            self.assertEqual(len(first),1)
            self.assertEqual(first[0][1],"ANNUAL_AUDITED")
            self.assertTrue(research_documents.finish_search(connect,first[0],now,"NO_OFFICIAL_CITATIONS",[]))
            self.assertEqual(research_documents.claim_search_batch(connect,targets,now)[0][1],"QUARTERLY_FILING")

    def test_alternate_receipt_projects_without_ai_or_native_filing(self):
        from app import publisher_integration as p, nse_financial_filings as filings
        instant=datetime(2026,12,9,5,tzinfo=timezone.utc)
        isin="INE002A01018"
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-12-09",
                "stocks":[{"isin":isin,"as_of":"2026-12-08","qualified":False}],"funds":[]}
        url="https://www.ril.com/sites/default/files/annual.pdf"
        receipt={"publisher":"RELIANCE","identity":isin,"objective":"ANNUAL_AUDITED",
                 "url":url,"root_url":url,"sha256":"a"*64,"retrieved_at":instant.isoformat(),
                 "status":"DOCUMENT_RECEIPT_ONLY","financial_facts_verified":False,"qualified":False,"bytes":123}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":"2026-12-09",
                  "_trusted_publisher_evidence":{"receipts":[receipt]}}
        with TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"receipt.sqlite")
            with (patch.object(p.p,"manifest",return_value=[{"publisher":"RELIANCE","identity":isin,
                        "objective":"ANNUAL_AUDITED","kind":"DOCUMENT","url":url}]),
                  patch.object(filings,"permitted",return_value=False),
                  patch.object(d,"enabled",return_value=False)):
                d.attach(report,connect,instant,snapshot)
                self.assertEqual(report["source_discovery"]["document_receipts"][0]["origin"],"TRUSTED_PUBLISHER_ADAPTER")
                self.assertFalse(report["source_discovery"]["document_receipts"][0]["financial_facts_verified"])
                self.assertEqual(p.select(snapshot["_trusted_publisher_evidence"],isin,"ANNUAL_AUDITED",instant),[])
            with patch.object(p.p,"manifest",return_value=[]):
                self.assertEqual(d.alternate_document_receipts(report,snapshot,instant),[])

    def test_native_document_receipt_uses_current_typed_cache_without_search(self):
        from app import nse_financial_filings as filings,company_reports,automatic_company_evidence as company
        instant=datetime(2026,11,28,1,tzinfo=timezone.utc)
        isin="INE002A01018"
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
                "stocks":[{"isin":isin,"as_of":"2026-11-27","qualified":False}]}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":"2026-11-28","sections":[]}
        filing={"isin":isin,"scope":"CONSOLIDATED","units":"INR_CRORE","period":"2026-09-30",
                "source_sha256":"b"*64,"source_url":"https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_1_01012026101010_iXBRL_WEB.html",
                "retrieved_at":instant.isoformat()}
        with TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"receipt.sqlite")
            with (patch.object(filings,"permitted",return_value=True),
                  patch.object(filings,"annual_manifest",return_value={}),
                  patch.object(filings,"cached_current_quarters",return_value={isin:filing}),
                  patch.object(company_reports,"entries",return_value=[]),
                  patch.object(company,"identify_priority",return_value=[]),
                  patch.object(d,"enabled",return_value=False)):
                d.attach(report,connect,instant,snapshot)
                receipts=report["source_discovery"]["document_receipts"]
                self.assertEqual(len(receipts),1)
                self.assertEqual(receipts[0]["origin"],"NATIVE_FILING_ADAPTER")
                self.assertEqual(receipts[0]["sha256"],filing["source_sha256"])
                self.assertFalse(receipts[0]["financial_facts_verified"])
                filing["retrieved_at"]=(instant-timedelta(days=8)).isoformat()
                self.assertEqual(d.native_document_receipts(report,snapshot,connect,instant),[])
                self.assertEqual(d.native_document_receipts(report,{**snapshot,"scope":"PRIVATE"},connect,instant),[])

    def test_native_annual_receipt_not_dependent_on_projected_watch_objects(self):
        from app import nse_financial_filings as filings,company_reports,automatic_company_evidence as company
        instant=datetime(2026,11,28,1,tzinfo=timezone.utc)
        isin="INE002A01018"
        url="https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_1_01012026101010_iXBRL_WEB.html"
        annual={"isin":isin,"period":"2026-03-31","source_url":url,"source_sha256":"a"*64,
                "scope":"CONSOLIDATED","units":"INR_CRORE","year_to_date_start":"2025-04-01",
                "year_to_date_audit_status":"Audited","cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR",
                    "component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":100},
                "retrieved_at":instant.isoformat(),"status":"REPORTED_ANNUAL_FILING","qualified":False,
                "acquisition_method":filings.ANNUAL_ARCHIVE_METHOD}
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
                "stocks":[{"isin":isin,"as_of":"2026-11-27","qualified":False}]}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":"2026-11-28","sections":[]}
        with TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"receipt.sqlite")
            with (patch.object(filings,"permitted",return_value=True),
                  patch.object(filings,"annual_manifest",return_value={isin:(datetime(2026,3,31).date(),url)}),
                  patch.object(filings,"cached_current_quarters",return_value={}),
                  patch.object(filings,"cached_current_annuals",return_value={isin:annual}) as cached,
                  patch.object(company_reports,"entries",return_value=[]),
                  patch.object(company,"identify_priority",return_value=[]),
                  patch.object(d,"enabled",return_value=False)):
                d.attach(report,connect,instant,snapshot)
                cached.assert_called_once_with(connect,instant,{isin})
                receipt=report["source_discovery"]["document_receipts"][0]
                self.assertEqual(receipt["role"],"ANNUAL_AUDITED")
                self.assertFalse(receipt["financial_facts_verified"])
                self.assertFalse(receipt["qualified"])
                with patch.object(filings,"annual_manifest",return_value={}):
                    self.assertEqual(d.native_document_receipts(report,snapshot,connect,instant),[])

    def test_official_cross_check_withholds_same_period_document_variants(self):
        from app import company_reports,nse_financial_filings
        instant=datetime(2026,11,28,1,tzinfo=timezone.utc)
        isin="INE002A01018"
        report={"stocks":[{"isin":isin}]}
        url="https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_1_01012026101010_iXBRL_WEB.html"
        filing={"status":"REPORTED_CONSOLIDATED_FILING","isin":isin,"scope":"CONSOLIDATED","period":"2026-09-30",
                "source_sha256":"b"*64,"source_url":url,"retrieved_at":instant.isoformat(),
                "comparison":{"status":"WITHIN_ILLUSTRATIVE_TOLERANCE","profit_comparison":{"status":"ONE_REPORTED_BASIS_WITHIN_TOLERANCE"}}}
        rows=[("LONG_TERM",{"isin":isin,"independent_financial_evidence":filing})]
        with patch.object(nse_financial_filings,"permitted",return_value=True),patch.object(company_reports,"entries",return_value=rows):
            checks=d.official_cross_checks(report,{},instant)
            self.assertEqual(checks[0]["status"],"CORROBORATED_REPORTED_QUARTER")
            self.assertFalse(checks[0]["qualified"])
            rows.append(("SHORT_TERM",{"isin":isin,"independent_financial_evidence":dict(filing,source_sha256="c"*64)}))
            checks=d.official_cross_checks(report,{},instant)
            self.assertEqual(checks,[{"identity":isin,"period":"2026-09-30","status":"CONFLICT_REVIEW","qualified":False}])

    def test_watch_research_claims_outrank_background_without_starvation(self):
        now=datetime(2026,11,28,1,tzinfo=timezone.utc)
        current=[("INE002A01018","ANNUAL_AUDITED"),("INE009A01021","QUARTERLY_FILING"),
                 ("INE242A01010","ANNUAL_AUDITED")]
        broad=("INE001A01010","ANNUAL_AUDITED")
        targets={broad:2,**{key:1 for key in current}}
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"priority.sqlite"
            def connect():return sqlite3.connect(path)
            claimed=[]
            for _ in range(4):
                batch=research_documents.claim_search_batch(connect,targets,now)
                self.assertEqual(len(batch),1)
                key=batch[0][:2]
                claimed.append(key)
                self.assertTrue(research_documents.finish_search(connect,batch[0],now,"NO_OFFICIAL_CITATIONS",[]))
            self.assertEqual(claimed,[current[0],current[1],broad,current[2]])
