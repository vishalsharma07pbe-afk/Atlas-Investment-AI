import unittest
from datetime import date,timedelta
from unittest.mock import patch
from app import groww_adjusted_recovery as a
from app.provider_router import ProviderFailure

class AdjustedRecoveryTest(unittest.TestCase):
    def test_whole_window_and_exclusive_review(self):
        today=date(2026,12,10);start=today-timedelta(days=400);end=today-timedelta(days=1)
        identity={"id":1,"exchange":"BSE","isin":"INE002A01018","symbol":"RELIANCE","active":True,"series":"EQ","listing_status":"ACTIVE","instrument_type":"EQ"}
        days=[start+timedelta(days=i) for i in range(400)]
        special=date(2026,2,1)
        calendar={"exchange":"BSE","through":end.isoformat(),"days":[{"trade_date":d.isoformat(),"state":"SPECIAL_SESSION_UNSUPPORTED" if d==special else "REGULAR" if d.weekday()<5 else "CLOSED"} for d in days]}
        def parse(body,lo,hi,**kw):return [{"date":d.isoformat(),"open":100,"high":101,"close":100,"low":99,"volume":10} for d in days if lo<=d<=hi and (d.weekday()<5 or d==special)]
        def basis(v,t,**kw):return "a"*64 if kw.get("adjusted") else None
        with patch.dict("os.environ",{"ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED":"true","ATLAS_GROWW_RAW_RECOVERY_ENABLED":"false"}),patch.object(a.review,"basis",side_effect=basis),patch.object(a.g,"resolve",return_value=("BSE",identity["isin"],"BSE-RELIANCE")),patch.object(a.g,"_request",return_value={}) as req,patch.object(a.g,"parse_daily",side_effect=parse):
            out=a.fetch(identity,start,end,calendar,today=today,sleep=lambda _:None)
            self.assertEqual(out["status"],"REVIEWED_PROVIDER_ADJUSTED_CANDIDATES");self.assertEqual(req.call_count,3)
            self.assertIn(special.isoformat(),[row["date"] for row in out["rows"]])
            # An omitted documented live special session must fail the full-window audit.
            with patch.object(a.g,"parse_daily",side_effect=lambda *args,**kw:[row for row in parse(*args,**kw) if row["date"]!=special.isoformat()]):
                with self.assertRaisesRegex(ProviderFailure,"ADJUSTED_WINDOW_CALENDAR_CONFLICT"):
                    a.fetch(identity,start,end,calendar,today=today,sleep=lambda _:None)
            calendar["days"][0]["state"]="UNKNOWN"
            with self.assertRaises(ProviderFailure):a.fetch(identity,start,end,calendar,today=today,sleep=lambda _:None)
        with patch.dict("os.environ",{"ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED":"true","ATLAS_GROWW_RAW_RECOVERY_ENABLED":"true"}),patch.object(a.g,"_request") as req:
            with self.assertRaises(ProviderFailure):a.fetch(identity,start,end,calendar,today=today)
            req.assert_not_called()

    def test_internal_adjusted_route_requires_service_token(self):
        from fastapi.testclient import TestClient
        from app.main import app
        with patch.dict("os.environ",{"INTERNAL_SERVICE_TOKEN":"a"*40}):
            response=TestClient(app).get("/api/v1/internal/groww/adjusted-recovery?instrument_id=1&from_date=2024-06-01&to_date=2026-12-09")
            self.assertEqual(response.status_code,401)
