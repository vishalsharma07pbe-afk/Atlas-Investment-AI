"""Local public research lifecycle and recoverable evidence routing.

Read immutable stock/fund watch publications; absence from today's bounded
shortlist is not deterioration or an exit. Never inspect private holdings.
"""
from contextlib import closing
from datetime import timedelta
import json
import re
from . import decision_quality as q, watch_outcomes as w, decision_outcomes as outcomes
from .replay_evidence import exact_isin

VERSION="PUBLIC-DECISION-LIFECYCLE-2"
NOTICE="Current research state versus original publication. Missing shortlist coverage is not a sell signal. Existing source permissions, due gates and cooldowns govern recovery."
ROUTES={
 "CURRENT_COMPLETED_SESSION":"SECTION:MARKET","ADJUSTED_JOINT_SCREEN":"SECTION:MARKET",
 "REPORTED_EARNINGS_AND_EPS_GROWTH":"COMPANY_EVIDENCE","REPORTED_RELATIVE_VALUATION":"COMPANY_EVIDENCE",
 "OBSERVED_LIQUIDITY":"SECTION:MARKET","VALID_PRICE_RISK_SCENARIO":"SECTION:MARKET",
 "CURRENT_QUARTER_SCENARIO":"COMPANY_EVIDENCE","SOURCE_BOUND_VALUE_SCENARIO":"OPERATOR_REVIEW_REQUIRED",
 "CURRENT_NAV":"SECTION:FUND","MATCHED_PEER_HISTORY":"SECTION:FUND","OBSERVED_DOWNSIDE_AND_VOLATILITY":"SECTION:FUND",
 "SUPPORTED_UNDERLYING_DRIVERS":"FUND_COMPANY_EVIDENCE","CURRENT_UNDERLYING_SCENARIO":"FUND_COMPANY_EVIDENCE",
 "MATCHED_DATED_TER":"OFFICIAL_AMFI_TER","MATCHED_TRI_HISTORY":"OFFICIAL_TRI_DOWNLOAD",
 "INDEPENDENT_FILING_CONFLICT":"NSE_FINANCIAL_FILINGS","CONFLICTING_FUND_EXPENSE_EVIDENCE":"OFFICIAL_AMFI_TER",
 "CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE":"TRUSTED_PUBLISHER_RECOVERY",
 "CURRENT_FORECAST_ANCHOR_FILING_REQUIRED":"NSE_FINANCIAL_FILINGS",
 "CHANGED_FILING_REVIEW_REQUIRED":"NSE_FINANCIAL_FILINGS",
 "CONFLICTING_REPORTED_CAPITAL":"NSE_FINANCIAL_FILINGS",
 "CONFLICTING_DATED_BENCHMARK_MANDATE":"OFFICIAL_AMC_FACTSHEETS",
 "BENCHMARK_NOTICE_LEDGER_UNAVAILABLE":"INVESTMENT_ANALYST_SOURCES",
 "STALE_PRICE_OBSERVATION":"SECTION:MARKET","STALE_NAV_OBSERVATION":"SECTION:FUND",
 "INDEPENDENT_REVIEW_CAUTION":"THESIS_REVIEW_REQUIRED",
 "ISSUER_REPORTED_AUDIT_CAUTION":"THESIS_REVIEW_REQUIRED",
 "OFFICIAL_DISCLOSURE_TOPIC_REVIEW":"THESIS_REVIEW_REQUIRED",
 "OFFICIAL_GOVERNANCE_DECLARATION_REVIEW":"THESIS_REVIEW_REQUIRED",
 "INDEPENDENT_MATERIAL_EVENT_REVIEW":"THESIS_REVIEW_REQUIRED",
 "REVISED_INSIDER_DISCLOSURE_REVIEW":"THESIS_REVIEW_REQUIRED",
 "REPORTED_INSIDER_MARKET_DISPOSAL_REVIEW":"THESIS_REVIEW_REQUIRED",
 "ADVERSE_MATCHED_REGIME_STRATEGY_SAMPLE":"THESIS_REVIEW_REQUIRED",
 "HIGH_HISTORICAL_PRICE_RISK":"THESIS_REVIEW_REQUIRED",
 "REPORTED_VALUATION_PREMIUM_REVIEW":"THESIS_REVIEW_REQUIRED",
 "NONPOSITIVE_GROWTH_SCENARIO":"THESIS_REVIEW_REQUIRED",
 "BASE_VALUE_SCENARIO_NOT_ABOVE_REFERENCE":"THESIS_REVIEW_REQUIRED",
 "UNDERLYING_BUSINESS_REVIEW":"THESIS_REVIEW_REQUIRED",
 "NONPOSITIVE_UNDERLYING_SCENARIO":"THESIS_REVIEW_REQUIRED",
 "PERSISTENT_MATCHED_BENCHMARK_LAG":"THESIS_REVIEW_REQUIRED",
}
# Separate recoverable input gaps from genuine independent-review gates.
VALUATION_ROUTES={
 "ANNUAL_FILING_REQUIRED":("NSE_FINANCIAL_FILINGS","TRUSTED_PUBLISHER_RECOVERY"),
 "EXACT_SHARE_FILING_REQUIRED":("NSE_PLEDGE_FILINGS","TRUSTED_PUBLISHER_RECOVERY"),
 "CURRENT_RAW_PRICE_REQUIRED":("NSE_FINAL_CLOSE","SECTION:MARKET"),
 "SHARE_ACTION_RECONCILIATION_REQUIRED":("OFFICIAL_CORPORATE_ACTIONS","NSE_PLEDGE_FILINGS"),
 "CASH_DEBT_RECONCILIATION_REQUIRED":("NSE_FINANCIAL_FILINGS","TRUSTED_PUBLISHER_RECOVERY"),
 "CONFLICTING_EXACT_ISSUER_EVIDENCE":("NSE_FINANCIAL_FILINGS",),
 "CONFLICTING_ARCHIVE_FILING_EVIDENCE":("NSE_FINANCIAL_FILINGS","TRUSTED_PUBLISHER_RECOVERY"),
 "CONFLICTING_DILUTED_SHARE_EVIDENCE":("NSE_PLEDGE_FILINGS","TRUSTED_PUBLISHER_RECOVERY"),
 "CONFLICTING_REPORTED_CAPITAL_ACTIONS":("OFFICIAL_CORPORATE_ACTIONS","NSE_PLEDGE_FILINGS"),
 "CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE":("TRUSTED_PUBLISHER_RECOVERY",),
 "REVIEWED_SOURCE_BASIS_REQUIRED":("OPERATOR_REVIEW_REQUIRED",),
 "REVIEWED_ASSUMPTIONS_REQUIRED":("OPERATOR_REVIEW_REQUIRED",),
 "INDEPENDENT_ISSUER_REVIEW_REQUIRED":("OPERATOR_REVIEW_REQUIRED",),
}
STATES=("PRIORITY_RESEARCH","EVIDENCE_INCOMPLETE","REVIEW_REQUIRED")

