"""Native descriptive research; no external services or investment qualification."""
from math import log, sqrt, isfinite
from statistics import mean, median, pstdev
from hashlib import sha256
from datetime import datetime
import json
import re

NOTICE = "Historical descriptive observations and causal challenger only. No calibrated live probability, transaction inference or investment qualification."
FEATURES = ("return_5", "return_20", "volatility_20", "volume_ratio", "trend_60")
HORIZON = 5
MIN_TRAIN = 80
MIN_TEST = 20

def _label(value):
    return 0 if value < -.02 else 2 if value > .02 else 1

def _features(prices, volumes, t):
    if t < 60:
        return None
    history = prices[t-20:t+1]
    vol = pstdev([log(b/a) for a,b in zip(history,history[1:])])
    base = median(volumes[t-20:t])
    if base <= 0:
        return None
    values = (prices[t]/prices[t-5]-1, prices[t]/prices[t-20]-1,
              vol, volumes[t]/base, prices[t]/prices[t-60]-1)
    return values if all(isfinite(x) for x in values) else None

def _regime(f):
    return "RISING" if f[-1] >= .05 else "FALLING" if f[-1] <= -.05 else "SIDEWAYS"

def _fit_predict(training, current, *, exclude=None):
    # Same-regime nearest neighbors with training-only scaling; no silent
    # cross-regime fallback when the relevant regime is underrepresented.
    sample = [(f,y) for f,y in training if _regime(f)==_regime(current)]
    if len(sample) < MIN_TRAIN:
        return None
    scales = [pstdev([f[i] for f,_ in sample]) for i in range(len(FEATURES))]
    active = [i for i,s in enumerate(scales) if s>1e-12 and i!=exclude]
    if not active:
        return None
    nearest = sorted(enumerate(sample), key=lambda pair: (
        sum(((pair[1][0][i]-current[i])/scales[i])**2 for i in active),pair[0]))[:25]
    # Compare against the same regime's empirical class-frequency baseline.
    model = [sum(y==k for _,(_,y) in nearest)/len(nearest) for k in range(3)]
    baseline = [sum(y==k for _,y in sample)/len(sample) for k in range(3)]
    return model,baseline,len(sample)

def _brier(p,y):
    return sum((v-(i==y))**2 for i,v in enumerate(p))

