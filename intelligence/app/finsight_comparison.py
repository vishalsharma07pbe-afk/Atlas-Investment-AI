"""Public same-session cash-equity comparisons; no holdings or provider calls."""
from itertools import combinations
from math import isfinite
from statistics import correlation,mean,pstdev
from . import replay_evidence as evidence

NOTICE="Exact matched historical cash-equity returns only, not a portfolio recommendation or forecast. No gap fill, mixed adjustment basis or duplicate company pairs."
WINDOW=60

def series(raw,calendar,today,requested):
    try:
        i=raw["instrument"];rows=raw["candles"]
        if (type(i.get("id")) is not int or i["id"]!=requested or not evidence.exact_isin(i.get("isin"))
            or i.get("exchange") not in ("NSE","BSE") or i.get("active") is not True
            or i.get("listing_status")!="ACTIVE" or i.get("series")!="EQ"
            or i.get("instrument_type") not in ("EQ","EQUITY","STOCK")):
            return None
        if not isinstance(rows,list) or not WINDOW+1<=len(rows)<=500:
            return None
        rows=rows[-(WINDOW+1):]
        manifest=evidence.full_manifest(rows,today)
        if not manifest or len(manifest["observations"])!=len(rows):
            return None
        audit=evidence.session_audit(manifest,calendar,i["exchange"],today)
        if audit["status"]!="STORED_SESSIONS_MATCHED":
            return None
        if evidence.corporate_action_status(i,manifest,require_scope=True,today=today)!="NO_RECORDED_CROSSING_ACTION":
            return None
        from datetime import date
        if not 1<=(today-date.fromisoformat(manifest["last_date"])).days<=4:
            return None
        close=[float(r["close"]) for r in rows]
        if any(not isfinite(v) or not 0<v<=1e12 for v in close):
            return None
        returns=[b/a-1 for a,b in zip(close,close[1:])]
        if any(not isfinite(v) or abs(v)>.8 for v in returns):
            return None
        return {"id":requested,"isin":i["isin"],"symbol":i["symbol"],"exchange":i["exchange"],
                "dates":[r["trade_date"] for r in rows],"returns":returns,"source":rows[-1]["source_code"],
                "history_fingerprint":manifest["digest"]}
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError):
        return None

def compare(ids,loaded,calendars,today):
    if (not isinstance(ids,list) or not 2<=len(ids)<=5 or len(set(ids))!=len(ids)
            or any(type(v) is not int or v<=0 for v in ids)):
        raise ValueError("INVALID_COMPARISON_IDENTITIES")
    series_by_id={};items=[]
    for n in ids:
        raw=loaded.get(n)
        identity=(raw or {}).get("instrument") or {}
        s=series(raw,calendars.get(identity.get("exchange")),today,n)
        if s:
            series_by_id[n]=s
            items.append({k:s[k] for k in ("id","isin","symbol","exchange","source","history_fingerprint")}|
                        {"status":"AVAILABLE","mean_daily_return_percent":round(100*mean(s["returns"]),5),
                         "daily_volatility_percent":round(100*pstdev(s["returns"]),5)})
        else:
            items.append({"id":n,"status":"MATCHED_ADJUSTED_HISTORY_REQUIRED"})
    pairs=[]
    for first,second in combinations(ids,2):
        a=series_by_id.get(first);b=series_by_id.get(second)
        out={"first_id":first,"second_id":second,"status":"UNAVAILABLE","correlation":None}
        if a and b:
            if a["isin"]==b["isin"]:out["status"]="SAME_COMPANY"
            elif a["dates"]!=b["dates"]:out["status"]="SESSION_WINDOWS_DIFFER"
            elif pstdev(a["returns"])==0 or pstdev(b["returns"])==0:out["status"]="CONSTANT_RETURN_SERIES"
            else:
                value=correlation(a["returns"],b["returns"])
                if isfinite(value):
                    out.update(status="HISTORICAL_MATCHED_CORRELATION",correlation=round(value,5),
                               observations=WINDOW,first_date=a["dates"][0],last_date=a["dates"][-1])
        pairs.append(out)
    count=sum(p["correlation"] is not None for p in pairs)
    return {"status":"AVAILABLE" if count==len(pairs) else "PARTIAL" if count else "UNAVAILABLE",
            "items":items,"pairs":pairs,"qualified":False,"notice":NOTICE}
