import unittest
from decimal import Decimal
from app.mutual_fund_sip_whatif import SipWhatIfRequest,sip_what_if


class SipWhatIfTests(unittest.TestCase):
    def test_raise_and_lower_move_money_in_opposite_directions(self):
        result=sip_what_if(SipWhatIfRequest(monthly_contribution=Decimal(10000),years=10))
        current,raised,lowered=result["variants"]
        self.assertEqual(current["variant"],"current")
        self.assertEqual(raised["monthly"],"12500.00")
        self.assertEqual(lowered["monthly"],"7500.00")
        self.assertEqual(raised["contributed_change"],"300000.00")
        self.assertEqual(lowered["contributed_change"],"-300000.00")
        for scenario in ("careful","middle","hopeful"):
            self.assertGreater(Decimal(raised["projected_value_change"][scenario]),0)
            self.assertLess(Decimal(lowered["projected_value_change"][scenario]),0)

    def test_current_plan_is_the_baseline(self):
        current=sip_what_if(SipWhatIfRequest(monthly_contribution=Decimal(5000),years=5))["variants"][0]
        self.assertEqual(current["contributed_change"],"0.00")
        self.assertEqual(set(current["projected_value_change"].values()),{"0.00"})

    def test_scenarios_are_ordered_and_stated(self):
        result=sip_what_if(SipWhatIfRequest(monthly_contribution=Decimal(10000),years=10))
        value=result["variants"][0]["projected_value"]
        self.assertLess(Decimal(value["careful"]),Decimal(value["middle"]))
        self.assertLess(Decimal(value["middle"]),Decimal(value["hopeful"]))
        self.assertEqual(result["assumed_annual_returns_pct"],{"careful":"6","middle":"9","hopeful":"12"})

    def test_labels_it_illustrative_and_never_recommends(self):
        result=sip_what_if(SipWhatIfRequest(monthly_contribution=Decimal(10000),years=10))
        self.assertFalse(result["qualified"]);self.assertFalse(result["stored"])
        self.assertIn("not forecasts",result["notice"])
        text=(result["summary"]["raise"]+result["summary"]["lower"]).lower()
        for word in ("should","recommend","sell"):
            self.assertNotIn(word,text)

    def test_rejects_unordered_assumptions_and_full_reduction(self):
        with self.assertRaises(ValueError):
            SipWhatIfRequest(monthly_contribution=Decimal(1000),years=5,careful_return_pct=Decimal(15))
        with self.assertRaises(ValueError):
            SipWhatIfRequest(monthly_contribution=Decimal(1000),years=5,lower_pct=Decimal(100))


if __name__=="__main__":
    unittest.main()
