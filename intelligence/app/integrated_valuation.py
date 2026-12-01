"""Source-bound automatic FCFF/FCFE calculations from reviewed basis + cached filings.

No network, no inferred absence of actions, no synthetic prices or assumptions.
The operator attests supplementary accounting and capital-basis evidence.
Every observed publisher input remains bound to its original source hash.
"""
from datetime import date,datetime,timedelta
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
import json,re
from . import independent_valuation as iv, nse_financial_filings as filings, nse_pledge_filings as pledge, company_venues, audited_capital
from .replay_evidence import exact_isin
from zoneinfo import ZoneInfo

PATH=iv.PATH.with_name("valuation-basis.json")
VERSION="RECONCILED-VALUATION-1"
CAPEX=("ppe_purchases_cr","investment_property_purchases_cr","intangible_purchases_cr","intangible_development_purchases_cr","biological_asset_purchases_cr","other_long_term_asset_purchases_cr")
DEBT=("debt_security_proceeds_cr","borrowing_proceeds_cr","borrowing_repayments_cr","lease_payments_cr")
TOTALS=("investing_cash_cr","financing_cash_cr","fx_cash_effect_cr","cash_open_cr","cash_close_cr","cash_movement_cr")
def blocked(reason):return {"status":"AWAITING_EVIDENCE","reason":reason,"qualified":False}
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def amount(v):return iv.num(v,-1e12,1e12)
def near(a,b):return abs(a-b)<=.020001 # displayed 2-lakh rounding tolerance
def obj(v):return v if isinstance(v,dict) else {}

def reviews(path=PATH):
    if not iv.permitted():return {}
    try:
        root=json.loads(iv.bounded_read(path,iv.MAX_BYTES))
        if root.get("schema")!=VERSION or root.get("authorization_attested") is not True:return {}
        rows=root["companies"]
        if not isinstance(rows,list) or len(rows)>200:return {}
        result={};duplicates=set();size=0
        for e in rows:
            if not isinstance(e,dict) or not exact_isin(e.get("isin")) or e.get("operator_reviewed") is not True:continue
            isin=e["isin"]
            if isin in result:duplicates.add(isin);continue
            src=obj(e.get("basis_document"));name=src.get("file");h=src.get("sha256")
            if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",name) or ".." in name or not digest(h):continue
            try:
                remaining=iv.MAX_TOTAL_DOCUMENT_BYTES-size
                if remaining<=0:return {}
                raw=iv.bounded_read(path.parent/name,min(iv.MAX_DOC,remaining));size+=len(raw)
                if sha256(raw).hexdigest()!=h:continue
            except (ValueError,OSError):continue
            result[isin]=e
        return {i:e for i,e in result.items() if i not in duplicates}
    except (ValueError,TypeError,OSError,KeyError,AttributeError):return {}

def share_basis(review,share,price,events):
    cap=obj(share.get("share_capital"))
    try:
        if cap.get("status")!="REPORTED_FULL_CONVERSION_CAPITAL" or share.get("source_sha256")!=review["share_sha256"] or not digest(share["source_sha256"]):return None
        start=date.fromisoformat(share["period"]);end=date.fromisoformat(price["price_date"])
        if not 0<=(end-start).days<=150 or review.get("share_basis_through")!=end.isoformat() or review.get("share_basis_complete_reviewed") is not True:return None
        fields=("outstanding_shares","fully_paid_shares","partly_paid_shares","depositary_receipt_shares","convertible_shares","warrant_shares","esop_shares","fully_diluted_shares")
        if any(type(cap.get(k)) is not int or not 0<=cap[k]<=10**15 for k in fields):return None
        if cap["outstanding_shares"]<=0 or cap["partly_paid_shares"] or cap["depositary_receipt_shares"] or cap["fully_paid_shares"]!=cap["outstanding_shares"]:return None
        if cap["fully_diluted_shares"]!=cap["outstanding_shares"]+sum(cap[k] for k in ("convertible_shares","warrant_shares","esop_shares")):return None
        # Potential conversion proceeds/debt treatment cannot be inferred.
        if cap["fully_diluted_shares"]!=cap["outstanding_shares"] and review.get("dilution_financing_reviewed") is not True:return None
        actions=review["share_actions"]
        if not isinstance(actions,list) or len(actions)>32 or not isinstance(events,list) or len(events)>100:return None
        factor=Fraction(1);seen=set();days=set()
        for action in actions:
            day=date.fromisoformat(action["date"]);kind=action["action_type"];key=(action["date"],kind)
            n,d=action["post_shares"],action["pre_shares"]
            if not start<day<=end or kind not in ("SPLIT","BONUS") or key in seen or day in days or type(n) is not int or type(d) is not int or not 1<=n<=1000 or not 1<=d<=1000:return None
            ratio=Fraction(n,d)
            if ratio==1 or kind=="BONUS" and ratio<=1:return None
            factor*=ratio;seen.add(key);days.add(day)
        for event in events:
            day=date.fromisoformat(event["date"]);kind=event["action_type"]
            if start<day<=end and kind!="DIVIDEND" and (event["date"],kind) not in seen:return None
        adjusted=cap["fully_diluted_shares"]*factor
        if adjusted.denominator!=1 or not 0<adjusted<=10**15 or review.get("reviewed_current_diluted_shares")!=adjusted.numerator:return None
        return adjusted.numerator
    except (ValueError,TypeError,KeyError,AttributeError,ZeroDivisionError,OverflowError):return None

