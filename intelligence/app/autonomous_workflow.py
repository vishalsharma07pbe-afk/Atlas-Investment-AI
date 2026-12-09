"""Read-only aggregate view of the existing unattended evidence-to-decision pipeline."""
from zoneinfo import ZoneInfo
from . import decision_quality as q, decision_lifecycle, capital_eligibility, performance_protection

VERSION="AUTONOMOUS-WORKFLOW-1"
NOTICE=("Unattended research orchestration, not investment certification. Completed jobs do not establish "
        "source readiness. AI coverage describes typed reviews of bounded evidence, not independent factual verification. "
        "No orders, new provider access, private data or new investment qualification.")

def count(value):
    return value if type(value) is int and 0<=value<=1000000 else 0

def assess(snapshot,report,instant):
    out={"methodology":VERSION,"qualified":False,"status":"AWAITING_CURRENT_RESEARCH",
         "notice":NOTICE,"stages":[],"recovery":{}}
    if snapshot.get("enabled") is not True:
        out["status"]="DISABLED";return out
    if snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return out
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    if report.get("research_date")!=today:return out
    stages=[]
    def stage(name,status,observed=None,total=None):
        row={"name":name,"status":status}
        if observed is not None:row["observed"]=observed
        if total is not None:row["total"]=total
        stages.append(row)
    sections=[s for s in q.rows(snapshot.get("sections")) if isinstance(s,dict)]
    ready=sum(s.get("status")=="READY" for s in sections)
    stage("MARKET_AND_FUND_SCAN","READY" if sections and ready==len(sections) else "PARTIAL_OR_UNAVAILABLE",ready,len(sections))
    scans=q.obj(report.get("scan_status"))
    no_matches=(report.get("status")=="NO_SUPPORTED_CANDIDATES"
        and not q.rows(report.get("stocks")) and not any(q.rows(q.obj(g).get("items")) for g in q.rows(report.get("funds")))
        and all(q.obj(scans.get(domain)).get("state")=="COMPLETED_NO_MATCHES" for domain in ("stocks","core_funds")))
    lifecycle=q.obj(report.get("lifecycle_review"))
    routes=q.rows(lifecycle.get("recovery")) if lifecycle.get("methodology")==decision_lifecycle.VERSION and lifecycle.get("status")=="CURRENT_REVIEW" else []
    recovery={"scheduled_routes":0,"waiting_or_failed_routes":0,"manual_review_routes":0,"disabled_routes":0}
    for row in routes:
        if not isinstance(row,dict):continue
        status=row.get("status")
        if status in ("MANUAL_EVIDENCE_REQUIRED","HUMAN_THESIS_REVIEW_REQUIRED"):
            recovery["manual_review_routes"]+=1
        elif status=="DISABLED_OR_NOT_AUTHORIZED":
            recovery["disabled_routes"]+=1
        else:
            recovery["scheduled_routes"]+=1
            if status in ("PENDING","WAITING_EVIDENCE","FAILED","INTERRUPTED"):
                recovery["waiting_or_failed_routes"]+=1
    stage("EVIDENCE_RECOVERY","CURRENT_ROUTES_AVAILABLE" if lifecycle.get("status")=="CURRENT_REVIEW" else "AWAITING_CURRENT_REVIEW",
          recovery["scheduled_routes"],sum(recovery[k] for k in ("scheduled_routes","manual_review_routes","disabled_routes")))
    committee=q.obj(report.get("committee"));coverage=q.obj(committee.get("coverage"))
    candidates=count(coverage.get("packet_candidates"));all_reviewed=min(candidates,count(coverage.get("all_configured_review_candidates")))
    stage("INDEPENDENT_MODEL_REVIEW","ALL_PACKET_CANDIDATES_REVIEWED" if candidates and all_reviewed==candidates
          else "PARTIAL_OR_UNAVAILABLE",all_reviewed,candidates)
    policy=q.obj(report.get("decision_quality"));gate=q.obj(report.get("capital_eligibility"))
    current=(report.get("status")=="RESEARCH_AVAILABLE" and policy.get("methodology")==q.VERSION
             and policy.get("qualified") is False and policy.get("status") is None)
    stage("FINAL_DECISION_POLICY","CURRENT_RESEARCH_POLICY" if current else "COMPLETED_NO_MATCHES" if no_matches else "WITHHELD")
    protection=q.obj(report.get("performance_protection"))
    held=q.rows(protection.get("held_scopes"))
    protected=(protection.get("methodology")==performance_protection.VERSION and protection.get("qualified") is False
               and protection.get("status") in ("ACTIVE_HOLDS","NO_OBSERVED_HOLD"))
    stage("PERFORMANCE_PROTECTION","ACTIVE_HOLDS" if protected and held else "NO_OBSERVED_HOLD" if protected else "UNAVAILABLE")
    eligible=q.rows(gate.get("eligible"))
    valid_gate=current and protected and gate.get("methodology")==capital_eligibility.VERSION and gate.get("status")=="EVALUATED"
    empty_gate=no_matches and gate.get("methodology")==capital_eligibility.VERSION and gate.get("status")=="WITHHELD" and gate.get("eligible")==[]
    stage("CONDITIONAL_CAPITAL_RESEARCH","CONDITIONAL_CASES" if valid_gate and eligible else "NO_ELIGIBLE_CASES" if valid_gate or empty_gate else "WITHHELD",
          len(eligible) if valid_gate else 0)
    audit=q.obj(report.get("daily_action_audit"))
    stage("IMMUTABLE_OUTCOME_TRACKING","OBSERVED_SCHEDULED_DAYS" if audit.get("status")=="OBSERVED_SCHEDULED_DAYS" else "AWAITING_SCHEDULED_OBSERVATIONS",
          count(audit.get("observed_days")))
    compared=q.obj(lifecycle.get("compared"))
    stage("THESIS_REASSESSMENT","CURRENT_COMPARISON" if lifecycle.get("status")=="CURRENT_REVIEW" else "AWAITING_CURRENT_REVIEW",
          count(compared.get("STOCK"))+count(compared.get("FUND")))
    out.update(status="CURRENT_RESEARCH_WITH_HOLDS" if current and protected and held else "CURRENT_RESEARCH" if current else "CURRENT_NO_MATCHES" if empty_gate else "AWAITING_CURRENT_RESEARCH",
               stages=stages,recovery=recovery)
    return out
