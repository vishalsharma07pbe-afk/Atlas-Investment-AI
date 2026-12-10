import unittest
from copy import deepcopy
from app import issuer_cash_reconciliation as r
from app import integrated_valuation as v
from test_integrated_valuation import balance_inputs,DAY

def inputs():
    _,annual,interim,_,price=balance_inputs()
    annual["status"]="REPORTED_ANNUAL_FILING"
    values={k:0 for k in (*r.DEBT,*r.TOTALS)}
    values.update(cash_open_cr=115,cash_close_cr=12,cash_movement_cr=-103,
                  investing_cash_cr=-120,financing_cash_cr=-3,
                  borrowing_proceeds_cr=2,borrowing_repayments_cr=4)
    interim["cash_flow_ytd"]={"period_basis":"PARTIAL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED",
                             "operating_cash_flow_cr":20,"reported_components_cr":values}
    return annual,interim,v.reported_balance_checkpoints(annual,interim,price,DAY)

class IssuerCashReconciliationTests(unittest.TestCase):
    def test_exact_period_arithmetic_and_distinct_source_hashes(self):
        a,b,points=inputs()
        result=r.reconcile(a,b,points)
        self.assertEqual(result["status"],"REPORTED_PERIOD_ARITHMETIC_MATCHED")
        self.assertEqual(result["reported_cash_change_cr"],-103)
        self.assertEqual(result["reported_debt_change_cr"],-2)
        self.assertEqual(result["unexplained_debt_change_cr"],0)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["worksheet_sha256"],r.reconcile(a,b,points)["worksheet_sha256"])
        b["source_sha256"]="e"*64
        self.assertIsNone(r.reconcile(a,b,points))

    def test_checkpoint_amounts_must_rebind_to_exact_source_statement(self):
        a,b,points=inputs()
        for key,field in (("fiscal_close","cash_cr"),("latest_interim","debt_cr")):
            changed=deepcopy(points)
            changed[key][field]+=1
            self.assertIsNone(r.reconcile(a,b,changed))
        changed=deepcopy(b)
        changed["interim_balance_sheet"]["borrowings_plus_leases_cr"]+=1
        self.assertIsNone(r.reconcile(a,changed,points))
        changed=deepcopy(points)
        changed["units"]="INR_LAKH"
        self.assertIsNone(r.reconcile(a,b,changed))

    def test_debt_residual_and_cash_differences_not_imputed(self):
        a,b,points=inputs()
        b["cash_flow_ytd"]["reported_components_cr"]["borrowing_repayments_cr"]=3
        b["cash_flow_ytd"]["reported_components_cr"]["cash_open_cr"]=114
        result=r.reconcile(a,b,points)
        self.assertEqual(result["status"],"REVIEW_REQUIRED")
        self.assertEqual(result["unexplained_debt_change_cr"],-1)
        self.assertIn("INTERIM_DEBT_CHANGE_REQUIRES_MOVEMENT_REVIEW",result["review_findings"])
        self.assertIn("INTERIM_OPENING_CASH_DIFFERENCE_CR",result["review_findings"])
        self.assertFalse(result["qualified"])

    def test_missing_leaves_and_archive_rejected_without_fabrication(self):
        a,b,points=inputs()
        del b["cash_flow_ytd"]["reported_components_cr"]["borrowing_repayments_cr"]
        result=r.reconcile(a,b,points)
        self.assertEqual(result["status"],"PARTIAL_REPORTED_RECONCILIATION")
        self.assertIn("INTERIM_EXPLICIT_NET_BORROWING_REQUIRED",result["missing_components"])
        self.assertNotIn("unexplained_debt_change_cr",result)
        points["status"]="RESEARCH_ONLY_ARCHIVE_PERIOD_CHECKPOINTS"
        self.assertIsNone(r.reconcile(a,b,points))
