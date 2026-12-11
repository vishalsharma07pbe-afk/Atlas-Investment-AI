"""Owner-attested list of closed and merged mutual-fund schemes (CO-03).

Loader only. It never fetches anything and never creates the file. A missing, stale or
invalid file is ignored with a visible status, so the comparison keeps saying that closed
and merged funds are not included. Price history for these schemes must come from sources
the repository already permits; this file only says which schemes closed, when, and why.
"""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import json, os, re, stat
from . import fund_local_evidence as local

PATH=local.PATH.with_name("fund-closures.json")
VERSION="FUND-CLOSURES-1"
MAX_BYTES=500_000
MAX_ENTRIES=500
STALE_DAYS=90
EVENTS=("CLOSED","MERGED")
PLANS=("DIRECT","REGULAR")
OPTIONS=("GROWTH","IDCW")
NOTICE="Owner-attested closures. Closed and merged funds are included in a comparison only where a permitted source supplies their NAV history."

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

def _entry(row,today,attested_on):
    if not isinstance(row,dict):raise ValueError("ENTRY")
    code=row.get("scheme_code");into=row.get("merged_into_code");event=row.get("event")
    if type(code) is not int or not 1<=code<=999999999:raise ValueError("SCHEME_CODE")
    if event not in EVENTS:raise ValueError("EVENT")
    if event=="MERGED":
        if type(into) is not int or not 1<=into<=999999999 or into==code:raise ValueError("MERGED_INTO")
    elif into is not None:raise ValueError("MERGED_INTO")
    if row.get("plan") not in PLANS or row.get("option") not in OPTIONS:raise ValueError("PLAN_OPTION")
    if not _text(row.get("category"),200) or not _text(row.get("source_title"),300) or not _url(row.get("source_url")):raise ValueError("SOURCE")
    effective=local.day(row.get("effective_date"))
    if effective>attested_on:raise ValueError("DATES")
    return {"scheme_code":code,"event":event,"merged_into_code":into,"category":row["category"],
        "plan":row["plan"],"option":row["option"],"effective_date":effective.isoformat(),
        "source_url":row["source_url"],"source_title":row["source_title"]}

def load(today:date,path:Path=PATH)->dict:
    """Never raises. Returns status, entries (empty unless VALID) and counts."""
    out={"schema":VERSION,"status":"NOT_PRESENT","entries":[],"entry_count":0,"attested_on":None,"notice":NOTICE}
    try:raw=_read(path)
    except FileNotFoundError:return out
    except (OSError,ValueError):out["status"]="INVALID_IGNORED";return out
    try:
        data=json.loads(raw,object_pairs_hook=local.unique,parse_constant=lambda x:(_ for _ in ()).throw(ValueError("NONFINITE")))
        if not isinstance(data,dict):raise ValueError("SCHEMA")
        rows=data.get("entries")
        if data.get("schema")!=VERSION or data.get("authorization_attested") is not True or not isinstance(rows,list) or not 1<=len(rows)<=MAX_ENTRIES:
            raise ValueError("SCHEMA")
        attested_on=local.day(data.get("attested_on"))
        age=(today-attested_on).days
        entries=[];seen=set()
        for row in rows:
            entry=_entry(row,today,attested_on)
            if entry["scheme_code"] in seen:raise ValueError("DUPLICATE")
            seen.add(entry["scheme_code"]);entries.append(entry)
    except (ValueError,TypeError,KeyError,RecursionError):
        out["status"]="INVALID_IGNORED";return out
    out["attested_on"]=attested_on.isoformat()
    if not 0<=age<=STALE_DAYS:
        out["status"]="STALE_IGNORED" if age>STALE_DAYS else "INVALID_IGNORED";return out
    out.update(status="VALID",entries=sorted(entries,key=lambda e:e["scheme_code"]),entry_count=len(entries))
    return out

def status_view()->dict:
    """Visible status for the dashboard: counts only, no entries."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    result=load(datetime.now(ZoneInfo("Asia/Kolkata")).date())
    return {k:result[k] for k in ("schema","status","entry_count","attested_on","notice")}|{"closed_funds_included":False}
