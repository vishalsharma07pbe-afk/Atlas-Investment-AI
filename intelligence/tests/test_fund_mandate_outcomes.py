import json,unittest
from datetime import date,datetime,timedelta,timezone
from unittest.mock import patch
from app import fund_mandate_outcomes as o,fund_mandates as m,fund_live_evidence as live

CODE="123456";ISIN="INF179K01BB2"
NOW=datetime(2027,3,10,tzinfo=timezone.utc)
def fixture():
    a={"benchmark":"BSE 100 TRI","from_close":"2023-11-24","through_close":"2026-11-26",
       "published_on":"2023-11-01","source_sha256":"a"*64,"transport":"LOCAL_EXPORT"}
    b={"basis":m.BASIS,"benchmark_scope":m.SCOPE,"benchmark":a["benchmark"],"mandate_segments":[a],
        "mandate_series_id":m.series_id([a]),"mandate_marks_sha256":"b"*64,"mandate_scheme_code":CODE,"mandate_isin":ISIN}
    item={"identifier":CODE,"isin_growth":ISIN,"nav_date":"2026-11-26","fund_evidence":{"benchmark_context":b}}
    frozen=o.freeze(item)
    row={"scheme_code":CODE,"isin":ISIN,"observed_date":"2026-11-26","published_date":"2026-11-27",
         "maturity_date":"2027-02-25","evidence":json.dumps({"frozen_mandate":frozen})}
    outcome={"status":"OBSERVED_AMFI_NAV_CASE","start_date":"2026-11-30","end_date":"2027-02-25",
             "start_nav":"100","end_nav":"115","nav_change_percent":15}
    first={**a,"through_close":"2026-12-31","source_url":"https://www.dspim.com/notice.pdf"}
    second={"benchmark":"NIFTY 100 TRI","from_close":"2026-12-31","through_close":"2027-03-09",
            "published_on":"2026-12-01","source_sha256":"c"*64,"source_url":"https://www.dspim.com/notice2.pdf"}
    scheme={"scheme_code":int(CODE),"isin_growth":ISIN,"plan":"DIRECT","option":"GROWTH",
        "disclosure_date":"2027-03-09","benchmark":second["benchmark"],"mandate_history":[first,second]}
    loaded={"schemes":{int(CODE):scheme},"mandate_directory":"/test","indices":{
        a["benchmark"]:{date(2026,11,30):100,date(2026,12,31):110},
        second["benchmark"]:{date(2026,12,31):200,date(2027,2,25):220}}}
    return row,outcome,loaded
class MandateOutcomeTests(unittest.TestCase):
    def test_chains_exact_switch_closes_and_does_not_double_charge_ter(self):
        row,outcome,loaded=fixture();source=live.CurrentSources(NOW)
        self.assertTrue(o.valid_frozen(json.loads(row["evidence"])["frozen_mandate"],row))
        with patch.object(o.local,"permitted",return_value=True),patch.object(m,"_document_source",return_value=True),patch.object(m,"verify_document",return_value=True),patch.object(source,"local",return_value=loaded),patch.object(source,"indices",return_value=loaded):
            result=o.compare(row,outcome,source,[])
            self.assertEqual(result["tri_change_percent"],21)
            self.assertEqual(result["nav_minus_tri_pp"],-6)
            self.assertFalse(result["qualified"])
            self.assertEqual(len(result["segments"]),2)
            self.assertIsNone(o.compare(row,outcome,source,None))
            notice={"scheme_code":CODE,"isin_growth":ISIN,"effective_on":"2027-01-01",
                    "status":"MANDATE_CHANGE_CONFLICT_REVIEW"}
            self.assertIsNone(o.compare(row,outcome,source,[notice]))
            loaded["indices"]["BSE 100 TRI"].pop(date(2026,12,31))
            self.assertIsNone(o.compare(row,outcome,source,[]))
    def test_missing_continuation_or_changed_anchor_is_never_inferred(self):
        row,outcome,loaded=fixture();source=live.CurrentSources(NOW)
        history=loaded["schemes"][int(CODE)]["mandate_history"]
        with patch.object(o.local,"permitted",return_value=True),patch.object(m,"_document_source",return_value=True),patch.object(m,"verify_document",return_value=True),patch.object(source,"local",return_value=loaded),patch.object(source,"indices",return_value=loaded):
            history[1]["from_close"]="2027-01-04"
            self.assertIsNone(o.compare(row,outcome,source,[]))
            history[1]["from_close"]="2026-12-31"
            history[0]["source_sha256"]="d"*64
            self.assertIsNone(o.compare(row,outcome,source,[]))
    def test_missing_permission_never_reads_documents(self):
        row,outcome,_=fixture()
        with patch.object(o.local,"permitted",return_value=False):
            self.assertIsNone(o.compare(row,outcome,None,[]))
