"""Bounded BSE action acquisition; missing ISIN resolved only against same-day official security records. Candidate live schema requires acceptance."""
from contextlib import closing
from datetime import date,datetime,timedelta
from calendar import monthrange
from fractions import Fraction
from hashlib import sha256
from zoneinfo import ZoneInfo
import json,os,re,sqlite3
import httpx
from .entitlement_registry import within_source_grant
from .replay_evidence import exact_isin
from . import capital_reconciliation

INDEX="https://api.bseindia.com/BseIndiaAPI/api/DefaultData/w"
IST=ZoneInfo("Asia/Kolkata")
MAX_BYTES=4_000_000
WINDOWS=36
INTERVAL=900

def permitted():
    return (os.getenv("ATLAS_BSE_CORPORATE_ACTIONS_ENABLED","false").lower()=="true"
            and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"
            and within_source_grant("BSE_CORPORATE_ACTIONS"))

def windows(today):
    end=today
    for i in range(WINDOWS):
        year=end.year;month=end.month
        first=date(year,month,1)
        yield first,end
        end=first-timedelta(days=1)

def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{2}-[A-Za-z]{3}-[0-9]{4}",value):
        raise ValueError("ACTION_DATE")
    return datetime.strptime(value,"%d-%b-%Y").date()

def classify(subject):
    from .nse_corporate_actions import classify as nse
    s=" ".join(subject.split())
    split=re.fullmatch(r"Stock Split From Rs\.?\s*([0-9]+(?:\.[0-9]+)?)/- to Rs\.?\s*([0-9]+(?:\.[0-9]+)?)/-",s,re.I)
    if split:
        try:
            ratio=Fraction(split[1])/Fraction(split[2])
            if Fraction(1,1000)<=ratio<=1000 and ratio!=1:return "SPLIT",str(ratio)
        except (ValueError,ZeroDivisionError):pass
    bonus=re.fullmatch(r"Bonus issue ([0-9]{1,6}):([0-9]{1,6})",s,re.I)
    if bonus and int(bonus[1])==int(bonus[2]) and int(bonus[1])>0:return "BONUS","2"
    return nse(s)

def parse(raw,first,last):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("ACTION_BYTES")
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)>12000:raise ValueError("ACTION_SCHEMA")
    found={}
    for row in rows:
        if not isinstance(row,dict) or not {"scrip_code","short_name","Ex_date","exdate","Purpose"}<=set(row):raise ValueError("ACTION_SCHEMA")
        code=row["scrip_code"];symbol=row["short_name"];subject=row["Purpose"]
        if type(code) is not int or not 100000<=code<=999999 or not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9.&_-]{1,40}",symbol) or not isinstance(subject,str) or not 0<len(subject)<=500:raise ValueError("ACTION_IDENTITY")
        d=datetime.strptime(row["Ex_date"],"%d %b %Y").date()
        if row["exdate"]!=d.strftime("%Y%m%d") or not first<=d<=last:raise ValueError("ACTION_WINDOW")
        kind,ratio=classify(subject)
        if kind is None:continue
        entry=found.setdefault((str(code),d.isoformat(),kind),{"symbols":set(),"ratios":set()})
        entry["symbols"].add(symbol)
        if ratio is not None:entry["ratios"].add(ratio)
    records=[]
    for (code,day,kind),entry in sorted(found.items()):
        if len(entry["symbols"])!=1:raise ValueError("ACTION_SYMBOL_CONFLICT")
        ratios=entry["ratios"]
        records.append((code,day,kind,{"symbol":next(iter(entry["symbols"])),
            **({"multiplier_conflict":True} if len(ratios)>1 else {"multiplier_exact":next(iter(ratios))} if ratios else {})}))
    return records

