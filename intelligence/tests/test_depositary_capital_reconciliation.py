import unittest
"""Disjoint fully paid/DR-underlying counts; not a live issuer evidence receipt."""
from copy import deepcopy
from app import integrated_valuation as v
from test_integrated_valuation import balance_inputs


class BatchOneReconciliationTest(unittest.TestCase):
    def test_exact_depositary_underlying_counts_not_double_counted(self):
        review,_,_,share,price=balance_inputs()
        cap=share["share_capital"]
        cap.update(fully_paid_shares=98000000,depositary_receipt_shares=2000000)
        assert v.capital_counts(cap)["outstanding_shares"]==100000000
        assert v.share_basis(review,share,price,[])==100000000
        for field,amount in (("fully_paid_shares",100000000),("depositary_receipt_shares",2000001),("partly_paid_shares",1),("fully_diluted_shares",102000000)):
            changed=deepcopy(share);changed["share_capital"][field]=amount
            assert v.capital_counts(changed["share_capital"]) is None
            assert v.share_basis(review,changed,price,[]) is None
