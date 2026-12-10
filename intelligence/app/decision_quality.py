"""Final decision-facing research policy, not investment certification.

Missing evidence is not a zero factor or a negative finding. Adverse evidence
cannot be outweighed by a high screen score or model agreement. No comparison
of scores across assets or evidence tiers, no probability or return estimates.
"""
from collections import Counter
from datetime import date
from math import isfinite
from . import fund_mandates

VERSION="FINAL-DECISION-QUALITY-1"
NOTICE="Evidence readiness and adverse findings, not return probability. Strongest cases remain conditional research; no execution or investment qualification."
def obj(x):return x if isinstance(x,dict) else {}
def rows(x):return x if isinstance(x,list) else []
def num(x,a,b):return type(x) in (int,float) and isfinite(x) and a<=x<=b
def fresh(day,today,lo,hi):
    try:return lo<=(today-date.fromisoformat(day)).days<=hi
    except (ValueError,TypeError):return False

def _status(row,checks,adverse):
    present=[k for k,v in checks.items() if v]
    missing=[k for k,v in checks.items() if not v]
    ai=obj(row.get("ai_review"))
    if ai.get("state") in ("DISAGREEMENT","DEFER_REVIEW"):adverse.append("INDEPENDENT_REVIEW_CAUTION")
    return {"methodology":VERSION,"state":"REVIEW_REQUIRED" if adverse else "PRIORITY_RESEARCH" if not missing else "EVIDENCE_INCOMPLETE",
        "supported_checks":present,"missing_checks":missing,"adverse_findings":sorted(set(adverse)),
        "evidence_checks_met":len(present),"evidence_checks_total":len(checks),
        "qualified":False,"notice":NOTICE}

