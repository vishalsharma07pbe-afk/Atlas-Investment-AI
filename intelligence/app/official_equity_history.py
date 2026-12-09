"""Independent, explicitly authorized exchange final daily observations.

Candidate file layouts must pass live acceptance. Never mix with adjusted
provider histories, infer missing sessions, or qualify a raw history as adjusted.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
from io import BytesIO,StringIO
from zipfile import ZipFile,BadZipFile
from zoneinfo import ZoneInfo
from time import monotonic
import csv,json,os,re,sqlite3
import httpx
from .entitlement_registry import within_source_grant
from .replay_evidence import exact_isin

IST=ZoneInfo("Asia/Kolkata")
LIMIT=253
INTERVAL=900
MAX_BYTES=16_000_000

def permitted(exchange):
    return (exchange in ("NSE","BSE")
            and os.getenv(f"ATLAS_{exchange}_DAILY_FINAL_ENABLED","false").lower()=="true"
            and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"
            and within_source_grant(exchange+"_DAILY_FINAL"))

def session_dates(calendar,exchange,today):
    if not isinstance(calendar,dict) or calendar.get("exchange")!=exchange:return ()
    if calendar.get("through")!=(today-timedelta(days=1)).isoformat():return ()
    rows=calendar.get("days")
    if not isinstance(rows,list) or len(rows)>1100:return ()
    states={}
    for row in rows:
        if not isinstance(row,dict):return ()
        d=row.get("trade_date");state=row.get("state")
        if not isinstance(d,str) or d in states or state not in ("REGULAR","CLOSED","UNKNOWN","SPECIAL_SESSION_UNSUPPORTED"):return ()
        try:date.fromisoformat(d)
        except ValueError:return ()
        states[d]=state
    days=[]
    for offset in range(1,1101):
        d=(today-timedelta(days=offset)).isoformat()
        state=states.get(d)
        if state=="REGULAR":days.append(d)
        elif state!="CLOSED":break
        if len(days)==LIMIT:break
    return tuple(reversed(days))

def filename(exchange,day):
    if exchange not in ("NSE","BSE"):raise ValueError("EXCHANGE")
    return f"BhavCopy_{exchange}_CM_0_0_0_{day:%Y%m%d}_F_0000.csv"

def download(exchange,day):
    name=filename(exchange,day)
    url=("https://nsearchives.nseindia.com/content/cm/"+name+".zip" if exchange=="NSE"
         else "https://www.bseindia.com/download/BhavCopy/Equity/"+name[:-4]+".CSV")
    data=bytearray();deadline=monotonic()+40
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",url,headers={"User-Agent":"ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if monotonic()>deadline or len(data)>MAX_BYTES:raise ValueError("FILE_TOO_LARGE_OR_DEADLINE")
    return bytes(data)

def parse(exchange,day,raw,*,security_codes=None):
    if exchange not in ("NSE","BSE") or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("FILE")
    if exchange=="NSE":
        with ZipFile(BytesIO(raw)) as archive:
            members=archive.infolist()
            if len(members)!=1 or members[0].filename!=filename(exchange,day) or not 0<members[0].file_size<=MAX_BYTES or members[0].flag_bits&1:raise ValueError("ARCHIVE")
            with archive.open(members[0]) as stream:raw=stream.read(MAX_BYTES+1)
            if len(raw)!=members[0].file_size:raise ValueError("ARCHIVE_SIZE")
    reader=csv.DictReader(StringIO(raw.decode("utf-8-sig"),newline=""))
    required={"TradDt","BizDt","Sgmt","Src","FinInstrmTp","ISIN","TckrSymb","SctySrs","OpnPric","HghPric","LwPric","ClsPric","TtlTradgVol"}
    if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not required<=set(reader.fieldnames):raise ValueError("SCHEMA")
    bars={};duplicates=set();codes={};ambiguous_codes=set()
    for index,row in enumerate(reader):
        if index>=30000 or None in row or any(v is None for v in row.values()):raise ValueError("ROWS")
        if row["TradDt"]!=day.isoformat() or row["BizDt"]!=day.isoformat() or row["Sgmt"]!="CM" or row["Src"]!=exchange:raise ValueError("WRONG_SESSION_OR_VENUE")
        if row["FinInstrmTp"]!="STK" or row["SctySrs"] not in (("EQ",) if exchange=="NSE" else ("A","B")):continue
        isin,symbol=row["ISIN"],row["TckrSymb"]
        if not exact_isin(isin) or not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9.&_-]{1,40}",symbol):continue
        try:
            o,h,l,c=(Decimal(row[k]) for k in ("OpnPric","HghPric","LwPric","ClsPric"))
            if any(not v.is_finite() or not Decimal("0.01")<=v<=Decimal("100000000") for v in (o,h,l,c)):continue
            if h<max(o,l,c) or l>min(o,h,c):continue
            v=row["TtlTradgVol"]
            if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,15}",v) or int(v)<=0:continue
        except (InvalidOperation,TypeError,ValueError):continue
        key=(isin,symbol)
        if key in bars:duplicates.add(key)
        bars[key]=[str(o),str(h),str(l),str(c),int(v)]
        if exchange=="BSE" and security_codes is not None:
            code=row.get("FinInstrmId","")
            if isinstance(code,str) and re.fullmatch(r"[1-9][0-9]{5}",code):
                if code in codes:ambiguous_codes.add(code)
                codes[code]=key
    for key in duplicates:bars.pop(key,None)
    if security_codes is not None:
        security_codes.update({code:key for code,key in codes.items() if code not in ambiguous_codes and key in bars})
    if not bars:raise ValueError("NO_VALID_EQUITY_ROWS")
    return bars

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_daily_receipts(
        exchange TEXT,day TEXT,attempted_at TEXT,next_due TEXT,status TEXT,digest TEXT,
        PRIMARY KEY(exchange,day))""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_daily_bars(
        exchange TEXT,day TEXT,isin TEXT,symbol TEXT,digest TEXT,observed_at TEXT,revision INTEGER,ohlcv TEXT,
        PRIMARY KEY(exchange,day,isin,symbol))""")
    db.execute("CREATE INDEX IF NOT EXISTS official_daily_identity ON official_daily_bars(exchange,isin,day)")
    db.execute("CREATE TABLE IF NOT EXISTS official_daily_cooldown(exchange TEXT PRIMARY KEY,blocked_until TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS official_bse_daily_identity(
        day TEXT NOT NULL,scrip_code TEXT NOT NULL,isin TEXT NOT NULL,symbol TEXT NOT NULL,digest TEXT NOT NULL,
        PRIMARY KEY(day,scrip_code))""")

def refresh(connect,exchange,calendar,instant,loader=download):
    if not permitted(exchange):return False
    days=session_dates(calendar,exchange,instant.astimezone(IST).date())
    if not days:return False
    stamp=instant.isoformat()
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        block=db.execute("SELECT blocked_until FROM official_daily_cooldown WHERE exchange=?",(exchange,)).fetchone()
        if block and block[0]>stamp:return False
        if exchange=="NSE" and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nse_final_close_cooldown'").fetchone():
            legacy=db.execute("SELECT blocked_until FROM nse_final_close_cooldown WHERE singleton=1").fetchone()
            if legacy and legacy[0]>stamp:return False
        if db.execute("SELECT 1 FROM official_daily_receipts WHERE exchange=? AND (attempted_at>? OR (status='RUNNING' AND next_due>?)) LIMIT 1",
                      (exchange,(instant-timedelta(seconds=INTERVAL)).isoformat(),stamp)).fetchone():return False
        old={d:(due,status) for d,due,status in db.execute("SELECT day,next_due,status FROM official_daily_receipts WHERE exchange=?",(exchange,))}
        day=next((d for d in reversed(days) if d not in old or old[d][0]<=stamp),None)
        if day is None:return True
        db.execute("""INSERT INTO official_daily_receipts VALUES(?,?,?,?,'RUNNING',NULL)
            ON CONFLICT(exchange,day) DO UPDATE SET attempted_at=excluded.attempted_at,next_due=excluded.next_due,status='RUNNING',digest=NULL""",
            (exchange,day,stamp,(instant+timedelta(hours=1)).isoformat()))
    bars=None;digest=None;blocked=None;codes={}
    try:
        raw=loader(exchange,date.fromisoformat(day));bars=parse(exchange,date.fromisoformat(day),raw,security_codes=codes);digest=sha256(raw).hexdigest()
    except (ValueError,TypeError,KeyError,OSError,BadZipFile,csv.Error,httpx.HTTPError) as error:
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            blocked=instant+timedelta(hours=6)
            try:
                hint=error.response.headers.get("Retry-After","")
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:blocked=max(blocked,retry)
            except (ValueError,TypeError,OverflowError):pass
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        changed=db.execute("""UPDATE official_daily_receipts SET status=?,digest=?,next_due=?
            WHERE exchange=? AND day=? AND attempted_at=? AND status='RUNNING'""",
            ("AVAILABLE" if bars is not None else "UNAVAILABLE",digest,
             (instant+timedelta(days=1 if day==days[-1] else 30) if bars is not None else instant+timedelta(hours=6)).isoformat(),
             exchange,day,stamp)).rowcount
        if changed and bars is not None:
            db.executemany("""INSERT INTO official_daily_bars VALUES(?,?,?,?,?,?,1,?)
                ON CONFLICT(exchange,day,isin,symbol) DO UPDATE SET digest=excluded.digest,observed_at=excluded.observed_at,
                revision=official_daily_bars.revision+1,ohlcv=excluded.ohlcv
                WHERE official_daily_bars.digest<>excluded.digest""",
                ((exchange,day,i,s,digest,stamp,json.dumps(v,separators=(",",":"))) for (i,s),v in bars.items()))
            db.execute("DELETE FROM official_daily_bars WHERE exchange=? AND day=? AND digest<>?",(exchange,day,digest))
            if exchange=="BSE":
                db.execute("DELETE FROM official_bse_daily_identity WHERE day=?",(day,))
                db.executemany("INSERT INTO official_bse_daily_identity VALUES(?,?,?,?,?)",
                    ((day,code,i,s,digest) for code,(i,s) in codes.items()))
            floor=(instant.astimezone(IST).date()-timedelta(days=550)).isoformat()
            db.execute("DELETE FROM official_daily_bars WHERE exchange=? AND day<?",(exchange,floor))
            db.execute("DELETE FROM official_daily_receipts WHERE exchange=? AND day<?",(exchange,floor))
            if exchange=="BSE":db.execute("DELETE FROM official_bse_daily_identity WHERE day<?",(floor,))
        if changed and blocked:
            db.execute("""INSERT INTO official_daily_cooldown VALUES(?,?)
              ON CONFLICT(exchange) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(exchange,blocked.isoformat()))
    return bool(changed and bars is not None)

