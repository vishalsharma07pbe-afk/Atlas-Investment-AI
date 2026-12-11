import json,os,tempfile,unittest
from datetime import date
from pathlib import Path
from app import fund_events as fe

TODAY=date(2026,12,12)
def entry(**over):
    row={"scheme_code":118955,"event_type":"FEE_CHANGE","effective_date":"2026-11-20","source_date":"2026-11-18",
        "source_url":"https://www.sebi.gov.in/legal/circulars/nov-2026/example.html","source_title":"Example circular"}
    row.update(over)
    for k,v in list(row.items()):
        if v is None and k in ("scheme_code",):del row[k]
    return row
def doc(entries=None,**over):
    d={"schema":fe.VERSION,"authorization_attested":True,"attested_on":"2026-12-01","attested_domains":[],
       "entries":entries if entries is not None else [entry()]}
    d.update(over);return d

class FundEventsLoaderTests(unittest.TestCase):
    def load(self,content):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fund-events.json"
            if content is not None:p.write_text(content if isinstance(content,str) else json.dumps(content))
            return fe.load(TODAY,p)
    def test_missing_file_is_visible_and_empty(self):
        r=self.load(None);self.assertEqual((r["status"],r["entries"],r["entry_count"]),("NOT_PRESENT",[],0))
    def test_valid_file_with_all_types_both_targets_and_approved_hosts(self):
        r=self.load(doc([entry(),
            entry(event_type="STRATEGY_CHANGE",source_url="https://portal.amfiindia.com/spages/notice.pdf"),
            entry(scheme_code=None,fund_house="Example Mutual Fund",event_type="REGULATOR_ORDER",source_url="https://sebi.gov.in/enforcement/orders/x.html"),
            entry(event_type="LARGE_OUTFLOWS",source_url="https://www.amfiindia.com/research-information/x"),
            entry(scheme_code=118956,source_url="https://www.examplemf.com/notices/n1.pdf")],attested_domains=["examplemf.com"]))
        self.assertEqual((r["status"],r["entry_count"]),("VALID",5))
        self.assertEqual({e["event_type"] for e in r["entries"]},set(fe.TYPES))
        self.assertEqual(fe.internal_events().keys(),{"status","attested_on","entry_count","entries"})
    def test_stale_after_ninety_days_is_ignored(self):
        old=[entry(effective_date="2026-08-20",source_date="2026-08-18")]
        self.assertEqual(self.load(doc(old,attested_on="2026-09-13"))["status"],"VALID")      # exactly 90 days
        r=self.load(doc(old,attested_on="2026-09-12"));self.assertEqual((r["status"],r["entries"]),("STALE_IGNORED",[]))
    def test_a_fund_house_domain_is_approved_only_when_listed_in_the_file(self):
        url="https://www.examplemf.com/notices/n1.pdf"
        self.assertEqual(self.load(doc([entry(source_url=url)]))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc([entry(source_url=url)],attested_domains=["examplemf.com"]))["status"],"VALID")
        self.assertEqual(self.load(doc([entry(source_url="https://examplemf.com/x")],attested_domains=["examplemf.com"]))["status"],"VALID")
        # a listed domain does not approve a look-alike or an unrelated sibling
        for bad in ("https://examplemf.com.evil.example/x","https://notexamplemf.com/x","https://examplemf.co/x"):
            self.assertEqual(self.load(doc([entry(source_url=bad)],attested_domains=["examplemf.com"]))["status"],"INVALID_IGNORED",bad)
    def test_hosts_that_must_never_be_accepted(self):
        bad=["http://www.sebi.gov.in/x","javascript:alert(1)","ftp://sebi.gov.in/x","//sebi.gov.in/x","sebi.gov.in/x","HTTPS://sebi.gov.in/x","https://SEBI.GOV.IN/x",
             "https://sebi.gov.in.evil.example/x","https://evilsebi.gov.in/x","https://amfiindia.com.evil.example/x","https://notamfiindia.com/x",
             "https://sebi.gov.in@evil.example/x","https://evil.example@sebi.gov.in/x","https://sebi.gov.in:pw@evil.example/",
             "https://evil.example/https://sebi.gov.in/x@sebi.gov.in","https://sebi.gov.in:8443/x","https://sebi.gov.in:443/x","https://sebi.gov.in./x","https://sebi..gov.in/x",
             "https://sebi.gov.in\\@evil.example/x","https://sebi.gov.in%2eevil.example/x","https://sebi.gov.in /x","https://sebi.gov.in/x#frag",
             "https://sebі.gov.in/x","https://sebi.gov.in\n.evil.example/x","https://gov.in/x","https://www.moneycontrol.com/news/x","https://twitter.com/sebi/status/1",
             "https://x.com/amfiindia/status/1","https://127.0.0.1/x","https://[::1]/x","https://"+"a"*300+".sebi.gov.in/x"]
        for url in bad:
            with self.subTest(url=url):
                self.assertFalse(fe.host_allowed(url,[]),url)
                self.assertEqual(self.load(doc([entry(source_url=url)]))["status"],"INVALID_IGNORED")
    def test_attested_domains_cannot_be_wildcards_suffixes_platforms_or_malformed(self):
        for d in ("*.examplemf.com","examplemf","com","gov.in","co.in","github.io","twitter.com","x.com","www.moneycontrol.com","https://examplemf.com",
                  "examplemf.com/path","examplemf.com:443","EXAMPLEMF.com","-bad.example.com","exa mple.com","exämple.com","127.0.0.1","examplemf.c0m",""):
            with self.subTest(domain=d):
                self.assertFalse(fe.valid_domain(d),d)
                self.assertEqual(self.load(doc(attested_domains=[d]))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(attested_domains=["a.example.com","a.example.com"]))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(attested_domains="examplemf.com"))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(attested_domains=[f"mf{i}.example.com" for i in range(fe.MAX_DOMAINS+1)]))["status"],"INVALID_IGNORED")
    def test_invalid_structure_is_ignored_whole(self):
        bad=[{"authorization_attested":False},{"authorization_attested":"true"},{"schema":"FUND-EVENTS-0"},{"entries":[]},{"entries":"x"},{"entries":{}},
             {"entries":[entry(),entry()]},                                             # duplicate
             {"entries":[entry(scheme_code=0)]},{"entries":[entry(scheme_code=True)]},{"entries":[entry(scheme_code="118955")]},
             {"entries":[entry(scheme_code=None)]},                                     # no target
             {"entries":[entry(fund_house="Example Mutual Fund")]},                     # two targets
             {"entries":[entry(scheme_code=None,fund_house=" Example Mutual Fund")]},
             {"entries":[entry(scheme_code=None,fund_house="<script>alert(1)</script>")]},
             {"entries":[entry(event_type="TER_CHANGE")]},{"entries":[entry(event_type="CASH_HIGH")]},{"entries":[entry(event_type=None)]},
             {"entries":[entry(effective_date="2026-12-02")]},                          # after attestation
             {"entries":[entry(source_date="2026-12-02")]},
             {"entries":[entry(effective_date="2026/11/20")]},{"entries":[entry(effective_date="June 30")]},
             {"entries":[entry(source_title="")]},{"entries":[entry(source_title="x"*301)]},{"entries":[entry(source_title=5)]},
             {"entries":[entry(source_url=None)]},
             {"attested_on":"2026-12-13"},{"attested_on":"2026-12-13","entries":[entry(effective_date="2026-12-13",source_date="2026-12-13")]},   # future attestation
             {"attested_on":"yesterday"},{"attested_on":None}]
        for over in bad:
            with self.subTest(over=str(over)[:80]):
                r=self.load(doc(**over));self.assertEqual((r["status"],r["entries"]),("INVALID_IGNORED",[]))
    def test_future_dated_events_are_invalid_even_if_attested_on_is_later_than_today(self):
        r=self.load(doc([entry(effective_date="2026-12-20",source_date="2026-12-10")],attested_on="2026-12-21"))
        self.assertEqual(r["status"],"INVALID_IGNORED")
    def test_size_and_entry_limits(self):
        many=[entry(scheme_code=100000+i) for i in range(fe.MAX_ENTRIES+1)]
        self.assertEqual(self.load(doc(many))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(many[:fe.MAX_ENTRIES]))["status"],"VALID")
        self.assertEqual(self.load(json.dumps(doc())+" "*fe.MAX_BYTES)["status"],"INVALID_IGNORED")   # oversized file
    def test_malformed_json_duplicate_keys_and_nan(self):
        for text in ("{","[]","","null",'{"schema":"FUND-EVENTS-1","schema":"x"}',json.dumps(doc()).replace('"2026-11-20"','NaN')):
            self.assertEqual(self.load(text)["status"],"INVALID_IGNORED",text)
    def test_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            real=Path(d)/"real.json";real.write_text(json.dumps(doc()));link=Path(d)/"fund-events.json";os.symlink(real,link)
            self.assertEqual(fe.load(TODAY,link)["status"],"INVALID_IGNORED")
    def test_the_same_house_event_on_different_dates_is_not_a_duplicate_but_case_variants_are(self):
        house=dict(scheme_code=None,fund_house="Example Mutual Fund",event_type="REGULATOR_ORDER")
        self.assertEqual(self.load(doc([entry(**house),entry(**house,effective_date="2026-11-21")]))["status"],"VALID")
        self.assertEqual(self.load(doc([entry(**house),entry(**{**house,"fund_house":"EXAMPLE  MUTUAL FUND"})]))["status"],"INVALID_IGNORED")
    def test_status_view_has_counts_only(self):
        v=fe.status_view();self.assertNotIn("entries",v);self.assertIn("status",v)
    def test_internal_route_requires_the_service_token(self):
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        from app.main import app
        token="t"*40;client=TestClient(app)
        with patch.dict(os.environ,{"INTERNAL_SERVICE_TOKEN":token}):
            self.assertEqual(client.get("/api/v1/internal/fund-events").status_code,401)
            r=client.get("/api/v1/internal/fund-events",headers={"X-Atlas-Service-Token":token})
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()["entries"],[]) if r.json()["status"]!="VALID" else None
        self.assertEqual(client.get("/api/v1/intelligence/mutual-funds/event-manifest-status").status_code,200)

if __name__=="__main__":unittest.main()
