"""Deterministic cross-statement issuer reconciliation, not reviewer attestation.

The caller must first authenticate exact current native annual/interim filing
checkpoints. We rebind all inputs to those dated receipts. A reported debt
residual is NOT an independently observed noncash movement. No missing leaf
is interpreted as zero, and no balance is rolled forward to the quote date.
"""
from datetime import date,timedelta
from decimal import Decimal
from hashlib import sha256
import json,re
from .replay_evidence import exact_isin

VERSION="ISSUER-CASH-RECONCILIATION-1"
NOTICE=("Reported fiscal and interim cash/debt arithmetic only. Cash-equivalent scope and unexplained "
        "debt residual require independent accounting review; no inferred noncash adjustment, "
        "current diluted share basis, price-date balance or investment qualification.")
DEBT=("debt_security_proceeds_cr","borrowing_proceeds_cr","borrowing_repayments_cr","lease_payments_cr")
TOTALS=("investing_cash_cr","financing_cash_cr","fx_cash_effect_cr","cash_open_cr","cash_close_cr","cash_movement_cr")
TOLERANCE=Decimal("0.020001")
def number(v):
    if type(v) not in (int,float):return None
    d=Decimal(str(v))
    return d if d.is_finite() and abs(d)<=Decimal("1e12") else None
def near(a,b):return abs(a-b)<=TOLERANCE
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None

def cash_ledger(filing,basis):
    block=filing.get("cash_flow_ytd")
    if not isinstance(block,dict) or block.get("period_basis")!=basis or block.get("component_sign_basis")!="AS_REPORTED":
        return None
    raw=block.get("reported_components_cr")
    if not isinstance(raw,dict):return None
    values={k:number(raw.get(k)) for k in (*TOTALS,*DEBT)}
    cfo=number(block.get("operating_cash_flow_cr"))
    if cfo is None or any(values[k] is None for k in TOTALS):return None
    v=values
    opening,closing,movement=v["cash_open_cr"],v["cash_close_cr"],v["cash_movement_cr"]
    if min(opening,closing)<0:return None
    totals_ok=near(cfo+v["investing_cash_cr"]+v["financing_cash_cr"]+v["fx_cash_effect_cr"],movement) and near(closing-opening,movement)
    debt=None
    # Keep source sign convention explicit and reject mixed repayment signs.
    if all(v[k] is not None for k in DEBT) and min(v[k] for k in DEBT[:2])>=0:
        a,b=(v[k] for k in DEBT[2:])
        if a>=0 and b>=0 or a<=0 and b<=0:
            debt=v[DEBT[0]]+v[DEBT[1]]-abs(a)-abs(b)
    return {"opening":opening,"closing":closing,"movement":movement,
            "totals_ok":totals_ok,"net_borrowing":debt}

