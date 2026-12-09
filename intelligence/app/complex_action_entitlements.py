"""Exact complex-action entitlement scenarios; never actual owner settlement.

A rights issue requires an explicit shareholder choice and cash evidence.
Demerger allocations preserve total acquisition cost and distinct identities.
Unknown fractional treatment, partly-paid issues and settlement are withheld.
"""
from fractions import Fraction
from .official_corporate_actions import isin_valid

VERSION = "COMPLEX-ACTION-ENTITLEMENTS-1"
RELIANCE = {
    "parent_isin": "INE002A01018", "child_isin": "INE758E01017",
    "record_date": "2023-07-20", "terms_notice_date": "2023-07-19",
    "new_shares": 1, "old_shares": 1, "child_cost_bps": 468,
    "terms_source": "https://www.ril.com/sites/default/files/2023-08/SEIntimation_ApportionmentofCost_0.pdf",
    "child_listing_date": "2023-08-21",
    "child_listing_source": "https://nsearchives.nseindia.com/web/sites/default/files/2023-08/PR_list_18082023.pdf",
}


def _integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("ENTITLEMENT_INPUT")
    return value


def _quantity(shares, new, old):
    return Fraction(_integer(shares, 0, 10**9) * _integer(new, 1, 10000),
                    _integer(old, 1, 10000))


def _exact(value):
    value = Fraction(value)
    return {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def demerger_scenario(parent_isin, child_isin, shares, basis_paise, new, old, child_cost_bps):
    """Record-date eligible shares and a supplied issuer allocation only."""
    if not isin_valid(parent_isin) or not isin_valid(child_isin) or parent_isin == child_isin:
        raise ValueError("DEMERGER_IDENTITY")
    basis = _integer(basis_paise, 0, 10**15)
    entitlement = _quantity(shares, new, old)
    child_basis = Fraction(basis * _integer(child_cost_bps, 0, 10000), 10000)
    return {"status": "ILLUSTRATIVE_DEMERGER_ENTITLEMENT",
            "qualified": False, "parent_isin": parent_isin, "child_isin": child_isin,
            "parent_shares": shares, "child_shares_exact": _exact(entitlement),
            "parent_cost_paise_exact": _exact(basis-child_basis),
            "child_cost_paise_exact": _exact(child_basis),
            "fractional_treatment_required": entitlement.denominator != 1,
            "available_child_shares": None, "actual_settlement_verified": False,
            "cash_proceeds": None}


def rights_scenario(shares, new, old, issue_price_paise, *, fully_paid, disposition,
                    exercise_shares=0, available_cash_paise=0):
    """Fully paid rights, with explicit exercise/lapse/review decision only.

    Renunciation proceeds, fraction treatment, partly paid installments and
    additional allotments require separate evidence. Never reserve actual
    account cash or create a share holding from this calculation.
    """
    if fully_paid is not True:
        raise ValueError("PARTLY_PAID_TERMS_REQUIRED")
    entitlement = _quantity(shares, new, old)
    price = _integer(issue_price_paise, 1, 10**12)
    cash = _integer(available_cash_paise, 0, 10**15)
    requested = _integer(exercise_shares, 0, 10**9)
    if disposition not in ("EXERCISE", "LAPSE", "UNDECIDED", "RENOUNCE_REVIEW"):
        raise ValueError("RIGHTS_DISPOSITION")
    if entitlement.denominator != 1 and disposition == "EXERCISE":
        raise ValueError("FRACTIONAL_RIGHTS_TERMS_REQUIRED")
    if requested > entitlement or (disposition != "EXERCISE" and requested) or (disposition == "EXERCISE" and not requested):
        raise ValueError("RIGHTS_QUANTITY")
    required = requested * price
    return {"status": "ILLUSTRATIVE_RIGHTS_ENTITLEMENT", "qualified": False,
            "entitlement_exact": _exact(entitlement), "disposition": disposition,
            "scenario_requested_shares": requested, "required_subscription_paise": required,
            "scenario_cash_shortfall_paise": max(0, required-cash),
            "fractional_treatment_required": entitlement.denominator != 1,
            "actual_settlement_verified": False, "credited_shares": None,
            "cash_proceeds": None, "remaining_rights_exact": _exact(entitlement-requested)}


def reviewed_demerger(shares, basis_paise):
    result = demerger_scenario(RELIANCE["parent_isin"], RELIANCE["child_isin"], shares,
                              basis_paise, RELIANCE["new_shares"], RELIANCE["old_shares"],
                              RELIANCE["child_cost_bps"])
    return {**result, "reviewed_terms": dict(RELIANCE)}


def research_report():
    return {"methodology": VERSION, "status": "ENTITLEMENT_SCENARIOS_AVAILABLE",
            "qualified": False, "reviewed_demerger_terms": [dict(RELIANCE)],
            "rights_support": "FULLY_PAID_EXPLICIT_CHOICE_AND_CASH_SCENARIOS",
            "actual_settlement_verified": False,
            "notice": "Issuer terms and exact arithmetic only. No actual allotment, cash settlement, price adjustment, or historical replay promotion."}
