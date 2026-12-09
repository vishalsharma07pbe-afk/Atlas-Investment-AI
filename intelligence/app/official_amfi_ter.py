"""Opt-in AMFI website TER collector; exact operator-authenticated crosswalk.
The website JSON contract is independently documented, not a supported public API
or live verified entitlement. Fail closed on schema/access changes. Never join names.
"""
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from hashlib import sha256
from itertools import chain
from pathlib import Path
from zoneinfo import ZoneInfo
import json, os, re, sqlite3, stat, time
import httpx
from . import nav_catalog, fund_local_evidence as local, official_amfi_ssd as ssd

URL="https://www.amfiindia.com/api/populate-te-rdata-revised"
PATH=local.PATH.with_name("amfi-ter-crosswalk.json")
VERSION="AMFI-TER-WEBSITE-1"
IST=ZoneInfo("Asia/Kolkata")
INTERVAL=900
MAX_BYTES=8_000_000
PAGE_SIZE=10000
MAX_PAGES=120
MAX_COLLECTION_ROWS=60000
MAX_COLLECTION_BYTES=32_000_000
COLLECTION_TTL=36*3600
MAX_REUSABLE_BYTES=2*MAX_COLLECTION_BYTES
FIELDS=dict(base_expense_percent="D_BER",brokerage_percent="D_BrokerageCost",
    transaction_percent="D_TransactionCost",statutory_levies_percent="D_StatutoryLevies",ter_percent="D_TER")
NOTICE="AMFI website response with operator-authorized identity crosswalk (manual or exact publisher scheme summary extraction); not independently authenticated identity or qualified ranking evidence."

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("AMFI_TER") and os.getenv("ATLAS_MF_AMFI_TER_AUTO_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def crosswalk(today,path=PATH):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=500000:raise ValueError("CROSSWALK_SIZE")
        raw=f.read(500001);after=os.fstat(f.fileno())
        if len(raw)!=before.st_size or before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("CROSSWALK_CHANGED")
    data=json.loads(raw,object_pairs_hook=local.unique)
    rows=data["schemes"]
    if data.get("schema")!=VERSION or data.get("authorization_attested") is not True or not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError("CROSSWALK_SCHEMA")
    by={};codes=set();isins=set()
    for row in rows:
        amc=row["amc_id"];nsdl=row["nsdl_scheme_code"];code=row["scheme_code"];isin=row["isin_growth"]
        if (type(amc) is not int or not 1<=amc<=10000 or not isinstance(nsdl,str) or not re.fullmatch(r"[A-Za-z0-9/_.-]{1,120}",nsdl)
            or type(code) is not int or not 1<=code<=999999999 or not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)
            or row.get("plan")!="DIRECT" or row.get("option")!="GROWTH"
            or not 0<=(today-local.day(row["verified_date"])).days<=90
            or (amc,nsdl) in by or code in codes or isin in isins):raise ValueError("CROSSWALK_IDENTITY")
        by[amc,nsdl]={"scheme_code":code,"isin_growth":isin,"plan":"DIRECT","option":"GROWTH"}
        codes.add(code);isins.add(isin)
    return by,sha256(raw).hexdigest()

def mapping_digest(digest,amc,code):
    # Manual crosswalks retain their original whole-file digest.
    return digest.get((amc,code)) if isinstance(digest,dict) else digest


class PaginationIncomplete(ValueError):
    def __init__(self,rows,meta):
        super().__init__("RESPONSE_INCOMPLETE")
        meta=meta if isinstance(meta,dict) else {}
        self.shape={key:meta[key] for key in ("page","pageSize","pageCount","total")
                    if type(meta.get(key)) is int and 0<=meta[key]<=1_000_000}
        if isinstance(rows,list):self.shape["returned_rows"]=len(rows)


@dataclass(frozen=True)
class ResponsePage:
    number: int
    count: int
    size: int | None
    total: int
    rows: list
    source_hash: str

    @property
    def scope(self):
        return self.count,self.size,self.total

    def diagnostics(self):
        shape={"page":self.number,"pageCount":self.count,"total":self.total,"returned_rows":len(self.rows)}
        if self.size is not None:shape["pageSize"]=self.size
        return shape


