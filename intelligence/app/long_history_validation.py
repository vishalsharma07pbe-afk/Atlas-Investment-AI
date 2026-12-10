"""Authorized offline historical-universe comparison, separate from 500-bar replay.

Uses operator-attested dated membership and total-return observations; neither
provenance nor coverage is independently certified. Fixed price-only baselines,
not a historical reconstruction of the entire ATLAS decision engine.
"""
from contextlib import closing
from datetime import date
from hashlib import sha256
from math import isfinite,sqrt
from statistics import mean,median,pstdev
from pathlib import Path
import json,os,stat
from random import Random
from .replay_evidence import exact_isin
from . import historical_security_events
from .independent_valuation import bounded_read

VERSION="ATLAS-LONG-HISTORY-1"
PATH=Path("/app/filing-reports/long-history.json")
MAX_BYTES=64_000_000
COST=.003
REPLAY_VERSION="BASELINE-COST-SENSITIVITY-9"
# Bounds allow genuine broad-index snapshots and temporary corporate-action
# additions without treating a member count as independently certified.
MEMBER_LIMITS={"NIFTY 50 TRI":75,"NIFTY 100 TRI":150,"NIFTY MIDCAP 150 TRI":200,
               "NIFTY SMALLCAP 250 TRI":300,"NIFTY 500 TRI":550}
NOTICE="Operator-attested historical membership, adjusted total-return marks and terminal events. Fixed monthly momentum versus equal-weight eligible universe and gross TRI; next-session closing mark, fractional return-index units, full turnover friction at 15/30/60 bps per side, including terminal proceeds. No point-in-time financial inputs, execution, tax, independent source certification or qualification."

