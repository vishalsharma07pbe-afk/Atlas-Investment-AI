"""Prospective final-action comparisons, independent of research-readiness scores.

Inputs are already validated original publications and audited outcomes. Do not
backfill action labels, assume missing returns, or interpret these as fills.
"""
from collections import defaultdict
from datetime import timedelta
from math import isfinite
from statistics import mean,median

VERSION="FINAL-ACTION-EFFECTIVENESS-1"
NOTICE="Frozen final research actions, not actual trades. Matched close/NAV endpoints, same publication day and comparable venue/category; missing outcomes stay in denominators. Nonoverlapping time windows selected before observing returns. Descriptive only; no significance, forecast, or certification."

def number(v):
    return type(v) in (int,float) and isfinite(v) and -100<=v<=1e8

def summarize(records,horizon,*,truncated=False):
    # record: day, identity, group, arm, endpoints, net standard-cost return,
    # stress-cost return, same-endpoint benchmark return (percentage points).
    arms={"CONDITIONAL":[],"WITHHELD":[]}
    cohorts=defaultdict(lambda: {"CONDITIONAL":[],"WITHHELD":[]})
    seen=set()
    for r in records:
        arm=r["arm"];key=(r["day"],r["group"],r["identity"])
        if arm not in arms or key in seen:continue
        seen.add(key);arms[arm].append(r);cohorts[(r["day"],r["group"])][arm].append(r)
    result={}
    for arm,rows in arms.items():
        observed=[r for r in rows if number(r.get("net"))]
        paired=[r for r in observed if number(r.get("benchmark"))]
        result[arm]={"mature":len(rows),"observed":len(observed),"matched_benchmark":len(paired),
            "coverage_percent":round(100*len(observed)/len(rows),2) if rows else 0,
            "distinct_companies_or_schemes":len({r["identity"] for r in observed}),
            "median_net_percent":round(median(r["net"] for r in observed),4) if observed else None,
            "median_net_excess_pp":round(median(r["net"]-r["benchmark"] for r in paired),4) if paired else None,
            "median_stress_excess_pp":round(median(r["stress"]-r["benchmark"] for r in paired if number(r.get("stress"))),4) if paired and all(number(r.get("stress")) for r in paired) else None}
    comparable=defaultdict(list);eligible_days=set();required_groups=defaultdict(int)
    for (day,group),rows in sorted(cohorts.items()):
        if not all(rows.values()):continue
        eligible_days.add(day);required_groups[day]+=1
        # Require entire pair/basket observed and identical endpoints.
        both=rows["CONDITIONAL"]+rows["WITHHELD"]
        if not all(number(r.get("net")) and number(r.get("stress")) and r.get("endpoints") for r in both):continue
        if len({r["endpoints"] for r in both})!=1:continue
        delta=mean(r["net"] for r in rows["CONDITIONAL"])-mean(r["net"] for r in rows["WITHHELD"])
        stress=mean(r["stress"] for r in rows["CONDITIONAL"])-mean(r["stress"] for r in rows["WITHHELD"])
        comparable[day].append((delta,stress))
    # One equal-weight date observation; multiple venues do not multiply evidence.
    dates={d:(mean(v[0] for v in x),mean(v[1] for v in x)) for d,x in comparable.items() if len(x)==required_groups[d]}
    # Choose from all eligible publication dates, not just successful outcomes.
    independent=[];last=None
    for day in sorted(eligible_days):
        if last is None or day>last+timedelta(days=horizon+7):
            independent.append(day);last=day
    matched=[dates[d] for d in independent if d in dates]
    def stats(values):
        return {"observed_dates":len(values),"median_net_advantage_pp":round(median(v[0] for v in values),4) if values else None,
            "median_stress_advantage_pp":round(median(v[1] for v in values),4) if values else None,"positive_dates":sum(v[0]>0 for v in values)}
    status="AWAITING_MATURE_ACTIONS" if not any(arms.values()) else "INSUFFICIENT_MATCHED_ACTION_EVIDENCE"
    if not truncated and len(independent)>=3 and len(matched)/len(independent)>=.8:
        status="DESCRIPTIVE_NONOVERLAPPING_COMPARISON"
    return {"methodology":VERSION,"status":status,"arms":result,
        "matched_dates":{"eligible_dates":len(eligible_days),**stats(list(dates.values()))},
        "nonoverlapping_dates":{"eligible_dates":len(independent),**stats(matched)},
        "truncated":truncated,"qualified":False,"notice":NOTICE}


# Record first scheduled public observation per day, including no-action days.
# This denominator is scheduler observations, NOT exchange trading sessions.
from contextlib import closing
from datetime import date, datetime
from hashlib import sha256
from zoneinfo import ZoneInfo
import json
import re

