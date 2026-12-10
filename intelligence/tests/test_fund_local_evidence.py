import unittest,json
from datetime import date,timedelta
from hashlib import sha256
from app import fund_local_evidence as f
TODAY=date(2026,11,27)
def fixture():
    days=[TODAY-timedelta(days=1,weeks=156-i) for i in range(157)]
    data={"schema":f.VERSION,"authorization_attested":True,"indices":[{"benchmark":"NIFTY 100 TRI","source_url":f.TRI_SOURCE,"series_type":"GROSS_TOTAL_RETURN_INDEX","observations":[{"date":d.isoformat(),"tri":100+i} for i,d in enumerate(days)]}],"schemes":[{"scheme_code":123456,"isin_growth":"INF179K01BB2","plan":"DIRECT","option":"GROWTH","benchmark":"NIFTY 100 TRI","source_url":f.AMFI_DISCLOSURE,"ter_source_url":f.AMFI_SOURCE,"disclosure_date":"2026-11-20","ter_date":"2026-11-19","ter_percent":.5,"riskometer":"VERY_HIGH","riskometer_date":"2026-10-31"}]}
    row={"nav_date":days[-1].isoformat(),"weekly_anchor_series":[{"date":d.isoformat(),"nav":100+2*i} for i,d in enumerate(days)],"matched_weekly_comparison":{"methodology":"MF-WEEKLY-MATCH-1","first_date":days[0].isoformat(),"last_date":days[-1].isoformat(),"date_digest":sha256("".join(d.isoformat()+"\n" for d in days).encode()).hexdigest()}}
    return data,row,days
