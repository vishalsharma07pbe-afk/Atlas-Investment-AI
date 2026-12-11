import json,os,tempfile,unittest
from datetime import date
from pathlib import Path
from app import fund_closures as fc

TODAY=date(2026,12,11)
CAT="Open Ended Schemes ( Equity Scheme - Large Cap Fund )"
KEY="Open Ended Schemes(Equity Scheme - Large Cap Fund)|DIRECT|GROWTH"
SNAPS=[{"years":1,"date":"2025-12-10"},{"years":2,"date":"2024-12-11"},{"years":3,"date":"2023-12-11"},{"years":5,"date":"2021-12-10"}]
def entry(**over):
    row={"scheme_code":100001,"event":"MERGED","merged_into_code":100002,"category":CAT,
        "plan":"DIRECT","option":"GROWTH","listed_in_years":[2,3,5],
        "source_url":"https://www.amfiindia.com/net-asset-value/nav-download","source_title":"AMFI NAV reports 2021-12-10 and 2026-12-10"}
    row.update(over);return row
def doc(entries=None,**over):
    d={"schema":fc.VERSION,"authorization_attested":True,"attested_on":"2026-12-01","current_listing_date":"2026-12-01",
       "snapshots":[{"years":1,"date":"2025-12-01"},{"years":2,"date":"2024-11-29"},{"years":3,"date":"2023-12-01"},{"years":5,"date":"2021-12-01"}],
       "entries":entries if entries is not None else [entry()]}
    d.update(over);return d

class FundClosureManifestTests(unittest.TestCase):
    def load(self,content):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fund-closures.json"
            if content is not None:p.write_text(content if isinstance(content,str) else json.dumps(content))
            return fc.load(TODAY,p)
    def test_missing_file_is_visible_and_empty(self):
        r=self.load(None);self.assertEqual((r["status"],r["entries"],r["entry_count"]),("NOT_PRESENT",[],0))
        s=fc.survivorship(r);self.assertEqual((s["status"],s["windows"],s["counts"]),("NOT_PRESENT",[],{}))
    def test_valid_manifest_loads_and_normalizes_category(self):
        r=self.load(doc([entry(scheme_code=200000,event="CLOSED",merged_into_code=None,listed_in_years=[1]),entry()]))
        self.assertEqual(r["status"],"VALID");self.assertEqual([e["scheme_code"] for e in r["entries"]],[100001,200000])
        self.assertEqual(r["entries"][0]["category"],"Open Ended Schemes(Equity Scheme - Large Cap Fund)")
    def test_category_spacing_matches_across_reports(self):
        self.assertEqual(fc.normalize_category("Close Ended Schemes ( Income/Debt Oriented Schemes - Fixed Term Plan )"),
                         fc.normalize_category("Close Ended Schemes(Income/Debt Oriented Schemes - Fixed Term Plan)"))
    def test_stale_after_ninety_days_is_ignored_and_gives_no_counts(self):
        def at(day):
            y,m,d=day.split("-")
            return doc(attested_on=day,current_listing_date=day,snapshots=[{"years":n,"date":f"{int(y)-n}-{m}-{d}"} for n in (1,2,3,5)])
        ok=self.load(at("2026-09-12"));self.assertEqual(ok["status"],"VALID")
        r=self.load(at("2026-09-11"));self.assertEqual((r["status"],r["entries"]),("STALE_IGNORED",[]))
        s=fc.survivorship(r);self.assertEqual((s["windows"],s["counts"]),([],{}))
    def test_future_attestation_or_listing_date_is_invalid(self):
        self.assertEqual(self.load(doc(attested_on="2026-12-12"))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(attested_on="2026-11-30"))["status"],"INVALID_IGNORED")   # listing after attestation
    def test_invalid_files_are_ignored_not_partially_used(self):
        bad=[{"authorization_attested":False},{"schema":"FUND-CLOSURES-1"},{"entries":[]},{"entries":"x"},
             {"entries":[entry(),entry()]},
             {"entries":[entry(scheme_code=0)]},{"entries":[entry(event="DELETED")]},
             {"entries":[entry(merged_into_code=None)]},{"entries":[entry(merged_into_code=100001)]},
             {"entries":[entry(event="CLOSED")]},
             {"entries":[entry(plan="OTHER")]},{"entries":[entry(option="BONUS")]},
             {"entries":[entry(source_url="http://example.org/x")]},
             {"entries":[entry(source_url="https://user:pw@example.org/x")]},
             {"entries":[entry(source_title="")]},
             {"entries":[entry(listed_in_years=[])]},{"entries":[entry(listed_in_years=[2,2])]},
             {"entries":[entry(listed_in_years=[4])]},{"entries":[entry(listed_in_years=["2"])]},
             {"entries":[entry(scheme_code=True)]},{"entries":[entry(category=5)]},
             {"snapshots":[]},{"snapshots":doc()["snapshots"]+[{"years":1,"date":"2025-12-01"}]},
             {"snapshots":[{"years":1,"date":"2025-12-02"}]},                  # after the window start
             {"snapshots":[{"years":1,"date":"2025-11-01"}]},                  # more than 14 days before it
             {"snapshots":[{"years":7,"date":"2019-12-01"}]},
             {"current_listing_date":"not a date"},
             {"unplaced_no_longer_listed":"x"},{"unplaced_no_longer_listed":[{"category":CAT,"years":4,"count":2}]},
             {"unplaced_no_longer_listed":[{"category":CAT,"years":5,"count":0}]},
             {"unplaced_no_longer_listed":[{"category":CAT,"years":5,"count":True}]},
             {"unplaced_no_longer_listed":[{"category":CAT,"years":5,"count":2},{"category":CAT,"years":5,"count":3}]}]
        for over in bad:
            with self.subTest(over=over):
                r=self.load(doc(**over));self.assertEqual((r["status"],r["entries"]),("INVALID_IGNORED",[]))
    def test_listed_year_must_have_a_snapshot(self):
        r=self.load(doc([entry(listed_in_years=[1])],snapshots=[{"years":5,"date":"2021-12-01"}]))
        self.assertEqual(r["status"],"INVALID_IGNORED")
    def test_size_and_entry_limits(self):
        many=[entry(scheme_code=100000+i,merged_into_code=999999) for i in range(fc.MAX_ENTRIES+1)]
        self.assertEqual(self.load(doc(many))["status"],"INVALID_IGNORED")
        self.assertEqual(self.load(doc(many[:fc.MAX_ENTRIES]))["status"],"VALID")
    def test_malformed_json_duplicate_keys_and_nan(self):
        for text in ("{","[]",'{"schema":"FUND-CLOSURES-2","schema":"x"}',json.dumps(doc()).replace('"2023-12-01"','NaN')):
            self.assertEqual(self.load(text)["status"],"INVALID_IGNORED")
    def test_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            real=Path(d)/"real.json";real.write_text(json.dumps(doc()));link=Path(d)/"fund-closures.json";os.symlink(real,link)
            self.assertEqual(fc.load(TODAY,link)["status"],"INVALID_IGNORED")

