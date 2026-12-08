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
from .replay_evidence import exact_isin
import json

VERSION="SHARED-CASH-FIXED-LANES-1"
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

def simulate(histories,traces,start,lane,bps,capital=1000000):
    names=sorted(histories)
    dates=[c.date for c in histories[names[0]]]
    end=len(dates)-1
    cost=bps/10000
    cash=float(capital);pending_cash=0.;held={};path=[cash];trades=[]
    buys=0;skipped=0;peak_holdings=0;minimum_cash=cash
    for i in range(start,end+1):
        # Yesterday's close-sale credit settles at this observed session.
        cash+=pending_cash;pending_cash=0.
        signal_day=dates[i-1]
        if i+rules.HOLD-1<=end:
            candidates=[k for k in names if k not in held and
                (bool(traces[k][signal_day]) if lane=="ALL_PRICE_LANES" else lane in traces[k][signal_day])]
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

@lru_cache(maxsize=2)
def _compute(encoded):
    raw=json.loads(encoded);histories={};traces={};starts=[]
    for k,entry in raw.items():
        candles=channel.unpack(entry[0])
        if candles is None:return None
        checked=checked_trace(entry[1],candles)
        if checked is None:return None
        start,trace=checked
        # Only the exact common 316-session suffix is used, and the latest
        # individual test start wins. All earlier training/signal days excluded.
        starts.append(candles[start].date)
        histories[k]=candles[-316:];traces[k]=trace
    dates=[c.date for c in next(iter(histories.values()))]
    if any([c.date for c in rows]!=dates for rows in histories.values()):return None
    start=dates.index(max(starts)) if max(starts) in dates else -1
    if start<1 or len(dates)-start<rules.FOLD:return None
    if any(any(day not in trace for day in dates[start-1:len(dates)-rules.HOLD]) for trace in traces.values()):return None
    result={lane:[simulate(histories,traces,start,lane,bps) for bps in rules.COSTS]
        for lane in (*rules.LANES,"ALL_PRICE_LANES")}
    return {"methodology":VERSION,"status":"DESCRIPTIVE_SHARED_CASH_FIXED_LANES",
        "companies":len(histories),"start":dates[start],"end":dates[-1],
        "initial_cash":1000000,"cash_control_return_percent":0,"lanes":result,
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
