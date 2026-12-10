"""Causal-in-time descriptive event studies, not causal attribution.

Ownership uses first local observation, never a reconstructed publication date.
Price studies use previously gated exact adjusted completed-session candles.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from math import isfinite
from statistics import correlation,pstdev,median
from bisect import bisect_right
import json,sqlite3
from .publisher_scope import IST
from . import shareholding_research as ownership
from .replay_evidence import exact_isin

NOTICE="Historical observed price changes after the first local capture or dated broadcast. No causal attribution, inferred transaction or publication backdating. Missing coverage is not neutral sentiment."
def retain(db,report,isin,instant):
    try:
        block=report["sections"]["shareholding"];source=block["source"]
        if report["isin"]!=isin or not exact_isin(isin) or source["provider"]!="UPSTOX":return False
        stamp=datetime.fromisoformat(source["retrieved_at"])
        if stamp.tzinfo is None or not instant-timedelta(hours=24)<=stamp<=instant:return False
        today=stamp.astimezone(IST).date()
        result=ownership.summarize(report,today)
        if result["status"]!="COMPARABLE_QUARTERS":return False
        changes={v["category"]:v["change_pp"] for v in result["categories"]}
        if set(changes)!=set(ownership.CATEGORIES) or any(type(v) not in (float,int) or not isfinite(v) for v in changes.values()):return False
        period=result["latest_period"]
        # Never backfill prior quarters from a currently fetched history.
        payload=json.dumps({"changes":changes,"previous_period":result["previous_period"]},sort_keys=True,allow_nan=False)
        digest=sha256(payload.encode()).hexdigest()
        db.execute("""CREATE TABLE IF NOT EXISTS finsight_ownership_vintages(
            isin TEXT NOT NULL,period TEXT NOT NULL,first_observed TEXT NOT NULL,
            digest TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(isin,period,digest))""")
        db.execute("INSERT OR IGNORE INTO finsight_ownership_vintages VALUES(?,?,?,?,?)",(isin,period,stamp.isoformat(),digest,payload))
        db.execute("DELETE FROM finsight_ownership_vintages WHERE period<?",((today-timedelta(days=1100)).isoformat(),))
        return True
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return False

def read(connect,isin,instant):
    from .automatic_company_evidence import permitted
    if not permitted() or not exact_isin(isin):return []
    try:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='finsight_ownership_vintages' AND type='table'").fetchone():return []
            records=db.execute("""SELECT period,first_observed,digest,payload FROM finsight_ownership_vintages
                WHERE isin=? ORDER BY period DESC LIMIT 100""",(isin,)).fetchall()
        groups={}
        for period,stamp,digest,payload in records:
            observed=datetime.fromisoformat(stamp)
            if observed.tzinfo is None or observed>instant or sha256(payload.encode()).hexdigest()!=digest:continue
            groups.setdefault(period,[]).append({"period":period,"first_observed":stamp,**json.loads(payload)})
        return [v[0] for _,v in sorted(groups.items()) if len(v)==1]
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError):return []

def forward(rows,stamp,horizon):
    days=[r["trade_date"] for r in rows]
    # First close strictly after observation date; cannot use an earlier close
    # or assume intraday timing, holidays or execution prices.
    index=bisect_right(days,stamp.astimezone(IST).date().isoformat())
    if index+horizon>=len(rows) or index==0:return None
    if (date.fromisoformat(days[index])-stamp.astimezone(IST).date()).days>7:return None
    try:
        a,b=float(rows[index]["close"]),float(rows[index+horizon]["close"])
        if not all(isfinite(x) and x>0 for x in (a,b)):return None
        change=100*(b/a-1)
        return {"first_date":days[index],"last_date":days[index+horizon],"return_percent":round(change,5)} if isfinite(change) else None
    except (ValueError,TypeError,KeyError,ArithmeticError):return None

def study(rows,vintages,announcements,instant):
    result={"status":"AWAITING_MATURE_OBSERVATIONS","ownership_events":[],"ownership_correlations":[],"announcement_events":[],"qualified":False,"notice":NOTICE}
    prior_end=""
    for item in sorted(vintages,key=lambda v:v["first_observed"]):
        stamp=datetime.fromisoformat(item["first_observed"])
        if stamp>instant:continue
        matched=forward(rows,stamp,20)
        if not matched or matched["first_date"]<=prior_end:continue
        prior_end=matched["last_date"]
        result["ownership_events"].append({**matched,"period":item["period"],"first_observed":item["first_observed"],"changes":item["changes"]})
    events=result["ownership_events"]
    if len(events)>=8:
        for k in ownership.CATEGORIES:
            x=[v["changes"][k] for v in events];y=[v["return_percent"] for v in events]
            if pstdev(x)>0 and pstdev(y)>0:result["ownership_correlations"].append({"category":k,"observations":len(events),"correlation":round(correlation(x,y),5)})
    for event in announcements[:100]:
        try:
            stamp=datetime.fromisoformat(event["published_at"])
            if not timedelta(0)<=instant-stamp<=timedelta(days=30):continue
            matched=forward(rows,stamp,5)
            if matched:result["announcement_events"].append({**matched,"id":event["id"],"published_at":event["published_at"],"topics":event["topics"],"source_url":event["source_url"]})
        except (ValueError,TypeError,KeyError,AttributeError):continue
    if events or result["announcement_events"]:result["status"]="DESCRIPTIVE_OBSERVATIONS"
    return result
