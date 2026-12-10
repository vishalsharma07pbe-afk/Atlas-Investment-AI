import unittest
from datetime import date,timedelta
from app import long_history_validation as l

def fixture():
    names=["INE"+str(i).zfill(9) for i in range(11)]
    sessions=[];day=date(2019,1,1)
    for i in range(1700):
        while day.weekday()>=5:day+=timedelta(days=1)
        sessions.append({"date":day.isoformat(),"membership_known_on":day.isoformat(),"members":names[:],
            "observations":{k:[100*(1+.0001*(j+1))**i,10] for j,k in enumerate(names)},"benchmark_tri":100*(1.0003)**i})
        day+=timedelta(days=1)
    return {"methodology":l.VERSION,"authorization_attested":True,"historical_membership_attested":True,
        "total_return_and_terminal_events_attested":True,"benchmark":"NIFTY 500 TRI","sessions":sessions}
class LongHistoryTest(unittest.TestCase):
    def test_causal_baselines_and_costs(self):
        root=fixture();out=l.replay(root,date(2027,1,1))
        self.assertFalse(out["qualified"])
        self.assertGreater(out["monthly_rebalances"],60)
        self.assertGreater(out["momentum_top10"]["cagr_percent"],out["equal_weight_eligible"]["cagr_percent"])
        self.assertEqual(len(out["chronological_windows"]),2)
        root["sessions"][10]["membership_known_on"]="2026-01-01"
        with self.assertRaises(ValueError):l.replay(root,date(2027,1,1))
    def test_missing_held_mark_fails_instead_of_survivor_reweight(self):
        root=fixture();row=root["sessions"][600];key=row["members"][-1]
        row["members"].remove(key);del row["observations"][key]
        with self.assertRaises(ValueError):l.replay(root,date(2027,1,1))

    def test_cost_sensitivity_and_cache_version(self):
        out=l.replay(fixture(),date(2027,1,1))
        costs=out["cost_sensitivity"]
        self.assertEqual([x["cost_bps_per_side"] for x in costs],[15,30,60])
        self.assertGreater(costs[0]["momentum_cagr_percent"],costs[1]["momentum_cagr_percent"])
        self.assertGreater(costs[1]["momentum_cagr_percent"],costs[2]["momentum_cagr_percent"])
        self.assertEqual(len({x["benchmark_cagr_percent"] for x in costs}),1)
        self.assertEqual(out["replay_version"],l.REPLAY_VERSION)
        self.assertEqual(out["resampled_path_stress"]["momentum_top10"]["observed_return_periods"],out["sessions"]-1)
        self.assertEqual(out["fundamental_validation"]["status"],"AWAITING_AUTHORIZED_FUNDAMENTAL_VINTAGES")
        self.assertFalse(out["fundamental_validation"]["qualified"])

    def test_suspended_predecessor_cannot_be_traded_in_rebalance(self):
        root=fixture()
        # The synthetic provider incorrectly retains Mindtree as a tradable
        # constituent after November 22, 2022. Never execute against that mark.
        for row in root["sessions"]:
            old=row["members"][-1]
            row["members"][-1]="INE018I01017"
            row["observations"]["INE018I01017"]=row["observations"].pop(old)
        with self.assertRaisesRegex(ValueError,"KNOWN_SUSPENDED_SECURITY_TRADE"):
            l.replay(root,date(2027,1,1))

    def test_duplicate_json_fields_are_rejected(self):
        import json
        with self.assertRaisesRegex(ValueError,"DUPLICATE_HISTORICAL_FIELD"):
            json.loads('{"known_on":"2020-01-01","known_on":"2021-01-01"}',object_pairs_hook=l._unique)

    def test_broad_index_membership_is_supported_without_certifying_coverage(self):
        root=fixture()
        first=root["sessions"][0]
        first["members"]=["INE"+str(i).zfill(9) for i in range(500)]
        first["observations"]={k:[100,10] for k in first["members"]}
        parsed=l.parse(root,date(2027,1,1))
        self.assertEqual(len(parsed[2][0]),500)
        root["benchmark"]="NIFTY 50 TRI"
        with self.assertRaisesRegex(ValueError,"MEMBERSHIP"):
            l.parse(root,date(2027,1,1))

    def test_known_terminal_date_and_post_suspension_turnover(self):
        root=fixture();key="INE018I01017"
        row=next(r for r in root["sessions"] if r["date"]=="2022-11-22")
        row["observations"][key]=[0,0]
        row["terminal"]=[key]
        with self.assertRaisesRegex(ValueError,"TERMINAL_BEFORE_KNOWN_SUSPENSION"):
            l.parse(root,date(2027,1,1))
        del row["observations"][key];del row["terminal"]
        row=next(r for r in root["sessions"] if r["date"]=="2022-11-23")
        row["observations"][key]=[100,10]
        with self.assertRaisesRegex(ValueError,"KNOWN_SUSPENDED_SECURITY_TRADE"):
            l.parse(root,date(2027,1,1))
        row["observations"][key]=[0,0];row["terminal"]=[key]
        self.assertIn(key,l.parse(root,date(2027,1,1))[3][root["sessions"].index(row)])

    def test_return_period_diagnostics_and_drawdown_duration(self):
        days=[date(2026,1,1)+timedelta(days=i) for i in range(6)]
        out=l.metrics([100,110,100,95,110,110],days)
        self.assertEqual(out["max_underwater_sessions"],2)
        self.assertEqual(out["current_underwater_sessions"],0)
        self.assertEqual(out["positive_return_periods"],2)
        self.assertEqual(out["negative_return_periods"],2)
        self.assertEqual(out["flat_return_periods"],1)
        self.assertEqual(out["observed_return_periods"],5)
        self.assertGreater(out["period_profit_factor"],1)
        self.assertIsNotNone(out["calmar_ratio"])
        rising=l.metrics([100,101,102],days[:3])
        self.assertIsNone(rising["calmar_ratio"])
        self.assertIsNone(rising["period_profit_factor"])
        with self.assertRaisesRegex(ValueError,"PORTFOLIO_PATH"):l.metrics([100,0,1],days[:3])
        with self.assertRaisesRegex(ValueError,"PORTFOLIO_PATH"):l.metrics([100],days[:1])

    def test_only_explicit_initial_same_session_baseline_is_allowed(self):
        first=date(2026,1,1);last=first+timedelta(days=365)
        with self.assertRaisesRegex(ValueError,"PORTFOLIO_PATH"):l.metrics([100,99,110],[first,first,last])
        self.assertEqual(l.metrics([100,99,110],[first,first,last],initial_same_session=True)["max_underwater_sessions"],1)
        with self.assertRaisesRegex(ValueError,"PORTFOLIO_PATH"):l.metrics([100,99,110,111],[first,first,last,last],initial_same_session=True)

    def test_block_stress_is_reproducible_and_not_a_forecast(self):
        growing=[1.01**i for i in range(130)]
        out=l.block_stress(growing)
        self.assertEqual(out,l.block_stress(growing))
        self.assertFalse(out["qualified"])
        self.assertEqual(out["resamples"],512)
        self.assertAlmostEqual(out["terminal_return_p05_percent"],100*(1.01**60-1),places=3)
        self.assertEqual(out["negative_terminal_resamples_percent"],0)
        falling=l.block_stress([.99**i for i in range(130)])
        self.assertEqual(falling["negative_terminal_resamples_percent"],100)
        self.assertAlmostEqual(falling["drawdown_p05_percent"],100*(.99**60-1),places=3)
        for bad in ([1]*126,[1]*129+[0],[1]*129+[float("nan")]):
            self.assertEqual(l.block_stress(bad)["status"],"INSUFFICIENT_OR_INVALID_OBSERVED_PATH")
