import json,os,tempfile,unittest
from datetime import date
from pathlib import Path
from app import fund_closures as fc

TODAY=date(2026,12,11)
def entry(**over):
    row={"scheme_code":100001,"event":"MERGED","merged_into_code":100002,"category":"Equity Scheme - Large Cap Fund",
        "plan":"DIRECT","option":"GROWTH","effective_date":"2026-06-30",
        "source_url":"https://example.org/merger-notice","source_title":"Example merger notice"}
    row.update(over);return row
def doc(entries=None,**over):
    d={"schema":fc.VERSION,"authorization_attested":True,"attested_on":"2026-11-01","entries":entries if entries is not None else [entry()]}
    d.update(over);return d

class FundClosureManifestTests(unittest.TestCase):
    def load(self,content):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fund-closures.json"
            if content is not None:p.write_text(content if isinstance(content,str) else json.dumps(content))
            return fc.load(TODAY,p)
    def test_missing_file_is_visible_and_empty(self):
        r=self.load(None);self.assertEqual((r["status"],r["entries"],r["entry_count"]),("NOT_PRESENT",[],0))
    def test_valid_manifest_loads_sorted(self):
        r=self.load(doc([entry(scheme_code=200000,event="CLOSED",merged_into_code=None),entry()]))
        self.assertEqual(r["status"],"VALID");self.assertEqual([e["scheme_code"] for e in r["entries"]],[100001,200000])
        self.assertEqual(r["attested_on"],"2026-11-01")
    def test_stale_after_ninety_days_is_ignored(self):
        ok=self.load(doc(attested_on="2026-09-12"));self.assertEqual(ok["status"],"VALID")
        r=self.load(doc(attested_on="2026-09-11"));self.assertEqual((r["status"],r["entries"]),("STALE_IGNORED",[]))
    def test_future_attestation_is_invalid(self):
        self.assertEqual(self.load(doc(attested_on="2026-12-12"))["status"],"INVALID_IGNORED")
    def test_invalid_files_are_ignored_not_partially_used(self):
        bad=[{"authorization_attested":False},{"schema":"OTHER"},{"entries":[]},{"entries":"x"},
             {"entries":[entry(),entry()]},                                  # duplicate code
             {"entries":[entry(),entry(scheme_code=0)]},
             {"entries":[entry(event="DELETED")]},
             {"entries":[entry(merged_into_code=None)]},                     # merged needs target
             {"entries":[entry(merged_into_code=100001)]},                   # merged into itself
             {"entries":[entry(event="CLOSED")]},                            # closed must not name a target
             {"entries":[entry(plan="OTHER")]},{"entries":[entry(option="BONUS")]},
             {"entries":[entry(source_url="http://example.org/x")]},
             {"entries":[entry(source_url="https://user:pw@example.org/x")]},
             {"entries":[entry(source_title="")]},
             {"entries":[entry(effective_date="2026-11-02")]},               # after attestation
             {"entries":[entry(effective_date="June 30")]},
             {"entries":[entry(scheme_code=True)]},
             {"entries":[entry()]*1+[entry(scheme_code=100003,category=5)]}]
        for over in bad:
            with self.subTest(over=over):
                r=self.load(doc(**over));self.assertEqual((r["status"],r["entries"]),("INVALID_IGNORED",[]))
    def test_size_and_entry_limits(self):
        many=[entry(scheme_code=100000+i,merged_into_code=999999) for i in range(fc.MAX_ENTRIES+1)]
        self.assertEqual(self.load(doc(many))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(many[:fc.MAX_ENTRIES]))["status"],"VALID")
    def test_malformed_json_duplicate_keys_and_nan(self):
        for text in ("{","[]",'{"schema":"FUND-CLOSURES-1","schema":"x"}',json.dumps(doc()).replace('"2026-06-30"','NaN')):
            self.assertEqual(self.load(text)["status"],"INVALID_IGNORED")
    def test_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            real=Path(d)/"real.json";real.write_text(json.dumps(doc()));link=Path(d)/"fund-closures.json";os.symlink(real,link)
            self.assertEqual(fc.load(TODAY,link)["status"],"INVALID_IGNORED")
    def test_status_view_never_claims_closed_funds_are_included(self):
        v=fc.status_view();self.assertIs(v["closed_funds_included"],False);self.assertNotIn("entries",v)

if __name__=="__main__":unittest.main()
