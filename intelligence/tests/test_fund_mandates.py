import copy
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import decision_quality, fund_local_evidence as local, fund_mandates, research_synthesis
from test_fund_local_evidence import fixture, TODAY


class MandateHistoryTests(unittest.TestCase):
    def test_alternate_notice_survives_native_reattachment_and_conflicts_are_visible(self):
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        notice={"scheme_code":"120001","isin_growth":"INF123456789",
                "scheme_name":"Parag Parikh Large Cap Fund","published_on":"2026-05-06",
                "effective_on":"2026-05-16","old_benchmark":"NIFTY 50 TRI",
                "new_benchmark":"NIFTY 100 TRI",
                "source_url":"https://amc.ppfas.com/downloads/notice/benchmark-change.pdf",
                "source_sha256":"a"*64,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
        row={"identifier":"120001","isin_growth":"INF123456789","qualified":False,
             "name":"Parag Parikh Large Cap Fund - Direct Plan - Growth",
             "fund_evidence":{"alternate_reported_mandate_changes":[notice]}}
        report={"funds":[{"items":[row]}]}
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"mandates.sqlite")
            fund_mandates.attach_reported_changes(report,connect,instant)
            self.assertEqual(row["fund_evidence"]["reported_mandate_changes"],[notice])
            rival={**notice,"old_benchmark":"NIFTY 500 TRI","source_sha256":"b"*64}
            self.assertTrue(fund_mandates.record_observation(connect,rival,instant))
            fund_mandates.attach_reported_changes(report,connect,instant)
            context=row["fund_evidence"]
            self.assertEqual(len(context["reported_mandate_changes"]),2)
            self.assertEqual(context["reported_mandate_timeline"]["status"],"CONFLICT_REVIEW_REQUIRED")
            self.assertFalse(context["reported_mandate_timeline"]["qualified"])
            self.assertNotIn("benchmark_context",context)
            row["isin_growth"]="INF000000001"
            fund_mandates.attach_reported_changes(report,connect,instant)
            self.assertFalse(row["fund_evidence"].get("reported_mandate_changes"))

    def test_persisted_notices_recover_and_conflict_without_mandate_qualification(self):
        url="https://amc.ppfas.com/downloads/notice/benchmark-change.pdf"
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"mandates.sqlite")
            row={"scheme_code":"120001","isin_growth":"INF123456789",
                 "scheme_name":"Parag Parikh Large Cap Fund","published_on":"2026-05-06",
                 "effective_on":"2026-05-16","old_benchmark":"NIFTY 50 TRI",
                 "new_benchmark":"NIFTY 100 TRI","source_url":url,"source_sha256":"a"*64,
                 "status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
            self.assertTrue(fund_mandates.record_observation(connect,row,instant))
            later=instant+timedelta(days=31)
            recovered=fund_mandates.retained_observations(connect,{"120001"},later)
            self.assertEqual(len(recovered),1)
            self.assertFalse(recovered[0]["qualified"])
            self.assertFalse(fund_mandates.record_observation(connect,{**row,"qualified":True},instant))
            rival={**row,"source_sha256":"b"*64,"old_benchmark":"NIFTY 500 TRI"}
            self.assertTrue(fund_mandates.record_observation(connect,rival,instant))
            conflicts=fund_mandates.retained_observations(connect,{"120001"},later)
            self.assertEqual({v["status"] for v in conflicts},{"MANDATE_CHANGE_CONFLICT_REVIEW"})
            self.assertEqual(fund_mandates.retained_observations(connect,{"120002"},later),[])

    def test_notice_timeline_requires_continuity_and_never_infers_complete_mandate(self):
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        row={"scheme_code":"120001","isin_growth":"INF123456789",
             "scheme_name":"Parag Parikh Large Cap Fund","published_on":"2026-05-06",
             "effective_on":"2026-05-16","old_benchmark":"NIFTY 50 TRI",
             "new_benchmark":"NIFTY 100 TRI",
             "source_url":"https://amc.ppfas.com/downloads/notice/benchmark-change.pdf",
             "source_sha256":"a"*64,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
        next_notice={**row,"published_on":"2026-10-01","effective_on":"2026-10-10",
                     "old_benchmark":"NIFTY 100 TRI","new_benchmark":"NIFTY 500 TRI","source_sha256":"b"*64}
        upcoming={**next_notice,"published_on":"2026-12-01","effective_on":"2026-12-20",
                  "old_benchmark":"NIFTY 500 TRI","new_benchmark":"NIFTY 50 TRI","source_sha256":"c"*64}
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"timeline.sqlite")
            for notice in (row,next_notice,upcoming):
                self.assertTrue(fund_mandates.record_observation(connect,notice,instant))
            self.assertEqual(fund_mandates.retained_observations(connect,{"120001"},instant-timedelta(seconds=1)),[])
            observations=fund_mandates.retained_observations(connect,{"120001"},instant)
            timeline=fund_mandates.reported_timeline(observations,instant.date())
            self.assertEqual(timeline["status"],"REPORTED_TRANSITIONS_ONLY")
            self.assertFalse(timeline["qualified"])
            self.assertEqual(len(timeline["transitions"]),2)
            self.assertEqual(len(timeline["upcoming"]),1)
            self.assertIn("ORIGINAL_MANDATE_AND_COMPLETE_NOTICE_HISTORY_REQUIRED",timeline["missing_evidence"])
            missing=fund_mandates.reported_timeline([row,{**next_notice,"old_benchmark":"BSE 100 TRI"}],instant.date())
            self.assertEqual(missing["status"],"INTERVENING_NOTICE_OR_REVIEW_REQUIRED")
            self.assertEqual(len(missing["continuity_gaps"]),1)
            conflict=fund_mandates.reported_timeline([row,{**row,"new_benchmark":"NIFTY 500 TRI"}],instant.date())
            self.assertEqual(conflict["status"],"CONFLICT_REVIEW_REQUIRED")
            self.assertFalse(conflict["qualified"])

    def test_upcoming_publisher_change_is_visible_without_becoming_effective_history(self):
        instant=datetime(2026,12,2,tzinfo=timezone.utc)
        row={"scheme_code":"120001","isin_growth":"INF123456789",
             "scheme_name":"Parag Parikh Large Cap Fund","published_on":"2026-12-02",
             "effective_on":"2026-12-20","old_benchmark":"NIFTY 50 TRI",
             "new_benchmark":"NIFTY 100 TRI","source_url":"https://amc.ppfas.com/downloads/notice/change.pdf",
             "source_sha256":"a"*64,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"mandates.sqlite")
            self.assertTrue(fund_mandates.record_observation(connect,row,instant))
            found=fund_mandates.retained_observations(connect,{"120001"},instant)
            self.assertEqual(found[0]["effective_on"],"2026-12-20")
            self.assertFalse(found[0]["qualified"])
            self.assertFalse(fund_mandates.record_observation(connect,{**row,"effective_on":"2027-06-01"},instant))

    def test_permitted_amc_notice_is_unlinked_and_publisher_bound(self):
        cases=(("https://amc.ppfas.com/downloads/notice/benchmark-change.pdf",
                "Parag Parikh Large Cap Fund"),
               ("https://www.itiamc.com/downloads/benchmark-change.pdf",
                "ITI Large Cap Fund"))
        for url,scheme in cases:
            with self.subTest(url=url):
                text=("Change in Benchmark: with effect from May 16, 2026: "
                      "Scheme Name Existing Benchmark Revised Benchmark "
                      +scheme+" NIFTY 50 TRI NIFTY 100 Index TRI "
                      "Date : May 6, 2026 Authorised Signatory")
                result=fund_mandates.reported_change(text,url,"a"*64)
                self.assertEqual((result["scheme_name"],result["old_benchmark"],result["new_benchmark"]),
                                 (scheme,"NIFTY 50 TRI","NIFTY 100 TRI"))
                self.assertFalse(result["qualified"])
                self.assertIsNone(fund_mandates.reported_change(text.replace(scheme,"DSP Large Cap Fund"),url,"a"*64))
                self.assertIsNone(fund_mandates.reported_change(text,url.replace(".com/",".com.evil.test/"),"a"*64))
                self.assertIsNone(fund_mandates.reported_change(text+" Change in Benchmark:",url,"a"*64))

    def test_reported_trustee_change_remains_unlinked_until_exact_scheme_history(self):
        url="https://www.dspim.com/media/pages/downloads/1b7885e7cb-1778074198/20.-notice-cum-addendum-to-sid-kim-change-in-benchmark-and-fund-manager.pdf"
        text=("Change in Benchmark: Trustee approved with effect from May 16, 2026: "
              "Scheme Name Existing Benchmark Revised Benchmark DSP Large Cap Fund "
              "(Ex. DSP Top 100 Equity Fund) BSE 100 TRI NIFTY 100 Index TRI "
              "Date : May 6, 2026 Authorised Signatory")
        reported=fund_mandates.reported_change(text,url,"a"*64)
        self.assertEqual(reported["effective_on"],"2026-05-16")
        self.assertFalse(reported["qualified"])
        self.assertNotIn("scheme_code",reported)
        self.assertIsNone(fund_mandates.reported_change(text.replace("BSE 100 TRI","BSE 100 Index"),url,"a"*64))
        another=text.replace("May 16, 2026","June 10, 2026").replace("May 6, 2026","June 2, 2026").replace(
            "DSP Large Cap Fund (Ex. DSP Top 100 Equity Fund)","DSP Mid Cap Fund").replace(
            "BSE 100 TRI NIFTY 100 Index TRI","NIFTY 100 TRI NIFTY MIDCAP 150 Index TRI")
        extracted=fund_mandates.reported_change(another,url,"b"*64)
        self.assertEqual((extracted["scheme_name"],extracted["effective_on"],extracted["new_benchmark"]),
                         ("DSP Mid Cap Fund","2026-06-10","NIFTY MIDCAP 150 TRI"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "evidence.json"
        self.docs = self.path.parent / "mandates"
        self.docs.mkdir()
        evidence = b"%PDF-fixture-only benchmark change notice"
        self.digest = sha256(evidence).hexdigest()
        (self.docs / (self.digest + ".pdf")).write_bytes(evidence)
        self.data, self.row, self.days = fixture()
        self.identity = self.data["schemes"][0]["isin_growth"]
        self.row.update(scheme_code=123456, isin_growth=self.identity, amfi_plan="DIRECT", amfi_option="GROWTH")
        self.candidate = SimpleNamespace(identifier="123456", plan="DIRECT", option="GROWTH", category="LARGE_CAP", category_verified=True)
        self.switch = self.days[75] + timedelta(days=2)
        self.first_name, self.last_name = "NIFTY 50 TRI", "NIFTY 100 TRI"
        self.data["indices"] = []
        for benchmark, initial, step in ((self.first_name, 317, 1), (self.last_name, 97, 2)):
            dates = sorted([*self.days, self.switch])
            rate = lambda d: initial + step * (d - dates[0]).days / 7
            self.data["indices"].append({"benchmark": benchmark, "source_url": local.TRI_SOURCE,
                "series_type": "GROSS_TOTAL_RETURN_INDEX", "observations": [{"date": d.isoformat(), "tri":rate(d)} for d in dates]})
        self.scheme = self.data["schemes"][0]
        self.scheme["mandate_history"] = [
            {"benchmark": name, "from_close": a.isoformat(), "through_close": b.isoformat(),
             "published_on": a.isoformat(), "source_url": "https://portal.amfiindia.com/mandate-fixture.pdf",
             "source_sha256": self.digest}
            for name, a, b in ((self.first_name, self.days[0], self.switch), (self.last_name, self.switch, self.days[-1]))]
        self.short = {"identifier": "123456", "isin_growth":self.identity, "nav_date":self.row["nav_date"],
                      "qualified":False, "status":"HISTORICAL_RESEARCH_ONLY"}
        self.permissions = patch.dict(os.environ, {"MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"true","ATLAS_MF_LOCAL_EVIDENCE_ENABLED":"true"})
        self.permissions.start()
        self.addCleanup(self.permissions.stop)

    def report(self):
        self.path.write_text(json.dumps(self.data))
        loaded = local.load(TODAY,self.path)
        return local.reports([self.candidate], [self.row], loaded,TODAY)["123456"]

    def test_midweek_switch_chains_returns_and_survives_snapshot(self):
        detail = self.report()
        comparison = detail["benchmark_comparison"]
        self.assertEqual(comparison["status"], fund_mandates.BASIS)
        partitions = comparison["mandate_segments"]
        self.assertEqual(partitions[0]["through_close"], partitions[1]["from_close"])
        self.assertEqual(partitions[1]["from_close"], self.switch.isoformat())
        self.assertNotIn("source_url", partitions[0])
        years = (self.days[-1] - self.days[0]).days / 365.2425
        old, new = [{x["date"]: x["tri"] for x in idx["observations"]} for idx in self.data["indices"]]
        switch = self.switch.isoformat()
        result = old[switch] / old[self.days[0].isoformat()] * new[self.days[-1].isoformat()] / new[switch]
        self.assertAlmostEqual(comparison["windows"][-1]["tri_cagr_percent"], 100*(result**(1/years)-1), places=4)
        full = {**self.short, "plan":"DIRECT", "option":"GROWTH", "category":"LARGE_CAP", "local_export_evidence":detail}
        stored = research_synthesis.compact_fund_context([self.short],[full],"LARGE_CAP",TODAY)
        def read(**kw):
            return research_synthesis.saved_fund_context(self.short,stored,"LARGE_CAP",TODAY,
                website=False, secondary=False, **kw)
        b = read(local=True,tri=False)["benchmark_context"]
        row = {**self.short, "fund_evidence":{"benchmark_context": b}}
        self.assertIn("MATCHED_TRI_HISTORY",decision_quality.fund(row,TODAY)["supported_checks"])
        self.assertNotIn("benchmark_context",read(local=False,tri=True))
        b["mandate_isin"] = "INF000000001"
        self.assertIn("MATCHED_TRI_HISTORY",decision_quality.fund(row,TODAY)["missing_checks"])

    def test_gaps_ambiguity_tampering_and_missing_switch_fix(self):
        original = copy.deepcopy(self.data)
        for condition in ("gap","overlap","publication","missing_fix","wrong_digest"):
            with self.subTest(condition=condition):
                self.data = copy.deepcopy(original)
                s = self.data["schemes"][0]["mandate_history"][1]
                if condition in ("gap","overlap"):
                    s["from_close"] = (self.switch + timedelta(days=1 if condition == "gap" else -1)).isoformat()
                if condition == "publication":
                    s["published_on"] = (self.switch+timedelta(days=1)).isoformat()
                if condition == "missing_fix":
                    observations = self.data["indices"][0]["observations"]
                    observations[:] = [v for v in observations if v["date"] != self.switch.isoformat()]
                if condition == "wrong_digest":
                    s["source_sha256"] = "b"*64
                self.assertNotEqual(self.report()["benchmark_comparison"]["status"],fund_mandates.BASIS)

    def test_single_benchmark_and_proxy_policy(self):
        first, last = self.days[0].isoformat(), self.days[-1].isoformat()
        segment = self.scheme["mandate_history"][-1]
        self.scheme["mandate_history"] = [{**segment, "from_close": first, "through_close": last, "published_on": first}]
        self.assertEqual(self.report()["benchmark_comparison"]["status"], fund_mandates.BASIS)
        self.data["schemes"].clear()
        proxy = self.report()["benchmark_comparison"]
        self.assertEqual(proxy["benchmark_scope"], "CATEGORY_PROXY_NOT_FUND_MANDATE")
        b = {"basis": proxy["status"], "benchmark_scope": proxy["benchmark_scope"],
             "rolling_outperformance_percent":99,"three_year_difference_pp":12}
        self.assertIn("MATCHED_TRI_HISTORY", decision_quality.fund({**self.short, "fund_evidence":{"benchmark_context":b}}, TODAY)["missing_checks"])

    def test_dsp_notice_and_exact_bse_gross_export_use_the_normal_mandate_path(self):
        previous=self.data["indices"][0]
        previous.update(benchmark="BSE 100 TRI",source_url=local.BSE_TRI_SOURCE,publisher_ticker="BSE100T")
        old,new=self.scheme["mandate_history"]
        old["benchmark"]="BSE 100 TRI"
        new["source_url"]="https://www.dspim.com/media/pages/downloads/1b7885e7cb-1778074198/20.-notice-cum-addendum-to-sid-kim-change-in-benchmark-and-fund-manager.pdf"
        comparison=self.report()["benchmark_comparison"]
        self.assertEqual(comparison["status"],fund_mandates.BASIS)
        self.assertEqual([s["benchmark"] for s in comparison["mandate_segments"]],["BSE 100 TRI","NIFTY 100 TRI"])
        previous["publisher_ticker"]="BSE100"
        with self.assertRaisesRegex(ValueError,"INDEX_IDENTITY"):
            local.parse(json.dumps(self.data).encode(),TODAY)
        previous["publisher_ticker"]="BSE100T"
        new["source_url"]=new["source_url"].replace("dspim.com","dspim.com.invalid")
        self.assertNotEqual(self.report()["benchmark_comparison"]["status"],fund_mandates.BASIS)

    def test_unavailable_notice_ledger_vetoes_existing_matched_tri(self):
        comparison=self.report()["benchmark_comparison"]
        context={**comparison,"basis":fund_mandates.BASIS,
                 "three_year_difference_pp":1,"rolling_outperformance_percent":80}
        row={**self.short,"fund_evidence":{"benchmark_context":context}}
        report={"funds":[{"items":[row]}]}
        instant=datetime.combine(TODAY,datetime.min.time(),tzinfo=timezone.utc)
        def broken():raise sqlite3.OperationalError("unavailable")
        self.assertIn("MATCHED_TRI_HISTORY",decision_quality.fund(row,TODAY)["supported_checks"])
        self.assertEqual(fund_mandates.attach_reported_changes(report,broken,instant),[])
        self.assertEqual(row["fund_evidence"]["mandate_notice_read_status"],"UNAVAILABLE")
        self.assertIn("MATCHED_TRI_HISTORY",decision_quality.fund(row,TODAY)["missing_checks"])
        with tempfile.TemporaryDirectory() as tmp:
            def connect():return sqlite3.connect(Path(tmp)/"notices.sqlite")
            self.assertEqual(fund_mandates.attach_reported_changes(report,connect,instant),[])
            self.assertEqual(row["fund_evidence"]["mandate_notice_read_status"],"AVAILABLE")
            self.assertIn("MATCHED_TRI_HISTORY",decision_quality.fund(row,TODAY)["supported_checks"])
        self.assertFalse(fund_mandates.verify_document(self.docs,"../invalid"))

    def test_notice_compatibility_never_certifies_a_mandate_and_flags_conflicts(self):
        context=self.report()["benchmark_comparison"]
        nav_date=self.row["nav_date"]
        effective=self.switch+timedelta(days=1)
        notice={"scheme_code":"123456","isin_growth":self.identity,
                "scheme_name":"DSP Large Cap Fund",
                "published_on":(self.switch-timedelta(days=5)).isoformat(),
                "effective_on":effective.isoformat(),"old_benchmark":self.first_name,
                "new_benchmark":self.last_name,
                "source_url":"https://www.dspim.com/media/pages/downloads/1b7885e7cb-1778074198/change.pdf",
                "source_sha256":"e"*64,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
        def conflicts(rows):
            return fund_mandates.notice_conflicts(context,rows,"123456",self.identity,nav_date)
        self.assertEqual(conflicts([notice]),[])
        self.assertEqual(conflicts([{**notice,"old_benchmark":"NIFTY 500 TRI"}]),[effective.isoformat()])
        self.assertEqual(conflicts([{**notice,"status":"MANDATE_CHANGE_CONFLICT_REVIEW"}]),[effective.isoformat()])
        self.assertEqual(conflicts([{**notice,"isin_growth":"INF000000001"}]),[])
        future=(date.fromisoformat(nav_date)+timedelta(days=1)).isoformat()
        self.assertEqual(conflicts([{**notice,"effective_on":future}]),[])
        self.assertFalse(notice["qualified"])
