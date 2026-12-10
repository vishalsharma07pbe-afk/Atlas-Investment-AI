"""Scheduled authorized direct NSE Indices gross TRI CSV ingestion.

No invented endpoint, session emulation, redirect following or price substitution.
Each configured publisher URL must be verified and authorized by the operator.
"""
from contextlib import closing
from datetime import date,datetime,timedelta,timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import csv
import io
import json
import os
import re
import sqlite3
import stat
import httpx
from . import fund_local_evidence as local, nav_catalog

IST=ZoneInfo("Asia/Kolkata")
PATH=Path("/app/fund-evidence/tri-sources.json")
VERSION="NSE-TRI-CSV-1"
INTERVAL=21600
MAX_BYTES=2_000_000
NOTICE=("Scheduled download of configured authorized publisher CSVs. No discovered or guessed URL; "
        "explicit gross total-return column and exact index/date identity required. "
        "HTTP source provenance is not proof of historical benchmark mandates or investment qualification.")

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("NIFTY_TRI") and os.getenv("ATLAS_MF_OFFICIAL_TRI_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def valid_url(value):
    if not isinstance(value,str) or len(value)>500:return False
    p=urlsplit(value)
    return (p.scheme=="https" and p.netloc in ("www.niftyindices.com","niftyindices.com")
        and not p.query and not p.fragment and bool(re.fullmatch(r"/[A-Za-z0-9_./-]+\.csv",p.path,re.I))
        and not any(x in (".","..","") for x in p.path.split("/")[1:]))

def manifest(path=PATH):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size>16000:raise ValueError("MANIFEST_SIZE")
        raw=stream.read(16001)
        after=os.fstat(stream.fileno())
        if before.st_mtime_ns!=after.st_mtime_ns or len(raw)!=after.st_size:raise ValueError("MANIFEST_CHANGED")
    obj=json.loads(raw,object_pairs_hook=local.unique)
    if not isinstance(obj,dict) or obj.get("schema")!=VERSION or obj.get("authorization_attested") is not True:raise ValueError("MANIFEST_SCHEMA")
    rows=obj.get("sources")
    if not isinstance(rows,list) or len(rows)>len(local.NIFTY_INDEXES):raise ValueError("MANIFEST_LIMIT")
    out={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"benchmark","url"} or row["benchmark"] not in local.NIFTY_INDEXES or row["benchmark"] in out or not valid_url(row["url"]):raise ValueError("MANIFEST_SOURCE")
        out[row["benchmark"]]=row["url"]
    if len(set(out.values()))!=len(out):raise ValueError("DUPLICATE_URL")
    return out

def parse(raw,benchmark,today):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or benchmark not in local.NIFTY_INDEXES:raise ValueError("CSV_SIZE")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    headers=reader.fieldnames
    if headers not in (["IndexName","Date","Total Returns Index"],["IndexName","Date","Total Returns Index","Net Total Return Index"]):
        raise ValueError("GROSS_TRI_SCHEMA")
    expected=benchmark.removesuffix(" TRI")
    if expected=="NIFTY MULTICAP 50:25:25":expected="NIFTY500 MULTICAP 50:25:25"
    values={}
    for row in reader:
        if None in row or any(v is None for v in row.values()) or row["IndexName"].strip().upper() not in (expected,expected+" TRI"):raise ValueError("INDEX_IDENTITY")
        text=row["Date"].strip()
        try:d=local.day(text)
        except ValueError:d=datetime.strptime(text,"%d-%b-%Y").date()
        val=row["Total Returns Index"].strip()
        if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?",val):raise ValueError("TRI_NUMBER")
        number=float(val)
        if d in values or not today-timedelta(days=2000)<=d<=today or not local.num(number,.000001,1e12):raise ValueError("TRI_ROW")
        values[d]=number
        if len(values)>2000:raise ValueError("TRI_LIMIT")
    if len(values)<157 or max(values)-min(values)<timedelta(days=1092) or today-max(values)>timedelta(days=7):raise ValueError("TRI_HISTORY")
    return [{"date":d.isoformat(),"tri":values[d]} for d in sorted(values)]

def fetch(url):
    if not valid_url(url):raise ValueError("URL")
    data=bytearray()
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",url,headers={"Accept":"text/csv,application/octet-stream","User-Agent":"ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>MAX_BYTES:raise ValueError("CSV_SIZE")
    return bytes(data)

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_downloads(
      benchmark TEXT PRIMARY KEY,url TEXT NOT NULL,attempted_at TEXT NOT NULL,
      status TEXT NOT NULL,source_hash TEXT,observations TEXT)""")

    # Keep last-good evidence separately from the last attempt. Failed refreshes
    # do not delete history, but archive rows are never admitted by read().
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_last_good(
      benchmark TEXT PRIMARY KEY,url TEXT NOT NULL,retrieved_at TEXT NOT NULL,
      source_hash TEXT NOT NULL,observations TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_cooldown(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),blocked_until TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_publisher_lease(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1), token TEXT NOT NULL, lease_until TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_priority_rotation(
      lane TEXT PRIMARY KEY,priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_direct_diagnostics(
      benchmark TEXT PRIMARY KEY, attempted_at TEXT NOT NULL, reason TEXT NOT NULL)""")
    db.execute("""INSERT OR IGNORE INTO official_tri_last_good
      SELECT benchmark,url,attempted_at,source_hash,observations
      FROM official_tri_downloads WHERE status='AVAILABLE' AND source_hash IS NOT NULL AND observations IS NOT NULL""")

