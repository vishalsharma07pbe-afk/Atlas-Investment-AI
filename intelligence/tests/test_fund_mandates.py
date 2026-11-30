import copy
import json
import os
import tempfile
import unittest
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import decision_quality, fund_local_evidence as local, fund_mandates, research_synthesis
from test_fund_local_evidence import fixture, TODAY


class MandateHistoryTests(unittest.TestCase):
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
