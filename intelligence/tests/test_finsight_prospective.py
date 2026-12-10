import unittest,sqlite3
from datetime import date,timedelta
from math import exp
from app import finsight_prospective as p
TODAY=date(2026,12,10)
def rows():
    price=100.;result=[]
    for i in range(405):
        price*=exp(.001 if i%2 else -.001)
        result.append({"trade_date":(TODAY-timedelta(days=406-i)).isoformat(),"open":price,"high":price,"low":price,"close":price,
            "volume":100+(i%7),"adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":"TEST","revision":1})
    return result
class ProspectiveTests(unittest.TestCase):
    def test_frozen_outcome_and_revision(self):
        values=rows()
        frozen=p.freeze(values[:400],TODAY)
        self.assertIsNotNone(frozen)
        self.assertEqual(p.mature(frozen,values[:404],TODAY)[0],"PENDING")
        status,outcome=p.mature(frozen,values,TODAY)
        self.assertEqual(status,"OBSERVED")
        self.assertEqual(outcome["outcome_date"],values[-1]["trade_date"])
        values[10]["revision"]=2
        self.assertEqual(p.mature(frozen,values,TODAY)[0],"REVISED_HISTORY")
    def test_history_diagnostics_do_not_weaken_verification(self):
        identity={"id":1,"isin":"INE009A01021","exchange":"NSE","active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQ"}
        raw={"instrument":identity,"candles":[]}
        self.assertEqual(p.history_diagnostic(raw,{},TODAY,1,identity["isin"],"NSE"),("INSUFFICIENT_HISTORY",None))
        raw["candles"]=rows();raw["candles"][0]["adjustment_status"]="RAW_UNADJUSTED"
        self.assertEqual(p.history_diagnostic(raw,{},TODAY,1,identity["isin"],"NSE"),("ADJUSTED_SINGLE_SOURCE_HISTORY_REQUIRED",None))
        self.assertIsNone(p.verified(raw,{},TODAY,1,identity["isin"],"NSE"))
    def test_official_daily_policy_preserves_strict_and_missing_session_guards(self):
        identity={"id":1,"isin":"INE009A01021","exchange":"NSE","active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQ",
                  "corporate_action_context":"[]","latest_action_date":None,"action_context_through":(TODAY-timedelta(days=1)).isoformat()}
        values=rows()
        # Synthetic calendar with exact known official live dates inside the window.
        special=set(p.evidence.NSE_LIVE_SPECIAL_DATES)
        calendar={"exchange":"NSE","through":(TODAY-timedelta(days=1)).isoformat(),"days":[
            {"trade_date":r["trade_date"],"state":"SPECIAL_SESSION_UNSUPPORTED" if r["trade_date"] in special else "REGULAR"} for r in values]+[{"trade_date":(TODAY-timedelta(days=1)).isoformat(),"state":"CLOSED"}]}
        raw={"instrument":identity,"candles":values}
        self.assertEqual(p.history_diagnostic(raw,calendar,TODAY,1,identity["isin"],"NSE")[0],"SESSION_RECONCILIATION_REQUIRED")
        reason,verified=p.history_diagnostic(raw,calendar,TODAY,1,identity["isin"],"NSE",official_special=True)
        self.assertEqual(reason,"VERIFIED_WITH_OFFICIAL_SPECIAL")
        self.assertEqual(verified,values)
        # Unknown days and absent official live sessions still fail.
        raw["candles"]=[r for r in values if r["trade_date"]!="2026-02-01"]
        self.assertEqual(p.history_diagnostic(raw,calendar,TODAY,1,identity["isin"],"NSE",official_special=True)[0],"SESSION_RECONCILIATION_REQUIRED")
        raw["candles"]=values
        identity["corporate_action_context"]='[{"action_type":"SPLIT","ex_date":"2026-11-10"}]'
        identity["latest_action_date"]="2026-11-10"
        self.assertEqual(p.history_diagnostic(raw,calendar,TODAY,1,identity["isin"],"NSE",official_special=True)[0],"ACTION_RECONCILIATION_REQUIRED")

    def test_close_model_freezes_distinct_policy_without_mixing(self):
        from unittest.mock import patch
        values=rows()
        with patch.object(p.model,"_fit_predict",wraps=p.model._fit_predict) as fit:
            frozen=p.freeze(values[:400],TODAY,calendar_policy=p.DAILY_POLICY)
            self.assertIsNotNone(frozen)
            self.assertEqual(fit.call_args.kwargs["exclude"],3)
        self.assertEqual(frozen["calendar_policy"],p.DAILY_POLICY)
        status,outcome=p.mature(frozen,values,TODAY)
        self.assertEqual(status,"OBSERVED")
        self.assertEqual(outcome["calendar_policy"],p.DAILY_POLICY)
        legacy=p.freeze(values[:400],TODAY)
        self.assertIsNotNone(legacy)
        legacy.pop("calendar_policy")
        self.assertEqual(p.mature(legacy,values,TODAY)[1]["calendar_policy"],p.REGULAR_POLICY)

    def test_frozen_sqlite_fields(self):
        db=sqlite3.connect(":memory:")
        p.table(db)
        db.execute("INSERT INTO finsight_prospective VALUES(?,?,?,?,?,?,NULL,'PENDING',?,NULL)",(p.VERSION,"INE009A01021","NSE",1,"2026-12-01","2026-12-02","{}"))
        with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE finsight_prospective SET forecast='revised'")
        db.execute("UPDATE finsight_prospective SET status='OBSERVED'")
        with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE finsight_prospective SET outcome='revised'")
