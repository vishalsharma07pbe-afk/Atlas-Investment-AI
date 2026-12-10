"""Explicit research factor checklist; never a qualified investment score.

Reference five-domain allocation, native evidence gates. Missing fields do not
earn points and no partial-domain score is normalized to a full score.
"""
from math import isfinite
from statistics import mean,variance
from datetime import date
import re
from .replay_evidence import exact_isin

VERSION="ATLAS-QSA-FACTOR-REVIEW-1"
NOTICE="Descriptive fixed research criteria, not validated weights, probabilities or a recommendation. Undated ratios, provider-reported financials and ownership are not independently verified valuation or trade evidence."

def num(value):
    return type(value) in (float,int) and isfinite(value) and abs(value)<=1e12

def obj(v):return v if isinstance(v,dict) else {}
def rows(v):return v if isinstance(v,list) else []

def one(values,key,match):
    matches=[r for r in rows(values) if isinstance(r,dict) and r.get(key)==match]
    return matches[0] if len(matches)==1 else {}

def annual(report,key):
    row=one(obj(report.get("financial_trends")).get("items"),"metric",key)
    period=row.get("latest_period");prior=row.get("previous_period")
    if (row.get("period_basis")!="DECLARED_ANNUAL_MONTH_END" or row.get("statement_type")!="consolidated"
        or row.get("latest_period_may_be_stale") is not False or str(row.get("unit","")).casefold().strip() not in ("crore","inr crore")
        or not all(isinstance(p,str) and re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])",p) for p in (prior,period))
        or int(period[:4])-int(prior[:4])!=1 or period[5:]!=prior[5:] or not all(num(row.get(k)) for k in ("latest_value","previous_value"))):return {}
    return row

def _test(code,value,condition,basis):
    return {"criterion":code,"status":"MISSING" if value is None else "MET" if condition else "NOT_MET","observed":value,"basis":basis}

def _domain(name,weight,criteria):
    count=sum(r["status"]!="MISSING" for r in criteria)
    points=round(weight*sum(r["status"]=="MET" for r in criteria)/len(criteria),4) if count==len(criteria) else None
    return {"domain":name,"weight":weight,"observed_criteria":count,"required_criteria":len(criteria),"points":points,"criteria":criteria}

def _ratio(report,key):
    row=one(obj(report.get("fundamental_quality")).get("sector_comparisons"),"metric",key)
    return row if row.get("observation_period")=="UNVERIFIED" and all(num(row.get(k)) for k in ("company","sector")) else {}

def _owner(report,key):
    ownership=obj(report.get("ownership_research"))
    if ownership.get("status")!="COMPARABLE_QUARTERS":return None
    row=one(ownership.get("categories"),"category",key)
    value=row.get("change_pp")
    return value if num(value) and -100<=value<=100 else None

