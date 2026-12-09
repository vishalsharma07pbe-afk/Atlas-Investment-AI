import pytest
from app import price_date_reconciliation as p

def proof():
    return {"schema":p.VERSION,"annual_sha256":"a"*64,"interim_sha256":"b"*64,"share_sha256":"c"*64,
        "price_date":"2026-12-08","fiscal_capital":{},"fiscal_capital_source":{"file":"fiscal.pdf","sha256":"d"*64},
        "fiscal_movements":[],"interim_noncash_debt":[{"date":"2026-07-01","kind":"LEASE_RECOGNITION","debt_change_cr":1,
            "source":{"file":"leases.pdf","sha256":"e"*64}}],
        "reference_movements":[{"date":"2026-12-01","cash_change_cr":1,"debt_change_cr":-1,"source":{"file":"repayment.pdf","sha256":"f"*64}}]}

def test_actual_documents_required_and_no_hash_reuse():
    source=proof()
    assert len(p.refs(source))==3
    for mutate in (
        lambda x:x["fiscal_capital_source"].update(file="../private"),
        lambda x:x["fiscal_capital_source"].update(sha256=x["annual_sha256"]),
        lambda x:x["reference_movements"][0].update(source={"file":"leases.pdf","sha256":"f"*64}),
        lambda x:x["reference_movements"][0].pop("source")):
        source=proof();mutate(source)
        with pytest.raises((ValueError,KeyError)):p.refs(source)

def test_unsigned_or_stale_basis_does_not_clear():
    assert p.validate({}, {}, {}, {}, [], {}, {}) is None
    assert p.validate({"_verified_price_date_documents":proof()}, {}, {}, {}, [], {}, {}) is None
