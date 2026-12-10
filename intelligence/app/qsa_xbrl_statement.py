"""Reviewed arbitrary XBRL taxonomy mappings, annual/quarter/YTD and exact units.

No schema download, implicit scope mapping or fact promotion. A current signed
document-specific review selects entity, semantic concepts and exact contexts.
"""
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
from pathlib import Path
import json,re
from . import structured_filing as x,nse_financial_filings as f
from .independent_valuation import bounded_read
from .reviewed_valuation_assumptions import verify_envelope,_unique

VERSION="ATLAS-QSA-XBRL-STATEMENT-2"
MONEY_FLOW={"REVENUE","TOTAL_INCOME","NET_PROFIT","OWNERS_PROFIT","OPERATING_CASH_FLOW","PROFIT_BEFORE_TAX","TOTAL_TAX","CAPITAL_EXPENDITURE","INTEREST_EXPENSE"}
MONEY_STOCK={"TOTAL_ASSETS","TOTAL_LIABILITIES","TOTAL_EQUITY","BORROWINGS_PLUS_LEASES","CASH_EQUIVALENTS","PARENT_EQUITY","CURRENT_ASSETS","CURRENT_LIABILITIES"}
PER_SHARE={"BASIC_EPS","DILUTED_EPS"}
FLOW_SHARES={"WEIGHTED_AVERAGE_BASIC_SHARES","WEIGHTED_AVERAGE_DILUTED_SHARES"}
STOCK_SHARES={"OUTSTANDING_SHARES"}
FIELDS=MONEY_FLOW|MONEY_STOCK|PER_SHARE|FLOW_SHARES|STOCK_SHARES
KEYS={"schema","isin","publisher","source_sha256","period","published_on","reviewed_on","expires_on","scope","audit_status","audit_opinion","period_basis","entity","scope_dimensions","mappings"}

def unit(field):
    return "INR_PER_SHARE" if field in PER_SHARE else "SHARES" if field in FLOW_SHARES|STOCK_SHARES else "INR_CRORE"

def review_for(receipt,today,directory=Path("/app/filing-reports")):
    try:
        digest=receipt["sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}",digest):return None
        body=verify_envelope(json.loads(bounded_read(directory/f"qsa-xbrl-v2-{digest}.json",64000),object_pairs_hook=_unique),directory/"valuation-review-public-key.bin")
        return body if valid(receipt,body,today) else None
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return None

def valid(receipt,body,today):
    try:
        if not isinstance(body,dict) or set(body)!=KEYS or body["schema"]!=VERSION or receipt["status"]!="DOCUMENT_RECEIPT_ONLY" or receipt.get("qualified") is not False:return False
        if (body["isin"],body["publisher"],body["source_sha256"])!=(receipt["identity"],receipt["publisher"],receipt["sha256"]) or body["publisher"] not in ("NSE","BSE") or body["scope"]!="CONSOLIDATED":return False
        period,published,reviewed,expires=(date.fromisoformat(body[k]) for k in ("period","published_on","reviewed_on","expires_on"))
        if not period<=published<=reviewed<=today<=expires<=reviewed+timedelta(days=90):return False
        basis=body["period_basis"]
        if basis=="ANNUAL":
            if receipt["objective"]!="ANNUAL_AUDITED" or not f.annual_period(period,today) or body["audit_status"]!="Audited":return False
        elif basis in ("QUARTER","YTD"):
            if receipt["objective"]!="QUARTERLY_FILING" or not f.fresh_period(period,today) or body["audit_status"] not in ("Audited","Unaudited"):return False
        else:return False
        if body["audit_opinion"] not in ("UNMODIFIED_OPINION","QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","NOT_ESTABLISHED"):return False
        if body["audit_status"]=="Audited" and body["audit_opinion"]=="NOT_ESTABLISHED":return False
        entity=body["entity"]
        if not isinstance(entity,dict) or set(entity)!={"scheme","value"} or not all(isinstance(v,str) and 0<len(v)<=180 for v in entity.values()):return False
        dims=body["scope_dimensions"]
        if not isinstance(dims,list) or len(dims)>12:return False
        if any(not isinstance(v,list) or len(v)!=2 or any(not isinstance(p,list) or len(p)!=2 or not all(isinstance(z,str) and 0<len(z)<=300 for z in p) for p in v) for v in dims):return False
        if dims!=sorted(dims) or len({tuple(v[0]) for v in dims})!=len(dims):return False
        mapping=body["mappings"]
        required={"REVENUE","NET_PROFIT"}|({"TOTAL_ASSETS","TOTAL_LIABILITIES","TOTAL_EQUITY"} if basis=="ANNUAL" else set())
        return isinstance(mapping,dict) and required<=set(mapping)<=FIELDS and all(isinstance(v,dict) and set(v)=={"namespace","concept","context_id","unit_id"} and all(isinstance(z,str) and 0<len(z)<=300 for z in v.values()) for v in mapping.values()) and len({tuple(v[k] for k in ("namespace","concept","context_id","unit_id")) for v in mapping.values()})==len(mapping)
    except (KeyError,TypeError,ValueError,AttributeError):return False