def stock(row,today):
    f=obj(row.get("observed_facts"));g=obj(row.get("growth_outlook"));p=obj(row.get("price_plan"));v=obj(row.get("valuation_scenario"))
    reference=p.get("reference");stop=p.get("stop_scenario");target=p.get("target_scenario")
    risk_plan=all(num(x,.01,1e9) for x in (reference,stop,target,row.get("close"))) and stop<reference<target and abs(reference-row["close"])<=.0051
    pe=f.get("reported_pe");sector=f.get("reported_sector_pe")
    # Relative reported multiples are descriptive, not dated fair value.
    relative=num(pe,.01,40) and num(sector,.01,1e6)
    earnings=num(f.get("earnings_growth_percent"),10,100) and num(f.get("eps_growth_percent"),10,100)
    growth=num(g.get("revenue_yoy_percent"),-50,100) and num(g.get("profit_yoy_percent"),-50,100) and g.get("status")=="UNCALIBRATED_EARNINGS_SCENARIO"
    base=[x for x in rows(v.get("scenarios")) if isinstance(x,dict) and x.get("case")=="BASE"]
    valuation=(v.get("status")=="OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO" and v.get("qualified") is False and v.get("isin")==row.get("isin")
        and v.get("price_date")==row.get("as_of") and len(base)==1 and num(base[0].get("upside_downside_percent"),-1e6,1e6))
    checks={"CURRENT_COMPLETED_SESSION":fresh(row.get("as_of"),today,1,4),
        "ADJUSTED_JOINT_SCREEN":row.get("tier")=="ADJUSTED_JOINT",
        "REPORTED_EARNINGS_AND_EPS_GROWTH":earnings,
        "REPORTED_RELATIVE_VALUATION":relative,
        "OBSERVED_LIQUIDITY":num(f.get("median_daily_turnover_cr"),5,1e10),
        "VALID_PRICE_RISK_SCENARIO":risk_plan,
        "CURRENT_QUARTER_SCENARIO":growth,
        "SOURCE_BOUND_VALUE_SCENARIO":valuation}
    adverse=[]
    material=obj(row.get("material_disclosure_review"))
    if material.get("methodology")=="FINSIGHT-MATERIAL-REVIEW-1" and material.get("isin")==row.get("isin") and material.get("qualified") is False and material.get("status")=="REVIEW_REQUIRED":
        adverse.extend(v for v in rows(material.get("review_codes")) if v in ("OFFICIAL_DISCLOSURE_TOPIC_REVIEW","REVISED_INSIDER_DISCLOSURE_REVIEW","REPORTED_INSIDER_MARKET_DISPOSAL_REVIEW","OFFICIAL_GOVERNANCE_DECLARATION_REVIEW","INDEPENDENT_MATERIAL_EVENT_REVIEW"))
    if obj(row.get("alternate_source_review")).get("status")=="CONFLICT_REVIEW":
        adverse.append("CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE")
        checks["SOURCE_BOUND_VALUE_SCENARIO"]=False
    filing=obj(row.get("filing_context"))
    qsa=obj(row.get("qsa_financial_review"))
    if qsa.get("status")=="CONFLICT_REVIEW" and qsa.get("qualified") is False:
        checks["SOURCE_BOUND_VALUE_SCENARIO"]=False
        checks["CURRENT_QUARTER_SCENARIO"]=False
        adverse.extend(v for v in rows(qsa.get("codes")) if v in (
            "QSA_ANNUAL_RECONCILIATION_CONFLICT","QSA_QUARTERLY_RECONCILIATION_CONFLICT","QSA_AUDIT_OPINION_REVIEW"))
    if filing.get("status")=="CONFLICT_REVIEW":adverse.append("INDEPENDENT_FILING_CONFLICT")
    automated=obj(row.get("automated_valuation"))
    if automated.get("reason") in ("CONFLICTING_EXACT_ISSUER_EVIDENCE","CONFLICTING_ARCHIVE_FILING_EVIDENCE"):
        adverse.append("INDEPENDENT_FILING_CONFLICT")
        checks["SOURCE_BOUND_VALUE_SCENARIO"]=False
    for event in rows(row.get("issuer_filing_events")):
        if (event.get("status")=="CHANGED_FILING_DOCUMENT" and event.get("isin")==row.get("isin")
            and event.get("qualified") is False and event.get("methodology")=="ISSUER-FILING-LIFECYCLE-1"):
            # A freshly recalculated scenario may already be bound to this
            # exact changed receipt; an unrelated or old valuation may not.
            if event.get("source_sha256") not in rows(v.get("source_hashes")):
                adverse.append("CHANGED_FILING_REVIEW_REQUIRED")
                checks["SOURCE_BOUND_VALUE_SCENARIO"]=False
                break
    dated=obj(automated.get("capital_reconciliation"))
    if dated.get("same_period_conflicts") or automated.get("reason")=="CONFLICTING_REPORTED_CAPITAL_ACTIONS":
        adverse.append("CONFLICTING_REPORTED_CAPITAL")
        checks["SOURCE_BOUND_VALUE_SCENARIO"]=False
    capital=obj(automated.get("reported_share_checkpoints"))
    if (capital.get("status")=="CONFLICTING_REPORTED_PERIOD_CAPITAL"
            or automated.get("reason")=="CONFLICTING_DILUTED_SHARE_EVIDENCE"):
        adverse.append("CONFLICTING_REPORTED_CAPITAL")
    if filing.get("audit_opinion") in ("QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"):adverse.append("ISSUER_REPORTED_AUDIT_CAUTION")
    if row.get("regime_priority")=="CAUTION":adverse.append("ADVERSE_MATCHED_REGIME_STRATEGY_SAMPLE")
    if row.get("risk")=="HIGH":adverse.append("HIGH_HISTORICAL_PRICE_RISK")
    if relative and pe>sector:adverse.append("REPORTED_VALUATION_PREMIUM_REVIEW")
    if growth and min(g["revenue_yoy_percent"],g["profit_yoy_percent"])<=0:adverse.append("NONPOSITIVE_GROWTH_SCENARIO")
    if valuation and base[0]["upside_downside_percent"]<=0:adverse.append("BASE_VALUE_SCENARIO_NOT_ABOVE_REFERENCE")
    if not checks["CURRENT_COMPLETED_SESSION"]:adverse.append("STALE_PRICE_OBSERVATION")
    return _status(row,checks,adverse)

