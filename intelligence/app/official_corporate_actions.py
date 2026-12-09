"""Independent official NSE corporate action evidence; positive cautions only."""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo
import json,os,re,time
import httpx
from .entitlement_registry import within_source_grant
from .fund_local_evidence import unique

URL="https://www.nseindia.com/api/corporates-corporateActions"
IST=ZoneInfo("Asia/Kolkata")
MAX_BYTES=8_000_000
HISTORY=1101
INTERVAL=21600

def permitted():
    return (os.getenv("ATLAS_NSE_CORPORATE_ACTIONS_ENABLED","false").lower()=="true"
            and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"
            and within_source_grant("NSE_CORPORATE_ACTIONS"))

def isin_valid(v):
    if not isinstance(v,str) or not re.fullmatch(r"INE[A-Z0-9]{8}[0-9]",v):return False
    digits="".join(str(ord(c)-55) if c.isalpha() else c for c in v)
    return sum(sum(map(int,str(int(c)*(2 if i%2 else 1)))) for i,c in enumerate(reversed(digits)))%10==0

def parse(raw,start,end):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or not 0<=(end-start).days<=366:raise ValueError("ACTION_SCOPE")
    rows=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(rows,list) or len(rows)>50000:raise ValueError("ACTION_ROWS")
    out=set()
    for row in rows:
        if not isinstance(row,dict) or not {"isin","series","symbol","exDate","subject"}<=row.keys():raise ValueError("ACTION_SCHEMA")
        if row["series"]!="EQ":continue
        if not isin_valid(row["isin"]) or not isinstance(row["symbol"],str) or not re.fullmatch(r"[A-Z0-9._&-]{1,50}",row["symbol"]):raise ValueError("ACTION_IDENTITY")
        day=datetime.strptime(row["exDate"],"%d-%b-%Y").date()
        subject=row["subject"]
        if not start<=day<=end or not isinstance(subject,str) or not 1<=len(subject.strip())<=500:raise ValueError("ACTION_SCOPE")
        kinds=[k for k,p in (("DIVIDEND",r"\bdividend\b"),("BONUS",r"\bbonus\b"),("SPLIT",r"\b(?:split|sub[ -]?division)\b"),("RIGHTS",r"\brights?\b")) if re.search(p,subject,re.I)]
        for kind in kinds or ["OTHER"]:out.add((row["isin"],day.isoformat(),kind))
    return sorted(out)

