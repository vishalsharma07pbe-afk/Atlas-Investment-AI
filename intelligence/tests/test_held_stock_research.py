import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import automatic_news, held_stock_research as h, portfolio_thesis


class HeldStockResearchTest(unittest.TestCase):
    def setUp(self):
        self.instant=datetime(2026,12,10,7,tzinfo=timezone.utc)
        self.today=self.instant.astimezone(h.IST).date()
        self.identity=("NSE","INE002A01018",19)
        days=[self.today-timedelta(days=n) for n in range(61,0,-1)]
        self.calendar={"exchange":"NSE","through":days[-1].isoformat(),"days":[
            {"trade_date":day.isoformat(),"state":"REGULAR"} for day in days]}
        self.raw={"instrument":{"id":19,"exchange":"NSE","isin":self.identity[1],"symbol":"EXAMPLE",
                  "action_context_through":days[-1].isoformat(),"corporate_action_context":"[]","latest_action_date":None},
                  "candles":[{"trade_date":day.isoformat(),"open":100,"high":102,"low":99,"close":101,"volume":1000,
                              "adjustment_status":"RAW_UNADJUSTED","revision":1,"quality_status":"PROVIDER_VALIDATED",
                              "source_code":"UPSTOX"} for day in days]}

    def test_preserves_raw_close_and_calendar_limited_technical_depth(self):
        evidence=h.market_evidence(self.identity,self.raw,self.calendar,self.instant)
        self.assertEqual(evidence["price"]["status"],"FRESH")
        self.assertEqual(evidence["technical"]["status"],"PARTIAL")
        self.assertIn("rsi_14",evidence["technical"]["data"]["indicators"])
        self.assertNotIn("sma_200",evidence["technical"]["data"]["indicators"])
        self.raw["candles"].pop(-2)
        evidence=h.market_evidence(self.identity,self.raw,self.calendar,self.instant)
        self.assertEqual(evidence["history"]["data"]["contiguous_bar_count"],1)
        self.assertEqual(evidence["technical"]["status"],"MISSING")
        self.assertIsNone(evidence["price"]["data"]["previous_close_inr"])

    def test_adjusted_close_never_serves_as_raw_position_mark(self):
        for row in self.raw["candles"]:row["adjustment_status"]="ADJUSTED"
        evidence=h.market_evidence(self.identity,self.raw,self.calendar,self.instant)
        self.assertEqual(evidence["price"]["status"],"MISSING")
        self.assertEqual(evidence["technical"]["data"]["session_count"],61)
        self.assertEqual(h.market_evidence(("BSE",self.identity[1],19),self.raw,self.calendar,self.instant)["history"]["reason"],
                         "MARKET_HISTORY_IDENTITY_MISMATCH")

    def test_private_news_requests_only_one_identity_per_existing_slot(self):
        rows=[{"exchange":"NSE","isin":isin} for isin in (self.identity[1],"INE009A01021")]
        with TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(Path(directory)/"research.sqlite3")
                db.row_factory=sqlite3.Row
                return db
            calls=[]
            def load(keys,**_):
                calls.append(keys)
                return {}
            with patch.object(automatic_news,"permitted",return_value=True):
                automatic_news.refresh(portfolio_thesis.selection(rows),connect,loader=load,instant=self.instant)
                automatic_news.refresh(portfolio_thesis.selection(rows),connect,loader=load,instant=self.instant+timedelta(minutes=16))
            self.assertEqual([len(keys) for keys in calls],[1,1])
            self.assertNotEqual(calls[0],calls[1])
