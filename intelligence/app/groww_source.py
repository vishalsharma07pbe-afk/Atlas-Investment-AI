"""Optional documented Groww CASH data adapter.

No undocumented website scraping, order APIs, automatic purchase, secrets in
logs or implied financial statement/adjustment semantics. Source-specific
rights, a pinned local instrument master and a separate opt-in are required.
"""
import csv
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from pathlib import Path
import os,re,threading,time
import httpx
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from . import entitlement_registry as ent
from .independent_valuation import bounded_read
from .provider_router import Quote,ProviderFailure
from .replay_evidence import exact_isin

MASTER=Path("/app/filing-reports/groww-instruments.csv")
IST=ZoneInfo("Asia/Kolkata")
BASE="https://api.groww.in/v1"
SYMBOL=re.compile(r"[A-Z0-9._&-]{1,40}")
RIGHTS={"HISTORICAL_USE","LOCAL_RETENTION","OWNER_DISPLAY"}

def _flag(name):
    return os.getenv(name,"false").lower()=="true"

def permitted(venue,dataset,now=None):
    now=now or datetime.now(timezone.utc)
    gate={"EQUITY_QUOTES":"ATLAS_GROWW_QUOTES_AUTHORIZED","EQUITY_DAILY":"ATLAS_GROWW_HISTORY_AUTHORIZED","LISTING_MASTER":"ATLAS_GROWW_MASTER_FETCH_AUTHORIZED"}.get(dataset)
    account=os.getenv("ATLAS_SOURCE_GRANT_ACCOUNT","").strip()
    if not gate or venue not in ("NSE","BSE") or not account or not all(_flag(k) for k in (gate,"MARKET_DATA_USAGE_RIGHTS_CONFIRMED","MARKET_DATA_ENTITLEMENT_CONFIRMED")) or not os.getenv("ATLAS_GROWW_ACCESS_TOKEN","").strip():return False
    entries,error=ent.load_manifest()
    if error:return False
    matches=[x for x in entries if x.get("account")==account and x.get("provider")=="GROWW" and x.get("venue")==venue and x["dataset"]==dataset and x["mode"]=="AUTOMATED_FETCH" and x["purpose"]=="PERSONAL_RESEARCH" and ent._date(x["reviewed_at"])<=now<ent._date(x["valid_until"])]
    return bool(matches) and not any(x.get("revoked") for x in matches) and any(RIGHTS<=set(x.get("rights",[])) for x in matches)

