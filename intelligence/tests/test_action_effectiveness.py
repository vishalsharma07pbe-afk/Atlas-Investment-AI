import tempfile,sqlite3,unittest
from datetime import date,datetime,timedelta,timezone
from app import action_effectiveness as a,decision_quality as q

TODAY=date(2026,11,28)
def pair(day,advantage=5,missing=False):
    return [{"day":day,"identity":"INE002A01018","group":"NSE","arm":"CONDITIONAL","endpoints":("a","b",40),
             "net":10+advantage,"stress":9+advantage,"benchmark":8},
            {"day":day,"identity":"INE467B01029","group":"NSE","arm":"WITHHELD","endpoints":None if missing else ("a","b",40),
             "net":None if missing else 10,"stress":None if missing else 9,"benchmark":None if missing else 8}]
class ActionEffectivenessTest(unittest.TestCase):
    def test_overlap_and_failed_first_date_not_replaced(self):
        rows=pair(TODAY,missing=True)+pair(TODAY+timedelta(days=1))+pair(TODAY+timedelta(days=68))+pair(TODAY+timedelta(days=136))
        result=a.summarize(rows,60)
        self.assertEqual(result["matched_dates"]["eligible_dates"],4)
        self.assertEqual(result["matched_dates"]["observed_dates"],3)
        self.assertEqual(result["nonoverlapping_dates"]["eligible_dates"],3)
        self.assertEqual(result["nonoverlapping_dates"]["observed_dates"],2)
        self.assertEqual(result["status"],"INSUFFICIENT_MATCHED_ACTION_EVIDENCE")
        self.assertEqual(result["arms"]["WITHHELD"]["coverage_percent"],75)
    def test_descriptive_only_and_matched_endpoints(self):
        rows=sum([pair(TODAY+timedelta(days=68*i)) for i in range(3)],[])
        result=a.summarize(rows,60)
        self.assertEqual(result["status"],"DESCRIPTIVE_NONOVERLAPPING_COMPARISON")
        self.assertFalse(result["qualified"])
        self.assertEqual(result["nonoverlapping_dates"]["median_net_advantage_pp"],5)
        self.assertEqual(a.summarize(rows,60,truncated=True)["status"],"INSUFFICIENT_MATCHED_ACTION_EVIDENCE")
        rows[-1]["endpoints"]=("a","c",41)
        self.assertEqual(a.summarize(rows,60)["nonoverlapping_dates"]["observed_dates"],2)
    def test_daily_no_action_immutable_and_private_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            def connect():
                db=sqlite3.connect(tmp+"/audit.db");db.row_factory=sqlite3.Row;return db
            instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
            snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":TODAY.isoformat(),
                      "investment_analyst":{"status":"NO_SUPPORTED_CANDIDATES","research_date":TODAY.isoformat()}}
            self.assertTrue(a.capture(snapshot,connect,instant))
            r=snapshot["investment_analyst"];r.update(status="RESEARCH_AVAILABLE",decision_quality={"methodology":q.VERSION},
                stocks=[{"qualified":False,"action":"RESEARCH_FOR_ENTRY","decision_quality":{"methodology":q.VERSION,"qualified":False,"state":"PRIORITY_RESEARCH"}}])
            self.assertFalse(a.capture(snapshot,connect,instant+timedelta(hours=1)))
            summary=a.daily_summary(connect,TODAY)
            self.assertEqual(summary["observed_days"],1)
            self.assertEqual(summary["scopes"]["STOCK"]["days_with_conditional_action"],0)
            snapshot["scope"]="PRIVATE"
            self.assertFalse(a.capture(snapshot,lambda:self.fail("private DB access"),instant))
            with connect() as db:
                with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE final_action_day SET evidence='{}'")

    def test_daily_trace_retains_visible_order_and_withheld_disposition(self):
        import json
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            def connect():
                db=sqlite3.connect(tmp+"/trace.db")
                db.row_factory=sqlite3.Row
                return db
            rows = [{"isin":isin,"as_of":"2026-11-27","exchange":"NSE","qualified":False,
                     "action":"WATCH_FOR_CONFIRMATION","decision_quality":{"state":"EVIDENCE_INCOMPLETE"}}
                    for isin in ("INE467B01029","INE002A01018")]
            report = {"research_date":TODAY.isoformat(),"status":"RESEARCH_AVAILABLE","stocks":rows,"funds":[],
                      "decision_quality":{"methodology":q.VERSION},"scan_status":{"stocks":{"state":"PARTIAL"}}}
            snapshot = {"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":TODAY.isoformat(),
                        "investment_analyst":report}
            self.assertTrue(a.capture(snapshot,connect,instant))
            rows.reverse()
            self.assertFalse(a.capture(snapshot,connect,instant+timedelta(hours=1)))
            with connect() as db:
                trace=json.loads(db.execute("SELECT evidence FROM final_action_day").fetchone()[0])["decision_trace"]
            self.assertTrue(trace["complete"])
            ranks=trace["ordered_rows"]["STOCK"]
            self.assertEqual([(r["identity"],r["rank"],r["disposition"]) for r in ranks],
                             [("INE467B01029",1,"WITHHELD"),("INE002A01018",2,"WITHHELD")])
            self.assertEqual(a.daily_summary(connect,TODAY)["days_with_incomplete_scan_evidence"],1)

    def test_trace_preserves_verified_gate_and_rejects_changed_or_future_eligibility(self):
        from app import capital_eligibility as gate
        from app import performance_protection
        from app.investment_analyst import VERSION as ANALYST_VERSION
        instant = datetime(2026,11,28,5,tzinfo=timezone.utc)
        quality = {"methodology":q.VERSION,"qualified":False,"state":"PRIORITY_RESEARCH",
                   "supported_checks":["CURRENT_COMPLETED_SESSION","ADJUSTED_JOINT_SCREEN","SOURCE_BOUND_VALUE_SCENARIO",
                    "REPORTED_EARNINGS_AND_EPS_GROWTH","REPORTED_RELATIVE_VALUATION","OBSERVED_LIQUIDITY",
                    "VALID_PRICE_RISK_SCENARIO","CURRENT_QUARTER_SCENARIO"],"evidence_checks_total":8,
                   "evidence_checks_met":8,"missing_checks":[],"adverse_findings":[]}
        stock = {"isin":"INE002A01018","as_of":"2026-11-27","exchange":"NSE","tier":"ADJUSTED_JOINT",
                 "action":"RESEARCH_FOR_ENTRY","qualified":False,"decision_quality":quality,
                 "price_plan":{"method":"TWO_ATR_RISK_TWO_R_SCENARIO","reference":100,"stop_scenario":95,"target_scenario":110}}
        report = {"methodology":ANALYST_VERSION,"research_date":TODAY.isoformat(),"status":"RESEARCH_AVAILABLE",
                  "stocks":[stock],"funds":[],"decision_quality":{"methodology":q.VERSION,"qualified":False,
                   "counts":{"PRIORITY_RESEARCH":1,"EVIDENCE_INCOMPLETE":0,"REVIEW_REQUIRED":0}},
                  "performance_protection":{"methodology":performance_protection.VERSION,"qualified":False,
                                            "held_scopes":[],"status":"NO_OBSERVED_HOLD"}}
        report["capital_eligibility"] = gate.evaluate(report,instant)
        self.assertEqual(report["capital_eligibility"]["eligible"],["S:INE002A01018"])
        self.assertEqual(a._captured_gate(report,instant-timedelta(seconds=1))["status"],"UNAVAILABLE")
        self.assertEqual(a._captured_gate(report,instant+timedelta(minutes=10))["status"],"UNAVAILABLE")
        self.assertEqual(a._captured_gate({**report,"stocks":[]},instant)["status"],"UNAVAILABLE")
        with tempfile.TemporaryDirectory() as directory:
            def connect():
                db = sqlite3.connect(directory+"/trace.db")
                db.row_factory = sqlite3.Row
                return db
            snapshot = {"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":TODAY.isoformat(),
                        "investment_analyst":report}
            self.assertTrue(a.capture(snapshot,connect,instant+timedelta(seconds=1)))
            self.assertEqual(a.daily_summary(connect,TODAY)["days_with_verified_capital_gate_trace"],1)
            import json
            with connect() as db:
                trace = json.loads(db.execute("SELECT evidence FROM final_action_day").fetchone()[0])["decision_trace"]
            candidate = trace["ordered_rows"]["STOCK"][0]
            self.assertTrue(candidate["capital_eligible"])
            self.assertEqual(candidate["replay_context"],{"reference":100,"stop_scenario":95,"target_scenario":110})
            report["scan_status"]={"stocks":{"state":"WATCHES_AVAILABLE"},"core_funds":{"state":"COMPLETED_NO_MATCHES"}}
            self.assertTrue(a.capture(snapshot,connect,instant+timedelta(seconds=2)))
            self.assertFalse(a.capture(snapshot,connect,instant+timedelta(seconds=3)))
            self.assertEqual(a.daily_summary(connect,TODAY)["days_with_completed_scan_trace"],1)