def fetch(start,end):
    if not permitted():raise ValueError("ACTION_NOT_AUTHORIZED")
    deadline=time.monotonic()+25;body=bytearray()
    with httpx.Client(timeout=10,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",URL,params={"index":"equities","from_date":start.strftime("%d-%m-%Y"),"to_date":end.strftime("%d-%m-%Y")},
             headers={"Accept":"application/json","Accept-Encoding":"identity","User-Agent":"ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            if response.headers.get("Content-Encoding","identity").lower()!="identity":raise ValueError("ACTION_ENCODING")
            for chunk in response.iter_raw(chunk_size=65536):
                if time.monotonic()>deadline or len(body)+len(chunk)>MAX_BYTES:raise ValueError("ACTION_LIMIT")
                body.extend(chunk)
    return bytes(body)

def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_action_windows(
      start_day TEXT PRIMARY KEY,end_day TEXT NOT NULL,attempted REAL NOT NULL,due REAL NOT NULL,
      token TEXT,status TEXT NOT NULL,reason TEXT,sha256 TEXT,observations INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_action_observations(
      isin TEXT NOT NULL,event_date TEXT NOT NULL,action_type TEXT NOT NULL,source_hash TEXT NOT NULL,
      observed_at TEXT NOT NULL,PRIMARY KEY(isin,event_date,action_type,source_hash))""")

def windows(today):
    end=today-timedelta(days=1);first=end-timedelta(days=HISTORY)
    return [(date(year,1,1),min(date(year,12,31),end)) for year in range(first.year,end.year+1)]

def refresh(connect,instant,loader=fetch):
    if not permitted():return False
    stamp=instant.timestamp();today=instant.astimezone(IST).date()
    with closing(connect()) as db,db:
        table(db);db.execute("BEGIN IMMEDIATE")
        if db.execute("""SELECT 1 FROM official_action_windows WHERE attempted>? OR
           (status='RUNNING' AND due>?) OR (reason IN ('ACCESS_REJECTED','RATE_LIMITED','PUBLISHER_UNAVAILABLE') AND due>?) LIMIT 1""",
           (stamp-INTERVAL,stamp,stamp)).fetchone():return False
        prior={r[0]:r[1] for r in db.execute("SELECT start_day,due FROM official_action_windows")}
        due=[(a,b) for a,b in windows(today) if prior.get(a.isoformat(),0)<=stamp]
        if not due:return False
        # Unprocessed recent window first; then advance across older windows.
        a,b=min(due,key=lambda w:(prior.get(w[0].isoformat(),0),-w[0].toordinal()))
        token=uuid4().hex
        db.execute("""INSERT INTO official_action_windows(start_day,end_day,attempted,due,token,status)
           VALUES(?,?,?,?,?,'RUNNING') ON CONFLICT(start_day) DO UPDATE SET end_day=excluded.end_day,
           attempted=excluded.attempted,due=excluded.due,token=excluded.token,status='RUNNING',reason=NULL""",
           (a.isoformat(),b.isoformat(),stamp,stamp+300,token))
    reason=None;digest=None;events=[];delay=86400
    try:
        if not permitted():raise ValueError("ACTION_NOT_AUTHORIZED")
        raw=loader(a,b);events=parse(raw,a,b);digest=sha256(raw).hexdigest()
        delay=86400 if b.year==today.year else 30*86400
    except httpx.HTTPStatusError as error:
        code=error.response.status_code
        reason="ACCESS_REJECTED" if code in (401,403) else "RATE_LIMITED" if code==429 else "PUBLISHER_UNAVAILABLE" if code>=500 else "HTTP_REJECTED"
        hint=error.response.headers.get("Retry-After","")
        from email.utils import parsedate_to_datetime
        try:
            seconds=int(hint) if hint.isdecimal() else (parsedate_to_datetime(hint)-instant).total_seconds()
            delay=max(delay,seconds)
        except (ValueError,TypeError,OverflowError):pass
    except (httpx.HTTPError,OSError):reason="TRANSPORT_FAILED"
    except (ValueError,TypeError,KeyError,UnicodeError):reason="SCHEMA_OR_SCOPE_REJECTED"
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not permitted():reason="AUTHORIZATION_WITHDRAWN";digest=None
        changed=db.execute("""UPDATE official_action_windows SET status=?,reason=?,sha256=?,observations=?,due=?,token=NULL
          WHERE start_day=? AND token=? AND status='RUNNING'""",
          ("AVAILABLE" if digest and not reason else "UNAVAILABLE",reason,digest,len(events) if digest and not reason else 0,
           stamp+delay,a.isoformat(),token)).rowcount
        if changed!=1 or not digest or reason:return False
        db.executemany("INSERT OR IGNORE INTO official_action_observations VALUES(?,?,?,?,?)",
                       ((i,d,k,digest,instant.isoformat()) for i,d,k in events))
        db.execute("DELETE FROM official_action_observations WHERE event_date<?",((today-timedelta(days=HISTORY)).isoformat(),))
    return True

def events(connect,identities,instant):
    if not permitted():return {}
    wanted={i for i in identities if isin_valid(i)}
    if not wanted or len(wanted)>40000:return {}
    today=instant.astimezone(IST).date();found={}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='official_action_observations' AND type='table'").fetchone():return {}
        for i,d,k,h,s in db.execute("SELECT isin,event_date,action_type,source_hash,observed_at FROM official_action_observations WHERE event_date BETWEEN ? AND ?",
                                   ((today-timedelta(days=HISTORY)).isoformat(),today.isoformat())):
            if i not in wanted or k not in ("DIVIDEND","BONUS","SPLIT","RIGHTS","OTHER") or not re.fullmatch(r"[a-f0-9]{64}",h):continue
            try:
                observed=datetime.fromisoformat(s)
                if observed.tzinfo is None or observed>instant or date.fromisoformat(d)>observed.astimezone(IST).date():continue
            except (TypeError,ValueError):continue
            found.setdefault(i,set()).add((d,k))
    return {i:[{"date":d,"action_type":k} for d,k in sorted(rows)] for i,rows in found.items()}

def diagnostics(connect,instant):
    if not permitted():return {"status":"DISABLED_OR_NOT_AUTHORIZED","windows":[],"qualified":False}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='official_action_windows' AND type='table'").fetchone():
            return {"status":"AWAITING_EVIDENCE","windows":[],"qualified":False}
        rows=[dict(zip(("start","end","status","reason","observations"),row)) for row in db.execute(
            "SELECT start_day,end_day,status,reason,observations FROM official_action_windows ORDER BY start_day DESC LIMIT 6")]
    positive=sum(r["observations"] for r in rows if r["status"]=="AVAILABLE" and type(r["observations"]) is int and r["observations"]>0)
    return {"status":"OBSERVATIONS_AVAILABLE" if positive else "AWAITING_EVIDENCE",
            "positive_observations":positive,"windows":rows,"qualified":False,"notice":"Positive reported action observations only; absence is not clearance."}