def _growth_research(report):
    """Empirical normal-normal shrinkage of reported annual revenue growth.

    Same-industry one-year peer distribution is a conditional prior, not a
    market-wide or independently validated prior. No hardcoded sector growth.
    """
    rev=annual(report,"REVENUE")
    cohort=obj(report.get("industry_sample"))
    metric=one(cohort.get("metrics"),"metric","REVENUE_GROWTH")
    points=rows(rev.get("annual_observations"))
    unavailable={"status":"INSUFFICIENT_MATCHED_GROWTH_EVIDENCE","qualified":False}
    if not rev or cohort.get("status")!="CACHED_INDUSTRY_COMPARISON" or not cohort.get("classification_verified") or metric.get("period")!=rev.get("previous_period","")+" / "+rev.get("latest_period","") or metric.get("unit")!="PERCENT" or not 4<=len(points)<=5:return unavailable
    values=[];periods=[]
    for p in points:
        if not isinstance(p,dict) or not num(p.get("value")) or p["value"]<=0 or not isinstance(p.get("period"),str) or not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])",p["period"]):return unavailable
        values.append(p["value"]);periods.append(p["period"])
    if periods[-2:]!=[rev["previous_period"],rev["latest_period"]] or values[-2:]!=[rev["previous_value"],rev["latest_value"]] or any(int(b[:4])-int(a[:4])!=1 or b[5:]!=a[5:] for a,b in zip(periods,periods[1:])):return unavailable
    company=[100*(b/a-1) for a,b in zip(values,values[1:])]
    peers=rows(metric.get("peers"));ids=set();prior=[]
    for p in peers:
        if not isinstance(p,dict) or not exact_isin(p.get("isin")) or p["isin"]==report.get("isin") or p["isin"] in ids or not num(p.get("value")):return unavailable
        ids.add(p["isin"]);prior.append(p["value"])
    if not 5<=len(prior)<=10 or any(not -90<=v<=200 for v in company+prior):return unavailable
    sample_var=variance(company)/len(company);prior_var=variance(prior)
    if not sample_var>0 or not prior_var>0:return unavailable
    weight=prior_var/(prior_var+sample_var)
    return {"status":"CONDITIONAL_EMPIRICAL_SHRINKAGE","qualified":False,"company_growth_observations":len(company),
        "peer_count":len(prior),"company_mean_percent":round(mean(company),4),"peer_mean_percent":round(mean(prior),4),
        "company_weight":round(weight,6),"conditional_growth_percent":round(weight*mean(company)+(1-weight)*mean(prior),4),
        "notice":"Reported historical annual growth and a bounded same-industry one-year sample. Conditional normal-normal shrinkage illustration only; not a calibrated earnings or revenue forecast."}