def parse_master(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=40_000_000:raise ValueError("GROWW_MASTER_SIZE")
    reader=csv.DictReader(StringIO(raw.decode("utf-8-sig")))
    required={"exchange","trading_symbol","groww_symbol","instrument_type","segment","series","isin"}
    if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not required<=set(reader.fieldnames):raise ValueError("GROWW_MASTER_SCHEMA")
    result={};duplicates=set()
    for i,row in enumerate(reader):
        if i>=500000:raise ValueError("GROWW_MASTER_ROW_LIMIT")
        if None in row or any(row.get(k) is None for k in required):raise ValueError("GROWW_MASTER_SCHEMA")
        venue=row["exchange"];symbol=row["trading_symbol"];gs=row["groww_symbol"];isin=row["isin"]
        if venue not in ("NSE","BSE") or row["segment"]!="CASH" or row["instrument_type"]!="EQ" or (venue=="NSE" and row["series"]!="EQ"):continue
        if not exact_isin(isin) or not SYMBOL.fullmatch(symbol) or gs!=venue+"-"+symbol:continue
        key=(venue,symbol)
        if key in result:duplicates.add(key)
        else:result[key]=(isin,gs)
    return {k:v for k,v in result.items() if k not in duplicates}

@lru_cache(maxsize=2)
def _cached_master(path,pin,signature):
    raw=bounded_read(Path(path),40_000_000)
    if sha256(raw).hexdigest()!=pin:raise ValueError("GROWW_MASTER_PIN_MISMATCH")
    st=Path(path).stat(follow_symlinks=False)
    if (st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=signature:raise ValueError("GROWW_MASTER_CHANGED")
    return parse_master(raw)

_MASTER_LOCK=threading.Lock()
_REMOTE_MASTER={"pin":None,"value":{},"attempt":-1e12}
MASTER_URL="https://growwapi-assets.groww.in/instruments/instrument.csv"

def remote_master(pin,now,*,allow_fetch):
    # The full documented master spans both venues; do not request it unless both scoped grants exist.
    if not all(permitted(v,"LISTING_MASTER",now) for v in ("NSE","BSE")):return {}
    with _MASTER_LOCK:
        if _REMOTE_MASTER["pin"]==pin and _REMOTE_MASTER["value"]:return _REMOTE_MASTER["value"]
        if not allow_fetch or time.monotonic()-_REMOTE_MASTER["attempt"]<1800:return {}
        _REMOTE_MASTER.update(pin=pin,value={},attempt=time.monotonic())
        try:
            chunks=[];size=0
            with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
                with client.stream("GET",MASTER_URL,headers={"User-Agent":"ATLAS-Research/1.0","Accept":"text/csv"}) as response:
                    if response.status_code!=200:return {}
                    for chunk in response.iter_bytes():
                        size+=len(chunk)
                        if size>40_000_000:return {}
                        chunks.append(chunk)
            raw=b"".join(chunks)
            if sha256(raw).hexdigest()!=pin:return {}
            value=parse_master(raw)
            if not all(permitted(v,"LISTING_MASTER") for v in ("NSE","BSE")):return {}
            _REMOTE_MASTER["value"]=value
            return value
        except (httpx.HTTPError,OSError,ValueError,TypeError,UnicodeError,csv.Error):return {}

def master(now=None,*,allow_fetch=False):
    now=now or datetime.now(timezone.utc)
    pin=os.getenv("ATLAS_GROWW_MASTER_SHA256","")
    try:
        if not re.fullmatch(r"[a-f0-9]{64}",pin):return {}
        expires=ent._date(os.getenv("ATLAS_GROWW_MASTER_VALID_UNTIL",""))
        if not now<expires<=now+timedelta(days=31):return {}
        if not os.path.lexists(MASTER):return remote_master(pin,now,allow_fetch=allow_fetch)
        st=MASTER.stat(follow_symlinks=False)
        return _cached_master(str(MASTER),pin,(st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
    except (OSError,ValueError,TypeError,UnicodeError,csv.Error):return {}

def resolve(symbol,key,dataset,now=None):
    if not isinstance(key,str) or not isinstance(symbol,str) or not SYMBOL.fullmatch(symbol):return None
    match=re.fullmatch(r"(NSE|BSE)_EQ\|(INE[A-Z0-9]{9})",key)
    if not match:return None
    venue,isin=match.groups()
    if not permitted(venue,dataset,now):return None
    found=master(now,allow_fetch=True).get((venue,symbol))
    return (venue,isin,found[1]) if found and found[0]==isin else None

def quote_mapping(mapping):
    if not _flag("ATLAS_GROWW_QUOTES_AUTHORIZED"):return {}
    return {s:key for s,key in mapping.items() if resolve(s,key,"EQUITY_QUOTES")}

def _request(path,params):
    from .multi_provider_quotes import _request as transport
    return transport(BASE+path+"?"+urlencode(params),{"Authorization":"Bearer "+os.environ["ATLAS_GROWW_ACCESS_TOKEN"],"Accept":"application/json","X-API-VERSION":"1.0"})

def quote(symbol,key):
    from .multi_provider_quotes import _timestamp,_price
    resolved=resolve(symbol,key,"EQUITY_QUOTES")
    if not resolved:raise ProviderFailure("GROWW_IDENTITY_OR_AUTHORIZATION_REQUIRED")
    venue,_,_=resolved
    body=_request("/live-data/quote",{"exchange":venue,"segment":"CASH","trading_symbol":symbol})
    value=body.get("payload")
    if body.get("status")!="SUCCESS" or not isinstance(value,dict):raise ProviderFailure("GROWW_QUOTE_SCHEMA")
    # The documented quote payload does not echo ISIN. Identity is bound
    # to the scoped request and pinned reviewed master, not response echo.
    if "trading_symbol" in value and value["trading_symbol"]!=symbol or "exchange" in value and value["exchange"]!=venue:raise ProviderFailure("INSTRUMENT_MISMATCH")
    return Quote(symbol,_price(value.get("last_price")),_timestamp(value.get("last_trade_time")),"GROWW")

def parse_daily(body,start,end,*,epoch=False):
    value=body.get("payload") if isinstance(body,dict) and body.get("status")=="SUCCESS" else None
    rows=value.get("candles") if isinstance(value,dict) else None
    if not isinstance(rows,list) or not 1<=len(rows)<=180 or value.get("interval_in_minutes") not in (1440,"1440"):raise ProviderFailure("GROWW_DAILY_SCHEMA")
    from .ohlcv_store import validate
    result=[];seen=set()
    for row in rows:
        try:
            if not isinstance(row,list) or len(row) not in (6,7) or (len(row)==7 and row[6] is not None):raise ValueError()
            ts=row[0]
            # The documented backtesting timestamp uses a local ISO string.
            # An explicit offset is converted to IST; naive time requires
            # separately confirmed provider timezone semantics.
            if epoch:
                if type(ts) is not int or not 1_500_000_000<=ts<=4_000_000_000:raise ValueError()
                stamp=datetime.fromtimestamp(ts,timezone.utc)
            else:
                if not isinstance(ts,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})?",ts):raise ValueError()
                stamp=datetime.fromisoformat(ts.replace("Z","+00:00"))
            if stamp.tzinfo is None:
                if not _flag("ATLAS_GROWW_HISTORY_IST_CONFIRMED"):raise ValueError()
                stamp=stamp.replace(tzinfo=IST)
            day=stamp.astimezone(IST).date()
            if not start<=day<=end or day in seen:raise ValueError()
            seen.add(day)
            item=dict(zip(("open","high","low","close","volume"),row[1:6]));item["date"]=day.isoformat()
            validate(item)
            result.append(item)
        except (TypeError,ValueError,OverflowError,InvalidOperation):raise ProviderFailure("GROWW_DAILY_ROW_INVALID") from None
    return sorted(result,key=lambda x:x["date"])

def daily(symbol,key,start,end,*,today=None):
    today=today or datetime.now(IST).date()
    if type(start) is not date or type(end) is not date or not date(2020,1,1)<=start<=end<today or (end-start).days>=180:raise ValueError("GROWW_DAILY_RANGE")
    identity=resolve(symbol,key,"EQUITY_DAILY")
    if not identity:raise ProviderFailure("GROWW_IDENTITY_OR_AUTHORIZATION_REQUIRED")
    venue,isin,gs=identity
    body=_request("/historical/candles",{"exchange":venue,"segment":"CASH","groww_symbol":gs,
        "start_time":start.isoformat()+" 00:00:00","end_time":end.isoformat()+" 23:59:59","candle_interval":"1day"})
    rows=parse_daily(body,start,end)
    return {"status":"PROVIDER_REPORTED_PREVIEW","source":"GROWW","symbol":symbol,"isin":isin,"exchange":venue,
        "adjustment_status":"UNVERIFIED","rows":rows,"retrieved_at":datetime.now(timezone.utc).isoformat(),"qualified":False,
        "notice":"Provider-reported completed-date candidates; no corporate-action basis, calendar completeness, or independent verification asserted. Not imported into canonical history."}

def status():
    return {"provider":"GROWW","configured":bool(os.getenv("ATLAS_GROWW_ACCESS_TOKEN","").strip()),
        "quotes_authorized_venues":[x for x in ("NSE","BSE") if permitted(x,"EQUITY_QUOTES")],
        "daily_authorized_venues":[x for x in ("NSE","BSE") if permitted(x,"EQUITY_DAILY")],
        "master_available":bool(master()) if _flag("ATLAS_GROWW_QUOTES_AUTHORIZED") or _flag("ATLAS_GROWW_HISTORY_AUTHORIZED") else False,
        "fundamental_adapter_available":False,"live_feed_verified":False,"qualified":False,
        "notice":"Optional documented authenticated API only. Website endpoints and automatic paid activation are excluded."}