def _page(raw,requested):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("RESPONSE_SIZE")
    obj=json.loads(raw,object_pairs_hook=local.unique,parse_constant=lambda x: (_ for _ in ()).throw(ValueError("NONFINITE")))
    if not isinstance(obj,dict) or not {"data","meta"}<=obj.keys():raise ValueError("RESPONSE_ENVELOPE")
    rows=obj["data"];meta=obj["meta"]
    if (not isinstance(rows,list) or not isinstance(meta,dict)
        or any(type(meta.get(k)) is not int for k in ("total","page","pageCount")) or meta["page"]!=requested):
        raise PaginationIncomplete(rows,meta)
    total,count,size=meta["total"],meta["pageCount"],meta.get("pageSize")
    if size is not None and (type(size) is not int or not 1<=size<=PAGE_SIZE):raise PaginationIncomplete(rows,meta)
    if count in (0,1):
        if (requested!=1 or total!=len(rows) or total>PAGE_SIZE or size is not None and total>size
                or count==0 and rows):raise PaginationIncomplete(rows,meta)
    elif (size is None or not 2<=count<=MAX_PAGES or not 1<=requested<=count or not size<total<=MAX_COLLECTION_ROWS
            or count!=(total+size-1)//size or len(rows)!=min(size,total-(requested-1)*size)):
        raise PaginationIncomplete(rows,meta)
    return ResponsePage(requested,count,size,total,rows,sha256(raw).hexdigest())


def _items(pages,amc,month,today,mapping,*,rejected=None):
    """Optional scheme isolation never relaxes whole-response scope checks.
    Every bad mapped row withholds its entire scheme. Strict parse remains
    all-or-nothing; only the complete scheduled collection opts into isolation.
    """
    out={};seen=set();row_hashes=set()
    receipt=pages[0].source_hash if len(pages)==1 else sha256("|".join(p.source_hash for p in pages).encode()).hexdigest()
    for row in chain.from_iterable(page.rows for page in pages):
        if not isinstance(row,dict) or row.get("MF_ID") not in (amc,str(amc)) or row.get("Month")!=month:raise ValueError("RESPONSE_SCOPE")
        nsdl=row.get("NSDLSchemeCode")
        if not isinstance(nsdl,str):raise ValueError("RESPONSE_IDENTITY")
        if len(pages)>1:
            marker=sha256(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).digest()
            if marker in row_hashes:raise ValueError("RESPONSE_OVERLAPPING_PAGES")
            row_hashes.add(marker)
        key=(amc,nsdl)
        if key not in mapping:continue
        code=str(mapping[key]["scheme_code"])
        try:
            if row.get("SchemeType_Desc")!="Open Ended":raise ValueError("RESPONSE_SCHEME_TYPE")
            stamp=row["TER_Date"]
            if not isinstance(stamp,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00(?:\.\d{1,6})?Z",stamp):raise ValueError("RESPONSE_DATE")
            day=local.day(stamp[:10])
            if day.strftime("%m-%Y")!=month or day>today:raise ValueError("RESPONSE_DATE")
            if (key,day) in seen:raise ValueError("DUPLICATE_RESPONSE_DATE")
            seen.add((key,day))
            vals={}
            for k,field in FIELDS.items():
                v=row[field]
                if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,6})?",v):raise ValueError("RESPONSE_COST")
                n=Decimal(v)
                if not 0<=n<=100:raise ValueError("RESPONSE_COST")
                vals[k]=n
            if abs(sum(vals[k] for k in FIELDS if k!="ter_percent")-vals["ter_percent"])>Decimal("0.0002"):raise ValueError("RESPONSE_COST_MISMATCH")
            if (today-day).days<=7 and (code not in out or out[code]["ter_date"]<day.isoformat()):
                out[code]={**mapping[key],"ter_date":day.isoformat(),**{k:float(v) for k,v in vals.items()},
                    "source":"AMFI_WEBSITE_OPERATOR_CROSSWALK","source_sha256":receipt}
                if len(pages)>1:out[code]["source_page_count"]=len(pages)
        except (ValueError,KeyError,TypeError,InvalidOperation,OverflowError) as error:
            if rejected is None:raise
            rejected[code]=failure_reason(error)
    if rejected is not None:
        for code in rejected:out.pop(code,None)
    return out