def download(first,last):
    from time import monotonic
    data=bytearray();deadline=monotonic()+40
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",INDEX,params={"ddlcategorys":"E","ddlindustrys":"","segment":"0","strSearch":"D",
                           "Fdate":first.strftime("%Y%m%d"),"TDate":last.strftime("%Y%m%d")},
                           headers={"User-Agent":"ATLAS-Research/2.0","Accept":"application/json"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>MAX_BYTES or monotonic()>deadline:raise ValueError("ACTION_BYTES")
    return bytes(data)

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS bse_corporate_action_windows(
        first_date TEXT PRIMARY KEY,last_date TEXT NOT NULL,attempted_at TEXT NOT NULL,next_due TEXT NOT NULL,status TEXT NOT NULL,
        source_sha256 TEXT, row_count INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS bse_corporate_action_events(
        scrip_code TEXT NOT NULL,event_date TEXT NOT NULL,kind TEXT NOT NULL,source_sha256 TEXT NOT NULL,
        observed_at TEXT NOT NULL,payload TEXT NOT NULL,
        PRIMARY KEY(scrip_code,event_date,kind,source_sha256))""")
    db.execute("""CREATE TABLE IF NOT EXISTS bse_corporate_action_cooldown(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),blocked_until TEXT NOT NULL)""")

def refresh(connect,instant,loader=download):
    if not permitted():return False
    today=instant.astimezone(IST).date();stamp=instant.isoformat()
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        block=db.execute("SELECT blocked_until FROM bse_corporate_action_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>stamp:return False
        if db.execute("SELECT 1 FROM bse_corporate_action_windows WHERE attempted_at>? OR (status='RUNNING' AND next_due>?) LIMIT 1",
                      ((instant-timedelta(seconds=INTERVAL)).isoformat(),stamp)).fetchone():return False
        due=None
        for first,last in windows(today):
            old=db.execute("SELECT last_date,next_due,status FROM bse_corporate_action_windows WHERE first_date=?",(first.isoformat(),)).fetchone()
            if not old or old[1]<=stamp or (old[0]<last.isoformat() and old[2]=="AVAILABLE"):
                due=(first,last);break
        if due is None:return True
        first,last=due
        db.execute("""INSERT INTO bse_corporate_action_windows VALUES(?,?,?,?,'RUNNING',NULL,NULL)
            ON CONFLICT(first_date) DO UPDATE SET last_date=excluded.last_date,attempted_at=excluded.attempted_at,
            next_due=excluded.next_due,status='RUNNING',source_sha256=NULL,row_count=NULL""",
            (first.isoformat(),last.isoformat(),stamp,(instant+timedelta(hours=1)).isoformat()))
    records=None;digest=None;blocked=None
    try:
        raw=loader(first,last);records=parse(raw,first,last);digest=sha256(raw).hexdigest()
    except (ValueError,TypeError,KeyError,AttributeError,OSError,httpx.HTTPError) as error:
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            blocked=instant+timedelta(hours=6)
            try:
                hint=error.response.headers.get("Retry-After","")
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:blocked=max(blocked,retry)
            except (ValueError,TypeError,OverflowError):pass
    with closing(connect()) as db,db:
        updated=db.execute("""UPDATE bse_corporate_action_windows SET status=?,source_sha256=?,row_count=?,next_due=?
            WHERE first_date=? AND attempted_at=? AND status='RUNNING'""",
            ("AVAILABLE" if records is not None else "UNAVAILABLE",digest,len(records) if records is not None else None,
             (instant+timedelta(days=1 if first.month==today.month and first.year==today.year else 7) if records is not None else instant+timedelta(hours=6)).isoformat(),
             first.isoformat(),stamp)).rowcount
        if updated and records is not None:
            db.executemany("INSERT OR IGNORE INTO bse_corporate_action_events VALUES(?,?,?,?,?,?)",
                ((i,d,k,digest,stamp,json.dumps(v,sort_keys=True)) for i,d,k,v in records))
            floor=(today-timedelta(days=1100)).isoformat()
            db.execute("DELETE FROM bse_corporate_action_events WHERE event_date<?",(floor,))
            db.execute("DELETE FROM bse_corporate_action_windows WHERE last_date<?",(floor,))
        if blocked:
            db.execute("""INSERT INTO bse_corporate_action_cooldown VALUES(1,?) ON CONFLICT(singleton)
                DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(blocked.isoformat(),))
    return updated==1 and records is not None

