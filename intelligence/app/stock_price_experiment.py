"""Native, bounded price-distribution experiments, never trading targets.

Models use observed adjusted close returns, with explicit data and model gaps.
The numerical output is conditional on stationarity, not a qualified forecast.
"""
from datetime import date
from hashlib import sha256
from math import exp, log, sqrt, isfinite
from random import Random
from statistics import mean, median, pstdev
from . import replay_evidence as evidence
from .historical_diagnostics import quantile
from . import finsight_research

VERSION="ATLAS-QSA-PRICE-EXPERIMENT-1"
HORIZONS={"3M":63,"6M":126,"1Y":252,"2Y":504,"3Y":756,"5Y":1260}
NOTICE="Conditional model distributions on historical adjusted closes; not fair value, calibrated future probabilities, targets or investment qualification. Long-horizon extrapolation is particularly uncertain."
TRAIN=252
PATHS=4096

def fit(prices):
    if len(prices)<TRAIN+1:return None
    if any(type(v) not in (int,float) or not isfinite(v) or not 0<v<=1e12 for v in prices):return None
    returns=[log(b/a) for a,b in zip(prices,prices[1:])]
    if any(abs(x)>log(3) for x in returns):return None
    volatility=pstdev(returns)
    if not 0<volatility<=.25:return None
    center=median(returns);scale=1.4826*median(abs(x-center) for x in returns)
    jump=None
    if scale>0:
        tails=[x-center for x in returns if abs(x-center)>4*scale]
        ordinary=[x for x in returns if abs(x-center)<=4*scale]
        if 5<=len(tails)<=len(returns)*.1 and len(ordinary)>=200 and pstdev(ordinary)>0:
            jump={"frequency":len(tails)/len(returns),"mean":mean(tails),"sigma":pstdev(tails),
                  "ordinary_mean":mean(ordinary),"ordinary_sigma":pstdev(ordinary),"observations":len(tails)}
    return {"mean":mean(returns),"sigma":volatility,"jump":jump,"observations":len(returns)}

def _poisson(rng,rate):
    # Exact Poisson count via exponential interarrival times; bounded by the
    # input model's observed jump-rate ceiling and maximum horizon.
    count=0;elapsed=rng.expovariate(1)
    while elapsed<=rate:
        count+=1;elapsed+=rng.expovariate(1)
    return count

def distribution(model,horizon,seed,*,jump=False,paths=PATHS):
    if jump and not model.get("jump"):return None
    rng=Random(seed);samples=[]
    for _ in range(paths):
        if jump:
            j=model["jump"];n=_poisson(rng,j["frequency"]*horizon)
            value=rng.gauss(j["ordinary_mean"]*horizon,j["ordinary_sigma"]*sqrt(horizon))
            if n:value+=rng.gauss(j["mean"]*n,j["sigma"]*sqrt(n))
        else:value=rng.gauss(model["mean"]*horizon,model["sigma"]*sqrt(horizon))
        if not -50<value<50:return None
        samples.append(exp(value))
    return {"p10_factor":quantile(samples,.1),"p50_factor":quantile(samples,.5),"p90_factor":quantile(samples,.9),
            "negative_fraction":sum(x<1 for x in samples)/len(samples),"paths":paths}

def holdout_price_errors(predictions):
    """Compare each median forecast and unchanged price on the same folds."""
    errors,baseline_errors=zip(*((100*abs(predicted-actual),100*abs(1-actual)) for predicted,actual in predictions))
    mean_error=round(mean(errors),3)
    return {"median_error_pp":mean_error,"mean_absolute_error_pp":mean_error,
            "median_absolute_error_pp":round(median(errors),3),
            "unchanged_baseline_error_pp":round(mean(baseline_errors),3),
            "unchanged_baseline_median_absolute_error_pp":round(median(baseline_errors),3)}