def parse(raw,amc,month,today,mapping):
    page=_page(raw,1)
    if page.count>1:raise PaginationIncomplete(page.rows,page.diagnostics())
    return _items([page],amc,month,today,mapping)


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_cache(
        scheme_code TEXT PRIMARY KEY,amc_id INTEGER NOT NULL,mapping_hash TEXT NOT NULL,
        collected_at TEXT NOT NULL,payload TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_attempt(
        amc_id INTEGER PRIMARY KEY,attempted_at REAL NOT NULL,next_due REAL NOT NULL,status TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_cooldown(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),until REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_rotation(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_diagnostics(
      amc_id INTEGER PRIMARY KEY,attempted_at REAL NOT NULL,reason TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_request_scope(
      amc_id INTEGER PRIMARY KEY,attempted_at REAL NOT NULL,month TEXT NOT NULL,pagination_shape TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_pages(
      amc_id INTEGER NOT NULL,month TEXT NOT NULL,page INTEGER NOT NULL,captured_at REAL NOT NULL,raw BLOB NOT NULL,
      PRIMARY KEY(amc_id,month,page))""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_scheme_rejections(
      amc_id INTEGER NOT NULL,scheme_code TEXT NOT NULL,mapping_hash TEXT NOT NULL,
      observed_at REAL NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(amc_id,scheme_code))""")
    # Complete responses may be reused only for the same short collection
    # window. Partial pages never enter this table.
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_completed_pages(
      amc_id INTEGER NOT NULL,month TEXT NOT NULL,page INTEGER NOT NULL,
      first_at REAL NOT NULL,completed_at REAL NOT NULL,mapping_fingerprint TEXT NOT NULL,
      source_hash TEXT NOT NULL,raw BLOB NOT NULL,PRIMARY KEY(amc_id,month,page))""")


TER_CONTRACT_FAILURES = {
    "RESPONSE_SIZE":"RESPONSE_SIZE_INVALID","RESPONSE_ENVELOPE":"RESPONSE_ENVELOPE_INVALID",
    "RESPONSE_INCOMPLETE":"RESPONSE_PAGINATION_INCOMPLETE","RESPONSE_SCOPE":"RESPONSE_AMC_OR_MONTH_MISMATCH",
    "RESPONSE_IDENTITY":"RESPONSE_SCHEME_IDENTITY_INVALID","RESPONSE_SCHEME_TYPE":"RESPONSE_SCHEME_TYPE_MISMATCH",
    "RESPONSE_DATE":"RESPONSE_DATE_INVALID","DUPLICATE_RESPONSE_DATE":"RESPONSE_DATE_DUPLICATE",
    "RESPONSE_COST":"RESPONSE_COST_INVALID","RESPONSE_COST_MISMATCH":"RESPONSE_COST_COMPONENT_MISMATCH",
    "RESPONSE_OVERLAPPING_PAGES":"RESPONSE_PAGINATION_OVERLAP",
}
TER_FAILURES = frozenset(("ACCESS_DENIED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED",
                          "TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","RESPONSE_SCHEMA_OR_SCOPE_INVALID",
                          "RESPONSE_NOT_JSON","RESPONSE_REQUIRED_FIELD_MISSING",*TER_CONTRACT_FAILURES.values()))


def failure_reason(error):
    if isinstance(error, httpx.HTTPStatusError):
        return {401:"ACCESS_DENIED",403:"ACCESS_DENIED",429:"RATE_LIMITED",503:"PUBLISHER_UNAVAILABLE"}.get(
            error.response.status_code,"HTTP_REJECTED")
    if isinstance(error, httpx.TimeoutException):
        return "TRANSPORT_TIMEOUT"
    if isinstance(error, (httpx.HTTPError,OSError)):
        return "TRANSPORT_UNAVAILABLE"
    if isinstance(error,(json.JSONDecodeError,UnicodeError)):
        return "RESPONSE_NOT_JSON"
    if isinstance(error,KeyError):
        return "RESPONSE_REQUIRED_FIELD_MISSING"
    if isinstance(error,ValueError):
        return TER_CONTRACT_FAILURES.get(str(error),"RESPONSE_SCHEMA_OR_SCOPE_INVALID")
    return "RESPONSE_SCHEMA_OR_SCOPE_INVALID"


def _download(amc,month,page=1):
    deadline=time.monotonic()+30;raw=bytearray()
    with httpx.Client(timeout=12,follow_redirects=False,trust_env=False,headers={"Accept":"application/json","User-Agent":"ATLAS-Research/1.0"}) as client:
        with client.stream("GET",URL,params={"MF_ID":amc,"Month":month,"strCat":"-1","strType":1,"page":page,"pageSize":PAGE_SIZE}) as response:
            response.raise_for_status()
            for part in response.iter_bytes():
                if time.monotonic()>deadline:raise httpx.ReadTimeout("AMFI TER response exceeded time limit")
                if len(raw)+len(part)>MAX_BYTES:raise ValueError("RESPONSE_SIZE")
                raw.extend(part)
    return bytes(raw)


def _staged_pages(db,amc,month,stamp):
    db.execute("""DELETE FROM official_amfi_ter_pages WHERE (amc_id,month) IN
        (SELECT amc_id,month FROM official_amfi_ter_pages WHERE captured_at<? OR captured_at>?)""",
        (stamp-COLLECTION_TTL,stamp))
    rows=db.execute("""SELECT page,length(raw) AS size FROM official_amfi_ter_pages
        WHERE amc_id=? AND month=? ORDER BY page""",(amc,month)).fetchall()
    if not rows:return []
    if ([r["page"] for r in rows]!=list(range(1,len(rows)+1)) or len(rows)>=MAX_PAGES
            or any(not 0<r["size"]<=MAX_BYTES for r in rows)
            or sum(r["size"] for r in rows)>MAX_COLLECTION_BYTES):
        db.execute("DELETE FROM official_amfi_ter_pages WHERE amc_id=? AND month=?",(amc,month))
        return []
    saved=db.execute("SELECT raw FROM official_amfi_ter_pages WHERE amc_id=? AND month=? ORDER BY page",(amc,month))
    return [row["raw"] for row in saved]


def _mapping_fingerprint(mapping,digest,amc):
    members=sorted((nsdl,identity["scheme_code"],identity["isin_growth"],
                    mapping_digest(digest,amc,str(identity["scheme_code"])))
                   for (a,nsdl),identity in mapping.items() if a==amc)
    return sha256(json.dumps(members,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _prune_complete(db,stamp,amcs):
    db.execute("""DELETE FROM official_amfi_ter_completed_pages
        WHERE (amc_id,month) IN (SELECT amc_id,month FROM official_amfi_ter_completed_pages
        WHERE first_at<? OR completed_at>? OR first_at>completed_at)""",
        (stamp-COLLECTION_TTL,stamp))
    total=0
    for row in db.execute("""SELECT amc_id,month,sum(length(raw)) AS bytes
        FROM official_amfi_ter_completed_pages GROUP BY amc_id,month
        ORDER BY max(completed_at) DESC,amc_id,month""").fetchall():
        if row["amc_id"] not in amcs or total+row["bytes"]>MAX_REUSABLE_BYTES:
            db.execute("DELETE FROM official_amfi_ter_completed_pages WHERE amc_id=? AND month=?",
                       (row["amc_id"],row["month"]))
        else:total+=row["bytes"]


def _save_complete(db,amc,month,stamp,raw_pages,mapping,digest):
    first=db.execute("SELECT min(captured_at) FROM official_amfi_ter_pages WHERE amc_id=? AND month=?",
                     (amc,month)).fetchone()[0]
    first=stamp if first is None else first
    db.execute("DELETE FROM official_amfi_ter_completed_pages WHERE amc_id=? AND month=?",(amc,month))
    if not stamp-COLLECTION_TTL<=first<=stamp:return
    fingerprint=_mapping_fingerprint(mapping,digest,amc)
    db.executemany("INSERT INTO official_amfi_ter_completed_pages VALUES(?,?,?,?,?,?,?,?)",
        ((amc,month,i,first,stamp,fingerprint,sha256(raw).hexdigest(),raw) for i,raw in enumerate(raw_pages,1)))
    _prune_complete(db,stamp,{a for a,_ in mapping})


def _record_rejections(db,amc,rejected,digest,stamp):
    """Do not let older receipts or adjacent-month fallback revive a bad scheme."""
    for code,reason in rejected.items():
        pin=mapping_digest(digest,amc,code)
        if not pin:continue
        db.execute("""INSERT INTO official_amfi_ter_scheme_rejections VALUES(?,?,?,?,?)
          ON CONFLICT(amc_id,scheme_code) DO UPDATE SET mapping_hash=excluded.mapping_hash,
            observed_at=excluded.observed_at,reason=excluded.reason
          WHERE excluded.observed_at>=official_amfi_ter_scheme_rejections.observed_at""",
          (amc,code,pin,stamp,reason))
        old=db.execute("SELECT collected_at FROM official_amfi_ter_cache WHERE scheme_code=? AND amc_id=?",(code,amc)).fetchone()
        if old:
            try:older=datetime.fromisoformat(old[0]).timestamp()<=stamp
            except (ValueError,TypeError,OverflowError):older=True
            if older:db.execute("DELETE FROM official_amfi_ter_cache WHERE scheme_code=? AND amc_id=?",(code,amc))

def _rejected_at_or_after(db,amc,code,stamp):
    row=db.execute("SELECT observed_at FROM official_amfi_ter_scheme_rejections WHERE amc_id=? AND scheme_code=?",(amc,code)).fetchone()
    return bool(row and row[0]>=stamp)

def _reuse_complete(db,instant,mapping,digest):
    """Reparse complete, still-authorized publisher receipts after mapping expansion.

    Do not redownload, redate, infer scheme identity, resurrect superseded
    snapshots, or change publisher pacing/attempt status.
    """
    today=instant.astimezone(IST).date();stamp=instant.timestamp()
    amcs={a for a,_ in mapping}
    _prune_complete(db,stamp,amcs)
    changed=0
    for group in db.execute("""SELECT amc_id,month,min(first_at) AS first_at,
        max(completed_at) AS completed_at,min(mapping_fingerprint) AS fingerprint,
        count(*) AS count,sum(length(raw)) AS bytes
        FROM official_amfi_ter_completed_pages GROUP BY amc_id,month
        ORDER BY completed_at DESC,amc_id,month""").fetchall():
        amc=group["amc_id"];month=group["month"]
        fingerprint=_mapping_fingerprint(mapping,digest,amc)
        if fingerprint==group["fingerprint"]:continue
        try:
            if not 1<=group["count"]<=MAX_PAGES or not 0<group["bytes"]<=MAX_COLLECTION_BYTES:
                raise ValueError("RESPONSE_SIZE")
            rows=db.execute("""SELECT page,first_at,completed_at,source_hash,raw FROM official_amfi_ter_completed_pages
                WHERE amc_id=? AND month=? ORDER BY page""",(amc,month)).fetchall()
            if (any(r["page"]!=i or r["first_at"]!=group["first_at"]
                    or r["completed_at"]!=group["completed_at"]
                    or r["source_hash"]!=sha256(r["raw"]).hexdigest() for i,r in enumerate(rows,1))):
                raise ValueError("RESPONSE_INCOMPLETE")
            pages=[_page(r["raw"],i) for i,r in enumerate(rows,1)]
            if len(pages)!=max(1,pages[0].count) or any(p.scope!=pages[0].scope for p in pages):
                raise ValueError("RESPONSE_INCOMPLETE")
            rejected={}
            items=_items(pages,amc,month,today,mapping,rejected=rejected)
            _record_rejections(db,amc,rejected,digest,group["completed_at"])
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,InvalidOperation):
            # A previously unmapped malformed row is not newly verified.
            items={}
        for code,value in items.items():
            if _rejected_at_or_after(db,amc,code,group["completed_at"]):continue
            pin=mapping_digest(digest,amc,code)
            old=db.execute("SELECT * FROM official_amfi_ter_cache WHERE scheme_code=?",(code,)).fetchone()
            if old:
                try:
                    prior=json.loads(old["payload"])
                    prior_stamp=datetime.fromisoformat(old["collected_at"]).timestamp()
                    if old["amc_id"]==amc and old["mapping_hash"]==pin and (
                            prior["ter_date"]>value["ter_date"] or
                            prior["ter_date"]==value["ter_date"] and prior_stamp>=group["completed_at"]):
                        continue
                except (ValueError,TypeError,KeyError,AttributeError):pass
            original=datetime.fromtimestamp(group["completed_at"],timezone.utc).isoformat()
            db.execute("INSERT OR REPLACE INTO official_amfi_ter_cache VALUES(?,?,?,?,?)",
                       (code,amc,pin,original,json.dumps(value,allow_nan=False)))
            changed+=1
        db.execute("UPDATE official_amfi_ter_completed_pages SET mapping_fingerprint=? WHERE amc_id=? AND month=?",
                   (fingerprint,amc,month))
    return changed


def refresh(instant=None,loader=_download,path=PATH,*,preferred_codes=()):
    if not permitted():return 0
    instant=instant or datetime.now(timezone.utc);today=instant.astimezone(IST).date()
    try: mapping,digest=crosswalk(today,path)
    except FileNotFoundError:
        try:
            try:sources=ssd.sources(path.with_name("amfi-ssd-sources.json"))
            except FileNotFoundError:
                if not ssd.automatic_permitted():return 0
                ssd.refresh_identities(instant)
                if ssd.refresh_directory(instant):return 0
                sources,expected=ssd.reusable_sources(instant)
                if ssd.refresh_one(sources,instant,expected=expected,preferred_codes=preferred_codes):return 0
                mapping,digest=ssd.mapping(sources,instant,expected=expected)
            else:
                if ssd.refresh_one(sources,instant):return 0
                mapping,digest=ssd.mapping(sources,instant)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):return 0
        if not mapping:return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return 0
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        reused=_reuse_complete(db,instant,mapping,digest)
        if reused:return reused
        block=db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>ts:return 0
        attempts={r["amc_id"]:r for r in db.execute("SELECT * FROM official_amfi_ter_attempt")}
        # A single AMC per scheduler pass; never retry before lease/cooldown.
        ids=sorted({k[0] for k in mapping},key=lambda a:(attempts[a]["attempted_at"] if a in attempts else 0,a))
        due=[a for a in ids if a not in attempts or attempts[a]["next_due"]<=ts]
        if not due:return 0
        # Prefer current exact watches only among authorized mapped AMCs.
        # Two preferred turns at most before an older broad turn; persist the
        # rotation with the claim so restart cannot starve the broad queue.
        preferred={str(code) for code in preferred_codes if re.fullmatch(r"[1-9][0-9]{5,8}",str(code))}
        preferred_amcs={a for (a,_),identity in mapping.items() if str(identity["scheme_code"]) in preferred}
        priority=[a for a in due if a in preferred_amcs]
        broad=[a for a in due if a not in preferred_amcs]
        row=db.execute("SELECT priority_streak FROM official_amfi_ter_rotation WHERE singleton=1").fetchone()
        streak=row[0] if row else 0
        amc=(priority if priority and (not broad or streak<2) else broad)[0]
        db.execute("INSERT OR REPLACE INTO official_amfi_ter_rotation VALUES(1,?)",
                   (min(2,streak+1) if amc in preferred_amcs else 0,))
        month=today.strftime("%m-%Y")
        # During the first week, alternate to the prior period after a
        # complete response without current matches. Use the actual previous
        # outcome, not calendar-day parity (a delayed scheduler can miss it).
        # Never increase the existing AMC/day or global request budget.
        if today.day<=7 and amc in attempts:
            last=attempts[amc]
            prior=(today.replace(day=1)-timedelta(days=1)).strftime("%m-%Y")
            scope=db.execute("SELECT month FROM official_amfi_ter_request_scope WHERE amc_id=? AND attempted_at=?",
                             (amc,last["attempted_at"])).fetchone()
            if last["status"]=="NO_CURRENT_MATCHES" and (scope is None or scope[0]==month):month=prior
            elif last["status"] in ("COLLECTING","RUNNING","UNAVAILABLE") and scope and scope[0]==prior:month=prior
        saved=_staged_pages(db,amc,month,ts)
        requested=len(saved)+1
        db.execute("""INSERT INTO official_amfi_ter_attempt VALUES(?,?,?,'RUNNING')
          ON CONFLICT(amc_id) DO UPDATE SET attempted_at=excluded.attempted_at,next_due=excluded.next_due,status='RUNNING'""",(amc,ts,ts+1800))
        db.execute("INSERT OR REPLACE INTO official_amfi_ter_request_scope VALUES(?,?,?,NULL)",(amc,ts,month))
        db.execute("""INSERT INTO official_amfi_ter_cooldown VALUES(1,?)
          ON CONFLICT(singleton) DO UPDATE SET until=MAX(until,excluded.until)""",(ts+INTERVAL,))
    reason = None
    pagination_shape = None
    retain_pages=True
    scope_drift=False
    rejected={}
    try:
        pages=[_page(raw,num) for num,raw in enumerate(saved,1)]
        raw=loader(amc,month) if requested==1 else loader(amc,month,requested)
        page=_page(raw,requested)
        if pages and any(prior.scope!=page.scope for prior in pages):
            # Two individually valid responses disagree on the mutable AMC
            # monthly snapshot. Discard this AMC's pages, but do not impose
            # a publisher-wide outage on unrelated AMCs.
            scope_drift=True
            raise PaginationIncomplete(page.rows,page.diagnostics())
        if len(raw)+sum(map(len,saved))>MAX_COLLECTION_BYTES:
            raise PaginationIncomplete(page.rows,page.diagnostics())
        pages.append(page)
        items=_items(pages,amc,month,today,mapping,rejected=rejected)
        if page.count>1:pagination_shape=page.diagnostics()
        if requested<page.count:
            status="COLLECTING";items={};delay=INTERVAL
        else:
            status="AVAILABLE" if items else ("NO_CURRENT_MATCHES" if month==today.strftime("%m-%Y") else "NO_PRIOR_MATCHES")
            delay=86400
        block=0
    except (OSError,httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,InvalidOperation,OverflowError) as error:
        items={};status="UNAVAILABLE";delay=21600;block=0 if scope_drift else ts+delay
        # The existing global INTERVAL lease is retained even on drift.
        # Only this AMC receives the six-hour retry delay. All access,
        # transport and malformed-page failures keep the original cooldown.
        reason = failure_reason(error)
        retain_pages=isinstance(error,(OSError,httpx.HTTPError))
        if isinstance(error,PaginationIncomplete):pagination_shape=error.shape
        if isinstance(error,httpx.HTTPStatusError):
            hint=error.response.headers.get("Retry-After","")
            try:
                dt=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if dt.tzinfo is not None:block=max(block,dt.timestamp())
            except (TypeError,ValueError,OverflowError):pass
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db)
        updated=db.execute("UPDATE official_amfi_ter_attempt SET status=?,next_due=? WHERE amc_id=? AND attempted_at=? AND status='RUNNING'",
            (status,ts+delay,amc,ts)).rowcount
        if updated:
            db.execute("INSERT OR REPLACE INTO official_amfi_ter_diagnostics VALUES(?,?,?)",
                       (amc, ts, reason or status))
            if pagination_shape is not None:
                db.execute("UPDATE official_amfi_ter_request_scope SET pagination_shape=? WHERE amc_id=? AND attempted_at=?",
                           (json.dumps(pagination_shape,allow_nan=False),amc,ts))
            if status=="COLLECTING":
                db.execute("INSERT INTO official_amfi_ter_pages VALUES(?,?,?,?,?)",(amc,month,requested,ts,raw))
            elif status!="UNAVAILABLE" or not retain_pages:
                if status in ("AVAILABLE","NO_CURRENT_MATCHES","NO_PRIOR_MATCHES"):
                    _record_rejections(db,amc,rejected,digest,ts)
                    _save_complete(db,amc,month,ts,[*saved,raw],mapping,digest)
                db.execute("DELETE FROM official_amfi_ter_pages WHERE amc_id=? AND month=?",(amc,month))
            # New successful snapshot replaces this AMC; a failed attempt
            # does not redate or destroy the last successful evidence.
            if status in ("AVAILABLE","NO_CURRENT_MATCHES","NO_PRIOR_MATCHES"):
                # A successful response supersedes its own monthly scope,
                # not still-current observations from an adjacent month.
                # A prior-month fallback must never overwrite a newer date.
                for row in db.execute("SELECT * FROM official_amfi_ter_cache WHERE amc_id=?",(amc,)).fetchall():
                    code=row["scheme_code"]
                    try:
                        old=json.loads(row["payload"])
                        day=local.day(old["ter_date"])
                        keep=(row["mapping_hash"]==mapping_digest(digest,amc,code) and 0<=(today-day).days<=7
                            and day.strftime("%m-%Y")!=month)
                    except (ValueError,TypeError,KeyError,AttributeError):
                        keep=False
                    if not keep:
                        db.execute("DELETE FROM official_amfi_ter_cache WHERE scheme_code=?",(code,))
                    elif code in items and day.isoformat()>=items[code]["ter_date"]:
                        del items[code]
                db.executemany("INSERT OR REPLACE INTO official_amfi_ter_cache VALUES(?,?,?,?,?)",
                    [(c,amc,mapping_digest(digest,amc,c),instant.isoformat(),json.dumps(v,allow_nan=False)) for c,v in items.items()
                     if not _rejected_at_or_after(db,amc,c,ts)])
                db.execute("DELETE FROM official_amfi_ter_scheme_rejections WHERE observed_at<?",(ts-30*86400,))
            if block:
                db.execute("UPDATE official_amfi_ter_cooldown SET until=MAX(until,?) WHERE singleton=1",(block,))
    return len(items) if updated else 0

def read(today,path=PATH,*,preferred_codes=None):
    out={"status":"DISABLED_OR_NOT_AUTHORIZED","items":{},"notice":NOTICE,
         "crosswalk_status":"NOT_ENABLED","mapped_scheme_count":0,"attempt_counts":{},"failure_counts":{},
         "pagination_diagnostics":[],"publisher_cooldown_active":False,"scheme_rejection_counts":{}}
    targets={str(code) for code in (preferred_codes or ()) if re.fullmatch(r"[1-9][0-9]{5,8}",str(code))}
    if preferred_codes is not None:
        out["watch_coverage"]={"target_count":len(targets),"mapped_count":None,"current_count":None,
                               "unmapped_count":None,"mapped_without_current_count":None}
    if not permitted():return out
    out["status"]="AWAITING_CURRENT_MAPPED_RESPONSE"
    try:
        mapping,digest=crosswalk(today,path)
    except FileNotFoundError:
        try:
            sources=ssd.sources(path.with_name("amfi-ssd-sources.json"))
            instant=min(datetime.now(timezone.utc),datetime.combine(today,datetime.max.time(),IST))
            mapping,digest=ssd.mapping(sources,instant)
            out.update(ssd.acquisition_diagnostics(instant,sources))
        except FileNotFoundError:
            if not ssd.automatic_permitted():
                out["crosswalk_status"]="MISSING_AUTHORIZED_CROSSWALK";return out
            try:
                instant=min(datetime.now(timezone.utc),datetime.combine(today,datetime.max.time(),IST))
                sources,expected=ssd.reusable_sources(instant)
                mapping,digest=ssd.mapping(sources,instant,expected=expected)
                out["directory_lead_count"]=len(sources)
                out.update(ssd.acquisition_diagnostics(instant,sources))
            except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error):
                out["crosswalk_status"]="INVALID_OR_STALE_CROSSWALK";return out
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error):
            out["crosswalk_status"]="INVALID_OR_STALE_CROSSWALK";return out
        out.update(crosswalk_status="AUTHORIZED_DOCUMENT_CROSSWALK_LOADED" if mapping else "AWAITING_AUTHORIZED_SCHEME_DOCUMENTS",mapped_scheme_count=len(mapping))
        if not mapping:
            if preferred_codes is not None:
                out["watch_coverage"].update(mapped_count=0,current_count=0,
                    unmapped_count=len(targets),mapped_without_current_count=0)
            return out
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        out["crosswalk_status"]="INVALID_OR_STALE_CROSSWALK";return out
    else:
        out.update(crosswalk_status="AUTHORIZED_OPERATOR_CROSSWALK_LOADED",mapped_scheme_count=len(mapping))
    identities={(amc,str(v["scheme_code"])):v for (amc,_),v in mapping.items()}
    mapped=targets & {code for _,code in identities}
    if preferred_codes is not None:
        out["watch_coverage"].update(mapped_count=len(mapped),unmapped_count=len(targets-mapped))
    try:
        with nav_catalog._LOCK,closing(nav_catalog._connect()) as db:
            _table(db)
            amcs={key[0] for key in mapping}
            cooldown = db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
            out["publisher_cooldown_active"] = bool(cooldown and cooldown[0]>datetime.now(timezone.utc).timestamp())
            for row in db.execute("""SELECT a.amc_id,a.status,d.reason FROM official_amfi_ter_attempt a
                LEFT JOIN official_amfi_ter_diagnostics d ON a.amc_id=d.amc_id AND a.attempted_at=d.attempted_at"""):
                if row["amc_id"] in amcs and row["status"] in ("RUNNING","COLLECTING","AVAILABLE","NO_CURRENT_MATCHES","NO_PRIOR_MATCHES","UNAVAILABLE"):
                    status=row["status"]
                    out["attempt_counts"][status]=out["attempt_counts"].get(status,0)+1
                    reason = row["reason"]
                    if status=="UNAVAILABLE" and reason in TER_FAILURES:
                        out["failure_counts"][reason] = out["failure_counts"].get(reason,0)+1
            for r in db.execute("""SELECT amc_id,month,pagination_shape FROM official_amfi_ter_request_scope
                    WHERE pagination_shape IS NOT NULL ORDER BY attempted_at DESC LIMIT 10"""):
                if r["amc_id"] not in amcs or not re.fullmatch(r"[0-9]{2}-[0-9]{4}",r["month"]):continue
                try:shape=json.loads(r["pagination_shape"])
                except (ValueError,TypeError):continue
                if isinstance(shape,dict):
                    safe={key:shape[key] for key in ("page","pageSize","pageCount","total","returned_rows")
                          if type(shape.get(key)) is int and 0<=shape[key]<=1_000_000}
                    out["pagination_diagnostics"].append({"amc_id":r["amc_id"],"month":r["month"],**safe})
            for rejected_row in db.execute("SELECT * FROM official_amfi_ter_scheme_rejections"):
                code=rejected_row["scheme_code"];amc=rejected_row["amc_id"]
                if (amc,code) not in identities or rejected_row["mapping_hash"]!=mapping_digest(digest,amc,code):continue
                cached=db.execute("SELECT collected_at FROM official_amfi_ter_cache WHERE scheme_code=? AND amc_id=?",(code,amc)).fetchone()
                if cached:
                    try:
                        if datetime.fromisoformat(cached[0]).timestamp()>rejected_row["observed_at"]:continue
                    except (ValueError,TypeError,OverflowError):pass
                reason=rejected_row["reason"]
                if reason in TER_FAILURES:out["scheme_rejection_counts"][reason]=out["scheme_rejection_counts"].get(reason,0)+1
            for row in db.execute("SELECT * FROM official_amfi_ter_cache"):
                code=row["scheme_code"];amc=row["amc_id"];expected=identities.get((amc,code))
                if row["mapping_hash"]!=mapping_digest(digest,amc,code):continue
                try:
                    v=json.loads(row["payload"])
                    if _rejected_at_or_after(db,amc,code,datetime.fromisoformat(row["collected_at"]).timestamp()):continue
                    if (not expected or any(v.get(k)!=value for k,value in expected.items()) or not 0<=(today-local.day(v["ter_date"])).days<=7
                        or v.get("source")!="AMFI_WEBSITE_OPERATOR_CROSSWALK" or not re.fullmatch(r"[a-f0-9]{64}",v.get("source_sha256",""))
                        or not all(local.num(v.get(k),0,100) for k in FIELDS)
                        or abs(sum(v[k] for k in FIELDS if k!="ter_percent")-v["ter_percent"])>.0002):continue
                except (ValueError,TypeError,KeyError,AttributeError):
                    continue
                out["items"][code]=v
        if preferred_codes is not None:
            current=mapped & set(out["items"])
            out["watch_coverage"].update(current_count=len(current),mapped_without_current_count=len(mapped-current))
        if out["items"]:out["status"]="CURRENT_MAPPED_RESPONSES"
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):out["items"]={};out["status"]="AWAITING_CURRENT_MAPPED_RESPONSE"
    return out