def load(connect,exchange,instruments,days,cutoff):
    """Exact active identity and contiguous calendar suffix; never fill gaps."""
    if not permitted(exchange) or not days or len(days)>LIMIT or len(instruments)>200:return {}
    identities={}
    for r in instruments:
        if r.get("exchange")!=exchange or r.get("active") is not True or r.get("listing_status")!="ACTIVE" or r.get("series")!="EQ":continue
        if not exact_isin(r.get("isin")) or not isinstance(r.get("symbol"),str) or type(r.get("id")) is not int:continue
        key=(r["isin"],r["symbol"])
        if key in identities:identities[key]=None
        else:identities[key]=r
    wanted=sorted({i for i,s in identities})
    if not wanted:return {}
    result={};marks=",".join("?" for _ in wanted)
    try:
        with closing(connect()) as db:
            rows=db.execute(f"""SELECT b.day,b.isin,b.symbol,b.digest,b.observed_at,b.revision,b.ohlcv
                FROM official_daily_bars b JOIN official_daily_receipts r ON r.exchange=b.exchange AND r.day=b.day AND r.digest=b.digest
                WHERE b.exchange=? AND b.isin IN ({marks}) AND b.day BETWEEN ? AND ?
                AND b.observed_at<=? AND r.attempted_at<=? AND r.status='AVAILABLE' ORDER BY b.day""",
                (exchange,*wanted,days[0],days[-1],cutoff.isoformat(),cutoff.isoformat()))
            for d,i,s,h,stamp,rev,raw in rows:
                r=identities.get((i,s))
                if r is None or not re.fullmatch(r"[0-9a-f]{64}",h) or type(rev) is not int or rev<1:continue
                if r.get("listed_on") and d<r["listed_on"] or r.get("delisted_on") and d>=r["delisted_on"]:continue
                o,high,l,c,v=json.loads(raw)
                vals=[Decimal(x) for x in (o,high,l,c)]
                if any(not x.is_finite() or x<=0 for x in vals) or vals[1]<max(vals) or vals[2]>min(vals) or type(v) is not int or v<=0:continue
                result.setdefault(r["id"],{})[d]={"instrument_id":r["id"],"trade_date":d,"open":float(vals[0]),"high":float(vals[1]),"low":float(vals[2]),"close":float(vals[3]),"volume":v,
                    "adjustment_status":"RAW_UNADJUSTED","quality_status":"PROVIDER_VALIDATED","source_code":exchange+"_UDIFF_FINAL",
                    "source_sha256":h,"revision":rev,"observed_at":stamp}
    except (sqlite3.Error,ValueError,TypeError,InvalidOperation,OverflowError):return {}
    contiguous={}
    for identifier,rows in result.items():
        suffix=[]
        for d in reversed(days):
            if d not in rows:break
            suffix.append(rows[d])
        if suffix:contiguous[identifier]=list(reversed(suffix))
    return contiguous