def _claim_publisher(db, instant):
    from uuid import uuid4
    token = uuid4().hex
    changed = db.execute("""INSERT INTO official_tri_publisher_lease VALUES(1,?,?)
        ON CONFLICT(singleton) DO UPDATE SET token=excluded.token,lease_until=excluded.lease_until
        WHERE lease_until<=?""", (token, (instant+timedelta(minutes=3)).isoformat(), instant.isoformat())).rowcount
    return token if changed else None


def _finish_publisher(db, token):
    return db.execute("DELETE FROM official_tri_publisher_lease WHERE singleton=1 AND token=?", (token,)).rowcount


def _retry_until(error,instant):
    # Shared publisher cooldown: rotating to another index must not evade 429.
    # Honor a valid numeric or HTTP-date Retry-After; retain a six-hour floor.
    deadline=instant+timedelta(seconds=INTERVAL)
    if not isinstance(error,httpx.HTTPStatusError) or (error.response.status_code not in (401,403,429,503)
            and website_failure(error) != "PUBLISHER_LOGIN_REQUIRED"):
        return None
    value=error.response.headers.get("Retry-After","").strip()
    try:
        if re.fullmatch(r"[0-9]{1,12}",value):
            requested=instant+timedelta(seconds=int(value))
        else:
            requested=parsedate_to_datetime(value)
            if requested.tzinfo is None:requested=requested.replace(tzinfo=timezone.utc)
        deadline=max(deadline,requested)
    except (ValueError,TypeError,OverflowError):pass
    return deadline.astimezone(timezone.utc).isoformat()

def _priority_claim(db, lane, due, preferred):
    """Only reorder already due, already authorized tasks; no new source."""
    watch=[row for row in due if row[1] in preferred]
    broad=[row for row in due if row[1] not in preferred]
    saved=db.execute("SELECT priority_streak FROM official_tri_priority_rotation WHERE lane=?",(lane,)).fetchone()
    streak=saved[0] if saved else 0
    selected=min(watch if watch and (not broad or streak<2) else broad)
    db.execute("INSERT OR REPLACE INTO official_tri_priority_rotation VALUES(?,?)",
               (lane,min(2,streak+1) if selected[1] in preferred else 0))
    return selected


