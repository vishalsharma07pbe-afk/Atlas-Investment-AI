"""Point-in-time annual fundamental comparisons on the authorized long-history corpus.

Use full vintages, not the most recent restated historical time series. Known-on
dates are operator-attested, not independently established exchange publication
timestamps. Signals use strictly earlier observation dates than the signal close.
Every experiment is descriptive, separate from qualification or policy promotion.
"""
from collections import defaultdict
from bisect import bisect_left,bisect_right
from calendar import monthrange
from datetime import date,timedelta
from math import isfinite
from statistics import mean,median
import re
from .replay_evidence import exact_isin
from . import professional_strategies as p

VERSION="PIT-ANNUAL-FACTORS-1"
LANES=("PIOTROSKI_F_SCORE","QMJ_STYLE")
FIELDS=("profit","revenue","cash","assets","gross_profit","long_debt","current_assets",
        "current_liabilities","issuance","dividends","repurchases")
NOTICE=("Operator-attested original-date financial vintages and membership; not independently certified. "
        "Fixed Piotroski and four-component sector-relative QMJ-style adaptation; not canonical QMJ. "
        "Monthly next-session closing total-return marks, fractional units, illustrative friction, no actual fills or tax. "
        "The matched control uses only the same evidence-eligible companies. Insufficient-coverage months stay in cash. "
        "No retrospective policy selection or qualification.")
MIN_COVERAGE=.8
MAX_VINTAGES=60000

def day(raw):
    if not isinstance(raw,str):raise ValueError("VINTAGE_DATE")
    parsed=date.fromisoformat(raw)
    if raw!=parsed.isoformat():raise ValueError("VINTAGE_DATE")
    return parsed