def _historical_review(prices,horizon,seed,jump):
    # Non-overlapping holdout outcomes; estimates use only preceding sessions.
    rows=[]
    for i in range(TRAIN,len(prices)-horizon,horizon):
        model=fit(prices[i-TRAIN:i+1])
        if not model:continue
        dist=distribution(model,horizon,seed+i,jump=jump,paths=512)
        if not dist:continue
        actual=prices[i+horizon]/prices[i]
        rows.append((dist,actual))
    eligible=max(0,(len(prices)-TRAIN-1)//horizon)
    if not rows:return {"status":"NO_HOLDOUT_WINDOWS","windows":0,"eligible_windows":eligible,"qualified":False}
    return {"status":"DESCRIPTIVE_SMALL_SAMPLE" if len(rows)<12 else "DESCRIPTIVE_HOLDOUT",
            "windows":len(rows),"eligible_windows":eligible,
            "interval_coverage_percent":round(100*mean(d["p10_factor"]<=v<=d["p90_factor"] for d,v in rows),3),
            **holdout_price_errors((d["p50_factor"],v) for d,v in rows),
            "loss_brier":round(mean((d["negative_fraction"]-(v<1))**2 for d,v in rows),6),
            "qualified":False}

def holdout_diagnostics(prices):
    """Bounded historical diagnostics; fixed seeds do not depend on later observations."""
    return {name:{label:_historical_review(prices,h,41000+h,jump) for label,jump in (("LOGNORMAL",False),("JUMP_DIFFUSION",True))} for name,h in HORIZONS.items()}

def report(raw,calendar,today,instrument_id):
    result={"methodology":VERSION,"status":"WITHHELD","qualified":False,"instrument_id":instrument_id,"horizons":[],"notice":NOTICE}
    identity=raw.get("instrument",{}) if isinstance(raw,dict) else {}
    rows=raw.get("candles",[]) if isinstance(raw,dict) else []
    if (not isinstance(identity,dict) or identity.get("id")!=instrument_id or identity.get("exchange") not in ("NSE","BSE")
            or not evidence.exact_isin(identity.get("isin")) or identity.get("active") is not True
            or identity.get("listing_status")!="ACTIVE" or identity.get("series")!="EQ"
            or identity.get("instrument_type") not in ("EQ","EQUITY","STOCK")):
        return {**result,"blockers":["EXACT_ACTIVE_EQUITY_IDENTITY_REQUIRED"]}
    result.update(isin=identity["isin"],exchange=identity["exchange"],symbol=identity.get("symbol"))
    if not isinstance(rows,list) or not TRAIN+1<=len(rows)<=500:
        return {**result,"blockers":["MINIMUM_ADJUSTED_HISTORY_REQUIRED"]}
    manifest=evidence.full_manifest(rows,today)
    if not manifest or len(manifest["observations"])!=len(rows):
        return {**result,"blockers":["SINGLE_SOURCE_COMPLETED_ADJUSTED_HISTORY_REQUIRED"]}
    audit=evidence.session_audit(manifest,calendar,identity["exchange"],today,official_special=True)
    if audit["status"] not in ("STORED_SESSIONS_MATCHED",evidence.DAILY_SPECIAL_MATCH):
        return {**result,"blockers":["MATCHED_HISTORICAL_SESSIONS_REQUIRED"],"calendar_status":audit["status"]}
    action=evidence.corporate_action_status(identity,manifest,require_scope=True,today=today)
    if action!="NO_RECORDED_CROSSING_ACTION":
        return {**result,"blockers":["CORPORATE_ACTION_RECONCILIATION_REQUIRED"],"action_status":action}
    prices=[float(r["close"]) for r in rows]
    result["finsight_diagnostics"]=finsight_research.describe(rows)
    model=fit(prices[-(TRAIN+1):])
    if model is None:return {**result,"blockers":["MODEL_INPUTS_OUTSIDE_RESEARCH_BOUNDS"]}
    seed=int(sha256((VERSION+manifest["digest"]).encode()).hexdigest()[:16],16)
    for name,h in HORIZONS.items():
        models=[]
        for label,jump in (("HISTORICAL_LOGNORMAL",False),("EMPIRICAL_JUMP_DIFFUSION",True)):
            dist=distribution(model,h,seed+h,jump=jump)
            if not dist:
                models.append({"model":label,"status":"INSUFFICIENT_MODEL_EVIDENCE"});continue
            models.append({"model":label,"status":"CONDITIONAL_EXPERIMENT","paths":dist["paths"],
                "p10_price":round(prices[-1]*dist["p10_factor"],4),"p50_price":round(prices[-1]*dist["p50_factor"],4),
                "p90_price":round(prices[-1]*dist["p90_factor"],4),
                "negative_path_percent":round(100*dist["negative_fraction"],3),
                "historical_review":_historical_review(prices,h,41000+h,jump)})
        result["horizons"].append({"horizon":name,"approximate_sessions":h,"models":models})
    result.update(status="CONDITIONAL_PRICE_DISTRIBUTIONS",as_of=manifest["last_date"],reference_close=prices[-1],
        history_count=len(rows),history_fingerprint=manifest["digest"],source=rows[-1]["source_code"],
        training_sessions=TRAIN,annualized_observed_volatility_percent=round(100*model["sigma"]*sqrt(252),4),
        observed_jump_count=(model["jump"] or {}).get("observations"),calendar_status=audit["status"],
        blockers=["INDEPENDENT_MODEL_CALIBRATION_REQUIRED","FUNDAMENTAL_AND_VALUATION_EVIDENCE_SEPARATE","CORPORATE_ACTION_COMPLETENESS_NOT_INDEPENDENTLY_CERTIFIED"])
    return result
