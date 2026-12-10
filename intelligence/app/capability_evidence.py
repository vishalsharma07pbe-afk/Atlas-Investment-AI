"""Read-only capability evidence projection. Never feeds selection or qualification.
Counts represent current samples, not coverage, licence certification or trade readiness.
No provider names, identities, financial values or arbitrary API strings are exported.
"""
from datetime import date
from math import isfinite
import re

VERSION="CAPABILITY-EVIDENCE-1"
NOTICE="Optional acquisition routes are separate from required evidence. Samples do not certify coverage, authorization, adjusted history, independent calibration or investment eligibility."
VENUES=("NSE","BSE")
CORE=("LARGE_CAP","MID_CAP","SMALL_CAP")
def obj(x):return x if isinstance(x,dict) else {}
def rows(x):return [r for r in x if isinstance(r,dict)] if isinstance(x,list) else []
def count(x):return x if type(x) is int and 0<=x<=10**12 else 0
def digest(x):return isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) is not None
def isin(x):return isinstance(x,str) and re.fullmatch(r"INE[A-Z0-9]{9}",x) is not None
def fresh(x,today,max_age):
    try:return isinstance(x,str) and 0<=(today-date.fromisoformat(x)).days<=max_age
    except (ValueError,TypeError,OverflowError):return False
def num(x):return type(x) in (int,float) and isfinite(x) and abs(x)<=1e15
def sample(n,missing,*,conflicts=0):
    return {"state":"CONFLICT_REVIEW_REQUIRED" if conflicts else "RESEARCH_SAMPLE_OBSERVED" if n else "EVIDENCE_REQUIRED",
            "observations":n,"conflicts":conflicts,"remaining_requirement":missing,"qualified":False}