def parse(root,parsed,today):
    section=root.get("fundamental_vintages")
    if section is None:return None
    if not isinstance(section,dict) or set(section)!={"methodology","point_in_time_attested","rows"} or section["methodology"]!=VERSION or section["point_in_time_attested"] is not True:
        raise ValueError("VINTAGE_ATTESTATION")
    rows=section["rows"]
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_VINTAGES:raise ValueError("VINTAGE_COUNT")
    dates,marks,members,*_=parsed
    identities={k for universe in members for k in universe}
    seen=set();result=defaultdict(list)
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"isin","period_end","known_on","source_sha256","sector","scope","units","facts"}:raise ValueError("VINTAGE_SCHEMA")
        isin=row["isin"];period=day(row["period_end"]);known=day(row["known_on"])
        if (not exact_isin(isin) or isin not in identities or period.day!=monthrange(period.year,period.month)[1]
            or not dates[0]-timedelta(days=1600)<=period<known<today or known>dates[-1]
            or row["scope"]!="CONSOLIDATED" or row["units"]!="INR_CRORE"
            or not isinstance(row["source_sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",row["source_sha256"])
            or not isinstance(row["sector"],str) or not re.fullmatch(r"[A-Z][A-Z0-9 _&/-]{0,79}",row["sector"])):
            raise ValueError("VINTAGE_IDENTITY_OR_BASIS")
        key=(isin,period,known)
        if key in seen:raise ValueError("AMBIGUOUS_VINTAGE_ORDER")
        seen.add(key)
        facts=row["facts"]
        if not isinstance(facts,dict) or not facts or set(facts)-set(FIELDS):raise ValueError("VINTAGE_FACTS")
        for field,value in facts.items():
            if type(value) not in (int,float) or not isfinite(value) or abs(value)>1e12:raise ValueError("VINTAGE_NUMBER")
            if field in ("assets","revenue","long_debt","current_assets","current_liabilities","issuance") and value<0:raise ValueError("VINTAGE_SIGN")
            if field in ("dividends","repurchases") and value>0:raise ValueError("VINTAGE_SIGN")
        result[isin].append((known,period,row))
    return {k:sorted(v,key=lambda r:(r[0],r[1])) for k,v in result.items()}

def inputs_at(vintages,signal):
    selected={}
    for known,period,row in vintages:
        if known>=signal:break
        selected[period]=row
    if not selected:return None
    # A later incomplete amendment replaces the original period entirely.
    # Never fill its absent fields from an older version.
    latest=max(selected)
    fiscal=latest.month
    periods=sorted(d for d in selected if d.month==fiscal and d.year>=latest.year-2)
    # Reject mixed fiscal-year ends in the recent three-year window; no
    # annualization of stub periods or choice of a favorable fiscal basis.
    if any(d.month!=fiscal and (latest-d).days<740 for d in selected):return None
    inputs={k:{} for k in FIELDS}
    for period in periods:
        row=selected[period]
        for k,v in row["facts"].items():inputs[k][period.strftime("%Y-%m")]=v
    return inputs,selected[latest]["sector"],latest.strftime("%Y-%m")

def selections(vintages,parsed):
    days,marks,members,terminal,benchmark,start=parsed
    schedule={}
    for i in range(start,len(days)):
        if days[i].month==days[i-1].month:continue
        signal=days[i-1]
        # Same liquidity and contiguous observed history as the baseline.
        liquid=[]
        for isin in members[i-1]:
            window=marks[i-127:i]
            if len(window)==127 and all(isin in r and r[isin][0]>0 for r in window) and median(r[isin][1] for r in window[-20:])>=5:
                liquid.append(isin)
        pi={};cohorts=defaultdict(list)
        for isin in liquid:
            selected=inputs_at(vintages.get(isin,()),signal)
            if selected is None:continue
            inputs,sector,latest=selected
            score=p.piotroski(inputs,signal)
            if score and score["period"]==latest:pi[isin]=score["score"]
            quality=p.quality_components_from_inputs(inputs,signal)
            if quality and quality[0]==latest and all(isfinite(x) for x in quality[1]):
                cohorts[(sector,latest)].append((isin,quality[1]))
        qmj={}
        for cohort in cohorts.values():
            if len(cohort)<20:continue
            columns=[sorted(v[j] for _,v in cohort) for j in range(4)]
            for isin,v in cohort:
                ranks=[50*(bisect_left(columns[j],v[j])+bisect_right(columns[j],v[j]))/len(cohort) for j in range(4)]
                qmj[isin]=round(mean(ranks),2)
        schedule[i]={}
        for lane,scores,minimum in (("PIOTROSKI_F_SCORE",pi,7),("QMJ_STYLE",qmj,75)):
            eligible=sorted(scores)
            coverage=len(eligible)/len(liquid) if liquid else 0
            ready=len(eligible)>=10 and coverage>=MIN_COVERAGE
            chosen=sorted((k for k in eligible if scores[k]>=minimum),key=lambda k:(-scores[k],k))[:10] if ready else []
            schedule[i][lane]={"selected":chosen,"control":eligible if ready else [],
                "coverage":coverage,"eligible":len(eligible),"liquid":len(liquid),
                "status":"EVIDENCE_INCOMPLETE" if not ready else "MATCHES" if chosen else "NO_MATCHES"}
    return schedule

def _comparison(parsed,schedule,lane,cost,nontradable=None):
    from . import long_history_validation as history, historical_security_events
    days,marks,members,terminal,benchmark,start=parsed
    cash=[1.,1.];held=[{},{}];paths=[[1.],[1.]];events=[0,0]
    coverage=[];ready=0;matches=0;counts=[]
    for i in range(start,len(days)):
        current=marks[i]
        unavailable=set((nontradable or {}).get(days[i].isoformat(),[]))
        for j in range(2):
            for k in list(held[j]):
                if k not in current:raise ValueError("MISSING_FUNDAMENTAL_HELD_MARK")
                if k in terminal[i]:
                    cash[j]+=held[j].pop(k)*current[k][0]*(1-cost);events[j]+=1
        if i in schedule:
            plan=schedule[i][lane]
            coverage.append(plan["coverage"])
            ready+=plan["status"]!="EVIDENCE_INCOMPLETE"
            matches+=plan["status"]=="MATCHES"
            counts.append(len(plan["selected"]))
            for j,names in enumerate((plan["selected"],plan["control"])):
                for k,units in held[j].items():
                    historical_security_events.assert_tradable(k,days[i])
                    if k in unavailable:raise ValueError("SUSPENDED_FUNDAMENTAL_EXIT_NOT_EXECUTABLE")
                    cash[j]+=units*current[k][0]*(1-cost);events[j]+=1
                held[j]={}
                if not names:continue
                amount=cash[j]/len(names)/(1+cost)
                for k in names:
                    historical_security_events.assert_tradable(k,days[i])
                    if k not in current or current[k][0]<=0 or k in terminal[i] or k in unavailable:
                        raise ValueError("MISSING_FUNDAMENTAL_ENTRY_MARK")
                    held[j][k]=amount/current[k][0];cash[j]-=amount*(1+cost);events[j]+=1
                if cash[j]<-1e-10:raise ValueError("FUNDAMENTAL_CASH_CONSERVATION")
                cash[j]=max(0,cash[j])
        for j in range(2):
            paths[j].append(cash[j]+sum(units*current[k][0] for k,units in held[j].items()))
    if not ready:return {"status":"INSUFFICIENT_MATCHED_VINTAGES","qualified":False,"months":len(coverage),"ready_months":0,
        "mean_coverage_percent":round(100*mean(coverage),2)}
    dates=[days[start],*days[start:]]
    index=[1.,*[v/benchmark[start] for v in benchmark[start:]]]
    result={"status":"DESCRIPTIVE_MATCHED_VINTAGE_COMPARISON","qualified":False,
        "months":len(coverage),"ready_months":ready,"months_with_matches":matches,
        "mean_coverage_percent":round(100*mean(coverage),2),"mean_selected":round(mean(counts),2),
        "strategy":history.metrics(paths[0],dates,initial_same_session=True),"matched_control":history.metrics(paths[1],dates,initial_same_session=True),
        "benchmark_tri":history.metrics(index,dates,initial_same_session=True),"trade_mark_events":events,
        "cost_bps_per_side":round(cost*10000)}
    cut=len(dates)//2
    result["chronological_windows"]=[]
    for a,b in ((0,cut+1),(cut,len(dates))):
        if min(paths[0][a],paths[1][a])<=0:continue
        result["chronological_windows"].append({"start":dates[a].isoformat(),"end":dates[b-1].isoformat(),
            "strategy":history.metrics(paths[0][a:b],dates[a:b],initial_same_session=a==0),"matched_control":history.metrics(paths[1][a:b],dates[a:b],initial_same_session=a==0),
            "benchmark_tri":history.metrics(index[a:b],dates[a:b],initial_same_session=a==0)})
    return result

def replay(root,parsed,today):
    out={"methodology":VERSION,"status":"AWAITING_AUTHORIZED_FUNDAMENTAL_VINTAGES","qualified":False,"notice":NOTICE}
    vintages=parse(root,parsed,today)
    if vintages is None:return out
    schedule=selections(vintages,parsed)
    results={}
    for lane in LANES:
        base=_comparison(parsed,schedule,lane,.003,root.get("_nontradable_by_date"))
        if base["status"]=="DESCRIPTIVE_MATCHED_VINTAGE_COMPARISON":
            base["cost_sensitivity"]=[]
            for bps in (15,30,60):
                r=base if bps==30 else _comparison(parsed,schedule,lane,bps/10000,root.get("_nontradable_by_date"))
                base["cost_sensitivity"].append({"cost_bps_per_side":bps,"strategy_cagr_percent":r["strategy"]["cagr_percent"],
                    "matched_control_cagr_percent":r["matched_control"]["cagr_percent"],"benchmark_cagr_percent":r["benchmark_tri"]["cagr_percent"]})
        results[lane]=base
    out.update(status="DESCRIPTIVE_FUNDAMENTAL_REPLAY" if any(r["ready_months"] for r in results.values()) else "INSUFFICIENT_MATCHED_VINTAGES",
               lanes=results,issuer_count=len(vintages),vintage_count=sum(map(len,vintages.values())))
    return out
