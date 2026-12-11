"""Reviewed, point-in-time log P/E mean-reversion experiment, never fair value."""
from datetime import date,timedelta
from math import exp,log,sqrt,isfinite
from statistics import mean,median
from pathlib import Path
from hashlib import sha256
import json,re
from .independent_valuation import bounded_read
from .reviewed_valuation_assumptions import verify_envelope,canonical,_unique
from .replay_evidence import exact_isin

VERSION="ATLAS-REVIEWED-MULTIPLE-HISTORY-1"
DIRECTORY=Path("/app/filing-reports")
NOTICE="Conditional log P/E mean reversion using reviewed monthly same-share-basis closes and then-known positive diluted trailing EPS. Not a forecast of earnings, future share price, fair value, or qualified investment decision."
HORIZONS=(3,6,12,24,36,60)

def _number(v):
    return type(v) in (int,float) and isfinite(v) and 0<v<=1e9

def _day(s):
    d=date.fromisoformat(s)
    if d.isoformat()!=s:raise ValueError("DATE")
    return d

def _month(d):return d.year*12+d.month

def fit(values):
    if len(values)<24 or any(not _number(v) or not .1<=v<=500 for v in values):return None
    x,y=[log(v) for v in values[:-1]],[log(v) for v in values[1:]]
    mx,my=mean(x),mean(y)
    denom=sum((a-mx)**2 for a in x)
    if denom<=1e-10:return None
    phi=sum((a-mx)*(b-my) for a,b in zip(x,y))/denom
    if not .05<=phi<=.98:return None
    mu=(my-phi*mx)/(1-phi)
    residual=[b-(1-phi)*mu-phi*a for a,b in zip(x,y)]
    sigma=sqrt(sum(v*v for v in residual)/(len(residual)-2))
    if not log(.1)<=mu<=log(500) or not 0<sigma<=1:return None
    return phi,mu,sigma

def project(model,last,h):
    phi,mu,sigma=model
    center=mu+phi**h*(log(last)-mu)
    spread=sigma*sqrt((1-phi**(2*h))/(1-phi**2))
    return [exp(center-1.281551565545*spread),exp(center),exp(center+1.281551565545*spread)]

