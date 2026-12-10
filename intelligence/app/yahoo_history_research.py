"""Owner-authorized local Yahoo daily export research; no network or canonical writes.

Yahoo's India terms require prior permission for automated collection. A local
import is not an automated Yahoo download. Explicit export/use rights and an
exact listing mapping are required even for these descriptive observations.
"""
import csv,io,json,os,re
from datetime import date,datetime,timedelta
from hashlib import sha256
from math import isfinite,log,sqrt
from pathlib import Path
from statistics import pstdev
from zoneinfo import ZoneInfo
from . import company_venues, publisher_scope, replay_evidence
from .independent_valuation import bounded_read

VERSION="YAHOO-LOCAL-DAILY-RESEARCH-1"
DIRECTORY=Path("/app/filing-reports")
MANIFEST="yahoo-history-imports.json"
NOTICE="Owner-imported Yahoo reported adjusted-close history, not independently authenticated or verified exchange OHLCV. Calendar and current listing matched; no execution, target, qualification or canonical candle replacement."
HEADER=["Date","Open","High","Low","Close","Adj Close","Volume"]
FIELDS={"isin","exchange","symbol","yahoo_symbol","file","sha256","currency","exported_on","valid_until","permission_reference"}
IST=ZoneInfo("Asia/Kolkata")

def day(value):
    result=date.fromisoformat(value)
    if result.isoformat()!=value:raise ValueError("DATE")
    return result

def parse_csv(raw,today):
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if next(reader,None)!=HEADER:raise ValueError("CSV_HEADER")
    rows=[]
    for r in reader:
        if len(r)!=7 or len(rows)>=3000:raise ValueError("CSV_SIZE_OR_SHAPE")
        d=day(r[0])
        if d>=today or rows and d<=rows[-1][0]:raise ValueError("SESSION_ORDER")
        if any(not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",s) or len(s)>40 for s in r[1:6]) or not re.fullmatch(r"[0-9]{1,16}",r[6]):raise ValueError("NUMERIC_FORMAT")
        o,h,l,c,adj=map(float,r[1:6]);v=int(r[6])
        if not all(isfinite(x) and 0<x<=1e12 for x in (o,h,l,c,adj)) or h<max(o,c,l) or l>min(o,c,h) or v>10**15:raise ValueError("PRICE_SHAPE")
        rows.append((d,adj))
    if not 253<=len(rows)<=3000:raise ValueError("HISTORY_DEPTH")
    return rows

def mapping(entry,today):
    if not isinstance(entry,dict) or set(entry)!=FIELDS or not replay_evidence.exact_isin(entry["isin"]) or entry["exchange"] not in ("NSE","BSE") or entry["currency"]!="INR":raise ValueError("IDENTITY")
    s=entry["symbol"];y=entry["yahoo_symbol"];f=entry["file"];h=entry["sha256"];p=entry["permission_reference"]
    if not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9._&-]{1,40}",s) or not isinstance(y,str) or not re.fullmatch(r"[A-Z0-9._&-]{1,40}\.(NS|BO)",y):raise ValueError("TICKER")
    if entry["exchange"]=="NSE" and y!=s+".NS":raise ValueError("NSE_TICKER")
    if entry["exchange"]=="BSE" and not y.endswith(".BO"):raise ValueError("BSE_TICKER")
    if not isinstance(f,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.csv",f) or ".." in f or not isinstance(h,str) or not re.fullmatch(r"[a-f0-9]{64}",h):raise ValueError("RECEIPT")
    if not isinstance(p,str) or not 8<=len(p.strip())<=200:raise ValueError("PERMISSION")
    exported=day(entry["exported_on"]);expires=day(entry["valid_until"])
    if not exported<=today<=expires or (today-exported).days>7:raise ValueError("STALE_EXPORT")
    return entry

def summarize(snapshot,instant,calendar_loader,directory=DIRECTORY):
    base={"methodology":VERSION,"status":"NO_AUTHORIZED_EXPORTS","items":[],"qualified":False,"notice":NOTICE}
    if snapshot.get("enabled") is not True or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()!="true":return base
    today=instant.astimezone(IST).date()
    try:
        manifest=publisher_scope.load_json(directory/MANIFEST)
        if not isinstance(manifest,dict) or set(manifest)!={"schema","sources"} or manifest["schema"]!=VERSION or not isinstance(manifest["sources"],list) or len(manifest["sources"])>32:raise ValueError("MANIFEST")
        entries=[mapping(x,today) for x in manifest["sources"]]
        keys={(x["isin"],x["exchange"]) for x in entries}
        if len(keys)!=len(entries) or len({x["file"] for x in entries})!=len(entries):raise ValueError("DUPLICATE")
    except FileNotFoundError:return base
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return {**base,"status":"EXPORT_MANIFEST_REVIEW_REQUIRED"}
    venues=company_venues.collect(snapshot,instant);calendars={};items=[]
    for x in entries:
        try:
            matches=[v for v in venues.get(x["isin"],[]) if v.get("exchange")==x["exchange"] and v.get("symbol")==x["symbol"]]
            if len(matches)!=1 or matches[0].get("security_state") in company_venues.SPECIAL:continue
            identity=matches[0];venue=x["exchange"]
            raw=bounded_read(directory/x["file"],1_000_000)
            if sha256(raw).hexdigest()!=x["sha256"]:continue
            rows=parse_csv(raw,today)
            if rows[-1][0]>day(x["exported_on"]):continue
            # Use at most the last 500 observations for the current bounded
            # session audit. This is explicitly not a 5-year coverage claim.
            recent=rows[-500:]
            if venue not in calendars:
                try:calendars[venue]=calendar_loader(venue)
                except Exception:calendars[venue]=None
            manifest={"first_date":recent[0][0].isoformat(),"observations":[r[0].isoformat() for r in recent]}
            audit=replay_evidence.session_audit(manifest,calendars[venue],venue,today,official_special=True)
            if audit["status"] not in ("STORED_SESSIONS_MATCHED",replay_evidence.DAILY_SPECIAL_MATCH):continue
            if not 1<=(today-recent[-1][0]).days<=5 or identity.get("as_of") not in (None,recent[-1][0].isoformat()):continue
            prices=[v for _,v in recent];returns=[log(b/a) for a,b in zip(prices,prices[1:])]
            if any(abs(v)>log(3) for v in returns):continue
            items.append({"isin":x["isin"],"instrument_id":identity["id"],"exchange":venue,"symbol":x["symbol"],"yahoo_symbol":x["yahoo_symbol"],"as_of":recent[-1][0].isoformat(),
                "source_sha256":x["sha256"],"calendar_status":audit["status"],"observations":len(recent),
                "adjusted_return_252_sessions_percent":round(100*(prices[-1]/prices[-253]-1),4),
                "annualized_observed_volatility_percent":round(100*pstdev(returns[-252:])*sqrt(252),4),
                "above_200_session_mean":prices[-1]>sum(prices[-200:])/200,
                "qualified":False})
        except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError,csv.Error):continue
    return {**base,"status":"REPORTED_HISTORY_AVAILABLE" if items else "NO_CURRENT_MATCHED_EXPORTS","items":items}
