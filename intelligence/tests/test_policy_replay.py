from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from app import action_effectiveness as audit, capital_eligibility, decision_quality, policy_replay as replay


FIRST = date(2026, 11, 18)
STOCKS = ("INE002A01018", "INE467B01029")
FUND = "123456"


def mark(day, *, fund=False, opening=100, low=97, high=103, close=100, turnover=1_000_000):
    result = {"basis":"OFFICIAL_NAV" if fund else "UNADJUSTED_OHLC","close":close,"discontinuity":False,
              "prior_turnover_on":(day-timedelta(days=1)).isoformat(),"prior_turnover":turnover,
              "settlement_sessions":2,"buy_bps":10,"sell_bps":10,"exit_load_bps":0,"exit_load_days":0,
              "short_tax_bps":2000,"long_tax_bps":1000,"short_tax_days":365}
    if not fund:
        result.update(open=opening,low=low,high=high,venue="NSE")
    return result


def corpus():
    sessions = []
    for i in range(5):
        day = FIRST+timedelta(days=i)
        prices = {"S:"+k:mark(day) for k in STOCKS}
        prices["F:"+FUND] = mark(day,fund=True)
        if i == 2:
            prices["S:"+STOCKS[0]] = mark(day,low=85,high=120)
            prices["S:"+STOCKS[1]] = mark(day,opening=120,low=115,high=129,close=125,turnover=2_000_000)
        sessions.append({"date":day.isoformat(),"marks":prices,"benchmark_tri":100+i})
    return {"methodology":replay.VERSION,"authorization_attested":True,"point_in_time_execution_attested":True,
            "cost_assumptions_attested":True,"no_unreconciled_security_discontinuities_attested":True,
            "benchmark":{"name":"NIFTY 50 TRI","source_sha256":"b"*64},"initial_cash":100000,
            "evaluation_start":sessions[2]["date"],"sessions":sessions}


def publish(db, day, *, active=True, complete=True, changed=False):
    issued = datetime(day.year,day.month,day.day,11,tzinfo=timezone.utc)
    groups = {scope:[] for scope in audit.SCOPES}
    closes = {"reference":100,"stop_scenario":90,"target_scenario":110}
    keys = []
    if active:
        for rank, isin in enumerate(STOCKS,1):
            keys.append("S:"+isin)
            groups["STOCK"].append({"identity":isin,"venue":"NSE","observed_on":day.isoformat(),"rank":rank,
                "disposition":"CONDITIONAL_RESEARCH","capital_eligible":True,"replay_context":closes})
        groups["LARGE_CAP"] = [{"identity":FUND,"venue":"LARGE_CAP","observed_on":day.isoformat(),"rank":1,
            "disposition":"CONDITIONAL_RESEARCH","capital_eligible":True,"replay_context":{"mandate_series_id":"e"*64}}]
        keys.append("F:"+FUND)
    trace = {"version":audit.TRACE_VERSION,"complete":complete,"ordered_rows":groups,
             "scan_status":{"stocks":"WATCHES_AVAILABLE","core_funds":"WATCHES_AVAILABLE"},
             "decision_policy":decision_quality.VERSION,
             "capital_gate":{"methodology":capital_eligibility.VERSION,"status":"EVALUATED","eligible":keys,
                             "issued_at":issued.isoformat(),"expires_at":(issued+timedelta(minutes=10)).isoformat()}}
    digest = audit._trace_digest(trace)
    if changed:
        trace["capital_gate"]["eligible"] = []
    audit._table(db)
    db.execute("INSERT INTO final_action_day VALUES(?,?,?,?)",(audit.VERSION,day.isoformat(),
        (issued+timedelta(seconds=1)).isoformat(),json.dumps({"decision_trace":trace,"trace_sha256":digest})))


class PolicyReplayTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"replay.db"

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def test_original_stock_and_fund_rank_share_cash_and_preserve_missingness(self):
        with self.connect() as db:
            publish(db,FIRST)
            publish(db,FIRST+timedelta(days=1))
            publish(db,FIRST+timedelta(days=2),active=False)
        result = replay.replay(corpus(),self.connect,FIRST+timedelta(days=6))
        self.assertEqual(result["status"],"DESCRIPTIVE_AS_ISSUED_REPLAY")
        self.assertFalse(result["qualified"])
        self.assertEqual(result["eligible_trace_days"],3)
        self.assertEqual(result["explicit_no_signal_days"],1)
        self.assertEqual(result["missing_session_trace_days"],2)
        normal = result["cost_sensitivity"][0]
        self.assertEqual((normal["buys"],normal["sales"],normal["open_positions"]),(3,2,1))
        self.assertEqual(normal["overlapping_signals_skipped"],3)
        self.assertEqual(normal["turnover"],51000)
        self.assertGreater(normal["scenario_tax"],0)
        self.assertLess(result["cost_sensitivity"][-1]["full"]["replay"]["total_return_percent"],
                        normal["full"]["replay"]["total_return_percent"])
        self.assertEqual(normal["full"]["hold_cash"]["total_return_percent"],0)

    def test_absent_changed_and_expired_packet_cannot_create_actions(self):
        with self.connect() as db:
            publish(db,FIRST,changed=True)
            publish(db,FIRST+timedelta(days=1),complete=False)
            publish(db,FIRST+timedelta(days=2),active=False)
        result = replay.replay(corpus(),self.connect,FIRST+timedelta(days=6))
        self.assertEqual(result["status"],"AWAITING_ELIGIBLE_AS_ISSUED_DECISIONS")
        self.assertEqual(result["explicit_no_signal_days"],1)
        self.assertNotIn("cost_sensitivity",result)

    def test_missing_causal_marks_and_broken_source_basis_fail_closed(self):
        with self.connect() as db:
            publish(db,FIRST)
        inputs = corpus()
        prices = inputs["sessions"][1]["marks"]
        prices["S:"+STOCKS[0]]["venue"] = "BSE"
        prices["S:"+STOCKS[1]]["prior_turnover"] = 0
        result = replay.replay(inputs,self.connect,FIRST+timedelta(days=6))
        normal = result["cost_sensitivity"][0]
        self.assertEqual(normal["buys"],1)
        self.assertEqual(normal["missing_entry_marks"],1)
        self.assertEqual(normal["capacity_skips_or_delays"],1)
        prices["F:"+FUND]["prior_turnover_on"] = inputs["sessions"][1]["date"]
        with self.assertRaisesRegex(ValueError,"TURNOVER_NOT_POINT_IN_TIME"):
            replay.replay(inputs,self.connect,FIRST+timedelta(days=6))

    def test_closing_contribution_changes_wealth_and_controls_without_creating_return(self):
        with self.connect() as db:
            publish(db,FIRST)
        inputs=corpus()
        def simulate():
            return replay.replay(inputs,self.connect,FIRST+timedelta(days=6))["cost_sensitivity"][0]
        original=simulate()
        closing=inputs["sessions"][-1]
        closing["closing_cash_flow"]={"scope":"PUBLIC_RESEARCH_SCENARIO","known_on":closing["date"],
                                     "source_sha256":"e"*64,"amount":12000}
        changed=simulate()
        self.assertEqual(changed["full"],original["full"])
        for key in ("ending_wealth","ending_cash_control","ending_tri_control"):
            self.assertAlmostEqual(changed[key]-original[key],12000)
        closing["closing_cash_flow"]["amount"]=-100000
        with self.assertRaisesRegex(ValueError,"UNAVAILABLE_CAPITAL"):
            simulate()

    def test_reconciled_split_preserves_position_basis_barriers_and_tax(self):
        with self.connect() as db:
            publish(db,FIRST)
        inputs=corpus()
        original=replay.replay(inputs,self.connect,FIRST+timedelta(days=6))["cost_sensitivity"][0]
        target=inputs["sessions"][2]
        key="S:"+STOCKS[0]
        for session in inputs["sessions"][2:]:
            for k in ("open","high","low","close"):
                session["marks"][key][k]/=2
        row=target["marks"][key]
        row.update(discontinuity=True,share_action={"kind":"SPLIT","effective_on":target["date"],
                   "known_on":FIRST.isoformat(),"source_sha256":"c"*64,"pre_shares":1,"post_shares":2})
        adjusted=replay.replay(inputs,self.connect,FIRST+timedelta(days=6))["cost_sensitivity"][0]
        self.assertEqual(adjusted["reconciled_position_actions"],1)
        for k in ("full","ending_wealth","turnover","scenario_tax","sales"):
            self.assertEqual(adjusted[k],original[k])
        row["share_action"]["known_on"]=target["date"]
        with self.assertRaisesRegex(ValueError,"UNRECONCILED_SHARE_ACTION"):
            replay.replay(inputs,self.connect,FIRST+timedelta(days=6))

    def test_stock_dividend_accrues_for_prior_holder_and_survives_sale(self):
        with self.connect() as db:
            publish(db,FIRST)
        inputs=corpus()
        def simulate():
            return replay.replay(inputs,self.connect,FIRST+timedelta(days=6))["cost_sensitivity"][0]
        original=simulate()
        ex=inputs["sessions"][2]
        distribution={"kind":"STOCK_CASH_DIVIDEND","ex_date":ex["date"],"known_on":FIRST.isoformat(),
                      "source_sha256":"d"*64,"gross_per_share":2,"tax_scenario_bps":1000,
                      "cash_available_on":(FIRST+timedelta(days=5)).isoformat()}
        key="S:"+STOCKS[0]
        ex["marks"][key]["cash_distribution"]=distribution
        accrued=simulate()
        self.assertEqual(accrued["gross_dividends"],200)
        self.assertEqual(accrued["scenario_dividend_tax"],20)
        self.assertEqual(accrued["dividend_receivable"],180)
        self.assertEqual(accrued["sales"],original["sales"])
        self.assertAlmostEqual(accrued["ending_wealth"]-original["ending_wealth"],180)
        distribution["cash_available_on"]=inputs["sessions"][-1]["date"]
        settled=simulate()
        self.assertEqual(settled["dividend_receivable"],0)
        self.assertEqual(settled["ending_wealth"],accrued["ending_wealth"])
        ex["marks"][key].pop("cash_distribution")
        entry=inputs["sessions"][1]
        entry["marks"][key]["cash_distribution"]={**distribution,"ex_date":entry["date"]}
        self.assertEqual(simulate()["gross_dividends"],0)
        entry["marks"][key]["cash_distribution"]["known_on"]=entry["date"]
        with self.assertRaisesRegex(ValueError,"UNRECONCILED_CASH_DISTRIBUTION"):
            simulate()

    def test_dated_sale_receipts_remain_unsettled_until_evidenced_session_close(self):
        with self.connect() as db:
            publish(db,FIRST)
        inputs=corpus()
        def simulate():
            return replay.replay(inputs,self.connect,FIRST+timedelta(days=6))["cost_sensitivity"][0]
        baseline=simulate()
        sold=inputs["sessions"][2]
        funding={"scope":"PUBLIC_RESEARCH_SCENARIO","known_on":sold["date"],"source_sha256":"f"*64,
                 "available_on":(FIRST+timedelta(days=6)).isoformat()}
        sold["marks"]["S:"+STOCKS[0]]["sale_cash_settlement"]=funding
        pending=simulate()
        self.assertEqual(pending["dated_settlement_sales"],1)
        self.assertGreater(pending["cash_unsettled"],baseline["cash_unsettled"])
        self.assertEqual(pending["ending_wealth"],baseline["ending_wealth"])
        funding["available_on"]=inputs["sessions"][-1]["date"]
        self.assertEqual(simulate()["cash_unsettled"],baseline["cash_unsettled"])
        funding["available_on"]=sold["date"]
        with self.assertRaisesRegex(ValueError,"SALE_SETTLEMENT_PROVENANCE"):
            simulate()
