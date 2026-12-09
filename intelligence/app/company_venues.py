"""Company-first, venue-aware public research; no trading or venue clearance."""
from collections import defaultdict
from datetime import date,datetime,timedelta
from hashlib import sha256
from math import isfinite
from statistics import median
from zoneinfo import ZoneInfo
from .replay_evidence import exact_isin

VERSION="COMPANY-VENUE-1"
SPECIAL=("PCA","SME","RELIST","IPO","SUSPENDED_REPORTED")
NOTICE=("One ISIN per company shortlist. Observed venues are from the current local registry/history sample only, "
        "not proof of all listings. Historical turnover is a proxy; a fresh paired quote comparison is descriptive, "
        "not a fill estimate or verified exchange clearance. Never copy technical, price or restriction evidence between listings.")

def number(value):
    if isinstance(value,bool) or value is None:return None
    try:
        v=float(value)
        return v if isfinite(v) and 0<=v<=1e15 else None
    except (TypeError,ValueError,OverflowError):return None

def stamp(value):
    try:
        d=datetime.fromisoformat(value)
        return d if d.tzinfo is not None else None
    except (TypeError,ValueError):return None

def observation(instrument,candles=None):
    state=instrument.get("security_state","UNKNOWN")
    if state not in ("NORMAL","UNKNOWN",*SPECIAL):state="UNKNOWN"
    row={"id":instrument["id"],"exchange":instrument["exchange"],"isin":instrument["isin"],
         "symbol":instrument["symbol"],"security_state":state,"as_of":None,"close":None,"adjustment_status":None,
         "turnover_proxy_cr":None,"turnover_first_date":None,"turnover_dates_digest":None,"quote":None}
    from . import capital_reconciliation
    recorded=capital_reconciliation.local_events(instrument)
    if recorded:row["recorded_capital_actions"]=recorded
    if candles and len(candles)>=21:
        row.update(as_of=candles[-1].date,close=candles[-1].close,adjustment_status=candles[-1].adjustment_status,
                   turnover_proxy_cr=round(median(c.close*c.volume for c in candles[-20:])/1e7,6),
                   turnover_first_date=candles[-20].date,
                   turnover_dates_digest=sha256("\n".join(c.date for c in candles[-20:]).encode()).hexdigest())
    observed,response=stamp(instrument.get("venue_quote_observed_at")),stamp(instrument.get("venue_quote_response_at"))
    price,spread,turnover=(number(instrument.get(k)) for k in ("venue_quote_price","venue_quote_spread_percent","venue_quote_turnover"))
    if observed and response and observed<=response and price is not None and price>0 and spread is not None and turnover is not None and turnover>0:
        row["quote"]={"observed_at":observed.isoformat(),"response_at":response.isoformat(),
            "price":price,"spread_percent":spread,"turnover_proxy_cr":turnover/1e7}
    return row