def original_stocks(connect,instant):
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='watch_outcomes'").fetchone():return {}
        rows=db.execute("SELECT published_at,evidence,status FROM watch_outcomes WHERE horizon=? AND published_at BETWEEN ? AND ? ORDER BY published_at DESC,instrument_id LIMIT 500",(outcomes.HORIZON,(instant-timedelta(days=90)).isoformat(),instant.isoformat())).fetchall()
    result={}
    for row in rows:
        try:
            e=json.loads(row["evidence"]);isin=e.get("isin");state=e.get("decision_state")
            if e.get("methodology")!=outcomes.VERSION or e.get("decision_policy")!=q.VERSION or not exact_isin(isin) or state not in STATES:continue
            result.setdefault(isin,{"state":state,"published_at":row["published_at"],"outcome_status":row["status"]})
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return result

def original_funds(connect,instant):
    """Compare only exact scheme, Growth ISIN and category to immutable publications."""
    from .fund_prospective import VERSION as fund_version
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mf_prospective_watch'").fetchone():return {}
        records=db.execute("""SELECT category,scheme_code,isin,published_at,status,evidence
            FROM mf_prospective_watch WHERE published_at BETWEEN ? AND ?
            ORDER BY published_at DESC,scheme_code,isin LIMIT 500""",
            ((instant-timedelta(days=120)).isoformat(),instant.isoformat())).fetchall()
    result={}
    for category,code,isin,published,status,raw in records:
        try:
            e=json.loads(raw)
            if (category not in ("LARGE_CAP","MID_CAP","SMALL_CAP")
                or not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code)
                or not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)
                or e.get("methodology")!=fund_version or e.get("decision_policy")!=q.VERSION
                or e.get("decision_state") not in STATES):continue
            result.setdefault((category,code,isin),{"state":e["decision_state"],"published_at":published,"outcome_status":status})
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return result

