"""Reviewed point-in-time history preparation and causal forecast challengers.

Normalize no corporate action, EPS vintage, calendar or price by inference.
Use only an independently signed fixed-share-basis corpus with exact receipts.
All forecasts remain conditional experiments; no automatic model promotion.
"""
from datetime import date,timedelta
from hashlib import sha256
from pathlib import Path
from math import exp,log,sqrt,isfinite
from statistics import mean,pstdev
from random import Random
from bisect import bisect_left
import json,re,os
from . import valuation_multiple_experiment as multiple
from . import stock_price_experiment as price_model
from .historical_diagnostics import quantile
from .independent_valuation import bounded_read
from .reviewed_valuation_assumptions import verify_envelope,canonical,_unique
from .replay_evidence import exact_isin

VERSION="ATLAS-QSA-PIT-HISTORY-1"
BASIS="REVIEWED_FIXED_CURRENT_SHARE_BASIS_PRICE_ONLY_AND_CONSOLIDATED_DILUTED_TTM_EPS"
DIRECTORY=Path("/app/filing-reports")
HORIZONS=(3,6,12,24,36,60)
NOTICE="Fixed-share-basis price-only history and then-known diluted trailing EPS. Conditional statistical/fundamental mixture; no future dividend, capital change, fair-value, calibrated probability or qualified investment claim."
def num(v):return type(v) in (int,float) and isfinite(v) and 0<v<=1e9
def day(s):
    d=date.fromisoformat(s)
    if d.isoformat()!=s:raise ValueError("QSA_DATE")
    return d
def digest(s):return isinstance(s,str) and re.fullmatch(r"[a-f0-9]{64}",s) is not None

