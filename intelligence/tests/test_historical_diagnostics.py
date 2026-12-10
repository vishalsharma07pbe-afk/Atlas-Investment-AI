import unittest
from datetime import date,timedelta
from app import historical_diagnostics as h

class HistoricalDiagnosticsTests(unittest.TestCase):
    def test_tail_and_drawdown_statistics(self):
        path=[100,110,100,95,110]+[110]*100
        days=[date(2025,1,1)+timedelta(days=i) for i in range(len(path))]
        out=h.diagnostics(path,days)
        self.assertEqual(out["status"],"OBSERVED_HISTORICAL_DIAGNOSTICS")
        self.assertGreater(out["ulcer_index_percent"],0)
        self.assertLess(out["expected_shortfall_return_percent"],0)
        self.assertEqual([r["month"] for r in out["monthly_returns"]],["2025-02","2025-03"])
        self.assertFalse(out["qualified"])
        self.assertEqual(h.diagnostics([100,0],days[:2])["status"],"UNAVAILABLE")
    def test_walk_forward_fixed_horizon_and_causal_train(self):
        path=[1.001**i for i in range(600)]
        out=h.walk_forward(path)
        self.assertEqual(out["status"],"DESCRIPTIVE_WALK_FORWARD")
        self.assertEqual(out["test_windows"],16)
        self.assertAlmostEqual(out["median_forecast_mae_pp"],0)
        self.assertGreater(out["zero_return_baseline_mae_pp"],0)
        self.assertEqual(out["observed_negative_windows"],0)
        self.assertFalse(out["qualified"])
        self.assertEqual(h.walk_forward(path[:300])["status"],"INSUFFICIENT_OBSERVED_HISTORY")
        # A change exclusively in the last test window cannot change the
        # earlier training distributions or forecast interval widths.
        changed=path[:];changed[588:]=[v*.9 for v in changed[588:]]
        self.assertEqual(h.walk_forward(changed)["mean_interval_width_pp"],out["mean_interval_width_pp"])
