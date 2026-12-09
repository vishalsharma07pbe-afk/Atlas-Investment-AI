import json,sqlite3,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from app import official_amfi_ssd as s,official_amfi_ter as t
NOW=datetime(2026,11,29,5,tzinfo=timezone.utc)
URL="https://portal.amfiindia.com/spages/SSD_11826.pdf"
TEXT="""SCHEME SUMMARY DOCUMENT
28 ISINs Regular Plan - Growth - INF174V01697, Direct Plan - Growth - INF174V01721, Direct - IDCW - INF174V01739
29 AMFI Codes (To be phased out) Regular Plan - Growth - 146551, Direct - Growth - 146549, Direct Plan - IDCW - 146550
30 SEBI Codes MAHM/O/E /LCF/18/09/0009
31 Minimum Application Amount 1000
"""
class SSDTests(unittest.TestCase):
    def test_current_watch_priority_changes_only_due_document_order(self):
        other="https://portal.amfiindia.com/spages/SSD_14008.pdf"
        calls=[]
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                self.assertTrue(s.refresh_one({other:9,URL:9},NOW,
                    loader=lambda url:(calls.append(url) or b"%PDF-test"),
                    extractor=lambda _:s.parse_text(TEXT),
                    expected={other:{(146550,"INF174V01739")},URL:{(146549,"INF174V01721")}},
                    preferred_codes=("146549",)))
                self.assertEqual(calls,[URL])
                mapped,_=s.mapping({other:9,URL:9},NOW,
                    expected={other:{(146550,"INF174V01739")},URL:{(146549,"INF174V01721")}})
                self.assertEqual(mapped[(9,"MAHM/O/E/LCF/18/09/0009")]["scheme_code"],146549)
    def test_due_current_watch_precedes_older_failed_broad_document(self):
        broad="https://portal.amfiindia.com/spages/SSD_14008.pdf"
        calls=[]
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    s._table(db)
                    db.execute("INSERT INTO official_amfi_ssd VALUES(?,?,?,'UNAVAILABLE',NULL,NULL)",
                               (broad,9,(NOW-timedelta(days=2)).timestamp()))
                self.assertTrue(s.refresh_one({broad:9,URL:9},NOW,
                    loader=lambda url:(calls.append(url) or b"%PDF-test"),
                    extractor=lambda _:s.parse_text(TEXT),
                    expected={broad:{(146550,"INF174V01739")},URL:{(146549,"INF174V01721")}},
                    preferred_codes=("146549",)))
                self.assertEqual(calls,[URL])
    def test_fee_identity_digest_follows_its_document_across_coverage_changes(self):
        identity=s.parse_text(TEXT)
        first={"amc_id":9,"url":URL,"source_hash":"a"*64,"payload":json.dumps(identity)}
        other="https://portal.amfiindia.com/spages/SSD_14008.pdf"
        second={**first,"url":other,"source_hash":"b"*64,"payload":json.dumps({
            **identity,"scheme_code":146550,"isin_growth":"INF174V01739","nsdl_scheme_code":"MAHM/O/E/LCF/18/09/0010"})}
        sources={URL:9,other:9}
        key=(9,"146549")
        original=s._match_documents([first],sources,None)[1][key]
        expanded=s._match_documents([second,first],sources,None)[1]
        self.assertEqual(expanded[key],original)
        self.assertNotEqual(expanded[(9,"146550")],original)
        self.assertNotEqual(s._match_documents([{**first,"source_hash":"c"*64}],sources,None)[1][key],original)
        self.assertEqual(s._match_documents([first,{**first,"url":other}],sources,None),({},{}))
    def test_exact_labels_and_rejection(self):
        result=s.parse_text(TEXT)
        self.assertEqual(result["scheme_code"],146549)
        self.assertEqual(result["isin_growth"],"INF174V01721")
        self.assertEqual(result["nsdl_scheme_code"],"MAHM/O/E/LCF/18/09/0009")
        self.assertEqual(s.parse_text(TEXT+"\n"+TEXT),result)
        for bad in (TEXT.replace("Direct - Growth - 146549","Direct - IDCW - 146549"),TEXT.replace("30 SEBI Codes MAHM/O/E /LCF/18/09/0009","30 SEBI Codes NA"),TEXT.replace("Direct - Growth - 146549","Direct - Growth - 146549, Direct - Growth - 146552")):
            with self.assertRaises(ValueError):s.parse_text(bad)
        self.assertFalse(s.valid_url("https://portal.amfiindia.com.evil.test/spages/SSD_11826.pdf"))

    def test_identifier_first_layout_requires_exact_direct_growth_label(self):
        reversed_codes=TEXT.replace("Regular Plan - Growth - 146551, Direct - Growth - 146549, Direct Plan - IDCW - 146550",
                                    "146549-Direct Plan - Growth Option; 146550-Direct Plan - IDCW; 146551-Regular Plan - Growth")
        self.assertEqual(s.parse_text(reversed_codes),s.parse_text(TEXT))
        conflicting=reversed_codes.replace("146551-Regular Plan - Growth","146551-Direct Plan - Growth")
        unlabeled=reversed_codes.replace("146549-Direct Plan - Growth Option","146549")
        for bad in (conflicting,unlabeled):
            with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
                s.parse_text(bad)

    def test_unlabelled_lists_can_only_confirm_an_exact_independent_nav_pair(self):
        lists=TEXT.replace("Regular Plan - Growth - INF174V01697, Direct Plan - Growth - INF174V01721, Direct - IDCW - INF174V01739",
                           "INF174V01697, INF174V01739, INF174V01721,").replace(
                               "Regular Plan - Growth - 146551, Direct - Growth - 146549, Direct Plan - IDCW - 146550",
                               "146549,146550,146551,")
        pair={(146549,"INF174V01721")}
        self.assertEqual(s.parse_text(lists,expected=pair),s.parse_text(TEXT))
        for expected in ((),{(146553,"INF174V01721")},pair|{(146550,"INF174V01739")}):
            with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
                s.parse_text(lists,expected=expected)
        with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
            s.parse_text(lists.replace("146550","wrong code"),expected=pair)
    def test_unsupported_document_does_not_block_other_approved_documents(self):
        other="https://portal.amfiindia.com/spages/SSD_14008.pdf"
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            def fail(raw):raise ValueError("unsupported layout")
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                calls=[]
                def loader(url):calls.append(url);return b"%PDF-test"
                sources={URL:9,other:10}
                self.assertTrue(s.refresh_one(sources,NOW,loader,fail))
                self.assertFalse(s.refresh_one(sources,NOW+timedelta(minutes=1),loader,fail))
                self.assertTrue(s.refresh_one(sources,NOW+timedelta(minutes=15),loader,fail))
                self.assertEqual(calls,[URL,other])
                self.assertEqual(s.mapping(sources,NOW+timedelta(hours=1)),({},{}))
                diagnostic=s.acquisition_diagnostics(NOW+timedelta(minutes=16),sources)
                self.assertEqual(diagnostic["ssd_failure_counts"],{"EXTRACTION_FAILED":2})
                self.assertTrue(diagnostic["publisher_cooldown_active"])

    def test_pdf_reading_order_fallback_and_identity_conflict(self):
        from unittest.mock import Mock
        page=Mock()
        pdf=Mock(is_encrypted=False,pages=[page])
        with patch("pypdf.PdfReader",return_value=pdf):
            page.extract_text.side_effect=lambda extraction_mode: TEXT if extraction_mode=="plain" else "Unusable layout"
            self.assertEqual(s._extract(b"%PDF-test"),s.parse_text(TEXT))
            changed=TEXT.replace("146549","146548").replace("INF174V01721","INF174V01720")
            page.extract_text.side_effect=lambda extraction_mode: TEXT if extraction_mode=="layout" else changed
            with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
                s._extract(b"%PDF-test")
            page.extract_text.side_effect=lambda extraction_mode: TEXT if extraction_mode=="layout" else changed
            self.assertEqual(s._extract(b"%PDF-test",expected={(146549,"INF174V01721")}),s.parse_text(TEXT))

    def test_bounded_parser_failure_is_classified_without_document_content(self):
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                def invalid(_):raise ValueError("SSD_DIRECT_IDENTITY")
                self.assertTrue(s.refresh_one({URL:9},NOW,lambda _:b"%PDF-test",invalid))
                counts=s.acquisition_diagnostics(NOW+timedelta(minutes=1),{URL:9})["ssd_failure_counts"]
                self.assertEqual(counts,{"SSD_DIRECT_IDENTITY":1})
                with connect() as db:
                    self.assertEqual(db.execute("SELECT payload FROM official_amfi_ssd WHERE url=?",(URL,)).fetchone()[0],None)
            with patch.object(s.subprocess,"run",return_value=s.subprocess.CompletedProcess([],0,b'{"error":"SSD_SEBI_CODE"}\n')):
                with self.assertRaisesRegex(ValueError,"SSD_SEBI_CODE"):
                    s.parse_pdf(b"%PDF-test")

    def test_document_then_ter_shared_budget_and_exact_matching(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"amfi-ter-crosswalk.json";dbpath=Path(d)/"nav.sqlite"
            p.with_name("amfi-ssd-sources.json").write_text(json.dumps({"schema":s.VERSION,"authorization_attested":True,"sources":[{"amc_id":9,"url":URL}]}))
            def connect():
                db=sqlite3.connect(dbpath);db.row_factory=sqlite3.Row;return db
            original=s.refresh_one
            def refresh(sources,instant):
                return original(sources,instant,loader=lambda u:b"%PDF-test",extractor=lambda raw:s.parse_text(TEXT))
            response={"meta":{"page":1,"pageCount":1,"total":1},"data":[{"NSDLSchemeCode":"MAHM/O/E/LCF/18/09/0009","MF_ID":9,"Month":"11-2026","SchemeType_Desc":"Open Ended","TER_Date":"2026-11-28T00:00:00.000Z","D_BER":"0.30","D_BrokerageCost":"0.05","D_TransactionCost":"0.05","D_StatutoryLevies":"0.10","D_TER":"0.50"}]}
            calls=[]
            def loader(a,m):calls.append((a,m));return json.dumps(response).encode()
            with patch.object(s,"permitted",return_value=True),patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect),patch.object(s,"refresh_one",side_effect=refresh):
                self.assertEqual(t.refresh(NOW,loader,p),0)
                self.assertEqual(t.refresh(NOW+timedelta(minutes=1),loader,p),0)
                self.assertEqual(t.refresh(NOW+timedelta(minutes=15),loader,p),1)
                self.assertEqual(calls,[(9,"11-2026")])
                data=t.read(NOW.date(),p)
                self.assertEqual(data["crosswalk_status"],"AUTHORIZED_DOCUMENT_CROSSWALK_LOADED")
                self.assertEqual(data["items"]["146549"]["isin_growth"],"INF174V01721")
                p.with_name("amfi-ssd-sources.json").unlink()
                self.assertEqual(t.read(NOW.date(),p)["items"],{})

    def test_directory_leads_are_exact_and_cannot_admit_a_different_document(self):
        raw=b"AMC_ID,MF_ID,MF_NAME\n9,11826,Untrusted name\n10,14008,Another\n11,14008,Ambiguous\n"
        self.assertEqual(s.directory_rows(raw),{"11826":9})
        with self.assertRaises(ValueError):s.directory_rows(b"MF_ID,MF_NAME\n11826,Wrong\n")
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                self.assertTrue(s.refresh_one({URL:9},NOW,lambda u:b"%PDF-test",lambda _:s.parse_text(TEXT),expected={URL:{(123456,"INF174V01721")}}))
                self.assertEqual(s.mapping({URL:9},NOW+timedelta(minutes=1),expected={URL:{(146549,"INF174V01721")}}),({},{}))

    def test_missing_document_preserves_rotation(self):
        import httpx
        other="https://portal.amfiindia.com/spages/SSD_14008.pdf"
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def loader(url):
                calls.append(url)
                if url==URL:httpx.Response(404,request=httpx.Request("GET",url)).raise_for_status()
                return b"%PDF-test"
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                sources={URL:9,other:10}
                self.assertTrue(s.refresh_one(sources,NOW,loader,lambda raw:s.parse_text(TEXT)))
                self.assertFalse(s.refresh_one(sources,NOW+timedelta(minutes=1),loader))
                self.assertTrue(s.refresh_one(sources,NOW+timedelta(minutes=15),loader,lambda raw:s.parse_text(TEXT)))
                self.assertEqual(calls,[URL,other])

    def test_stale_identity_does_not_block_another_document_for_ter_turn(self):
        other = "https://portal.amfiindia.com/spages/SSD_14008.pdf"
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder) / "nav.sqlite")
                db.row_factory = sqlite3.Row
                return db
            sources = {URL: 9, other: 10}
            expected = {URL: {(146549, "INF174V01721")}, other: {(146549, "INF174V01721")}}
            calls = []
            def loader(url):
                calls.append(url)
                return b"%PDF-test"
            with patch.object(s, "permitted", return_value=True), patch.object(s.nav_catalog, "_connect", side_effect=connect):
                self.assertTrue(s.refresh_one(sources, NOW, loader, lambda _: s.parse_text(TEXT), expected=expected))
                expected[URL] = {(146549, "INF174V01697")}
                self.assertTrue(s.refresh_one(sources, NOW+timedelta(minutes=15), loader, lambda _: s.parse_text(TEXT), expected=expected))
                self.assertEqual(calls, [URL, other])

    def test_backend_identity_join_without_python_nav_catalog(self):
        from app import fund_disclosures as fd
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            row={"scheme_code":146549,"isin_growth":"INF174V01721","scheme_name":"Test Direct Growth",
                "nav_date":"2026-11-27","amfi_metadata_date":"2026-11-27","amfi_plan":"DIRECT","amfi_option":"GROWTH",
                "category":"Open Ended Schemes(Equity Scheme - Large Cap Fund)","observations":700,"sources":["AMFI","MFAPI"],"nav":100}
            calls=[]
            def loader(path):
                category=path.split("=")[-1];calls.append(category)
                return {"category":category,"comparison_date":"2026-11-27","items":[row] if category=="LARGE_CAP" else []}
            with patch.object(s,"automatic_permitted",return_value=True),patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    fd._table(db);s._directory_table(db)
                    db.execute("INSERT INTO official_amfi_ssd_directory VALUES(1,?,'AVAILABLE',?,?)",(NOW.timestamp(),"a"*64,json.dumps({"11826":9})))
                    payload={"scheme_code":"146549","isin":row["isin_growth"],"plan":"DIRECT","category":"Large Cap Fund","fund_id":"11826","source":fd.SOURCE}
                    db.execute("INSERT INTO fund_disclosure_snapshot VALUES(?,?,?)",("146549",json.dumps(payload),NOW.isoformat()))
                s.refresh_identities(NOW,loader)
                self.assertEqual(calls,["LARGE_CAP","MID_CAP","SMALL_CAP","AGGRESSIVE_HYBRID","CORPORATE_BOND"])
                self.assertEqual(s.automatic_sources(NOW),({URL:9},{URL:{(146549,row["isin_growth"])}}))
                diagnostic=s.acquisition_diagnostics(NOW)
                self.assertEqual(diagnostic["identity_count"],1)
                self.assertEqual(diagnostic["directory_status"],"AVAILABLE")
                self.assertEqual(diagnostic["ssd_attempt_counts"],{})
                with connect() as db:
                    payload["isin"]="INF174V01697"
                    db.execute("UPDATE fund_disclosure_snapshot SET payload=?",(json.dumps(payload),))
                self.assertEqual(s.automatic_sources(NOW),({},{}))
                self.assertEqual(s.automatic_sources(NOW+timedelta(hours=7)),({},{}))
                with connect() as db:
                    self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='nav_schemes'").fetchone())

    def test_parsed_official_document_survives_expired_secondary_discovery(self):
        from app import fund_disclosures as fd
        later=NOW+timedelta(days=3)
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"automatic_permitted",return_value=True),patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    fd._table(db);s._table(db);s._directory_table(db);s._identity_table(db)
                    db.execute("INSERT INTO official_amfi_ssd_directory VALUES(1,?,'AVAILABLE',?,?)",
                               (NOW.timestamp(),"a"*64,json.dumps({"11826":9})))
                    db.execute("INSERT INTO fund_disclosure_snapshot VALUES(?,?,?)",
                               ("146549",json.dumps({"scheme_code":"146549","isin":"INF174V01721",
                                "plan":"DIRECT","category":"Large Cap Fund","fund_id":"11826","source":fd.SOURCE}),NOW.isoformat()))
                    db.execute("INSERT INTO official_amfi_ssd VALUES(?,?,?,'AVAILABLE',?,?)",
                               (URL,9,NOW.timestamp(),"b"*64,json.dumps(s.parse_text(TEXT))))
                    db.execute("INSERT INTO official_amfi_ssd_identities VALUES(?,?,?,?)",
                               ("LARGE_CAP",later.timestamp(),"AVAILABLE",json.dumps([{"scheme_code":146549,
                                "isin_growth":"INF174V01721","nav_date":later.date().isoformat(),
                                "category":"large cap fund"}])))
                self.assertEqual(s.automatic_sources(later),({},{}))
                with connect() as db:
                    self.assertEqual(s.identity_rows(db,later),{146549:("INF174V01721","large cap fund")})
                sources,expected=s.reusable_sources(later)
                self.assertEqual((sources,expected),({URL:9},{URL:{(146549,"INF174V01721")}}))
                self.assertIn((9,"MAHM/O/E/LCF/18/09/0009"),s.mapping(sources,later,expected=expected)[0])
                with connect() as db:
                    db.execute("UPDATE official_amfi_ssd_identities SET payload=?",
                               (json.dumps([{"scheme_code":146549,"isin_growth":"INF174V01697",
                                "nav_date":later.date().isoformat(),"category":"large cap fund"}]),))
                self.assertEqual(s.reusable_sources(later),({},{}))
                with connect() as db:
                    db.execute("UPDATE official_amfi_ssd_identities SET payload=?",
                               (json.dumps([{"scheme_code":146549,"isin_growth":"INF174V01721",
                                "nav_date":later.date().isoformat(),"category":"large cap fund"}]),))
                    db.execute("UPDATE official_amfi_ssd_directory SET payload=?",(json.dumps({"11826":10}),))
                self.assertEqual(s.reusable_sources(later),({},{}))

    def test_legacy_identity_sample_refreshes_when_exact_feed_is_available(self):
        later=NOW+timedelta(hours=1)
        calls=[]
        def loader(path):
            category=path.split("=")[-1];calls.append(category)
            return {"category":category,"source":"OFFICIAL_AMFI_EXACT_NAV",
                    "status":"EXACT_CURRENT_IDENTITIES","items":[
                        {"scheme_code":code,"isin_growth":isin,"amfi_plan":"DIRECT","amfi_option":"GROWTH",
                         "nav_date":later.date().isoformat(),"amfi_metadata_date":later.date().isoformat()}
                        for code,isin in ((146549,"INF174V01721"),(148353,"INF000000001"))] if category=="LARGE_CAP" else []}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(s,"automatic_permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    s._identity_table(db)
                    db.execute("INSERT INTO official_amfi_ssd_identities VALUES(?,?,?,?)",
                               ("LARGE_CAP",NOW.timestamp(),"AVAILABLE",json.dumps([{"scheme_code":146549,
                                "isin_growth":"INF174V01721","nav_date":NOW.date().isoformat(),
                                "category":"large cap fund"}])))
                s.refresh_identities(later,loader)
                with connect() as db:
                    row=db.execute("SELECT payload FROM official_amfi_ssd_identities WHERE category='LARGE_CAP'").fetchone()
                    values=json.loads(row[0])
                    self.assertEqual({v["scheme_code"] for v in values},{146549,148353})
                    self.assertEqual({v["feed_source"] for v in values},{"OFFICIAL_AMFI_EXACT_NAV"})
                calls.clear();s.refresh_identities(later+timedelta(minutes=1),loader)
                self.assertNotIn("LARGE_CAP",calls)

    def test_automatic_sources_preserves_later_exact_schemes_in_one_category(self):
        from app import fund_disclosures as fd
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            nav=[];directory={}
            for i in range(61):
                code=146549+i;isin=f"INF{i:09d}";fund=str(11826+i)
                directory[fund]=9
                nav.append({"scheme_code":code,"isin_growth":isin,"scheme_name":f"Public {i} Direct Growth",
                    "nav_date":"2026-11-27","amfi_metadata_date":"2026-11-27","amfi_plan":"DIRECT","amfi_option":"GROWTH",
                    "category":"Open Ended Schemes(Equity Scheme - Large Cap Fund)","observations":700,
                    "sources":["AMFI"],"nav":100})
            def loader(path):
                category=path.split("=")[-1]
                return {"category":category,"source":"OFFICIAL_AMFI_EXACT_NAV","status":"EXACT_CURRENT_IDENTITIES",
                    "items":[{"scheme_code":r["scheme_code"],"isin_growth":r["isin_growth"],
                        "nav_date":r["nav_date"],"amfi_metadata_date":r["amfi_metadata_date"],
                        "amfi_plan":"DIRECT","amfi_option":"GROWTH"} for r in nav] if category=="LARGE_CAP" else []}
            with patch.object(s,"automatic_permitted",return_value=True),patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    fd._table(db);s._directory_table(db)
                    db.execute("INSERT INTO official_amfi_ssd_directory VALUES(1,?,'AVAILABLE',?,?)",
                               (NOW.timestamp(),"a"*64,json.dumps(directory)))
                    for i,row in enumerate(nav):
                        fund=str(11826+i)
                        payload={"scheme_code":str(row["scheme_code"]),"isin":row["isin_growth"],
                                 "plan":"DIRECT","category":"Large Cap Fund","fund_id":fund,"source":fd.SOURCE}
                        db.execute("INSERT INTO fund_disclosure_snapshot VALUES(?,?,?)",
                                   (str(row["scheme_code"]),json.dumps(payload),NOW.isoformat()))
                s.refresh_identities(NOW,loader)
                sources,expected=s.automatic_sources(NOW)
                self.assertEqual(len(sources),61)
                last="https://portal.amfiindia.com/spages/SSD_11886.pdf"
                self.assertEqual(expected[last],{(146609,"INF000000060")})

    def test_extended_identity_collection_rotates_without_dropping_exact_scope(self):
        from app import fund_disclosures as fd
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            flexi={"scheme_code":146549,"isin_growth":"INF174V01721","scheme_name":"Public Direct Growth",
                "nav_date":"2026-11-27","amfi_metadata_date":"2026-11-27","amfi_plan":"DIRECT","amfi_option":"GROWTH",
                "category":"Open Ended Schemes(Equity Scheme - Flexi Cap Fund)","observations":750,"sources":["AMFI"],"nav":100}
            calls=[]
            def loader(path):
                category=path.split("=")[-1];calls.append(category)
                return {"category":category,"comparison_date":"2026-11-27","items":[flexi] if category=="FLEXI_CAP" else []}
            with patch.object(s,"automatic_permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                with connect() as db:
                    fd._table(db);s._directory_table(db)
                    db.execute("INSERT INTO official_amfi_ssd_directory VALUES(1,?,'AVAILABLE',?,?)",
                               (NOW.timestamp(),"a"*64,json.dumps({"11826":9})))
                    payload={"scheme_code":"146549","isin":flexi["isin_growth"],"plan":"DIRECT","category":"Flexi Cap Fund",
                             "fund_id":"11826","source":fd.SOURCE}
                    db.execute("INSERT INTO fund_disclosure_snapshot VALUES(?,?,?)",("146549",json.dumps(payload),NOW.isoformat()))
                s.refresh_identities(NOW,loader)
                later=NOW+timedelta(minutes=15)
                s.refresh_identities(later,loader)
                self.assertIn("FLEXI_CAP",calls)
                self.assertEqual(s.automatic_sources(later),({URL:9},{URL:{(146549,flexi["isin_growth"])}}))

    def test_partial_label_layout_requires_independent_exact_pair(self):
        mixed=TEXT.replace("Regular Plan - Growth - 146551, Direct - Growth - 146549, Direct Plan - IDCW - 146550",
                           "146551,146550,146549")
        self.assertEqual(s.parse_text(mixed,expected={(146549,"INF174V01721")}),s.parse_text(TEXT))
        self.assertEqual(s.parse_text(mixed,expected=[[146549,"INF174V01721"]]),s.parse_text(TEXT))
        for expected in ((),{(146550,"INF174V01739")},{(146549,"INF174V01721"),(146550,"INF174V01739")}):
            with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
                s.parse_text(mixed,expected=expected)
        with self.assertRaisesRegex(ValueError,"SSD_DIRECT_IDENTITY"):
            s.parse_text(TEXT,expected={(146550,"INF174V01739")})

    def test_ssd_rotation_retains_broad_retries(self):
        urls=[f"https://portal.amfiindia.com/spages/SSD_{1000+i}.pdf" for i in range(4)]
        expected={url:{(123450+i,"INF"+str(i).zfill(9))} for i,url in enumerate(urls)}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"nav.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def fail(raw):raise ValueError("SSD_DIRECT_IDENTITY")
            with patch.object(s,"permitted",return_value=True),patch.object(s.nav_catalog,"_connect",side_effect=connect):
                for i in range(4):
                    self.assertTrue(s.refresh_one(dict.fromkeys(urls,9),NOW+timedelta(minutes=i*15),
                        loader=lambda url:(calls.append(url) or b"%PDF-test"),extractor=fail,
                        expected=expected,preferred_codes=("123451","123452","123453")))
                self.assertEqual(calls,[urls[1],urls[2],urls[0],urls[3]])
