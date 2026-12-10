import unittest
from datetime import date,datetime,timedelta,timezone
from unittest.mock import patch
from app import fund_live_evidence as live,fund_mandates as mandates

NOW=datetime(2026,12,8,5,tzinfo=timezone.utc)
CODE="120001";ISIN="INF123456789"
ITEM={"identifier":CODE,"isin_growth":ISIN,"nav_date":"2026-12-07"}
FEE={"ter_status":"REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED","ter_basis":"AMFI_WEBSITE_OPERATOR_CROSSWALK",
     "ter_date":"2026-12-06","ter_percent":.8}
def index_fixture():
    end=date.fromisoformat(ITEM["nav_date"]);start=end-timedelta(weeks=156)
    points={start+timedelta(weeks=i):100.+i for i in range(157)}
    seg={"benchmark":"NIFTY 100 TRI","from_close":start.isoformat(),"through_close":end.isoformat(),
         "published_on":start.isoformat(),"source_sha256":"a"*64,"transport":"LOCAL_EXPORT"}
    scheme={"scheme_code":int(CODE),"isin_growth":ISIN,"plan":"DIRECT","option":"GROWTH",
        "benchmark":seg["benchmark"],"disclosure_date":ITEM["nav_date"],"mandate_history":[dict(seg)]}
    loaded={"schemes":{int(CODE):scheme},"mandate_directory":"/synthetic/mandates","indices":{seg["benchmark"]:points}}
    b={"basis":mandates.BASIS,"benchmark_scope":mandates.SCOPE,"benchmark":seg["benchmark"],
       "mandate_isin":ISIN,"mandate_scheme_code":CODE,"mandate_segments":[seg],
       "mandate_series_id":mandates.series_id([seg]),"mandate_marks_sha256":live.marks_digest([seg],loaded),
       "three_year_difference_pp":1,"rolling_outperformance_percent":80}
    return loaded,b