def reconcile(annual,interim,checkpoints):
    try:
        if (checkpoints.get("status")!="RECONCILED_REPORTED_PERIOD_CHECKPOINTS"
            or checkpoints.get("qualified") is not False or checkpoints.get("balance_basis")!="REPORTED_BORROWINGS_PLUS_LEASES"
            or annual.get("status")!="REPORTED_ANNUAL_FILING" or interim.get("status")!="REPORTED_CONSOLIDATED_FILING"
            or checkpoints.get("units")!="INR_CRORE"
            or not exact_isin(annual["isin"]) or annual["isin"]!=interim["isin"]):return None
        fiscal=date.fromisoformat(annual["period"]);quarter=date.fromisoformat(interim["period"])
        reference=date.fromisoformat(checkpoints["reference_date"])
        if not fiscal<quarter<=reference or interim["year_to_date_start"]!=(fiscal+timedelta(days=1)).isoformat():return None
        points=(checkpoints["fiscal_close"],checkpoints["latest_interim"])
        sources=[]
        for filing,point,balance_key in zip((annual,interim),points,("annual_balance_sheet","interim_balance_sheet")):
            block=filing[balance_key]
            if (block["basis"]!=checkpoints["balance_basis"] or block["units"]!="INR_CRORE"
                or block["period"]!=filing["period"]):return None
            for reported_key,point_key in (("cash_equivalents_cr","cash_cr"),("borrowings_plus_leases_cr","debt_cr")):
                reported=number(block[reported_key]);projected=number(point[point_key])
                if reported is None or projected is None or reported!=projected:return None
            if (filing["scope"]!="CONSOLIDATED" or filing["units"]!="INR_CRORE"
                or point["period"]!=filing["period"] or not digest(filing["source_sha256"])
                or point["source_sha256"]!=filing["source_sha256"] or point["source_url"]!=filing["source_url"]
                or point["audit_status"]!=filing["year_to_date_audit_status"]
                or not date.fromisoformat(filing["period"])<=date.fromisoformat(filing["board_approval_date"])<=reference):
                return None
            sources.append({"period":filing["period"],"sha256":filing["source_sha256"]})
        if sources[0]["sha256"]==sources[1]["sha256"]:return None
        fc,ic=(number(p["cash_cr"]) for p in points)
        fd,id_=(number(p["debt_cr"]) for p in points)
        if any(x is None or x<0 for x in (fc,ic,fd,id_)):return None
        result={"methodology":VERSION,"isin":annual["isin"],"sources":sources,
                "fiscal_period":fiscal.isoformat(),"interim_period":quarter.isoformat(),
                "reference_date":reference.isoformat(),"units":"INR_CRORE","qualified":False,
                "reported_cash_change_cr":float(ic-fc),"reported_debt_change_cr":float(id_-fd)}
        missing=[];differences=[]
        for key,filing,basis in (("annual",annual,"FULL_FISCAL_YEAR"),("interim",interim,"PARTIAL_FISCAL_YEAR")):
            ledger=cash_ledger(filing,basis)
            if ledger is None:
                missing.append(key.upper()+"_CASH_FLOW_TOTALS_REQUIRED");continue
            closing=fc if key=="annual" else ic
            pairs={"closing_cash_difference_cr":ledger["closing"]-closing}
            if key=="interim":
                pairs.update(opening_cash_difference_cr=ledger["opening"]-fc,
                             cash_movement_difference_cr=ledger["movement"]-(ic-fc))
            result[key]={"cash_flow_open_cr":float(ledger["opening"]),
                         "cash_flow_close_cr":float(ledger["closing"]),
                         "cash_flow_movement_cr":float(ledger["movement"]),
                         "cash_flow_totals_reconcile":ledger["totals_ok"],
                         **{k:float(v) for k,v in pairs.items()}}
            if not ledger["totals_ok"]:differences.append(key.upper()+"_CASH_FLOW_TOTALS_CONFLICT")
            for name,value in pairs.items():
                if not near(value,Decimal(0)):differences.append(key.upper()+"_"+name.upper())
            if ledger["net_borrowing"] is None:
                missing.append(key.upper()+"_EXPLICIT_NET_BORROWING_REQUIRED")
            else:
                result[key]["reported_net_borrowing_cr"]=float(ledger["net_borrowing"])
                if key=="interim":
                    residual=id_-fd-ledger["net_borrowing"]
                    result["unexplained_debt_change_cr"]=float(residual)
                    if not near(residual,Decimal(0)):differences.append("INTERIM_DEBT_CHANGE_REQUIRES_MOVEMENT_REVIEW")
        result["status"]="REVIEW_REQUIRED" if differences else "PARTIAL_REPORTED_RECONCILIATION" if missing else "REPORTED_PERIOD_ARITHMETIC_MATCHED"
        result["missing_components"]=missing
        result["review_findings"]=differences
        result["notice"]=NOTICE
        result["worksheet_sha256"]=sha256(json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return result
    except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError):return None
