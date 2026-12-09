"""Source-bound fiscal-to-price-date financial reconciliation.

Authenticates the supplementary movement documents at review load, then
recomputes the capital and balance bridges against current native receipts.
No inferred debt adjustment, missing amount or reviewer approval.
"""
from datetime import date
from hashlib import sha256
from decimal import Decimal
import json,re
from . import issuer_cash_reconciliation as cash

VERSION="DOCUMENT-BOUND-PRICE-DATE-1"
NOTICE="Reviewed movement evidence, not a recommendation or independent authentication of a publisher beyond the pinned review."

def digest(x):return isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) is not None
def refs(proof):
    """Collect only explicit document links. The caller checks file bytes and budget."""
    if not isinstance(proof,dict) or proof.get("schema")!=VERSION:raise ValueError("PRICE_DATE_SCHEMA")
    fields={"schema","annual_sha256","interim_sha256","share_sha256","price_date","fiscal_capital",
        "fiscal_capital_source","fiscal_movements","interim_noncash_debt","reference_movements"}
    if set(proof)!=fields or not all(digest(proof.get(k)) for k in ("annual_sha256","interim_sha256","share_sha256")):raise ValueError("PRICE_DATE_FIELDS")
    if len({proof[k] for k in ("annual_sha256","interim_sha256","share_sha256")})!=3:raise ValueError("PRICE_DATE_RECEIPTS")
    groups=[proof[k] for k in ("fiscal_movements","interim_noncash_debt","reference_movements")]
    if any(not isinstance(g,list) or len(g)>180 for g in groups) or len(groups[0])>32:raise ValueError("PRICE_DATE_MOVEMENT_BOUND")
    sources=[proof["fiscal_capital_source"],*(x["source"] for g in groups for x in g)]
    result={}
    for s in sources:
        if not isinstance(s,dict) or set(s)!={"file","sha256"} or not digest(s["sha256"]) or not isinstance(s["file"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",s["file"]) or ".." in s["file"]:raise ValueError("PRICE_DATE_DOCUMENT")
        if s["sha256"] in (proof["annual_sha256"],proof["interim_sha256"],proof["share_sha256"]):raise ValueError("PRICE_DATE_DOCUMENT_REUSED")
        old=result.setdefault(s["file"],s["sha256"])
        if old!=s["sha256"]:raise ValueError("PRICE_DATE_DOCUMENT_CONFLICT")
    return result

def validate(review,annual,share,price,events,checkpoints,interim):
    from . import integrated_valuation as v,audited_capital
    proof=review.get("_verified_price_date_documents")
    if not isinstance(proof,dict):return None
    try:
        docs=refs(proof)
        if (review.get("_basis_version")!=v.SIGNED_VERSION or not digest(review.get("_signed_issuer_review_sha256"))
            or not isinstance(events,list) or not isinstance(checkpoints,dict) or not isinstance(interim,dict)
            or proof["annual_sha256"]!=annual["source_sha256"] or proof["interim_sha256"]!=interim["source_sha256"]
            or proof["share_sha256"]!=share["source_sha256"] or proof["price_date"]!=price["price_date"]
            or proof["price_date"]!=checkpoints["reference_date"]
            or not all(x.get("isin")==review["isin"] for x in (annual,interim,share,price))):return None
        # The fiscal full-conversion starting basis may contain separately
        # reviewed options and convertibles. Its audited outstanding and
        # parent option components must match the annual source, not EPS.
        note=annual.get("audited_share_observation")
        fiscal=v.capital_counts(proof["fiscal_capital"]);quarter=v.capital_counts(share["share_capital"])
        if fiscal is None or quarter is None or not audited_capital.agrees_with_annual(note,annual):return None
        if fiscal["outstanding_shares"]!=note["fiscal_close_outstanding_shares"] or fiscal["esop_shares"]!=note["disclosed_parent_options"]:return None
        start=date.fromisoformat(annual["period"]);middle=date.fromisoformat(share["period"]);end=date.fromisoformat(price["price_date"])
        if not start<=middle<=end:return None
        moves=proof["fiscal_movements"]
        if (moves[-1]["after"] if moves else fiscal)!=quarter:return None
        anchor={"isin":review["isin"],"source_sha256":annual["source_sha256"]}
        fiscal_review={**review,"share_actions":[],"reviewed_current_diluted_shares":quarter["fully_diluted_shares"],
            "_verified_capital_bridge":{"schema":v.CAPITAL_BRIDGE_VERSION,"isin":review["isin"],
                "share_sha256":annual["source_sha256"],"through":middle.isoformat(),
                "complete_reviewed":True,"no_movements_confirmed":not moves,"movements":moves}}
        if v.signed_capital_basis(fiscal_review,anchor,price,events,fiscal,start,middle)!=quarter["fully_diluted_shares"]:return None
        # Require the already authenticated current-quarter-to-price-date
        # movement chain; a legacy multiplier-only basis is insufficient.
        if not review.get("_verified_capital_bridge"):return None
        shares=v.share_basis(review,share,price,events)
        if shares is None:return None
        worksheet=cash.reconcile(annual,interim,checkpoints)
        if not worksheet or worksheet["missing_components"]:return None
        if any(x!="INTERIM_DEBT_CHANGE_REQUIRES_MOVEMENT_REVIEW" for x in worksheet["review_findings"]):return None
        # Decompose the reported fiscal-to-interim debt residual using
        # explicitly sourced noncash changes. Do not infer the residual.
        adjustments=proof["interim_noncash_debt"];total=Decimal(0);seen=set()
        for item in adjustments:
            if set(item)!={"date","kind","debt_change_cr","source"} or item["kind"] not in ("LEASE_RECOGNITION","FX","ACQUISITION","DISPOSAL","RECLASSIFICATION","OTHER_REVIEWED_NONCASH"):return None
            d=date.fromisoformat(item["date"]);amount=cash.number(item["debt_change_cr"])
            identity=(item["date"],item["kind"],item["source"]["sha256"])
            if not start<d<=date.fromisoformat(interim["period"]) or amount is None or amount==0 or identity in seen:return None
            total+=amount;seen.add(identity)
        residual=cash.number(worksheet.get("unexplained_debt_change_cr"))
        if residual is None or not cash.near(total,residual):return None
        # Every tail movement is matched exactly to the independently
        # reviewed reference balance record and backed by a retained file.
        tail=proof["reference_movements"]
        if any(set(x)!={"date","cash_change_cr","debt_change_cr","source"} for x in tail):return None
        projected=[{k:x[k] for k in ("date","cash_change_cr","debt_change_cr")} for x in tail]
        if projected!=review["reference_balance_bridge"]["movements"]:return None
        balances=v.reviewed_reference_balances(review,checkpoints)
        if balances is None:return None
        result={"methodology":VERSION,"status":"DOCUMENT_BOUND_PRICE_DATE_RECONCILED","isin":review["isin"],
            "price_date":end.isoformat(),"source_hashes":[annual["source_sha256"],share["source_sha256"],interim["source_sha256"]],
            "movement_document_hashes":sorted(set(docs.values())),"signed_issuer_review_sha256":review["_signed_issuer_review_sha256"],
            "fully_diluted_shares":shares,**balances,"interim_noncash_debt_change_cr":float(total),
            "qualified":False,"notice":NOTICE}
        result["reconciliation_sha256"]=sha256(json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return result
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return None