def cash_basis(review,annual):
    cash=obj(annual.get("cash_flow_ytd"));values=obj(cash.get("reported_components_cr"))
    if cash.get("period_basis")!="FULL_FISCAL_YEAR" or cash.get("component_sign_basis")!="AS_REPORTED":return None
    if not all(amount(values.get(k)) for k in (*CAPEX,*DEBT,*TOTALS,"goodwill_purchases_cr","depreciation_amortisation_cr")) or not amount(cash.get("operating_cash_flow_cr")):return None
    cfo=cash["operating_cash_flow_cr"]
    if not near(cfo+values["investing_cash_cr"]+values["financing_cash_cr"]+values["fx_cash_effect_cr"],values["cash_movement_cr"]) or not near(values["cash_close_cr"]-values["cash_open_cr"],values["cash_movement_cr"]):return None
    if min(values["cash_open_cr"],values["cash_close_cr"],values["depreciation_amortisation_cr"])<0:return None
    # Gross capital expenditures only. Acquisitions/goodwill and investing
    # cash-flow aggregate are not substituted for explicit capital purchases.
    sign=review.get("outflow_sign")
    if sign not in ("POSITIVE_MAGNITUDE","NEGATIVE_CASH_FLOW") or values["goodwill_purchases_cr"]!=0:return None
    s=1 if sign=="POSITIVE_MAGNITUDE" else -1
    if any(s*values[k]<0 for k in (*CAPEX,"borrowing_repayments_cr","lease_payments_cr")) or min(values[k] for k in DEBT[:2])<0:return None
    capex=sum(s*values[k] for k in CAPEX)
    net=values[DEBT[0]]+values[DEBT[1]]-s*(values[DEBT[2]]+values[DEBT[3]])
    debt=dict(obj(review.get("debt_bridge")))
    if debt.get("closing_debt_basis")=="REPORTED_BORROWINGS_PLUS_LEASES":
        sheet=obj(annual.get("annual_balance_sheet"))
        reported=sheet.get("borrowings_plus_leases_cr")
        if (sheet.get("period")!=annual.get("period") or sheet.get("units")!="INR_CRORE"
                or sheet.get("basis")!=debt["closing_debt_basis"] or not amount(reported) or reported<0):return None
        if "closing_debt_cr" in debt and (not amount(debt["closing_debt_cr"]) or not near(debt["closing_debt_cr"],reported)):return None
        debt["closing_debt_cr"]=reported
    required=("opening_debt_cr","closing_debt_cr","noncash_debt_change_cr","reference_debt_cr","reference_cash_cr","interest_outside_cfo_cr")
    if not all(amount(debt.get(k)) for k in required) or any(debt[k]<0 for k in required if k!="noncash_debt_change_cr"):return None
    if review.get("debt_cashflow_scope_reviewed") is not True or not near(debt["opening_debt_cr"]+net+debt["noncash_debt_change_cr"],debt["closing_debt_cr"]):return None
    # Interest classified as financing is removed from operating cash for FCFE.
    return {"capex_cr":capex,"net_borrowing_cr":net,"operating_cash_cr":cfo-debt["interest_outside_cfo_cr"],
        "depreciation_cr":values["depreciation_amortisation_cr"],"net_debt_cr":debt["reference_debt_cr"]-debt["reference_cash_cr"]}