def prefer(fallback,primary,expected):
    if len(fallback)<21 or fallback[-1].get("trade_date")!=expected:return False
    # No substitution for current adjusted history, no stitching of series.
    if primary and primary[-1].get("trade_date")==expected and any(r.get("adjustment_status")!="RAW_UNADJUSTED" for r in primary):return False
    return not primary or primary[-1].get("trade_date")!=expected or len(fallback)>len(primary)


def receipts_current(connect,exchange,receipts,instant):
    """Invalidate a complete sweep when any used final-file receipt changes."""
    if not permitted(exchange) or not isinstance(receipts,dict) or not 1<=len(receipts)<=LIMIT:return False
    try:
        if any(not re.fullmatch(r"[a-f0-9]{64}",h) or date.fromisoformat(d)>=instant.astimezone(IST).date() for d,h in receipts.items()):return False
        marks=",".join("?" for _ in receipts)
        with closing(connect()) as db:
            rows=dict(db.execute(f"""SELECT day,digest FROM official_daily_receipts WHERE exchange=? AND day IN ({marks})
                AND status='AVAILABLE' AND attempted_at<=?""",(exchange,*sorted(receipts),instant.isoformat())))
        return rows==receipts
    except (sqlite3.Error,ValueError,TypeError,OSError,AttributeError):return False