def fund(row,today):
    f=obj(row.get("fund_evidence"));g=obj(row.get("growth_outlook"));b=obj(f.get("benchmark_context"));facts=obj(row.get("observed_facts"))
    ter=f.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED" and num(f.get("ter_percent"),0,100) and fresh(f.get("ter_date"),today,0,7 if f.get("ter_basis") in ("AMFI_WEBSITE_OPERATOR_CROSSWALK","TRUSTED_PUBLISHER_DIRECT") else 90)
    tri = (bool(row.get("isin_growth")) and b.get("basis") == fund_mandates.BASIS
           and fund_mandates.valid_context(b, row.get("identifier"), row.get("nav_date"), row.get("isin_growth"))
           and num(b.get("three_year_difference_pp"), -1e6, 1e6) and num(b.get("rolling_outperformance_percent"), 0, 100))
    notice_conflicts=fund_mandates.notice_conflicts(b,f.get("reported_mandate_changes"),
        row.get("identifier"),row.get("isin_growth"),row.get("nav_date")) if tri else []
    notice_unavailable=f.get("mandate_notice_read_status")=="UNAVAILABLE"
    if notice_conflicts or notice_unavailable:tri=False
    growth=g.get("status")=="UNCALIBRATED_UNDERLYING_GROWTH_SCENARIO" and num(g.get("coverage_percent"),70,100.5) and all(num(g.get(k),-50,100) for k in ("revenue_yoy_percent","profit_yoy_percent"))
    checks={"CURRENT_NAV":fresh(row.get("nav_date"),today,0,7),
        "MATCHED_PEER_HISTORY":num(row.get("score"),50,100) and num(facts.get("historical_cagr_percent"),.00001,1e6),
        "OBSERVED_DOWNSIDE_AND_VOLATILITY":num(f.get("weekly_drawdown_percent"),-100,0) and num(f.get("annualized_volatility_percent"),0,1e6),
        "SUPPORTED_UNDERLYING_DRIVERS":row.get("tier")=="DRIVER_SUPPORTED",
        "CURRENT_UNDERLYING_SCENARIO":growth,"MATCHED_DATED_TER":ter,"MATCHED_TRI_HISTORY":tri}
    adverse=[]
    if obj(row.get("alternate_source_review")).get("status")=="CONFLICT_REVIEW":
        adverse.append("CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE")
    if row.get("tier")=="DRIVER_REVIEW":adverse.append("UNDERLYING_BUSINESS_REVIEW")
    if f.get("ter_status")=="CONFLICTING_SAME_DATE_TER":adverse.append("CONFLICTING_FUND_EXPENSE_EVIDENCE")
    if notice_conflicts:adverse.append("CONFLICTING_DATED_BENCHMARK_MANDATE")
    if notice_unavailable:adverse.append("BENCHMARK_NOTICE_LEDGER_UNAVAILABLE")
    if growth and min(g["revenue_yoy_percent"],g["profit_yoy_percent"])<=0:adverse.append("NONPOSITIVE_UNDERLYING_SCENARIO")
    if tri and b["three_year_difference_pp"]<0 and b["rolling_outperformance_percent"]<50:adverse.append("PERSISTENT_MATCHED_BENCHMARK_LAG")
    if not checks["CURRENT_NAV"]:adverse.append("STALE_NAV_OBSERVATION")
    return _status(row,checks,adverse)