class LocalEvidenceTests(unittest.TestCase):
    def test_local_export_rejects_nonregular_and_oversized_inputs(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(f,"permitted",return_value=True):
            path=Path(tmp)/"evidence.json"
            path.write_bytes(b"")
            self.assertEqual(f.load(TODAY,path)["status"],"MISSING_OR_INVALID_LOCAL_EXPORTS")
            with path.open("wb") as stream:stream.truncate(f.MAX_BYTES+1)
            self.assertEqual(f.load(TODAY,path)["status"],"MISSING_OR_INVALID_LOCAL_EXPORTS")
            data,_,_=fixture()
            path.write_text(json.dumps(data))
            self.assertEqual(f.load(TODAY,path)["status"],"LOCAL_EXPORTS_LOADED")
            alias=Path(tmp)/"alias.json";alias.symlink_to(path)
            self.assertEqual(f.load(TODAY,alias)["status"],"MISSING_OR_INVALID_LOCAL_EXPORTS")

    def test_exact_total_return_comparison(self):
        data,row,days=fixture()
        loaded=f.parse(json.dumps(data).encode(),TODAY)
        values=loaded["indices"]["NIFTY 100 TRI"]
        report=f.compare(row,values)
        self.assertEqual(report["matched_anchors"],157)
        self.assertEqual(report["rolling_windows"],105)
        self.assertGreater(report["windows"][1]["difference_pp"],0)
        del values[days[8]]
        self.assertIsNone(f.compare(row,values))
    def test_no_price_index_and_duplicate_rows(self):
        data,_,_=fixture();data["indices"][0]["series_type"]="PRICE_INDEX"
        with self.assertRaises(ValueError):f.parse(json.dumps(data).encode(),TODAY)
        data,_,_=fixture();data["schemes"].append(data["schemes"][0])
        with self.assertRaises(ValueError):f.parse(json.dumps(data).encode(),TODAY)
    def test_tri_funnel_distinguishes_mandate_and_dates(self):
        from types import SimpleNamespace
        data,row,days=fixture();loaded=f.parse(json.dumps(data).encode(),TODAY)
        row.update(scheme_code=123456,isin_growth="INF179K01BB2",amfi_plan="DIRECT",amfi_option="GROWTH")
        candidate=SimpleNamespace(identifier="123456",plan="DIRECT",option="GROWTH",category="LARGE_CAP",category_verified=True)
        loaded["status"]="LOCAL_EXPORTS_LOADED"
        report=f.reports([candidate],[row],loaded,TODAY)
        counts=f.comparison_diagnostics([candidate],[row],loaded,TODAY,report)["counts"]
        self.assertEqual(counts["disclosed_benchmark_compared"],1)
        self.assertEqual(counts["mandate_history_missing"],1)
        self.assertEqual(counts["mandate_compared"],0)
        del loaded["indices"]["NIFTY 100 TRI"][days[8]]
        counts=f.comparison_diagnostics([candidate],[row],loaded,TODAY,{})["counts"]
        self.assertEqual(counts["index_anchor_dates_missing"],1)
    def test_changed_anchor_digest_rejected(self):
        data,row,_=fixture();loaded=f.parse(json.dumps(data).encode(),TODAY)
        row["matched_weekly_comparison"]["date_digest"]="b"*64
        self.assertIsNone(f.compare(row,loaded["indices"]["NIFTY 100 TRI"]))

    def test_paired_risk_preserves_exact_drawdown_capture_and_cash_assumptions(self):
        _,row,days=fixture()
        levels=[100.0,90.0,100.0,105.0]+[105.0]*153
        for point,value in zip(row["weekly_anchor_series"],levels):point["nav"]=value
        report=f.compare(row,dict(zip(days,levels)))
        risk=report["matched_weekly_risk"]
        self.assertEqual(risk["beta"],1.0)
        self.assertEqual(risk["upside_capture"],{"weeks":2,"capture_percent":100.0})
        self.assertEqual(risk["downside_capture"],{"weeks":1,"capture_percent":100.0})
        self.assertEqual(risk["fund_drawdown"],{"maximum_drawdown_percent":-10.0,"peak_date":days[0].isoformat(),
            "trough_date":days[1].isoformat(),"recovery_date":days[2].isoformat(),"peak_to_recovery_days":14})
        self.assertEqual(risk["fund_drawdown"],risk["benchmark_drawdown"])
        self.assertEqual(report["annualized_weekly_active_volatility_percent"],0)
        flat=f.compare(row,{day:100.0 for day in days})["matched_weekly_risk"]
        self.assertIsNone(flat["beta"])
        self.assertIsNone(flat["downside_capture"]["capture_percent"])
        self.assertEqual(flat["risk_free_adjustment"],"RISK_FREE_SERIES_UNAVAILABLE")

    def test_cost_only_import_and_same_date_conflict(self):
        from types import SimpleNamespace
        data,row,_=fixture()
        raw=(",".join(f.TER_FIELDS)+"\n123456,INF179K01BB2,DIRECT,GROWTH,2026-11-26,0.3,0.05,0.05,0.1,0.5\n").encode()
        ter=f.parse_ter(raw,TODAY)
        candidate=SimpleNamespace(identifier="123456",plan="DIRECT",option="GROWTH")
        row.update(scheme_code=123456,isin_growth="INF179K01BB2")
        report=f.reports([candidate],[row],{"status":"MISSING_OR_INVALID_LOCAL_EXPORTS"},TODAY,ter=ter)["123456"]
        self.assertEqual(report["disclosure"]["ter_percent"],.5)
        self.assertIsNone(report["disclosure"]["benchmark"])
        self.assertIsNone(report["benchmark_comparison"])
        self.assertEqual(report["ter_components_evidence"]["status"],"OPERATOR_NORMALIZED_TER_COMPONENTS")
        self.assertEqual(f.reports([candidate],[row,row],{},TODAY,ter=ter),{})
        self.assertEqual(f.reports([candidate],[row],{},TODAY+timedelta(days=8),ter=ter),{})
        with self.assertRaises(ValueError):f.parse_ter(raw.replace(b",0.1,0.5",b",0.1,0.3"),TODAY)
        data["schemes"][0].update(ter_date="2026-11-26",disclosure_date="2026-11-26",ter_percent=.8)
        loaded={**f.parse(json.dumps(data).encode(),TODAY),"status":"LOCAL_EXPORTS_LOADED"}
        conflict=f.reports([candidate],[row],loaded,TODAY,ter=ter)["123456"]
        self.assertIsNone(conflict["disclosure"]["ter_percent"])
        self.assertEqual(conflict["ter_components_evidence"]["status"],"CONFLICTING_SAME_DATE_TER")

    def test_mandate_only_evidence_does_not_require_unrelated_fee_or_riskometer(self):
        from types import SimpleNamespace
        from tempfile import TemporaryDirectory
        from pathlib import Path
        data,row,days=fixture()
        scheme=data["schemes"][0]
        scheme.update(ter_date=None,ter_percent=None,riskometer=None,riskometer_date=None)
        raw=b"%PDF-1.4 fixture";digest=sha256(raw).hexdigest()
        scheme["mandate_history"]=[{"benchmark":"NIFTY 100 TRI","from_close":days[0].isoformat(),
            "through_close":days[-1].isoformat(),"published_on":(days[0]-timedelta(days=1)).isoformat(),
            "source_sha256":digest,"source_url":"https://www.amfiindia.com/mandate.pdf"}]
        row.update(scheme_code=123456,isin_growth=scheme["isin_growth"],amfi_plan="DIRECT",amfi_option="GROWTH")
        candidate=SimpleNamespace(identifier="123456",plan="DIRECT",option="GROWTH",category="LARGE_CAP",category_verified=True)
        with TemporaryDirectory() as tmp:
            directory=Path(tmp);(directory/(digest+".pdf")).write_bytes(raw)
            loaded={**f.parse(json.dumps(data).encode(),TODAY),"status":"LOCAL_EXPORTS_LOADED","mandate_directory":directory}
            report=f.reports([candidate],[row],loaded,TODAY)["123456"]
            self.assertEqual(report["benchmark_comparison"]["status"],f.fund_mandates.BASIS)
            self.assertIsNone(report["disclosure"]["ter_percent"])
            self.assertIsNone(report["disclosure"]["riskometer"])
            (directory/(digest+".pdf")).unlink()
            report=f.reports([candidate],[row],loaded,TODAY)["123456"]
            self.assertNotEqual(report["benchmark_comparison"]["status"],f.fund_mandates.BASIS)
        scheme["ter_percent"]=.5
        with self.assertRaises(ValueError):f.parse(json.dumps(data).encode(),TODAY)

    def test_category_tri_without_disclosure_never_fabricates_mandate_or_cost(self):
        from types import SimpleNamespace
        data,row,days=fixture()
        row.update(scheme_code=123456,isin_growth="INF179K01BB2",amfi_plan="DIRECT",amfi_option="GROWTH")
        candidate=SimpleNamespace(identifier="123456",plan="DIRECT",option="GROWTH",category="LARGE_CAP",category_verified=True)
        loaded={"status":"MISSING_OR_INVALID_LOCAL_EXPORTS","indices":{"NIFTY 100 TRI":{d:100+i for i,d in enumerate(days)}},"downloaded_tri_provenance":{"NIFTY 100 TRI":{"status":"AUTHORIZED_WEBSITE_JSON"}}}
        report=f.reports([candidate],[row],loaded,TODAY)["123456"]
        self.assertIsNone(report["disclosure"]["ter_percent"])
        self.assertIsNone(report["disclosure"]["benchmark"])
        self.assertEqual(report["benchmark_comparison"]["benchmark_scope"],"CATEGORY_PROXY_NOT_FUND_MANDATE")
        self.assertEqual(report["benchmark_comparison"]["status"],"MATCHED_AUTHORIZED_WEBSITE_TRI")
        del loaded["indices"]["NIFTY 100 TRI"][days[8]]
        self.assertEqual(f.reports([candidate],[row],loaded,TODAY),{})