def permitted():
    return os.getenv("ATLAS_LONG_HISTORY_VALIDATION_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def num(x,a,b):return type(x) in (int,float) and isfinite(x) and a<=x<=b

def parse(root,today):
    if root.get("methodology")!=VERSION or not all(root.get(k) is True for k in ("authorization_attested","historical_membership_attested","total_return_and_terminal_events_attested")):raise ValueError("ATTESTATION")
    if root.get("benchmark") not in MEMBER_LIMITS:raise ValueError("BENCHMARK")
    member_limit=MEMBER_LIMITS[root["benchmark"]]
    rows=root.get("sessions")
    if not isinstance(rows,list) or not 1250<=len(rows)<=3000:raise ValueError("SESSION_COUNT")
    days=[];marks=[];members=[];terminal=[];benchmark=[];ended=set()
    for row in rows:
        day=date.fromisoformat(row["date"]);known=date.fromisoformat(row["membership_known_on"])
        if day>=today or known>day or days and not 1<=(day-days[-1]).days<=7:raise ValueError("DATE")
        universe=row["members"];obs=row["observations"];end=row.get("terminal",[])
        if not isinstance(universe,list) or not 10<=len(universe)<=member_limit or len(set(universe))!=len(universe) or any(not exact_isin(k) or k in ended for k in universe):raise ValueError("MEMBERSHIP")
        if not isinstance(obs,dict) or not len(universe)<=len(obs)<=member_limit+250 or any(not exact_isin(k) or k in ended for k in obs) or not set(universe)<=set(obs):raise ValueError("OBSERVATIONS")
        if not isinstance(end,list) or len(set(end))!=len(end) or not set(end)<=set(obs) or set(end)&set(universe):raise ValueError("TERMINAL")
        # A suspended predecessor may still have an entitlement valuation,
        # but must not remain a tradable constituent on subsequent sessions.
        for k in universe:
            historical_security_events.assert_tradable(k,day)
        for k,v in obs.items():
            if not isinstance(v,list) or len(v)!=2 or not num(v[0],0 if k in end else .00000001,1e12) or not num(v[1],0,1e12):raise ValueError("MARK")
            event=historical_security_events.BY_ISIN.get(k)
            if event:
                suspended=day>=date.fromisoformat(event.suspended_from)
                if k in end and not suspended:raise ValueError("TERMINAL_BEFORE_KNOWN_SUSPENSION")
                if suspended and v[1]>0:raise ValueError("KNOWN_SUSPENDED_SECURITY_TRADE")
        if not num(row["benchmark_tri"],.000001,1e12):raise ValueError("TRI")
        ended.update(end);days.append(day);marks.append(obs);members.append(universe);terminal.append(set(end));benchmark.append(row["benchmark_tri"])
    start=next((i for i in range(127,len(days)) if days[i].month!=days[i-1].month),None)
    if start is None or not 1825<=(days[-1]-days[start]).days<=3660:raise ValueError("FIVE_TO_TEN_YEAR_TEST_SPAN")
    return days,marks,members,terminal,benchmark,start

def metrics(path,days,*,initial_same_session=False):
    # The replay's explicit pre-cost initial mark is on the first execution
    # date, not an additional session. All subsequent dates must increase.
    if len(path)!=len(days) or len(path)<2 or any(not num(x,0,1e15) for x in path) or path[0]<=0 or days[-1]<=days[0] or any(b<=a and not (initial_same_session and i==0 and b==a) for i,(a,b) in enumerate(zip(days,days[1:]))):raise ValueError("PORTFOLIO_PATH")
    # A fully depleted portfolio cannot subsequently recover without external
    # capital; these paths describe self-financing simulations only.
    if any(a==0 and b>0 for a,b in zip(path,path[1:])):raise ValueError("PORTFOLIO_PATH")
    changes=[b/a-1 for a,b in zip(path,path[1:]) if a>0]
    years=(days[-1]-days[0]).days/365.2425
    peak=path[0];drawdown=0
    underwater=longest=0
    for value in path:
        peak=max(peak,value);drawdown=min(drawdown,value/peak-1)
        underwater=underwater+1 if value<peak else 0
        longest=max(longest,underwater)
    sd=pstdev(changes) if changes else 0
    downside=sqrt(mean([min(0,x)**2 for x in changes])) if changes else 0
    cagr=(path[-1]/path[0])**(1/years)-1
    gains=sum(x for x in changes if x>0)
    losses=-sum(x for x in changes if x<0)
    return {"total_return_percent":round(100*(path[-1]/path[0]-1),4),"cagr_percent":round(100*cagr,4),
        "max_underwater_sessions":longest,"current_underwater_sessions":underwater,
        "calmar_ratio":round(cagr/-drawdown,4) if drawdown else None,
        "positive_return_periods":sum(x>0 for x in changes),"negative_return_periods":sum(x<0 for x in changes),
        "flat_return_periods":sum(x==0 for x in changes),"observed_return_periods":len(changes),
        "period_profit_factor":round(gains/losses,4) if losses else None,
        "max_drawdown_percent":round(100*drawdown,4),"annualized_volatility_percent":round(100*sd*sqrt(252),4),
        "annualized_downside_deviation_percent":round(100*downside*sqrt(252),4),
        "annualized_sharpe_rf_zero":round(mean(changes)/sd*sqrt(252),4) if sd else None,
        "annualized_sortino_rf_zero":round(mean(changes)/downside*sqrt(252),4) if downside else None}

def block_stress(path):
    """Resample contiguous observed daily-return blocks, not a forward forecast."""
    notice="Historical block resampling only; not a calibrated forecast or probability of future loss."
    unavailable={"status":"INSUFFICIENT_OR_INVALID_OBSERVED_PATH","qualified":False,"notice":notice}
    if not 127<=len(path)<=3000 or any(not num(x,1e-12,1e15) for x in path):return unavailable
    changes=[b/a for a,b in zip(path,path[1:])]
    if any(not num(x,1e-6,100) for x in changes):return unavailable
    rng=Random(362);horizon=60;block=5;count=512
    returns=[];drawdowns=[]
    for _ in range(count):
        wealth=peak=1.;drawdown=0.
        for _ in range(horizon//block):
            start=rng.randrange(len(changes)-block+1)
            for factor in changes[start:start+block]:
                wealth*=factor;peak=max(peak,wealth);drawdown=min(drawdown,wealth/peak-1)
        returns.append(100*(wealth-1));drawdowns.append(100*drawdown)
    def percentile(values,q):
        ordered=sorted(values);index=(len(ordered)-1)*q;lower=int(index)
        return round(ordered[lower]+(ordered[min(lower+1,len(ordered)-1)]-ordered[lower])*(index-lower),4)
    return {"status":"HISTORICAL_BLOCK_STRESS","qualified":False,"observed_return_periods":len(changes),
        "horizon_sessions":horizon,"block_sessions":block,"resamples":count,
        "terminal_return_p05_percent":percentile(returns,.05),"terminal_return_p50_percent":percentile(returns,.5),
        "terminal_return_p95_percent":percentile(returns,.95),"drawdown_p05_percent":percentile(drawdowns,.05),
        "negative_terminal_resamples_percent":round(100*sum(x<0 for x in returns)/count,4),"notice":notice}

def _replay(parsed,root,cost,*,include_stress=False):
    days,marks,members,terminal,benchmark,start=parsed
    cash=[1.,1.];held=[{},{}];paths=[[1.],[1.]];turnover=[0,0];rebalance=0;candidate_counts=[]
    for i in range(start,len(days)):
        current=marks[i]
        unavailable=set(root.get("_nontradable_by_date",{}).get(days[i].isoformat(),[]))
        for j in range(2):
            for k in list(held[j]):
                if k not in current:raise ValueError("MISSING_HELD_MARK_OR_TERMINAL_EVENT")
                if k in terminal[i]:cash[j]+=held[j].pop(k)*current[k][0]*(1-cost)
        if days[i].month!=days[i-1].month:
            # Prior session membership and 126 earlier sessions. Exclude
            # latest 21 sessions; require contiguous history, no IPO imputation.
            prev=i-1;eligible=[]
            for k in members[prev]:
                window=marks[prev-126:prev+1]
                if any(k not in r or r[k][0]<=0 for r in window):continue
                if median(r[k][1] for r in window[-20:])<5:continue
                momentum=window[-22][k][0]/window[0][k][0]-1
                eligible.append((momentum,k))
            if len(eligible)<10:raise ValueError("INSUFFICIENT_CAUSAL_ELIGIBLE_UNIVERSE")
            eligible.sort(key=lambda x:(-x[0],x[1]));candidate_counts.append(len(eligible));rebalance+=1
            for j,selection in enumerate((eligible[:10],eligible)):
                # Close-confirmed signal is executed at following session's
                # closing return-index mark, not same-session close.
                for k,units in held[j].items():
                    historical_security_events.assert_tradable(k,days[i])
                    if k in unavailable:raise ValueError("SUSPENDED_EXIT_NOT_EXECUTABLE")
                    proceeds=units*current[k][0];cash[j]+=proceeds*(1-cost);turnover[j]+=1
                held[j]={}
                amount=cash[j]/len(selection)/(1+cost)
                for _,k in selection:
                    historical_security_events.assert_tradable(k,days[i])
                    if k not in current or current[k][0]<=0 or k in terminal[i] or k in unavailable:raise ValueError("MISSING_NEXT_SESSION_ENTRY_MARK")
                    held[j][k]=amount/current[k][0];cash[j]-=amount*(1+cost);turnover[j]+=1
                cash[j]=max(0,cash[j])
        for j in range(2):paths[j].append(cash[j]+sum(units*current[k][0] for k,units in held[j].items()))
    # First daily observation is before the first rebalance cost; label
    # baseline date as first execution session, not training end.
    dates=[days[start],*days[start:]]
    # Duplicate initial date is only the initial wealth at the first mark.
    index=[1.,*[v/benchmark[start] for v in benchmark[start:]]]
    result={"methodology":VERSION,"status":"OPERATOR_ATTESTED_BASELINE_COMPARISON","qualified":False,"start":days[start].isoformat(),"end":days[-1].isoformat(),
        "sessions":len(days)-start,"monthly_rebalances":rebalance,"min_eligible_companies":min(candidate_counts),"terminal_events_in_corpus":sum(map(len,terminal)),"cost_bps_per_side":round(10000*cost),"benchmark":root["benchmark"],
        "momentum_top10":metrics(paths[0],dates,initial_same_session=True),"equal_weight_eligible":metrics(paths[1],dates,initial_same_session=True),"benchmark_tri":metrics(index,dates,initial_same_session=True),
        "trade_mark_events":{"momentum":turnover[0],"equal_weight":turnover[1]},"notice":NOTICE}
    if include_stress:
        # Omit the synthetic pre-cost initial mark; preserve actual consecutive session returns.
        from . import historical_diagnostics
        baselines=(("momentum_top10",paths[0]),("equal_weight_eligible",paths[1]),("benchmark_tri",index))
        result["resampled_path_stress"]={k:block_stress(v[1:]) for k,v in baselines}
        result["historical_diagnostics"]={k:historical_diagnostics.diagnostics(v[1:],dates[1:]) for k,v in baselines}
        result["probabilistic_walk_forward"]={k:historical_diagnostics.walk_forward(v[1:]) for k,v in baselines}
    # Predeclared chronological halves, with original portfolio path carried
    # forward. No parameter fitting or choosing the best period.
    cut=len(dates)//2
    result["chronological_windows"]=[]
    for a,b in ((0,cut+1),(cut,len(dates))):
        # A total loss is an observed result, not an invalid corpus. A later
        # subperiod starting at zero has undefined CAGR; never invent capital.
        window={"start":dates[a].isoformat(),"end":dates[b-1].isoformat(),"benchmark":metrics(index[a:b],dates[a:b],initial_same_session=a==0)}
        for j,label in enumerate(("momentum","equal_weight")):
            window[label]=metrics(paths[j][a:b],dates[a:b],initial_same_session=a==0) if paths[j][a]>0 else None
        result["chronological_windows"].append(window)
    return result

def replay(root,today):
    parsed=parse(root,today)
    result=_replay(parsed,root,COST,include_stress=True)
    result["replay_version"]=REPLAY_VERSION
    result["historical_security_review"]=historical_security_events.review_corpus(parsed)
    result["cost_sensitivity"]=[]
    for bps in (15,30,60):
        r=result if bps==30 else _replay(parsed,root,bps/10000)
        row={"cost_bps_per_side":bps,"momentum_cagr_percent":r["momentum_top10"]["cagr_percent"],"equal_weight_cagr_percent":r["equal_weight_eligible"]["cagr_percent"],"benchmark_cagr_percent":r["benchmark_tri"]["cagr_percent"],"momentum_max_drawdown_percent":r["momentum_top10"]["max_drawdown_percent"],"momentum_minus_equal_weight_cagr_pp":round(r["momentum_top10"]["cagr_percent"]-r["equal_weight_eligible"]["cagr_percent"],4),"momentum_minus_tri_cagr_pp":round(r["momentum_top10"]["cagr_percent"]-r["benchmark_tri"]["cagr_percent"],4)}
        result["cost_sensitivity"].append(row)
    from . import historical_fundamentals
    result["fundamental_validation"]=historical_fundamentals.replay(root,parsed,today)
    return result

def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("DUPLICATE_HISTORICAL_FIELD")
        result[key]=value
    return result

def _file_key(path):
    x=path.stat(follow_symlinks=False)
    if not stat.S_ISREG(x.st_mode) or not 0<x.st_size<=MAX_BYTES:raise ValueError("FILE")
    return f"{x.st_ino}:{x.st_size}:{x.st_mtime_ns}:{x.st_ctime_ns}"

def _table(db):
    db.execute("CREATE TABLE IF NOT EXISTS atlas_long_history_validation (id INTEGER PRIMARY KEY CHECK(id=1), file_key TEXT NOT NULL, payload TEXT NOT NULL)")

def input_key(path,today):
    from . import reviewed_market_history
    verified=reviewed_market_history.manifest(path.parent,today)
    return ("reviewed:"+verified[1],True) if verified else (_file_key(path),False)

def read(connect,path=PATH,*,today=None):
    out={"methodology":VERSION,"status":"DISABLED_OR_NOT_AUTHORIZED","qualified":False,"notice":NOTICE}
    if not permitted():return out
    out["status"]="AWAITING_AUTHORIZED_LONG_HISTORY"
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        today=today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
        key,verified=input_key(path,today)
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='atlas_long_history_validation'").fetchone():return out
            row=db.execute("SELECT payload FROM atlas_long_history_validation WHERE id=1 AND file_key=?",(key,)).fetchone()
        if row:
            result=json.loads(row[0])
            if (result.get("methodology")==VERSION and result.get("replay_version")==REPLAY_VERSION and result.get("qualified") is False
                    and (not verified or result.get("reviewed_market_history",{}).get("review_sha256"))):return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):pass
    return out

def refresh(connect,instant,path=PATH):
    if not permitted():return False
    try:
        from zoneinfo import ZoneInfo
        from . import reviewed_market_history
        today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
        key,verified=input_key(path,today)
        existing=read(connect,path,today=today)
        if existing.get("status")!="AWAITING_AUTHORIZED_LONG_HISTORY":return existing.get("status")=="OPERATOR_ATTESTED_BASELINE_COMPARISON"
        if verified:
            root=reviewed_market_history.load(path.parent,today,key.removeprefix("reviewed:"))
            provenance=root.pop("_verified_history")
            counts=root.pop("_listing_event_counts")
            result=replay(root,today)
            result["reviewed_market_history"]={**provenance,"listing_event_counts":counts}
            result["corpus_sha256"]=provenance["corpus_sha256"]
        else:
            raw=bounded_read(path,MAX_BYTES)
            if _file_key(path)!=key:return False
            root=json.loads(raw,object_pairs_hook=_unique)
            if "_verified_history" in root or "_nontradable_by_date" in root:raise ValueError("RESERVED_HISTORY_FIELDS")
            result=replay(root,today)
            result["corpus_sha256"]=sha256(raw).hexdigest()
        if input_key(path,today)!=(key,verified):return False
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return False
    with closing(connect()) as db,db:
        _table(db)
        db.execute("INSERT INTO atlas_long_history_validation VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET file_key=excluded.file_key,payload=excluded.payload",(key,json.dumps(result,allow_nan=False)))
    return True