def summarize(report,pledge,observations,today):
    report=obj(report);pledge=obj(pledge)
    profit=annual(report,"NET_PROFIT");revenue=annual(report,"REVENUE");cash=annual(report,"OPERATING_CASH_FLOW")
    assets=annual(report,"TOTAL_ASSETS");liab=annual(report,"TOTAL_LIABILITIES")
    comparable=bool(assets and liab and assets["latest_period"]==liab["latest_period"] and assets["latest_value"]>0 and liab["latest_value"]>=0)
    equity=assets["latest_value"]-liab["latest_value"] if comparable else None
    # Total liabilities may include equity in a provider presentation.
    # Preserve the numerical difference, not an equity or solvency inference.
    # Leverage and current-ratio thresholds are sector-specific, so no universal
    # debt-equity or Altman rejection is inferred from them.
    period=profit.get("latest_period")
    pc=profit.get("latest_value");oc=cash.get("latest_value") if cash and cash.get("latest_period")==period else None
    conv=oc/pc if pc is not None and pc>0 and oc is not None and num(oc/pc) else None
    growth=revenue.get("change_percent") if num(revenue.get("change_percent")) else None
    pchange=profit.get("change_percent") if num(profit.get("change_percent")) else None
    pe=_ratio(report,"PE");pb=_ratio(report,"PB")
    # Undated provider multiples remain observations, not valuation points.
    valuation=[{"criterion":k+"_REPORTED_COMPARISON","status":"MISSING","observed":v.get("company"),"basis":"UNDATED_MULTIPLE_NOT_VALUATION_SCORE"} for k,v in (("PE",pe),("PB",pb))]
    solvency=[{"criterion":"INDEPENDENT_EQUITY_BASIS_REQUIRED","status":"MISSING","observed":equity,"basis":"REPORTED_ASSET_LIABILITY_DIFFERENCE_NOT_VERIFIED_EQUITY"},
              _test("OPERATING_CASH_POSITIVE",oc,oc is not None and oc>0,"MATCHED_REPORTED_ANNUAL")]
    quality=[_test("REVENUE_GROWTH_POSITIVE",growth,growth is not None and growth>0,"REPORTED_ANNUAL"),
             _test("NET_PROFIT_POSITIVE",pc,pc is not None and pc>0,"REPORTED_ANNUAL"),
             _test("NET_PROFIT_GROWTH_POSITIVE",pchange,pchange is not None and pchange>0,"REPORTED_ANNUAL"),
             _test("CASH_AT_LEAST_REPORTED_PROFIT",conv,conv is not None and conv>=1,"MATCHED_REPORTED_ANNUAL")]
    owner=[]
    for name in ("promoters","fii","other_dii","mutual_funds"):
        value=_owner(report,name)
        owner.append(_test(name.upper()+"_NONDECLINING_REPORTED_SHARE",value,value is not None and value>=0,"MATCHED_REPORTED_QUARTERS_NOT_TRADES"))
    enc=None
    try:
        pdate=date.fromisoformat(pledge["period"])
        val=pledge["total_encumbered_percent_of_promoter_shares"]
        if pledge.get("isin")==report.get("isin") and pledge.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and 0<=(today-pdate).days<=150 and num(val) and 0<=val<=100:enc=val
    except (TypeError,ValueError,KeyError):pass
    owner.append(_test("NO_REPORTED_PROMOTER_ENCUMBRANCE",enc,enc==0,"DATED_ISSUER_AGGREGATE"))
    venue_map={};venue_conflicts=set()
    for row in observations:
        if not isinstance(row,dict) or row.get("isin")!=report.get("isin") or row.get("exchange") not in ("NSE","BSE"):continue
        fingerprint=row.get("replay_evidence_hash")
        if (row.get("adjustment_status")!="ADJUSTED" or not isinstance(fingerprint,str)
                or not re.fullmatch(r"[a-f0-9]{64}",fingerprint)
                or type(row.get("id")) is not int or row["id"]<=0):continue
        try:
            if not 1<=(today-date.fromisoformat(row["as_of"])).days<=4:continue
        except (ValueError,KeyError,TypeError):continue
        terms=obj(row.get("rank_components"))
        momentum=terms.get("momentum_percent");atr=row.get("atr_percent")
        if not num(momentum) or not num(atr) or atr<=0:continue
        horizon=row.get("review_horizon")
        if not isinstance(horizon,(str,int)) or isinstance(horizon,bool) or not horizon:continue
        key=(row["exchange"],row["id"],row["as_of"],horizon)
        value={"exchange":row["exchange"],"id":row["id"],"as_of":row["as_of"],"horizon":horizon,
               "criteria":[_test("POSITIVE_HORIZON_MOMENTUM",momentum,momentum>0,"DATED_ADJUSTED_TECHNICAL"),
                           _test("ATR_AT_MOST_FIVE_PERCENT",atr,atr<=5,"DATED_ADJUSTED_TECHNICAL")]}
        if key in venue_map and venue_map[key]!=(fingerprint,value):venue_conflicts.add(key)
        venue_map[key]=(fingerprint,value)
    venues=[value for key,(_,value) in venue_map.items() if key not in venue_conflicts]
    # Different horizons and venues cannot be blended into a single score.
    technical=[_test("VENUE_SPECIFIC_TECHNICAL_SCORE",None,False,"SEE_SEPARATE_VENUE_CRITERIA")]
    domains=[_domain("SOLVENCY",25,solvency),_domain("VALUATION",20,valuation),_domain("BUSINESS_QUALITY",20,quality),_domain("TECHNICAL",20,technical),_domain("OWNERSHIP",15,owner)]
    warnings=["CONFLICTING_VENUE_FACTOR_EVIDENCE"] if venue_conflicts else []
    if equity is not None and equity<0:warnings.append("REPORTED_ASSET_LIABILITY_DIFFERENCE_REVIEW")
    if pc is not None and pc<0:warnings.append("REPORTED_NET_LOSS_REVIEW")
    if enc is not None and enc>15:warnings.append("REPORTED_PROMOTER_ENCUMBRANCE_OVER_15_PERCENT_REVIEW")
    series=rows(profit.get("annual_observations"))
    if len(series)>=3 and all(isinstance(x,dict) and num(x.get("value")) for x in series[-3:]) and series[-3]["value"]>series[-2]["value"]>series[-1]["value"]:warnings.append("TWO_REPORTED_ANNUAL_PROFIT_DECLINES_REVIEW")
    return {"methodology":VERSION,"status":"FACTOR_REVIEW_ONLY","domains":domains,"venue_technical_criteria":venues,
        "total_score":None,"qualified":False,"review_findings":warnings,"growth_shrinkage":_growth_research(report),"notice":NOTICE}