def attach(report,today):
    """Call after AI attachment so index-based committee bindings stay stable."""
    if report.get("status")!="RESEARCH_AVAILABLE":return report
    stocks=rows(report.get("stocks"));groups=rows(report.get("funds"))
    counts=Counter()
    def apply(items,kind):
        for r in items:
            q=stock(r,today) if kind=="STOCK" else fund(r,today)
            r["decision_quality"]=q
            counts[q["state"]]+=1
            if kind=="STOCK" and r.get("action")=="RESEARCH_FOR_ENTRY":
                filing=obj(r.get("filing_context"));growth=obj(r.get("growth_outlook"))
                if filing.get("status")!="CORROBORATED_REPORTED_QUARTER" or not filing.get("period") or filing.get("period")!=growth.get("observed_quarter"):
                    r["allocation_evidence_hold"]="CURRENT_FORECAST_ANCHOR_FILING_REQUIRED"
                    r["action"]="WATCH_FOR_CONFIRMATION"
            # No positive override of the earlier action. Unknown evidence is
            # a watch, not a reason to manufacture a buy.
            if q["state"]=="REVIEW_REQUIRED":r["action"]="REVIEW_BEFORE_NEW_SIP" if kind=="FUND" else "WATCH_FOR_CONFIRMATION"
            elif q["state"]=="EVIDENCE_INCOMPLETE" and r.get("action") in ("RESEARCH_FOR_ENTRY","COMPARE_FOR_SIP"):r["action"]="WATCH_FOR_CONFIRMATION"
        # Stable within each evidence tier: no new performance score or cross-tier arithmetic.
        order={"PRIORITY_RESEARCH":0,"EVIDENCE_INCOMPLETE":1,"REVIEW_REQUIRED":2}
        tier_order={"ADJUSTED_JOINT":0,"REPORTED_JOINT":1,"BUSINESS_SCREEN":2,"MULTI_STRATEGY_RESEARCH":3,"TECHNICAL_LEAD":4,
                    "DRIVER_SUPPORTED":0,"HISTORICAL_ONLY":1,"DRIVER_REVIEW":2}
        items.sort(key=lambda r:(order[r["decision_quality"]["state"]],tier_order.get(r.get("tier"),99),-r["decision_quality"]["evidence_checks_met"]))
    apply(stocks,"STOCK")
    for g in groups:apply(rows(g.get("items")),"FUND")
    report["decision_quality"]={"methodology":VERSION,"counts":{k:counts[k] for k in ("PRIORITY_RESEARCH","EVIDENCE_INCOMPLETE","REVIEW_REQUIRED")},
        "qualified":False,"notice":NOTICE}
    model_review=obj(report.get("forecast_model_review"))
    baseline=next((m for m in rows(model_review.get("models")) if isinstance(m,dict) and m.get("model")=="PERSISTENCE"),{})
    if model_review.get("status")=="MATURE_MODEL_COMPARISON" and baseline.get("status")=="REVIEW_WEAK_BASELINE":
        report["decision_quality"]["forecast_allocation_hold"]="PERSISTENCE_BASELINE_WEAK_ON_MATURE_QUARTERS"
        for r in stocks:
            if r.get("action")=="RESEARCH_FOR_ENTRY":r["action"]="WATCH_FOR_CONFIRMATION"
        for group in groups:
            for r in rows(group.get("items")):
                if r.get("action")=="COMPARE_FOR_SIP":r["action"]="WATCH_FOR_CONFIRMATION"
    performance=obj(obj(report.get("decision_outcomes")).get("states")).get("PRIORITY_RESEARCH",{})
    if obj(performance).get("status")=="ADVERSE_OBSERVED_SAMPLE":
        report["decision_quality"]["stock_allocation_hold"]="ADVERSE_OBSERVED_PRIORITY_SAMPLE"
        for r in stocks:
            if r.get("action")=="RESEARCH_FOR_ENTRY":r["action"]="WATCH_FOR_CONFIRMATION"
        report["next_steps"]=["Observed priority stock cohort has nonpositive median net excess versus the matched price index. Defer new stock allocations and reassess the policy.",*rows(report.get("next_steps"))[1:]]
    if report["decision_quality"].get("forecast_allocation_hold"):
        report["next_steps"]=["Mature earnings persistence results warrant model reassessment. Defer allocations depending on the uncalibrated persistence scenario.",*rows(report.get("next_steps"))[1:]]
    if not counts["PRIORITY_RESEARCH"]:
        report["next_steps"]=["No complete priority-research case under the current evidence policy. Keep new capital uncommitted to these candidates; inspect the missing or adverse evidence first.",*rows(report.get("next_steps"))[1:]]
    return report
