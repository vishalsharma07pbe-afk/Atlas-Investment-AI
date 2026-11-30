"""Authorized NSE current-listing evidence for descriptive replay only.

Exact venue, series, symbol and ISIN. This is not point-in-time membership
or a replacement for the broker registry. No portfolio data is transmitted.
"""
import csv, io, json, os, re, time
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo
import httpx
from .replay_evidence import exact_isin

URL="https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
MAX_BYTES=2_000_000
IST=ZoneInfo("Asia/Kolkata")
MONTHS={m:i for i,m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(),1)}

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("NSE_LISTINGS") and (os.getenv("ATLAS_NSE_LISTING_EVIDENCE_ENABLED","false").lower()=="true"
        and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true")

def parse(raw,today):
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("LISTING_BYTES")
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    header=[x.strip().upper() for x in next(reader,[])]
    required=("SYMBOL","SERIES","DATE OF LISTING","ISIN NUMBER")
    if len(header)!=len(set(header)) or not all(x in header for x in required):raise ValueError("LISTING_SCHEMA")
    indices=[header.index(x) for x in required]
    items={};symbols=set()
    for i,raw_row in enumerate(reader):
        if i>=20000 or len(raw_row)!=len(header):raise ValueError("LISTING_ROWS")
        symbol,series,stamp,isin=[raw_row[j].strip() for j in indices]
        if series!="EQ" or not exact_isin(isin):continue
        if not re.fullmatch(r"[A-Z0-9._&-]{1,50}",symbol):raise ValueError("LISTING_SYMBOL")
        match=re.fullmatch(r"(\d{1,2})-([A-Z]{3})-(\d{4})",stamp.upper())
        if not match or match[2] not in MONTHS:raise ValueError("LISTING_DATE")
        listed=date(int(match[3]),MONTHS[match[2]],int(match[1]))
        if not date(1900,1,1)<=listed<=today:raise ValueError("LISTING_DATE")
        if isin in items or symbol in symbols:raise ValueError("LISTING_DUPLICATE")
        items[isin]={"symbol":symbol,"listed_on":listed.isoformat()}
        symbols.add(symbol)
    if not items:raise ValueError("LISTING_EMPTY")
    return items

def download():
    data=bytearray();deadline=time.monotonic()+20
    with httpx.Client(timeout=10,follow_redirects=False,trust_env=False,
                      headers={"User-Agent":"ATLAS-Research/1.0","Accept":"text/csv"}) as client:
        with client.stream("GET",URL) as response:
            response.raise_for_status()
            for part in response.iter_bytes():
                if len(data)+len(part)>MAX_BYTES or time.monotonic()>deadline:raise ValueError("LISTING_LIMIT")
                data.extend(part)
    return bytes(data)

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS nse_listing_capture(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),captured_at TEXT NOT NULL,
        digest TEXT NOT NULL,payload TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_listing_attempt(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),next_due REAL NOT NULL)""")

def refresh(connect,instant,loader=download):
    if not permitted():return False
    ts=instant.timestamp()
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        r=db.execute("SELECT next_due FROM nse_listing_attempt WHERE singleton=1").fetchone()
        if r and r[0]>ts:return False
        # Claim before I/O; failures, interruptions and denied responses back off.
        db.execute("INSERT OR REPLACE INTO nse_listing_attempt VALUES(1,?)",(ts+21600,))
    try:
        raw=loader();items=parse(raw,instant.astimezone(IST).date())
        if len(items)<100:raise ValueError("LISTING_PARTIAL")
    except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError):
        return False
    with closing(connect()) as db,db:
        _table(db)
        db.execute("INSERT OR REPLACE INTO nse_listing_capture VALUES(1,?,?,?)",
            (instant.isoformat(),sha256(raw).hexdigest(),json.dumps(items,separators=(",",":"))))
        db.execute("UPDATE nse_listing_attempt SET next_due=? WHERE singleton=1",(ts+86400,))
    return True

def read(connect,instant):
    if not permitted():return {}
    try:
        with closing(connect()) as db:
            _table(db)
            r=db.execute("SELECT captured_at,digest,payload FROM nse_listing_capture WHERE singleton=1").fetchone()
        if not r:return {}
        stamp=datetime.fromisoformat(r[0])
        if not instant-timedelta(hours=72)<=stamp<=instant or not re.fullmatch(r"[a-f0-9]{64}",r[1]):return {}
        data=json.loads(r[2])
        if not isinstance(data,dict) or not 100<=len(data)<=20000:return {}
        return {"items":data,"retrieved_at":r[0],"source_sha256":r[1],"source":URL}
    except (OSError,ValueError,TypeError,KeyError):return {}

def corroborate(audit,selected,identity,manifest,today,capture):
    """Only fill absent listing dates; never overwrite a contradictory registry."""
    if audit.get("status")!="LISTING_EVIDENCE_UNAVAILABLE" or not capture:return audit
    fields=("id","exchange","symbol","isin","series","instrument_type","active","listing_status","listed_on","delisted_on")
    if any(k not in selected or k not in identity or selected[k]!=identity[k] for k in fields):return audit
    if (identity["exchange"]!="NSE" or identity["series"]!="EQ" or identity["active"] is not True
        or identity["listing_status"]!="ACTIVE" or identity["listed_on"] is not None or identity["delisted_on"] is not None
        or identity["instrument_type"] not in ("EQ","EQUITY","STOCK") or not exact_isin(identity["isin"])):return audit
    try:
        row=capture["items"][identity["isin"]]
        if row["symbol"]!=identity["symbol"]:return audit
        listed=date.fromisoformat(row["listed_on"])
        if not date(1900,1,1)<=listed<=date.fromisoformat(manifest["first_date"])<=today:
            return {**audit,"status":"LISTING_CONTEXT_CONTRADICTION"}
        return {**audit,"status":"OFFICIAL_NSE_LISTING_DATE_CONSISTENT",
            "listed_on":listed.isoformat(),"listing_source":capture["source"],
            "listing_source_sha256":capture["source_sha256"],"listing_retrieved_at":capture["retrieved_at"],
            "notice":"Current official NSE listing date corroborated by exact EQ symbol and ISIN; not historical constituent membership or qualified replay."}
    except (KeyError,ValueError,TypeError):return audit
