#!/usr/bin/env python3
"""Read-only acceptance of the running ATLAS research application.

Only loopback HTTP, no redirects, no environment proxies, no response dumps.
The interactive password and short-lived use of a session token stay in memory.
No registration, holdings mutation, forced refresh, provider call or trade.
"""
import argparse
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from math import isfinite
import getpass
import json
import re
import urllib.error
import urllib.request

SECTIONS={"NSE","BSE","LARGE_CAP","MID_CAP","SMALL_CAP","FLEXI_CAP","INDEX","LARGE_MID_CAP","MULTI_CAP","AGGRESSIVE_HYBRID","CORPORATE_BOND","SHORT_DURATION"}
SOURCES={"UPSTOX_REGISTRY","UPSTOX_DAILY_HISTORY","OFFICIAL_AMFI_NAV"}
BASES=("http://127.0.0.1:5173","http://127.0.0.1:8088")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class LocalSession:
    def __init__(self,base):
        if base not in BASES:raise ValueError("LOOPBACK_GATEWAY_REQUIRED")
        self.base=base
        self.token=None
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())

    def request(self,path,method="GET",body=None):
        headers={"Accept":"application/json","Origin":self.base,"Sec-Fetch-Site":"same-origin"}
        if self.token:headers["Authorization"]="Bearer "+self.token
        if body is not None:headers["Content-Type"]="application/json"
        request=urllib.request.Request(self.base+path,method=method,headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.opener.open(request,timeout=20) as response:
                # The authenticated public overview includes bounded research histories.
                # Keep all other routes at their existing limit.
                limit=64_000_000 if method=="GET" and path=="/intelligence/api/v1/intelligence/research/overview" else 8_000_000
                raw=response.read(limit+1)
                if len(raw)>limit:raise ValueError("RESPONSE_TOO_LARGE")
                value=json.loads(raw)
                expected_type=list if path=="/api/v1/portfolio/holdings" else dict
                if not isinstance(value,expected_type):raise ValueError("INVALID_RESPONSE")
                return value
        except urllib.error.HTTPError as exc:
            raise RuntimeError("HTTP_"+str(exc.code)) from None
        except (OSError,ValueError) as exc:
            raise RuntimeError("LOCAL_RESPONSE_UNAVAILABLE") from None

def _portfolio_context_valid(context):
    """Validate the owner-local projection, not the upstream public status alone."""
    status=context.get("status")
    if status not in ("NO_CURRENT_WATCH_EVIDENCE","WATCH_CONTEXT_AVAILABLE",
                      "NO_NEW_EXACT_IDENTITY_WATCHES","DISABLED"):
        return False
    equities,funds=context.get("equities"),context.get("funds")
    excluded=context.get("held_excluded_count")
    if (not isinstance(equities,list) or not isinstance(funds,list)
        or type(excluded) is not int or excluded<0
        or any(not isinstance(row,dict) or row.get("evidence_type")!="TECHNICAL_WATCH_ONLY" for row in equities)
        or any(not isinstance(row,dict) or row.get("evidence_type")!="HISTORICAL_WATCH_ONLY" for row in funds)):
        return False
    if status=="WATCH_CONTEXT_AVAILABLE":
        return bool(equities or funds)
    return not equities and not funds

def assess(readiness,overview,review):
    """Return only allowlisted status labels, never private rows or raw errors."""
    checks={}
    def check(name,condition):
        checks[name]="PASS" if condition else "BLOCKED"

    sections=overview.get("sections")
    sections=sections if isinstance(sections,list) else []
    rows={r.get("section"):r for r in sections if isinstance(r,dict) and isinstance(r.get("section"),str)}
    check("scheduler_enabled",overview.get("enabled") is True and readiness.get("automatic_research_enabled") is True)
    check("all_research_sections_processed",len(sections)==len(SECTIONS) and set(rows)==SECTIONS and
          all(r.get("status")=="READY" and isinstance(r.get("result"),dict) for r in rows.values()))
    check("portfolio_review_contract",type(review.get("holding_count")) is int and review["holding_count"]>=0 and
          isinstance(review.get("holdings"),list) and len(review["holdings"])==review["holding_count"] and
          isinstance(review.get("diversification"),dict) and isinstance(review.get("opportunity_context"),dict) and
          _portfolio_context_valid(review["opportunity_context"]))
    check("research_only",readiness.get("actionable_recommendations_enabled") is False and
          overview.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY")
    runtime=all(v=="PASS" for v in checks.values())
    evidence=readiness.get("backend_evidence")
    evidence=evidence if isinstance(evidence,list) else []
    sources={r.get("code"):r for r in evidence if isinstance(r,dict) and isinstance(r.get("code"),str)}
    for code in sorted(SOURCES):
        row=sources.get(code,{})
        check(code,row.get("status")=="RECENT_LOCAL_EVIDENCE" and type(row.get("records")) is int and row["records"]>0)
    blockers=readiness.get("blockers")
    check("provider_declarations",readiness.get("provider_mode")=="UPSTOX" and isinstance(blockers,list) and
          not any(b in blockers for b in ("MARKET_DATA_USAGE_RIGHTS_NOT_CONFIRMED","MARKET_DATA_ENTITLEMENT_NOT_CONFIRMED")))
    check("equity_history_eligible",any(type(_obj(rows.get(key,{}).get("result")).get("eligible_count")) is int and
          (rows[key]["result"]["eligible_count"]>0) and rows[key].get("status")=="READY" for key in ("NSE","BSE")))
    check("fund_history_eligible",any(rows.get(key,{}).get("status")=="READY" and
          isinstance(rows[key].get("result"),dict) and
          isinstance(rows[key]["result"].get("historical_coverage"),dict) and
          rows[key]["result"]["historical_coverage"].get("status")=="HISTORICAL_WATCH_ONLY" and
          bool(rows[key]["result"]["historical_coverage"].get("items")) for key in SECTIONS-{"NSE","BSE"}))
    check("fresh_live_tick",readiness.get("live_market_data_connected") is True)
    return {"runtime":"PASS" if runtime else "BLOCKED",
            "stored_provider_evidence":"PASS" if all(checks[k]=="PASS" for k in SOURCES|{"provider_declarations","equity_history_eligible","fund_history_eligible"}) else "BLOCKED",
            "live_feed":"OBSERVED" if checks["fresh_live_tick"]=="PASS" else "NOT_OBSERVED",
            "checks":checks,"notice":"Stored evidence is not live connectivity or a qualified investment recommendation. No data or credentials are included."}

DAILY_HORIZONS=("SWING","SHORT_TERM","LONG_TERM")

def _obj(value):
    return value if isinstance(value,dict) else {}

def _list(value):
    return value if isinstance(value,list) else []

def _count(value):
    return type(value) is int and value>=0

def _ref(row):
    if not isinstance(row,dict):
        return None
    venue,identifier,isin=row.get("exchange"),row.get("id"),row.get("isin")
    if venue not in ("NSE","BSE") or type(identifier) is not int or identifier<=0 or not isinstance(isin,str) or len(isin)!=12:
        return None
    return venue,identifier,isin

def assess_workflows(readiness,overview,review,notifications):
    """Check the current product read contracts separately from actual source qualification.

    No output contains source rows, account identifiers, symbols, balances or
    untrusted values. Missing or inconsistent contracts fail closed.
    """
    checks={}
    def check(name,condition):
        checks[name]="PASS" if condition else "BLOCKED"

    sections={r["section"]:r for r in _list(overview.get("sections")) if isinstance(r,dict) and isinstance(r.get("section"),str)}
    ready={k:v for k,v in sections.items() if k in SECTIONS and v.get("status")=="READY" and isinstance(v.get("result"),dict)}
    briefing=_obj(overview.get("daily_briefing"))
    decision=_obj(briefing.get("decision_context"))
    pending=briefing.get("pending_sections")
    check("daily_briefing_contract",briefing.get("status")=="CURRENT_SECTIONS" and
          briefing.get("ready_sections")==len(ready)==len(SECTIONS) and briefing.get("total_sections")==len(SECTIONS)
          and pending==[] and isinstance(decision.get("review_companies"),list)
          and _count(decision.get("review_company_count"))
          and len(decision["review_companies"])<=min(5,decision["review_company_count"]))
    qualifications=_obj(_obj(overview.get("stock_qualification")).get("horizons"))
    decisions=_obj(decision.get("horizons"))
    canonical=True
    for horizon in DAILY_HORIZONS:
        report=_obj(qualifications.get(horizon))
        selected=_obj(report.get("selection"))
        shown=_obj(decisions.get(horizon))
        refs=selected.get("watch_refs")
        displayed=shown.get("selected_watches")
        if not isinstance(refs,list) or not isinstance(displayed,list) or len(refs)>5 or len(refs)!=len(displayed):
            canonical=False
            continue
        keys=[_ref(r) for r in refs]
        if None in keys or len({k[2] for k in keys if k is not None})!=len(keys) or [_ref(r) for r in displayed]!=keys:
            canonical=False
            continue
        for key,row in zip(keys,displayed):
            group=_obj(_obj(ready.get(key[0],{}).get("result")).get("horizons"))
            matches=[v for v in _list(_obj(group.get(horizon)).get("candidates")) if _ref(v)==key]
            if (len(matches)!=1 or not isinstance(row,dict) or row.get("as_of")!=matches[0].get("as_of")
                or _obj(matches[0].get("stock_qualification")).get("status") not in ("WITHHELD_REVIEW_REQUIRED","WITHHELD_EVIDENCE_GAPS")
                or not _obj(matches[0].get("stock_qualification")).get("blockers")):
                canonical=False
        # This release has no certified stock qualification producer.
        # Never equate an empty shortlist or a numeric score with qualification.
        if not (_count(report.get("qualified_count")) and report["qualified_count"]==0 and report.get("recommendations")==[] and shown.get("qualified_count")==0):
            canonical=False
    check("canonical_stock_report_contract",canonical and _obj(qualifications.get("INTRADAY")).get("status")=="SEPARATE_INTRADAY_WORKFLOW")
    fund_rows=[r["result"] for k,r in ready.items() if k not in ("NSE","BSE")]
    fund_contract=len(fund_rows)==len(SECTIONS)-2 and all(isinstance(r.get("top_performers"),list) and isinstance(r.get("growth_outlook"),list) for r in fund_rows)
    check("fund_qualification_contract",fund_contract and _obj(briefing.get("funds")).get("ready_categories")==len(fund_rows))
    check("portfolio_risk_contract",isinstance(review.get("portfolio_level_risk"),dict) and
          isinstance(review["portfolio_level_risk"].get("attention"),list))
    ids=notifications.get("ids")
    revisions=notifications.get("revision_keys")
    check("notification_summary_contract",isinstance(ids,list) and isinstance(revisions,list)
          and all(isinstance(x,str) and x for x in ids+revisions)
          and len(ids)==len(set(ids))==len(revisions)==len(set(revisions))==notifications.get("total")
          and notifications.get("research_history_status")=="AVAILABLE"
          and notifications.get("live_feed_connected") is False)
    jobs=_obj(readiness.get("research_jobs"))
    job_rows=[r for r in _list(jobs.get("jobs")) if isinstance(r,dict)]
    check("durable_alert_job_registered",jobs.get("status")=="PERSISTED_LOCAL_JOB_LEDGER" and
          sum(r.get("job")=="PUBLIC_RESEARCH_ALERTS" for r in job_rows)==1)
    # Product evidence is deliberately separate from API processing. A complete
    # source-backed qualification gate for stocks does not exist in this release.
    return {"workflow_runtime":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED",
            "checks":checks,"investment_qualification":"NOT_CERTIFIED",
            "notice":"Contract checks do not establish qualified picks, live execution, representative coverage or actual investment suitability."}

def assess_final_contracts(intraday,personal,journal,review):
    """Check read-only private and intraday surfaces; never certify investment picks."""
    intraday,personal,journal,review=map(_obj,(intraday,personal,journal,review))
    status=intraday.get("status")
    examined,eligible=intraday.get("examined"),intraday.get("eligible")
    candidates,warnings=intraday.get("candidates"),intraday.get("warnings")
    exchanges=intraday.get("open_exchanges")
    intraday_ok=(status in ("NOT_AUTHORIZED","SESSION_CLOSED_OR_UNVERIFIED","RESEARCH_ONLY")
        and _count(examined) and _count(eligible) and eligible<=examined
        and isinstance(exchanges,list) and all(x in ("NSE","BSE") for x in exchanges)
        and len(exchanges)==len(set(exchanges))
        and isinstance(candidates,list) and isinstance(warnings,list)
        and len(candidates)<=5 and len(warnings)<=5
        and len(candidates)+len(warnings)<=eligible
        and ((status=="RESEARCH_ONLY" and bool(exchanges)) or
             (status!="RESEARCH_ONLY" and not exchanges and examined==eligible==0 and candidates==warnings==[])))
    if intraday_ok:
        for rows,pattern in ((candidates,"VOLUME_BREAKOUT_WATCH"),(warnings,"FAILED_BREAKOUT_WATCH")):
            identities=set()
            for row in rows:
                if (not isinstance(row,dict) or row.get("pattern")!=pattern
                    or row.get("exchange") not in exchanges or type(row.get("id")) is not int
                    or row["id"]<=0 or not isinstance(row.get("bar_end"),str)
                    or any(row.get(k) is not None for k in ("target","stop_loss","recommendation"))):
                    intraday_ok=False
                    break
                key=(row["exchange"],row["id"])
                if key in identities:intraday_ok=False
                identities.add(key)
    # #297 adds exact company-level qualification to the existing endpoint.
    # Unknown qualification is not zero; a closed session cannot certify picks.
    q=_obj(intraday.get("qualification"))
    reviewed,required,qualified=q.get("reviewed_count"),q.get("review_required_count"),q.get("qualified_count")
    identified=q.get("unidentified_listing_count")
    cross=q.get("cross_venue_company_count")
    conflicts=q.get("conflicting_company_count")
    q_ok=(intraday_ok and all(_count(v) for v in (reviewed,required,identified,cross,conflicts))
        and required<=reviewed and conflicts<=required and cross<=reviewed
        and reviewed+identified<=eligible and q.get("recommendations")==[]
        and ((reviewed>0 and status=="RESEARCH_ONLY" and type(qualified) is int and qualified==0
              and q.get("status")=="NO_QUALIFIED_IN_REVIEWED_SAMPLE")
             or (reviewed==0 and qualified is None and q.get("status")==(
                 "NO_IDENTIFIED_TECHNICAL_WATCHES" if status=="RESEARCH_ONLY" else "AWAITING_RESEARCH")))
        and len(candidates)<=reviewed-required and len(warnings)<=required)
    if q_ok:
        seen=set()
        for row in candidates+warnings:
            isin=row.get("isin")
            decision=_obj(row.get("stock_qualification"))
            blocked=decision.get("blockers")
            findings=decision.get("review_findings")
            venues=row.get("observed_pattern_venues")
            if (not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or isin in seen
                or decision.get("horizon")!="INTRADAY"
                or decision.get("status") not in ("WITHHELD_EVIDENCE_GAPS","WITHHELD_REVIEW_REQUIRED")
                or not isinstance(blocked,list) or "FINAL_QUALIFICATION_VALIDATION_REQUIRED" not in blocked
                or not isinstance(findings,list) or bool(findings)!=(row["pattern"]=="FAILED_BREAKOUT_WATCH")
                or not isinstance(venues,list) or row["exchange"] not in venues
                or any(v not in exchanges for v in venues) or len(set(venues))!=len(venues)):
                q_ok=False
                break
            seen.add(isin)
    entries=journal.get("entries")
    journal_ok=isinstance(entries,list) and len(entries)<=200 and all(
        isinstance(e,dict) and isinstance(e.get("id"),str) and bool(e["id"])
        and e.get("status") in ("IDEA","RESEARCHING","MONITORING","CLOSED") for e in entries)
    if journal_ok:
        journal_ok=len({e["id"] for e in entries})==len(entries)
    checks={
        "intraday_watch_contract":"PASS" if intraday_ok and q_ok else "BLOCKED",
        "private_notification_summary":"PASS" if _count(personal.get("unread_count")) else "BLOCKED",
        "private_research_journal_contract":"PASS" if journal_ok else "BLOCKED",
    }
    populated=_count(review.get("holding_count")) and review["holding_count"]>0 and isinstance(review.get("holdings"),list) and len(review["holdings"])==review["holding_count"]
    return {"checks":checks,"final_runtime":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED",
        "populated_portfolio":"OBSERVED" if populated else "NOT_OBSERVED",
        "intraday_evidence":"OBSERVED" if intraday_ok and q_ok and status=="RESEARCH_ONLY" and eligible>0 else "NOT_OBSERVED",
        "product_acceptance":"NOT_CERTIFIED",
        "remaining_acceptance":["AUTHORIZED_SOURCE_COVERAGE","QUALIFIED_INVESTMENT_RESEARCH",
            "POPULATED_PORTFOLIO_ACCURACY","ACTUAL_LOCAL_UPGRADE_AND_RECOVERY",
            "REPRESENTATIVE_RESOURCE_AND_UX_VERIFICATION","ACTUAL_LOCAL_PRIVACY_VERIFICATION"]}

STOCK_DOMAINS=("TECHNICAL","EXECUTION_AND_RISK","FUNDAMENTALS","VALUATION",
    "OWNERSHIP_AND_INSTITUTIONAL","EVENT_RISK","HISTORICAL_VALIDATION",
    "PROSPECTIVE_VALIDATION","MARKET_REGIME_AND_GLOBAL_CONTEXT","AI_COMMITTEE")
FUND_GATES=frozenset(("OFFICIAL_CATEGORY","EXACT_DIRECT_GROWTH_PLAN",
    "CATEGORY_SPECIFIC_RISK_MODEL_REQUIRED","CATEGORY_STRATEGY_MISMATCH","FRESH_DATED_NAV",
    "OFFICIAL_RISKOMETER","THREE_YEAR_NAV_HISTORY","EXPENSE_RATIO","UNDERLYING_INDEX",
    "TRACKING_DIFFERENCE","TRACKING_ERROR","ONE_YEAR_RETURN","THREE_YEAR_RETURN",
    "PEER_PERCENTILE","BENCHMARK_HIT_RATE","WORST_ROLLING_RETURN","MAX_DRAWDOWN",
    "VOLATILITY","RECENT_PORTFOLIO_DISCLOSURE","PORTFOLIO_COVERAGE_80_PERCENT",
    "INDEX_OUTLOOK_COVERAGE_70_PERCENT","EARNINGS_COVERAGE_70_PERCENT",
    "VALUATION_COVERAGE_60_PERCENT","FORWARD_EARNINGS_GROWTH","VALUATION_EVIDENCE",
    "SECTOR_DRIVERS","CONCENTRATION","LIQUIDITY","DUPLICATE_SCHEME_IDENTITY",
    "SELECTED_HORIZON_OR_RISK_REVIEW_REQUIRED"))
STOCK_GATE_STATES=("PARTIAL_CONTEXT","MISSING_EVIDENCE","OBSERVATION_CHECKS_MET",
                   "SUPPLEMENTARY_MATCHED_CLAIMS","SUPPLEMENTARY_UNAVAILABLE")

def _bounded_count(value,maximum=1000000):
    return value if _count(value) and value<=maximum else None

def _distinct_stock_count(rows,maximum):
    if not isinstance(rows,list) or len(rows)>maximum:
        return None
    refs=[_ref(row) for row in rows]
    if any(ref is None or not re.fullmatch(r"INE[A-Z0-9]{9}",ref[2]) for ref in refs):
        return None
    return len(refs) if len({ref[2] for ref in refs})==len(refs) else None

def qualification_audit(overview,readiness=None,intraday=None):
    """Aggregate existing public evidence; never echo identifiers or unknown strings.

    A missing gate is not a passed gate. Audit coverage is separate from certification.
    """
    section_rows=_list(overview.get("sections"))
    def section(key):
        matches=[r for r in section_rows if isinstance(r,dict) and r.get("section")==key]
        return _obj(matches[0].get("result")) if len(matches)==1 and matches[0].get("status")=="READY" else {}
    stocks={}
    reports=_obj(_obj(overview.get("stock_qualification")).get("horizons"))
    reliability=_obj(_obj(overview.get("research_reliability")).get("horizons"))
    for horizon in DAILY_HORIZONS:
        report=_obj(reports.get(horizon))
        domains={domain:{state:0 for state in STOCK_GATE_STATES}|{"UNKNOWN":0} for domain in STOCK_DOMAINS}
        coverage={}
        for venue in ("NSE","BSE"):
            result=section(venue)
            group=_obj(_obj(result.get("horizons")).get(horizon))
            candidates=group.get("candidates")
            coverage[venue]={"eligible_history_count":_bounded_count(result.get("eligible_count")),
                             "horizon_eligible_histories":_bounded_count(_obj(_obj(result.get("history_coverage")).get(horizon)).get("eligible_histories")),
                             "watch_rows":len(candidates) if isinstance(candidates,list) and len(candidates)<=100 else None}
            if coverage[venue]["watch_rows"] is None:
                continue
            seen=set()
            for item in candidates:
                key=_ref(item)
                if key is None or key[0]!=venue or key in seen:
                    continue
                seen.add(key)
                decision=_obj(item.get("stock_qualification"))
                gates=_list(decision.get("gates"))
                for domain in STOCK_DOMAINS:
                    matched=[g for g in gates if isinstance(g,dict) and g.get("domain")==domain]
                    state=matched[0].get("status") if len(matched)==1 else None
                    domains[domain][state if state in STOCK_GATE_STATES else "UNKNOWN"]+=1
        prospective=_obj(reliability.get(horizon))
        selection=_obj(report.get("selection"))
        stocks[horizon]={"strict_watch_count":_distinct_stock_count(selection.get("watch_refs"),5),
            "preliminary_watch_count":_distinct_stock_count(selection.get("preliminary_watch_refs"),5),
            "market_coverage":coverage,"reviewed_count":_bounded_count(report.get("reviewed_count")),
            "qualified_count":_bounded_count(report.get("qualified_count")),"domain_counts":domains,
            "prospective_mature_watches":_bounded_count(prospective.get("selected_mature_watches")),
            "prospective_observed_outcomes":_bounded_count(prospective.get("observed_outcomes")),
            "prospective_distinct_isins":_bounded_count(prospective.get("distinct_observed_isins")),
            "prospective_matched_benchmark_outcomes":_bounded_count(_obj(prospective.get("benchmark_summary")).get("matched_outcomes")),
            "prospective_close_paths":_bounded_count(_obj(prospective.get("risk_path_summary")).get("observed_paths")),
            "historical_replay_observed_instruments":_bounded_count(_obj(_obj(_obj(overview.get("strategy_validation")).get("horizons")).get(horizon)).get("observed_instruments"))}
    funds={}
    for category in sorted(SECTIONS-{"NSE","BSE"}):
        result=section(category)
        historical=_obj(result.get("historical_coverage"))
        summary=_obj(result.get("qualification_counts"))
        evaluated=_bounded_count(summary.get("evaluated_count"),40)
        top=_bounded_count(summary.get("top_eligible_count"),40)
        growth=_bounded_count(summary.get("growth_eligible_count"),40)
        valid=evaluated is not None and top is not None and growth is not None and max(top,growth)<=evaluated
        def gap_counts(field,eligible):
            values=summary.get(field)
            if not valid or not isinstance(values,dict):
                return None
            withheld=evaluated-eligible
            if any(k not in FUND_GATES|{"UNKNOWN_GATE"} or type(v) is not int or not 1<=v<=withheld for k,v in values.items()):
                return None
            if (not withheld and values) or (withheld and sum(values.values())<withheld):
                return None
            return dict(values)
        shortlist=_obj(result.get("historical_research_shortlist"))
        rows=shortlist.get("items")
        historical_watch_count=None
        if isinstance(rows,list) and len(rows)<=5 and all(isinstance(row,dict) and
                row.get("qualified") is False and row.get("status")=="HISTORICAL_RESEARCH_ONLY" and
                isinstance(row.get("identifier"),str) and re.fullmatch(r"[1-9][0-9]{5,8}",row["identifier"])
                for row in rows) and len({row["identifier"] for row in rows})==len(rows):
            historical_watch_count=len(rows)
        funds[category]={"historical_research_watch_count":historical_watch_count,
            "history_sample_count":_bounded_count(historical.get("sample_count"),40),
            "history_eligible_count":_bounded_count(historical.get("eligible_count"),40),
            "evaluated_count":evaluated if valid else None,"top_eligible_count":top if valid else None,
            "growth_eligible_count":growth if valid else None,
            "top_missing_gate_counts":gap_counts("top_missing_gate_counts",top),
            "growth_missing_gate_counts":gap_counts("growth_missing_gate_counts",growth)}
    acquisition=_obj(_obj(_obj(readiness).get("research_jobs")).get("company_acquisition"))
    count_keys=("never_attempted","available","partial","unavailable","running","fresh_reports",
                "fresh_current_normalization","legacy_reports","due_legacy_reports")
    sample=_bounded_count(acquisition.get("sample_identities"),40000)
    company_counts={k:_bounded_count(_obj(acquisition.get("counts")).get(k),sample or 0)
                    for k in count_keys} if sample is not None else {k:None for k in count_keys}
    sections=("profile","ratios","income_statement","balance_sheet","cash_flow","shareholding","corporate_actions","competitors")
    company_audit={"sample_identities":sample,"due_sample":_bounded_count(acquisition.get("due_sample"),sample or 0) if sample is not None else None,
        "annual_archive_companies":_bounded_count(acquisition.get("annual_archive_companies"),sample or 0) if sample is not None else None,
        "counts":company_counts,
        "fresh_sections":{k:_bounded_count(_obj(acquisition.get("fresh_sections")).get(k),sample or 0) if sample is not None else None for k in sections}}
    q=_obj(_obj(intraday).get("qualification"))
    stocks["INTRADAY"]={k:_bounded_count(q.get(k)) for k in ("reviewed_count","review_required_count","qualified_count","unidentified_listing_count","cross_venue_company_count","conflicting_company_count")}
    screen=_obj(overview.get("steady_momentum"))
    strict=_obj(screen.get("strict_suggestions"))
    displayed=_distinct_stock_count(strict.get("items"),10)
    matched=_bounded_count(strict.get("matched_count"))
    if strict.get("qualification_eligible") is not False or displayed is None or matched is None or displayed!=min(matched,10) or strict.get("status")!=("JOINT_SCREEN_MATCHES" if matched else "NO_JOINT_SCREEN_MATCHES"):
        displayed=matched=None
    reported=_obj(screen.get("reported_suggestions"))
    reported_displayed=_distinct_stock_count(reported.get("items"),10)
    reported_matched=_bounded_count(reported.get("matched_count"))
    if reported.get("qualification_eligible") is not False or reported_displayed is None or reported_matched is None or reported_displayed!=min(reported_matched,10) or reported.get("status")!=("REPORTED_JOINT_MATCHES" if reported_matched else "NO_REPORTED_JOINT_MATCHES"):
        reported_displayed=reported_matched=None
    elite={"strict_joint_match_count":matched,"displayed_strict_suggestion_count":displayed,
           "reported_joint_match_count":reported_matched,"displayed_reported_suggestion_count":reported_displayed,
           "preliminary_business_match_count":_bounded_count(screen.get("matched_count"))}
    return {"status":"EVIDENCE_AUDIT_ONLY","stocks":stocks,"funds":funds,"elite":elite,"company_acquisition":company_audit,
            "notice":"Counts describe bounded existing snapshots; null means unavailable, not zero. No new data acquisition, investment recommendation or certification."}

ADVANCED_JOBS=("OFFICIAL_TRI_DOWNLOAD","OFFICIAL_AMC_FACTSHEETS","NSE_FINANCIAL_FILINGS",
    "FUND_AI_REVIEW","FUND_WATCH_OUTCOMES","FORWARD_EARNINGS_BASELINE","WATCH_OUTCOMES","STRATEGY_REPLAY")
def advanced_audit(readiness,overview,review,intraday):
    """Read-only bounded aggregate acceptance; distinguish contracts from evidence.
    No user rows, provider URLs, raw messages, IDs, symbols or money in output.
    """
    checks={};evidence={}
    def check(k,v):checks[k]="PASS" if v else "BLOCKED"
    d=_obj(overview.get("unified_decision"))
    companies=d.get("equity_companies")
    seen=set();observations=set();reviews=ai_count=0
    ok=(d.get("methodology")=="UNIFIED-DECISION-1" and d.get("status") in ("RESEARCH_CONTEXT_AVAILABLE","AWAITING_EVIDENCE")
        and isinstance(companies,list) and len(companies)<=55)
    if ok:
        for c in companies:
            c=_obj(c);isin=c.get("isin");rows=c.get("observations")
            if not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or isin in seen or c.get("qualified") is not False or not isinstance(rows,list) or not rows or len(rows)>20:
                ok=False;break
            seen.add(isin);required=reviewed=False
            for row in rows:
                row=_obj(row);key=_ref(row);h=row.get("horizon")
                if key is None or key[2]!=isin or h not in (*DAILY_HORIZONS,"ELITE") or (h,key) in observations or row.get("qualified") is not False or row.get("state") not in ("WATCH_ONLY","REVIEW_REQUIRED") or "FINAL_QUALIFICATION_VALIDATION_REQUIRED" not in _list(row.get("blockers")):
                    ok=False;break
                observations.add((h,key));required=required or row["state"]=="REVIEW_REQUIRED"
                count=_obj(row.get("ai")).get("reviewed_count")
                if count is not None and (type(count) is not int or not 1<=count<=5):ok=False;break
                reviewed=reviewed or count is not None
            if c.get("state")!=("REVIEW_REQUIRED" if required else "WATCH_ONLY") or c.get("ai_reviewed") is not reviewed:ok=False
            reviews+=required;ai_count+=reviewed
        counts=(d.get("equity_company_count"),d.get("equity_review_count"),d.get("ai_reviewed_company_count"))
        ok=ok and (counts==(len(companies),reviews,ai_count) or not companies and counts==(None,None,None))
    # Compare the projection with actual canonical selection, not its self-reported count.
    canonical=set();canonical_ok=True
    reports=_obj(_obj(overview.get("stock_qualification")).get("horizons"))
    for horizon in DAILY_HORIZONS:
        refs=_obj(_obj(reports.get(horizon)).get("selection")).get("watch_refs")
        if not isinstance(refs,list) or len(refs)>5:
            canonical_ok=False;continue
        keys=[_ref(r) for r in refs]
        if any(k is None for k in keys) or len(set(keys))!=len(keys):
            canonical_ok=False;continue
        canonical.update((horizon,key) for key in keys)
    projected={x for x in observations if x[0]!="ELITE"}
    check("canonical_decision_projection",canonical_ok and canonical==projected and
          d.get("canonical_projection_complete") is True and d.get("missing_canonical_watch_count")==0)
    check("unified_equity_decisions",ok)
    evidence["unified_company_count"]=_bounded_count(d.get("equity_company_count"),55) if ok else None
    evidence["ai_reviewed_company_count"]=_bounded_count(d.get("ai_reviewed_company_count"),55) if ok else None
    funds=d.get("fund_categories");seen_categories=set()
    fund_ok=isinstance(funds,list) and len(funds)<=len(SECTIONS)-2
    if fund_ok:
        for f in funds:
            f=_obj(f);cat=f.get("category");w=f.get("historical_watches")
            if cat not in SECTIONS-{"NSE","BSE"} or cat in seen_categories or not isinstance(w,list) or len(w)>5 or any(_obj(row).get("qualified") is not False for row in w):
                fund_ok=False;break
            seen_categories.add(cat)
            counts=[f.get(k) for k in ("reviewed_count","top_withheld_count","growth_withheld_count")]
            if not (all(x is None for x in counts) or all(_count(x) for x in counts) and max(counts[1:])<=counts[0]<=40):
                fund_ok=False;break
    check("unified_fund_decisions",fund_ok)
    holdings=review.get("holdings");summary=_obj(review.get("portfolio_reassessment"))
    portfolio_ok=isinstance(holdings,list) and _count(review.get("holding_count")) and review["holding_count"]==len(holdings)
    states={"REVIEW_REQUIRED":0,"WATCH_ONLY":0,"AWAITING_EVIDENCE":0}
    scored=0
    if portfolio_ok:
        for holding in holdings:
            h=_obj(holding);decision=_obj(h.get("unified_decision"));a=_obj(h.get("reassessment"));state=decision.get("state")
            mapping={"REASSESS_EVIDENCE":"REVIEW_REQUIRED","MONITOR_RESEARCH_ONLY":"WATCH_ONLY","COLLECT_EVIDENCE":"AWAITING_EVIDENCE"}
            if decision.get("scope")!="OWNER_LOCAL" or decision.get("methodology")!="UNIFIED-DECISION-1" or decision.get("qualified") is not False or a.get("qualified") is not False or state not in states or mapping.get(a.get("review_state"))!=state:
                portfolio_ok=False;break
            states[state]+=1
            score=a.get("score")
            if score is not None:
                if type(score) not in (int,float) or not 0<=score<=100 or a.get("status")!="PRELIMINARY_SCORE_ONLY":portfolio_ok=False;break
                scored+=1
            elif a.get("status")!="SCORE_WITHHELD":portfolio_ok=False;break
        portfolio_ok=portfolio_ok and summary.get("holding_count")==len(holdings) and summary.get("scored_count")==scored and summary.get("reassess_count")==states["REVIEW_REQUIRED"] and summary.get("monitor_count")==states["WATCH_ONLY"] and summary.get("evidence_needed_count")==states["AWAITING_EVIDENCE"]
    check("owner_local_reassessment",portfolio_ok)
    evidence["populated_portfolio_contract"]="OBSERVED" if portfolio_ok and holdings else "NOT_OBSERVED"
    session=_obj(intraday.get("unified_decision"))
    check("intraday_decision_scope",session.get("methodology")=="UNIFIED-DECISION-1" and session.get("scope")=="CURRENT_SESSION" and session.get("qualified") is False and session.get("state") in states)
    jobs=_list(_obj(readiness.get("research_jobs")).get("jobs"))
    check("advanced_jobs_registered",all(sum(_obj(j).get("job")==name for j in jobs)==1 for name in ADVANCED_JOBS))
    evidence["jobs"]={name:next((_obj(j).get("status") for j in jobs if _obj(j).get("job")==name and _obj(j).get("status") in ("PENDING","RUNNING","PASS_COMPLETED","WAITING_EVIDENCE","FAILED","DISABLED_OR_NOT_AUTHORIZED","INTERRUPTED")),None) for name in ADVANCED_JOBS}
    forward=_obj(overview.get("forward_earnings_validation"))
    check("forward_validation_contract",forward.get("methodology")=="QUARTER-PERSISTENCE-1" and forward.get("calibrated") is False and forward.get("status") in ("DISABLED_OR_NOT_AUTHORIZED","AWAITING_PUBLICATIONS","PROSPECTIVE_EXPERIMENT") and isinstance(forward.get("quarter_cohorts"),list))
    evidence["pending_earnings_publications"]=_bounded_count(forward.get("pending_count"),5000)
    calibration=_obj(overview.get("score_calibration"));horizons=_obj(calibration.get("horizons"))
    check("temporal_validation_contract",calibration.get("calibrated") is False and all(_obj(_obj(horizons.get(h)).get("temporal_diagnostics")).get("calibrated") is False for h in DAILY_HORIZONS))
    sources={}
    for section in _list(overview.get("sections")):
        section=_obj(section);cat=section.get("section")
        if cat not in SECTIONS-{"NSE","BSE"} or section.get("status")!="READY":continue
        r=_obj(section.get("result"));tri=_obj(r.get("official_tri_coverage"));amc=_obj(r.get("official_amc_coverage"))
        sources[cat]={"tri_available_count":_bounded_count(tri.get("available_count"),20),
                      "amc_matched_schemes":_bounded_count(amc.get("matched_schemes"),40)}
    evidence["official_fund_sources"]=sources
    return {"status":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED","checks":checks,
            "observed_evidence":evidence,"investment_qualification":"NOT_CERTIFIED",
            "notice":"Contract audit only. Empty or disabled evidence is not a verified provider or investment result."}

RECOVERY_FIELDS=("current_listings","deep_listings","adjusted_depth_listings","recoverable_missing","due_missing")
RECOVERY_COUNTS=("mapped_listings","mapped_companies","active_claims","expired_claims","failed_last_attempts","never_attempted","suspended_listings","protected_adjusted_listings")
GLOBAL_PUBLISHERS=("FRED","EIA","US_TREASURY","TWELVE_DATA","ECB","FED","BLS")
COMPANY_SECTIONS=("profile","ratios","income_statement","quarterly_income","balance_sheet","cash_flow","shareholding","corporate_actions","competitors")
def _date(value):
    try:
        day=date.fromisoformat(value)
        return day if day.isoformat()==value else None
    except (ValueError,TypeError):return None

def _timestamp(value):
    try:
        # Java Instant may carry nanoseconds. Normalize for older Python versions.
        import re
        normalized=re.sub(r"\.(\d+)(?=Z$|[+-]\d{2}:\d{2}$)",lambda m:"."+m[1][:6].ljust(6,"0"),value)
        stamp=datetime.fromisoformat(normalized.replace("Z","+00:00"))
        return stamp if stamp.tzinfo is not None else None
    except (ValueError,TypeError,AttributeError,OverflowError):return None

def recovery_audit(history,readiness,overview,providers,instant=None):
    """Validate aggregate contracts, not evidence sufficiency or source rights.

    Fixed output fields only: do not echo labels, symbols, provider messages,
    URLs, account data or credential/configuration values.
    """
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    history,readiness,overview,providers=map(_obj,(history,readiness,overview,providers))
    checks={};evidence={}
    def check(name,ok):checks[name]="PASS" if ok else "BLOCKED"
    rows=history.get("exchanges");market={}
    stamp=_timestamp(history.get("generated_at"))
    history_ok=(isinstance(rows,list) and len(rows)==2 and type(history.get("configured")) is bool
        and type(history.get("provider_blocked")) is bool and history.get("depth_target")==253
        and stamp is not None and abs((instant-stamp).total_seconds())<=300
        and _count(history.get("distinct_mapped_companies")))
    if history_ok:
        for row in rows:
            row=_obj(row);venue=row.get("exchange");mapped=row.get("mapped_listings")
            if venue not in ("NSE","BSE") or venue in market or not _count(mapped) or any(not _count(row.get(k)) or row[k]>mapped for k in RECOVERY_COUNTS):
                history_ok=False;break
            target=_date(row.get("target_session"))
            known=row.get("calendar_status")=="VERIFIED_PRIOR_REGULAR_SESSION"
            if known:
                if not target or not 1<=(today-target).days<=14 or any(not _count(row.get(k)) or row[k]>mapped for k in RECOVERY_FIELDS):
                    history_ok=False;break
                if not (row["due_missing"]<=row["recoverable_missing"]<=mapped-row["current_listings"] and row["adjusted_depth_listings"]<=row["deep_listings"]):
                    history_ok=False;break
            elif row.get("calendar_status")!="UNVERIFIED" or row.get("target_session") is not None or any(row.get(k) is not None for k in RECOVERY_FIELDS):
                history_ok=False;break
            market[venue]={"target_session":target.isoformat() if known else None,**{k:row.get(k) for k in RECOVERY_COUNTS+RECOVERY_FIELDS}}
            # Optional additive diagnostics for compatibility with older backends.
            # Never echo provider messages, credentials or unknown reason strings.
            adjusted=row.get("adjusted_acquisition_enabled")
            market[venue]["adjusted_acquisition_enabled"]=adjusted if type(adjusted) is bool else None
            for k in ("managed_adjusted_listings","independently_protected_adjusted_listings"):
                value=row.get(k)
                market[venue][k]=value if _count(value) and value<=mapped else None
            reasons={"INVALID_PRICE_WINDOW","INVALID_PRICE_BAR","INVALID_PRICE_DATE","INVALID_PRICE_OHLC",
                "INVALID_PRICE_OHLCV","DUPLICATE_PRICE_DATE","MISSING_TARGET_SESSION","ADJUSTED_WINDOW_NOT_AUTHORIZED",
                "ADJUSTED_WINDOW_CLAIM_LOST","ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE","ADJUSTED_WINDOW_WRITE_CONFLICT",
                "ADJUSTED_DATABASE_FAILURE","ADJUSTED_WINDOW_FAILED","NO_VALID_ADJUSTED_ROWS","PROVIDER_COOLDOWN","INTERRUPTED",
                "PROVIDER_HTTP_FAILED","UPSTOX_REAUTHORIZATION_REQUIRED","UPSTOX_ACCESS_OR_ENTITLEMENT_REJECTED",
                "PROVIDER_RATE_LIMITED","PROVIDER_TEMPORARY_FAILURE","PROVIDER_TRANSPORT_FAILURE"}
            failures=row.get("adjusted_failure_counts")
            market[venue]["adjusted_failure_counts"]=None if not isinstance(failures,list) else {
                f["reason"]:f["listings"] for f in failures if isinstance(f,dict) and isinstance(f.get("reason"),str)
                and f["reason"] in reasons and _count(f.get("listings")) and f["listings"]<=mapped}
        if history_ok:
            counts=[v["mapped_companies"] for v in market.values()]
            history_ok=max(counts)<=history["distinct_mapped_companies"]<=sum(counts)
    check("history_recovery_contract",history_ok)
    evidence["history"]={"exchanges":market,"configured":history["configured"],"provider_blocked":history["provider_blocked"],
        "distinct_mapped_companies":history["distinct_mapped_companies"]} if history_ok else None

    jobs=_obj(readiness.get("research_jobs"))
    company=_obj(jobs.get("company_acquisition"));sample=company.get("sample_identities")
    company_ok=company.get("status")=="DISABLED_OR_NOT_AUTHORIZED"
    company_evidence=None
    if company.get("status")=="LOCAL_ACQUISITION_AUDIT":
        counts=_obj(company.get("counts"));primary=company.get("primary_identities")
        fip=company.get("fip_priority_identities");due=company.get("due_fip_priority")
        company_ok=(all(_count(v) for v in (sample,primary,fip,due,company.get("due_sample"),company.get("due_primary")))
            and fip<=10 and due<=fip<=primary and company["due_sample"]<=sample and company["due_primary"]<=primary
            and type(company.get("global_company_cooldown")) is bool
            and all(_count(counts.get(k,0)) and counts.get(k,0)<=sample for k in ("fresh_reports","fresh_current_normalization","incremental_reports")))
        if company_ok:
            company_evidence={"sample_identities":sample,"primary_identities":primary,"fip_priority_identities":fip,"due_fip_priority":due,
                "fresh_reports":counts.get("fresh_reports",0),"incremental_reports":counts.get("incremental_reports",0)}
            company_ok=company_evidence["incremental_reports"]<=company_evidence["fresh_reports"]<=sample
    check("company_recovery_contract",company_ok)
    evidence["company"]=company_evidence if company_ok else None

    funds=_obj(jobs.get("fund_disclosure_acquisition"))
    fund_ok=funds.get("status") in ("DISABLED_OR_NOT_AUTHORIZED","NO_SNAPSHOT")
    fund_evidence=None
    if funds.get("status") in ("LAST_SUCCESSFUL_SECONDARY_FILE","STALE_SECONDARY_FILE"):
        total=funds.get("stored_scheme_count");fields=_obj(funds.get("fresh_field_counts"))
        allowed=("aum_cr_all_plans","benchmark","riskometer","ter_percent","base_expense_percent","fund_managers","exit_load")
        fund_ok=(_count(total) and total>0 and isinstance(funds.get("source_counts"),dict)
                 and isinstance(funds.get("fresh_field_counts"),dict) and all(k in allowed and _count(v) and v<=total for k,v in fields.items())
                 and (funds["status"]!="STALE_SECONDARY_FILE" or not fields))
        if fund_ok:fund_evidence={"stored_scheme_count":total,"fresh_field_counts":{k:fields[k] for k in allowed if k in fields},
                                  "fresh_snapshot":funds["status"]=="LAST_SUCCESSFUL_SECONDARY_FILE"}
    check("fund_disclosure_recovery_contract",fund_ok)
    evidence["fund_disclosures"]=fund_evidence

    # Optional additive diagnostics. Project only fixed status enums/counts.
    sources=_obj(jobs.get("official_fund_acquisition"))
    if sources:
        ter=_obj(sources.get("ter"));tri=_obj(sources.get("tri"))
        status_allow={"DISABLED_OR_NOT_AUTHORIZED","AWAITING_CURRENT_MAPPED_RESPONSE","CURRENT_MAPPED_RESPONSES",
            "AWAITING_AUTHORIZED_SOURCE","AWAITING_CURRENT_TRI","CURRENT_TRI_AVAILABLE","UNAVAILABLE"}
        crosswalk_allow={"NOT_ENABLED","MISSING_AUTHORIZED_CROSSWALK","INVALID_OR_STALE_CROSSWALK","AUTHORIZED_OPERATOR_CROSSWALK_LOADED","AUTHORIZED_DOCUMENT_CROSSWALK_LOADED","AWAITING_AUTHORIZED_SCHEME_DOCUMENTS"}
        attempt_allow={"RUNNING","AVAILABLE","NO_CURRENT_MATCHES","NO_PRIOR_MATCHES","UNAVAILABLE"}
        transport={"ACCESS_DENIED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED","TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE"}
        ter_errors=transport|{"RESPONSE_SIZE_INVALID","RESPONSE_ENVELOPE_INVALID","RESPONSE_PAGINATION_INCOMPLETE",
            "RESPONSE_AMC_OR_MONTH_MISMATCH","RESPONSE_SCHEME_IDENTITY_INVALID","RESPONSE_SCHEME_TYPE_MISMATCH",
            "RESPONSE_DATE_INVALID","RESPONSE_DATE_DUPLICATE","RESPONSE_COST_INVALID","RESPONSE_COST_COMPONENT_MISMATCH",
            "RESPONSE_NOT_JSON","RESPONSE_REQUIRED_FIELD_MISSING","RESPONSE_SCHEMA_OR_SCOPE_INVALID"}
        document_errors=transport|{"DOCUMENT_NOT_FOUND","PDF_RESPONSE_INVALID","IDENTITY_MISMATCH","EXTRACTION_FAILED"}
        local_tri=_obj(sources.get("local_tri"))
        evidence["official_fund_acquisition"]={
            "local_tri":{"status":local_tri.get("status") if local_tri.get("status") in ("DISABLED_OR_NOT_AUTHORIZED","AWAITING_LOCAL_CSV","LOCAL_CSV_AVAILABLE") else None,
                **{k:local_tri[k] for k in ("valid_index_count","invalid_count") if _count(local_tri.get(k))},
                "core_categories":{k:{"observations":v["observations"],"validated":v["validated"]}
                    for k,v in _obj(local_tri.get("core_categories")).items() if k in CORE_CATEGORIES and isinstance(v,dict)
                    and _count(v.get("observations")) and type(v.get("validated")) is bool},
                "qualified":False},
            "ter":{"status":ter.get("status") if ter.get("status") in status_allow else None,
                "crosswalk_status":ter.get("crosswalk_status") if isinstance(ter.get("crosswalk_status"),str) and ter.get("crosswalk_status") in crosswalk_allow else None,
                **{k:ter[k] for k in ("mapped_scheme_count","current_scheme_count","directory_lead_count","identity_count") if _count(ter.get(k))},
                "directory_status":ter.get("directory_status") if ter.get("directory_status") in ("NOT_ATTEMPTED","RUNNING","AVAILABLE","UNAVAILABLE") else None,
                "failure_counts":{k:v for k,v in _obj(ter.get("failure_counts")).items() if k in ter_errors and _count(v)},
                "ssd_failure_counts":{k:v for k,v in _obj(ter.get("ssd_failure_counts")).items() if k in document_errors and _count(v)},
                "ssd_attempt_counts":{k:v for k,v in _obj(ter.get("ssd_attempt_counts")).items() if k in {"RUNNING","AVAILABLE","UNAVAILABLE"} and _count(v)},
                "publisher_cooldown_active":ter.get("publisher_cooldown_active") if type(ter.get("publisher_cooldown_active")) is bool else None,
                "attempt_counts":{k:v for k,v in _obj(ter.get("attempt_counts")).items() if k in attempt_allow and _count(v)}},
            "tri":{"status":tri.get("status") if tri.get("status") in status_allow else None,
                **{k:tri[k] for k in ("configured_count","last_good_count","failed_count","expected_chunk_count","available_chunk_count","archived_chunk_count","failed_chunk_count","current_index_count") if _count(tri.get(k))},
                "failure_counts":{k:v for k,v in _obj(tri.get("failure_counts")).items() if k in ("ACCESS_DENIED","PUBLISHER_LOGIN_REQUIRED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED","TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","RESPONSE_SCHEMA_OR_SCOPE_INVALID") and _count(v)},
                "publisher_cooldown_active":tri.get("publisher_cooldown_active") if type(tri.get("publisher_cooldown_active")) is bool else None}}

    company_sources=_obj(jobs.get("official_company_acquisition"))
    if company_sources:
        lanes={}
        for name,lane in _obj(company_sources.get("lanes")).items():
            if name not in ("shareholding","quarterly","annual") or not isinstance(lane,dict):continue
            lanes[name]={"enabled":lane.get("enabled") if type(lane.get("enabled")) is bool else None,
                "fresh_receipts":lane.get("fresh_receipts") if _count(lane.get("fresh_receipts")) else None,
                "attempt_counts":{k:v for k,v in _obj(lane.get("attempt_counts")).items() if k in ("RUNNING","AVAILABLE","UNAVAILABLE") and _count(v)},
                "failure_counts":{k:v for k,v in _obj(lane.get("failure_counts")).items() if k in ("ACCESS_DENIED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED","TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","INDEX_INVALID_OR_INCOMPLETE","DOCUMENT_SCOPE_OR_RECONCILIATION_INVALID","FILING_REQUIRED_FIELDS_MASKED") and _count(v)}}
        evidence["official_company_acquisition"]={"lanes":lanes,"valuation_enabled":company_sources.get("valuation_enabled") if type(company_sources.get("valuation_enabled")) is bool else None}
    global_state=_obj(jobs.get("global_source_recovery"));global_rows=global_state.get("providers")
    global_ok=global_state.get("status")=="PERSISTED_GLOBAL_RECOVERY" and isinstance(global_rows,list) and len(global_rows)==len(GLOBAL_PUBLISHERS)
    states={}
    if global_ok:
        for row in global_rows:
            row=_obj(row);key=row.get("provider");state=row.get("state")
            if key not in GLOBAL_PUBLISHERS or key in states or state not in ("CLOSED","NOT_OBSERVED","OPEN","PROBE_IN_PROGRESS","RECOVERY_PROBE_DUE") or not _count(row.get("retry_after_seconds")):
                global_ok=False;break
            states[key]=state
    check("global_recovery_contract",global_ok)
    evidence["global_publishers"]=states if global_ok else None

    fallback=_obj(providers.get("fallback_observation"));n=fallback.get("observation_count")
    fallback_ok=(providers.get("automatic_fallback_available") is False and providers.get("streaming_verified") is False
        and type(providers.get("same_market_fallback_configured")) is bool and fallback.get("route")=="UPSTOX_TO_DHAN"
        and _count(n) and ((fallback.get("status")=="NOT_OBSERVED" and n==0 and fallback.get("last_observed_at") is None)
             or (fallback.get("status")=="PAST_VALIDATED_HTTP_FALLBACK" and n>0 and _timestamp(fallback.get("last_observed_at")) is not None)))
    check("fallback_provenance_contract",fallback_ok)
    evidence["fallback"]={"configured":providers["same_market_fallback_configured"],"past_observation_count":n} if fallback_ok else None

    archive=overview.get("historical_display");seen=set();total=0
    archive_ok=isinstance(archive,list) and len(archive)<=len(SECTIONS)
    section_rows={r.get("section"):r for r in _list(overview.get("sections")) if isinstance(r,dict) and isinstance(r.get("section"),str)}
    if archive_ok:
        for row in archive:
            row=_obj(row);key=row.get("section");observations=row.get("observations");stamp=_timestamp(row.get("generated_at"))
            equity=key in ("NSE","BSE")
            if (key not in SECTIONS or key in seen or row.get("status")!="HISTORICAL_DISPLAY_ONLY" or row.get("qualification_eligible") is not False
                or overview.get("enabled") is not True or row.get("current_status") not in ("READY","STALE","FAILED")
                or row.get("current_status")!=_obj(section_rows.get(key)).get("status")
                or row.get("metric")!=("20_SESSION_PRICE_CHANGE" if equity else "3_YEAR_CAGR")
                or stamp is None or not timedelta(0)<=instant-stamp<=timedelta(days=7)
                or not isinstance(observations,list) or not 1<=len(observations)<=5):
                archive_ok=False;break
            for item in observations:
                item=_obj(item);day=_date(item.get("observed_date"));value=item.get("value_percent")
                if (set(item)!={"label","observed_date","value_percent"} or not isinstance(item.get("label"),str)
                    or not 1<=len(item["label"])<=300 or day is None or not (1 if equity else 0)<=(stamp.astimezone(ZoneInfo("Asia/Kolkata")).date()-day).days<=(4 if equity else 7)
                    or type(value) not in (int,float) or not isfinite(value) or abs(value)>1e6):
                    archive_ok=False;break
            if not archive_ok:break
            seen.add(key);total+=len(observations)
    check("historical_display_isolation_contract",archive_ok)
    evidence["historical_display"]={"section_count":len(seen),"observation_count":total} if archive_ok else None
    return {"status":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED","checks":checks,
            "observed_evidence":evidence,"product_acceptance":"NOT_CERTIFIED",
            "notice":"Recovery contracts only. Unknown calendars, empty archives, disabled optional sources and zero observations are not evidence of working live acquisition."}

def result_acceptance(overview,review,instant=None):
    """Observe real current outputs, separately from read contracts and certification.

    Positive output is an acceptance observation, never a requirement to generate
    an investment pick in unsuitable market conditions. Counts only; no identities.
    """
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    sections={}
    duplicates=set()
    for row in _list(overview.get("sections")):
        if not isinstance(row,dict) or not isinstance(row.get("section"),str):continue
        key=row["section"]
        if key in sections:duplicates.add(key)
        sections[key]=row
    def current(key):
        row=_obj(sections.get(key))
        if key in duplicates or row.get("status")!="READY":return {}
        return _obj(row.get("result"))
    def equity_current(row):
        ref=_ref(row)
        if ref is None:return False
        coverage=_obj(current(ref[0]).get("discovery_coverage"))
        day=_date(row.get("as_of"))
        return (day is not None and 1<=(today-day).days<=4 and coverage.get("calendar_checked_on")==today.isoformat()
            and coverage.get("calendar_status")=="PUBLISHED_SESSION" and coverage.get("expected_session")==row.get("as_of"))
    screen=_obj(overview.get("steady_momentum"))
    elite={}
    for field,status,basis in (("strict_suggestions","JOINT_SCREEN_MATCHES","ADJUSTED"),("reported_suggestions","REPORTED_JOINT_MATCHES","RAW_UNADJUSTED")):
        report=_obj(screen.get(field));rows=report.get("items");count=_distinct_stock_count(rows,10);matched=_bounded_count(report.get("matched_count"))
        evidence_key="strict_fip_evidence" if basis=="ADJUSTED" else "reported_fip_evidence"
        expected="FIP_PRICE_MATCH" if basis=="ADJUSTED" else "REPORTED_PRICE_MATCH"
        valid=(overview.get("enabled") is True and report.get("qualification_eligible") is False and count is not None and matched is not None
            and count==min(matched,10) and report.get("status")== (status if matched else "NO_"+("REPORTED_" if basis!="ADJUSTED" else "")+"JOINT_SCREEN_MATCHES")
            and all(equity_current(row) and row.get("adjustment_status")==basis and row.get("status")=="SCREEN_MATCH_ONLY"
                and _obj(row.get(evidence_key)).get("status")==expected and _obj(row.get(evidence_key)).get("calendar_status")=="STORED_SESSIONS_MATCHED"
                and _obj(row.get(evidence_key)).get("as_of")==row.get("as_of")
                and _obj(row.get(evidence_key)).get("adjustment_status")==basis
                and _obj(row.get("governance_review")).get("findings",[])==[]
                and _obj(row.get("company_venue_context")).get("review_findings",[])==[] for row in rows))
        elite[field]=count if valid else None
    funds={}
    for category in ("LARGE_CAP","MID_CAP","SMALL_CAP"):
        r=current(category);history=_obj(r.get("historical_coverage"));s=_obj(r.get("historical_research_shortlist"));rows=s.get("items")
        day=_date(s.get("last_date"))
        valid=(overview.get("enabled") is True and s.get("methodology")=="MF-MATCHED-PEER-1" and s.get("category")==category
            and s.get("status")=="HISTORICAL_SHORTLIST_AVAILABLE" and day is not None and 0<=(today-day).days<=7
            and history.get("comparison_date")==s.get("last_date") and isinstance(rows,list) and 1<=len(rows)<=5
            and all(isinstance(v,dict) and isinstance(v.get("identifier"),str) and re.fullmatch(r"[1-9][0-9]{5,8}",v["identifier"])
                and v.get("qualified") is False and v.get("status")=="HISTORICAL_RESEARCH_ONLY" and v.get("nav_date")==s.get("last_date") for v in rows)
            and len({v["identifier"] for v in rows})==len(rows))
        funds[category]=len(rows) if valid else None
    observed_stock=any(type(n) is int and n>0 for n in elite.values())
    observed_fund=all(type(n) is int and n>0 for n in funds.values())
    holdings=review.get("holdings")
    n=review.get("holding_count")
    portfolio_ok=type(n) is int and n>=0 and isinstance(holdings,list) and len(holdings)==n
    # Do not require private holdings to exist; distinguish empty account.
    portfolio_state="NOT_APPLICABLE_EMPTY_PORTFOLIO" if portfolio_ok and not n else "OBSERVED" if portfolio_ok and n and any(isinstance(v,dict) and type(v.get("change_20_observations_percent")) in (int,float) and isfinite(v["change_20_observations_percent"]) for v in holdings) else "AWAITING_HISTORY"
    return {"status":"POPULATED_RESEARCH_OBSERVED" if observed_stock and observed_fund and portfolio_state!="AWAITING_HISTORY" else "AWAITING_POPULATED_RESEARCH",
        "strict_elite_count":elite["strict_suggestions"],"reported_elite_count":elite["reported_suggestions"],
        "core_fund_historical_watch_counts":funds,"portfolio_history_status":portfolio_state,
        "final_investment_qualification":"NOT_CERTIFIED",
        "notice":"Current descriptive output check only. A zero or absent match may be legitimate; never manufacture picks to satisfy this optional acceptance criterion."}

def analyst_acceptance(overview,review,instant=None):
    """Observe the actual decision layer, not the existence of its source modules."""
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    a=_obj(overview.get("investment_analyst"));o=_obj(review.get("investment_analysis"))
    stocks=a.get("stocks");funds=a.get("funds");holdings=review.get("holdings")
    stock_count=_distinct_stock_count(stocks,10)
    stock_ok=stock_count is not None and all(r.get("qualified") is False and r.get("tier") in ("ADJUSTED_JOINT","REPORTED_JOINT","BUSINESS_SCREEN","TECHNICAL_LEAD","MULTI_STRATEGY_RESEARCH")
        and isinstance(r.get("reasons"),list) and bool(r["reasons"]) and r.get("evidence_confidence") in ("LOW","LIMITED","MODERATE") for r in stocks)
    fund_counts={}
    for category in ("LARGE_CAP","MID_CAP","SMALL_CAP"):
        matches=[g for g in _list(funds) if isinstance(g,dict) and g.get("category")==category]
        items=matches[0].get("items") if len(matches)==1 else None
        ok=isinstance(items,list) and len(items)<=5 and all(isinstance(r,dict) and isinstance(r.get("identifier"),str)
            and re.fullmatch(r"[1-9][0-9]{5,8}",r["identifier"]) and r.get("qualified") is False
            and r.get("tier") in ("DRIVER_SUPPORTED","HISTORICAL_ONLY","DRIVER_REVIEW") and bool(r.get("reasons"))
            for r in items)
        fund_counts[category]=len(items) if ok and len({r["identifier"] for r in items})==len(items) else None
    public_ok=a.get("methodology")=="INVESTMENT-ANALYST-1" and a.get("research_date")==today and a.get("status") in ("RESEARCH_AVAILABLE","NO_SUPPORTED_CANDIDATES") and stock_ok and isinstance(funds,list) and bool(a.get("next_steps"))
    owner_ok=(o.get("methodology")=="OWNER-INVESTMENT-ANALYST-1" and o.get("scope")=="OWNER_LOCAL"
        and isinstance(holdings,list) and type(review.get("holding_count")) is int and review["holding_count"]==len(holdings)
        and o.get("holding_count")==len(holdings) and bool(o.get("next_steps"))
        and all(_obj(h.get("investment_analysis")).get("qualified") is False and bool(_obj(h.get("investment_analysis")).get("next_move")) for h in holdings if isinstance(h,dict))
        and all(isinstance(h,dict) for h in holdings))
    committee=_obj(a.get("committee"));model_count=_bounded_count(committee.get("reviewed_providers"),5)
    return {"status":"CONTRACTS_OBSERVED" if public_ok and owner_ok else "BLOCKED",
        "stock_candidates":stock_count if stock_ok else None,"core_fund_candidates":fund_counts,
        "owner_holding_decisions":len(holdings) if owner_ok else None,"model_reviews":model_count,
        "populated_outputs_observed":bool(public_ok and owner_ok and stock_count and all(fund_counts.values())),
        "investment_qualification":"NOT_CERTIFIED"}

def multi_strategy_acceptance(overview):
    a=_obj(overview.get("investment_analyst"));r=_obj(a.get("multi_strategy"))
    items=r.get("items")
    count=_distinct_stock_count(items,10)
    families={"QUALITY","VALUE","GROWTH","MOMENTUM","DEFENSIVE","SECTOR","REVERSAL"}
    observed=set()
    ok=count is not None and all(item.get("qualified") is False and item.get("status")=="RESEARCH_MATCH_ONLY"
        and isinstance(item.get("families"),list) and bool(item["families"])
        and all(f in families for f in item["families"]) and isinstance(item.get("strategies"),list)
        and bool(item["strategies"]) for item in items)
    if ok:
        for item in items:observed.update(item["families"])
    history=_obj(r.get("historical_validation"));prospective=_obj(r.get("prospective_validation"))
    replay_companies=_bounded_count(history.get("companies"),20000)
    tracked=sum(_bounded_count(_obj(v).get("published"),5000) or 0 for v in _obj(prospective.get("lanes")).values())
    # Lane counts are intentionally not presented as unique companies.
    return {"status":"CONTRACTS_OBSERVED" if ok and r.get("methodology")=="MULTI-STRATEGY-1" and r.get("qualified") is False else "BLOCKED",
        "research_candidates":count if ok else None,"represented_families":sorted(observed),
        "replay_companies":replay_companies,"paper_publication_lane_observations":tracked,
        "populated_results_observed":bool(ok and count and len(observed)>=2 and replay_companies and tracked),
        "investment_qualification":"NOT_CERTIFIED"}

def advanced_engine_acceptance(overview,review):
    """Redacted observation of integrated paths, never investment certification."""
    a=_obj(overview.get("investment_analyst"))
    stocks=[r for r in _list(a.get("stocks")) if isinstance(r,dict)]
    groups=[g for g in _list(a.get("funds")) if isinstance(g,dict)]
    funds=[r for g in groups for r in _list(g.get("items")) if isinstance(r,dict)]
    def thesis(r):
        t=_obj(r.get("research_thesis"))
        return t.get("status")=="CONDITIONAL_EVIDENCE_THESIS" and t.get("qualified") is False and bool(t.get("bull_case")) and bool(t.get("bear_case"))
    stock_plans=sum(bool(_obj(r.get("price_plan"))) for r in stocks)
    amount_scenarios=sum(len(_list(_obj(r.get("growth_outlook")).get("amount_scenarios")))==3 for r in stocks)
    fund_costs={}
    for category in ("LARGE_CAP","MID_CAP","SMALL_CAP"):
        fund_costs[category]=sum(_obj(r.get("fund_evidence")).get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED"
            for g in groups if g.get("category")==category for r in _list(g.get("items")) if isinstance(r,dict))
    required={"CHATGPT_PLAN","GEMINI","OLLAMA","GROQ"}
    providers=sorted({v for v in _list(_obj(a.get("committee")).get("reviewed_provider_ids")) if isinstance(v,str) and v in required})
    # Fixed status vocabulary only; never include raw prompts, exceptions or tokens.
    diagnostic_codes={"REVIEW_VALIDATED","REVIEW_PARTIAL","NO_VALID_DECISIONS","NO_VALID_GROUNDED_RESPONSE",
        "PROMPT_LIMIT_EXCEEDED","REVIEW_FAILED","BUDGET_EXHAUSTED","DISABLED",
        "AUTHENTICATION_FAILED","ACCESS_DENIED","PAYMENT_REQUIRED","RATE_LIMITED","MODEL_NOT_FOUND",
        "INVALID_PROVIDER_REQUEST","PROVIDER_TIMEOUT","PROVIDER_BUSY","PROVIDER_UNAVAILABLE",
        "INVALID_MODEL_RESPONSE","INVALID_RESEARCH_RESPONSE","UNSUPPORTED_CITATION",
        "PLAN_USAGE_LIMIT","PLAN_REAUTH_REQUIRED","PLAN_NOT_READY","PLAN_INCOMPLETE",
        "PLAN_REQUEST_FAILED","INVALID_PLAN_STREAM"}
    committee_diagnostics={p:v for p,v in _obj(_obj(a.get("committee")).get("provider_diagnostics")).items()
        if p in required and isinstance(v,str) and v in diagnostic_codes}
    receipts=sum(r.get("financial_facts_verified") is False for r in _list(_obj(a.get("source_discovery")).get("document_receipts")) if isinstance(r,dict))
    history=_obj(_obj(a.get("multi_strategy")).get("historical_validation"))
    channel_count=_bounded_count(history.get("turtle_channel_experiments"),20000)
    shared=_obj(history.get("shared_cash_channel_replay"))
    shared_count=_bounded_count(shared.get("companies"),12) if shared.get("status")=="DESCRIPTIVE_SHARED_CASH_REPLAY" and shared.get("qualified") is False else None
    valuations=sum(_obj(r.get("valuation_scenario")).get("status")=="OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO" and len(_list(_obj(r.get("valuation_scenario")).get("scenarios")))==3 for r in stocks)
    auto_counts={"FCFF":0,"FCFE":0}
    valuation_gaps={};both_models_count=0
    allowed_gaps={"REVIEWED_SOURCE_BASIS_REQUIRED","CURRENT_RAW_PRICE_REQUIRED","ANNUAL_FILING_REQUIRED","EXACT_SHARE_FILING_REQUIRED","SHARE_ACTION_RECONCILIATION_REQUIRED","CONFLICTING_DILUTED_SHARE_EVIDENCE","CASH_DEBT_RECONCILIATION_REQUIRED","REVIEWED_ASSUMPTIONS_REQUIRED","SCENARIO_INPUTS_INCOMPLETE"}
    for row in stocks:
        v=_obj(row.get("automated_valuation"))
        if v.get("status")=="RECONCILED_CONDITIONAL_SCENARIOS" and v.get("qualified") is False:
            observed=set()
            for model in auto_counts:
                m=_obj(_obj(v.get("models")).get(model))
                cases=_list(m.get("scenarios"))
                if m.get("status")=="OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO" and m.get("qualified") is False and [c.get("case") for c in cases if isinstance(c,dict)]==["BEAR","BASE","BULL"]:
                    auto_counts[model]+=1;observed.add(model)
            if observed==set(auto_counts):both_models_count+=1
        gaps={gap for gap in [v.get("reason"),*_list(v.get("missing_dependencies"))]
              if isinstance(gap,str) and gap in allowed_gaps}
        for gap in gaps:
            valuation_gaps[gap]=valuation_gaps.get(gap,0)+1
    def mandate_match(row):
        context = _obj(_obj(row.get("fund_evidence")).get("benchmark_context"))
        series = context.get("mandate_series_id")
        segments = _list(context.get("mandate_segments"))
        return (context.get("basis") == "MATCHED_MANDATE_TRI"
                and context.get("benchmark_scope") == "MANDATE_EFFECTIVE_HISTORY"
                and row.get("identifier") and row["identifier"] == context.get("mandate_scheme_code")
                and row.get("isin_growth") and row["isin_growth"] == context.get("mandate_isin")
                and isinstance(series, str) and re.fullmatch(r"[a-f0-9]{64}", series)
                and bool(segments) and _obj(segments[-1]).get("through_close") == row.get("nav_date"))

    benchmark_counts = {
        g["category"]: sum(bool(mandate_match(r)) for r in _list(g.get("items")) if isinstance(r, dict))
        for g in groups if g.get("category") in ("LARGE_CAP", "MID_CAP", "SMALL_CAP")
    }
    owner=_obj(review.get("investment_analysis"));stress=_obj(owner.get("stress_test"))
    stress_ok=stress.get("status")=="ILLUSTRATIVE_SHOCKS" and len(_list(stress.get("scenarios")))==3
    empty=owner.get("holding_count")==0 and owner.get("scope")=="OWNER_LOCAL"
    policy=_obj(a.get("decision_quality"))
    decision_counts=policy.get("counts")
    states=("PRIORITY_RESEARCH","EVIDENCE_INCOMPLETE","REVIEW_REQUIRED")
    quality_counts={k:0 for k in states}
    policy_ok=policy.get("methodology")=="FINAL-DECISION-QUALITY-1" and policy.get("qualified") is False and isinstance(decision_counts,dict)
    for r in stocks+funds:
        q=_obj(r.get("decision_quality"));state=q.get("state")
        if q.get("methodology")!="FINAL-DECISION-QUALITY-1" or q.get("qualified") is not False or state not in states:
            policy_ok=False;continue
        quality_counts[state]+=1
        if state!="PRIORITY_RESEARCH" and r.get("action") in ("RESEARCH_FOR_ENTRY","COMPARE_FOR_SIP"):policy_ok=False
    policy_ok=policy_ok and decision_counts==quality_counts
    blockers=[]
    if not policy_ok:blockers.append("FINAL_DECISION_POLICY_CONTRACT_REQUIRED")
    if not stocks or not all(thesis(r) for r in stocks):blockers.append("STOCK_THESIS_OUTPUT_REQUIRED")
    if not stock_plans:blockers.append("STOCK_RISK_SCENARIO_REQUIRED")
    if not amount_scenarios:blockers.append("STOCK_QUARTER_SCENARIO_REQUIRED")
    if not funds or not all(thesis(r) for r in funds):blockers.append("FUND_THESIS_OUTPUT_REQUIRED")
    if not all(fund_costs.values()):blockers.append("MATCHED_TER_IN_ALL_CORE_CATEGORIES_REQUIRED")
    if set(providers)!=required:blockers.append("FOUR_ACTUAL_PROVIDER_REVIEWS_REQUIRED")
    if not receipts:blockers.append("OFFICIAL_DOCUMENT_RECEIPT_REQUIRED")
    if not channel_count:blockers.append("CHANNEL_REPLAY_OBSERVATION_REQUIRED")
    if not shared_count or shared_count<2:blockers.append("SHARED_CASH_REPLAY_OBSERVATION_REQUIRED")
    if not valuations:blockers.append("SOURCE_BOUND_VALUATION_REQUIRED")
    if not all(benchmark_counts.get(k) for k in ("LARGE_CAP","MID_CAP","SMALL_CAP")):blockers.append("MATCHED_TRI_IN_ALL_CORE_CATEGORIES_REQUIRED")
    if not stress_ok and not empty:blockers.append("OWNER_STRESS_SCENARIO_REQUIRED")
    if any(r.get("qualified") is not False for r in stocks+funds):blockers.append("UNSUPPORTED_QUALIFICATION")
    return {"status":"INTEGRATED_OUTPUTS_OBSERVED" if not blockers else "AWAITING_INTEGRATED_OUTPUTS",
        "final_decision_state_counts":quality_counts,"final_decision_policy_observed":policy_ok,"stock_risk_scenarios":stock_plans,"stock_amount_scenarios":amount_scenarios,"source_bound_stock_valuations":valuations,"automated_valuation_models":auto_counts,"automated_valuation_blockers":valuation_gaps,
        "automated_valuation_company_count":both_models_count,"automated_valuation_acceptance":"OBSERVED" if both_models_count else "AWAITING_EVIDENCE","fund_matched_ter_counts":fund_costs,"fund_matched_tri_counts":benchmark_counts,
        "actual_review_providers":providers,"committee_provider_diagnostics":committee_diagnostics,"official_document_receipt_count":receipts,
        "turtle_channel_experiments":channel_count,"shared_cash_channel_companies":shared_count,"owner_stress_status":"OBSERVED" if stress_ok else "NOT_APPLICABLE_EMPTY_PORTFOLIO" if empty else "AWAITING_EVIDENCE",
        "blockers":blockers,"investment_qualification":"NOT_CERTIFIED"}


# Final integrated acceptance: independently project contracts and actual
# observations. Never return identities, amounts, prompts or raw error text.
OWNER_CHECKS={
    "owner_review_contract":{"PASS","BLOCKED"},"recorded_holdings":{"OBSERVED","NO_ACTION","BLOCKED"},
    "journal_lots":{"PROVISIONAL","BLOCKED"},"owner_cash_journal":{"PROVISIONAL","BLOCKED"},
    "sip_same_cash_comparison":{"PROVISIONAL","BLOCKED"},
    "gross_broker_executions":{"DEFERRED_OWNER_AUTHORIZATION"},
    "broker_folio_gross_cost":{"DEFERRED_OWNER_AUTHORIZATION"},
    "broker_settled_cash":{"DEFERRED_OWNER_AUTHORIZATION"},
    "statutory_tax_lots":{"BLOCKED"},"tax_qualified_after_cost_decisions":{"BLOCKED"}}
WORKFLOW_STAGES={"MARKET_AND_FUND_SCAN","EVIDENCE_RECOVERY","INDEPENDENT_MODEL_REVIEW",
    "FINAL_DECISION_POLICY","PERFORMANCE_PROTECTION","CONDITIONAL_CAPITAL_RESEARCH",
    "IMMUTABLE_OUTCOME_TRACKING","THESIS_REASSESSMENT"}
CORE_CATEGORIES=("LARGE_CAP","MID_CAP","SMALL_CAP")
def final_engine_audit(readiness,overview,review,capital,owner,instant=None):
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    checks={};evidence={};blockers=[]
    def check(name,condition):
        checks[name]="PASS" if condition else "BLOCKED"
    def observe(name,condition,reason):
        evidence[name]="OBSERVED" if condition else "NOT_OBSERVED"
        if not condition:blockers.append(reason)
    a=_obj(overview.get("investment_analyst"))
    current=(overview.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and overview.get("enabled") is True
        and a.get("methodology")=="INVESTMENT-ANALYST-1" and a.get("research_date")==today.isoformat()
        and readiness.get("actionable_recommendations_enabled") is False)
    check("current_public_research_contract",current)
    # Section completion is not broad market coverage. Require each exact venue
    # and report the local denominator separately in the existing recovery audit.
    scans=_obj(a.get("scan_status"));market=_obj(_obj(scans.get("stocks")).get("sections"))
    funds_scan=_obj(_obj(scans.get("core_funds")).get("sections"))
    observe("both_venue_current_scans",current and all(market.get(k)=="COMPLETE" for k in ("NSE","BSE")),
        "CURRENT_NSE_BSE_SCAN_EVIDENCE_REQUIRED")
    observe("core_fund_current_scans",current and all(funds_scan.get(k)=="COMPLETE" for k in CORE_CATEGORIES),
        "CURRENT_CORE_FUND_SCAN_EVIDENCE_REQUIRED")
    advanced=advanced_engine_acceptance(overview,review)
    observe("source_bound_fcff_and_fcfe",current and advanced["automated_valuation_acceptance"]=="OBSERVED",
        "SOURCE_RECONCILED_VALUATIONS_REQUIRED")
    observe("current_fund_ter_and_mandate_tri",current and all(advanced["fund_matched_ter_counts"].get(k,0)>0 and
        advanced["fund_matched_tri_counts"].get(k,0)>0 for k in CORE_CATEGORIES),"CORE_FUND_TER_AND_MANDATE_TRI_REQUIRED")
    # A model response on one row is not a review of the entire packet.
    committee=_obj(a.get("committee"));cov=_obj(committee.get("coverage"))
    n=_bounded_count(cov.get("packet_candidates"),15);all_n=_bounded_count(cov.get("all_configured_review_candidates"),15)
    local_n=_bounded_count(cov.get("local_risk_review_candidates"),15)
    providers=set(advanced["actual_review_providers"])
    complete_committee=(current and providers=={"CHATGPT_PLAN","GEMINI","OLLAMA","GROQ"}
        and n is not None and n>0 and all_n==local_n==n
        and all(_obj(cov.get("provider_candidate_counts")).get(p)==n for p in providers))
    observe("four_provider_packet_review",complete_committee,"COMPLETE_FOUR_PROVIDER_PACKET_REVIEW_REQUIRED")
    observe("official_document_receipt",current and advanced["official_document_receipt_count"]>0,
        "OFFICIAL_DOCUMENT_RECEIPT_REQUIRED")
    # Verify final gate shape and fail closed if any out-of-policy positive case
    # reaches the public eligibility list. No independent source claim is made.
    gate=_obj(a.get("capital_eligibility"));eligible=gate.get("eligible")
    issued=_timestamp(gate.get("issued_at"));expires=_timestamp(gate.get("expires_at"))
    gate_ok=(current and gate.get("methodology")=="CAPITAL-ELIGIBILITY-1" and gate.get("status") in ("EVALUATED","WITHHELD")
        and isinstance(eligible,list) and len(eligible)<=25
        and all(isinstance(v,str) and re.fullmatch(r"(?:S:INE[A-Z0-9]{9}|F:[1-9][0-9]{5,8})",v) for v in eligible)
        and len(set(eligible))==len(eligible) and issued is not None and expires is not None
        and issued<=instant<expires and expires<=issued+timedelta(minutes=10)
        and (gate.get("status")!="WITHHELD" or not eligible))
    allowed=set()
    policy=_obj(a.get("decision_quality"));protection=_obj(a.get("performance_protection"))
    held=_list(protection.get("held_scopes"));fund_holds=_list(policy.get("fund_allocation_holds"))
    if (gate_ok and gate.get("status")=="EVALUATED" and advanced["final_decision_policy_observed"]
        and policy.get("status") is None and not policy.get("forecast_allocation_hold")
        and protection.get("methodology")=="ALLOCATION-PROTECTION-1" and protection.get("qualified") is False
        and "EARNINGS" not in held and protection.get("status") in ("ACTIVE_HOLDS","NO_OBSERVED_HOLD")):
        groups=[("STOCK",_list(a.get("stocks")))]
        groups.extend((g.get("category"),_list(g.get("items"))) for g in _list(a.get("funds")) if isinstance(g,dict))
        seen=set();duplicates=set()
        for scope,rows in groups:
            for row in rows:
                if not isinstance(row,dict):continue
                stock=scope=="STOCK";identity=row.get("isin" if stock else "identifier")
                if not isinstance(identity,str):continue
                key=("S:" if stock else "F:")+identity
                if key in seen:duplicates.add(key)
                seen.add(key)
                quality=_obj(row.get("decision_quality"))
                if (scope in held or scope in fund_holds or (stock and policy.get("stock_allocation_hold"))
                    or quality.get("state")!="PRIORITY_RESEARCH" or quality.get("missing_checks")!=[]
                    or quality.get("adverse_findings")!=[] or row.get("qualified") is not False
                    or row.get("allocation_evidence_hold")):continue
                if stock and row.get("action")=="RESEARCH_FOR_ENTRY" and row.get("tier")=="ADJUSTED_JOINT":allowed.add(key)
                if not stock and scope in CORE_CATEGORIES and row.get("action")=="COMPARE_FOR_SIP" and row.get("tier")=="DRIVER_SUPPORTED":
                    benchmark=_obj(_obj(row.get("fund_evidence")).get("benchmark_context"))
                    if benchmark.get("basis")=="MATCHED_MANDATE_TRI" and benchmark.get("benchmark_scope")=="MANDATE_EFFECTIVE_HISTORY":allowed.add(key)
        allowed-=duplicates
    check("public_capital_gate",gate_ok and set(eligible)<=allowed)
    # Fresh redacted owner acceptance plus the new integrated capital-plan contract.
    owner_states=_obj(owner.get("checks"));stamp=_timestamp(owner.get("generated_at"))
    owner_ok=(owner.get("methodology")=="OWNER_LOCAL_ACCEPTANCE_V2" and owner.get("scope")=="OWNER_LOCAL_RESEARCH_ONLY"
        and owner.get("operating_mode")=="MANUAL_HOLDINGS" and owner.get("broker_verification")=="DEFERRED_OWNER_AUTHORIZATION"
        and owner.get("engineering_acceptance")=="NOT_EVALUATED_BY_OWNER_REPORT" and owner.get("status")=="BLOCKED"
        and stamp is not None and timedelta(0)<=instant-stamp<=timedelta(minutes=5)
        and set(owner_states)==set(OWNER_CHECKS)
        and all(isinstance(v,str) and v in OWNER_CHECKS[k] for k,v in owner_states.items())
        and (owner_states.get("owner_review_contract")=="PASS" or all(owner_states.get(k)=="BLOCKED" for k in
            ("recorded_holdings","journal_lots","owner_cash_journal","sip_same_cash_comparison"))))
    check("redacted_manual_owner_report",owner_ok)
    observe("current_manual_owner_review",owner_ok and owner_states.get("owner_review_contract")=="PASS",
        "CURRENT_OWNER_REVIEW_REQUIRED")
    plan=_obj(capital.get("plan"));planned=plan.get("planned");allocations=plan.get("allocations")
    active=capital.get("active");plan_expiry=_timestamp(capital.get("expiresAt"));plan_generated=_timestamp(capital.get("generatedAt"))
    plan_ok=(plan.get("methodology")=="OWNER-CAPITAL-6" and type(active) is bool and
        type(planned) is int and planned>=0 and isinstance(allocations,list) and len(allocations)<=25
        and all(isinstance(x,dict) and type(x.get("amount")) is int and x["amount"]>0 for x in allocations)
        and sum(x["amount"] for x in allocations)==planned)
    fresh_plan=(active is True and plan_generated is not None and plan_expiry is not None
        and plan_generated<=instant<plan_expiry<=plan_generated+timedelta(seconds=180))
    integrated=_obj(plan.get("portfolio_decision_review"))
    queue=integrated.get("queue")
    integrated_ok=(integrated.get("methodology")=="PORTFOLIO-DECISION-REVIEW-1" and integrated.get("scope")=="OWNER_LOCAL_RESEARCH_ONLY"
        and integrated.get("status") in ("REVIEW_AVAILABLE","CURRENT_OWNER_EVIDENCE_REQUIRED")
        and isinstance(queue,list) and len(queue)<=210 and all(isinstance(row,dict) and type(row.get("rank")) is int
            and row["rank"]==i+1 for i,row in enumerate(queue))
        and (integrated.get("status")!="CURRENT_OWNER_EVIDENCE_REQUIRED" or not queue))
    check("owner_capital_plan_contract",plan_ok and (not planned or fresh_plan and integrated_ok
        and integrated.get("status")=="REVIEW_AVAILABLE" and plan.get("status")=="CONDITIONAL_RESEARCH_BUDGET")
        and (not fresh_plan or integrated_ok))
    observe("integrated_portfolio_review",fresh_plan and integrated_ok and integrated.get("status")=="REVIEW_AVAILABLE",
        "CURRENT_INTEGRATED_PORTFOLIO_PLAN_REQUIRED")
    history=_obj(_obj(a.get("multi_strategy")).get("historical_validation"))
    fixed=_obj(history.get("shared_cash_fixed_lane_replay"));chron=_obj(fixed.get("chronological_validation"))
    windows=chron.get("complete_windows");selection=_obj(chron.get("selection"));evaluation=chron.get("evaluation")
    replay_ok=(fixed.get("methodology")=="SHARED-CASH-FIXED-LANES-2" and fixed.get("qualified") is False
        and chron.get("qualified") is False and chron.get("status") in ("INSUFFICIENT_DISJOINT_WINDOWS","DESCRIPTIVE_FROZEN_POLICY_EVALUATION")
        and type(windows) is int and 0<=windows<=8 and isinstance(evaluation,list))
    frozen=False
    if replay_ok and chron.get("status")=="DESCRIPTIVE_FROZEN_POLICY_EVALUATION":
        periods=[selection,*evaluation];previous=None;frozen=windows>=2 and len(periods)==windows
        for period in periods:
            start=_date(_obj(period).get("start"));end=_date(_obj(period).get("end"))
            if start is None or end is None or end<start or end>=today or (previous is not None and start<=previous):
                frozen=False;break
            previous=end
        frozen=frozen and chron.get("selected_policy") in ("CASH","MOMENTUM","REVERSAL","ALL_PRICE_LANES")
        replay_ok=replay_ok and frozen
    elif replay_ok:replay_ok=windows<2 and not evaluation
    check("chronological_replay_contract",not fixed or replay_ok)
    observe("shared_capital_chronological_validation",current and frozen,"DISJOINT_SHARED_CAPITAL_VALIDATION_REQUIRED")
    historical=_obj(a.get("long_history_validation"));as_issued=_obj(a.get("as_issued_policy_replay"))
    observe("authorized_long_history",current and historical.get("qualified") is False and historical.get("status")=="OPERATOR_ATTESTED_BASELINE_COMPARISON",
        "AUTHORIZED_LONG_HISTORY_REQUIRED")
    observe("as_issued_policy_replay",current and as_issued.get("qualified") is False and as_issued.get("status") in
        ("DESCRIPTIVE_AS_ISSUED_REPLAY","DESCRIPTIVE_CORRECTED_EXECUTION_REPLAY"),"AUTHORIZED_AS_ISSUED_REPLAY_REQUIRED")
    workflow=_obj(a.get("autonomous_workflow"));stages=workflow.get("stages")
    stage_ok=(current and workflow.get("methodology")=="AUTONOMOUS-WORKFLOW-1" and workflow.get("qualified") is False
        and isinstance(stages,list) and len(stages)==len(WORKFLOW_STAGES)
        and all(isinstance(s,dict) and isinstance(s.get("name"),str) and isinstance(s.get("status"),str)
            and ("observed" not in s or _count(s["observed"])) and ("total" not in s or _count(s["total"]) and
                _count(s.get("observed")) and s["observed"]<=s["total"]) for s in stages)
        and {s["name"] for s in stages}==WORKFLOW_STAGES)
    check("autonomous_workflow_contract",stage_ok)
    audit=_obj(a.get("daily_action_audit"))
    observe("scheduled_decision_observations",stage_ok and audit.get("status")=="OBSERVED_SCHEDULED_DAYS"
        and _count(audit.get("observed_days")) and audit["observed_days"]>0,"SCHEDULED_DECISION_OBSERVATIONS_REQUIRED")
    # Report observable personal-research functionality separately from
    # independently reviewed evidence and the conservative allocation gate.
    # Never promote an unsigned sensitivity into source-bound valuation counts.
    cash_models={"FCFF":0,"FCFE":0}
    for row in _list(a.get("stocks")) if current else []:
        if not isinstance(row,dict) or row.get("qualified") is not False:continue
        value=_obj(row.get("personal_cash_scenarios"))
        if (value.get("methodology")!="PERSONAL-CASH-SENSITIVITY-1"
                or value.get("status")!="HISTORICAL_CASH_INPUT_SENSITIVITY"
                or value.get("qualified") is not False or value.get("independently_reviewed") is not False
                or not isinstance(value.get("source_sha256"),str)
                or not re.fullmatch(r"[a-f0-9]{64}",value["source_sha256"])):continue
        for model in cash_models:
            item=_obj(_obj(value.get("models")).get(model))
            scenarios=_list(item.get("scenarios"))
            if (len(scenarios)==3 and all(isinstance(s,dict) for s in scenarios)
                    and [s.get("case") for s in scenarios]==["LOW","MIDDLE","HIGH"]
                    and all(type(s.get("discounted_cash_stream_cr")) in (int,float)
                        and 0<=s["discounted_cash_stream_cr"]<=1e15 for s in scenarios)):
                cash_models[model]+=1
    personal={
        "contract_status":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED",
        "market_scan":evidence["both_venue_current_scans"],
        "fund_scan":evidence["core_fund_current_scans"],
        "reported_cash_sensitivity_models":cash_models,
        "historical_price_research":evidence["shared_capital_chronological_validation"],
        "manual_owner_review":evidence["current_manual_owner_review"],
        "integrated_portfolio_review":evidence["integrated_portfolio_review"],
        "benchmark_comparison":evidence["current_fund_ter_and_mandate_tri"],
        "model_review":evidence["four_provider_packet_review"],
        "notice":"Observed local research outputs only; a successful scan is not full coverage, and an unsigned sensitivity is not a reviewed fair value. The original certification and allocation checks are unchanged."}
    return {"methodology":"ATLAS-FINAL-ENGINE-AUDIT-1","contract_status":"PASS" if all(v=="PASS" for v in checks.values()) else "BLOCKED",
        "evidence_status":"OBSERVED" if not blockers else "BLOCKED","checks":checks,"observations":evidence,
        "personal_research_readiness":personal,
        "owner_plan_availability":next((state for state in ("MANDATE_REQUIRED","MANDATE_REVOKED","SCHEDULER_DISABLED","AWAITING_CURRENT_PLAN","MANDATE_INVALID_OR_EXPIRED","PLAN_METHOD_CHANGED","PLAN_EXPIRED_OR_INVALID","OWNER_INPUT_REVISION_CHANGED","CURRENT_PLAN") if capital.get("availability")==state),"UNAVAILABLE"),
        "owner_manual_checks":{k:owner_states[k] for k in sorted(OWNER_CHECKS)} if owner_ok else {},
        "blockers":blockers,"broker_verification":"DEFERRED_OWNER_AUTHORIZATION",
        "investment_qualification":"NOT_CERTIFIED","product_acceptance":"NOT_CERTIFIED",
        "notice":"Observed contracts and bounded research outputs only. Independent statutory tax, complete source rights and coverage, mature effectiveness, exact-release CI and authenticated deployment/recovery remain separate gates. No private values or identifiers."}

def collect(request,include_qualification_audit=False,include_advanced_audit=False,include_recovery_audit=False,include_result_acceptance=False,include_analyst_audit=False,include_multi_strategy_audit=False,include_advanced_engine_audit=False,include_final_engine_audit=False,include_source_audit=False):
    readiness=request("/intelligence/api/v1/intelligence/data-readiness")
    overview=request("/intelligence/api/v1/intelligence/research/overview")
    review=request("/api/v1/portfolio/review")
    notifications=request("/intelligence/api/v1/intelligence/notifications/summary")
    intraday=request("/api/v1/market-data/intraday-research")
    personal=request("/api/v1/research-workspace/notifications/summary")
    journal=request("/intelligence/api/v1/intelligence/journal")
    result=assess(readiness,overview,review)
    workflows=assess_workflows(readiness,overview,review,notifications)
    result["workflow_runtime"]=workflows["workflow_runtime"]
    result["investment_qualification"]=workflows["investment_qualification"]
    result["checks"].update(workflows["checks"])
    final=assess_final_contracts(intraday,personal,journal,review)
    result["checks"].update(final.pop("checks"))
    result.update(final)
    if include_advanced_audit:
        result["advanced_audit"]=advanced_audit(readiness,overview,review,intraday)
    if include_qualification_audit:
        result["qualification_audit"]=qualification_audit(overview,readiness,intraday)
    if include_result_acceptance:
        result["result_acceptance"]=result_acceptance(overview,review)
    if include_analyst_audit:
        result["analyst_acceptance"]=analyst_acceptance(overview,review)
    if include_multi_strategy_audit:
        result["multi_strategy_acceptance"]=multi_strategy_acceptance(overview)
    if include_advanced_engine_audit:
        result["advanced_engine_acceptance"]=advanced_engine_acceptance(overview,review)
    if include_recovery_audit:
        history=request("/api/v1/data-health/history-recovery")
        providers=request("/intelligence/api/v1/intelligence/data-hub/provider-adapters")
        result["recovery_audit"]=recovery_audit(history,readiness,overview,providers)
    if include_source_audit:
        # Reuse the authenticated readiness and overview already collected.
        # An independent archive failure must not erase the main report.
        try:
            from source_acceptance import assess_sources
            archive=request("/api/v1/data-health/exchange-archive")
            result["source_audit"]=assess_sources(readiness,overview,archive)
        except (RuntimeError,ValueError,TypeError,KeyError,AttributeError,ImportError):
            result["source_audit"]={"runtime":"BLOCKED","status":"SOURCE_DIAGNOSTIC_FAILED"}
    if include_final_engine_audit:
        # The existing owner acceptance POST is a read-only owner-authorized
        # diagnostic; it neither changes the portfolio nor contacts a broker.
        try:capital=request("/api/v1/portfolio/capital-plan")
        except (RuntimeError,ValueError,TypeError):capital={}
        try:owner=request("/api/v1/portfolio/acceptance","POST")
        except (RuntimeError,ValueError,TypeError):owner={}
        result["final_engine_audit"]=final_engine_audit(readiness,overview,review,capital,owner)
    if workflows["workflow_runtime"]!="PASS" or final["final_runtime"]!="PASS":
        result["runtime"]="BLOCKED"
    return result

HELD_DOMAINS=("price","history","corporate_actions","technical","annual","quarterly","business_quality",
              "financial_health","ownership","governance","sector_peers","valuation","announcements","news")
HELD_STATES={"FRESH","PARTIAL","PENDING","MISSING","STALE","STALE_CAPTURE","WITHHELD","UNAVAILABLE","IDENTITY_REQUIRED"}

def _held_market_ready(row,domains):
    price=_obj(row.get("price_evidence"))
    history=_obj(domains.get("history"))
    technical=_obj(domains.get("technical"))
    bars=_obj(history.get("data")).get("contiguous_bar_count")
    indicators=_obj(_obj(technical.get("data")).get("indicators"))
    mark=_obj(price.get("data")).get("amount_inr")
    return (all(v.get("status")=="FRESH" and isinstance(v.get("source"),str) and v["source"] and
                isinstance(v.get("as_of"),str) and v["as_of"] and
                isinstance(v.get("retrieved_at"),str) and v["retrieved_at"] for v in (price,history,technical))
            and type(mark) in (int,float) and isfinite(mark) and mark>0
            and type(bars) is int and bars>=200
            and all(type(indicators.get(k)) in (int,float) and isfinite(indicators[k])
                    for k in ("sma_200","rsi_14","atr_14","relative_volume_20")))

def held_stock_acceptance(request):
    """Compare signed-in manual holdings to the equity foundation using local data only."""
    from decimal import Decimal
    from collections import Counter
    source=request("/api/v1/portfolio/holdings")
    report=request("/api/v1/portfolio/held-stock-research")
    positions=report["holdings"]
    expected={r["id"]:r for r in source if r["asset_type"]=="EQUITY" and r["quantity"]>0}
    seen={r["id"] for r in positions}
    checks={"scope":report.get("scope")=="OWNER_LOCAL_HELD_EQUITY_ONLY" and report.get("methodology")=="HELD-STOCK-RESEARCH-1",
            "all_held_equities":seen==expected.keys() and len(seen)==len(positions),"position_math":True,
            "weight_and_totals":True,"domain_statuses":True}
    def close(actual,wanted):
        if wanted is None:return actual is None
        return type(actual) in (int,float) and isfinite(actual) and abs(Decimal(str(actual))-wanted)<=Decimal("0.0001")
    coverage={}
    delivered=market_ready=domains_with_evidence=0
    delivery_reasons=Counter()
    delivery_states={"DELIVERED","UNAVAILABLE","IDENTITY_REQUIRED"}
    safe_reasons={"RESEARCH_BRIDGE_NOT_CONFIGURED","RESEARCH_REQUEST_REJECTED","RESEARCH_BRIDGE_AUTHORIZATION_FAILED",
                  "RESEARCH_SERVICE_UNAVAILABLE","RESPONSE_TOO_LARGE","INVALID_RESEARCH_RESPONSE",
                  "RESEARCH_REQUEST_INTERRUPTED","HELD_RESEARCH_DISABLED","RESEARCH_PROFILE_MISSING",
                  "INVALID_RESEARCH_PROFILE","ACTIVE_LISTING_NOT_FOUND","AMBIGUOUS_OR_INCOMPLETE_LISTING",
                  "EXACT_LISTING_REQUIRED"}
    columns={"invested_inr":[], "verified_market_value_inr":[], "covered_unrealized_pl_inr":[],
             "covered_day_change_inr":[]}
    weights=[]
    for row in positions:
        saved=expected.get(row["id"])
        if not saved:
            checks["position_math"]=False
            continue
        quantity=Decimal(str(saved["quantity"]))
        avg=saved.get("average_cost")
        cost=quantity*Decimal(str(avg)) if avg is not None and avg>0 else None
        price=_obj(row.get("price_evidence"))
        marks=price.get("data") or {}
        amount=marks.get("amount_inr")
        mark=quantity*Decimal(str(amount)) if price.get("status")=="FRESH" and amount is not None else None
        pnl=mark-cost if mark is not None and cost is not None else None
        previous=marks.get("previous_close_inr")
        prior=Decimal(str(previous)) if mark is not None and previous is not None and previous>0 else None
        move=Decimal(str(amount))-prior if prior is not None else None
        change=quantity*move if move is not None else None
        weight=row.get("equity_weight_pct")
        weights.append((weight,mark))
        for column,value in zip(columns,(cost,mark,pnl,change)):
            if value is not None:columns[column].append(value)
        checks["position_math"] &= (close(row.get("quantity"),quantity) and close(row.get("invested_inr"),cost)
                                    and close(row.get("market_value_inr"),mark) and close(row.get("unrealized_pl_inr"),pnl)
                                    and close(row.get("unrealized_return_pct"),100*pnl/cost if pnl is not None else None)
                                    and close(row.get("day_change_inr"),change)
                                    and close(row.get("day_change_pct"),100*move/prior if move is not None else None))
        raw_states=_obj(row.get("evidence_status"))
        checks["domain_statuses"] &= raw_states.keys()==set(HELD_DOMAINS) and all(
            isinstance(state,str) and state in HELD_STATES for state in raw_states.values())
        states={key:state for key,state in raw_states.items() if key in HELD_DOMAINS and
                isinstance(state,str) and state in HELD_STATES}
        for key,state in states.items():
            coverage.setdefault(key,Counter())[state]+=1
        delivery=_obj(row.get("research_delivery"))
        research=_obj(row.get("research"))
        domains=_obj(research.get("domains"))
        profile_available=(delivery.get("status")=="DELIVERED" and
                           all(row.get(k) is not None and row[k]==research.get(k)
                               for k in ("instrument_id","isin","exchange")) and
                           domains.keys()==set(HELD_DOMAINS) and all(
                               isinstance(value,dict) and (key=="price" or states.get(key)==value.get("status"))
                               for key,value in domains.items()))
        if profile_available:
            delivered+=1
            market_ready+=_held_market_ready(row,domains)
            domains_with_evidence+=sum(value.get("status") in ("FRESH","PARTIAL") and bool(_obj(value.get("data")))
                                       for value in (price,*(domains[k] for k in HELD_DOMAINS if k!="price")))
        else:
            reason=delivery.get("reason")
            if delivery.get("status") not in delivery_states or not isinstance(reason,str) or reason not in safe_reasons:
                reason="RESEARCH_PROFILE_UNVERIFIED"
            delivery_reasons[reason]+=1
    summary=report.get("summary",{})
    totals={key:sum(values) if values else None for key,values in columns.items()}
    denominator=totals["verified_market_value_inr"]
    checks["weight_and_totals"]=all(close(summary.get(key),value) for key,value in totals.items()) and all(
        close(weight,100*mark/denominator if mark is not None and denominator else None) for weight,mark in weights)
    checks["domain_statuses"] &= coverage==report.get("coverage")
    runtime="PASS" if all(checks.values()) and expected else "BLOCKED"
    foundation_ready=runtime=="PASS" and market_ready==delivered==len(expected)
    statuses=Counter()
    for counts in coverage.values():
        statuses.update(counts)
    research_status="BLOCKED" if runtime!="PASS" or not domains_with_evidence else (
        "READY" if foundation_ready and statuses["FRESH"]==len(expected)*len(HELD_DOMAINS) else "PARTIAL_EVIDENCE")
    return {"runtime":runtime,"scope":"OWNER_LOCAL_HELD_EQUITY_ONLY","checks":checks,"equity_positions":len(expected),
            "domain_counts":coverage,"research_readiness":{"status":research_status,"foundation_ready":foundation_ready,
            "profiles_delivered":delivered,"market_ready_positions":market_ready,
            "domains_with_evidence":domains_with_evidence,"domain_status_totals":statuses,"delivery_blockers":delivery_reasons}}


def main():
    parser=argparse.ArgumentParser(description=__doc__,epilog="Separate public source modes: --source-acceptance or --review-packet (see source acceptance handoff).")
    parser.add_argument("--base-url",choices=BASES,default=BASES[0])
    parser.add_argument("--require-live",action="store_true",help="Require a fresh tick during an expected live trading session")
    parser.add_argument("--qualification-audit",action="store_true",help="Include redacted stock and fund evidence gap counts")
    parser.add_argument("--advanced-audit",action="store_true",help="Audit advanced decision and validation contracts; require them to pass")
    parser.add_argument("--recovery-audit",action="store_true",help="Audit recovery diagnostics and historical display isolation; require contracts to pass")
    parser.add_argument("--require-research-results",action="store_true",help="Require observed current Elite research, all three core fund categories and applicable portfolio history, not final qualification")
    parser.add_argument("--investment-analyst-audit",action="store_true",help="Verify current public and owner-local decision contracts; report actual populated output and model review counts separately")
    parser.add_argument("--require-analyst-results",action="store_true",help="Also require populated stock and all core fund decision lists and at least one current model review; absence may be legitimate")
    parser.add_argument("--require-multi-strategy-results",action="store_true",help="Require actual distinct company research across two families, replay and frozen paper publications; not certification")
    parser.add_argument("--require-advanced-engine-results",action="store_true",help="Require actual integrated scenarios, matched TER, four provider reviews, document receipts and channel replay; not investment certification")
    parser.add_argument("--require-automated-valuations",action="store_true",help="Require actual source-reconciled FCFF and FCFE scenario outputs; no certification")
    parser.add_argument("--final-engine-audit",action="store_true",help="Audit the six integrated modules and redacted manual-owner workflow; report evidence gaps separately")
    parser.add_argument("--full-acceptance",action="store_true",help="Run every research output, integrated workflow and recovery gate; add --require-live during market hours")
    parser.add_argument("--held-stock-research",action="store_true",help="Verify the signed-in held equity foundation and print only aggregate coverage")
    parser.add_argument("--held-stock-automation",action="store_true",help="Verify held-stock automation state and print only aggregate counts")
    parser.add_argument("--held-stock-decisions",action="store_true",help="Verify the signed-in decision plans and print only aggregate coverage")
    args=parser.parse_args()
    if args.held_stock_research and (args.full_acceptance or args.held_stock_decisions):
        parser.error("Run the held-stock research check separately")
    if args.full_acceptance:
        for flag in ("qualification_audit","advanced_audit","recovery_audit","require_research_results",
                     "investment_analyst_audit","require_analyst_results","require_multi_strategy_results",
                     "require_advanced_engine_results","require_automated_valuations","final_engine_audit"):
            setattr(args,flag,True)
    session=LocalSession(args.base_url)
    result=None
    def full_report():
        return collect(session.request,include_qualification_audit=args.qualification_audit,
            include_advanced_audit=args.advanced_audit,include_recovery_audit=args.recovery_audit,
            include_result_acceptance=args.require_research_results,
            include_analyst_audit=args.investment_analyst_audit or args.require_analyst_results,
            include_multi_strategy_audit=args.require_multi_strategy_results,
            include_advanced_engine_audit=args.require_advanced_engine_results or args.require_automated_valuations,
            include_final_engine_audit=args.final_engine_audit,include_source_audit=args.full_acceptance)
    try:
        # Keep stdout machine-readable when the report is redirected or piped.
        import sys
        print("Local ATLAS account email: ",end="",file=sys.stderr,flush=True)
        email=input().strip()
        password=getpass.getpass("Local ATLAS password: ")
        try:
            login=session.request("/api/v1/auth/login","POST",{"email":email,"password":password})
        finally:
            del password
        token=login.get("access_token")
        if not isinstance(token,str) or not token:raise RuntimeError("SESSION_TOKEN_MISSING")
        session.token=token
        del login,token
        session.request("/api/v1/auth/me")
        if args.held_stock_decisions:
            from held_stock_decision_acceptance import accept
            result=accept(session.request)
            if args.full_acceptance:
                try:
                    broad=full_report()
                    result["full_acceptance"]={"runtime":broad.get("runtime"),"live_feed":broad.get("live_feed"),
                        "stored_provider_evidence":broad.get("stored_provider_evidence"),
                        "final_evidence":_obj(broad.get("final_engine_audit")).get("evidence_status"),
                        "source_audit":_obj(broad.get("source_audit")).get("status"),
                        "advanced_evidence":_obj(broad.get("advanced_engine_acceptance")).get("status")}
                except (RuntimeError,ValueError,TypeError,KeyError,AttributeError):
                    result["full_acceptance"]={"runtime":"BLOCKED","reason":"LOCAL_ACCEPTANCE_REQUEST_OR_CONTRACT_FAILED"}
        elif args.held_stock_automation:
            from held_stock_automation_acceptance import accept
            result=accept(session.request)
        elif args.held_stock_research:
            result=held_stock_acceptance(session.request)
        else:
            result=full_report()
    except EOFError:
        print(json.dumps({"runtime":"BLOCKED","reason":"AUTHORIZED_LOCAL_OWNER_LOGIN_REQUIRED"}))
        return 1
    except (RuntimeError,ValueError,TypeError,KeyError,AttributeError):
        print(json.dumps({"runtime":"BLOCKED","reason":"LOCAL_ACCEPTANCE_REQUEST_OR_CONTRACT_FAILED"}))
        return 1
    finally:
        if session.token:
            try:session.request("/api/v1/auth/logout","POST")
            except (RuntimeError,ValueError):
                if result is not None:result["runtime"]="BLOCKED";result["checks"]["session_logout"]="BLOCKED"
            finally:session.token=None
    print(json.dumps(result,indent=2,sort_keys=True))
    if args.held_stock_automation:return 0 if result["runtime"]=="PASS" else 1
    if args.held_stock_research:return 0 if result["runtime"]=="PASS" and result["research_readiness"]["foundation_ready"] else 1
    if args.held_stock_decisions:
        if result["runtime"]!="PASS":return 1
        if not args.full_acceptance:return 0
        full=result["full_acceptance"]
        return 0 if (full["runtime"]=="PASS" and full.get("stored_provider_evidence")=="PASS"
            and full.get("final_evidence")=="OBSERVED" and full.get("source_audit")=="CAPABILITY_AUDIT_COMPLETED"
            and full.get("advanced_evidence")=="INTEGRATED_OUTPUTS_OBSERVED"
            and (not args.require_live or full.get("live_feed")=="OBSERVED")) else 1
    if args.final_engine_audit and result["final_engine_audit"]["contract_status"]!="PASS":return 1
    if args.full_acceptance and result["final_engine_audit"]["evidence_status"]!="OBSERVED":return 1
    if args.full_acceptance and (result.get("source_audit",{}).get("runtime")!="PASS" or result.get("source_audit",{}).get("status")!="CAPABILITY_AUDIT_COMPLETED"):return 1
    if args.require_advanced_engine_results and result["advanced_engine_acceptance"]["status"]!="INTEGRATED_OUTPUTS_OBSERVED":return 1
    if args.require_automated_valuations and result["advanced_engine_acceptance"]["automated_valuation_acceptance"]!="OBSERVED":return 1
    return 0 if result["runtime"]==result["stored_provider_evidence"]=="PASS" and (not args.require_live or result["live_feed"]=="OBSERVED") and (not args.advanced_audit or result["advanced_audit"]["status"]=="PASS") and (not args.recovery_audit or result["recovery_audit"]["status"]=="PASS") and (not args.require_research_results or result["result_acceptance"]["status"]=="POPULATED_RESEARCH_OBSERVED") and (not args.investment_analyst_audit or result["analyst_acceptance"]["status"]=="CONTRACTS_OBSERVED") and (not args.require_analyst_results or (result["analyst_acceptance"]["status"]=="CONTRACTS_OBSERVED" and result["analyst_acceptance"]["populated_outputs_observed"] and (result["analyst_acceptance"]["model_reviews"] or 0)>0)) and (not args.require_multi_strategy_results or (result["multi_strategy_acceptance"]["status"]=="CONTRACTS_OBSERVED" and result["multi_strategy_acceptance"]["populated_results_observed"])) else 1

if __name__=="__main__":
    import sys
    if "--source-acceptance" in sys.argv[1:] or "--review-packet" in sys.argv[1:]:
        from public_source_acceptance import main as public_main
        raise SystemExit(public_main())
    raise SystemExit(main())