def attach(report,previous,job_status,*,previous_funds=None):
    tasks={};changes={};by_scope={};compared={"STOCK":0,"FUND":0}
    previous_funds=previous_funds or {}
    if report.get("status")!="RESEARCH_AVAILABLE":return {"methodology":VERSION,"status":"AWAITING_CURRENT_RESEARCH","recovery":[],"changes":{},"notice":NOTICE}
    def add(row,kind,category=None):
        quality=q.obj(row.get("decision_quality"));state=quality.get("state")
        if quality.get("methodology")!=q.VERSION or state not in STATES:return
        identity=row.get("isin") if kind=="STOCK" else row.get("identifier")
        if not isinstance(identity,str):return
        if kind=="STOCK":
            if not exact_isin(identity):return
            original=previous.get(identity)
        else:
            if not re.fullmatch(r"[1-9][0-9]{5,8}",identity):return
            isin=row.get("isin_growth")
            original=previous_funds.get((category,identity,isin)) if isinstance(isin,str) else None
        if original and original.get("state") in STATES:
            old=original["state"]
            status="ADVERSE_CHANGE_REVIEW" if old!="REVIEW_REQUIRED" and state=="REVIEW_REQUIRED" else "EVIDENCE_LOST_REVIEW" if old=="PRIORITY_RESEARCH" and state=="EVIDENCE_INCOMPLETE" else "RESEARCH_STATE_CHANGED" if old!=state else "UNCHANGED"
            row["lifecycle"]={"status":status,"original_state":old,"current_state":state,"published_at":original["published_at"],"outcome_status":original["outcome_status"]}
            changes[status]=changes.get(status,0)+1
            compared[kind]+=1
            by_scope.setdefault(kind,{})[status]=by_scope.get(kind,{}).get(status,0)+1
        codes=q.rows(quality.get("missing_checks"))+q.rows(quality.get("adverse_findings"))
        if row.get("allocation_evidence_hold")=="CURRENT_FORECAST_ANCHOR_FILING_REQUIRED":
            codes=[*codes,row["allocation_evidence_hold"]]
        routed=[(code,ROUTES[code]) for code in set(v for v in codes if isinstance(v,str)) if code in ROUTES]
        if kind=="STOCK":
            valuation=q.obj(row.get("automated_valuation"))
            gaps={v for v in [valuation.get("reason"),*q.rows(valuation.get("missing_dependencies"))] if isinstance(v,str)}
            for code in sorted(gaps):
                routed.extend((code,route) for route in VALUATION_ROUTES.get(code,()))
            # Manual review is still mandatory, but acquiring missing inputs
            # should not wait for the human to request the corresponding job.
        for code,route in routed:
            if route=="SECTION:MARKET":
                if row.get("exchange") not in ("NSE","BSE"):continue
                route="SECTION:"+row["exchange"]
            if route=="SECTION:FUND":
                if category not in ("LARGE_CAP","MID_CAP","SMALL_CAP"):continue
                route="SECTION:"+category
            entry=tasks.setdefault(route,{"job":route,"identities":set(),"missing_codes":set()})
            entry["identities"].add((kind,identity));entry["missing_codes"].add(code)
    for r in q.rows(report.get("stocks")):add(r,"STOCK")
    for group in q.rows(report.get("funds")):
        for r in q.rows(group.get("items")):add(r,"FUND",group.get("category"))
    indexed={j["job"]:j for j in q.rows(job_status.get("jobs")) if isinstance(j,dict) and isinstance(j.get("job"),str)}
    recovery=[]
    for job,t in sorted(tasks.items(),key=lambda kv:(-len(kv[1]["identities"]),kv[0])):
        j=indexed.get(job,{})
        recovery.append({"job":job,"affected_candidates":len(t["identities"]),"missing_codes":sorted(t["missing_codes"]),
            "status":"MANUAL_EVIDENCE_REQUIRED" if job=="OPERATOR_REVIEW_REQUIRED" else "HUMAN_THESIS_REVIEW_REQUIRED" if job=="THESIS_REVIEW_REQUIRED" else j.get("status","PENDING"),
            "next_due_at":j.get("next_due_at")})
    return {"methodology":VERSION,"status":"CURRENT_REVIEW","recovery":recovery,"changes":changes,"compared":compared,"changes_by_scope":by_scope,"notice":NOTICE}
