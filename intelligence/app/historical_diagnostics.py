"""Standalone historical diagnostics. No network, imputation or trade decisions."""
from math import isfinite,sqrt
from statistics import mean

def quantile(values,q):
    ordered=sorted(values)
    position=(len(ordered)-1)*q
    i=int(position)
    return ordered[i]+(ordered[min(i+1,len(ordered)-1)]-ordered[i])*(position-i)

def valid_path(path):
    return isinstance(path,list) and 2<=len(path)<=3000 and all(type(x) in (int,float) and isfinite(x) and 0<x<=1e15 for x in path) and all(1e-6<=b/a<=100 for a,b in zip(path,path[1:]))

def diagnostics(path,days):
    notice="Observed positive wealth path only; monthly returns exclude incomplete boundary months. Historical risk, not a forecast."
    result={"status":"UNAVAILABLE","qualified":False,"notice":notice}
    if not valid_path(path) or len(days)!=len(path) or any(b<=a for a,b in zip(days,days[1:])):return result
    returns=[b/a-1 for a,b in zip(path,path[1:])]
    peak=path[0];drawdowns=[]
    for value in path:
        peak=max(peak,value);drawdowns.append(value/peak-1)
    positive=sum(max(0,x) for x in returns);negative=sum(max(0,-x) for x in returns)
    lower=quantile(returns,.05) if len(returns)>=100 else None
    upper=quantile(returns,.95) if len(returns)>=100 else None
    # Mean of the worst ceil(5% of observations), retaining ties deterministically.
    tail=sorted(returns)[:max(1,(len(returns)+19)//20)]
    closes={}
    for day,value in zip(days,path):closes[day.strftime("%Y-%m")]=value
    months=list(closes)
    monthly=[]
    for previous,current in zip(months,months[1:-1]):
        a,b=(int(previous[:4])*12+int(previous[5:]),int(current[:4])*12+int(current[5:]))
        if b-a==1:
            monthly.append({"month":current,"return_percent":round(100*(closes[current]/closes[previous]-1),4)})
    result.update(status="OBSERVED_HISTORICAL_DIAGNOSTICS",observed_return_periods=len(returns),
        omega_zero_threshold=round(positive/negative,4) if negative else None,
        ulcer_index_percent=round(100*sqrt(mean(x*x for x in drawdowns)),4),
        historical_return_p05_percent=round(100*lower,4) if lower is not None else None,
        expected_shortfall_return_percent=round(100*mean(tail),4) if lower is not None else None,
        tail_ratio=round(abs(upper/lower),4) if lower and upper is not None else None,
        monthly_returns=monthly)
    return result

def walk_forward(path):
    """Fixed chronological empirical 21-session return distribution challenger.

    Each prediction uses only preceding 252 intervals. Test outcomes are
    nonoverlapping. No optimization, lookahead, live prediction or qualification.
    """
    notice="Fixed historical walk-forward experiment; coverage and Brier score are observed diagnostics, not live calibration or investment qualification."
    result={"status":"INSUFFICIENT_OBSERVED_HISTORY","qualified":False,"notice":notice}
    if not valid_path(path):return result
    horizon=21;window=252;observations=[]
    for i in range(window,len(path)-horizon,horizon):
        train=[path[j+horizon]/path[j]-1 for j in range(i-window,i-horizon+1,horizon)]
        if any(not isfinite(v) for v in train):return result
        lo,mid,hi=(quantile(train,q) for q in (.1,.5,.9))
        probability=(sum(v<0 for v in train)+1)/(len(train)+2)
        actual=path[i+horizon]/path[i]-1
        observations.append((lo,mid,hi,probability,actual))
    if len(observations)<12:return result
    brier=mean((p-(a<0))**2 for _,_,_,p,a in observations)
    return {**result,"status":"DESCRIPTIVE_WALK_FORWARD","training_sessions":window,"horizon_sessions":horizon,
        "test_windows":len(observations),"nominal_interval_percent":80,
        "observed_interval_coverage_percent":round(100*mean(lo<=a<=hi for lo,_,hi,_,a in observations),4),
        "mean_interval_width_pp":round(100*mean(hi-lo for lo,_,hi,_,_ in observations),4),
        "median_forecast_mae_pp":round(100*mean(abs(mid-a) for _,mid,_,_,a in observations),4),
        "zero_return_baseline_mae_pp":round(100*mean(abs(a) for *_,a in observations),4),
        "loss_event_brier":round(brier,6),
        "balanced_probability_brier":.25,
        "observed_negative_windows":sum(a<0 for *_,a in observations)}
