"""Bounded multi-model decision review over the current public analyst report.

Models choose evidence-supported research priorities, not trades. No free model
prose is published; deterministic rules remain authoritative. Same provider
consent and budget as automatic AI review, no private input and no GET calls.
"""
from datetime import datetime,timedelta
from hashlib import sha256
import json
import re
from . import automatic_ai_review as ai, ai_failover
from .investment_analyst import obj, rows, num

VERSION="ANALYST-COMMITTEE-1"
EVIDENCE_POLICY="CONDITIONAL_VALUE_FILING_ADVERSARIAL_V7_FULL_PACKET"
NOTICE="Model judgments are conditional research priorities, not independently verified facts, return probabilities or order instructions. Disagreement is caution, not a vote to trade."
TIERS={"ADJUSTED_JOINT","REPORTED_JOINT","BUSINESS_SCREEN","TECHNICAL_LEAD","MULTI_STRATEGY_RESEARCH","DRIVER_SUPPORTED","HISTORICAL_ONLY","DRIVER_REVIEW"}
REASONS={
 "JOINT_SCREEN":"Joint price and reported business screen supports further review.",
 "BUSINESS_SCREEN":"Reported business evidence supports investigation.",
 "STRATEGY_MATCH":"Independent fixed-rule strategy evidence supports further investigation, not a validated trade.",
 "GROWTH_AND_VALUATION":"Reported earnings growth and relative P/E support investigation; valuation date unverified.",
 "VALUATION_CAUTION":"Reported relative P/E is above the reported sector multiple; verify valuation.",
 "HISTORICAL_PEERS":"Historical peer comparison supports further investigation.",
 "GROWTH_DRIVERS":"Reported underlying growth drivers support further review.",
 "POSITIVE_SCENARIO":"Uncalibrated earnings scenario is positive; verify assumptions.",
 "NEGATIVE_SCENARIO":"Uncalibrated earnings scenario indicates potential weakness.",
 "HIGH_HISTORICAL_RISK":"Observed price or peer-relative downside warrants caution.",
 "ADJUSTMENT_UNKNOWN":"Price adjustment is not independently verified.",
 "DRIVER_RISK":"Reported underlying-business evidence requires review.",
 "LIMITED_EVIDENCE":"Missing independent evidence limits the conclusion.",
 "CONFLICTING_TER":"Conflicting reported expense evidence prevents an informed new SIP comparison.",
 "CONDITIONAL_VALUE_DOWNSIDE":"The operator-reviewed base valuation scenario is below the recorded reference price; verify assumptions.",
 "BENCHMARK_LAG":"Matched historical TRI comparison shows lag; verify the benchmark mandate and future thesis.",
 "FILING_CONFLICT":"Issuer/provider quarter reconciliation contains a discrepancy.",
 "REGIME_CAUTION":"Recent matched regime-specific strategy outcome evidence warrants caution.",
}
def pack(report):
    if report.get("status")!="RESEARCH_AVAILABLE":return {}
    out={}
    def add(key,row,group,identity):
        tier=row.get("tier")
        if tier not in TIERS or row.get("qualified") is not False:return
        score=row.get("score");g=obj(row.get("growth_outlook"))
        risk=row.get("risk") or row.get("relative_risk")
        risk=risk if risk in ("LOW","MEDIUM","HIGH","ABOVE_PEER_MEDIAN_DOWNSIDE","AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE") else None
        scenario=[g.get("revenue_yoy_percent"),g.get("profit_yoy_percent")]
        if not all(num(v,-50,100) for v in scenario):scenario=None
        raw=obj(row.get("observed_facts"))
        bounds={"earnings_growth_percent":(10,100),"eps_growth_percent":(10,100),"sales_growth_percent":(5,10000),
            "reported_pe":(.0001,40),"reported_sector_pe":(.0001,1e6),"median_daily_turnover_cr":(5,1e10),
            "atr_percent":(.01,5),"return_60_percent":(-100,100),"historical_cagr_percent":(.00001,1e6),
            "joint_coverage_weight_percent":(70,100.5),"joint_growth_weight_percent":(0,100.5),"review_weight_percent":(0,100.5),"piotroski_score":(0,9),"qmj_style_percentile":(0,100),
            "historical_beta":(-100,100),"earnings_surprise_percent":(5,100),"historical_profit_growth_to_pe_proxy":(0,1.5),
            "quarterly_profit_growth_percent":(10,100),"quarterly_growth_acceleration_pp":(2,100)}
        facts={k:round(raw[k],4) for k,(lo,hi) in bounds.items() if num(raw.get(k),lo,hi)}
        allowed=["LIMITED_EVIDENCE"]
        fund=obj(row.get("fund_evidence"));benchmark=obj(fund.get("benchmark_context"))
        valuation=obj(row.get("valuation_scenario"))
        base=[x for x in rows(valuation.get("scenarios")) if isinstance(x,dict) and x.get("case")=="BASE"]
        if group=="EQUITY" and valuation.get("status")=="OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO" and valuation.get("isin")==identity and valuation.get("qualified") is False and len(base)==1 and num(base[0].get("upside_downside_percent"),-1e6,1e6):
            facts["conditional_valuation_upside_percent"]=base[0]["upside_downside_percent"]
            if facts["conditional_valuation_upside_percent"]<0:allowed.append("CONDITIONAL_VALUE_DOWNSIDE")
        if group=="EQUITY":
            if (obj(row.get("filing_context")).get("status")=="CONFLICT_REVIEW"
                    or obj(row.get("alternate_source_review")).get("status")=="CONFLICT_REVIEW"
                    or obj(row.get("qsa_financial_review")).get("status")=="CONFLICT_REVIEW"
                    or obj(row.get("automated_valuation")).get("reason") in
                        ("CONFLICTING_EXACT_ISSUER_EVIDENCE","CONFLICTING_ARCHIVE_FILING_EVIDENCE","CONFLICTING_DILUTED_SHARE_EVIDENCE")):
                allowed.append("FILING_CONFLICT")
            if row.get("regime_priority")=="CAUTION":allowed.append("REGIME_CAUTION")
        if group!="EQUITY":
            if fund.get("ter_status")=="CONFLICTING_SAME_DATE_TER":allowed.append("CONFLICTING_TER")
            if num(fund.get("ter_percent"),0,100) and fund.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED":facts["reported_ter_percent"]=fund["ter_percent"]
            if benchmark.get("basis") in ("MATCHED_MANDATE_TRI","MATCHED_LOCAL_TRI_EXPORT","MATCHED_AUTHORIZED_DIRECT_TRI_CSV","MATCHED_AUTHORIZED_WEBSITE_TRI") and num(benchmark.get("three_year_difference_pp"),-1e6,1e6):
                facts["matched_tri_difference_pp"]=benchmark["three_year_difference_pp"]
                if facts["matched_tri_difference_pp"]<0:allowed.append("BENCHMARK_LAG")
        if tier in ("ADJUSTED_JOINT","REPORTED_JOINT","BUSINESS_SCREEN") and all(k in facts for k in ("earnings_growth_percent","reported_pe","reported_sector_pe")):
            if facts["reported_pe"]<=facts["reported_sector_pe"] and facts["earnings_growth_percent"]>=15:allowed.append("GROWTH_AND_VALUATION")
            elif facts["reported_pe"]>facts["reported_sector_pe"]:allowed.append("VALUATION_CAUTION")
        if tier=="ADJUSTED_JOINT":allowed.append("JOINT_SCREEN")
        if tier=="REPORTED_JOINT":allowed.extend(["JOINT_SCREEN","ADJUSTMENT_UNKNOWN"])
        if tier=="BUSINESS_SCREEN":allowed.append("BUSINESS_SCREEN")
        if tier=="MULTI_STRATEGY_RESEARCH":allowed.append("STRATEGY_MATCH")
        if tier in ("DRIVER_SUPPORTED","HISTORICAL_ONLY","DRIVER_REVIEW"):allowed.append("HISTORICAL_PEERS")
        if tier=="DRIVER_SUPPORTED":allowed.append("GROWTH_DRIVERS")
        if tier=="DRIVER_REVIEW":allowed.append("DRIVER_RISK")
        if risk in ("HIGH","ABOVE_PEER_MEDIAN_DOWNSIDE"):allowed.append("HIGH_HISTORICAL_RISK")
        if scenario and min(scenario)>0:allowed.append("POSITIVE_SCENARIO")
        if scenario and min(scenario)<0:allowed.append("NEGATIVE_SCENARIO")
        out[key]={"identity":identity,"group":group,"tier":tier,"date":row.get("as_of",row.get("nav_date")),
            "score":score if num(score,0,100) else None,"risk":risk,"earnings_scenario":scenario,"facts":facts,"strategy_families":[v for v in rows(row.get("strategy_families")) if v in ("QUALITY","VALUE","GROWTH","MOMENTUM","DEFENSIVE","SECTOR","REVERSAL")],
            "allowed_reasons":allowed}
    # Selection stays rank-bounded; stable aliases prevent display-order
    # changes from invalidating a review of the same exact selected evidence.
    stocks=[r for r in rows(report.get("stocks"))[:6] if isinstance(r,dict) and re.fullmatch(r"INE[A-Z0-9]{9}",str(r.get("isin","")))]
    for i,r in enumerate(sorted(stocks,key=lambda r:r["isin"])):
        if sum(x["isin"]==r["isin"] for x in stocks)==1:add("S"+str(i+1),r,"EQUITY",r["isin"])
    for group in rows(report.get("funds"))[:3]:
        category=group.get("category")
        if category not in ("LARGE_CAP","MID_CAP","SMALL_CAP"):continue
        funds=[r for r in rows(group.get("items"))[:3] if isinstance(r,dict) and re.fullmatch(r"[1-9][0-9]{5,8}",str(r.get("identifier","")))]
        for i,r in enumerate(sorted(funds,key=lambda r:str(r["identifier"]))):
            if sum(str(x["identifier"])==str(r["identifier"]) for x in funds)==1:add(category+str(i+1),r,category,r["identifier"])
    return out