def summarize(overview,today):
    analyst=obj(overview.get("investment_analyst"))
    current=(overview.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and overview.get("enabled") is True
        and analyst.get("methodology")=="INVESTMENT-ANALYST-1" and analyst.get("research_date")==today.isoformat())
    reports=obj(obj(overview.get("company_reports")).get("items")) if current else {}
    price={v:set() for v in VENUES};annual=set();income_only=set();quarter=set();ownership=set();provider_ownership=set();scores=set();conflicts=set();annual_conflicts=set();quarter_conflicts=set()
    for key,r in reports.items():
        if not isin(key) or not isinstance(r,dict) or r.get("isin")!=key or r.get("qualified") is not False:continue
        findings=r.get("review_findings",[])
        if not isinstance(findings,list):continue
        if "CONFLICTING_LISTING_OBSERVATIONS" in findings:continue
        # The existing bracket projection only includes exact, completed,
        # adjusted, calendar-matched captures. Do not infer it from raw counts.
        for b in rows(r.get("bracket_research")):
            venue=b.get("exchange")
            if venue in VENUES and b.get("isin")==key and type(b.get("id")) is int and b["id"]>0 and fresh(b.get("as_of"),today,5) and digest(b.get("history_fingerprint")):
                if any(o.get("exchange")==venue and o.get("id")==b["id"] and o.get("as_of")==b["as_of"] and o.get("adjustment_status")=="ADJUSTED" for o in rows(r.get("observations"))):
                    price[venue].add((key,b["id"]))
        q=obj(r.get("quantitative_factor_review"));rec=obj(q.get("financial_reconciliation"))
        if rec.get("qualified") is False:
            if rec.get("status") in ("ISSUER_SOURCE_CONFLICT","PROVIDER_DIFFERENCE_REVIEW"):
                annual_conflicts.add(key)
            elif rec.get("status") in ("COMPARISON_AVAILABLE","ISSUER_REPORTED_ONLY") and digest(rec.get("issuer_source_sha256")) and fresh(rec.get("period"),today,550) and obj(rec.get("issuer_facts")):
                annual.add(key)
                if rec.get("issuer_fact_basis")=="AUDITED_INCOME_ONLY":income_only.add(key)
        filed=obj(r.get("independent_financial_evidence"))
        if filed.get("isin")==key and filed.get("status")=="REPORTED_CONSOLIDATED_FILING" and digest(filed.get("source_sha256")) and fresh(filed.get("period"),today,150) and filed.get("scope")=="CONSOLIDATED" and filed.get("units")=="INR_CRORE":
            quarter.add(key)
        if "CONFLICTING_FINANCIAL_FILING_EVIDENCE" in findings:quarter_conflicts.add(key)
        for x in rows(q.get("quarterly_reconciliation")):
            if x.get("qualified") is not False or not fresh(x.get("period"),today,150):continue
            if x.get("status")=="CONFLICT_REVIEW":quarter_conflicts.add(key)
            elif x.get("status")=="REVIEWED_STATEMENT_OBSERVATIONS" and rows(x.get("observations")):quarter.add(key)
        pledge=obj(r.get("independent_pledge_evidence"))
        if pledge.get("isin")==key and pledge.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and fresh(pledge.get("period"),today,150) and digest(pledge.get("source_sha256")) and "CONFLICTING_PLEDGE_FILING_EVIDENCE" not in findings:ownership.add(key)
        # Reconciled provider percentages are a separate reported sample, not an official pledge filing.
        company=obj(r.get("company_evidence"))
        if company.get("isin")==key and "CONFLICTING_COMPANY_SOURCE_CAPTURE" not in findings:
            from . import shareholding_research
            from datetime import datetime
            try:
                captured=datetime.fromisoformat(company["retrieved_at"])
                source=obj(obj(obj(company.get("sections")).get("shareholding")).get("source"))
                stamp=datetime.fromisoformat(source["retrieved_at"])
                if captured.tzinfo is not None and stamp.tzinfo is not None and 0<=(today-stamp.date()).days<=1 and 0<=(today-captured.date()).days<=1 and source.get("provider")=="UPSTOX":
                    own=shareholding_research.summarize(company,today)
                    if own["status"] in ("COMPARABLE_QUARTERS","LATEST_QUARTER_ONLY"):provider_ownership.add(key)
            except (ValueError,TypeError,KeyError,AttributeError):pass
        for row in rows(q.get("listing_scores")):
            if row.get("qualified") is False and row.get("status")=="COMPLETE_CONDITIONAL_SCORE" and row.get("exchange") in VENUES and type(row.get("instrument_id")) is int and fresh(row.get("as_of"),today,5) and num(row.get("total_score")) and 0<=row["total_score"]<=100:
                scores.add(key)
        if annual_conflicts&{key} or quarter_conflicts&{key}:conflicts.add(key)
    annual-=annual_conflicts;income_only-=annual_conflicts;quarter-=quarter_conflicts;scores-=conflicts
    stock={
        "adjusted_technical_by_venue":{v:sample(len(price[v]),"CURRENT_MATCHED_ADJUSTED_HISTORY_AND_ACTION_EVIDENCE") for v in VENUES},
        "annual_financials":sample(len(annual),"CURRENT_AUDITED_ISSUER_FACTS",conflicts=len(annual_conflicts)),
        "audited_income_only":sample(len(income_only),"COMPLETE_AUDITED_CASH_FLOW_REQUIRED"),
        "quarterly_financials":sample(len(quarter),"CURRENT_EXACT_CONSOLIDATED_QUARTER",conflicts=len(quarter_conflicts)),
        "ownership":sample(len(ownership),"CURRENT_EXACT_ISSUER_SHAREHOLDING"),
        "provider_reported_ownership":sample(len(provider_ownership),"CURRENT_RECONCILED_PROVIDER_OWNERSHIP"),
        "conditional_factor_score":sample(len(scores),"COMPLETE_DATED_FACTOR_AND_SECTOR_REVIEW"),
    }
    # Separate input observation from the unchanged strict matched-bracket gate.
    daily=obj(obj(overview.get("strategy_validation")).get("daily_adjusted_history")) if current else {}
    by_venue=obj(daily.get("venues")) if daily.get("methodology")=="QSA-DAILY-ADJUSTED-OBSERVATIONS-1" and daily.get("qualified") is False else {}
    stock["daily_adjusted_history_by_venue"]={}
    for v in VENUES:
        regular=count(obj(by_venue.get(v)).get("regular"))
        special=count(obj(by_venue.get(v)).get("official_special"))
        stock["daily_adjusted_history_by_venue"][v]={
            **sample(regular+special,"DESCRIPTIVE_DAILY_ONLY_STRICT_TECHNICAL_EVIDENCE_SEPARATE"),
            "regular_session_observations":regular,
            "official_special_session_observations":special}
    # Existing integrated valuation output contract, not simply a receipt.
    vals=set()
    for r in rows(analyst.get("stocks")) if current else []:
        if not isin(r.get("isin")) or r.get("qualified") is not False or r["isin"] in conflicts:continue
        x=obj(r.get("automated_valuation"));models=obj(x.get("models"))
        if x.get("status")=="RECONCILED_CONDITIONAL_SCENARIOS" and x.get("qualified") is False and all(
            obj(models.get(k)).get("qualified") is False and obj(models.get(k)).get("status")=="OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO"
            and [c.get("case") for c in rows(obj(models.get(k)).get("scenarios"))]==["BEAR","BASE","BULL"] for k in ("FCFF","FCFE")):
            vals.add(r["isin"])
    stock["conditional_valuation"]=sample(len(vals),"PRICE_DATE_CAPITAL_CASH_DEBT_AND_REVIEWED_ASSUMPTIONS")
    forecast=obj(obj(overview.get("strategy_validation")).get("price_model_diagnostics")) if current else {}
    stock["predictive_holdouts"]=sample(count(forecast.get("observed_listings")) if forecast.get("qualified") is False else 0,"SUFFICIENT_CAUSAL_HOLDOUTS_AND_INDEPENDENT_CALIBRATION")
    # Fund observations are independent; never make a fund gap a stock gate.
    funds={}
    for category in CORE:
        candidates=[r for g in rows(analyst.get("funds")) if g.get("category")==category for r in rows(g.get("items")) if r.get("qualified") is False] if current else []
        ter=set();tri=set()
        for r in candidates:
            code=r.get("identifier");e=obj(r.get("fund_evidence"));b=obj(e.get("benchmark_context"))
            if not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code):continue
            if e.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED":ter.add(code)
            if b.get("basis")=="MATCHED_MANDATE_TRI" and b.get("benchmark_scope")=="MANDATE_EFFECTIVE_HISTORY" and b.get("mandate_scheme_code")==code and r.get("isin_growth") and r["isin_growth"]==b.get("mandate_isin") and digest(b.get("mandate_series_id")) and rows(b.get("mandate_segments")) and rows(b["mandate_segments"])[-1].get("through_close")==r.get("nav_date"):
                tri.add(code)
        funds[category]={"matched_ter":sample(len(ter),"CURRENT_EXACT_SCHEME_TER"),"matched_mandate_tri":sample(len(tri),"EXACT_MANDATE_GROSS_TRI_HISTORY")}
    return {"methodology":VERSION,"status":"CURRENT_SAMPLE_AUDIT" if current else "CURRENT_RESEARCH_REQUIRED","stocks":stock,"funds":funds,
        "independent_calibration":"NOT_CERTIFIED","investment_qualification":"NOT_CERTIFIED","qualified":False,"notice":NOTICE}
