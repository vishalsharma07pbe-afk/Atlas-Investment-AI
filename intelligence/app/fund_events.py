"""Owner-attested fund and fund-house events (Task 4, part 2). Loader only.

It never fetches anything and never creates the file. A missing, stale or invalid file is ignored with a
visible status, so cards show no owner event and keep their "we have not checked" wording.
An event here raises a Watch and a review at most. Sources must sit on an approved host: amfiindia.com
(including portal.amfiindia.com), sebi.gov.in, or a fund-house domain the owner lists in the file's own
attested_domains. A host matches only exactly or on a dot boundary; there are no wildcards.
No news or social-media sources are accepted because no such host is ever approved.
"""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import json, os, re, stat
from . import fund_local_evidence as local

PATH=local.PATH.with_name("fund-events.json")
VERSION="FUND-EVENTS-1"
MAX_BYTES=500_000
MAX_ENTRIES=500
MAX_DOMAINS=30
STALE_DAYS=90
TYPES=("STRATEGY_CHANGE","LARGE_OUTFLOWS","REGULATOR_ORDER","FEE_CHANGE")
BASE_HOSTS=("amfiindia.com","portal.amfiindia.com","sebi.gov.in")
# An owner may list a fund house's own domain, never a shared public suffix or a platform.
SUFFIXES=frozenset({"in","com","org","net","co.in","gov.in","nic.in","org.in","net.in","ac.in","edu.in","res.in","firm.in","gen.in","ind.in","co.uk","org.uk","gov.uk"})
PLATFORMS=frozenset({"github.io","blogspot.com","wordpress.com","medium.com","substack.com","twitter.com","x.com","facebook.com","instagram.com",
    "youtube.com","linkedin.com","reddit.com","t.me","telegram.org","moneycontrol.com","economictimes.com","livemint.com","business-standard.com",
    "tickertape.in","groww.in","zerodha.com"})   # shared hosting, social media and news: never an official fund-house source
NOTICE="Owner-attested events. An event raises a Watch and a review at most; it is never a verdict."
_LABEL=re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_HOUSE=re.compile(r"[A-Za-z0-9&.,'()\- ]{2,120}")

def house_key(value:str)->str:
    return re.sub(r"\s+"," ",value.strip()).casefold()

def _text(value,limit):
    return isinstance(value,str) and value==value.strip() and 1<=len(value)<=limit and value.isprintable()

def valid_domain(value)->bool:
    """A plain hostname the owner attests belongs to a fund house: lowercase ASCII, no wildcard, no port, no path."""
    if not isinstance(value,str) or not value.isascii() or len(value)>120 or value in SUFFIXES:return False
    labels=value.split(".")
    if len(labels)<2 or not all(_LABEL.fullmatch(l) for l in labels) or not re.fullmatch(r"[a-z]{2,}",labels[-1]):return False
    return not any(value==b or value.endswith("."+b) for b in PLATFORMS)

def host_allowed(url,domains)->bool:
    """https only, ASCII only, no userinfo, port, fragment, backslash, whitespace or control characters,
    and the host equals an approved host or ends with '.' plus one. 'sebi.gov.in.evil.example' and 'evilsebi.gov.in' fail."""
    if not _text(url,300) or not url.isascii() or any(c in url for c in "\\@ \t\r\n%"):return False
    try:parts=urlsplit(url);host=parts.hostname;port=parts.port
    except ValueError:return False
    if parts.scheme!="https" or not host or port is not None or parts.username is not None or parts.password is not None or parts.fragment:return False
    if not url.startswith("https://") or parts.netloc!=parts.netloc.lower() or host.endswith(".") or ".." in host:return False
    return any(host==h or host.endswith("."+h) for h in (*BASE_HOSTS,*domains))

def _read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=MAX_BYTES:raise ValueError("SIZE")
        raw=f.read(MAX_BYTES+1);after=os.fstat(f.fileno())
        if len(raw)!=before.st_size or before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("CHANGED")
    return raw

def _entry(row,attested_on,today,domains):
    if not isinstance(row,dict):raise ValueError("ENTRY")
    code=row.get("scheme_code");house=row.get("fund_house")
    if (code is None)==(house is None):raise ValueError("TARGET")        # exactly one of the two
    if code is not None and (type(code) is not int or not 1<=code<=999999999):raise ValueError("SCHEME_CODE")
    if house is not None and (not isinstance(house,str) or not _HOUSE.fullmatch(house) or house!=house.strip()):raise ValueError("FUND_HOUSE")
    if row.get("event_type") not in TYPES:raise ValueError("EVENT_TYPE")
    effective=local.day(row.get("effective_date"));published=local.day(row.get("source_date"))
    if effective>attested_on or published>attested_on or effective>today or published>today:raise ValueError("DATES")
    if not _text(row.get("source_title"),300) or not host_allowed(row.get("source_url"),domains):raise ValueError("SOURCE")
    return {"scheme_code":code,"fund_house":house,"event_type":row["event_type"],"effective_date":effective.isoformat(),
        "source_date":published.isoformat(),"source_url":row["source_url"],"source_title":row["source_title"]}

def load(today:date,path:Path=PATH)->dict:
    """Never raises. Returns status and entries (empty unless VALID)."""
    out={"schema":VERSION,"status":"NOT_PRESENT","entries":[],"entry_count":0,"attested_on":None,"notice":NOTICE}
    try:raw=_read(path)
    except FileNotFoundError:return out
    except (OSError,ValueError):out["status"]="INVALID_IGNORED";return out
    try:
        data=json.loads(raw,object_pairs_hook=local.unique,parse_constant=lambda x:(_ for _ in ()).throw(ValueError("NONFINITE")))
        if not isinstance(data,dict):raise ValueError("SCHEMA")
        rows=data.get("entries");domains=data.get("attested_domains",[])
        if data.get("schema")!=VERSION or data.get("authorization_attested") is not True or not isinstance(rows,list) or not 1<=len(rows)<=MAX_ENTRIES:
            raise ValueError("SCHEMA")
        if not isinstance(domains,list) or len(domains)>MAX_DOMAINS or len(set(domains))!=len(domains) or not all(valid_domain(d) for d in domains):
            raise ValueError("DOMAINS")
        attested_on=local.day(data.get("attested_on"))
        if attested_on>today:raise ValueError("DATES")
        entries=[];seen=set()
        for row in rows:
            entry=_entry(row,attested_on,today,domains)
            ident=(entry["scheme_code"],house_key(entry["fund_house"]) if entry["fund_house"] else None,entry["event_type"],entry["effective_date"])
            if ident in seen:raise ValueError("DUPLICATE")
            seen.add(ident);entries.append(entry)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
        out["status"]="INVALID_IGNORED";return out
    out["attested_on"]=attested_on.isoformat()
    if (today-attested_on).days>STALE_DAYS:out["status"]="STALE_IGNORED";return out
    out.update(status="VALID",entries=sorted(entries,key=lambda e:(e["effective_date"],e["event_type"],e["scheme_code"] or 0,e["fund_house"] or "")),entry_count=len(entries))
    return out

def _today():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()

def status_view()->dict:
    """Visible status for the dashboard: counts only, no entries."""
    result=load(_today())
    return {k:result[k] for k in ("schema","status","entry_count","attested_on","notice")}

def internal_events()->dict:
    """Validated entries for the backend; empty unless VALID. Public source metadata only, no owner holdings."""
    result=load(_today())
    return {k:result[k] for k in ("status","attested_on","entry_count","entries")}
