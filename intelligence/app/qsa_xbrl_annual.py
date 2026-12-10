"""Opt-in annual XBRL fact normalization, bound to an exact authorized receipt.
A signed review resolves taxonomy, audited scope and context semantics; never
turn arbitrary concept names or matching units into accounting claims.
"""
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
from pathlib import Path
import json,re
from . import structured_filing, nse_financial_filings as filings
from .independent_valuation import bounded_read
from .reviewed_valuation_assumptions import verify_envelope,_unique

VERSION="ATLAS-QSA-XBRL-ANNUAL-1"
DURATION={"REVENUE","TOTAL_INCOME","NET_PROFIT","OWNERS_PROFIT","OPERATING_CASH_FLOW"}
INSTANT={"TOTAL_ASSETS","TOTAL_LIABILITIES","TOTAL_EQUITY","BORROWINGS_PLUS_LEASES","CASH_EQUIVALENTS","PARENT_EQUITY"}
REQUIRED={"REVENUE","NET_PROFIT","TOTAL_ASSETS","TOTAL_LIABILITIES","TOTAL_EQUITY"}
def normalize(receipt,review,today):
    try:
        if not isinstance(review,dict) or set(review)!={"schema","isin","publisher","source_sha256","period","reviewed_on","expires_on","scope","audit_status","audit_opinion","mappings"}:return None
        if review["schema"]!=VERSION or receipt["objective"]!="ANNUAL_AUDITED" or receipt["status"]!="DOCUMENT_RECEIPT_ONLY" or receipt.get("qualified") is not False or receipt["publisher"] not in ("NSE","BSE"):return None
        if (review["isin"],review["publisher"],review["source_sha256"])!=(receipt["identity"],receipt["publisher"],receipt["sha256"]):return None
        if review["scope"]!="CONSOLIDATED" or review["audit_status"]!="Audited" or review["audit_opinion"] not in ("UNMODIFIED_OPINION","QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION"):return None
        period=date.fromisoformat(review["period"]);start=date(period.year-1,4,1)
        reviewed=date.fromisoformat(review["reviewed_on"]);expires=date.fromisoformat(review["expires_on"])
        if not filings.annual_period(period,today) or not period<=reviewed<=today<=expires<=reviewed+timedelta(days=90):return None
        inventory=receipt["structured_filing_lead"]
        if inventory["methodology"]!=structured_filing.VERSION or inventory["isin"]!=review["isin"] or inventory["qualified"] is not False or inventory.get("entity_selector") is not None:return None
        mapping=review["mappings"]
        if not isinstance(mapping,dict) or not REQUIRED<=set(mapping)<=DURATION|INSTANT:return None
        facts={};used=set()
        for field,selector in mapping.items():
            if not isinstance(selector,dict) or set(selector)!={"namespace","concept","context_id","unit_id"} or any(not isinstance(v,str) for v in selector.values()):return None
            key=tuple(selector[k] for k in ("namespace","concept","context_id","unit_id"))
            if key in used:return None
            used.add(key)
            candidates=[f for f in inventory["concept_candidates"] if all(f.get(k)==v for k,v in selector.items())]
            if len(candidates)!=1:return None
            fact=candidates[0];expected={"start":start.isoformat() if field in DURATION else None,"end":period.isoformat(),"dimensional_context":False}
            if fact["period"]!=expected or fact.get("unit_candidate")!="INR_CRORE":return None
            value=Decimal(fact["normalized_lexical_value"])
            if not value.is_finite() or abs(value)>Decimal("1000000000000"):return None
            if field in {"TOTAL_ASSETS","TOTAL_LIABILITIES","BORROWINGS_PLUS_LEASES","CASH_EQUIVALENTS"} and value<0:return None
            facts[field]=value
        if abs(facts["TOTAL_ASSETS"]-facts["TOTAL_LIABILITIES"]-facts["TOTAL_EQUITY"])>Decimal(".02"):return None
        return {"isin":review["isin"],"period":review["period"],"source_sha256":receipt["sha256"],"source_url":receipt["url"],"audit_opinion":review["audit_opinion"],"facts":{k:float(v) for k,v in facts.items()},"qualified":False,"methodology":VERSION}
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError,InvalidOperation):return None

def read(receipt,today,directory=Path("/app/filing-reports")):
    try:
        digest=receipt["sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}",digest):return None
        review=verify_envelope(json.loads(bounded_read(directory/f"qsa-xbrl-{digest}.json",48000),object_pairs_hook=_unique),directory/"valuation-review-public-key.bin")
        return normalize(receipt,review,today)
    except (KeyError,TypeError,ValueError,OSError):return None
