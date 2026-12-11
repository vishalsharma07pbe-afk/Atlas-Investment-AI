"""Owner-attested record of similar funds that are no longer listed (CO-03).

Purpose: survivorship disclosure. For each comparison window (1, 2, 3, 5 years) the coach says
how many similar funds existed at the window start and how many of them are no longer listed.
Closed funds are never ranked: they have no NAV on the shared end date.

Loader only. It never fetches and never creates the file. A missing, stale or invalid file is
ignored with a visible status, so the comparison keeps its "closed funds are not included" label
and shows no survivorship line. Evidence per scheme: it was listed in AMFI's NAV report for the
window-start snapshot date and is absent from the current AMFI listing.
"""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import json, os, re, stat
from . import fund_local_evidence as local

PATH=local.PATH.with_name("fund-closures.json")
VERSION="FUND-CLOSURES-2"
MAX_BYTES=3_000_000
MAX_ENTRIES=5000
STALE_DAYS=90
WINDOW_YEARS=(1,2,3,5)
SNAPSHOT_LAG_DAYS=14        # the snapshot is the latest report date up to 14 days before the window start
EVENTS=("CLOSED","MERGED","NO_LONGER_LISTED")
PLANS=("DIRECT","REGULAR")
OPTIONS=("GROWTH","IDCW")
NOTICE="Owner-attested list of similar funds that were listed at each window start and are no longer listed. They are counted, never ranked. An entry is called closed or merged only when the owner has confirmed it with a source."

def normalize_category(value:str)->str:
    """AMFI headers differ in spacing between reports: 'Open Ended Schemes ( Money Market )' vs 'Open Ended Schemes(Money Market)'."""
    return re.sub(r"\s*\)",")",re.sub(r"\s*\(\s*","(",re.sub(r"\s+"," ",value.strip())))

def _text(value,limit):
    return isinstance(value,str) and value==value.strip() and 1<=len(value)<=limit and value.isprintable()

def _url(value):
    if not _text(value,300):return False
    try:parts=urlsplit(value)
    except ValueError:return False
    return parts.scheme=="https" and bool(parts.hostname) and parts.username is None and parts.password is None and not parts.fragment

def _read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=MAX_BYTES:raise ValueError("SIZE")
        raw=f.read(MAX_BYTES+1);after=os.fstat(f.fileno())
        if len(raw)!=before.st_size or before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("CHANGED")
    return raw

def _snapshots(rows,current):
    if not isinstance(rows,list) or not 1<=len(rows)<=len(WINDOW_YEARS):raise ValueError("SNAPSHOTS")
    out={}
    for row in rows:
        if not isinstance(row,dict):raise ValueError("SNAPSHOTS")
        years=row.get("years");day=local.day(row.get("date"))
        if type(years) is not int or years not in WINDOW_YEARS or years in out:raise ValueError("SNAPSHOTS")
        try:target=current.replace(year=current.year-years)
        except ValueError:target=current.replace(year=current.year-years,day=28)
        if not 0<=(target-day).days<=SNAPSHOT_LAG_DAYS:raise ValueError("SNAPSHOT_DATE")
        out[years]=day.isoformat()
    return out

def _unplaced(rows,snapshots):
    """Optional: per category and window, schemes that left the listing without a stated plan or option."""
    if rows is None:return {}
    if not isinstance(rows,list) or len(rows)>MAX_ENTRIES:raise ValueError("UNPLACED")
    out={}
    for row in rows:
        if not isinstance(row,dict) or not _text(row.get("category"),200):raise ValueError("UNPLACED")
        years=row.get("years");count=row.get("count");key=normalize_category(row["category"])
        if type(years) is not int or years not in snapshots or type(count) is not int or not 1<=count<=100000:raise ValueError("UNPLACED")
        if str(years) in out.setdefault(key,{}):raise ValueError("UNPLACED")
        out[key][str(years)]=count
    return out