def describe(rows):
    result = {"status":"WITHHELD","qualified":False,"notice":NOTICE,
              "prediction":{"status":"INSUFFICIENT_CAUSAL_EVIDENCE"}}
    try:
        if not isinstance(rows,list) or not 253<=len(rows)<=500:
            return result
        prices=[float(r["close"]) for r in rows]
        volumes=[float(r["volume"]) for r in rows]
        if any(not isfinite(x) or not 0<x<=1e12 for x in prices) or any(
                not isfinite(x) or not 0<=x<=1e18 for x in volumes):
            return result
        returns=[b/a-1 for a,b in zip(prices,prices[1:])]
        if any(abs(x)>.8 for x in returns):
            return result
        scale=pstdev(returns)
        center=mean(returns)
        anomalies=[]
        # Each outlier uses the preceding 60 observations, never future returns.
        for i in range(60,len(returns)):
            window=returns[i-60:i]
            sd=pstdev(window)
            if sd>0:
                z=(returns[i]-mean(window))/sd
                if abs(z)>=3:
                    anomalies.append({"date":rows[i+1]["trade_date"],"return_percent":round(100*returns[i],4),"prior_z":round(z,3)})
        features={t:f for t in range(60,len(prices)) if (f:=_features(prices,volumes,t)) is not None}
        labels={t:_label(prices[t+HORIZON]/prices[t]-1) for t in features if t+HORIZON<len(prices)}
        latest=features.get(len(prices)-1)
        volume_outliers=[]
        for t in range(20,len(volumes)):
            base=median(volumes[t-20:t])
            if base>0 and volumes[t]/base>=3:
                volume_outliers.append({"date":rows[t]["trade_date"],"prior_median_ratio":round(volumes[t]/base,3)})
        result.update(status="HISTORICAL_OBSERVATIONS",volume_outlier_count=len(volume_outliers),recent_volume_outliers=volume_outliers[-10:],observations=len(returns),
            mean_daily_return_percent=round(100*center,5),daily_volatility_percent=round(100*scale,5),
            annualized_volatility_percent=round(100*scale*sqrt(252),4),
            price_outlier_count=len(anomalies),recent_price_outliers=anomalies[-10:],
            current_regime=_regime(latest) if latest else "UNAVAILABLE")
        if latest is None:
            return result
        def training(t):
            return [(features[j],y) for j,y in labels.items() if j+HORIZON<=t]
        scores=[]; matrix=[[0]*3 for _ in range(3)]; reliability=[[[] for _ in range(5)] for _ in range(3)]; ablation=[[] for _ in FEATURES]
        for t in range(60,len(prices)-HORIZON,HORIZON):
            if t not in labels or _regime(features[t])!=_regime(latest):
                continue
            # Only labels whose full horizon ended by this feature observation.
            train=training(t)
            fitted=_fit_predict(train,features[t])
            if fitted is None:
                continue
            p,b,_=fitted;y=labels[t]
            full=_brier(p,y)
            scores.append((full,_brier(b,y)))
            # Fixed feature exclusions on identical chronological holdouts.
            # Never choose a model using these diagnostic results.
            for k in range(len(FEATURES)):
                reduced=_fit_predict(train,features[t],exclude=k)
                if reduced:ablation[k].append(_brier(reduced[0],y)-full)
            for k,prob in enumerate(p):reliability[k][min(4,int(prob*5))].append((prob,int(y==k)))
            matrix[y][max(range(3),key=lambda k:p[k])]+=1
        current=_fit_predict(training(len(prices)-1),latest)
        diagnostics={"status":"SUPPRESSED","holdout_windows":len(scores),"validation_regime":_regime(latest),
                     "confusion_matrix":matrix,"horizon_sessions":HORIZON,
                     "classes":["DOWN_GT_2_PERCENT","WITHIN_2_PERCENT","UP_GT_2_PERCENT"]}
        if scores:
            diagnostics["feature_ablation"]=[{"feature":name,"matched_windows":len(values),"brier_increase_without_feature":round(mean(values),6)} for name,values in zip(FEATURES,ablation) if len(values)>=MIN_TEST]
            diagnostics["reliability_bins"]=[{"class":k,"bin":j,"observations":len(values),"mean_fraction":round(mean(x for x,_ in values),4),"observed_frequency":round(mean(y for _,y in values),4)} for k,bins in enumerate(reliability) for j,values in enumerate(bins) if values]
            diagnostics.update(model_brier=round(mean(x for x,_ in scores),6),
                               baseline_brier=round(mean(y for _,y in scores),6))
        if current and len(scores)>=MIN_TEST and all(sum(r)>=3 for r in matrix) and mean(x for x,_ in scores)<mean(y for _,y in scores):
            p,_,n=current
            diagnostics.update(status="UNQUALIFIED_HISTORICAL_CHALLENGER",training_count=n,
                               historical_neighbor_class_fractions=[round(x,4) for x in p])
        result["prediction"]=diagnostics
        return result
    except (ValueError,TypeError,KeyError,OverflowError,ArithmeticError):
        return {"status":"WITHHELD","qualified":False,"notice":NOTICE,"prediction":{"status":"INVALID_INPUT"}}

def company_context(isin, findings, news, ownership, reviews, deal_evidence):
    """Summarize existing exact-company evidence; never classify headline as fact."""
    articles=(news or {}).get("articles",[]) if (news or {}).get("isin")==isin else []
    groups={}
    for article in articles[:100]:
        if not isinstance(article,dict):
            continue
        headline=article.get("headline")
        ident=article.get("id")
        if not isinstance(headline,str) or not headline.strip() or not isinstance(ident,str):
            continue
        key=" ".join(re.findall(r"\w+",headline.casefold()))
        if not key:
            continue
        item=groups.setdefault(key,{"headline":headline,"article_ids":[],"topics":[]})
        if ident not in item["article_ids"]:
            item["article_ids"].append(ident)
        item["topics"]=sorted(set(item["topics"])|{t for t in article.get("topics",[]) if t in (
            "EARNINGS","REGULATORY","CORPORATE_ACTION","TRANSACTION","MANAGEMENT")})
    flags=sorted(set(f for f in findings if isinstance(f,str)))
    actual=sorted({r.get("provider") for r in (reviews or {}).get("reviews",[]) if isinstance(r,dict)
                   and r.get("provider") in ("CHATGPT_PLAN","GEMINI","GROQ","OLLAMA")})
    ownership=ownership or {}
    # A hash tracks changes in the bounded published evidence, not a recommendation.
    core={"review_findings":flags,"news_clusters":list(groups.values()),
          "ownership_period":ownership.get("latest_period"),
          "ownership_status":ownership.get("status","UNAVAILABLE"),
          "actual_review_providers":actual,"reported_deal_venues":sorted(deal_evidence)}
    return {**core,"status":"REVIEW_REQUIRED" if flags else "INCOMPLETE_EVIDENCE",
            "evidence_fingerprint":sha256(json.dumps(core,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
            "qualified":False,"notice":"Positive review prompts only. Matching headlines are not independent corroboration; missing disclosures, transaction evidence or AI reviews do not imply safety. No composite signal."}