class FundLiveEvidenceTests(unittest.TestCase):
    def test_current_fee_revocation_revision_and_conflict(self):
        source=live.CurrentSources(NOW)
        with patch.object(source,"fee_candidates",return_value=[("2026-12-06",FEE["ter_basis"],.8)]):
            self.assertEqual(live.revalidate(FEE,ITEM,source),FEE)
        for values in ([],[("2026-12-07",FEE["ter_basis"],.8)],[("2026-12-06",FEE["ter_basis"],.7)]):
            with patch.object(source,"fee_candidates",return_value=values):
                result=live.revalidate(FEE,ITEM,source)
                self.assertNotIn("ter_percent",result)
                self.assertEqual(result["source_revalidation"]["status"],"RESCAN_REQUIRED")
        with patch.object(source,"fee_candidates",return_value=[("2026-12-06",FEE["ter_basis"],.8),
                ("2026-12-06","OPERATOR_OFFICIAL_EXPORT",.7)]):
            result=live.revalidate(FEE,ITEM,source)
            self.assertEqual(result["ter_status"],"CONFLICTING_SAME_DATE_TER")
            self.assertNotIn("ter_percent",result)

    def test_mandate_document_and_gross_marks_must_still_match(self):
        loaded,b=index_fixture();source=live.CurrentSources(NOW)
        context={"benchmark_context":b}
        with patch.object(source,"local",return_value=loaded),patch.object(source,"indices",return_value=loaded),patch.object(mandates,"verify_document",return_value=True):
            self.assertTrue(source.mandate_current(CODE,ISIN,ITEM["nav_date"],b))
            self.assertEqual(live.revalidate(context,ITEM,source),context)
            points=loaded["indices"][b["benchmark"]]
            points[NOW.date()]=999 # outside the effective range
            self.assertTrue(source.mandate_current(CODE,ISIN,ITEM["nav_date"],b))
            points[date.fromisoformat(ITEM["nav_date"])]+=1
            self.assertNotIn("benchmark_context",live.revalidate(context,ITEM,source))
            self.assertNotIn("benchmark_context",live.revalidate({"benchmark_context":{k:v for k,v in b.items() if k!="mandate_marks_sha256"}},ITEM,source))
        loaded,b=index_fixture();source=live.CurrentSources(NOW)
        with patch.object(source,"local",return_value=loaded),patch.object(source,"indices",return_value=loaded),patch.object(mandates,"verify_document",return_value=False):
            self.assertNotIn("benchmark_context",live.revalidate({"benchmark_context":b},ITEM,source))

    def test_current_exact_fee_projects_without_rescan_and_preserves_conflicts(self):
        source=live.CurrentSources(NOW)
        candidates=[("2026-12-06",FEE["ter_basis"],.8)]
        with patch.object(source,"fee_candidates",return_value=candidates) as read:
            self.assertEqual(live.project_current_fee({},ITEM,source),FEE)
            read.assert_called_once_with(CODE,ISIN)
            self.assertEqual(live.project_current_fee({},dict(ITEM,isin_growth="invalid"),source),{})
            self.assertEqual(live.project_current_fee({},dict(ITEM,nav_date="2026-11-01"),source),{})
            self.assertEqual(read.call_count,1)
        with patch.object(source,"fee_candidates",return_value=candidates+[
                ("2026-12-06","OPERATOR_OFFICIAL_EXPORT",.7)]):
            conflict=live.project_current_fee(FEE,ITEM,source)
            self.assertEqual(conflict["ter_status"],"CONFLICTING_SAME_DATE_TER")
            self.assertNotIn("ter_percent",conflict)
        with patch.object(source,"fee_candidates",return_value=candidates):
            self.assertEqual(live.project_current_fee(conflict,ITEM,source),conflict)
        with patch.object(source,"fee_candidates",side_effect=OSError):
            self.assertEqual(live.project_current_fee({},ITEM,source),{})
            self.assertNotIn("ter_percent",live.project_current_fee(FEE,ITEM,source))
        with patch.object(source,"fee_candidates",return_value=[]):
            self.assertNotIn("ter_percent",live.project_current_fee(FEE,ITEM,source))

    def test_no_source_io_for_empty_cached_context(self):
        source=live.CurrentSources(NOW)
        with patch.object(live.local,"load") as loader,patch.object(live.ter,"read") as fee,patch.object(live.tri,"read") as tri:
            self.assertEqual(live.revalidate({"weekly_drawdown_percent":-10},ITEM,source),{"weekly_drawdown_percent":-10})
            loader.assert_not_called();fee.assert_not_called();tri.assert_not_called()

    def test_category_proxy_tri_source_binding_survives_extension_not_revision(self):
        loaded,_=index_fixture()
        source=live.CurrentSources(NOW)
        name="NIFTY 100 TRI"
        points=loaded["indices"][name]
        first,last=min(points).isoformat(),max(points).isoformat()
        b={"basis":"MATCHED_LOCAL_TRI_EXPORT","benchmark":name,
           "benchmark_scope":"CATEGORY_PROXY_NOT_FUND_MANDATE",
           "tri_from_close":first,"tri_through_close":last,
           "tri_marks_sha256":live.single_tri_digest(name,first,last,"MATCHED_LOCAL_TRI_EXPORT",loaded)}
        with patch.object(source,"indices",return_value=loaded):
            self.assertEqual(live.revalidate({"benchmark_context":b},ITEM,source),{"benchmark_context":b})
            points[NOW.date()]=999
            self.assertIn("benchmark_context",live.revalidate({"benchmark_context":b},ITEM,source))
            points[date.fromisoformat(last)]+=1
            self.assertNotIn("benchmark_context",live.revalidate({"benchmark_context":b},ITEM,source))
        with patch.object(source,"indices",return_value={"indices":{}}):
            self.assertNotIn("benchmark_context",live.revalidate({"benchmark_context":b},ITEM,source))
