import unittest
from app import complex_action_entitlements as actions


class ComplexActionTests(unittest.TestCase):
    def test_reviewed_demerger_preserves_total_cost_and_separate_identity(self):
        result=actions.reviewed_demerger(100,10_000_000)
        self.assertEqual(result["parent_cost_paise_exact"],{"numerator":"9532000","denominator":"1"})
        self.assertEqual(result["child_cost_paise_exact"],{"numerator":"468000","denominator":"1"})
        self.assertEqual(result["parent_shares"],100)
        self.assertEqual(result["child_shares_exact"],{"numerator":"100","denominator":"1"})
        self.assertIsNone(result["available_child_shares"])
        self.assertFalse(result["actual_settlement_verified"])
        self.assertFalse(result["qualified"])

    def test_rights_require_choice_and_funding(self):
        result=actions.rights_scenario(100,1,4,5000,fully_paid=True,
                                       disposition="EXERCISE",exercise_shares=20,available_cash_paise=90000)
        self.assertEqual(result["required_subscription_paise"],100000)
        self.assertEqual(result["scenario_cash_shortfall_paise"],10000)
        self.assertEqual(result["remaining_rights_exact"],{"numerator":"5","denominator":"1"})
        self.assertIsNone(result["credited_shares"])
        self.assertIsNone(result["cash_proceeds"])
        self.assertFalse(result["actual_settlement_verified"])
        lapse=actions.rights_scenario(100,1,4,5000,fully_paid=True,disposition="LAPSE")
        self.assertEqual(lapse["required_subscription_paise"],0)

    def test_fractional_partly_paid_and_ambiguous_terms_require_evidence(self):
        with self.assertRaisesRegex(ValueError,"PARTLY_PAID"):
            actions.rights_scenario(100,1,4,5000,fully_paid=False,disposition="UNDECIDED")
        with self.assertRaisesRegex(ValueError,"FRACTIONAL_RIGHTS"):
            actions.rights_scenario(101,1,4,5000,fully_paid=True,disposition="EXERCISE",exercise_shares=25)
        with self.assertRaisesRegex(ValueError,"RIGHTS_QUANTITY"):
            actions.rights_scenario(100,1,4,5000,fully_paid=True,disposition="EXERCISE",exercise_shares=26)