def normalize(receipt,body,today):
    if not valid(receipt,body,today):return None
    try:
        inventory=receipt["structured_filing_lead"]
        if inventory["methodology"]!=x.VERSION or inventory["isin"]!=body["isin"] or inventory["qualified"] is not False or inventory.get("entity_selector")!=body["entity"]:return None
        end=date.fromisoformat(body["period"]);basis=body["period_basis"]
        fiscal=date(end.year-(end.month<4),4,1)
        start=date(end.year,end.month-2,1) if basis=="QUARTER" else fiscal
        facts={};units={}
        for k,selector in body["mappings"].items():
            matches=[row for row in inventory["concept_candidates"] if all(row.get(key)==value for key,value in selector.items())]
            if len(matches)!=1:return None
            row=matches[0];instant=k in MONEY_STOCK|STOCK_SHARES
            if row["period"]!={"start":None if instant else start.isoformat(),"end":end.isoformat(),"dimensional_context":bool(body["scope_dimensions"])} or row.get("context_dimensions")!=body["scope_dimensions"] or row.get("unit_candidate")!=unit(k):return None
            value=Decimal(row["normalized_lexical_value"])
            if not value.is_finite() or abs(value)>Decimal("1e15"):return None
            if k in FLOW_SHARES|STOCK_SHARES and (value<=0 or value!=value.to_integral_value()):return None
            if k in {"TOTAL_ASSETS","TOTAL_LIABILITIES","CURRENT_ASSETS","CURRENT_LIABILITIES","BORROWINGS_PLUS_LEASES","CASH_EQUIVALENTS"} and value<0:return None
            facts[k]=value;units[k]=unit(k)
        balance={"TOTAL_ASSETS","TOTAL_LIABILITIES","TOTAL_EQUITY"}
        if balance<=facts.keys() and abs(facts["TOTAL_ASSETS"]-facts["TOTAL_LIABILITIES"]-facts["TOTAL_EQUITY"])>Decimal(".02"):return None
        return {"methodology":VERSION,"isin":body["isin"],"period":body["period"],"period_basis":basis,"published_on":body["published_on"],"audit_status":body["audit_status"],"audit_opinion":body["audit_opinion"],"source_sha256":receipt["sha256"],"source_url":receipt["url"],"facts":{k:float(v) for k,v in facts.items()},"units":units,"qualified":False}
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError,InvalidOperation):return None

def capture(raw,receipt,today):
    body=review_for(receipt,today)
    if body:
        return x.inventory(raw,receipt["identity"],today,entity=body["entity"],selectors=body["mappings"].values())
    return x.inventory(raw,receipt["identity"],today)

def read(receipt,today):
    return normalize(receipt,review_for(receipt,today),today)

def quarterly(structured,native):
    # Keep quarterly and cumulative duration distinct, never compare with FY.
    groups={}
    for row in structured:
        if row.get("period_basis") not in ("QUARTER","YTD"):continue
        groups.setdefault((row["period"],row["period_basis"]),[]).append(row)
    result=[]
    for (period,basis),rows in sorted(groups.items()):
        observations=[];conflicts=set()
        for row in rows:
            observations.append({"sha256":row["source_sha256"],"url":row["source_url"],"facts":row["facts"],"units":row["units"]})
        for row in native:
            if row.get("period")!=period or row.get("scope")!="CONSOLIDATED" or row.get("units")!="INR_CRORE":continue
            values=row.get("quarter" if basis=="QUARTER" else "year_to_date",{})
            facts={k:values[v] for k,v in (("REVENUE","revenue"),("TOTAL_INCOME","total_income"),("NET_PROFIT","net_profit"),("OWNERS_PROFIT","owners_profit"),("PROFIT_BEFORE_TAX","profit_before_tax"),("TOTAL_TAX","total_tax")) if type(values.get(v)) in (int,float)}
            if facts:observations.append({"sha256":row.get("source_sha256"),"url":row.get("source_url"),"facts":facts,"units":{k:"INR_CRORE" for k in facts}})
        for i,a in enumerate(observations):
            for b in observations[i+1:]:
                for k in a["facts"].keys()&b["facts"].keys():
                    tolerance=0 if a["units"][k]=="SHARES" else .000001 if a["units"][k]=="INR_PER_SHARE" else .020001
                    if a["units"][k]!=b["units"][k] or abs(a["facts"][k]-b["facts"][k])>tolerance:conflicts.add(k)
        result.append({"period":period,"period_basis":basis,"status":"CONFLICT_REVIEW" if conflicts else "REVIEWED_STATEMENT_OBSERVATIONS","conflicting_metrics":sorted(conflicts),"observations":observations,"qualified":False})
    return result
