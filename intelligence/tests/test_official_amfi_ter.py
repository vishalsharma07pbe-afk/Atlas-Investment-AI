import unittest,json,tempfile,sqlite3
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from app import official_amfi_ter as t
NOW=datetime(2026,11,28,5,tzinfo=timezone.utc)
KEY=(9,"HDFC/O/E/TEST")
MAPPING={KEY:{"scheme_code":123456,"isin_growth":"INF179K01BB2","plan":"DIRECT","option":"GROWTH"}}
def response():
    return {"meta":{"page":1,"pageCount":1,"total":1},"data":[{"NSDLSchemeCode":KEY[1],"MF_ID":9,"Month":"11-2026","SchemeType_Desc":"Open Ended",
        "TER_Date":"2026-11-27T00:00:00.000Z","D_BER":"0.3000","D_BrokerageCost":"0.0500","D_TransactionCost":"0.0500","D_StatutoryLevies":"0.1000","D_TER":"0.5000"}]}
class OfficialTerTest(unittest.TestCase):
    def test_exact_response_contract(self):
        row=t.parse(json.dumps(response()).encode(),9,"11-2026",NOW.date(),MAPPING)["123456"]
        self.assertEqual(row["ter_percent"],.5)
        self.assertEqual(row["isin_growth"],MAPPING[KEY]["isin_growth"])
        bad=response();bad["data"][0]["D_TER"]="0.30"
        with self.assertRaises(ValueError):t.parse(json.dumps(bad).encode(),9,"11-2026",NOW.date(),MAPPING)
        bad=response();bad["meta"]["total"]=2
        with self.assertRaises(ValueError):t.parse(json.dumps(bad).encode(),9,"11-2026",NOW.date(),MAPPING)
        self.assertEqual(t.parse(json.dumps(response()).encode(),9,"11-2026",NOW.date(),{}),{})
    def test_complete_batch_isolates_bad_scheme_and_withdraws_old_fee(self):
        other=(9,"HDFC/O/E/SECOND")
        mapping={**MAPPING,other:{"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}}
        packet=response()
        packet["data"].append({**packet["data"][0],"NSDLSchemeCode":other[1]})
        packet["meta"]["total"]=2
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            with patch.object(t,"permitted",return_value=True),patch.object(t,"crosswalk",return_value=(mapping,"a"*64)), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,lambda *_:json.dumps(packet).encode(),path),2)
                packet["data"][1]["D_TER"]="0.70"
                later=NOW+timedelta(days=1)
                self.assertEqual(t.refresh(later,lambda *_:json.dumps(packet).encode(),path),1)
                result=t.read(later.date(),path)
                self.assertEqual(set(result["items"]),{"123456"})
                self.assertEqual(result["scheme_rejection_counts"],{"RESPONSE_COST_COMPONENT_MISMATCH":1})
                with connect() as db:
                    self.assertTrue(t._rejected_at_or_after(db,9,"234567",NOW.timestamp()))
                    self.assertFalse(t._rejected_at_or_after(db,9,"234567",(later+timedelta(days=1)).timestamp()))
                packet["data"][1]["D_TER"]="0.50"
                recovered=later+timedelta(days=1)
                self.assertEqual(t.refresh(recovered,lambda *_:json.dumps(packet).encode(),path),2)
                self.assertEqual(t.read(recovered.date(),path)["scheme_rejection_counts"],{})
    def test_scheme_isolation_never_accepts_cross_amc_scope_or_partial_duplicates(self):
        other=(9,"HDFC/O/E/SECOND")
        mapping={**MAPPING,other:{"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}}
        packet=response()
        packet["data"].append({**packet["data"][0],"NSDLSchemeCode":other[1],"D_TER":"0.70"})
        packet["meta"]["total"]=2
        rejected={}
        self.assertEqual(set(t._items([t._page(json.dumps(packet).encode(),1)],9,"11-2026",NOW.date(),mapping,rejected=rejected)),{"123456"})
        self.assertEqual(set(rejected),{"234567"})
        packet["data"][1]["MF_ID"]=10
        with self.assertRaisesRegex(ValueError,"RESPONSE_SCOPE"):
            t._items([t._page(json.dumps(packet).encode(),1)],9,"11-2026",NOW.date(),mapping,rejected={})

    def test_scheduler_one_request_and_original_date(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{"amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def loader(a,m):calls.append((a,m));return json.dumps(response()).encode()
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,loader,path),1)
                self.assertEqual(t.refresh(NOW+timedelta(minutes=1),loader,path),0)
                self.assertEqual(calls,[(9,"11-2026")])
                self.assertEqual(t.read(NOW.date(),path)["items"]["123456"]["ter_date"],"2026-11-27")
                self.assertEqual(t.read(NOW.date()+timedelta(days=8),path)["items"],{})
            with patch.object(t,"permitted",return_value=False):
                self.assertEqual(t.refresh(NOW,loader,path),0)

    def test_month_rollover_and_valid_empty_response(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{"amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            empty={"meta":{"page":1,"pageCount":0,"total":0},"data":[]}
            def loader(a,m):
                calls.append((a,m))
                return json.dumps(response() if m=="11-2026" else empty).encode()
            first=datetime(2026,12,1,5,tzinfo=timezone.utc)
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(first,loader,path),0)
                self.assertEqual(t.refresh(first+timedelta(days=1),loader,path),1)
                self.assertEqual(t.refresh(first+timedelta(days=2),loader,path),0)
                self.assertEqual(calls,[(9,"12-2026"),(9,"11-2026"),(9,"12-2026")])
                self.assertEqual(t.read((first+timedelta(days=2)).date(),path)["items"]["123456"]["ter_date"],"2026-11-27")
                self.assertEqual(t.read((first+timedelta(days=4)).date(),path)["items"],{})
    def test_empty_incomplete_response_rejected(self):
        bad={"meta":{"page":1,"pageCount":2,"total":0},"data":[]}
        with self.assertRaises(ValueError):
            t.parse(json.dumps(bad).encode(),9,"11-2026",NOW.date(),MAPPING)

    def test_failed_prior_month_is_retried_after_cooldown_with_only_pagination_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{
                "amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(root/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            first=datetime(2026,12,1,5,tzinfo=timezone.utc)
            def loader(amc,month):
                calls.append(month)
                if month=="12-2026":return b'{"data":[],"meta":{"total":0,"page":1,"pageCount":0}}'
                bad=response();bad["meta"].update(total=105,pageCount=2,pageSize=100,discard="raw publisher field")
                return json.dumps(bad).encode()
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                second=first+timedelta(days=1)
                self.assertEqual(t.refresh(first,loader,path),0)
                self.assertEqual(t.refresh(second,loader,path),0)
                self.assertEqual(t.refresh(second+timedelta(hours=1),loader,path),0)
                self.assertEqual(calls,["12-2026","11-2026"])
                report=t.read(second.date(),path)
                self.assertEqual(report["items"],{})
                self.assertEqual(report["pagination_diagnostics"],[{"amc_id":9,"month":"11-2026","page":1,"pageSize":100,
                    "pageCount":2,"total":105,"returned_rows":1}])
                self.assertEqual(t.refresh(second+timedelta(hours=6),loader,path),0)
                self.assertEqual(calls,["12-2026","11-2026","11-2026"])

    def test_complete_pagination_resumes_and_withholds_every_partial_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{
                "amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(root/"test.sqlite");db.row_factory=sqlite3.Row;return db
            first=datetime(2026,12,1,5,tzinfo=timezone.utc)
            second=first+timedelta(days=1)
            pages=[]
            for number,day in ((1,26),(2,27)):
                packet=response();packet["meta"].update(page=number,pageCount=2,pageSize=1,total=2)
                packet["data"][0]["TER_Date"]=f"2026-11-{day}T00:00:00.000Z"
                pages.append(json.dumps(packet).encode())
            calls=[]
            def loader(amc,month,page=1):
                calls.append((month,page))
                if month=="12-2026":return b'{"data":[],"meta":{"total":0,"page":1,"pageCount":0}}'
                return pages[page-1]
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(first,loader,path),0)
                self.assertEqual(t.refresh(second,loader,path),0)
                self.assertEqual(t.read(second.date(),path)["attempt_counts"],{"COLLECTING":1})
                self.assertEqual(t.read(second.date(),path)["items"],{})
                self.assertEqual(t.refresh(second+timedelta(minutes=14),loader,path),0)
                self.assertEqual(calls,[("12-2026",1),("11-2026",1)])
            # Resume from the database through a newly patched connection factory.
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(second+timedelta(minutes=15),loader,path),1)
                self.assertEqual(calls[-1],("11-2026",2))
                event=t.read(second.date(),path)["items"]["123456"]
                self.assertEqual(event["ter_date"],"2026-11-27")
                self.assertEqual(event["source_page_count"],2)
                hashes="|".join(sha256(page).hexdigest() for page in pages)
                self.assertEqual(event["source_sha256"],sha256(hashes.encode()).hexdigest())

    def test_paginated_drift_and_repeated_provider_rows_fail_closed(self):
        import httpx
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{
                "amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(root/"test.sqlite");db.row_factory=sqlite3.Row;return db
            def first_page(amc,month):
                packet=response();packet["meta"].update(pageCount=2,pageSize=1,total=2)
                return json.dumps(packet).encode()
            def temporarily_denied(amc,month,page):
                self.assertEqual(page,2)
                httpx.Response(429,headers={"Retry-After":"43200"},request=httpx.Request("GET",t.URL)).raise_for_status()
            def repeated(amc,month,page):
                packet=json.loads(first_page(amc,month));packet["meta"].update(page=page)
                return json.dumps(packet).encode()
            def drift(amc,month,page):
                packet=json.loads(first_page(amc,month));packet["meta"].update(page=page,pageCount=3,total=3)
                return json.dumps(packet).encode()
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,first_page,path),0)
                self.assertEqual(t.refresh(NOW+timedelta(minutes=15),temporarily_denied,path),0)
                self.assertEqual(t.refresh(NOW+timedelta(hours=7),lambda *a:self.fail("Retry-After"),path),0)
                self.assertEqual(t.refresh(NOW+timedelta(hours=13),drift,path),0)
                self.assertEqual(t.read(NOW.date(),path)["failure_counts"],{"RESPONSE_PAGINATION_INCOMPLETE":1})
                self.assertEqual(t.refresh(NOW+timedelta(hours=20),first_page,path),0)
                self.assertEqual(t.refresh(NOW+timedelta(hours=21),repeated,path),0)
                report=t.read(NOW.date()+timedelta(days=1),path)
                self.assertEqual(report["items"],{})
                self.assertEqual(report["failure_counts"],{"RESPONSE_PAGINATION_OVERLAP":1})

    def test_mutable_scope_drift_does_not_block_other_amcs_beyond_global_spacing(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[
                {"amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]},
                {"amc_id":10,"nsdl_scheme_code":"OTHER/10","verified_date":"2026-11-27",
                 "scheme_code":123457,"isin_growth":"INF123456789","plan":"DIRECT","option":"GROWTH"}]}))
            def connect():
                db=sqlite3.connect(root/"test.sqlite");db.row_factory=sqlite3.Row;return db
            def first(amc,month):
                packet=response();packet["meta"].update(pageCount=2,pageSize=1,total=2)
                return json.dumps(packet).encode()
            def drift(amc,month,page):
                packet=response();packet["meta"].update(page=page,pageCount=3,pageSize=1,total=3)
                return json.dumps(packet).encode()
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                # Make AMC 9 the only initially due lane; then resume it.
                self.assertEqual(t.refresh(NOW,first,path),0)
                with connect() as db:
                    db.execute("INSERT INTO official_amfi_ter_attempt VALUES(?,?,?,'UNAVAILABLE')",
                        (10,NOW.timestamp(),(NOW+timedelta(minutes=30)).timestamp()))
                self.assertEqual(t.refresh(NOW+timedelta(minutes=15),drift,path),0)
                self.assertEqual(t.refresh(NOW+timedelta(minutes=20),lambda *a:self.fail("global spacing"),path),0)
                with connect() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM official_amfi_ter_pages WHERE amc_id=9").fetchone()[0],0)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM official_amfi_ter_cache").fetchone()[0],0)
                    self.assertGreater(db.execute("SELECT next_due FROM official_amfi_ter_attempt WHERE amc_id=9").fetchone()[0],(NOW+timedelta(hours=6)).timestamp())
                calls=[]
                def next_amc(amc,month):
                    calls.append(amc)
                    return json.dumps({"data":[],"meta":{"page":1,"pageCount":0,"total":0}}).encode()
                t.refresh(NOW+timedelta(minutes=30),next_amc,path)
                self.assertEqual(calls,[10])

    def test_delayed_rollover_uses_last_outcome_not_day_parity(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"schemes":[{"amc_id":9,"nsdl_scheme_code":KEY[1],"verified_date":"2026-11-27",**MAPPING[KEY]}]}))
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            empty={"meta":{"page":1,"pageCount":0,"total":0},"data":[]}
            def loader(a,m):
                calls.append(m)
                return json.dumps(empty).encode()
            first=datetime(2026,12,1,5,tzinfo=timezone.utc)
            with patch.object(t,"permitted",return_value=True),patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.read(first.date(),Path(d)/"missing.json")["crosswalk_status"],"MISSING_AUTHORIZED_CROSSWALK")
                self.assertEqual(t.refresh(first,loader,path),0)
                self.assertEqual(t.refresh(first+timedelta(days=2),loader,path),0)
                self.assertEqual(t.read((first+timedelta(days=2)).date(),path)["attempt_counts"],{"NO_PRIOR_MATCHES":1})
                self.assertEqual(t.refresh(first+timedelta(days=3),loader,path),0)
                self.assertEqual(calls,["12-2026","11-2026","12-2026"])
                self.assertEqual(t.read(first.date(),path)["mapped_scheme_count"],1)

    def test_current_watch_amcs_receive_bounded_priority_without_bypassing_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            mapping={(amc,f"SSD/{amc}"):{"scheme_code":123450+amc,
                "isin_growth":"INF"+str(amc).zfill(9),"plan":"DIRECT","option":"GROWTH"}
                for amc in (1,2,3,4)}
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def loader(amc,month):
                calls.append(amc)
                return b'{"meta":{"page":1,"pageCount":0,"total":0},"data":[]}'
            with patch.object(t,"permitted",return_value=True), \
                 patch.object(t,"crosswalk",return_value=(mapping,"a"*64)), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                # Three current codes include an unmapped one. The two
                # matched AMCs go first, then the oldest broad AMC.
                for minutes in (0,1,15,30,45):
                    t.refresh(NOW+timedelta(minutes=minutes),loader,path,
                              preferred_codes=("123453","123454","999999"))
                self.assertEqual(calls,[3,4,1,2])
                with connect() as db:
                    self.assertEqual(db.execute("SELECT priority_streak FROM official_amfi_ter_rotation").fetchone()[0],0)

    def test_completed_fee_response_reuses_new_exact_mapping_without_network_or_redating(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            other=(9,"HDFC/O/E/SECOND")
            mapping=dict(MAPPING)
            packet=response()
            packet["data"].append({**packet["data"][0],"NSDLSchemeCode":other[1],
                                  "D_BER":"0.4000","D_TER":"0.6000"})
            packet["meta"]["total"]=2
            raw=json.dumps(packet).encode()
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def loader(a,m):
                calls.append((a,m));return raw
            def crosswalk(*_):return mapping,"a"*64
            with patch.object(t,"permitted",return_value=True),patch.object(t,"crosswalk",side_effect=crosswalk), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,loader,path),1)
                mapping[other]={"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}
                # Local re-linking is allowed even during network cooldown.
                self.assertEqual(t.refresh(NOW+timedelta(minutes=1),loader,path),1)
                self.assertEqual(calls,[(9,"11-2026")])
                with connect() as db:
                    second=db.execute("SELECT collected_at,payload FROM official_amfi_ter_cache WHERE scheme_code='234567'").fetchone()
                    self.assertEqual(second["collected_at"],NOW.isoformat())
                    item=json.loads(second["payload"])
                    self.assertEqual(item["source_sha256"],sha256(raw).hexdigest())
                    self.assertEqual(item["ter_percent"],.6)
                    self.assertEqual(item["ter_date"],"2026-11-27")
                self.assertEqual(t.refresh(NOW+timedelta(minutes=2),loader,path),0)
                mapping.pop(other)
                self.assertNotIn("234567",t.read(NOW.date(),path)["items"])
                mapping[other]={"scheme_code":345678,"isin_growth":"INF179K01BB4","plan":"DIRECT","option":"GROWTH"}
                later=NOW+timedelta(hours=37)
                # Expired raw pages must never be reused. Normal authorized
                # acquisition is permitted once its existing daily slot is due.
                self.assertEqual(t.refresh(later,lambda *_:b'{"meta":{"page":1,"pageCount":0,"total":0},"data":[]}',path),0)
                self.assertNotIn("345678",t.read(later.date(),path)["items"])

    def test_partial_and_superseded_fee_responses_are_not_reusable(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json";mapping=dict(MAPPING)
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            packet=response();packet["meta"].update(pageCount=2,pageSize=1,total=2)
            with patch.object(t,"permitted",return_value=True),patch.object(t,"crosswalk",side_effect=lambda *_:(mapping,"a"*64)), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,lambda *_:json.dumps(packet).encode(),path),0)
                with connect() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM official_amfi_ter_completed_pages").fetchone()[0],0)
                other=(9,"HDFC/O/E/SECOND")
                mapping[other]={"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}
                self.assertEqual(t.refresh(NOW+timedelta(minutes=1),lambda *_:self.fail("cooldown"),path),0)
                packet["meta"]["page"]=2
                packet["data"][0]["NSDLSchemeCode"]=other[1]
                self.assertEqual(t.refresh(NOW+timedelta(minutes=15),lambda *_:json.dumps(packet).encode(),path),2)
                self.assertEqual(t.refresh(NOW+timedelta(days=1,minutes=15),
                    lambda *_:b'{"meta":{"page":1,"pageCount":0,"total":0},"data":[]}',path),0)
                mapping[(9,"HDFC/O/E/THIRD")]={"scheme_code":345678,"isin_growth":"INF179K01BB4","plan":"DIRECT","option":"GROWTH"}
                self.assertEqual(t.refresh(NOW+timedelta(days=1,minutes=16),lambda *_:self.fail("cooldown"),path),0)
                self.assertEqual(t.read((NOW+timedelta(days=1)).date(),path)["items"],{})

    def test_current_watch_coverage_distinguishes_missing_mapping_from_missing_fee(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json"
            other=(9,"HDFC/O/E/SECOND")
            mapping={**MAPPING,other:{"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}}
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            targets=("123456","234567","345678","123456","invalid")
            with patch.object(t,"permitted",return_value=True),patch.object(t,"crosswalk",return_value=(mapping,"a"*64)), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,lambda *_:json.dumps(response()).encode(),path),1)
                coverage=t.read(NOW.date(),path,preferred_codes=targets)["watch_coverage"]
                self.assertEqual(coverage,{"target_count":3,"mapped_count":2,"current_count":1,
                    "unmapped_count":1,"mapped_without_current_count":1})
            with patch.object(t,"permitted",return_value=False):
                coverage=t.read(NOW.date(),path,preferred_codes=targets)["watch_coverage"]
                self.assertEqual(coverage["target_count"],3)
                self.assertIsNone(coverage["mapped_count"])
                self.assertIsNone(coverage["current_count"])

    def test_completed_receipt_hash_mismatch_cannot_relink_new_scheme(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"map.json";mapping=dict(MAPPING)
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            packet=response()
            with patch.object(t,"permitted",return_value=True),patch.object(t,"crosswalk",side_effect=lambda *_:(mapping,"a"*64)), \
                 patch.object(t.nav_catalog,"_connect",side_effect=connect):
                self.assertEqual(t.refresh(NOW,lambda *_:json.dumps(packet).encode(),path),1)
                packet["data"][0]["NSDLSchemeCode"]="HDFC/O/E/NEW"
                with connect() as db:
                    db.execute("UPDATE official_amfi_ter_completed_pages SET raw=?",(json.dumps(packet).encode(),))
                mapping[(9,"HDFC/O/E/NEW")]={"scheme_code":234567,"isin_growth":"INF179K01BB3","plan":"DIRECT","option":"GROWTH"}
                self.assertEqual(t.refresh(NOW+timedelta(minutes=1),lambda *_:self.fail("network cooldown"),path),0)
                self.assertNotIn("234567",t.read(NOW.date(),path)["items"])