def current(connect,identities,instant):
    from . import official_equity_history as history
    if not permitted() or not history.permitted("BSE"):return {}
    wanted={i for i in identities if exact_isin(i)}
    if not wanted or len(wanted)>40000:return {}
    today=instant.astimezone(IST).date();found={}
    try:
        with closing(connect()) as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"bse_corporate_action_events","official_bse_daily_identity","official_daily_receipts"}<=tables:return {}
            for d,k,h,observed,raw,isin,symbol in db.execute("""
                SELECT a.event_date,a.kind,a.source_sha256,a.observed_at,a.payload,i.isin,i.symbol
                FROM bse_corporate_action_events a JOIN official_bse_daily_identity i
                ON i.day=a.event_date AND i.scrip_code=a.scrip_code
                JOIN official_daily_receipts r ON r.exchange='BSE' AND r.day=i.day AND r.digest=i.digest
                WHERE a.event_date BETWEEN ? AND ? AND a.observed_at<=? AND r.status='AVAILABLE' AND r.attempted_at<=?
                """,((today-timedelta(days=1100)).isoformat(),today.isoformat(),instant.isoformat(),instant.isoformat())):
                if isin not in wanted or k not in capital_reconciliation.KINDS or not capital_reconciliation.digest(h):continue
                try:
                    stamp=datetime.fromisoformat(observed);event=json.loads(raw)
                    if stamp.tzinfo is None or stamp>instant or date.fromisoformat(d)>stamp.astimezone(IST).date() or event.get("symbol")!=symbol:continue
                    found.setdefault(isin,[]).append({"date":d,"action_type":k,**{key:event[key] for key in ("multiplier_exact","multiplier_conflict") if key in event}})
                except (ValueError,TypeError,KeyError,AttributeError):continue
    except (sqlite3.Error,OSError):return {}
    return {i:capital_reconciliation.merge_events(rows,[],today) for i,rows in found.items()}

def diagnostics(connect,instant):
    out={"status":"DISABLED_OR_NOT_AUTHORIZED","available_windows":0,"failed_windows":0,
         "observed_events":0,"publisher_cooldown_active":False,"action_completeness_verified":False}
    if not permitted():return out
    out["status"]="AWAITING_SOURCE"
    try:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bse_corporate_action_windows'").fetchone():return out
            rows=dict(db.execute("SELECT status,count(*) FROM bse_corporate_action_windows WHERE attempted_at<=? GROUP BY status",(instant.isoformat(),)))
            events=db.execute("""SELECT count(*) FROM (SELECT DISTINCT scrip_code,event_date,kind FROM bse_corporate_action_events
                WHERE observed_at<=? AND event_date<=?)""",(instant.isoformat(),instant.astimezone(IST).date().isoformat())).fetchone()[0]
            blocked=db.execute("SELECT blocked_until FROM bse_corporate_action_cooldown WHERE singleton=1").fetchone()
        out.update(status="POSITIVE_EVENTS_OBSERVED" if events else "AWAITING_POSITIVE_EVENTS",
                   available_windows=rows.get("AVAILABLE",0),failed_windows=rows.get("UNAVAILABLE",0),
                   observed_events=events,publisher_cooldown_active=bool(blocked and blocked[0]>instant.isoformat()))
        # A directory observation without exact dated identity remains
        # unresolved, not clearance or a false matched-coverage count.
        from . import official_equity_history
        out["identity_binding_status"]="AWAITING_AUTHORIZED_DATED_IDENTITY"
        if official_equity_history.permitted("BSE"):
            with closing(connect()) as db:
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if {"official_bse_daily_identity","official_daily_receipts"}<=tables:
                    matched=db.execute("""SELECT count(*) FROM (
                        SELECT DISTINCT a.scrip_code,a.event_date,a.kind FROM bse_corporate_action_events a
                        JOIN official_bse_daily_identity i ON i.day=a.event_date AND i.scrip_code=a.scrip_code
                        JOIN official_daily_receipts r ON r.exchange='BSE' AND r.day=i.day AND r.digest=i.digest
                        WHERE a.observed_at<=? AND a.event_date<=? AND r.attempted_at<=? AND r.status='AVAILABLE'
                        AND json_extract(a.payload,'$.symbol')=i.symbol)""",
                        (instant.isoformat(),instant.astimezone(IST).date().isoformat(),instant.isoformat())).fetchone()[0]
                    out.update(identity_binding_status="DATED_IDENTITY_OBSERVATIONS",matched_events=matched,
                               unresolved_events=max(0,events-matched))
    except (sqlite3.Error,OSError,ValueError,TypeError):out["status"]="UNAVAILABLE"
    return out