def attach_current_closes(snapshot,connect,instant):
    """Reconcile exact current exchange closes independently of historical basis.

    Re-read current receipts instead of trusting a persisted valuation reference.
    The scan's active EQ venue rows establish the current registry identity.
    No cross-venue price substitution or missing-date estimate.
    """
    from . import company_venues
    if snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or snapshot.get("enabled") is not True:return
    today=instant.astimezone(IST).date()
    for section in snapshot.get("sections",[]):
        exchange=section.get("section")
        if section.get("status")!="READY" or exchange not in ("NSE","BSE"):continue
        result=section.get("result") or {};coverage=result.get("discovery_coverage") or {}
        for row in result.get("venue_observations",[]):
            if isinstance(row,dict) and (row.get("valuation_reference_price") or {}).get("acquisition_basis")=="OFFICIAL_DAILY_HISTORY":
                row.pop("valuation_reference_price",None)
        if not permitted(exchange):continue
        day=coverage.get("expected_session")
        try:
            if coverage.get("calendar_status")!="PUBLISHED_SESSION" or coverage.get("calendar_checked_on")!=today.isoformat() or not 1<=(today-date.fromisoformat(day)).days<=4:continue
        except (ValueError,TypeError):continue
        rows=[r for r in result.get("venue_observations",[]) if isinstance(r,dict) and r.get("exchange")==exchange and r.get("as_of")==day and r.get("security_state") not in company_venues.SPECIAL]
        if len(rows)>20000:continue
        # Reject duplicate exact identities across the entire sweep before paging.
        counts={}
        for row in rows:
            key=(row.get("isin"),row.get("symbol"))
            counts[key]=counts.get(key,0)+1
        for offset in range(0,len(rows),200):
            batch=[r for r in rows[offset:offset+200] if counts[(r.get("isin"),r.get("symbol"))]==1]
            values=load(connect,exchange,[{**r,"active":True,"listing_status":"ACTIVE","series":"EQ"} for r in batch],(day,),instant)
            for row in batch:
                bars=values.get(row["id"],[])
                if not bars:continue
                bar=bars[-1]
                company_venues.reconcile_final_close(row,{"status":"OFFICIAL_"+exchange+"_FINAL_CLOSE",
                    "source":exchange+"_UDIFF_FINAL","source_sha256":bar["source_sha256"],"acquisition_basis":"OFFICIAL_DAILY_HISTORY",
                    "price_inr":bar["close"],"price_date":day,"id":row["id"],"exchange":exchange,
                    "isin":row["isin"],"qualified":False})