def prepare(body,isin,exchange,today):
    required={"schema","isin","exchange","basis","reviewed_on","expires_on","receipts","calendar_sessions","prices","eps_vintages","share_basis_sha256"}
    if not isinstance(body,dict) or set(body)!=required or body["schema"]!=VERSION or body["isin"]!=isin or body["exchange"]!=exchange or body["basis"]!=BASIS or not exact_isin(isin) or exchange not in ("NSE","BSE"):raise ValueError("QSA_IDENTITY")
    reviewed,expires=day(body["reviewed_on"]),day(body["expires_on"])
    if not reviewed<=today<=expires<=reviewed+timedelta(days=90):raise ValueError("QSA_REVIEW")
    receipts=body["receipts"]
    if not isinstance(receipts,list) or not 4<=len(receipts)<=128:raise ValueError("QSA_RECEIPTS")
    refs={};names=set()
    for r in receipts:
        if not isinstance(r,dict) or set(r)!={"file","sha256","role"} or not digest(r["sha256"]) or not isinstance(r["file"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",r["file"]) or ".." in r["file"] or r["file"] in names or r["sha256"] in refs or r["role"] not in ("PRICE","EPS","CALENDAR","SHARE_BASIS"):raise ValueError("QSA_RECEIPT")
        refs[r["sha256"]]=r["role"];names.add(r["file"])
    if set(refs.values())!={"PRICE","EPS","CALENDAR","SHARE_BASIS"} or refs.get(body["share_basis_sha256"])!="SHARE_BASIS":raise ValueError("QSA_RECEIPT_SCOPE")
    prices=body["prices"];calendar=body["calendar_sessions"];eps=body["eps_vintages"]
    if not isinstance(prices,list) or not 760<=len(prices)<=3000 or not isinstance(calendar,list) or len(calendar)!=len(prices) or not isinstance(eps,list) or not 12<=len(eps)<=160:raise ValueError("QSA_HISTORY_SIZE")
    dated=[];last=None;months={}
    for row,c in zip(prices,calendar):
        if not isinstance(row,dict) or set(row)!={"date","close","source_sha256"} or not isinstance(c,dict) or set(c)!={"date","source_sha256"} or c["date"]!=row["date"] or refs.get(c["source_sha256"])!="CALENDAR" or refs.get(row["source_sha256"])!="PRICE" or not num(row["close"]):raise ValueError("QSA_PRICE")
        stamp=day(row["date"])
        if stamp>=today or stamp>reviewed or last is not None and not 0<(stamp-last).days<=7:raise ValueError("QSA_SESSION")
        if dated and not .2<=row["close"]/dated[-1][1]<=5:raise ValueError("QSA_PRICE_DISCONTINUITY")
        dated.append((stamp,row["close"],row["source_sha256"]));months[(stamp.year,stamp.month)]=dated[-1];last=stamp
    if (today-last).days>7:raise ValueError("QSA_STALE_PRICE")
    vintages=[];keys=set()
    for row in eps:
        if not isinstance(row,dict) or set(row)!={"period_end","published_on","diluted_ttm_eps","source_sha256"} or refs.get(row["source_sha256"])!="EPS" or not num(row["diluted_ttm_eps"]):raise ValueError("QSA_EPS")
        period,published=day(row["period_end"]),day(row["published_on"])
        if period>=published or published>reviewed or published-period>timedelta(days=180) or (period,published) in keys:raise ValueError("QSA_EPS_VINTAGE")
        keys.add((period,published));vintages.append((period,published,row["diluted_ttm_eps"],row["source_sha256"]))
    # Never use a later release to backfill earlier price dates; require
    # strict earlier publication day where intraday publication time is absent.
    observations=[]
    for stamp,close,source in months.values():
        candidates=[x for x in vintages if x[1]<stamp and 0<(stamp-x[1]).days<=180 and 0<(stamp-x[0]).days<=270]
        if not candidates:continue
        period,published,earnings,eps_source=max(candidates,key=lambda x:(x[0],x[1]))
        observations.append({"price_date":stamp.isoformat(),"raw_close":close,"diluted_ttm_eps":earnings,"earnings_published_on":published.isoformat(),"price_source_sha256":source,"earnings_source_sha256":eps_source})
    # The first and last months may be partial, but the signed observed
    # dates remain explicit. Reject interior missing months, not forward-fill.
    observations=observations[-120:]
    if not 36<=len(observations)<=120 or observations[-1]["price_date"]!=last.isoformat():raise ValueError("QSA_EPS_COVERAGE")
    dates=[day(o["price_date"]) for o in observations]
    if any((b.year-a.year)*12+b.month-a.month!=1 for a,b in zip(dates,dates[1:])):raise ValueError("QSA_MONTH_GAP")
    if any(not .1<=o["raw_close"]/o["diluted_ttm_eps"]<=500 for o in observations):raise ValueError("QSA_PE_RANGE")
    monthly={"schema":multiple.VERSION,"isin":isin,"exchange":exchange,"reviewed_on":body["reviewed_on"],"expires_on":body["expires_on"],"basis":"REVIEWED_POINT_IN_TIME_CONSOLIDATED_DILUTED_TTM_SAME_SHARE_BASIS","observations":observations}
    return {"monthly":monthly,"daily_prices":[v for _,v,_ in dated],"daily_dates":[d.isoformat() for d,_,_ in dated],"review_sha256":sha256(canonical(body)).hexdigest(),"basis":BASIS}

def load(isin,exchange,today,directory=DIRECTORY):
    if not exact_isin(isin) or exchange not in ("NSE","BSE"):return None
    # No unreviewed source files may produce a model result.
    try:
        path=directory/f"qsa-pit-history-{exchange}-{isin}.json"
        payload=bounded_read(path,2_000_000)
        body=verify_envelope(json.loads(payload,object_pairs_hook=_unique),directory/"valuation-review-public-key.bin")
        prepared=prepare(body,isin,exchange,today)
        total=0
        for r in body["receipts"]:
            if r["file"] in (path.name,"valuation-review-public-key.bin"):return None
            raw=bounded_read(directory/r["file"],8_000_000);total+=len(raw)
            if total>64_000_000 or sha256(raw).hexdigest()!=r["sha256"]:return None
        if bounded_read(path,2_000_000)!=payload:return None
        return prepared
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return None

def fit_joint(prices,earnings):
    if len(prices)!=len(earnings) or len(prices)<36 or any(not num(x) for x in prices+earnings):return None
    multiples=[p/e for p,e in zip(prices,earnings)]
    fit=multiple.fit(multiples)
    if fit is None:return None
    phi,mu,_=fit
    eg=[log(b/a) for a,b in zip(earnings,earnings[1:])]
    pr=[log(b/a) for a,b in zip(prices,prices[1:])]
    pe=[log(v) for v in multiples]
    residual=[b-mu-phi*(a-mu) for a,b in zip(pe,pe[1:])]
    if sum(abs(x)>1e-8 for x in eg)<4 or any(abs(x)>log(3) for x in eg+pr) or not 0<pstdev(pr)<=.5:return None
    return {"phi":phi,"mu":mu,"price_mean":mean(pr),"price_sigma":pstdev(pr),"innovations":list(zip(eg,residual)),"last_pe":pe[-1],"last_eps":log(earnings[-1]),"last_price":prices[-1]}

def distributions(model,h,seed,paths):
    rng=Random(seed);technical=[];fundamental=[]
    for _ in range(paths):
        x=rng.gauss(model["price_mean"]*h,model["price_sigma"]*sqrt(h))
        pe,e=model["last_pe"],model["last_eps"]
        for _ in range(h):
            growth,shock=rng.choice(model["innovations"])
            e+=growth;pe=model["mu"]+model["phi"]*(pe-model["mu"])+shock
        relative=pe+e-log(model["last_price"])
        if not -40<x<40 or not -40<relative<40:return None
        technical.append(exp(x));fundamental.append(exp(relative))
    # Equal-weight empirical distribution mixture. Fixed weights are a
    # challenger, not claimed to be calibrated or selected on holdout results.
    return {"PRICE_ONLY":technical,"FUNDAMENTAL_EPS_PE":fundamental,"EQUAL_WEIGHT_MIXTURE":technical+fundamental}

def _stats(values,anchor):
    return {"p10_price":round(anchor*quantile(values,.1),4),"p50_price":round(anchor*quantile(values,.5),4),"p90_price":round(anchor*quantile(values,.9),4),
            "negative_path_percent":round(100*mean(x<1 for x in values),3),"paths":len(values)}

def _review(prices,earnings,h):
    lanes={k:[] for k in ("PRICE_ONLY","FUNDAMENTAL_EPS_PE","EQUAL_WEIGHT_MIXTURE")}
    total=0
    for i in range(36,len(prices)-h+1,h):
        total+=1
        m=fit_joint(prices[:i],earnings[:i])
        if not m:continue
        # Fixed chronological seed; later values cannot change previous draws.
        dist=distributions(m,h,24001+i*61+h,128)
        if not dist:continue
        actual=prices[i+h-1]/prices[i-1]
        for k,values in dist.items():
            lo,mid,hi=(quantile(values,x) for x in (.1,.5,.9));prob=mean(v<1 for v in values)
            lanes[k].append((lo,mid,hi,prob,actual))
    out={}
    for k,rows in lanes.items():
        result={"windows":len(rows),"eligible_windows":total,"status":"DESCRIPTIVE_HOLDOUT" if len(rows)>=12 else "INSUFFICIENT_CALIBRATION_WINDOWS","qualified":False}
        if rows:result.update(interval_coverage_percent=round(100*mean(lo<=a<=hi for lo,_,hi,_,a in rows),3),median_error_pp=round(100*mean(abs(mid-a) for _,mid,_,_,a in rows),3),unchanged_baseline_error_pp=round(100*mean(abs(1-a) for *_,a in rows),3),loss_brier=round(mean((p-(a<1))**2 for _,_,_,p,a in rows),6))
        out[k]=result
    return out

def report(prepared):
    unavailable={"status":"REVIEWED_POINT_IN_TIME_HISTORY_REQUIRED","qualified":False,"horizons":[],"notice":NOTICE}
    if not prepared:return unavailable
    monthly=prepared["monthly"]["observations"];prices=[r["raw_close"] for r in monthly];earnings=[r["diluted_ttm_eps"] for r in monthly]
    daily=prepared["daily_prices"]
    # Full reviewed 3–12-year daily history, rather than the 500-row UI window.
    daily_validation=[]
    for h in (21,63,126,252,504,756,1260):
        daily_validation.append({"sessions":h,"eligible_windows":max(0,(len(daily)-1-price_model.TRAIN)//h),"lognormal":price_model._historical_review(daily,h,41000+h,False),"jump_diffusion":price_model._historical_review(daily,h,42000+h,True)})
    base={**unavailable,"as_of":monthly[-1]["price_date"],"reference_close":prices[-1],"monthly_observations":len(monthly),"daily_observations":len(daily),"history_review_sha256":prepared["review_sha256"],"daily_validation":daily_validation,"weighting":"FIXED_EQUAL_MIXTURE_NOT_CALIBRATED"}
    model=fit_joint(prices,earnings)
    if not model:return {**base,"status":"NO_STABLE_JOINT_MODEL_FIT"}
    for h in HORIZONS:
        dist=distributions(model,h,53100+h,2048);review=_review(prices,earnings,h)
        if dist:
            base["horizons"].append({"months":h,"models":[{"model":k,"status":"CONDITIONAL_EXPERIMENT",**_stats(values,prices[-1]),"historical_review":review[k]} for k,values in dist.items()]})
    if base["horizons"]:base["status"]="CONDITIONAL_JOINT_PRICE_EPS_MULTIPLE_EXPERIMENT"
    return base
