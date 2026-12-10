import unittest
from unittest.mock import patch
from app import price_date_reconciliation as p

def proof():
    return {"schema":p.VERSION,"annual_sha256":"a"*64,"interim_sha256":"b"*64,"share_sha256":"c"*64,
        "price_date":"2026-12-08","fiscal_capital":{},"fiscal_capital_source":{"file":"fiscal.pdf","sha256":"d"*64},
        "fiscal_movements":[],"interim_noncash_debt":[{"date":"2026-07-01","kind":"LEASE_RECOGNITION","debt_change_cr":1,
            "source":{"file":"leases.pdf","sha256":"e"*64}}],
        "reference_movements":[{"date":"2026-12-01","cash_change_cr":1,"debt_change_cr":-1,"source":{"file":"repayment.pdf","sha256":"f"*64}}]}


class BatchOneReconciliationTest(unittest.TestCase):
    def test_actual_documents_required_and_no_hash_reuse(self):
        source=proof()
        assert len(p.refs(source))==3
        for mutate in (
            lambda x:x["fiscal_capital_source"].update(file="../private"),
            lambda x:x["fiscal_capital_source"].update(sha256=x["annual_sha256"]),
            lambda x:x["reference_movements"][0].update(source={"file":"leases.pdf","sha256":"f"*64}),
            lambda x:x["reference_movements"][0].pop("source")):
            source=proof();mutate(source)
            with self.assertRaises((ValueError,KeyError)):p.refs(source)

    def test_unsigned_or_stale_basis_does_not_clear(self):
        assert p.validate({}, {}, {}, {}, [], {}, {}) is None
        assert p.validate({"_verified_price_date_documents":proof()}, {}, {}, {}, [], {}, {}) is None


    def test_recompute_price_date_from_fiscal_to_quarter_and_signed_tail(self):
        from app import integrated_valuation as v
        from test_integrated_valuation import balance_inputs,DAY
        from test_issuer_cash_reconciliation import inputs as cash_inputs
        from copy import deepcopy
        review,_,_,share,price=balance_inputs()
        annual,interim,checkpoints=cash_inputs()
        annual["audited_share_observation"]={"fiscal_close_outstanding_shares":100000000,"disclosed_parent_options":0}
        patcher=patch.object(v.audited_capital,"agrees_with_annual",return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        cap=v.capital_counts(share["share_capital"])
        evidence={"schema":p.VERSION,"annual_sha256":annual["source_sha256"],"interim_sha256":interim["source_sha256"],
            "share_sha256":share["source_sha256"],"price_date":price["price_date"],"fiscal_capital":cap,
            "fiscal_capital_source":{"file":"capital.pdf","sha256":"e"*64},
            "fiscal_movements":[],"interim_noncash_debt":[],
            "reference_movements":[{**m,"source":{"file":"movement.pdf","sha256":"f"*64}} for m in review["reference_balance_bridge"]["movements"]]}
        review.update(_basis_version=v.SIGNED_VERSION,_signed_issuer_review_sha256="9"*64,
            _verified_price_date_documents=evidence,_verified_capital_bridge={"schema":v.CAPITAL_BRIDGE_VERSION,
            "isin":share["isin"],"share_sha256":share["source_sha256"],"through":price["price_date"],
            "complete_reviewed":True,"no_movements_confirmed":True,"movements":[]})
        result=p.validate(review,annual,share,price,[],checkpoints,interim)
        assert result["fully_diluted_shares"]==100000000
        assert result["reference_cash_cr"]==10 and result["reference_debt_cr"]==35
        assert not result["qualified"]
        changed=deepcopy(interim)
        changed["cash_flow_ytd"]["reported_components_cr"]["borrowing_repayments_cr"]=3
        assert p.validate(review,annual,share,price,[],checkpoints,changed) is None
        evidence["interim_noncash_debt"]=[{"date":"2026-07-01","kind":"FX","debt_change_cr":-1,
            "source":{"file":"fx.pdf","sha256":"8"*64}}]
        assert p.validate(review,annual,share,price,[],checkpoints,changed)["interim_noncash_debt_change_cr"]==-1
        assert p.validate(review,annual,share,price,[{"date":"2026-10-01","action_type":"RIGHTS"}],checkpoints,interim) is None