def key(evidence,providers,today):
    # A corrected model configuration must not inherit another model's failure or vote.
    import os
    models={p:os.getenv("ATLAS_"+p+"_MODEL",ai_failover.DEFAULT_MODELS.get(p,"")) for p in providers}
    return sha256(json.dumps([VERSION,EVIDENCE_POLICY,today,evidence,providers,models],sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

PRIORITY_REASONS = {"JOINT_SCREEN", "BUSINESS_SCREEN", "STRATEGY_MATCH", "HISTORICAL_PEERS",
                    "GROWTH_DRIVERS", "POSITIVE_SCENARIO", "GROWTH_AND_VALUATION"}
DEFER_REASONS = {"LIMITED_EVIDENCE", "HIGH_HISTORICAL_RISK", "ADJUSTMENT_UNKNOWN", "DRIVER_RISK",
                 "NEGATIVE_SCENARIO", "VALUATION_CAUTION", "CONFLICTING_TER", "CONDITIONAL_VALUE_DOWNSIDE",
                 "BENCHMARK_LAG", "FILING_CONFLICT", "REGIME_CAUTION"}
PRIORITY_HOLDS = {"CONFLICTING_TER", "FILING_CONFLICT", "REGIME_CAUTION"}


def allowed_decisions(candidate):
    reasons = set(candidate["allowed_reasons"])
    choices = {reason: "DEFER_REVIEW" for reason in sorted(reasons & DEFER_REASONS)}
    if candidate["tier"] != "DRIVER_REVIEW" and not reasons & PRIORITY_HOLDS:
        choices.update({reason: "PRIORITIZE_REVIEW" for reason in sorted(reasons & PRIORITY_REASONS)})
    return choices


def validate(response,evidence):
    """Retain only allowed decision/rationale pairs with exact candidate citations."""
    found={};duplicate=set()
    response = obj(response)
    if "decisions" in response:
        findings = [{"statement": json.dumps({k:r.get(k) for k in ("candidate","decision","reason")}),
                     "evidence_ids": [r.get("evidence_id")]}
                    for r in rows(response["decisions"])[:15] if isinstance(r, dict)]
    else:
        # Historical snapshots and deterministic fixture runners use findings.
        findings = rows(response.get("findings"))[:15]
    for r in findings:
        try:
            if not isinstance(r,dict) or not isinstance(r.get("statement"),str) or len(r["statement"])>500:continue
            v=json.loads(r["statement"])
            if set(v)!={"candidate","decision","reason"}:continue
            candidate=v["candidate"];decision=v["decision"];reason=v["reason"]
            if decision not in ("PRIORITIZE_REVIEW","DEFER_REVIEW"):continue
            if candidate not in evidence or r.get("evidence_ids")!=[candidate] or allowed_decisions(evidence[candidate]).get(reason)!=decision:continue
            if candidate in found:duplicate.add(candidate)
            found[candidate]={"decision":decision,"reason":reason}
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return {k:v for k,v in found.items() if k not in duplicate}

def providers_for_analyst():
    # The plan is lead reviewer only after explicit account and external consent.
    allowed=ai.providers()
    roles={"CHATGPT_PLAN":0,"GEMINI":1,"OLLAMA":2,"GROQ":3}
    return sorted(allowed,key=lambda p:roles.get(p,4))

# Sanitized diagnostics only; never persist exception text or provider responses.
FAILURE_CODES={"BUDGET_EXHAUSTED","DISABLED","AUTHENTICATION_FAILED","ACCESS_DENIED",
    "PAYMENT_REQUIRED","RATE_LIMITED","MODEL_NOT_FOUND","INVALID_PROVIDER_REQUEST",
    "PROVIDER_TIMEOUT","PROVIDER_BUSY","PROVIDER_UNAVAILABLE","INVALID_MODEL_RESPONSE",
    "INVALID_RESEARCH_RESPONSE","UNSUPPORTED_CITATION","PLAN_USAGE_LIMIT","PLAN_REAUTH_REQUIRED",
    "PLAN_NOT_READY","PLAN_INCOMPLETE","PLAN_REQUEST_FAILED","INVALID_PLAN_STREAM"}

def _failure(result,provider):
    for attempt in rows(obj(result).get("attempts")):
        if isinstance(attempt,dict) and attempt.get("provider")==provider:
            code=attempt.get("reason") or attempt.get("status")
            if isinstance(code,str) and code in FAILURE_CODES:return code
    return "NO_VALID_GROUNDED_RESPONSE"

def refresh(report,connect,instant,runner=None,*,parallel=False):
    providers=providers_for_analyst();evidence=pack(report)
    if not providers or not evidence:return False
    digest=key(evidence,providers,report["research_date"])
    previous=ai._claim(connect,digest,instant,retry_transient_committee=True)
    if previous is None:return False
    reviews=obj(previous.get("decisions"));diagnostics=obj(previous.get("provider_diagnostics"))
    attempted_at=obj(previous.get("provider_attempted_at"))
    retry_scope=previous.get("retry_providers")
    prompt_evidence = {candidate: {**{k:v for k,v in row.items() if k!="allowed_reasons"},
                                   "reason_to_decision":allowed_decisions(row)}
                       for candidate,row in evidence.items()}
    local_choices = {candidate+":"+reason: {"candidate":candidate,"evidence_id":candidate,"reason":reason,"decision":decision}
                     for candidate,row in prompt_evidence.items() for reason,decision in row["reason_to_decision"].items()}
    # Freeze one exact evidence pack for all configured reviewers. Running a single
    # reviewer per 15-minute snapshot caused the digest to drift before completion.
    # At most one call per missing provider in this claim; the shared router still
    # reserves the existing per-minute/day budgets and enforces consent per call.
    def review_one(p):
        try:
            role={"CHATGPT_PLAN":"Lead research reviewer: compare business growth, valuation and risks.",
                  "GEMINI":"Independent financial reviewer: challenge business and valuation assumptions.",
                  "OLLAMA":"Independent adversarial reviewer: identify downside and missing evidence.",
                  "GROQ":"Independent quantitative reviewer: challenge price momentum and risk interpretation."}.get(p,"Independent evidence reviewer.")
            local=p=="OLLAMA" and runner is None
            requested={k:v for k,v in evidence.items() if k not in obj(reviews.get(p))}
            response_format=("Return one choice per requested candidate: candidate ID, colon, and an allowed reason. " if local else
                "Return one decision per requested candidate. For each, set candidate and evidence_id to the same supplied candidate ID. "
                "Choose a reason exactly as written in that candidate's reason_to_decision mapping and copy its corresponding decision. ")
            def build_prompt(selected,context):
                return (role+" Act as an investment research committee member. Compare candidates only within their group and evidence tier. "
                "Select the strongest research priority or caution. Keep the result to public evidence review. "+response_format+
                "Review every requested candidate once, using LIMITED_EVIDENCE to defer where evidence is insufficient. Requested IDs: "+", ".join(selected)+". "
                "A score is not return probability. Earnings scenarios and valuation assumptions are conditional; historical TRI lag is not predictive. Evidence: "+
                json.dumps(context,separators=(",",":"),ensure_ascii=True,allow_nan=False))
            prompt=build_prompt(requested,prompt_evidence)
            # A retry must not repeatedly transmit an oversized complete packet.
            # Keep the full context when possible; otherwise submit a bounded
            # subset of the missing IDs. All results remain bound to the same
            # full packet digest, and partial coverage is never a complete vote.
            if len(prompt)>12000:
                prompt=build_prompt(requested,{k:prompt_evidence[k] for k in requested})
                while len(prompt)>12000 and len(requested)>1:
                    requested.pop(next(reversed(requested)))
                    prompt=build_prompt(requested,{k:prompt_evidence[k] for k in requested})
                if len(prompt)>12000:
                    return p,None,"PROMPT_LIMIT_EXCEEDED"
            choices={k:v for k,v in local_choices.items() if v["candidate"] in requested}
            result=(ai_failover.local_committee_selection(prompt,choices) if local else
                    (runner or ai_failover.committee_research)(prompt,list(requested),providers=[p]))
            if result.get("status")=="MODEL_GROUNDED" and result.get("provider")==p:
                response=result.get("response")
                if local:
                    response={"decisions":[choices[value] for value in response["choices"]]}
                valid=validate(response,requested)
                if valid:return p,valid,"REVIEW_VALIDATED" if set(valid)|set(obj(reviews.get(p)))==set(evidence) else "REVIEW_PARTIAL"
                return p,None,"NO_VALID_DECISIONS"
            return p,None,_failure(result,p)
        except Exception:
            return p,None,"REVIEW_FAILED"
    missing=[p for p in providers if set(obj(reviews.get(p)))!=set(evidence) and (retry_scope is None or p in retry_scope)]
    # Distinct providers only; atomic existing per-provider reservations still
    # run in each router call. No same-provider fan-out or additional calls.
    if parallel and len(missing)>1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(4,len(missing))) as pool:
            results=list(pool.map(review_one,missing))
    else:results=[review_one(p) for p in missing]
    for p,valid,code in results:
        diagnostics[p]=code
        attempted_at[p]=instant.isoformat()
        if valid:reviews[p]={**obj(reviews.get(p)),**valid}
    status="COMPLETE" if all(set(obj(reviews.get(p)))==set(evidence) for p in providers) else "PARTIAL" if reviews else "UNAVAILABLE"
    ai._finish(connect,digest,instant,status,{"decisions":reviews,"attempted":providers,"provider_diagnostics":diagnostics,
                                            "provider_attempted_at":attempted_at,"packet_candidates":len(evidence)})
    return bool(reviews)

def attach(report,connect,instant):
    providers=providers_for_analyst();evidence=pack(report)
    result={"methodology":VERSION,"status":"AWAITING_REVIEW" if providers and evidence else "DISABLED_OR_NO_EVIDENCE",
        "reviewed_providers":0,"reviewed_provider_ids":[],"configured_reviewers":len(providers),"provider_diagnostics":{},
        "coverage":{"packet_candidates":len(evidence),"reviewed_candidates":0,"all_configured_review_candidates":0,
            "local_risk_review_candidates":0,"disagreement_candidates":0,"deferred_candidates":0,
            "provider_candidate_counts":{}},"review_agreement":"NOT_REVIEWED","notice":NOTICE}
    report["committee"]=result
    if not providers or not evidence:return report
    cached=ai._read(connect,key(evidence,providers,report["research_date"]))
    if not cached or cached[1] not in ("COMPLETE","PENDING_MEMBERS","PARTIAL","RUNNING","UNAVAILABLE"):return report
    try:
        stamp=datetime.fromisoformat(cached[0])
        if stamp.tzinfo is None or not instant-timedelta(hours=24)<=stamp<=instant:return report
    except (TypeError,ValueError):return report
    codes=FAILURE_CODES|{"REVIEW_VALIDATED","REVIEW_PARTIAL","NO_VALID_DECISIONS","NO_VALID_GROUNDED_RESPONSE","PROMPT_LIMIT_EXCEEDED","REVIEW_FAILED"}
    result["provider_diagnostics"]={p:v for p,v in obj(obj(cached[2]).get("provider_diagnostics")).items()
        if p in providers and isinstance(v,str) and v in codes}
    decisions=obj(obj(cached[2]).get("decisions"))
    accepted={}
    for p in providers:
        raw=obj(decisions.get(p))
        v=validate({"findings":[{"statement":json.dumps({"candidate":k,**d}),"evidence_ids":[k]} for k,d in raw.items() if isinstance(d,dict)]},evidence)
        if v:accepted[p]=v
    result.update(status="REVIEW_AVAILABLE" if accepted else "AWAITING_REVIEW",reviewed_providers=len(accepted),reviewed_provider_ids=list(accepted),
        review_agreement="MULTI_PROVIDER_REVIEW" if len(accepted)>=2 else "SINGLE_PROVIDER_REVIEW" if accepted else "NOT_REVIEWED")
    # Count actual candidate coverage rather than equating one accepted
    # finding per provider with a complete independent review of every row.
    coverage=result["coverage"]
    coverage["provider_candidate_counts"]={p:len(v) for p,v in accepted.items()}
    for k in evidence:
        votes=[(p,v[k]) for p,v in accepted.items() if k in v]
        if not votes:continue
        decisions={v["decision"] for _,v in votes}
        coverage["reviewed_candidates"]+=1
        coverage["all_configured_review_candidates"]+=len(votes)==len(providers)
        coverage["local_risk_review_candidates"]+=any(p=="OLLAMA" for p,_ in votes)
        coverage["disagreement_candidates"]+=len(decisions)>1
        coverage["deferred_candidates"]+="DEFER_REVIEW" in decisions
    result["evidence_packet_sha256"]=key(evidence,providers,report["research_date"])
    def annotate(row,k):
        votes=[(p,v[k]) for p,v in accepted.items() if k in v]
        if not votes:return
        adversarial=next((v for p,v in votes if p=="OLLAMA"),None)
        decisions={v["decision"] for _,v in votes}
        state="DISAGREEMENT" if len(decisions)>1 else next(iter(decisions))
        row["ai_review"]={"adversarial_status":"DEFERRED_BY_LOCAL_RISK_REVIEWER" if adversarial and adversarial["decision"]=="DEFER_REVIEW" else "LOCAL_RISK_REVIEW_RECEIVED" if adversarial else "LOCAL_RISK_REVIEW_PENDING","state":state,"agreement":"DISAGREEMENT" if len(decisions)>1 else "MULTI_PROVIDER_AGREEMENT" if len(votes)>=2 else "SINGLE_PROVIDER_ONLY","providers":[p for p,_ in votes],"reasons":[REASONS[c] for c in sorted({v["reason"] for _,v in votes})]}
        if state in ("DISAGREEMENT","DEFER_REVIEW"):row["action"]="WATCH_FOR_CONFIRMATION" if row.get("action")!="REVIEW_BEFORE_NEW_SIP" else row["action"]
    aliases={(v["group"],str(v["identity"])):k for k,v in evidence.items()}
    for r in report["stocks"]:annotate(r,aliases.get(("EQUITY",str(r.get("isin")))))
    for g in report["funds"]:
        for r in g["items"]:annotate(r,aliases.get((g["category"],str(r.get("identifier")))))
    return report
