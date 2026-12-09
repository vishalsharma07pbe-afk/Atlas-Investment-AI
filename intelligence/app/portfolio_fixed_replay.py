"""Cash-conserving held-out comparisons of the existing fixed price lanes.

Only exact audited cached price histories and their complete causal signal
traces are consumed. No historical universe, gross TRI, or tax certification.
Every lane and the union are independent experiments with identical capital.
"""
from collections import defaultdict
from datetime import date
from functools import lru_cache
from math import sqrt
from statistics import mean,pstdev
from . import multi_strategy_replay as rules,portfolio_channel_replay as channel
from .multi_strategy import LANES as FAMILY_MAP
from hashlib import sha256
from .replay_evidence import exact_isin
import json

VERSION="SHARED-CASH-FIXED-LANES-2"
FAMILIES={family:frozenset(lane for lane in rules.LANES if FAMILY_MAP.get(lane)==family)
          for family in ("MOMENTUM","REVERSAL")}
PORTFOLIO_POLICIES=("CASH","MOMENTUM","REVERSAL","ALL_PRICE_LANES")
NOTICE=("Current-registry sample, fixed 20-session holds for every price rule (not canonical channel exits). "
        "Next-session open purchases, closing sales, proceeds usable only on the next observed session. "
        "Independent lane and union experiments use identical cash and illustrative 15/30/60 bps per-side costs, "
        "5% reserve, 20% per issuer and six holdings. No taxes, actual fills, historical membership, dividend/TRI "
        "benchmark or investment effectiveness certification. Cash is a zero-return control.")

def checked_trace(trace,candles):
    if not isinstance(trace,dict) or trace.get("signal_policy")!=rules.SIGNAL_POLICY:return None
    size=len(candles);start=max(253,int(size*.6));end=size-1
    if (trace.get("history_count")!=size or end-start+1<rules.FOLD or
        trace.get("test_start")!=candles[start].date or trace.get("test_end")!=candles[end].date):
        return None
    raw=trace.get("signals")
    expected=[c.date for c in candles[start-1:end-rules.HOLD+1]]
    if not isinstance(raw,list) or len(raw)!=len(expected):return None
    result={}
    for day,row in zip(expected,raw):
        if (not isinstance(row,list) or len(row)!=2 or row[0]!=day or not isinstance(row[1],list)
            or any(not isinstance(x,str) or x not in rules.LANES for x in row[1])
            or len(set(row[1]))!=len(row[1])):return None
        result[day]=set(row[1])
    return start,result

def simulate(histories,traces,start,lane,bps,capital=1000000,*,end=None):
    names=sorted(histories)
    dates=[c.date for c in histories[names[0]]]
    end=len(dates)-1 if end is None else end
    cost=bps/10000
    def matches(k,day):
        observed=traces[k][day]
        if lane=="CASH":return False
        if lane=="ALL_PRICE_LANES":return bool(observed)
        if lane in FAMILIES:return bool(observed & FAMILIES[lane])
        return lane in observed
    cash=float(capital);pending_cash=0.;held={};path=[cash];trades=[]
    buys=0;skipped=0;peak_holdings=0;minimum_cash=cash
    for i in range(start,end+1):
        # Yesterday's close-sale credit settles at this observed session.
        cash+=pending_cash;pending_cash=0.
        signal_day=dates[i-1]
        if i+rules.HOLD-1<=end:
            candidates=[k for k in names if k not in held and
                matches(k,signal_day)]
            for k in candidates:
                equity=cash+sum(p[0]*histories[j][i].open for j,p in held.items())
                price=histories[k][i].open*(1+cost)
                shares=int(min(max(0,cash-equity*.05),equity*.20)/price) if len(held)<6 else 0
                if shares<=0:
                    skipped+=1;continue
                spent=shares*price;cash-=spent;buys+=1
                held[k]=(shares,spent,i+rules.HOLD-1)
                minimum_cash=min(minimum_cash,cash)
        peak_holdings=max(peak_holdings,len(held))
        for k,(shares,basis,exit_day) in list(held.items()):
            if i==exit_day:
                proceeds=shares*histories[k][i].close*(1-cost)
                pending_cash+=proceeds;trades.append(proceeds/basis-1)
                del held[k]
        path.append(cash+pending_cash+sum(p[0]*histories[k][i].close for k,p in held.items()))
    returns=[b/a-1 for a,b in zip(path,path[1:])]
    peak=path[0];drawdown=0.
    for value in path:
        peak=max(peak,value);drawdown=min(drawdown,value/peak-1)
    sigma=pstdev(returns);down=sqrt(mean([min(0,r)**2 for r in returns]))
    gain=sum(x for x in trades if x>0);loss=-sum(x for x in trades if x<0)
    return {"cost_bps_per_side":bps,"buys":buys,"completed_trades":len(trades),
        "capacity_skips":skipped,"maximum_open_positions":peak_holdings,
        "minimum_spendable_cash":round(minimum_cash,2),"ending_unsettled_proceeds":round(pending_cash,2),
        "net_return_percent":round(100*(path[-1]/capital-1),6),
        "max_drawdown_percent":round(drawdown*100,6),
        "annualized_sharpe_rf_zero":round(mean(returns)/sigma*sqrt(252),6) if sigma else None,
        "annualized_sortino_rf_zero":round(mean(returns)/down*sqrt(252),6) if down else None,
        "win_rate_percent":round(100*sum(x>0 for x in trades)/len(trades),6) if trades else None,
        "profit_factor":round(gain/loss,6) if loss else None}

