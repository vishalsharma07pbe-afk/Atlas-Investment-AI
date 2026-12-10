import unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import groww_raw_recovery as g
from app.provider_router import ProviderFailure
from fastapi.testclient import TestClient
from app.main import app

class RawRecoveryTest(unittest.TestCase):
    def test_epoch_schema_and_permissions(self):
        start=date(2025,12,1);end=date(2025,12,2)
        ts=int(datetime(2025,12,1,9,15,tzinfo=g.g.IST).timestamp())
        body={"status":"SUCCESS","payload":{"interval_in_minutes":1440,"candles":[[ts,100,102,99,101,120]]}}
        identity={"id":1,"exchange":"NSE","isin":"INE002A01018","symbol":"RELIANCE","series":"EQ","active":True,"listing_status":"ACTIVE","instrument_type":"EQ"}
        with patch.dict("os.environ",{"ATLAS_GROWW_RAW_RECOVERY_ENABLED":"true"}),patch.object(g,"basis",return_value=None),patch.object(g.g,"_request") as req:
            with self.assertRaises(ProviderFailure):g.fetch(identity,start,end,today=date(2025,12,3))
            req.assert_not_called()
        with patch.dict("os.environ",{"ATLAS_GROWW_RAW_RECOVERY_ENABLED":"true"}),patch.object(g,"basis",return_value="a"*64),patch.object(g.g,"resolve",return_value=("NSE",identity["isin"],"NSE-RELIANCE")),patch.object(g.g,"_request",return_value=body):
            out=g.fetch(identity,start,end,today=date(2025,12,3))
            self.assertEqual(out["rows"][0]["date"],"2025-12-01")
            self.assertFalse(out["qualified"])
    def test_browser_cannot_call_internal_acquisition(self):
        with patch.dict("os.environ",{"INTERNAL_SERVICE_TOKEN":"a"*40}):
            out=TestClient(app).get("/api/v1/internal/groww/raw-recovery?instrument_id=1&from_date=2025-12-01&to_date=2025-12-02")
            self.assertEqual(out.status_code,401)
