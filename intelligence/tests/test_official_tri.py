import unittest,json,os,sqlite3,tempfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from app import official_tri as t
NOW=datetime(2026,11,27,5,tzinfo=timezone.utc)
NAME="NIFTY 100 TRI"
URL="https://www.niftyindices.com/authorized-example.csv"
def csv_bytes():
    return ("IndexName,Date,Total Returns Index,Net Total Return Index\n"+"\n".join(
      f"Nifty 100,{(NOW.date()-timedelta(days=1,weeks=156-i)).isoformat()},{100+i},{90+i}" for i in range(157))).encode()
class OfficialTRITest(unittest.TestCase):
    def test_publisher_login_redirect_is_a_shared_access_hold(self):
        import httpx
        response=httpx.Response(302,headers={"Location":"/Sitefinity/Login?ReturnUrl=private"},
                                request=httpx.Request("POST",t.WEBSITE))
        with self.assertRaises(httpx.HTTPStatusError) as caught:
            response.raise_for_status()
        self.assertEqual(t.website_failure(caught.exception),"PUBLISHER_LOGIN_REQUIRED")
        self.assertEqual(t._retry_until(caught.exception,NOW),(NOW+timedelta(hours=6)).isoformat())
    def test_gross_column_and_identity(self):
        result=t.parse(csv_bytes(),NAME,NOW.date())
        self.assertEqual(result[-1]["tri"],256)
        with self.assertRaises(ValueError):t.parse(csv_bytes().replace(b"Nifty 100",b"Nifty 50"),NAME,NOW.date())
        with self.assertRaises(ValueError):t.parse(csv_bytes().replace(b"Total Returns Index",b"Close"),NAME,NOW.date())
        self.assertFalse(t.valid_url("https://www.niftyindices.com.evil.test/a.csv"))
        self.assertFalse(t.valid_url("https://www.niftyindices.com/a.csv?token=secret"))
    def test_discarded_transport_cannot_hide_conflicting_date(self):
        first=NOW.date()-timedelta(days=4)
        second=first+timedelta(days=1)
        third=second+timedelta(days=1)
        loaded={"indices":{NAME:{first:100,second:101}}}
        operator={"indices":{NAME:{second:101,third:102}},"provenance":{NAME:{}}}
        downloaded={"indices":{NAME:{first:110,third:102}},"provenance":{NAME:{}}}
        combined=t.combine(loaded,downloaded,operator)
        self.assertNotIn(NAME,combined["indices"])
        self.assertEqual(combined["tri_conflicts"],[NAME])

    def test_permission_cache_identity_and_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json";db=Path(d)/"cache.sqlite"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"sources":[{"benchmark":NAME,"url":URL}]}))
            def connect():
                c=sqlite3.connect(db);c.row_factory=sqlite3.Row;return c
            with patch.object(t,"permitted",return_value=False):
                self.assertFalse(t.refresh(NOW,path=path,loader=lambda u:self.fail("unauthorized request"),connect=connect))
            with patch.object(t,"permitted",return_value=True):
                self.assertTrue(t.refresh(NOW,path=path,loader=lambda u:csv_bytes(),connect=connect))
                result=t.read(NOW,path=path,connect=connect)
                self.assertEqual(result["status"],"CURRENT_TRI_AVAILABLE")
                self.assertEqual(result["provenance"][NAME]["source_url"],URL)
                day=max(result["indices"][NAME])
                self.assertNotIn(NAME,t.combine({"indices":{NAME:{day:1}}},result)["indices"])
                self.assertEqual(t.read(NOW+timedelta(hours=49),path=path,connect=connect)["indices"],{})
                self.assertTrue(t.refresh(NOW+timedelta(minutes=15),path=path,loader=lambda u:self.fail("Not due"),connect=connect))
                path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"sources":[]}))
                self.assertEqual(t.read(NOW,path=path,connect=connect)["indices"],{})

    def test_invalid_direct_cache_row_does_not_suppress_other_benchmarks(self):
        other="NIFTY 50 TRI"
        other_url="https://www.niftyindices.com/second-example.csv"
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"sources":[
                {"benchmark":NAME,"url":URL},{"benchmark":other,"url":other_url}]}))
            def connect():
                db=sqlite3.connect(Path(d)/"cache.sqlite");db.row_factory=sqlite3.Row;return db
            points=t.parse(csv_bytes(),NAME,NOW.date())
            with connect() as db:
                t._table(db)
                db.execute("INSERT INTO official_tri_downloads VALUES(?,?,?,?,?,?)",
                    (NAME,URL,NOW.isoformat(),"AVAILABLE","a"*64,json.dumps(points)))
                db.execute("INSERT INTO official_tri_downloads VALUES(?,?,?,?,?,?)",
                    (other,other_url,NOW.isoformat(),"AVAILABLE","b"*64,"invalid-json"))
            with patch.object(t,"permitted",return_value=True),patch.object(t,"website_permitted",return_value=False):
                result=t.read(NOW,path=path,connect=connect)
                self.assertEqual(result["status"],"CURRENT_TRI_AVAILABLE")
                self.assertEqual(set(result["indices"]),{NAME})
                self.assertEqual(result["invalid_cached_count"],1)
                self.assertNotIn(other,result["provenance"])

    def test_failed_refresh_retains_archive_and_respects_shared_publisher_cooldown(self):
        import httpx
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json";db=Path(d)/"cache.sqlite"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"sources":[{"benchmark":NAME,"url":URL}]}))
            def connect():
                c=sqlite3.connect(db);c.row_factory=sqlite3.Row;return c
            def limited(url):
                request=httpx.Request("GET",url)
                response=httpx.Response(429,request=request,headers={"Retry-After":"86400"})
                response.raise_for_status()
            with patch.object(t,"permitted",return_value=True):
                self.assertTrue(t.refresh(NOW,path=path,loader=lambda u:csv_bytes(),connect=connect))
                failed=NOW+timedelta(hours=7)
                self.assertFalse(t.refresh(failed,path=path,loader=limited,connect=connect))
                report=t.read(failed,path=path,connect=connect)
                self.assertEqual(report["indices"],{})
                self.assertEqual(report["last_good_count"],1)
                self.assertEqual(report["failed_count"],1)
                self.assertEqual(report["failure_counts"],{"RATE_LIMITED":1})
                self.assertEqual(report["publisher_blocked_until"],(failed+timedelta(days=1)).isoformat())
                with connect() as c:
                    self.assertEqual(c.execute("SELECT retrieved_at FROM official_tri_last_good").fetchone()[0],NOW.isoformat())
                path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,"sources":[
                    {"benchmark":NAME,"url":URL},{"benchmark":"NIFTY 50 TRI","url":"https://www.niftyindices.com/second-example.csv"}]}))
                self.assertFalse(t.refresh(failed+timedelta(hours=8),path=path,loader=lambda u:self.fail("publisher blocked across indices"),connect=connect))

    def test_direct_and_website_transports_share_inflight_lease(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"sources.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,
                                       "sources":[{"benchmark":NAME,"url":URL}]}))
            def connect():
                db = sqlite3.connect(Path(folder)/"cache.sqlite")
                db.row_factory = sqlite3.Row
                return db

            def direct(_):
                self.assertFalse(t.refresh_website(NOW,connect=connect,
                    loader=lambda *args:self.fail("another transport already holds the publisher lease")))
                return csv_bytes()

            with patch.object(t, "permitted", return_value=True), patch.object(t, "website_permitted", return_value=True):
                self.assertTrue(t.refresh(NOW,path=path,loader=direct,connect=connect))
                with connect() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM official_tri_publisher_lease").fetchone()[0],0)

    def test_original_operator_csv_is_independent_of_direct_url_and_conflicts_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);file=folder/"tri-nifty-100-tri.csv";file.write_bytes(csv_bytes())
            with patch.object(t.local,"permitted",return_value=False):
                self.assertEqual(t.local_csv_exports(NOW.date(),folder)["indices"],{})
            with patch.object(t.local,"permitted",return_value=True):
                result=t.local_csv_exports(NOW.date(),folder)
                self.assertEqual(result["status"],"LOCAL_CSV_AVAILABLE")
                self.assertEqual(result["provenance"][NAME]["status"],"AUTHORIZED_OPERATOR_CSV")
                self.assertEqual(len(result["indices"][NAME]),157)
                combined=t.combine({},{"indices":{}},result)
                self.assertIn(NAME,combined["operator_tri_provenance"])
                day=max(result["indices"][NAME])
                conflict=t.combine({"indices":{NAME:{day:1}}},{"indices":result["indices"],"provenance":result["provenance"]},result)
                self.assertNotIn(NAME,conflict["indices"])
                self.assertEqual(conflict["tri_conflicts"],[NAME])
                file.write_bytes(csv_bytes().replace(b"Total Returns Index",b"Close"))
                self.assertEqual(t.local_csv_exports(NOW.date(),folder)["invalid_count"],1)

    def test_partial_direct_manifest_keeps_other_authorized_website_indices(self):
        mid="NIFTY MIDCAP 150 TRI"
        original_refresh=t.refresh_website
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json"
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,
                "sources":[{"benchmark":NAME,"url":URL}]}))
            def connect():
                db=sqlite3.connect(Path(d)/"cache.sqlite");db.row_factory=sqlite3.Row;return db
            def load_website(name,start,end):
                self.assertEqual(name,mid)
                days=[start+timedelta(days=i) for i in range((end-start).days+1)]
                return json.dumps({"d":json.dumps([{"Index Name":name.removesuffix(" TRI"),
                    "Date":day.strftime("%d %b %Y"),"TotalReturnsIndex":str(100+day.toordinal()/100)}
                    for day in days if day.weekday()<5])}).encode()
            def refresh_website(now,**kwargs):
                return original_refresh(now,loader=load_website,**kwargs)
            with patch.object(t,"permitted",return_value=True),patch.object(t,"website_permitted",return_value=True), \
                    patch.object(t,"WEBSITE_NAMES",(NAME,mid)),patch.object(t,"refresh_website",side_effect=refresh_website):
                self.assertTrue(t.refresh(NOW,path=path,loader=lambda u:csv_bytes(),connect=connect))
                for i in range(1,6):
                    later=NOW+timedelta(minutes=15*i)
                    self.assertTrue(t.refresh(later,path=path,loader=lambda u:self.fail("direct is not due"),connect=connect))
                saved=t.read(later,path=path,connect=connect)
                self.assertEqual(set(saved["indices"]),{NAME,mid})
                self.assertEqual(saved["provenance"][mid]["status"],"AUTHORIZED_WEBSITE_JSON")
                self.assertEqual(saved["provenance"][NAME]["status"],"AUTHORIZED_DIRECT_CSV")
                site=dict(saved["indices"][NAME]);site[max(site)]+=1
                with patch.object(t,"read_website",return_value={**saved["website_diagnostics"],
                        "indices":{NAME:site},"provenance":{NAME:saved["provenance"][mid]}}):
                    conflicted=t.read(later,path=path,connect=connect)
                    self.assertEqual(conflicted["transport_conflicts"],[NAME])
                    self.assertEqual(t.combine({"indices":{NAME:site}},conflicted)["indices"],{})
                with patch.object(t,"website_permitted",return_value=False):
                    self.assertEqual(set(t.read(later,path=path,connect=connect)["indices"]),{NAME})

    def test_due_direct_sources_do_not_starve_separately_authorized_website(self):
        names=(NAME,"NIFTY 50 TRI","NIFTY NEXT 50 TRI")
        site="NIFTY MIDCAP 150 TRI"
        original=t.refresh_website
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json"
            urls={name:"https://www.niftyindices.com/sample-"+str(i)+".csv" for i,name in enumerate(names)}
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,
                "sources":[{"benchmark":name,"url":url} for name,url in urls.items()]}))
            def connect():
                db=sqlite3.connect(Path(d)/"cache.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def direct(url):
                name=next(k for k,v in urls.items() if v==url);calls.append("DIRECT")
                return csv_bytes().replace(b"Nifty 100",name.removesuffix(" TRI").encode())
            def website(name,start,end):
                self.assertEqual(name,site);calls.append("WEBSITE")
                return json.dumps({"d":json.dumps([{"Index Name":name.removesuffix(" TRI"),
                    "Date":start.strftime("%d %b %Y"),"TotalReturnsIndex":"100"}])}).encode()
            with patch.object(t,"permitted",return_value=True),patch.object(t,"website_permitted",return_value=True), \
                    patch.object(t,"WEBSITE_NAMES",(site,)),patch.object(t,"refresh_website",side_effect=lambda now,**kw:original(now,loader=website,**kw)):
                for step in range(4):
                    t.refresh(NOW+timedelta(minutes=15*step),path=path,loader=direct,connect=connect)
            self.assertEqual(calls,["DIRECT","DIRECT","WEBSITE","DIRECT"])

    def test_website_failed_refresh_retains_original_chunk_and_does_not_publish_it(self):
        import httpx
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"cache.sqlite");db.row_factory=sqlite3.Row;return db
            def loader(name,start,end):
                return json.dumps({"d":json.dumps([{"Index Name":name.removesuffix(" TRI"),
                    "Date":start.strftime("%d %b %Y"),"TotalReturnsIndex":"100"}])}).encode()
            with patch.object(t,"website_permitted",return_value=True),patch.object(t,"WEBSITE_NAMES",(NAME,)):
                for i in range(5):t.refresh_website(NOW+timedelta(minutes=15*i),connect=connect,loader=loader)
                before=t.read_website(NOW+timedelta(hours=1),connect=connect)
                self.assertEqual(before["available_chunk_count"],5)
                self.assertEqual(before["archived_chunk_count"],5)
                self.assertEqual(before["indices"],{})
                def denied(*args):
                    httpx.Response(302,headers={"Location":"/Sitefinity/Login"},
                                   request=httpx.Request("POST",t.WEBSITE)).raise_for_status()
                later=NOW+timedelta(hours=8)
                self.assertFalse(t.refresh_website(later,connect=connect,loader=denied))
                after=t.read_website(later,connect=connect)
                self.assertEqual(after["archived_chunk_count"],5)
                self.assertEqual(after["available_chunk_count"],4)
                self.assertEqual(after["failed_chunk_count"],1)
                self.assertEqual(after["failure_counts"],{"PUBLISHER_LOGIN_REQUIRED":1})
                self.assertEqual(after["indices"],{})
                self.assertTrue(after["publisher_blocked_until"])
                self.assertFalse(t.refresh_website(later+timedelta(minutes=15),connect=connect,loader=lambda *a:self.fail("cooldown")))

    def test_website_chunks_require_complete_exact_gross_history(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"cache.sqlite"
            def connect():
                c=sqlite3.connect(db);c.row_factory=sqlite3.Row;return c
            def loader(name,start,end):
                days=[start+timedelta(days=i) for i in range((end-start).days+1)]
                return json.dumps({"d":json.dumps([{"Index Name":name.removesuffix(" TRI"),"Date":day.strftime("%d %b %Y"),"TotalReturnsIndex":str(100+day.toordinal()/100)} for day in days if day.weekday()<5])}).encode()
            with patch.object(t,"website_permitted",return_value=False):
                self.assertFalse(t.refresh_website(NOW,connect=connect,loader=lambda *a:self.fail("not authorized")))
            with patch.object(t,"website_permitted",return_value=True):
                for i in range(5):
                    t.refresh_website(NOW+timedelta(minutes=15*i),connect=connect,loader=loader)
                result=t.read_website(NOW+timedelta(hours=1),connect=connect)
                self.assertTrue(result["indices"])
                self.assertEqual(next(iter(result["provenance"].values()))["status"],"AUTHORIZED_WEBSITE_JSON")
                self.assertGreater(len(next(iter(result["indices"].values()))),750)
                start,end=t.website_windows(NOW.date())[0]
                with self.assertRaises(ValueError):
                    t.parse_website(loader(NAME,start,end).replace(b"NIFTY 100",b"NIFTY 50"),NAME,start,end)

    def test_direct_watch_priority_preserves_authorized_broad_rotation(self):
        names=("NIFTY 50 TRI","NIFTY 100 TRI","NIFTY 500 TRI","NIFTY NEXT 50 TRI")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json"
            urls={name:"https://www.niftyindices.com/example-"+str(i)+".csv" for i,name in enumerate(names)}
            path.write_text(json.dumps({"schema":t.VERSION,"authorization_attested":True,
                "sources":[{"benchmark":name,"url":url} for name,url in urls.items()]}))
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            called=[]
            def loader(url):
                name=next(name for name,value in urls.items() if value==url)
                called.append(name)
                return csv_bytes().replace(b"Nifty 100",name.removesuffix(" TRI").encode())
            with patch.object(t,"permitted",return_value=True),patch.object(t,"website_permitted",return_value=False):
                for step in range(4):
                    self.assertTrue(t.refresh(NOW+timedelta(minutes=15*step),path=path,connect=connect,
                        loader=loader,preferred_names=(*names[1:],"BSE 100 TRI")))
                self.assertEqual(called,[names[1],names[2],names[0],names[3]])

    def test_website_watch_priority_never_bypasses_exclusion_or_cooldown(self):
        names=("NIFTY 50 TRI","NIFTY 100 TRI","NIFTY MIDCAP 150 TRI")
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"test.sqlite");db.row_factory=sqlite3.Row;return db
            called=[]
            def loader(name,start,end):
                called.append(name)
                return json.dumps({"d":json.dumps([{"Index Name":name.removesuffix(" TRI"),
                    "Date":start.strftime("%d %b %Y"),"TotalReturnsIndex":"100"}])}).encode()
            with patch.object(t,"website_permitted",return_value=True),patch.object(t,"WEBSITE_NAMES",names):
                for step in range(4):
                    t.refresh_website(NOW+timedelta(minutes=15*step),connect=connect,loader=loader,
                        preferred_names=(names[1],names[2]),exclude=(names[2],))
                self.assertEqual(called,[names[1],names[1],names[0],names[1]])

    def test_compatible_shorter_same_end_tri_does_not_replace_deeper_history(self):
        start=NOW.date()-timedelta(days=6)
        days=[start+timedelta(days=i) for i in range(5)]
        full={days[i]:100+i for i in (0,1,3,4)}
        short={days[i]:100+i for i in (2,3,4)}
        result=t.combine({"indices":{NAME:full}},
                         {"indices":{NAME:short},"provenance":{NAME:{}}})
        self.assertEqual(result["indices"][NAME],full)
        self.assertEqual(result["tri_conflicts"],[])

    def test_local_csv_diagnostics_reports_core_data_without_remote_transport(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            (path/"tri-nifty-100-tri.csv").write_bytes(csv_bytes())
            with patch.object(t.local,"permitted",return_value=False):
                out=t.local_csv_diagnostics(NOW.date(),path)
                self.assertEqual(out["valid_index_count"],0)
                self.assertEqual(out["status"],"DISABLED_OR_NOT_AUTHORIZED")
            with patch.object(t.local,"permitted",return_value=True):
                out=t.local_csv_diagnostics(NOW.date(),path)
                self.assertEqual(out["status"],"LOCAL_CSV_AVAILABLE")
                self.assertEqual(out["core_categories"]["LARGE_CAP"],{"observations":157,"validated":True})
                self.assertEqual(out["core_categories"]["MID_CAP"],{"observations":0,"validated":False})
                self.assertFalse(out["qualified"])
                self.assertEqual(out["valid_index_count"],1)