def raw_price_observation(instrument,raw,expected_session):
    """Exact local provider-validated raw close; no adjusted-price substitution."""
    if not expected_session or not isinstance(raw,list) or not raw:return None
    try:
        row=raw[-1]
        if (type(instrument.get("id")) is not int or instrument["id"]<=0 or not exact_isin(instrument.get("isin"))
            or instrument.get("exchange") not in ("NSE","BSE") or row.get("instrument_id")!=instrument["id"]
            or row.get("trade_date")!=expected_session.isoformat()
            or row.get("source_code")!="UPSTOX" or row.get("quality_status")!="PROVIDER_VALIDATED"
            or row.get("adjustment_status")!="RAW_UNADJUSTED" or type(row.get("revision")) is not int or row["revision"]<1):return None
        value=number(row.get("close"))
        if value is None or value<=0:return None
        return {"status":"PROVIDER_VALIDATED_RAW_CLOSE","price_inr":value,"price_date":expected_session.isoformat(),
            "exchange":instrument["exchange"],"id":instrument["id"],"isin":instrument["isin"],
            "source":"UPSTOX","revision":row["revision"],"qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError):return None


def valuation_price_conflict(snapshot,row,instant):
    if not snapshot.get("enabled") or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return False
    exact=[r for r in collect(snapshot,instant).get(row.get("isin"),[])
           if r.get("id")==row.get("id") and r.get("exchange")==row.get("exchange") and r.get("as_of")==row.get("as_of")]
    return len(exact)==1 and exact[0].get("valuation_reference_conflict")=="CONFLICTING_RAW_CLOSE_EVIDENCE"

def valuation_price(snapshot,row,instant):
    if not snapshot.get("enabled") or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return None
    observations=collect(snapshot,instant).get(row.get("isin"),[])
    exact=[r for r in observations if r.get("id")==row.get("id") and r.get("exchange")==row.get("exchange") and r.get("as_of")==row.get("as_of")]
    if (len(exact)!=1 or exact[0].get("security_state") in SPECIAL
            or exact[0].get("valuation_reference_conflict")=="CONFLICTING_RAW_CLOSE_EVIDENCE"):return None
    p=exact[0].get("valuation_reference_price")
    if not isinstance(p,dict) or p.get("qualified") is not False:return None
    if (any(p.get(k)!=row.get(k) for k in ("id","exchange","isin"))
        or p.get("price_date")!=row.get("as_of")
        or not isinstance(p.get("price_inr"),(int,float)) or isinstance(p["price_inr"],bool)
        or number(p["price_inr"]) is None or p["price_inr"]<=0):return None
    keys=("status","price_inr","price_date","exchange","id","isin","source","qualified")
    if p.get("status") in ("OFFICIAL_NSE_FINAL_CLOSE","OFFICIAL_BSE_FINAL_CLOSE"):
        if not official_price_valid(p):return None
        return {k:p[k] for k in (*keys,"source_sha256",*(("acquisition_basis",) if "acquisition_basis" in p else ()))}
    if p.get("status")!="PROVIDER_VALIDATED_RAW_CLOSE" or p.get("source")!="UPSTOX" or type(p.get("revision")) is not int or p["revision"]<1:return None
    return {k:p[k] for k in (*keys,"revision")}


def collect(snapshot,instant):
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    groups=defaultdict(list)
    for section in snapshot.get("sections",[]):
        venue=section.get("section")
        if venue not in ("NSE","BSE") or section.get("status")!="READY":continue
        result=section.get("result") or {};coverage=result.get("discovery_coverage") or {}
        if coverage.get("calendar_checked_on")!=today.isoformat() or coverage.get("calendar_status")!="PUBLISHED_SESSION":continue
        try:
            expected=date.fromisoformat(coverage["expected_session"])
            if not 1<=(today-expected).days<=4:continue
        except (KeyError,TypeError,ValueError):continue
        rows=result.get("venue_observations")
        if not isinstance(rows,list) or len(rows)>20000:continue
        for row in rows:
            if (not isinstance(row,dict) or not exact_isin(row.get("isin")) or row.get("exchange")!=venue
                    or type(row.get("id")) is not int or row["id"]<=0 or not isinstance(row.get("symbol"),str)):continue
            if row.get("as_of") not in (None,expected.isoformat()):continue
            groups[row["isin"]].append(row)
    return groups

def fresh_quote(row,instant):
    q=row.get("quote")
    if not isinstance(q,dict):return None
    a,b=stamp(q.get("observed_at")),stamp(q.get("response_at"))
    if not a or not b or not instant-timedelta(minutes=15)<=a<=b<=instant:return None
    if a.astimezone(ZoneInfo("Asia/Kolkata")).date()!=instant.astimezone(ZoneInfo("Asia/Kolkata")).date():return None
    price,spread,turnover=(number(q.get(k)) for k in ("price","spread_percent","turnover_proxy_cr"))
    if price is None or price<=0 or spread is None or turnover is None or turnover<=0:return None
    return {**q,"price":price,"spread_percent":spread,"turnover_proxy_cr":turnover}

def consolidate(candidates,observations,instant,rank):
    """Prefer comparable liquidity evidence only among actual screen matches."""
    groups=defaultdict(list)
    for row in candidates:groups[row["isin"]].append(row)
    output=[]
    for isin,matches in groups.items():
        rows=observations.get(isin,[])
        # Reject conflicting registry observations instead of silently picking a ticker.
        by_venue={}
        conflict=False
        for row in rows:
            venue=row["exchange"]
            if venue in by_venue and by_venue[venue]!=row:conflict=True
            by_venue[venue]=row
        if len({(r["exchange"],r.get("id")) for r in matches})!=len(matches):conflict=True
        if len({r["exchange"] for r in matches})!=len(matches):conflict=True
        if conflict:continue
        # Old caches without detailed venue context can still show preliminary
        # matches; do not invent a liquidity comparison.
        valid=[r for r in matches if r.get("security_state") not in SPECIAL and
            (r["exchange"] not in by_venue or (by_venue[r["exchange"]]["id"]==r.get("id") and by_venue[r["exchange"]].get("security_state") not in SPECIAL))]
        if not valid:continue
        chosen=min(valid,key=rank)
        status="SCREEN_REPRESENTATIVE_ONLY"
        comparable=[by_venue[r["exchange"]] for r in valid if r["exchange"] in by_venue]
        preferred=None
        # Require both matching venues, same observed date and a fresh pair
        # taken no more than 60 seconds apart. Neither venue gets a default.
        if len(comparable)==2 and len({r.get("as_of") for r in comparable})==1 and comparable[0].get("as_of") is not None:
            a,b=comparable
            qa,qb=fresh_quote(a,instant),fresh_quote(b,instant)
            if qa and qb and abs((stamp(qa["observed_at"])-stamp(qb["observed_at"])).total_seconds())<=60:
                for first,second,x,y in ((a,b,qa,qb),(b,a,qb,qa)):
                    if x["spread_percent"]<y["spread_percent"] and x["turnover_proxy_cr"]>=y["turnover_proxy_cr"]:
                        preferred=first["exchange"];status="PAIRED_QUOTE_LIQUIDITY_PREFERENCE";break
                if preferred is None:status="PAIRED_QUOTE_NO_CLEAR_PREFERENCE"
            elif (a.get("adjustment_status")==b.get("adjustment_status") and a.get("turnover_first_date")
                  and a.get("turnover_first_date")==b.get("turnover_first_date")
                  and isinstance(a.get("turnover_dates_digest"),str) and len(a["turnover_dates_digest"])==64
                  and a["turnover_dates_digest"]==b.get("turnover_dates_digest")):
                x,y=number(a.get("turnover_proxy_cr")),number(b.get("turnover_proxy_cr"))
                if x is not None and y is not None and min(x,y)>0 and max(x,y)>=1.2*min(x,y):
                    preferred=a["exchange"] if x>y else b["exchange"]
                    status="HISTORICAL_TURNOVER_PREFERENCE"
        if preferred:
            chosen=next(r for r in valid if r["exchange"]==preferred)
        # Preserve other listing warnings even if the listing failed the screen.
        findings=sorted({"REPORTED_"+r["security_state"]+"_AT_"+r["exchange"] for r in rows if r.get("security_state") in SPECIAL}
            |{f for r in matches for f in (r.get("governance_review") or {}).get("findings",[])}
            |{f for r in rows for f in (r.get("exchange_surveillance") or {}).get("findings",[])})
        context={"methodology":VERSION,"status":status,"preferred_exchange":preferred,
            "representative_exchange":chosen["exchange"],"observed_venues":sorted(set(by_venue)|{r["exchange"] for r in matches}),
            "screen_matching_venues":sorted(r["exchange"] for r in valid),
            "venue_observations":[{**r,"quote":fresh_quote(r,instant)} for r in sorted(rows,key=lambda x:x["exchange"])],
            "review_findings":findings,"execution_verified":False,"notice":NOTICE}
        output.append({**chosen,"company_venue_context":context})
    return output


# Exact final cash-market closing-price evidence. Never alter stored OHLCV.
def official_price_valid(price):
    import re
    from . import official_equity_history
    exchange=price.get("exchange")
    return (exchange in ("NSE","BSE") and price.get("status")=="OFFICIAL_"+exchange+"_FINAL_CLOSE"
            and price.get("source")==exchange+"_UDIFF_FINAL" and isinstance(price.get("source_sha256"),str)
            and re.fullmatch(r"[a-f0-9]{64}",price["source_sha256"]) is not None
            and (official_equity_history.permitted(exchange) if price.get("acquisition_basis")=="OFFICIAL_DAILY_HISTORY"
                 else exchange=="NSE" and final_close_permitted()))

def final_close_permitted():
    from . import independent_valuation, nse_financial_filings
    return independent_valuation.permitted() and nse_financial_filings.permitted()


def final_close_url(day):
    return "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_"+day.strftime("%Y%m%d")+"_F_0000.csv.zip"


def parse_final_close(raw,day):
    import csv,io,re,zipfile
    from decimal import Decimal,InvalidOperation
    if not isinstance(raw,bytes) or not 0<len(raw)<=4_000_000:raise ValueError("FINAL_CLOSE_SIZE")
    expected=final_close_url(day).rsplit("/",1)[1][:-4]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=z.infolist()
        if len(files)!=1 or files[0].filename!=expected or not 0<files[0].file_size<=16_000_000 or files[0].flag_bits&1:raise ValueError("FINAL_CLOSE_ARCHIVE")
        with z.open(files[0]) as stream:payload=stream.read(16_000_001)
        if len(payload)!=files[0].file_size:raise ValueError("FINAL_CLOSE_BYTES")
    reader=csv.DictReader(io.StringIO(payload.decode("utf-8-sig"),newline=""))
    fields={"TradDt","BizDt","Sgmt","Src","FinInstrmTp","ISIN","TckrSymb","SctySrs","ClsPric","TtlTradgVol"}
    header=reader.fieldnames or []
    if len(header)!=len(set(header)) or not fields.issubset(header):raise ValueError("FINAL_CLOSE_SCHEMA")
    out={};seen=set();conflict=set()
    for i,row in enumerate(reader,1):
        if i>30000 or None in row or any(v is None for v in row.values()):raise ValueError("FINAL_CLOSE_ROWS")
        if row["TradDt"]!=day.isoformat() or row["BizDt"]!=day.isoformat() or row["Sgmt"]!="CM" or row["Src"]!="NSE":raise ValueError("FINAL_CLOSE_SCOPE")
        if row["SctySrs"]!="EQ" or row["FinInstrmTp"]!="STK":continue
        isin,symbol=row["ISIN"],row["TckrSymb"]
        if not exact_isin(isin) or not re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol):continue
        try:
            price=Decimal(row["ClsPric"]);volume=int(row["TtlTradgVol"])
            if not price.is_finite() or not Decimal(".01")<=price<=Decimal("100000000") or volume<=0:continue
        except (ValueError,InvalidOperation):continue
        key=(isin,symbol)
        if key in seen:conflict.add(key)
        seen.add(key);out[key]=float(price)
    for key in conflict:out.pop(key,None)
    if not out:raise ValueError("FINAL_CLOSE_EMPTY")
    return out