def calculate(review,annual,share,price,events,today):
    if not review:return blocked("REVIEWED_SOURCE_BASIS_REQUIRED")
    if not price:return blocked("CURRENT_RAW_PRICE_REQUIRED")
    try:
        isin=review["isin"];period=date.fromisoformat(annual["period"]);ref=date.fromisoformat(price["price_date"])
        if not exact_isin(isin) or review.get("operator_reviewed") is not True or review.get("sector_type")!="NON_FINANCIAL" or not digest(obj(review.get("basis_document")).get("sha256")) or not all(v.get("isin")==isin for v in (annual,share,price)):return blocked("SCENARIO_INPUTS_INCOMPLETE")
        if not filings.annual_document_valid(annual,isin,period,annual["source_url"],today) or annual.get("source_sha256")!=review.get("annual_sha256"):return blocked("ANNUAL_FILING_REQUIRED")
        if annual.get("audit_opinion") in ("QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"):return blocked("ANNUAL_FILING_REQUIRED")
        if share.get("status")!="REPORTED_QUARTERLY_AGGREGATE" or not pledge.archive_url(share.get("source_url")) or not obj(share.get("share_capital")):return blocked("EXACT_SHARE_FILING_REQUIRED")
        if not 0<=(today-ref).days<=5 or price.get("status") not in ("PROVIDER_VALIDATED_RAW_CLOSE","OFFICIAL_NSE_FINAL_CLOSE") or price.get("qualified") is not False:return blocked("CURRENT_RAW_PRICE_REQUIRED")
        if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE" and (price.get("source")!="NSE_UDIFF_FINAL" or price.get("exchange")!="NSE" or not digest(price.get("source_sha256"))):return blocked("CURRENT_RAW_PRICE_REQUIRED")
        hashes=[annual["source_sha256"],share["source_sha256"],review["basis_document"]["sha256"]]
        if not all(digest(h) for h in hashes) or len(set(hashes))!=3:return blocked("REVIEWED_SOURCE_BASIS_REQUIRED")
        note=obj(annual.get("audited_share_observation"))
        if note.get("period")==share["period"] and audited_capital.agrees_with_annual(note,annual):
            cap=share["share_capital"]
            if (cap.get("outstanding_shares")!=note.get("fiscal_close_outstanding_shares")
                    or cap.get("esop_shares")!=note.get("disclosed_parent_options")):
                return blocked("CONFLICTING_DILUTED_SHARE_EVIDENCE")
        shares=share_basis(review,share,price,events)
        if shares is None:return blocked("SHARE_ACTION_RECONCILIATION_REQUIRED")
        if review.get("reference_balance_date")!=ref.isoformat() or review.get("financial_basis_reviewed") is not True:return blocked("CASH_DEBT_RECONCILIATION_REQUIRED")
        cash=cash_basis(review,annual)
        if cash is None:return blocked("CASH_DEBT_RECONCILIATION_REQUIRED")
        date_review=date.fromisoformat(review["review_date"])
        if not ref<=date_review<=today or (today-date_review).days>30:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
        common={"isin":isin,"operator_reviewed":True,"scope":"CONSOLIDATED_INR_CRORE","sector_type":"NON_FINANCIAL",
            "fiscal_period_end":period.isoformat(),"review_date":date_review.isoformat(),"price_date":ref.isoformat(),
            "price_basis":"ACTUAL_UNADJUSTED_INR","same_share_basis":True,"price_inr":price["price_inr"],"diluted_shares_cr":shares/1e7,**cash}
        extra=obj(review.get("fcff_inputs"))
        if not all(amount(extra.get(k)) for k in ("ebit_cr","working_capital_increase_cr","tax_rate_percent")) or not 0<=extra["tax_rate_percent"]<=50:return blocked("SCENARIO_INPUTS_INCOMPLETE")
        scenarios=obj(review.get("scenarios"))
        models={}
        for model in ("FCFF","FCFE"):
            inputs={**common,"model":model,"scenarios":scenarios.get(model)}
            if model=="FCFF":inputs.update({k:extra[k] for k in ("ebit_cr","working_capital_increase_cr","tax_rate_percent")})
            result=iv.scenario(inputs,today)
            if result is None:return blocked("REVIEWED_ASSUMPTIONS_REQUIRED")
            # Do not attach model EPS from unrelated assumption fields.
            for case in result["scenarios"]:case.pop("conditional_eps",None)
            result["source_hashes"]=hashes
            if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE":
                result["price_source"]="NSE_UDIFF_FINAL"
                result["price_source_sha256"]=price["source_sha256"]
            result["source_basis"]="RECONCILED_ISSUER_AND_REVIEWED_SUPPLEMENT"
            models[model]=result
        return {"methodology":VERSION,"status":"RECONCILED_CONDITIONAL_SCENARIOS","qualified":False,
            "fully_diluted_shares":shares,"share_count_basis":"REVIEWED_FULL_CONVERSION_CAPITAL",
            "annual_period":period.isoformat(),"price_date":ref.isoformat(),"cash_reconciliation":cash,
            **({"price_source":"NSE_UDIFF_FINAL","price_source_sha256":price["source_sha256"]} if price.get("status")=="OFFICIAL_NSE_FINAL_CLOSE" else {}),
            "source_hashes":[annual["source_sha256"],share["source_sha256"],review["basis_document"]["sha256"]],
            "models":models,"notice":"Automatically calculated from issuer filings and explicitly reviewed supplementary accounting, capital basis and model assumptions. Not independently audited or qualified."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return blocked("SCENARIO_INPUTS_INCOMPLETE")

def primary_scenario(result):
    """Use the less optimistic base of both models; never cherry-pick upside."""
    if result.get("status")!="RECONCILED_CONDITIONAL_SCENARIOS" or result.get("qualified") is not False:return None
    try:
        models=result["models"]
        def base(model):
            values=[c["conditional_value_per_share"] for c in model["scenarios"] if c["case"]=="BASE"]
            if len(values)!=1 or not amount(values[0]) or model.get("qualified") is not False:raise ValueError("MODEL")
            return values[0]
        picked=min((models["FCFF"],models["FCFE"]),key=base)
        return {**picked,"selection_basis":"LOWER_OF_RECONCILED_BASE_VALUES"}
    except (ValueError,TypeError,KeyError,AttributeError):return None


def attach(stocks,evidence,snapshot,instant,path=PATH):
    if not iv.permitted():return
    saved=reviews(path);today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    events=snapshot.get("_valuation_action_events")
    for row in stocks:
        isin=row["isin"]
        review=saved.get(isin)
        price=company_venues.valuation_price(snapshot,row,instant)
        candidates=[r for _,r in evidence if r.get("isin")==isin and r.get("as_of")==row["as_of"]]
        def unique(key):
            values=[r[key] for r in candidates if isinstance(r.get(key),dict)]
            return values[0] if values and all(v==values[0] for v in values) else {}
        annual=unique("independent_annual_financial_evidence");share=unique("independent_pledge_evidence")
        # Report all missing dependencies together instead of requiring a
        # new diagnostic/deployment each time the first missing gate clears.
        gaps=[]
        method = annual.get("acquisition_method")
        source_allowed = filings.permitted() and (
            method == filings.ANNUAL_ARCHIVE_METHOD or method == filings.ANNUAL_INDEX_METHOD
            and filings.index_permitted() and annual.get("index_source") == filings.INDEX
            and digest(annual.get("index_sha256")))
        if not source_allowed or annual.get("status") != "REPORTED_ANNUAL_FILING":
            gaps.append("ANNUAL_FILING_REQUIRED")
        if not pledge.permitted() or not share or not obj(share.get("share_capital")):gaps.append("EXACT_SHARE_FILING_REQUIRED")
        if not price:gaps.append("CURRENT_RAW_PRICE_REQUIRED")
        if not review:gaps.append("REVIEWED_SOURCE_BASIS_REQUIRED")
        if gaps:
            row["automated_valuation"]={**blocked(gaps[0]),"missing_dependencies":gaps}
            continue
        try:
            for source,age in ((annual,30),(share,7)):
                stamp=datetime.fromisoformat(source["retrieved_at"])
                if stamp.tzinfo is None or not instant-timedelta(days=age)<=stamp<=instant:raise ValueError("STALE")
        except (ValueError,TypeError,KeyError):
            row["automated_valuation"]=blocked("SCENARIO_INPUTS_INCOMPLETE");continue
        if not isinstance(events,dict):
            row["automated_valuation"]=blocked("SHARE_ACTION_RECONCILIATION_REQUIRED");continue
        result=calculate(review,annual,share,price,events.get(isin,[]),today)
        row["automated_valuation"]=result
        primary=primary_scenario(result)
        if primary is not None:
            # Do not overwrite an independently supplied reviewed valuation.
            # Keep the more conservative base when both are available.
            previous=row.get("valuation_scenario")
            if previous is not None:
                old=[c.get("conditional_value_per_share") for c in previous.get("scenarios",[]) if c.get("case")=="BASE"]
                new=[c["conditional_value_per_share"] for c in primary["scenarios"] if c["case"]=="BASE"]
                if len(old)!=1 or not amount(old[0]) or abs(previous.get("price_inr",0)-primary["price_inr"])>.0051:
                    row.pop("valuation_scenario",None)
                    row["valuation_reference_status"]="CONFLICTING_REVIEWED_PRICE"
                    continue
                if old[0]<=new[0]:continue
            row["valuation_scenario"]=primary