def buy_hold_control(histories,start,end,bps,capital=1000000):
    """Same deterministic identity ordering, reserve, issuer and position caps.
    Whole shares, terminal close sale, no dividends or intra-window rebalance.
    """
    names=sorted(histories)[:6];cost=bps/10000
    cash=float(capital);positions={}
    budget=min(capital*.95/len(names),capital*.20)
    for key in names:
        price=histories[key][start].open*(1+cost)
        shares=int(budget/price)
        cash-=shares*price;positions[key]=shares
    path=[float(capital)]
    for i in range(start,end+1):
        path.append(cash+sum(shares*histories[key][i].close*(1-cost if i==end else 1)
            for key,shares in positions.items()))
    peak=path[0];drawdown=0.
    for value in path:
        peak=max(peak,value);drawdown=min(drawdown,value/peak-1)
    return {"cost_bps_per_side":bps,"companies":sum(shares>0 for shares in positions.values()),
        "net_return_percent":round(100*(path[-1]/capital-1),6),
        "max_drawdown_percent":round(drawdown*100,6)}

def chronological(histories,traces,start,end):
    """One earlier selection window, independent later fixed windows.
    Do not select the winner from the evaluation periods. No trades span folds.
    """
    dates=[c.date for c in next(iter(histories.values()))]
    windows=[(a,a+rules.FOLD-1) for a in range(start,end+1,rules.FOLD) if a+rules.FOLD-1<=end]
    notice=("Illustrative fixed-window shared-capital validation. Select a family policy only using the first "
        "complete 63-session window at 60 bps per side, requiring positive net return and at least three "
        "completed trades; otherwise retain cash. Freeze it for later disjoint windows. All policies and "
        "family-removal differences are descriptive, not independent predictive factors or optimized settings. "
        "Each window restarts from equal cash; returns are not compounded across windows. Matched capped "
        "buy-and-hold is a sample control, not a total-return benchmark. No historical universe certification.")
    out={"status":"INSUFFICIENT_DISJOINT_WINDOWS","qualified":False,"notice":notice,
         "complete_windows":len(windows),"unused_tail_sessions":end-start+1-len(windows)*rules.FOLD,
         "selection":None,"evaluation":[]}
    if len(windows)<2:return out
    def run(a,z):
        experiments={policy:[simulate(histories,traces,a,policy,b,end=z) for b in rules.COSTS]
            for policy in PORTFOLIO_POLICIES}
        comparisons=[]
        for b in rules.COSTS:
            i=rules.COSTS.index(b)
            union=experiments["ALL_PRICE_LANES"][i]["net_return_percent"]
            comparisons.append({"cost_bps_per_side":b,
                "union_minus_momentum_pp":round(union-experiments["MOMENTUM"][i]["net_return_percent"],6),
                "union_minus_reversal_pp":round(union-experiments["REVERSAL"][i]["net_return_percent"],6)})
        return {"start":dates[a],"end":dates[z],"policies":experiments,
            "matched_buy_hold":[buy_hold_control(histories,a,z,b) for b in rules.COSTS],
            "family_ablation":comparisons}
    selection=run(*windows[0]);winner="CASH";best=0.
    for policy in PORTFOLIO_POLICIES[1:]:
        stress=selection["policies"][policy][-1]
        if stress["completed_trades"]>=3 and stress["net_return_percent"]>best+1e-9:
            winner=policy;best=stress["net_return_percent"]
    evaluation=[run(a,z) for a,z in windows[1:]]
    summaries=[]
    for i,b in enumerate(rules.COSTS):
        selected=[row["policies"][winner][i] for row in evaluation]
        differences=[v["net_return_percent"]-row["matched_buy_hold"][i]["net_return_percent"]
            for row,v in zip(evaluation,selected)]
        summaries.append({"cost_bps_per_side":b,"windows":len(selected),
            "positive_windows":sum(v["net_return_percent"]>0 for v in selected),
            "completed_trades":sum(v["completed_trades"] for v in selected),
            "mean_net_return_percent":round(mean(v["net_return_percent"] for v in selected),6),
            "worst_drawdown_percent":min(v["max_drawdown_percent"] for v in selected),
            "mean_difference_vs_matched_control_pp":round(mean(differences),6)})
    return {**out,"status":"DESCRIPTIVE_FROZEN_POLICY_EVALUATION",
        "selected_policy":winner,"selection":selection,"evaluation":evaluation,"summary":summaries}