def refresh(instant,*,path=PATH,loader=fetch,connect=None,preferred_names=()):
    if not permitted():return False
    connect=connect or nav_catalog._connect
    today=instant.astimezone(IST).date()
    try:links=manifest(path)
    except FileNotFoundError:
        return refresh_website(instant,connect=connect,preferred_names=preferred_names) if website_permitted() else False
    except (OSError,ValueError,TypeError,KeyError):return False
    if not links:
        return refresh_website(instant,connect=connect,preferred_names=preferred_names) if website_permitted() else False
    with nav_catalog._LOCK, closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _table(db)
        old = {r["benchmark"]: r for r in db.execute("SELECT * FROM official_tri_downloads")}
        cooldown = db.execute("SELECT blocked_until FROM official_tri_cooldown WHERE singleton=1").fetchone()
        if cooldown and datetime.fromisoformat(cooldown[0]) > instant:
            return False
        due = [name for name in links if name not in old or old[name]["url"] != links[name]
               or old[name]["attempted_at"] <= (instant-timedelta(seconds=INTERVAL)).isoformat()]
        rotation=db.execute("SELECT priority_streak FROM official_tri_priority_rotation WHERE lane='TRANSPORT'").fetchone()
        streak=rotation[0] if rotation else 0
        website_turn=False
        if due and streak>=2 and website_permitted():
            website_table(db)
            website_turn=bool(_website_due(db,today,instant,links))
        if due and not website_turn:
            token = _claim_publisher(db, instant)
            if token is None:
                return False
            _,name=_priority_claim(db,"DIRECT",[(old[k]["attempted_at"] if k in old else "",k)
                for k in due],set(preferred_names))
            db.execute("INSERT OR REPLACE INTO official_tri_priority_rotation VALUES('TRANSPORT',?)",(min(2,streak+1),))
    if website_turn or not due:
        if website_permitted():
            # A partial direct manifest may coexist with a separately granted
            # website lane for other indices. Both still share a publisher hold.
            refresh_website(instant,connect=connect,exclude=links,preferred_names=preferred_names)
        return bool(read(instant,path=path,connect=connect)["indices"])
    # One publisher request per scheduler pass, selected under the lease.
    url=links[name];observations=None;digest=None;blocked_until=None;reason=None
    try:
        raw=loader(url);observations=parse(raw,name,today);digest=sha256(raw).hexdigest()
    except (OSError,ValueError,TypeError,KeyError,UnicodeError,httpx.HTTPError,csv.Error) as error:
        blocked_until=_retry_until(error,instant)
        reason=website_failure(error)
    with nav_catalog._LOCK,closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        _table(db)
        if not _finish_publisher(db, token):
            return False
        db.execute("INSERT OR REPLACE INTO official_tri_direct_diagnostics VALUES(?,?,?)",
                   (name, instant.isoformat(), reason or "AVAILABLE"))
        db.execute("""INSERT INTO official_tri_downloads VALUES(?,?,?,?,?,?)
         ON CONFLICT(benchmark) DO UPDATE SET url=excluded.url,attempted_at=excluded.attempted_at,
          status=excluded.status,source_hash=excluded.source_hash,observations=excluded.observations
         WHERE excluded.attempted_at>=official_tri_downloads.attempted_at""",
         (name,url,instant.isoformat(),"AVAILABLE" if observations else "UNAVAILABLE",digest,json.dumps(observations,allow_nan=False) if observations else None))
        if observations:
            db.execute("""INSERT INTO official_tri_last_good VALUES(?,?,?,?,?)
              ON CONFLICT(benchmark) DO UPDATE SET url=excluded.url,retrieved_at=excluded.retrieved_at,
                source_hash=excluded.source_hash,observations=excluded.observations
              WHERE excluded.retrieved_at>=official_tri_last_good.retrieved_at""",
              (name,url,instant.isoformat(),digest,json.dumps(observations,allow_nan=False)))
        if blocked_until:
            db.execute("""INSERT INTO official_tri_cooldown VALUES(1,?)
              ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(blocked_until,))
    return observations is not None

def read(instant,*,path=PATH,connect=None):
    out={"status":"DISABLED_OR_NOT_AUTHORIZED","indices":{},"provenance":{},"configured_count":0,"last_good_count":0,"failed_count":0,"publisher_blocked_until":None,"failure_counts":{},"notice":NOTICE}
    if not permitted():return out
    out["status"]="AWAITING_AUTHORIZED_SOURCE"
    connect=connect or nav_catalog._connect
    try:
        try:links=manifest(path)
        except FileNotFoundError:
            return read_website(instant,connect=connect) if website_permitted() else out
        out["configured_count"]=len(links)
        if not links:return read_website(instant,connect=connect) if website_permitted() else out
        out["status"]="AWAITING_CURRENT_TRI"
        with nav_catalog._LOCK,closing(connect()) as db,db:
            _table(db);rows=db.execute("SELECT * FROM official_tri_downloads WHERE status='AVAILABLE'").fetchall()
            archives=db.execute("SELECT benchmark,url FROM official_tri_last_good").fetchall()
            failures=db.execute("""SELECT d.benchmark,d.url,e.reason FROM official_tri_downloads d
                LEFT JOIN official_tri_direct_diagnostics e
                  ON e.benchmark=d.benchmark AND e.attempted_at=d.attempted_at
                WHERE d.status='UNAVAILABLE'""").fetchall()
            cooldown=db.execute("SELECT blocked_until FROM official_tri_cooldown WHERE singleton=1").fetchone()
        out["last_good_count"]=sum(links.get(r["benchmark"])==r["url"] for r in archives)
        out["failed_count"]=sum(links.get(r["benchmark"])==r["url"] for r in failures)
        for failure in failures:
            if links.get(failure["benchmark"]) == failure["url"] and failure["reason"] in FAILURE_CODES:
                counts = out["failure_counts"]
                counts[failure["reason"]] = counts.get(failure["reason"], 0) + 1
        if cooldown and datetime.fromisoformat(cooldown["blocked_until"])>instant:
            out["publisher_blocked_until"]=cooldown["blocked_until"]
        today=instant.astimezone(IST).date()
        for row in rows:
            name=row["benchmark"]
            if links.get(name)!=row["url"]:continue
            try:
                stamp=datetime.fromisoformat(row["attempted_at"])
                if stamp.tzinfo is None or not timedelta(0)<=instant-stamp<=timedelta(hours=48) or not re.fullmatch(r"[a-f0-9]{64}",row["source_hash"] or ""):continue
                points=json.loads(row["observations"])
                # Revalidate every cached observation under the current date.
                data={"schema":local.VERSION,"authorization_attested":True,"indices":[{"benchmark":name,"source_url":local.TRI_SOURCE,"series_type":"GROSS_TOTAL_RETURN_INDEX","observations":points}],"schemes":[]}
                values=local.parse(json.dumps(data,allow_nan=False).encode(),today)["indices"][name]
                if today-max(values)>timedelta(days=7):continue
                out["indices"][name]=values
                out["provenance"][name]={"source_url":row["url"],"source_sha256":row["source_hash"],"retrieved_at":row["attempted_at"],"status":"AUTHORIZED_DIRECT_CSV"}
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
                # A corrupted cached benchmark must not suppress unrelated
                # validated gross-return series. Withhold this benchmark only.
                out["invalid_cached_count"]=out.get("invalid_cached_count",0)+1
                continue
        if website_permitted():
            website=read_website(instant,connect=connect)
            out["configured_count"]=len(set(links) | set(WEBSITE_NAMES))
            out["website_diagnostics"]={key:website[key] for key in ("status","expected_chunk_count",
                "available_chunk_count","archived_chunk_count","failed_chunk_count","failure_counts")}
            combined=combine({"indices":website["indices"]}, out)
            out["indices"]=combined["indices"]
            direct=combined["downloaded_tri_provenance"]
            out["provenance"]={name:direct[name] if name in direct else website["provenance"][name]
                               for name in out["indices"]}
            out["transport_conflicts"]=combined["tri_conflicts"]
        if out["indices"]:out["status"]="CURRENT_TRI_AVAILABLE"
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
        out.update(status="UNAVAILABLE",indices={},provenance={})
    return out

def local_csv_exports(today,folder=PATH.parent):
    """Read operator-authorized original gross TRI CSV files, not normalized prices.
    Fixed filenames, no arbitrary paths, no network, no publisher authentication claim.
    """
    result={"indices":{},"provenance":{},"invalid_count":0,"status":"DISABLED_OR_NOT_AUTHORIZED"}
    if not local.permitted():return result
    result["status"]="AWAITING_LOCAL_CSV"
    for name in local.NIFTY_INDEXES:
        filename="tri-"+name.lower().replace(" ","-").replace(":","-")+".csv"
        try:
            fd=os.open(folder/filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as f:
                before=os.fstat(f.fileno())
                if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=MAX_BYTES:raise ValueError("FILE_SIZE")
                raw=f.read(MAX_BYTES+1);after=os.fstat(f.fileno())
                if len(raw)!=before.st_size or before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("FILE_CHANGED")
            points=parse(raw,name,today)
            result["indices"][name]={local.day(row["date"]):row["tri"] for row in points}
            result["provenance"][name]={"status":"AUTHORIZED_OPERATOR_CSV","source_sha256":sha256(raw).hexdigest(),
                "source_url":local.TRI_SOURCE,"last_observation":points[-1]["date"]}
        except FileNotFoundError:continue
        except (OSError,ValueError,TypeError,KeyError,UnicodeError,csv.Error,OverflowError):
            result["invalid_count"]+=1
    if result["indices"]:result["status"]="LOCAL_CSV_AVAILABLE"
    return result


def local_csv_diagnostics(today,folder=PATH.parent):
    """Aggregate readiness of the independent local CSV lane, not publisher licensing."""
    loaded=local_csv_exports(today,folder)
    indices=loaded["indices"]
    categories={category:{"observations":len(indices.get(name,{})),
                          "validated":name in indices}
                for category,name in local.SEGMENTS.items()}
    return {"status":loaded["status"],"valid_index_count":len(indices),
            "invalid_count":loaded["invalid_count"],
            "core_categories":categories,
            "qualified":False}


def conflicting_marks(first,second):
    """Check every shared date between two unspliced gross TRI series."""
    return any(abs(first[d]-second[d])>max(.000001,max(abs(first[d]),abs(second[d]))*1e-8)
               for d in first.keys() & second.keys())


def combine(loaded,downloaded,operator_csv=None):
    """Do not silently merge conflicting series or infer fund benchmark identity."""
    conflicts=set(downloaded.get("transport_conflicts",()))
    # Check every pair, including histories discarded during selection.
    # Otherwise an incompatible window can hide a disagreement on a date
    # outside the currently selected transport's coverage.
    observed={}
    for source in (loaded,operator_csv or {},downloaded):
        for name,series in source.get("indices",{}).items():
            previous=observed.setdefault(name,[])
            if any(conflicting_marks(series,old) for old in previous):conflicts.add(name)
            previous.append(series)
    indices={name:series for name,series in loaded.get("indices",{}).items() if name not in conflicts}
    provenance={};local_provenance={}
    # Never splice vintages or let a third source silently restore a conflict.
    for source,source_provenance in ((operator_csv or {},local_provenance),(downloaded,provenance)):
        for name,series in source.get("indices",{}).items():
            if name in conflicts:continue
            old=indices.get(name,{})
            if conflicting_marks(old,series):
                indices.pop(name,None);provenance.pop(name,None);local_provenance.pop(name,None);conflicts.add(name);continue
            # Preserve the full compatible local series when the new source
            # simply returns a shorter strict subset. Never splice histories.
            if not series or old.keys() > series.keys():
                continue
            # At the same last observation, do not discard a longer history
            # merely because another transport has a different missing date.
            # Keep each series intact; never fill gaps from another vintage.
            if old and max(old)==max(series) and (min(old)<min(series) or
                    min(old)==min(series) and len(old)>len(series)):
                continue
            indices[name]=series
            local_provenance.pop(name,None)
            source_provenance[name]=source["provenance"][name]
    return {**loaded,"indices":indices,"downloaded_tri_provenance":provenance,
        "operator_tri_provenance":local_provenance,"tri_conflicts":sorted(conflicts)}


# Fixed publisher website route, not a supported documented API. The public
# historical-data page exposes gross TRI; the JSON wire format is independently
# reported. No browser impersonation, redirects, cookies, challenge bypass,
# guessed CSV URLs or price-index fallback. Explicit separate opt-in required.
WEBSITE="https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString"
WEBSITE_NAMES=tuple(local.SEGMENTS.values())
WEBSITE_NOTICE="Authorized publisher website JSON, separate from configured direct CSV. Exact index/date/gross-TRI validation only; no historical fund benchmark-mandate certification."
WEBSITE_EPOCH=date(2000,1,1)
CHUNK_DAYS=360

def website_permitted():
    return permitted() and within_source_grant("NIFTY_TRI_WEBSITE") and os.getenv("ATLAS_MF_TRI_WEBSITE_ENABLED","false").lower()=="true"

def website_windows(today):
    # Stable 360-day chunks, four preceding chunks plus current partial.
    # Stop at yesterday; incomplete same-day publication cannot be admitted.
    end=today-timedelta(days=1)
    n=(end-WEBSITE_EPOCH).days//CHUNK_DAYS
    return [(WEBSITE_EPOCH+timedelta(days=i*CHUNK_DAYS),
             min(end,WEBSITE_EPOCH+timedelta(days=(i+1)*CHUNK_DAYS-1)))
            for i in range(n-4,n+1)]

def parse_website(raw,benchmark,start,end):
    if benchmark not in WEBSITE_NAMES or not 0<=(end-start).days<CHUNK_DAYS or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("TRI_WEBSITE_SCOPE")
    wrapper=json.loads(raw,object_pairs_hook=local.unique)
    if not isinstance(wrapper,dict) or not isinstance(wrapper.get("d"),str):raise ValueError("TRI_WEBSITE_SCHEMA")
    rows=json.loads(wrapper["d"],object_pairs_hook=local.unique)
    if not isinstance(rows,list) or not 1<=len(rows)<=366:raise ValueError("TRI_WEBSITE_ROWS")
    points={}
    for row in rows:
        if not isinstance(row,dict) or str(row.get("Index Name","")).strip().upper()!=benchmark.removesuffix(" TRI"):
            raise ValueError("TRI_WEBSITE_IDENTITY")
        day=datetime.strptime(row["Date"],"%d %b %Y").date()
        value=row["TotalReturnsIndex"]
        if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?",value):
            raise ValueError("TRI_WEBSITE_GROSS_VALUE")
        value=float(value)
        if not start<=day<=end or day in points or not local.num(value,.000001,1e12):
            raise ValueError("TRI_WEBSITE_DATE_OR_VALUE")
        points[day]=value
    return [{"date":d.isoformat(),"tri":points[d]} for d in sorted(points)]

def fetch_website(name,start,end):
    if not website_permitted() or name not in WEBSITE_NAMES or not 0<=(end-start).days<CHUNK_DAYS:
        raise ValueError("TRI_WEBSITE_NOT_AUTHORIZED")
    index=name.removesuffix(" TRI")
    inner="{'name':'"+index+"','startDate':'"+start.strftime("%d-%b-%Y")+"','endDate':'"+end.strftime("%d-%b-%Y")+"','indexName':'"+index+"'}"
    body={"cinfo":inner}
    raw=bytearray()
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        with client.stream("POST",WEBSITE,json=body,headers={"Accept":"application/json","User-Agent":"ATLAS-Research/2.0","Referer":local.TRI_SOURCE,"X-Requested-With":"XMLHttpRequest"}) as response:
            response.raise_for_status()
            for part in response.iter_bytes():
                raw.extend(part)
                if len(raw)>MAX_BYTES:raise ValueError("TRI_WEBSITE_SIZE")
    return bytes(raw)

FAILURE_CODES = frozenset(("ACCESS_DENIED","PUBLISHER_LOGIN_REQUIRED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED",
                           "TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","RESPONSE_SCHEMA_OR_SCOPE_INVALID"))


def website_failure(error):
    if isinstance(error,httpx.HTTPStatusError):
        response = error.response
        if response.is_redirect:
            from urllib.parse import urljoin
            try:
                destination = urlsplit(urljoin(str(response.request.url), response.headers.get("location", "")))
                if (destination.scheme == "https" and destination.netloc in ("niftyindices.com","www.niftyindices.com")
                        and destination.path.rstrip("/").lower() == "/sitefinity/login"):
                    return "PUBLISHER_LOGIN_REQUIRED"
            except ValueError:
                pass
        return {401:"ACCESS_DENIED",403:"ACCESS_DENIED",429:"RATE_LIMITED",503:"PUBLISHER_UNAVAILABLE"}.get(error.response.status_code,"HTTP_REJECTED")
    if isinstance(error,httpx.TimeoutException):return "TRANSPORT_TIMEOUT"
    if isinstance(error,(OSError,httpx.HTTPError)):return "TRANSPORT_UNAVAILABLE"
    return "RESPONSE_SCHEMA_OR_SCOPE_INVALID"


def website_table(db):
    _table(db)
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_website_diagnostics(
        benchmark TEXT NOT NULL,start_date TEXT NOT NULL,attempted_at TEXT NOT NULL,reason TEXT NOT NULL,
        PRIMARY KEY(benchmark,start_date))""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_website_chunks(
        benchmark TEXT NOT NULL,start_date TEXT NOT NULL,end_date TEXT NOT NULL,
        attempted_at TEXT NOT NULL,status TEXT NOT NULL,source_hash TEXT,observations TEXT,
        PRIMARY KEY(benchmark,start_date))""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_tri_website_last_good(
        benchmark TEXT NOT NULL,start_date TEXT NOT NULL,end_date TEXT NOT NULL,
        retrieved_at TEXT NOT NULL,source_hash TEXT NOT NULL,observations TEXT NOT NULL,
        PRIMARY KEY(benchmark,start_date))""")
    db.execute("""INSERT OR IGNORE INTO official_tri_website_last_good
        SELECT benchmark,start_date,end_date,attempted_at,source_hash,observations
        FROM official_tri_website_chunks WHERE status='AVAILABLE'
        AND source_hash IS NOT NULL AND observations IS NOT NULL""")