def _entry(row,snapshots):
    if not isinstance(row,dict):raise ValueError("ENTRY")
    code=row.get("scheme_code");into=row.get("merged_into_code");event=row.get("event");listed=row.get("listed_in_years")
    if type(code) is not int or not 1<=code<=999999999:raise ValueError("SCHEME_CODE")
    if event not in EVENTS:raise ValueError("EVENT")
    if event=="MERGED":
        if type(into) is not int or not 1<=into<=999999999 or into==code:raise ValueError("MERGED_INTO")
    elif into is not None:raise ValueError("MERGED_INTO")
    if row.get("plan") not in PLANS or row.get("option") not in OPTIONS:raise ValueError("PLAN_OPTION")
    if not _text(row.get("category"),200) or not _text(row.get("source_title"),300) or not _url(row.get("source_url")):raise ValueError("SOURCE")
    if (not isinstance(listed,list) or not 1<=len(listed)<=len(WINDOW_YEARS) or len(set(listed))!=len(listed)
            or any(type(y) is not int or y not in snapshots for y in listed)):raise ValueError("LISTED_IN_YEARS")
    return {"scheme_code":code,"event":event,"merged_into_code":into,"category":normalize_category(row["category"]),
        "plan":row["plan"],"option":row["option"],"listed_in_years":sorted(listed),
        "source_url":row["source_url"],"source_title":row["source_title"]}

def load(today:date,path:Path=PATH)->dict:
    """Never raises. Returns status, entries (empty unless VALID) and counts."""
    out={"schema":VERSION,"status":"NOT_PRESENT","entries":[],"entry_count":0,"attested_on":None,
        "current_listing_date":None,"snapshots":{},"unplaced":{},"notice":NOTICE}
    try:raw=_read(path)
    except FileNotFoundError:return out
    except (OSError,ValueError):out["status"]="INVALID_IGNORED";return out
    try:
        data=json.loads(raw,object_pairs_hook=local.unique,parse_constant=lambda x:(_ for _ in ()).throw(ValueError("NONFINITE")))
        if not isinstance(data,dict):raise ValueError("SCHEMA")
        rows=data.get("entries")
        if data.get("schema")!=VERSION or data.get("authorization_attested") is not True or not isinstance(rows,list) or not 1<=len(rows)<=MAX_ENTRIES:
            raise ValueError("SCHEMA")
        attested_on=local.day(data.get("attested_on"));current=local.day(data.get("current_listing_date"))
        age=(today-attested_on).days
        if current>attested_on or attested_on>today:raise ValueError("DATES")
        snapshots=_snapshots(data.get("snapshots"),current)
        unplaced=_unplaced(data.get("unplaced_no_longer_listed"),snapshots)
        entries=[];seen=set()
        for row in rows:
            entry=_entry(row,snapshots)
            if entry["scheme_code"] in seen:raise ValueError("DUPLICATE")
            seen.add(entry["scheme_code"]);entries.append(entry)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
        out["status"]="INVALID_IGNORED";return out
    out.update(attested_on=attested_on.isoformat(),current_listing_date=current.isoformat(),snapshots=snapshots,unplaced=unplaced)
    if age>STALE_DAYS:
        out["status"]="STALE_IGNORED";return out
    out.update(status="VALID",entries=sorted(entries,key=lambda e:e["scheme_code"]),entry_count=len(entries))
    return out

def survivorship(result:dict)->dict:
    """Counts only, for the backend. `confirmed` counts only entries the owner refined to CLOSED or MERGED. Each scheme counts once per window it was listed at the start,
    whatever it merged into; a scheme not listed at a window start never counts for that window.
    Empty unless the file is VALID."""
    out={"status":result["status"],"attested_on":result["attested_on"],"current_listing_date":result["current_listing_date"],
        "windows":sorted(result["snapshots"]),"counts":{},"confirmed":{},"unplaced":{}}
    if result["status"]!="VALID":
        out["windows"]=[]
        return out
    out["unplaced"]=result["unplaced"]   # category -> {years: schemes with no stated plan or option}
    for e in result["entries"]:
        key=f'{e["category"]}|{e["plan"]}|{e["option"]}'
        bucket=out["counts"].setdefault(key,{});sure=out["confirmed"].setdefault(key,{})
        for y in e["listed_in_years"]:
            bucket[str(y)]=bucket.get(str(y),0)+1
            if e["event"]!="NO_LONGER_LISTED":sure[str(y)]=sure.get(str(y),0)+1   # only owner-refined entries
    return out

def status_view()->dict:
    """Visible status for the dashboard: counts only, no entries."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    result=load(datetime.now(ZoneInfo("Asia/Kolkata")).date())
    return {k:result[k] for k in ("schema","status","entry_count","attested_on","current_listing_date","notice")}|{"closed_funds_included":False}

def internal_survivorship()->dict:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return survivorship(load(datetime.now(ZoneInfo("Asia/Kolkata")).date()))