def diagnostics(connect,exchange,instant):
    out={"status":"DISABLED_OR_NOT_AUTHORIZED","available_sessions":0,"failed_sessions":0,
         "latest_available_session":None,"latest_session_listings":0,"distinct_observed_identities":0,
         "publisher_cooldown_active":False,"historical_universe_verified":False,"total_return_verified":False}
    if not permitted(exchange):return out
    out["status"]="AWAITING_SOURCE"
    try:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='official_daily_receipts'").fetchone():return out
            rows=dict(db.execute("SELECT status,count(*) FROM official_daily_receipts WHERE exchange=? AND attempted_at<=? GROUP BY status",(exchange,instant.isoformat())))
            day=db.execute("SELECT max(day) FROM official_daily_receipts WHERE exchange=? AND status='AVAILABLE' AND attempted_at<=?",(exchange,instant.isoformat())).fetchone()[0]
            block=db.execute("SELECT blocked_until FROM official_daily_cooldown WHERE exchange=?",(exchange,)).fetchone()
            if day:
                latest=db.execute("""SELECT count(*) FROM official_daily_bars b JOIN official_daily_receipts r
                    ON r.exchange=b.exchange AND r.day=b.day AND r.digest=b.digest
                    WHERE b.exchange=? AND b.day=? AND r.status='AVAILABLE' AND b.observed_at<=? AND r.attempted_at<=?""",
                    (exchange,day,instant.isoformat(),instant.isoformat())).fetchone()[0]
                identities=db.execute("""SELECT count(DISTINCT b.isin) FROM official_daily_bars b JOIN official_daily_receipts r
                    ON r.exchange=b.exchange AND r.day=b.day AND r.digest=b.digest
                    WHERE b.exchange=? AND r.status='AVAILABLE' AND b.observed_at<=? AND r.attempted_at<=?""",
                    (exchange,instant.isoformat(),instant.isoformat())).fetchone()[0]
                out.update(status="RAW_FILE_OBSERVED",latest_available_session=day,latest_session_listings=latest,distinct_observed_identities=identities)
            out.update(available_sessions=rows.get("AVAILABLE",0),failed_sessions=rows.get("UNAVAILABLE",0),
                       publisher_cooldown_active=bool(block and block[0]>instant.isoformat()))
    except (sqlite3.Error,OSError,ValueError,TypeError):out["status"]="UNAVAILABLE"
    return out