def _website_due(db,today,instant,exclude):
    windows=website_windows(today)
    old={(r["benchmark"],r["start_date"]):r for r in db.execute("SELECT * FROM official_tri_website_chunks")}
    due=[]
    for name in WEBSITE_NAMES:
        if name in exclude:continue
        for start,end in windows:
            previous=old.get((name,start.isoformat()))
            current=end==windows[-1][1]
            period=timedelta(hours=6) if current or previous and previous["status"]!="AVAILABLE" else timedelta(days=30)
            if previous is None or (not current and previous["status"]=="AVAILABLE" and previous["end_date"]!=end.isoformat()) or previous["attempted_at"]<=(instant-period).isoformat():
                due.append((previous["attempted_at"] if previous else "",name,start,end))
    return due


def refresh_website(instant,*,connect=None,loader=fetch_website,exclude=(),preferred_names=()):
    if not website_permitted():return False
    connect=connect or nav_catalog._connect;today=instant.astimezone(IST).date()
    windows=website_windows(today)
    with nav_catalog._LOCK,closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE");website_table(db)
        cooldown=db.execute("SELECT blocked_until FROM official_tri_cooldown WHERE singleton=1").fetchone()
        if cooldown and datetime.fromisoformat(cooldown[0])>instant:return False
        due=_website_due(db,today,instant,exclude)
        if due:
            token = _claim_publisher(db, instant)
            if token is None:
                return False
            _,name,start,end=_priority_claim(db,"WEBSITE",due,set(preferred_names))
            db.execute("INSERT OR REPLACE INTO official_tri_priority_rotation VALUES('TRANSPORT',0)")
            stamp=instant.isoformat()
            db.execute("""INSERT INTO official_tri_website_chunks VALUES(?,?,?,?,'RUNNING',NULL,NULL)
                ON CONFLICT(benchmark,start_date) DO UPDATE SET end_date=excluded.end_date,attempted_at=excluded.attempted_at,status='RUNNING'
                """, (name,start.isoformat(),end.isoformat(),stamp))
    if not due:return bool(read_website(instant,connect=connect)["indices"])
    points=None;digest=None;blocked=None;reason=None
    try:
        raw=loader(name,start,end);points=parse_website(raw,name,start,end);digest=sha256(raw).hexdigest()
    except (OSError,ValueError,TypeError,KeyError,UnicodeError,httpx.HTTPError,OverflowError) as error:
        # A denied website or unrecognized schema is not permission to try a
        # different transport. Back off the whole publisher route.
        blocked=_retry_until(error,instant) or (instant+timedelta(hours=6)).isoformat()
        reason=website_failure(error)
    with nav_catalog._LOCK,closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        website_table(db)
        if not _finish_publisher(db, token):
            return False
        updated=db.execute("""UPDATE official_tri_website_chunks SET status=?,source_hash=?,observations=?
            WHERE benchmark=? AND start_date=? AND attempted_at=? AND status='RUNNING'""",
            ("AVAILABLE" if points else "UNAVAILABLE",digest,json.dumps(points,allow_nan=False) if points else None,name,start.isoformat(),stamp)).rowcount
        if updated:
            db.execute("INSERT OR REPLACE INTO official_tri_website_diagnostics VALUES(?,?,?,?)",(name,start.isoformat(),stamp,reason or "AVAILABLE"))
        if updated and points:
            db.execute("""INSERT INTO official_tri_website_last_good VALUES(?,?,?,?,?,?)
                ON CONFLICT(benchmark,start_date) DO UPDATE SET end_date=excluded.end_date,
                retrieved_at=excluded.retrieved_at,source_hash=excluded.source_hash,observations=excluded.observations
                WHERE excluded.retrieved_at>=official_tri_website_last_good.retrieved_at""",
                (name,start.isoformat(),end.isoformat(),stamp,digest,json.dumps(points,allow_nan=False)))
        db.execute("DELETE FROM official_tri_website_chunks WHERE start_date<?",(windows[0][0].isoformat(),))
        db.execute("DELETE FROM official_tri_website_last_good WHERE start_date<?",(windows[0][0].isoformat(),))
        db.execute("DELETE FROM official_tri_website_diagnostics WHERE start_date<?",(windows[0][0].isoformat(),))
        if blocked:db.execute("""INSERT INTO official_tri_cooldown VALUES(1,?)
            ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(blocked,))
    return bool(read_website(instant,connect=connect)["indices"])

def read_website(instant,*,connect=None):
    out={"status":"DISABLED_OR_NOT_AUTHORIZED","indices":{},"provenance":{},"configured_count":0,
         "last_good_count":0,"failed_count":0,"publisher_blocked_until":None,"notice":WEBSITE_NOTICE,
         "expected_chunk_count":0,"available_chunk_count":0,"archived_chunk_count":0,"failed_chunk_count":0,"failure_counts":{}}
    if not website_permitted():return out
    out.update(status="AWAITING_CURRENT_TRI",configured_count=len(WEBSITE_NAMES))
    connect=connect or nav_catalog._connect;today=instant.astimezone(IST).date();windows=website_windows(today)
    expected={(name,start.isoformat()) for name in WEBSITE_NAMES for start,_ in windows}
    out["expected_chunk_count"]=len(expected)
    try:
        with nav_catalog._LOCK,closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='official_tri_website_chunks'").fetchone():return out
            rows={(r["benchmark"],r["start_date"]):r for r in db.execute("SELECT * FROM official_tri_website_chunks")}
            archived=set()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='official_tri_website_last_good'").fetchone():
                archived={(r["benchmark"],r["start_date"]) for r in db.execute("SELECT benchmark,start_date FROM official_tri_website_last_good")}
            out["archived_chunk_count"]=len(expected&archived)
            out["available_chunk_count"]=sum(k in rows and rows[k]["status"]=="AVAILABLE" for k in expected)
            out["failed_chunk_count"]=sum(k in rows and rows[k]["status"]=="UNAVAILABLE" for k in expected)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='official_tri_website_diagnostics'").fetchone():
                for d in db.execute("SELECT * FROM official_tri_website_diagnostics"):
                    k=(d["benchmark"],d["start_date"]);reason=d["reason"]
                    if k in expected and k in rows and rows[k]["status"]=="UNAVAILABLE" and d["attempted_at"]==rows[k]["attempted_at"] and reason in FAILURE_CODES:
                        out["failure_counts"][reason]=out["failure_counts"].get(reason,0)+1
            cooldown=db.execute("SELECT blocked_until FROM official_tri_cooldown WHERE singleton=1").fetchone()
        if cooldown and datetime.fromisoformat(cooldown[0])>instant:out["publisher_blocked_until"]=cooldown[0]
        out["failed_count"]=sum(any(rows.get((name,start.isoformat())) and rows[(name,start.isoformat())]["status"]=="UNAVAILABLE" for start,_ in windows) for name in WEBSITE_NAMES)
        for name in WEBSITE_NAMES:
            points={};hashes=[];stamps=[]
            for start,end in windows:
                r=rows.get((name,start.isoformat()))
                if not r or r["status"]!="AVAILABLE" or not re.fullmatch(r"[a-f0-9]{64}",r["source_hash"] or ""):break
                captured=datetime.fromisoformat(r["attempted_at"]);last=date.fromisoformat(r["end_date"])
                current=end==windows[-1][1]
                age=instant-captured
                if captured.tzinfo is None or not timedelta(0)<=age<=(timedelta(hours=48) if current else timedelta(days=45)) or last>end or (last!=end and not current):break
                values=json.loads(r["observations"])
                if not isinstance(values,list) or not 1<=len(values)<=366:break
                parsed={}
                for item in values:
                    d=local.day(item["date"]);v=item["tri"]
                    if not start<=d<=last or d in parsed or d in points or not local.num(v,.000001,1e12):
                        raise ValueError("TRI_WEBSITE_CACHE")
                    parsed[d]=v
                points.update(parsed);hashes.append(r["source_hash"]);stamps.append(captured)
            if len(hashes)!=len(windows) or len(points)<157 or max(points)-min(points)<timedelta(days=1092) or today-max(points)>timedelta(days=7):continue
            out["indices"][name]=points
            out["provenance"][name]={"status":"AUTHORIZED_WEBSITE_JSON","source_url":WEBSITE,
                "source_sha256":sha256("|".join(hashes).encode()).hexdigest(),"retrieved_at":max(stamps).isoformat(),
                "chunk_count":len(hashes)}
        out["last_good_count"]=len(out["indices"])
        if out["indices"]:out["status"]="CURRENT_TRI_AVAILABLE"
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OverflowError):
        out.update(status="UNAVAILABLE",indices={},provenance={})
    return out
