import unittest
from datetime import date,timedelta
from app import portfolio_fixed_replay as p,multi_strategy_replay as rules,portfolio_channel_replay as channel
from app.technical import Candle

def fixture(isin,lanes=("FIP","DONCHIAN_BREAKOUT"),size=320):
    start=date(2025,1,1)
    candles=[Candle((start+timedelta(days=i)).isoformat(),100,111,99,110 if i>=272 else 100,1000000,"ADJUSTED") for i in range(size)]
    first=max(253,int(size*.6));end=size-1
    trace={"signal_policy":rules.SIGNAL_POLICY,"history_count":size,"test_start":candles[first].date,
        "test_end":candles[end].date,"signals":[[candles[i].date,list(lanes) if i in (first-1,first,first+19) else []]
             for i in range(first-1,end-rules.HOLD+1)]}
    return {"isin":isin,"_portfolio_channel_history":channel.pack(candles),"_portfolio_fixed_signal_trace":trace,
        "multi_strategy_replay":{"status":"DESCRIPTIVE_REPLAY_ONLY","signal_policy":rules.SIGNAL_POLICY}}

class FixedReplayTests(unittest.TestCase):
    def test_union_deduplicates_signals_and_costs_reduce_return(self):
        a=fixture("INE002A01018");b=fixture("INE467B01029")
        today=date.fromisoformat(a["_portfolio_fixed_signal_trace"]["test_end"])+timedelta(days=1)
        result=p.from_cache([a,b],today)
        self.assertEqual(result["companies"],2)
        self.assertEqual(len(result["lanes"]),len(rules.LANES)+1)
        union=result["lanes"]["ALL_PRICE_LANES"]
        self.assertEqual(union,result["lanes"]["FIP"])
        self.assertGreater(union[0]["buys"],0)
        self.assertEqual(union[0]["buys"],union[0]["completed_trades"])
        self.assertGreater(union[0]["net_return_percent"],union[-1]["net_return_percent"])
        self.assertGreaterEqual(union[-1]["minimum_spendable_cash"],0)
        self.assertEqual(result["lanes"]["VCP_PROXY"][0]["net_return_percent"],0)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["chronological_validation"]["status"],"INSUFFICIENT_DISJOINT_WINDOWS")

    def test_chronological_validation_preserves_full_history_and_frozen_selection(self):
        a=fixture("INE002A01018",size=500);b=fixture("INE467B01029",size=500)
        today=date.fromisoformat(a["_portfolio_fixed_signal_trace"]["test_end"])+timedelta(days=1)
        report=p.from_cache([a,b],today)
        validation=report["chronological_validation"]
        self.assertEqual(validation["status"],"DESCRIPTIVE_FROZEN_POLICY_EVALUATION")
        self.assertEqual(validation["complete_windows"],3)
        self.assertEqual(len(validation["evaluation"]),2)
        self.assertEqual(validation["unused_tail_sessions"],11)
        self.assertLess(validation["selection"]["end"],validation["evaluation"][0]["start"])
        self.assertEqual(len(report["cohort_input_sha256"]),64)
        before=validation["selected_policy"]
        # Change only later prices. First selection window ends at index 362.
        for row in (a,b):
            for candle in row["_portfolio_channel_history"][363:]:
                candle[2]=max(candle[2],120);candle[4]=120
        later=p.from_cache([a,b],today)["chronological_validation"]
        self.assertEqual(later["selected_policy"],before)
        self.assertEqual(later["selection"],validation["selection"])
        self.assertFalse(later["qualified"])

    def test_family_ablation_and_controls_do_not_double_count_signals(self):
        a=fixture("INE002A01018",("FIP","MEAN_REVERSION"),size=500)
        b=fixture("INE467B01029",("FIP","MEAN_REVERSION"),size=500)
        today=date.fromisoformat(a["_portfolio_fixed_signal_trace"]["test_end"])+timedelta(days=1)
        validation=p.from_cache([a,b],today)["chronological_validation"]
        selection=validation["selection"]
        self.assertEqual(selection["policies"]["ALL_PRICE_LANES"],selection["policies"]["MOMENTUM"])
        self.assertEqual(selection["policies"]["ALL_PRICE_LANES"],selection["policies"]["REVERSAL"])
        self.assertTrue(all(row["union_minus_momentum_pp"]==0 and row["union_minus_reversal_pp"]==0
            for row in selection["family_ablation"]))
        self.assertEqual(selection["policies"]["CASH"][1]["net_return_percent"],0)
        self.assertGreaterEqual(selection["matched_buy_hold"][0]["net_return_percent"],
            selection["matched_buy_hold"][-1]["net_return_percent"])

    def test_incomplete_duplicate_and_mismatched_history_are_withheld(self):
        a=fixture("INE002A01018");b=fixture("INE467B01029")
        today=date.fromisoformat(a["_portfolio_fixed_signal_trace"]["test_end"])+timedelta(days=1)
        self.assertIsNone(p.from_cache([a,a],today))
        b["_portfolio_fixed_signal_trace"]["signals"].pop()
        self.assertIsNone(p.from_cache([a,b],today))
        b=fixture("INE467B01029")
        b["_portfolio_channel_history"].pop(10)
        self.assertIsNone(p.from_cache([a,b],today))

    def test_sale_credit_is_not_reused_at_same_session_open(self):
        a=fixture("INE002A01018")
        candles=channel.unpack(a["_portfolio_channel_history"])
        names=list("ABCDEF")
        histories={name:candles for name in names}
        dates=[c.date for c in candles]
        traces={name:{d:set() for d in dates} for name in names}
        for name in names[:5]:traces[name][dates[252]]={"FIP"}
        # On day 272 all five positions exit at close. The sixth issuer
        # signals for that morning, then for the next morning after settlement.
        traces["F"][dates[271]]={"FIP"}
        traces["F"][dates[272]]={"FIP"}
        result=p.simulate(histories,traces,253,"FIP",0,capital=10000)
        self.assertEqual(result["buys"],6)
        self.assertEqual(result["capacity_skips"],1)
        self.assertEqual(result["minimum_spendable_cash"],500)
        self.assertEqual(result["completed_trades"],6)