def assess(body,isin,exchange,today):
    base={"status":"WITHHELD","qualified":False,"horizons":[],"notice":NOTICE}
    try:
        required={"schema","isin","exchange","reviewed_on","expires_on","observations","basis"}
        if not isinstance(body,dict) or set(body) not in (required,required|{"current_observation"}) or body["schema"]!=VERSION or body["isin"]!=isin or body["exchange"]!=exchange or body["basis"]!="REVIEWED_POINT_IN_TIME_CONSOLIDATED_DILUTED_TTM_SAME_SHARE_BASIS":return base
        reviewed,expires=_day(body["reviewed_on"]),_day(body["expires_on"])
        if not reviewed<=today<=expires<=reviewed+timedelta(days=90):return base
        rows=body["observations"]
        if not isinstance(rows,list) or not 36<=len(rows)<=120:return base
        values=[];dates=[]
        for row in rows:
            if set(row)!={"price_date","raw_close","diluted_ttm_eps","earnings_published_on","price_source_sha256","earnings_source_sha256"}:return base
            day,pub=_day(row["price_date"]),_day(row["earnings_published_on"])
            # A date-only publication cannot prove the EPS was public by the
            # same day's close. Keep the comparison and fit on the same basis.
            if not pub<day<=reviewed or (day-pub).days>180 or (dates and _month(day)!=_month(dates[-1])+1):return base
            if not all(isinstance(row[k],str) and re.fullmatch(r"[a-f0-9]{64}",row[k]) for k in ("price_source_sha256","earnings_source_sha256")):return base
            p,e=row["raw_close"],row["diluted_ttm_eps"]
            if not _number(p) or not _number(e) or not .1<=p/e<=500:return base
            dates.append(day);values.append(p/e)
        if (today-dates[-1]).days>45:return base
        # A signed independently observed current daily P/E can be compared
        # with the historical monthly baseline without adding an irregular
        # observation to the time-series model. A valid historical comparison
        # does not depend on a successful mean-reversion fit.
        comparison_day=dates[-1];current=values[-1];baseline=values[:-1]
        if "current_observation" in body:
            row=body["current_observation"]
            if not isinstance(row,dict) or set(row)!={"price_date","raw_close","diluted_ttm_eps","earnings_published_on","price_source_sha256","earnings_source_sha256"}:return base
            day,pub=_day(row["price_date"]),_day(row["earnings_published_on"])
            if not dates[-1]<day<=reviewed or not pub<day or (day-pub).days>180 or (day-dates[-1]).days>45 or not 1<=(today-day).days<=5:return base
            if not all(isinstance(row[k],str) and re.fullmatch(r"[a-f0-9]{64}",row[k]) for k in ("price_source_sha256","earnings_source_sha256")):return base
            p,e=row["raw_close"],row["diluted_ttm_eps"]
            if not _number(p) or not _number(e) or not .1<=p/e<=500:return base
            comparison_day=day;current=p/e;baseline=values
        evidence_hash=sha256(canonical(body)).hexdigest()
        base["dated_comparison"]={"status":"REVIEWED_DATED_MULTIPLE_COMPARISON","as_of":comparison_day.isoformat(),
            "current_multiple":round(current,4),"historical_median_multiple":round(median(baseline),4),
            "historical_observations":len(baseline),"evidence_sha256":evidence_hash,"qualified":False}
        model=fit(values)
        if model is None:return {**base,"blockers":["NO_STABLE_POSITIVE_MEAN_REVERSION_FIT"]}
        horizons=[]
        for h in HORIZONS:
            p=project(model,values[-1],h)
            samples=[]
            for i in range(24,len(values)-h+1,h):
                fitted=fit(values[:i])
                if fitted is None:continue
                q=project(fitted,values[i-1],h)
                actual=values[i+h-1]
                samples.append((q,actual,values[i-1]))
            review={"windows":len(samples),"status":"DESCRIPTIVE_SMALL_SAMPLE" if len(samples)<12 else "DESCRIPTIVE_HOLDOUT"}
            if samples:
                errors = [abs(q[1]-value) for q,value,_ in samples]
                baseline_errors = [abs(last-value) for _,value,last in samples]
                review.update(interval_coverage_percent=round(100*mean(q[0]<=v<=q[2] for q,v,_ in samples),2),
                    median_absolute_error=round(median(errors),4), mean_absolute_error=round(mean(errors),4),
                    unchanged_absolute_error=round(mean(baseline_errors),4),
                    unchanged_median_absolute_error=round(median(baseline_errors),4))
            horizons.append({"months":h,"p10_multiple":round(p[0],4),"p50_multiple":round(p[1],4),"p90_multiple":round(p[2],4),"historical_review":review})
        return {**base,"status":"CONDITIONAL_MULTIPLE_EXPERIMENT","as_of":dates[-1].isoformat(),"reviewed_on":reviewed.isoformat(),"observations":len(values),"current_multiple":round(values[-1],4),"historical_median_multiple":round(median(values[:-1]),4),"long_run_log_mean_multiple":round(exp(model[1]),4),"half_life_months":round(log(.5)/log(model[0]),4),"evidence_sha256":sha256(canonical(body)).hexdigest(),"horizons":horizons,"blockers":["INDEPENDENT_MODEL_CALIBRATION_REQUIRED"]}
    except (KeyError,TypeError,ValueError,ArithmeticError,AttributeError):return base

def read(isin,exchange,today,directory=DIRECTORY,*,prepared=None):
    unavailable={"status":"REVIEWED_MULTIPLE_HISTORY_UNAVAILABLE","qualified":False,"horizons":[],"notice":NOTICE}
    if not exact_isin(isin) or exchange not in ("NSE","BSE"):return unavailable
    try:
        path=directory/f"valuation-multiple-history-{exchange}-{isin}.json"
        # An explicitly present invalid legacy review is never bypassed.
        import os
        if not os.path.lexists(path):
            if prepared is None:
                from .reviewed_joint_forecast import load
                prepared=load(isin,exchange,today,directory)
            if prepared:
                result=assess(prepared["monthly"],isin,exchange,today)
                result.update(prepared_basis=prepared["basis"],history_review_sha256=prepared["review_sha256"])
                return result
            return unavailable
        envelope=json.loads(bounded_read(path,200000),object_pairs_hook=_unique)
        body=verify_envelope(envelope,directory/"valuation-review-public-key.bin")
        return assess(body,isin,exchange,today) if body is not None else unavailable
    except (OSError,TypeError,ValueError):return unavailable