class SurvivorshipCountTests(unittest.TestCase):
    def counts(self,entries):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"f.json";p.write_text(json.dumps(doc(entries)))
            return fc.survivorship(fc.load(TODAY,p))
    def test_fund_counted_at_each_window_start_it_was_listed(self):
        s=self.counts([entry(scheme_code=1,event="CLOSED",merged_into_code=None,listed_in_years=[1,2,3,5])])
        self.assertEqual(s["counts"][KEY],{"1":1,"2":1,"3":1,"5":1});self.assertEqual(s["windows"],[1,2,3,5])
    def test_fund_that_closed_before_the_window_start_is_not_counted_for_it(self):
        # Listed at the 5-year and 3-year starts, gone before the 2-year start.
        s=self.counts([entry(scheme_code=1,event="CLOSED",merged_into_code=None,listed_in_years=[3,5])])
        self.assertEqual(s["counts"][KEY],{"3":1,"5":1});self.assertNotIn("2",s["counts"][KEY])
    def test_merged_fund_counts_once_and_its_target_is_not_added(self):
        s=self.counts([entry(scheme_code=1,merged_into_code=2,listed_in_years=[2,3]),entry(scheme_code=3,merged_into_code=2,listed_in_years=[2])])
        self.assertEqual(s["counts"][KEY],{"2":2,"3":1})        # two merged funds, each once; scheme 2 is never counted here
    def test_only_owner_refined_entries_count_as_confirmed_closed_or_merged(self):
        s=self.counts([entry(scheme_code=1,event="NO_LONGER_LISTED",merged_into_code=None,listed_in_years=[5]),
                       entry(scheme_code=2,event="CLOSED",merged_into_code=None,listed_in_years=[5]),
                       entry(scheme_code=3,event="MERGED",merged_into_code=9,listed_in_years=[3,5])])
        self.assertEqual(s["counts"][KEY],{"3":1,"5":3});self.assertEqual(s["confirmed"][KEY],{"3":1,"5":2})
    def test_unplaced_counts_pass_through_by_normalized_category_only_when_valid(self):
        rows=[{"category":CAT,"years":5,"count":7},{"category":CAT,"years":3,"count":2}]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"f.json";p.write_text(json.dumps(doc(unplaced_no_longer_listed=rows)))
            s=fc.survivorship(fc.load(TODAY,p))
            self.assertEqual(s["unplaced"],{"Open Ended Schemes(Equity Scheme - Large Cap Fund)":{"5":7,"3":2}})
            p.write_text(json.dumps(doc(unplaced_no_longer_listed=rows,attested_on="2026-12-01",current_listing_date="2026-12-01")|{"authorization_attested":False}))
            self.assertEqual(fc.survivorship(fc.load(TODAY,p))["unplaced"],{})
        self.assertEqual(self.counts([entry()])["unplaced"],{})       # the field is optional
    def test_buckets_are_per_category_plan_and_option(self):
        s=self.counts([entry(scheme_code=1),entry(scheme_code=2,plan="REGULAR",merged_into_code=9),entry(scheme_code=3,option="IDCW",merged_into_code=9)])
        self.assertEqual(len(s["counts"]),3)
    def test_status_view_never_claims_closed_funds_are_ranked(self):
        v=fc.status_view();self.assertIs(v["closed_funds_included"],False);self.assertNotIn("entries",v)

if __name__=="__main__":unittest.main()

class InternalRouteTests(unittest.TestCase):
    def test_route_requires_the_service_token_and_returns_counts_only(self):
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        from app.main import app
        token="t"*40;client=TestClient(app)
        with patch.dict(os.environ,{"INTERNAL_SERVICE_TOKEN":token}):
            self.assertEqual(client.get("/api/v1/internal/fund-closures/survivorship").status_code,401)
            r=client.get("/api/v1/internal/fund-closures/survivorship",headers={"X-Atlas-Service-Token":token})
        self.assertEqual(r.status_code,200)
        self.assertEqual(set(r.json()),{"status","attested_on","current_listing_date","windows","counts","confirmed","unplaced"})