def _close_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS nse_final_close(
      session_date TEXT PRIMARY KEY,attempted_at TEXT NOT NULL,next_due TEXT NOT NULL,
      status TEXT NOT NULL,source_hash TEXT,payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_final_close_cooldown(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),blocked_until TEXT NOT NULL)""")


def fetch_final_close(day):
    import httpx,time
    deadline=time.monotonic()+30;raw=bytearray()
    with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",final_close_url(day),headers={"User-Agent":"ATLAS-Research/1.0","Accept":"application/zip,application/octet-stream"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if time.monotonic()>deadline or len(raw)+len(chunk)>4_000_000:raise ValueError("FINAL_CLOSE_DOWNLOAD_LIMIT")
                raw.extend(chunk)
    return bytes(raw)


def _close_day(snapshot,instant):
    if not snapshot.get("enabled") or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return None
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    try:
        section=next(s for s in snapshot["sections"] if s["section"]=="NSE" and s["status"]=="READY")
        coverage=section["result"]["discovery_coverage"]
        day=date.fromisoformat(coverage["expected_session"])
        if coverage["calendar_status"]=="PUBLISHED_SESSION" and coverage["calendar_checked_on"]==today.isoformat() and 1<=(today-day).days<=4:return day
    except (StopIteration,KeyError,ValueError,TypeError):pass
    return None


def refresh_final_close(snapshot,connect,instant,loader=fetch_final_close):
    """Return (attempted, available), one fixed final exchange file per session."""
    from contextlib import closing
    import json,httpx,zipfile
    if not final_close_permitted():return False,False
    day=_close_day(snapshot,instant)
    if day is None:return False,False
    key=day.isoformat();stamp=instant.isoformat()
    with closing(connect()) as db,db:
        _close_table(db);db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT * FROM nse_final_close WHERE session_date=?",(key,)).fetchone()
        block=db.execute("SELECT blocked_until FROM nse_final_close_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>stamp:return False,False
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='official_daily_cooldown'").fetchone():
            bulk=db.execute("SELECT blocked_until FROM official_daily_cooldown WHERE exchange='NSE'").fetchone()
            if bulk and bulk[0]>stamp:return False,False
        if old and old["next_due"]>stamp:return False,old["status"]=="AVAILABLE"
        db.execute("INSERT OR REPLACE INTO nse_final_close VALUES(?,?,?,'RUNNING',NULL,NULL)",(key,stamp,(instant+timedelta(hours=1)).isoformat()))
    items=None;digest=None;block=None
    try:
        raw=loader(day);items=parse_final_close(raw,day);digest=sha256(raw).hexdigest()
    except (ValueError,TypeError,KeyError,OSError,zipfile.BadZipFile,httpx.HTTPError,UnicodeError) as error:
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            import re
            deadline=instant+timedelta(hours=6);hint=error.response.headers.get("Retry-After","")
            try:
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:deadline=max(deadline,retry)
            except (ValueError,TypeError,OverflowError):pass
            block=deadline.isoformat()
    with closing(connect()) as db,db:
        db.execute("UPDATE nse_final_close SET status=?,source_hash=?,payload=?,next_due=? WHERE session_date=? AND attempted_at=? AND status='RUNNING'",
            ("AVAILABLE" if items else "UNAVAILABLE",digest,json.dumps([[i,s,p] for (i,s),p in items.items()],allow_nan=False) if items else None,
            (instant+timedelta(hours=24 if items else 6)).isoformat(),key,stamp))
        if block:db.execute("INSERT INTO nse_final_close_cooldown VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)",(block,))
        db.execute("DELETE FROM nse_final_close WHERE session_date<?",((day-timedelta(days=14)).isoformat(),))
    return True,bool(items)


def reconcile_final_close(row,official):
    """Never replace a conflicting same-listing raw provider close.

    Keep the raw observation when it agrees, and use the official final
    close only as a fallback where no exact provider raw close exists.
    An adjusted historical close is never compared as a raw price.
    """
    raw=row.get("valuation_reference_price")
    if (isinstance(raw,dict) and raw.get("status")=="PROVIDER_VALIDATED_RAW_CLOSE"
            and raw.get("source")=="UPSTOX" and raw.get("qualified") is False
            and type(raw.get("revision")) is int and raw["revision"]>=1
            and all(raw.get(k)==official.get(k) for k in ("id","isin","exchange","price_date"))
            and type(raw.get("price_inr")) in (int,float) and number(raw["price_inr"]) is not None
            and raw["price_inr"]>0):
        if abs(raw["price_inr"]-official["price_inr"])>.0051:
            row["valuation_reference_conflict"]="CONFLICTING_RAW_CLOSE_EVIDENCE"
            row.pop("official_close_corroboration_sha256",None)
            return
        row.pop("valuation_reference_conflict",None)
        row["official_close_corroboration_sha256"]=official["source_sha256"]
        return
    row.pop("valuation_reference_conflict",None)
    row.pop("official_close_corroboration_sha256",None)
    row["valuation_reference_price"]=official

def attach_final_close(snapshot,connect,instant):
    from contextlib import closing
    import json,re,sqlite3
    from . import official_equity_history
    if official_equity_history.permitted("NSE") or not final_close_permitted():return
    day=_close_day(snapshot,instant)
    if day is None:return
    try:
        with closing(connect()) as db:
            _close_table(db)
            saved=db.execute("SELECT * FROM nse_final_close WHERE session_date=? AND status='AVAILABLE'",(day.isoformat(),)).fetchone()
        if not saved or not re.fullmatch(r"[a-f0-9]{64}",saved["source_hash"] or ""):return
        t=stamp(saved["attempted_at"])
        if t is None or not instant-timedelta(hours=48)<=t<=instant:return
        rows=json.loads(saved["payload"])
        if not isinstance(rows,list) or len(rows)>30000:return
        values={}
        for i,s,p in rows:
            if not exact_isin(i) or not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9._&-]{1,40}",s) or type(p) not in (int,float) or number(p) is None or p<=0 or (i,s) in values:return
            values[i,s]=p
        for section in snapshot.get("sections",[]):
            if section.get("section")!="NSE" or section.get("status")!="READY":continue
            for row in (section.get("result") or {}).get("venue_observations",[]):
                if row.get("exchange")!="NSE" or row.get("as_of")!=day.isoformat() or row.get("security_state") in SPECIAL:continue
                p=values.get((row.get("isin"),row.get("symbol")))
                if p is None:continue
                reconcile_final_close(row,{"status":"OFFICIAL_NSE_FINAL_CLOSE","source":"NSE_UDIFF_FINAL",
                    "source_sha256":saved["source_hash"],"price_inr":p,"price_date":day.isoformat(),
                    "id":row["id"],"exchange":"NSE","isin":row["isin"],"qualified":False})
    except (ValueError,TypeError,KeyError,AttributeError,OSError,sqlite3.Error):return
