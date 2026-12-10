import sqlite3
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from app.automatic_strategy_validation import refresh,read,CACHE_VERSION
from app.horizon_research import VERSION
from unittest.mock import patch

class AutomaticValidationTests(unittest.TestCase):
    def test_ready_registry_page_budget_rotates_past_previously_audited_low_ids(self):
        from app.automatic_strategy_validation import _supplement_ready_registry
        from urllib.parse import urlparse,parse_qs
        instant=datetime(2026,11,24,10,tzinfo=timezone.utc)
        rows=[{"id":i*1000,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE",
               "series":"EQ","exchange":"NSE","instrument_type":"EQUITY","isin":f"INE000A010{i:02d}",
               "as_of":"2026-11-23"} for i in range(1,13)]
        snapshot={"sections":[{"section":"NSE","status":"READY","result":{
            "eligible_count":len(rows),"replay_research_universe":rows}}]}
        calls=[]
        def loader(path):
            cursor=int(parse_qs(urlparse(path).query)["afterId"][0])
            calls.append(cursor)
            return [r for r in rows if r["id"]>cursor][:1]
        registry={}
        _supplement_ready_registry(snapshot,"NSE",registry,instant.date(),instant,loader,
                                   {r["id"]:instant.isoformat() for r in rows[:10]})
        self.assertEqual(len(calls),10)
        self.assertEqual(calls[:2],[10999,11999])
        self.assertIn(12000,registry)
        self.assertIn(11000,registry)

    def test_rotates_registry_not_current_picks_and_avoids_repeat_within_cooldown(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/validation.sqlite")
                db.row_factory=sqlite3.Row
                return db
            now=datetime(2026,11,24,10,tzinfo=timezone.utc)
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"horizons":{}}}]}
            calls=[]
            registry=[{"id":i,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE","series":"EQ","exchange":"NSE","instrument_type":"EQUITY","isin":f"INE000A010{i:02d}"} for i in (1,2)]
            def loader(path):
                calls.append(path)
                if path.startswith("/api/v1/market-data/discovery-universe?"):
                    return registry
                i=int(path.split("/")[5])
                return {"instrument":{"id":i,"symbol":f"TEST{i}","exchange":"NSE","isin":f"INE000A010{i:02d}"},"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                for _ in range(3):
                    refresh(snapshot,connect,loader,now)
            self.assertEqual(sum("candles?" in x for x in calls),2)
            result=read(connect,now)
            self.assertEqual(result["sample_count"],2)
            self.assertEqual(result["horizons"]["SWING"]["counts"],{"INSUFFICIENT_HISTORY":2})
            self.assertEqual(read(connect,now+timedelta(hours=49))["sample_count"],0)
            self.assertEqual(result["methodology"],VERSION)

    def test_batched_replay_keeps_general_rotation_and_extra_adjusted_only(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/batch.sqlite");db.row_factory=sqlite3.Row;return db
            now=datetime(2026,11,24,10,tzinfo=timezone.utc)
            registry=[{"id":i,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE","series":"EQ","exchange":"NSE","instrument_type":"EQUITY","isin":f"INE000A010{i:02d}"} for i in range(1,7)]
            hints=[{"id":r["id"],"isin":r["isin"],"exchange":"NSE","as_of":"2026-11-23"} for r in registry[:4]]
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"eligible_count":6,"replay_research_universe":hints}}]}
            calls=[]
            def loader(path):
                if path.startswith("/api/v1/market-data/discovery-universe?"):return registry
                i=int(path.split("/")[5]);calls.append(i)
                return {"instrument":registry[i-1],"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"EVIDENCE_GAP","horizons":{}}),patch("app.automatic_strategy_validation.nse_listing_dates.refresh") as official:
                refresh(snapshot,connect,loader,now,local_passes=3)
                self.assertEqual(calls,[1,2,3])
                official.assert_called_once()
                refresh(snapshot,connect,loader,now,local_passes=3)
                self.assertEqual(calls,[1,2,3,5,4])
                with self.assertRaises(ValueError):refresh(snapshot,connect,loader,now,local_passes=50)

    def test_replay_attaches_only_exact_current_stock_and_observation(self):
        import json
        from app.automatic_strategy_validation import _table
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/validation.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,24,10,tzinfo=timezone.utc)
            result={"as_of":"2026-11-23","isin":"INE002A01018","replay_evidence_hash":"a"*64,"horizons":{"SWING":{"status":"REPLAY_OBSERVED",
                "trades":3,"small_sample":True,"cost_scenarios":[],"history_provenance":{"status":"NO_COMPARABLE_PRIOR_CAPTURE","corporate_action_status":"NO_RECORDED_CROSSING_ACTION","calendar_continuity":{"status":"STORED_SESSIONS_MATCHED"},"listing_evidence":{"status":"RECORDED_LISTING_DATES_CONSISTENT"}}}}}
            with connect() as db:
                _table(db)
                db.execute("INSERT INTO strategy_validation VALUES(?,?,?,?,?,?,?)",
                    ("NSE",1,"TEST",CACHE_VERSION,instant.isoformat(),"HISTORICAL_REPLAY_ONLY",json.dumps(result)))
            items=[{"id":1,"symbol":"TEST","exchange":"NSE","as_of":"2026-11-23"},
                   {"id":2,"symbol":"TEST","exchange":"NSE","as_of":"2026-11-23"},
                   {"id":1,"symbol":"OTHER","exchange":"NSE","as_of":"2026-11-23"},
                   {"id":1,"symbol":"TEST","exchange":"NSE","as_of":"2026-11-22"}]
            for item in items:
                item.update({"isin":"INE002A01018","replay_evidence_hash":"a"*64,"adjustment_status":"ADJUSTED"})
            items.extend([{**items[0],"isin":"INE002A01019"},
                          {**items[0],"replay_evidence_hash":"b"*64,"matched_strategy_replay":{"trades":99}},
                          {**items[0],"replay_evidence_hash":None},
                          {**items[0],"adjustment_status":"RAW_UNADJUSTED"}])
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY",
                "result":{"horizons":{"SWING":{"candidates":items}}}}]}
            read(connect,instant,snapshot=snapshot)
            self.assertEqual(items[0]["matched_strategy_replay"]["trades"],3)
            self.assertTrue(all("matched_strategy_replay" not in i for i in items[1:]))
            result["horizons"]["SWING"]["history_provenance"]["listing_evidence"]["status"]="LISTING_EVIDENCE_UNAVAILABLE"
            with connect() as db:
                db.execute("UPDATE strategy_validation SET payload=?",(json.dumps(result),))
            read(connect,instant,snapshot=snapshot)
            self.assertNotIn("matched_strategy_replay",items[0])

    @patch("app.replay_evidence.NSE_LIVE_SPECIAL_DATES",{})
    @patch("app.replay_evidence.NSE_MOCK_REVIEW_DATES",{})
    def test_regime_evidence_is_refreshed_and_cached_with_existing_replay(self):
        # Synthetic all-days fixture intentionally has no exchange-specific
        # event dates; dedicated session audit tests cover official exceptions.
        from datetime import date
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/validation.sqlite")
                db.row_factory=sqlite3.Row
                return db
            now=datetime(2026,11,24,10,tzinfo=timezone.utc)
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"horizons":{}}}]}
            identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":"INE002A01018",
                      "active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY",
                      "latest_action_date":None,"corporate_action_context":"[]",
                      "listed_on":"2020-01-01","delisted_on":None,"registry_source":"TEST","registry_revision":"r1"}
            today=date(2026,11,24)
            candles=[{"trade_date":(today-timedelta(days=500-i)).isoformat(),"open":100+i*.1,
                      "high":101+i*.1,"low":99+i*.1,"close":100.2+i*.1,"volume":200000,
                      "adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":"TEST","revision":1}
                      for i in range(500)]
            benchmark={"benchmark_key":"NSE_INDEX|Nifty 50","kind":"PRICE_INDEX",
                       "candles":[{"trade_date":row["trade_date"],"open":100,"close":100+i*.2,
                                   "revision":1,"source_code":"UPSTOX"} for i,row in enumerate(candles[-300:])]}
            calls=[]
            calendar_today=[today]
            calendar_override={}
            def loader(path):
                calls.append(path)
                if "discovery-universe" in path:return [identity]
                if "strategy-calendar" in path:
                    through=calendar_today[0]-timedelta(days=1)
                    days=[{"trade_date":row["trade_date"],"state":calendar_override.get(row["trade_date"],"REGULAR")} for row in candles]
                    for i in range((calendar_today[0]-today).days):
                        days.append({"trade_date":(today+timedelta(days=i)).isoformat(),"state":"CLOSED"})
                    return {"exchange":"NSE","through":through.isoformat(),"days":days}
                if path.endswith("strategy-benchmark"):return benchmark
                return {"instrument":{**identity,"action_context_through":(calendar_today[0]-timedelta(days=1)).isoformat()},"candles":candles}
            with patch("app.strategy_validation.evaluate",return_value={h:("TECHNICAL_WATCH",{}) for h in ("SWING","SHORT_TERM","LONG_TERM")}):
                refresh(snapshot,connect,loader,now)
                refresh(snapshot,connect,loader,now)
            result=read(connect,now)["horizons"]["SWING"]["items"][0]
            self.assertEqual(result["market_regime_research"]["classified_trades"],19)
            self.assertEqual(result["chronological_validation"]["observed_folds"],3)
            self.assertEqual(result["execution_research"]["positions"],19)
            self.assertEqual(result["execution_research"]["notional_scenarios"][0]["within_proxy_limit"],19)
            self.assertEqual(result["chronological_validation"]["folds"][0]["market_benchmark_status"],"MATCHED_PRICE_INDEX")
            self.assertEqual(sum(path.endswith("strategy-benchmark") for path in calls),1)
            self.assertEqual(result["history_provenance"]["history_observations"],500)
            self.assertEqual(result["history_provenance"]["status"],"NO_COMPARABLE_PRIOR_CAPTURE")
            self.assertEqual(result["history_provenance"]["listing_evidence"]["status"],"RECORDED_LISTING_DATES_CONSISTENT")
            self.assertNotIn("_history_manifest",result)
            # Same-date older revision is detected on the next ordinary pass.
            candles[0]["revision"]=2
            later=now+timedelta(hours=25)
            calendar_today[0]=today+timedelta(days=1)
            with patch("app.strategy_validation.evaluate",return_value={h:("TECHNICAL_WATCH",{}) for h in ("SWING","SHORT_TERM","LONG_TERM")}):
                refresh(snapshot,connect,loader,later)
                revised=read(connect,later)["horizons"]["SWING"]["items"][0]
                self.assertEqual(revised["history_provenance"]["status"],"REVISIONS_DETECTED")
                self.assertEqual(revised["history_provenance"]["changed_observations"],1)
                self.assertEqual(revised["history_provenance"]["calendar_continuity"]["status"],"STORED_SESSIONS_MATCHED")
                calendar_override[candles[100]["trade_date"]]="CLOSED"
                blocked=later+timedelta(hours=25)
                calendar_today[0]=today+timedelta(days=2)
                refresh(snapshot,connect,loader,blocked)
                report=read(connect,blocked)["horizons"]["SWING"]
                self.assertEqual(report["counts"],{"HISTORICAL_SESSION_MISMATCH":1})
                self.assertEqual(report["calendar_withheld"][0]["unexpected_observations"],1)
                self.assertEqual(report["items"],[])
                self.assertEqual(report["recent_descriptive"]["observed_instruments"],1)
                self.assertEqual(report["recent_descriptive"]["items"][0]["calendar_basis"],"FIXED_RECENT_316_DESCRIPTIVE")
                self.assertFalse(report["recent_descriptive"]["qualified"])
                # A newly recorded crossing event withholds even provider-labeled adjusted replay.
                import json
                identity["latest_action_date"]=candles[100]["trade_date"]
                identity["corporate_action_context"]=json.dumps([{"ex_date":identity["latest_action_date"],"action_type":"SPLIT"}])
                final=blocked+timedelta(hours=25)
                calendar_today[0]=today+timedelta(days=3)
                refresh(snapshot,connect,loader,final)
                report=read(connect,final)["horizons"]["SWING"]
                self.assertEqual(report["counts"],{"RECORDED_ACTION_RECONCILIATION_REQUIRED":1})
                self.assertEqual(report["items"],[])
                identity["listed_on"]=candles[100]["trade_date"]
                refresh(snapshot,connect,loader,final+timedelta(hours=25))
                report=read(connect,final+timedelta(hours=25))["horizons"]["SWING"]
                self.assertEqual(report["counts"],{"LISTING_CONTEXT_CONTRADICTION":1})
                self.assertEqual(report["listing_withheld"][0]["listed_on"],identity["listed_on"])


    def test_official_listing_recovery_enables_descriptive_holdouts_only(self):
        from datetime import date
        from app import nse_listing_dates
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/validation.sqlite")
                db.row_factory=sqlite3.Row
                return db
            today=date(2026,11,24)
            now=datetime(2026,11,24,10,tzinfo=timezone.utc)
            isin="INE002A01018"
            identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":isin,
                      "active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY",
                      "latest_action_date":None,"corporate_action_context":"[]",
                      "listed_on":None,"delisted_on":None,"registry_source":"TEST","registry_revision":"r1"}
            # Deliberately synthetic calendar; session reconciliation itself
            # has independent dedicated tests. Price changes are non-constant.
            candles=[{"trade_date":(today-timedelta(days=500-i)).isoformat(),
                      "open":100+i*.1+(i%5),"high":102+i*.1+(i%5),
                      "low":99+i*.1+(i%5),"close":100.2+i*.1+(i%5),"volume":200000,
                      "adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED",
                      "source_code":"TEST","revision":1} for i in range(500)]
            capture={"items":{isin:{"symbol":"TEST","listed_on":"2020-01-01"}},
                     "source":nse_listing_dates.URL,"source_sha256":"a"*64,"retrieved_at":now.isoformat()}
            def loader(path):
                if "discovery-universe" in path:return [identity]
                if "strategy-calendar" in path:return {"exchange":"NSE",
                    "through":(today-timedelta(days=1)).isoformat(),
                    "days":[{"trade_date":x["trade_date"],"state":"REGULAR"} for x in candles]}
                if "strategy-benchmark" in path:return None
                return {"instrument":{**identity,"action_context_through":(today-timedelta(days=1)).isoformat()},
                        "candles":candles}
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"horizons":{}}}]}
            holdouts={"3M":{"LOGNORMAL":{"status":"DESCRIPTIVE_SMALL_SAMPLE","windows":3,"qualified":False}}}
            with patch.object(nse_listing_dates,"refresh"),patch.object(nse_listing_dates,"read",return_value=capture) as current, \
                 patch("app.stock_price_experiment.holdout_diagnostics",return_value=holdouts) as model, \
                 patch("app.bracket_research.replay") as bracket,patch("app.fip_research.replay") as fip, \
                 patch("app.strategy_validation.evaluate",return_value={h:("TECHNICAL_WATCH",{}) for h in ("SWING","SHORT_TERM","LONG_TERM")}):
                self.assertTrue(refresh(snapshot,connect,loader,now))
                model.assert_called_once()
                bracket.assert_not_called()
                fip.assert_not_called()
                out=read(connect,now)["price_model_diagnostics"]
                self.assertEqual(out["observed_listings"],1)
                self.assertFalse(out["qualified"])
                current.return_value={}
                self.assertEqual(read(connect,now)["price_model_diagnostics"]["observed_listings"],0)

    def test_alternates_validated_history_hint_and_general_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
            registry=[{"id":i,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE","series":"EQ","exchange":"NSE",
                       "instrument_type":"EQUITY","isin":f"INE000A010{i:02d}"} for i in (1,2,3,4)]
            sample=[{"id":i,"exchange":"NSE","isin":registry[i-1]["isin"],"as_of":"2026-11-25"} for i in (3,4)]
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{
                "eligible_count":2,"replay_research_universe":sample}}]}
            calls=[]
            def loader(path):
                if "discovery-universe" in path:
                    return registry
                i=int(path.split("/")[5])
                calls.append(i)
                return {"instrument":registry[i-1],"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                for _ in range(5):
                    refresh(snapshot,connect,loader,instant)
            # Equal timestamps and independently opened connections must not
            # break persisted alternation.
            self.assertEqual(calls,[3,1,4,2])
            with connect() as db:
                self.assertEqual(db.execute("SELECT selection_basis FROM strategy_replay_rotation WHERE exchange=?",("NSE",)).fetchone()[0],"GENERAL_REGISTRY_ROTATION")
            self.assertEqual(read(connect,instant)["selection_counts"],{
                "VALIDATED_RECENT_HISTORY_HINT":2,"GENERAL_REGISTRY_ROTATION":2})

    def test_broad_ready_hint_outside_legacy_sample_is_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
            def identity(i):
                return {"id":i,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE",
                    "series":"EQ","exchange":"NSE","instrument_type":"EQUITY","isin":f"INE000A{i:05d}"}
            general=identity(1); ready=identity(401); mismatch=identity(402)
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{
                "eligible_count":2,"replay_research_universe":[
                    {"id":401,"exchange":"NSE","isin":ready["isin"],"as_of":"2026-11-25"},
                    {"id":402,"exchange":"NSE","isin":"INE002A01018","as_of":"2026-11-25"}]}}]}
            calls=[]
            def loader(path):
                if "discovery-universe-page?" in path:
                    self.assertIn("afterId=400",path)
                    return [ready,mismatch]
                if "discovery-universe?" in path:return [general]
                i=int(path.split("/")[5]);calls.append(i)
                return {"instrument":ready if i==401 else general,"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                for _ in range(3):refresh(snapshot,connect,loader,instant)
            self.assertEqual(calls,[401,1])
            self.assertEqual(read(connect,instant)["selection_counts"],{
                "VALIDATED_RECENT_HISTORY_HINT":1,"GENERAL_REGISTRY_ROTATION":1})

    def test_new_crossing_withholds_cached_replay_even_if_snapshot_ready(self):
        import json
        from app.automatic_strategy_validation import _table
        instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
        isin="INE002A01018"
        payload={"isin":isin,"as_of":"2026-11-25","_history_manifest":{"first_date":"2025-01-01","last_date":"2026-11-25"},
            "horizons":{"SWING":{"status":"REPLAY_OBSERVED"}}}
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite");db.row_factory=sqlite3.Row;return db
            with connect() as db:
                _table(db)
                db.execute("INSERT INTO strategy_validation VALUES(?,?,?,?,?,?,?)",
                    ("NSE",1,"TEST",CACHE_VERSION,instant.isoformat(),"HISTORICAL_REPLAY_ONLY",json.dumps(payload)))
            with patch("app.automatic_strategy_validation.cached_action_events",return_value={isin:[{"date":"2026-11-20","action_type":"SPLIT"}]}):
                report=read(connect,instant)
            self.assertEqual(report["new_action_withheld_count"],1)
            self.assertEqual(report["horizons"]["SWING"]["observed_instruments"],0)
            self.assertEqual(report["sample_count"],0)

    def test_action_stale_section_is_only_a_replay_scheduling_hint(self):
        from app.automatic_strategy_validation import _ready_hints
        instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
        identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":"INE002A01018","active":True,
            "listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY"}
        observation={"id":1,"exchange":"NSE","isin":identity["isin"],"as_of":"2026-11-25"}
        section={"section":"NSE","status":"STALE","error_code":"NEW_REPORTED_ACTION_RESCAN_REQUIRED",
            "result":{"eligible_count":1,"replay_research_universe":[observation]}}
        snapshot={"enabled":True,"sections":[section]}
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite");db.row_factory=sqlite3.Row;return db
            def loader(path):
                if "discovery-universe?" in path:return [identity]
                return {"instrument":identity,"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"EVIDENCE_GAP","horizons":{}}) as run:
                self.assertFalse(refresh(snapshot,connect,loader,instant))
                run.assert_called_once()
            self.assertEqual(section["status"],"STALE")
            self.assertEqual(read(connect,instant)["horizons"]["SWING"]["counts"],{"EVIDENCE_GAP":1})
            section["error_code"]="UNDERLYING_OBSERVATION_STALE"
            self.assertEqual(_ready_hints(snapshot,"NSE",instant.date()),{})

    def test_reported_provider_crossing_withholds_replay_even_when_local_ledger_empty(self):
        from datetime import date
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,26,10,tzinfo=timezone.utc)
            today=date(2026,11,26)
            isin="INE002A01018"
            identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":isin,"active":True,"listing_status":"ACTIVE",
                "series":"EQ","instrument_type":"EQUITY","listed_on":"2020-01-01","delisted_on":None,
                "registry_source":"TEST","registry_revision":"r1","latest_action_date":None,"corporate_action_context":"[]",
                "action_context_through":"2026-11-25"}
            candles=[{"trade_date":(today-timedelta(days=500-i)).isoformat(),"open":100,"high":101,"low":99,
                      "close":100,"volume":100000,"adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED",
                      "source_code":"TEST","revision":1} for i in range(500)]
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{}}]}
            def loader(path):
                if "discovery-universe" in path:
                    return [identity]
                if "candles?" in path:
                    return {"instrument":identity,"candles":candles}
                self.fail("crossing must withhold before calendar/benchmark")
            report={"isin":isin,"sections":{"corporate_actions":{"status":"AVAILABLE",
                "source":{"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+isin+"/corporate-actions","retrieved_at":instant.isoformat()},
                "data":[{"date":"2026-11-20","action_type":"SPLIT","adjustment_eligible":False}]}}}
            with patch("app.automatic_strategy_validation.cached_action_reports",return_value={isin:report}), patch(
                "app.automatic_strategy_validation.replay",return_value={"status":"HISTORICAL_REPLAY_ONLY","horizons":{}}):
                refresh(snapshot,connect,loader,instant)
            summary=read(connect,instant)
            self.assertEqual(summary["horizons"]["SWING"]["counts"],{"REPORTED_ACTION_RECONCILIATION_REQUIRED":1})
            self.assertEqual(summary["horizons"]["SWING"]["items"],[])
            # A stale explicit scope must still withhold even without positive
            # provider crossing evidence. Do not relax the validation gate.
            later=instant+timedelta(hours=25)
            with patch("app.automatic_strategy_validation.cached_action_reports",return_value={}), patch(
                "app.automatic_strategy_validation.replay",return_value={"status":"HISTORICAL_REPLAY_ONLY","horizons":{}}):
                refresh(snapshot,connect,loader,later)
            self.assertEqual(read(connect,later)["horizons"]["SWING"]["counts"],{"ACTION_CONTEXT_UNAVAILABLE":1})

    def test_new_adjusted_session_replays_before_daily_cooldown_but_only_once(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,27,15,tzinfo=timezone.utc)
            identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":"INE002A01018","active":True,
                      "listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY"}
            observation={"id":1,"exchange":"NSE","isin":identity["isin"],"as_of":"2026-11-26"}
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"eligible_count":1,"replay_research_universe":[observation]}}]}
            calls=[]
            def loader(path):
                if "discovery-universe" in path:return [identity]
                calls.append(path)
                return {"instrument":identity,"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                refresh(snapshot,connect,loader,instant)
                observation["as_of"]="2026-11-27"
                later=instant+timedelta(hours=13)
                refresh(snapshot,connect,loader,later)
                refresh(snapshot,connect,loader,later+timedelta(hours=1))
            self.assertEqual(len(calls),2)

    def test_newly_eligible_general_sample_retries_once_without_daily_delay(self):
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite")
                db.row_factory=sqlite3.Row
                return db
            instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
            identity={"id":1,"symbol":"TEST","exchange":"NSE","isin":"INE002A01018",
                      "active":True,"listing_status":"ACTIVE","series":"EQ","instrument_type":"EQUITY"}
            result={"eligible_count":0,"replay_research_universe":[]}
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":result}]}
            calls=[]
            def loader(path):
                if "discovery-universe" in path:return [identity]
                calls.append(path)
                return {"instrument":identity,"candles":[]}
            with patch("app.automatic_strategy_validation.replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                self.assertFalse(refresh(snapshot,connect,loader,instant))
                result.update(eligible_count=1,replay_research_universe=[{"id":1,"exchange":"NSE","isin":identity["isin"],"as_of":"2026-11-26"}])
                self.assertFalse(refresh(snapshot,connect,loader,instant+timedelta(minutes=29)))
                self.assertEqual(len(calls),1)
                self.assertFalse(refresh(snapshot,connect,loader,instant+timedelta(minutes=30)))
                self.assertFalse(refresh(snapshot,connect,loader,instant+timedelta(hours=2)))
            self.assertEqual(len(calls),2)

    def test_existing_official_listing_holdout_recovery_is_bounded_and_one_time(self):
        import json
        from app import automatic_strategy_validation as validation
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db=sqlite3.connect(directory+"/replay.sqlite");db.row_factory=sqlite3.Row;return db
            instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
            registry=[{"id":i,"symbol":f"TEST{i}","active":True,"listing_status":"ACTIVE",
                       "series":"EQ","exchange":"NSE","instrument_type":"EQUITY",
                       "isin":f"INE000A010{i:02d}"} for i in range(1,7)]
            hints=[{"id":r["id"],"isin":r["isin"],"exchange":"NSE","as_of":"2026-11-26"} for r in registry]
            snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY","result":{"eligible_count":6,"replay_research_universe":hints}}]}
            capture={"items":{}}
            old=(instant-timedelta(hours=1)).isoformat()
            with connect() as db:
                validation._table(db)
                for i in (4,5,6):
                    r=registry[i-1];isin=r["isin"]
                    context={"isin":isin,"symbol":r["symbol"],"listed_on":"2020-01-01"}
                    p={"isin":isin,"as_of":"2026-11-26","official_listing_context":context,
                       "calendar_basis":"FIXED_RECENT_316_DESCRIPTIVE" if i==5 else "DAILY_OFFICIAL_SPECIAL_SESSIONS",
                       "selection_observed_date":"2026-11-26"}
                    if i!=6:capture["items"][isin]=context
                    db.execute("INSERT INTO strategy_validation VALUES(?,?,?,?,?,?,?)",
                        ("NSE",i,r["symbol"],CACHE_VERSION,old,"HISTORICAL_REPLAY_ONLY",json.dumps(p)))
            calls=[]
            def loader(path):
                if "discovery-universe" in path:return registry
                i=int(path.split("/")[5]);calls.append(i)
                return {"instrument":registry[i-1],"candles":[]}
            with patch.object(validation.nse_listing_dates,"refresh"),patch.object(validation.nse_listing_dates,"read",return_value=capture), \
                 patch.object(validation,"replay",return_value={"status":"INSUFFICIENT_HISTORY","horizons":{}}):
                refresh(snapshot,connect,loader,instant,local_passes=3)
                self.assertEqual(calls,[1,4,2])
                refresh(snapshot,connect,loader,instant+timedelta(hours=1),local_passes=3)
                self.assertEqual(calls,[1,4,2,3,5])
            with connect() as db:
                p=json.loads(db.execute("SELECT payload FROM strategy_validation WHERE instrument_id=4").fetchone()[0])
                self.assertEqual(p["holdout_review_version"],validation.HOLDOUT_REVIEW_VERSION)

    def test_fixed_recent_window_never_deletes_interior_observations(self):
        from datetime import date
        from app.automatic_strategy_validation import recent_calendar_window
        start=date(2024,1,1);today=start+timedelta(days=400)
        rows=[{"trade_date":(start+timedelta(days=i)).isoformat(),"adjustment_status":"ADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":"UPSTOX","revision":1,"open":100,"high":101,"low":99,"close":100,"volume":1000} for i in range(400)]
        calendar={"exchange":"BSE","through":(today-timedelta(days=1)).isoformat(),"days":[{"trade_date":r["trade_date"],"state":"UNKNOWN" if i<84 else "REGULAR"} for i,r in enumerate(rows)]}
        result=recent_calendar_window({"candles":rows},calendar,"BSE",today)
        self.assertIsNotNone(result)
        self.assertEqual(len(result[0]["candles"]),316)
        self.assertEqual(result[0]["candles"],rows[-316:])
        calendar["days"][-30]["state"]="CLOSED"
        self.assertIsNone(recent_calendar_window({"candles":rows},calendar,"BSE",today))