@lru_cache(maxsize=2)
def _compute(encoded):
    raw=json.loads(encoded);histories={};traces={};starts=[]
    for k,entry in raw.items():
        candles=channel.unpack(entry[0])
        if candles is None:return None
        checked=checked_trace(entry[1],candles)
        if checked is None:return None
        start,trace=checked
        starts.append(candles[start].date)
        histories[k]=candles;traces[k]=trace
    # Retain the longest exact common suffix; 316 is a minimum, not a cap.
    # No interior session is imputed and the original holdout start still wins.
    common=0
    for offset in range(1,min(map(len,histories.values()))+1):
        if len({rows[-offset].date for rows in histories.values()})!=1:break
        common=offset
    if common<316:return None
    histories={k:rows[-common:] for k,rows in histories.items()}
    dates=[c.date for c in next(iter(histories.values()))]
    start=dates.index(max(starts)) if max(starts) in dates else -1
    if start<1 or len(dates)-start<rules.FOLD:return None
    if any(any(day not in trace for day in dates[start-1:len(dates)-rules.HOLD]) for trace in traces.values()):return None
    result={lane:[simulate(histories,traces,start,lane,bps) for bps in rules.COSTS]
        for lane in (*rules.LANES,"ALL_PRICE_LANES")}
    return {"methodology":VERSION,"status":"DESCRIPTIVE_SHARED_CASH_FIXED_LANES",
        "companies":len(histories),"start":dates[start],"end":dates[-1],
        "initial_cash":1000000,"cash_control_return_percent":0,"lanes":result,
        "matched_buy_hold":[buy_hold_control(histories,start,len(dates)-1,b) for b in rules.COSTS],
        "chronological_validation":chronological(histories,traces,start,len(dates)-1),
        "cohort_input_sha256":sha256(encoded.encode()).hexdigest(),
        "qualified":False,"notice":NOTICE}

def from_cache(payloads,today):
    cohorts=defaultdict(dict);conflicts=set()
    for p in payloads:
        isin=p.get("isin");raw=p.get("_portfolio_channel_history");trace=p.get("_portfolio_fixed_signal_trace")
        if not exact_isin(isin) or not isinstance(raw,list) or not isinstance(trace,dict):continue
        # Reuse the worker's already filtered historical replay evidence only.
        report=p.get("multi_strategy_replay") or {}
        if report.get("status")!="DESCRIPTIVE_REPLAY_ONLY" or report.get("signal_policy")!=rules.SIGNAL_POLICY:continue
        candles=channel.unpack(raw)
        if not candles or checked_trace(trace,candles) is None:continue
        if not 1<=(today-date.fromisoformat(candles[-1].date)).days<=5:continue
        key=tuple(c.date for c in candles[-316:])
        old=cohorts[key].get(isin)
        entry=[raw,trace]
        if old is not None and old!=entry:conflicts.add((key,isin))
        cohorts[key][isin]=entry
    for key,isin in conflicts:cohorts[key].pop(isin,None)
    if not cohorts:return None
    key=max(cohorts,key=lambda k:(len(cohorts[k]),k[-1],k))
    cohort=cohorts[key]
    if len(cohort)<2:return None
    # Identity selection is deterministic and independent of test performance.
    selected={k:cohort[k] for k in sorted(cohort)[:12]}
    result=_compute(json.dumps(selected,separators=(",",":"),sort_keys=True))
    return json.loads(json.dumps(result)) if result else None