SCOPES=("STOCK","LARGE_CAP","MID_CAP","SMALL_CAP")
TRACE_VERSION="PUBLIC-DECISION-TRACE-2"
COMPLETE_TRACE_POLICY="FINAL-ACTION-COMPLETED-SCAN-1"
READY_SCAN_STATES={"WATCHES_AVAILABLE","COMPLETED_NO_MATCHES"}
def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS final_action_day(
        policy TEXT NOT NULL,observed_day TEXT NOT NULL,captured_at TEXT NOT NULL,
        evidence TEXT NOT NULL,PRIMARY KEY(policy,observed_day))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS final_action_day_immutable
        BEFORE UPDATE ON final_action_day BEGIN SELECT RAISE(ABORT,'immutable daily action audit'); END""")

def _decision_anchor(row, scope, day):
    """Compact as-published identity, date and disposition for later replay."""
    if scope == "STOCK":
        identifier = row.get("isin")
        pattern = r"INE[A-Z0-9]{9}"
        venue = row.get("exchange")
        observed = row.get("as_of")
        if venue not in ("NSE", "BSE"):
            return None
    else:
        identifier = row.get("identifier")
        pattern = r"[1-9][0-9]{5,8}"
        venue = scope
        observed = row.get("nav_date")
    if not isinstance(identifier, str) or not re.fullmatch(pattern, identifier):
        return None
    try:
        if date.fromisoformat(observed) > date.fromisoformat(day):
            return None
    except (TypeError, ValueError):
        return None
    return {"identity": identifier, "venue": venue, "observed_on": observed}


def _captured_gate(report, instant):
    from . import capital_eligibility
    gate = report.get("capital_eligibility")
    try:
        issued = datetime.fromisoformat(gate["issued_at"])
        expires = datetime.fromisoformat(gate["expires_at"])
        if issued <= instant < expires and capital_eligibility.evaluate(report, issued) == gate:
            return gate
    except (TypeError, ValueError, KeyError, AttributeError):
        pass
    return {"status": "UNAVAILABLE", "eligible": []}


def _trace_digest(trace):
    canonical = json.dumps(trace, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def _replay_context(row, scope):
    if scope == "STOCK":
        plan = row.get("price_plan")
        if isinstance(plan, dict) and plan.get("method") == "TWO_ATR_RISK_TWO_R_SCENARIO":
            marks = {key: plan.get(key) for key in ("reference", "stop_scenario", "target_scenario")}
            if (all(type(v) in (float, int) and isfinite(v) and 0 < v < 1e9 for v in marks.values())
                    and marks["stop_scenario"] < marks["reference"] < marks["target_scenario"]):
                return marks
        return {}
    evidence = row.get("fund_evidence")
    benchmark = evidence.get("benchmark_context") if isinstance(evidence, dict) else None
    if isinstance(benchmark, dict) and benchmark.get("basis") == "MATCHED_MANDATE_TRI":
        series = benchmark.get("mandate_series_id")
        if isinstance(series, str) and re.fullmatch(r"[a-f0-9]{64}", series):
            return {"mandate_series_id": series}
    return {}


def capture(snapshot,connect,instant):
    if snapshot.get("enabled") is not True or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return False
    day=instant.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    if snapshot.get("research_date")!=day:return False
    report=snapshot.get("investment_analyst") or {}
    from . import decision_quality as q
    policy=q.obj(report.get("decision_quality"))
    status=report.get("status")
    if status not in ("RESEARCH_AVAILABLE","NO_SUPPORTED_CANDIDATES","AWAITING_CURRENT_RESEARCH","UNAVAILABLE"):return False
    counts={k:{"candidates":0,"conditional":0} for k in SCOPES}
    valid=report.get("research_date")==day and policy.get("methodology")==q.VERSION and policy.get("status")!="UNAVAILABLE"
    gate = _captured_gate(report, instant)
    eligible = set(gate["eligible"])
    decisions = {scope: [] for scope in SCOPES}
    def add(scope,rows,action):
        for r in q.rows(rows):
            if not isinstance(r,dict) or r.get("qualified") is not False:continue
            counts[scope]["candidates"]+=1
            d=q.obj(r.get("decision_quality"))
            held=policy.get("forecast_allocation_hold") or (policy.get("stock_allocation_hold") if scope=="STOCK" else scope in q.rows(policy.get("fund_allocation_holds")))
            conditional = (valid and not held and not r.get("allocation_evidence_hold") and r.get("action")==action
                           and d.get("state")=="PRIORITY_RESEARCH" and d.get("methodology")==q.VERSION
                           and d.get("qualified") is False)
            if conditional:
                counts[scope]["conditional"]+=1
            anchor = _decision_anchor(r, scope, day)
            if anchor is not None and counts[scope]["candidates"] <= 100:
                state = d.get("state")
                identity = ("S:" if scope=="STOCK" else "F:") + anchor["identity"]
                decisions[scope].append({**anchor, "rank":counts[scope]["candidates"],
                    "disposition": "CONDITIONAL_RESEARCH" if conditional else "WITHHELD",
                    "capital_eligible": identity in eligible,
                    "replay_context": _replay_context(r, scope),
                    "evidence_state":state if state in ("PRIORITY_RESEARCH","EVIDENCE_INCOMPLETE","REVIEW_REQUIRED") else "UNAVAILABLE"})
    add("STOCK",report.get("stocks"),"RESEARCH_FOR_ENTRY")
    for g in q.rows(report.get("funds")):
        if isinstance(g,dict) and g.get("category") in SCOPES[1:]:add(g["category"],g.get("items"),"COMPARE_FOR_SIP")
    scan = q.obj(report.get("scan_status"))
    scopes = {}
    for key in ("stocks", "core_funds"):
        state = q.obj(scan.get(key)).get("state")
        if state in ("WATCHES_AVAILABLE","COMPLETED_NO_MATCHES","PARTIAL","INSUFFICIENT_EVIDENCE","UNAVAILABLE","STALE","DISABLED"):
            scopes[key] = state
    complete = all(len(decisions[k]) == counts[k]["candidates"]
                   and len({row["identity"] for row in decisions[k]}) == len(decisions[k]) for k in SCOPES)
    trace = {"version":TRACE_VERSION, "complete":complete, "ordered_rows":decisions,
             "scan_status":scopes, "capital_gate":gate,
             "decision_policy":q.VERSION if valid else "UNAVAILABLE"}
    evidence = {"status":status, "policy_available":bool(valid), "counts":counts,
                "decision_trace":trace, "trace_sha256":_trace_digest(trace)}
    with closing(connect()) as db,db:
        _table(db)
        payload=json.dumps(evidence,allow_nan=False)
        inserted=db.execute("INSERT OR IGNORE INTO final_action_day VALUES(?,?,?,?)",
                            (VERSION,day,instant.isoformat(),payload)).rowcount
        if (complete and valid and gate.get("status") in ("EVALUATED","WITHHELD")
                and set(scopes)=={"stocks","core_funds"} and set(scopes.values())<=READY_SCAN_STATES):
            inserted+=db.execute("INSERT OR IGNORE INTO final_action_day VALUES(?,?,?,?)",
                                 (COMPLETE_TRACE_POLICY,day,instant.isoformat(),payload)).rowcount
        return bool(inserted)

def daily_summary(connect,today):
    with closing(connect()) as db:
        rows=[];completed=0
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='final_action_day'").fetchone():
            bounds=((today-timedelta(days=364)).isoformat(),today.isoformat())
            rows=db.execute("SELECT * FROM final_action_day WHERE policy=? AND observed_day BETWEEN ? AND ? ORDER BY observed_day",(VERSION,*bounds)).fetchall()
            completed=db.execute("SELECT count(*) FROM final_action_day WHERE policy=? AND observed_day BETWEEN ? AND ?",
                                 (COMPLETE_TRACE_POLICY,*bounds)).fetchone()[0]
    scopes={k:{"days_with_candidates":0,"days_with_conditional_action":0} for k in SCOPES}
    unavailable=0;no_supported=0;valid_days=[];trace_days=0;incomplete_scan_days=0;gate_trace_days=0
    for row in rows:
        try:
            e=json.loads(row["evidence"]);counts=e["counts"]
            if not all(type(counts[k]["candidates"]) is int and type(counts[k]["conditional"]) is int and 0<=counts[k]["conditional"]<=counts[k]["candidates"]<=100 for k in SCOPES):continue
            day=date.fromisoformat(row["observed_day"])
            valid_days.append(day)
            trace=e.get("decision_trace")
            if isinstance(trace,dict) and (trace.get("version")=="PUBLIC-DECISION-TRACE-1" or
                    trace.get("version")==TRACE_VERSION and e.get("trace_sha256")==_trace_digest(trace)):
                trace_days+=trace.get("complete") is True
                gate_trace_days+=(trace.get("complete") is True and trace.get("version")==TRACE_VERSION
                                  and trace.get("capital_gate",{}).get("status")=="EVALUATED")
                scan = trace.get("scan_status") or {}
                incomplete_scan_days+=any(scan.get(key) not in ("WATCHES_AVAILABLE","COMPLETED_NO_MATCHES")
                                          for key in ("stocks","core_funds"))
            if e.get("status")=="NO_SUPPORTED_CANDIDATES":no_supported+=1
            elif e.get("policy_available") is not True:unavailable+=1
            for k in SCOPES:
                scopes[k]["days_with_candidates"]+=counts[k]["candidates"]>0
                scopes[k]["days_with_conditional_action"]+=counts[k]["conditional"]>0
        except (ValueError,TypeError,KeyError,AttributeError):continue
    n=len(valid_days)
    return {"status":"OBSERVED_SCHEDULED_DAYS" if n else "AWAITING_SCHEDULED_OBSERVATIONS","observed_days":n,
        "policy_unavailable_days":unavailable,"no_supported_candidate_days":no_supported,"first_day":min(valid_days).isoformat() if n else None,
        "last_day":max(valid_days).isoformat() if n else None,"calendar_days_without_observation":(max(valid_days)-min(valid_days)).days+1-n if n else None,
        "days_with_complete_decision_trace":trace_days,"days_with_incomplete_scan_evidence":incomplete_scan_days,
        "days_with_verified_capital_gate_trace":gate_trace_days,
        "days_with_completed_scan_trace":completed,
        "scopes":scopes,"notice":"First scheduled public report per observed day; not all market sessions or intraday decisions. No-action and unavailable observations retained."}
