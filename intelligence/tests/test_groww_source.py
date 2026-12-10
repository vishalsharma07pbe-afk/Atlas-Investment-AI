import unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import groww_source as g

KEY="NSE_EQ|INE002A01018"
MASTER=b"exchange,trading_symbol,groww_symbol,instrument_type,segment,series,isin\nNSE,RELIANCE,NSE-RELIANCE,EQ,CASH,EQ,INE002A01018\n"

class GrowwSourceTests(unittest.TestCase):
    def test_exact_identity_and_ambiguous_rows(self):
        self.assertEqual(g.parse_master(MASTER)[("NSE","RELIANCE")],("INE002A01018","NSE-RELIANCE"))
        self.assertEqual(g.parse_master(MASTER+MASTER.splitlines()[1]+b"\n"),{})
        with patch.object(g,"permitted",return_value=True),patch.object(g,"master",return_value=g.parse_master(MASTER)):
            self.assertEqual(g.resolve("RELIANCE",KEY,"EQUITY_DAILY"),("NSE","INE002A01018","NSE-RELIANCE"))
            self.assertIsNone(g.resolve("RELIANCE","BSE_EQ|INE002A01018","EQUITY_DAILY"))
            self.assertIsNone(g.resolve("RELIANCE","NSE_EQ|INE009A01021","EQUITY_DAILY"))
    def test_missing_authorization_never_fetches(self):
        with patch.object(g,"permitted",return_value=False),patch.object(g,"_request") as request:
            with self.assertRaisesRegex(g.ProviderFailure,"AUTHORIZATION"):g.quote("RELIANCE",KEY)
            request.assert_not_called()
    def test_quote_requires_provider_timestamp_and_preserves_identity(self):
        body={"status":"SUCCESS","payload":{"last_price":100,"last_trade_time":1760000000000}}
        with patch.object(g,"resolve",return_value=("NSE","INE002A01018","NSE-RELIANCE")),patch.object(g,"_request",return_value=body) as request:
            out=g.quote("RELIANCE",KEY)
            self.assertEqual(out.provider,"GROWW");self.assertEqual(out.price,"100")
            self.assertEqual(request.call_args.args[0],"/live-data/quote")
            del body["payload"]["last_trade_time"]
            with self.assertRaises(g.ProviderFailure):g.quote("RELIANCE",KEY)
    def test_daily_rejects_ambiguous_timezone_and_duplicate_dates(self):
        start=date(2025,12,1);end=date(2025,12,5)
        rows=[["2025-12-01T09:15:00",100,102,99,101,123,None]]
        body={"status":"SUCCESS","payload":{"candles":rows,"interval_in_minutes":1440}}
        with patch.dict("os.environ",{"ATLAS_GROWW_HISTORY_IST_CONFIRMED":"false"}):
            with self.assertRaises(g.ProviderFailure):g.parse_daily(body,start,end)
        with patch.dict("os.environ",{"ATLAS_GROWW_HISTORY_IST_CONFIRMED":"true"}):
            self.assertEqual(g.parse_daily(body,start,end)[0]["date"],"2025-12-01")
            rows.append(rows[0])
            with self.assertRaises(g.ProviderFailure):g.parse_daily(body,start,end)
    def test_requires_scoped_nonexpired_entitlement(self):
        now=datetime(2026,12,10,tzinfo=timezone.utc)
        env={"ATLAS_SOURCE_GRANT_ACCOUNT":"LOCAL_OWNER","ATLAS_GROWW_HISTORY_AUTHORIZED":"true","MARKET_DATA_USAGE_RIGHTS_CONFIRMED":"true","MARKET_DATA_ENTITLEMENT_CONFIRMED":"true","ATLAS_GROWW_ACCESS_TOKEN":"fixture"}
        grant={"account":"LOCAL_OWNER","provider":"GROWW","venue":"NSE","dataset":"EQUITY_DAILY","mode":"AUTOMATED_FETCH","purpose":"PERSONAL_RESEARCH","reviewed_at":"2026-12-01T00:00:00+00:00","valid_until":"2026-12-31T00:00:00+00:00","revoked":False,"rights":["HISTORICAL_USE","LOCAL_RETENTION","OWNER_DISPLAY"]}
        with patch.dict("os.environ",env),patch.object(g.ent,"load_manifest",return_value=([grant],None)):
            self.assertTrue(g.permitted("NSE","EQUITY_DAILY",now))
            self.assertFalse(g.permitted("BSE","EQUITY_DAILY",now))
            grant["revoked"]=True
            self.assertFalse(g.permitted("NSE","EQUITY_DAILY",now))

    def test_official_transport_blocks_trade_and_redirect(self):
        from app import multi_provider_quotes as multi
        with patch.object(multi.httpx,"get") as get:
            with self.assertRaises(multi.ProviderFailure):multi._request("https://api.groww.in/v1/orders/create",{})
            get.assert_not_called()
    def test_fallback_is_same_market_and_uses_exact_mapping(self):
        from app import multi_provider_quotes as multi
        from datetime import datetime,timezone
        with patch.dict("os.environ",{"ATLAS_UPSTOX_SYMBOL_MAP":'{"RELIANCE":"NSE_EQ|INE002A01018"}',"UPSTOX_ACCESS_TOKEN":"fixture","ATLAS_UPSTOX_QUOTES_AUTHORIZED":"true","ATLAS_POLYGON_US_SYMBOLS":""}),patch.object(g,"quote_mapping",return_value={"RELIANCE":KEY}),patch.object(multi,"upstox_quote",side_effect=multi.ProviderFailure("PROVIDER_REQUEST_FAILED")),patch.object(g,"quote",return_value=multi.Quote("RELIANCE","100",datetime.now(timezone.utc),"GROWW")),patch.object(multi,"quote_breaker",multi.CircuitBreaker()):
            out=multi.quote_status("RELIANCE")
            self.assertEqual(out["status"],"VALIDATED")
            self.assertEqual(out["quote"]["instrument_key"],KEY)
            self.assertEqual(out["route"]["status"],"SAME_MARKET_FALLBACK")
            self.assertFalse(out["live_feed_verified"])
