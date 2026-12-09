"""Publisher-index discovery and typed alternate-source observations.

No broker or AI dependency. Source-specific expiring local declarations are
not independent verification. Alternate observations do not confer eligibility.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo
from decimal import Decimal
import csv,io,json,os,re,stat,time
import httpx
from . import fund_local_evidence as local,research_documents

PATH=Path("/app/filing-reports/publisher-recovery.json")
VERSION="TRUSTED-PUBLISHER-RECOVERY-1"
IST=ZoneInfo("Asia/Kolkata")
MAX_INDEX=2_000_000
MAX_DOCUMENT=32_000_000
OBJECTIVES={
 "ANNUAL_AUDITED":("annual report","integrated report","audited"),
 "QUARTERLY_FILING":("quarterly","financial results","integrated filing"),
 "VALUATION_CAPITAL":("annual report","integrated report"),
 "CORPORATE_ACTION":("corporate action","dividend","bonus","split","rights"),
 "SCHEME_TER":("expense ratio","ter "),
 "SCHEME_HOLDINGS":("portfolio","holdings"),
 "SCHEME_MANDATE":("benchmark","addendum","scheme information document"),
 "BENCHMARK_TRI":("total return","tri "),
 "MARKET_CONTEXT":("release","circular","announcement"),
}
HOSTS={
 "RELIANCE":("ril.com","www.ril.com"),
 "BSE":("bseindia.com","www.bseindia.com"),
 "DSP":("dspim.com","www.dspim.com"),
 "ITI":("itiamc.com","www.itiamc.com"),
 "PPFAS":("amc.ppfas.com",),
 "AMFI":("amfiindia.com","www.amfiindia.com","portal.amfiindia.com"),
 "BSE_INDEX":("bseindices.com","www.bseindices.com"),
 "SEBI":("sebi.gov.in","www.sebi.gov.in"),
 "RBI":("rbi.org.in","www.rbi.org.in"),
 "MOSPI":("mospi.gov.in","www.mospi.gov.in"),
}
STOCK={"ANNUAL_AUDITED","QUARTERLY_FILING","VALUATION_CAPITAL","CORPORATE_ACTION"}
FUNDS={"SCHEME_TER","SCHEME_HOLDINGS","SCHEME_MANDATE"}

def compatible(p,o,i):
    if o in STOCK:
        return bool(re.fullmatch(r"INE[A-Z0-9]{9}",i)) and (p=="BSE" or p=="RELIANCE" and i=="INE002A01018")
    if o in FUNDS:
        return p in ("DSP","ITI","PPFAS","AMFI") and bool(re.fullmatch(r"[1-9][0-9]{5,8}",i))
    if o=="BENCHMARK_TRI":return p=="BSE_INDEX" and i=="BSE 100 TRI"
    return o=="MARKET_CONTEXT" and p in ("BSE","SEBI","RBI","MOSPI") and i==p

def enabled():
    return os.getenv("ATLAS_TRUSTED_PUBLISHER_RECOVERY_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def valid_url(url,publisher):
    if not isinstance(url,str) or len(url)>1000 or re.search(r"[\s\\%\x00-\x1f]",url):return False
    try:
        u=urlsplit(url)
        return (u.scheme=="https" and u.netloc in HOSTS.get(publisher,()) and not u.query and not u.fragment
                and u.path.startswith("/") and not {".",".."}.intersection(u.path.split("/")))
    except ValueError:return False

def manifest(instant,path=None):
    if not enabled():return []
    try:
        fd=os.open(path or PATH,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            before=os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=128000:raise ValueError("MANIFEST_SIZE")
            raw=f.read(128001);after=os.fstat(f.fileno())
            if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("MANIFEST_CHANGED")
        obj=json.loads(raw,object_pairs_hook=local.unique)
        if set(obj)!={"schema","sources"} or obj["schema"]!=VERSION or not isinstance(obj["sources"],list) or len(obj["sources"])>250:raise ValueError("MANIFEST_SCHEMA")
        out=[];seen=set()
        for row in obj["sources"]:
            if not isinstance(row,dict) or set(row)!={"publisher","objective","identity","url","kind","valid_until","permission_reference"}:raise ValueError("MANIFEST_FIELDS")
            p,o,i,u,k=(row[key] for key in ("publisher","objective","identity","url","kind"))
            expiry=datetime.fromisoformat(row["valid_until"])
            if (not all(isinstance(v,str) for v in (p,o,i,u,k)) or o not in OBJECTIVES or k not in ("INDEX","DOCUMENT")
                or not compatible(p,o,i) or not valid_url(u,p) or expiry.tzinfo is None
                or not isinstance(row["permission_reference"],str) or not 8<=len(row["permission_reference"])<=200):raise ValueError("MANIFEST_SCOPE")
            key=(p,o,i,u)
            if key in seen:raise ValueError("MANIFEST_DUPLICATE")
            seen.add(key)
            if expiry>instant:
                out.append({"publisher":p,"objective":o,"identity":i,"url":u,"kind":k,"valid_until":expiry.isoformat()})
        return out
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):return []

class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.active=None;self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":self.active=(dict(attrs).get("href"),[])
    def handle_data(self,text):
        if self.active:self.active[1].append(text)
    def handle_endtag(self,tag):
        if tag=="a" and self.active:
            self.links.append((self.active[0]," ".join(self.active[1])));self.active=None

def discover(raw,row):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_INDEX:raise ValueError("INDEX_LIMIT")
    parser=Links();parser.feed(raw.decode("utf-8"));parser.close()
    out=[]
    for href,label in parser.links:
        if not isinstance(href,str) or len(href)>1000:continue
        url=urljoin(row["url"],href)
        if not valid_url(url,row["publisher"]):continue
        path=urlsplit(url).path.lower()
        if not path.endswith((".pdf",".csv",".xlsx",".html")):continue
        if not any(word in (label+" "+path.replace("-"," ").replace("_"," ")).casefold() for word in OBJECTIVES[row["objective"]]):continue
        if url!=row["url"] and url not in out:out.append(url)
    return out[:12]

def fetch(url,publisher,limit):
    if not valid_url(url,publisher):raise ValueError("PUBLISHER_URL")
    deadline=time.monotonic()+30;body=bytearray()
    with httpx.Client(timeout=10,follow_redirects=False,trust_env=False,
                      headers={"User-Agent":"ATLAS-Research/2.0","Accept-Encoding":"identity","Accept":"*/*"}) as client:
        with client.stream("GET",url) as response:
            response.raise_for_status()
            if response.headers.get("Content-Encoding","identity").lower()!="identity":raise ValueError("PUBLISHER_ENCODING")
            for part in response.iter_raw(chunk_size=65536):
                if time.monotonic()>deadline or len(body)+len(part)>limit:raise ValueError("PUBLISHER_LIMIT")
                body.extend(part)
    return bytes(body)

def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS trusted_publisher_work(
       publisher TEXT,objective TEXT,identity TEXT,url TEXT,root_url TEXT,kind TEXT,
       due REAL NOT NULL,attempted REAL,token TEXT,status TEXT NOT NULL,receipt TEXT,reason TEXT,
       PRIMARY KEY(publisher,objective,identity,url,root_url))""")
    db.execute("""CREATE TABLE IF NOT EXISTS trusted_publisher_cooldown(
       publisher TEXT PRIMARY KEY,until_at REAL NOT NULL)""")

def key(row):return tuple(row[k] for k in ("publisher","objective","identity","url","root_url"))

def active(row,grants):
    return any(row["publisher"]==g["publisher"] and row["objective"]==g["objective"]
               and row["identity"]==g["identity"] and row["root_url"]==g["url"]
               and valid_url(row["url"],g["publisher"]) and
               (row["url"]==g["url"] or g["kind"]=="INDEX") for g in grants)

def eligible(report,grants):
    from . import analyst_source_discovery
    wanted=set(analyst_source_discovery.targets(report))
    for r in report.get("stocks",[]):
        if isinstance(r,dict) and r.get("qualified") is False and isinstance(r.get("isin"),str):
            wanted.add((r["isin"],"CORPORATE_ACTION"))
            wanted.add((r["isin"],"VALUATION_CAPITAL"))
    for group in report.get("funds",[]):
        for r in group.get("items",[]):
            if isinstance(r,dict) and r.get("qualified") is False and isinstance(r.get("identifier"),str):
                wanted.add((r["identifier"],"SCHEME_HOLDINGS"))
    return [g for g in grants if (g["identity"],g["objective"]) in wanted or g["objective"] in ("MARKET_CONTEXT","BENCHMARK_TRI")]

def claim(connect,grants,instant):
    stamp=instant.timestamp()
    with closing(connect()) as db,db:
        table(db);db.execute("BEGIN IMMEDIATE")
        db.executemany("""INSERT OR IGNORE INTO trusted_publisher_work
          (publisher,objective,identity,url,root_url,kind,due,status) VALUES(?,?,?,?,?,?,?,'PENDING')""",
          ((g["publisher"],g["objective"],g["identity"],g["url"],g["url"],g["kind"],stamp) for g in grants))
        if db.execute("SELECT 1 FROM trusted_publisher_work WHERE status='RUNNING' AND due>? LIMIT 1",(stamp,)).fetchone():return None
        keys=("publisher","objective","identity","url","root_url","kind")
        rows=[dict(zip(keys,r)) for r in db.execute("""SELECT w.publisher,w.objective,w.identity,w.url,w.root_url,w.kind
           FROM trusted_publisher_work w LEFT JOIN trusted_publisher_cooldown c ON c.publisher=w.publisher
           WHERE w.due<=? AND coalesce(c.until_at,0)<=?
           ORDER BY coalesce(w.attempted,0),CASE w.kind WHEN 'DOCUMENT' THEN 0 ELSE 1 END,w.url LIMIT 4000""",(stamp,stamp))]
        chosen=next((row for row in rows if active(row,grants)),None)
        if not chosen:return None
        token=uuid4().hex
        db.execute("""UPDATE trusted_publisher_work SET status='RUNNING',attempted=?,due=?,token=?
          WHERE publisher=? AND objective=? AND identity=? AND url=? AND root_url=?""",
          (stamp,stamp+300,token,*key(chosen)))
        db.execute("INSERT OR REPLACE INTO trusted_publisher_cooldown VALUES(?,?)",(chosen["publisher"],stamp+300))
        return {**chosen,"token":token}

def statement(raw,identity,objective,today):
    from . import nse_financial_filings as f
    if len(raw)>f.MAX_BYTES:raise ValueError("STATEMENT_SIZE")
    parser=f.Tables();parser.feed(raw.decode("utf-8-sig"));parser.close()
    tables=[t for t in parser.tables if any(f.METRICS["revenue"] in r for r in t) and any(f.METRICS["net_profit"] in r for r in t)]
    if len(tables)!=1:raise ValueError("STATEMENT_AMBIGUITY")
    periods=f.field(tables[0],f.PERIOD_END,2)
    if periods[0]!=periods[1]:raise ValueError("STATEMENT_PERIOD")
    annual=objective=="ANNUAL_AUDITED"
    result=f.parse(raw,identity,f.day(periods[0]),today,annual=annual)
    if annual and (result["year_to_date_audit_status"]!="Audited" or (result.get("cash_flow_ytd") or {}).get("period_basis")!="FULL_FISCAL_YEAR"):
        raise ValueError("ANNUAL_SCOPE")
    return result

def parse_tri(raw,today):
    if len(raw)>2_000_000:raise ValueError("TRI_SIZE")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if reader.fieldnames!=["IndexName","Date","Total Returns Index"]:raise ValueError("GROSS_TRI_SCHEMA")
    points={}
    for row in reader:
        if None in row or any(v is None for v in row.values()) or row["IndexName"] not in ("BSE 100 TRI","BSE100T"):raise ValueError("TRI_IDENTITY")
        d=local.day(row["Date"]);text=row["Total Returns Index"]
        if d in points or not today-timedelta(days=2000)<=d<=today or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?",text):raise ValueError("TRI_ROW")
        value=float(text)
        if not local.num(value,.000001,1e12):raise ValueError("TRI_VALUE")
        points[d]=value
        if len(points)>2000:raise ValueError("TRI_LIMIT")
    if len(points)<157 or (max(points)-min(points)).days<1092 or (today-max(points)).days>7:raise ValueError("TRI_HISTORY")
    return [{"date":d.isoformat(),"tri":points[d]} for d in sorted(points)]

def fund_csv(raw,objective,code,isin,today):
    if not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin) or len(raw)>4_000_000:raise ValueError("FUND_IDENTITY")
    if objective=="SCHEME_TER":
        row=local.parse_ter(raw,today)["items"].get(code)
        if not row or row["isin_growth"]!=isin or (today-local.day(row["ter_date"])).days>7:raise ValueError("TER_IDENTITY")
        return row
    if objective!="SCHEME_HOLDINGS":raise ValueError("FUND_OBJECTIVE")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if reader.fieldnames!=["scheme_code","isin_growth","portfolio_date","security_isin","weight_percent"]:raise ValueError("HOLDINGS_SCHEMA")
    weights={};period=None
    for row in reader:
        if None in row or any(v is None for v in row.values()):raise ValueError("HOLDINGS_ROW")
        if row["scheme_code"]!=code or row["isin_growth"]!=isin:continue
        d=local.day(row["portfolio_date"])
        if not 0<=(today-d).days<=60 or period is not None and d!=period:raise ValueError("HOLDINGS_PERIOD")
        period=d;security=row["security_isin"];text=row["weight_percent"]
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",security) or security in weights or not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,6})?",text):raise ValueError("HOLDINGS_IDENTITY")
        weight=Decimal(text)
        if not Decimal(0)<weight<=Decimal(100):raise ValueError("HOLDINGS_WEIGHT")
        weights[security]=weight
        if len(weights)>1000:raise ValueError("HOLDINGS_LIMIT")
    if not weights or sum(weights.values())>Decimal("100.05"):raise ValueError("HOLDINGS_TOTAL")
    return {"scheme_code":code,"isin_growth":isin,"portfolio_date":period.isoformat(),
            "reported_weight_percent":float(sum(weights.values())),"holdings":[{"isin":s,"weight_percent":float(w)} for s,w in sorted(weights.items())],
            "complete_portfolio_verified":False}

def receipt(raw,row,instant,report):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_DOCUMENT:raise ValueError("DOCUMENT_SIZE")
    o=row["objective"];i=row["identity"];u=row["url"];p=row["publisher"]
    today=instant.astimezone(IST).date();digest=sha256(raw).hexdigest()
    out={"sha256":digest,"bytes":len(raw),"url":u,"publisher":p,"objective":o,"identity":i,
         "retrieved_at":instant.isoformat(),"status":"DOCUMENT_RECEIPT_ONLY","qualified":False,"financial_facts_verified":False}
    try:
        if o in ("ANNUAL_AUDITED","QUARTERLY_FILING") and u.lower().endswith(".html"):
            out.update(status="TYPED_STATEMENT_RESEARCH_ONLY",observation=statement(raw,i,o,today))
        elif o=="VALUATION_CAPITAL" and p=="RELIANCE" and raw.startswith(b"%PDF-"):
            from . import audited_capital
            period=date(today.year if today.month>=7 else today.year-1,3,31)
            note=audited_capital.parse_pdf(raw,"Reliance Industries Limited",period)
            out.update(status="AUDITED_CAPITAL_CANDIDATE",observation=note)
        elif o=="BENCHMARK_TRI" and u.lower().endswith(".csv"):
            out.update(status="GROSS_TRI_CANDIDATE",observation={"benchmark":i,"points":parse_tri(raw,today)})
        elif o in ("SCHEME_TER","SCHEME_HOLDINGS") and u.lower().endswith(".csv"):
            targets=[r for g in report.get("funds",[]) for r in g.get("items",[]) if r.get("identifier")==i]
            if len(targets)==1:
                value=fund_csv(raw,o,i,targets[0].get("isin_growth"),today)
                out.update(status="TYPED_FUND_DISCLOSURE_CANDIDATE",observation=value)
        elif o=="SCHEME_MANDATE" and raw.startswith(b"%PDF-") and len(raw)<=2_000_000:
            from . import analyst_source_discovery as discovery
            if discovery.document_url(u):
                value=discovery._receipt(u,[i],instant,lambda _:("application/pdf",raw))
                if value.get("mandate_change"):
                    out.update(status="MANDATE_CHANGE_CANDIDATE",observation=value["mandate_change"])
    except (ValueError,TypeError,KeyError,ArithmeticError,OSError,csv.Error,UnicodeError):pass
    return out

def refresh(report,connect,instant,loader=fetch):
    grants=eligible(report,manifest(instant))
    if not grants:return False
    row=claim(connect,grants,instant)
    if not row:return False
    stamp=instant.timestamp();result=None;leads=[];reason=None;delay=timedelta(hours=6)
    try:
        if not active(row,manifest(instant)):raise ValueError("GRANT_EXPIRED")
        raw=loader(row["url"],row["publisher"],MAX_INDEX if row["kind"]=="INDEX" else MAX_DOCUMENT)
        if row["kind"]=="INDEX":
            leads=discover(raw,row)
            result={"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"status":"INDEX_LEADS_ONLY","links":leads,
                     "qualified":False,"retrieved_at":instant.isoformat()}
        else:result=receipt(raw,row,instant,report)
    except httpx.HTTPStatusError as ex:
        _,reason,block=research_documents.retry(ex,instant,0)
        if block:delay=max(delay,block-instant)
    except (httpx.HTTPError,OSError):reason="TRANSPORT_FAILED"
    except (ValueError,TypeError,KeyError,UnicodeError):reason="DOCUMENT_REJECTED"
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not active(row,manifest(instant)):result=None;leads=[];reason="GRANT_EXPIRED"
        changed=db.execute("""UPDATE trusted_publisher_work SET status=?,receipt=?,reason=?,due=?,token=NULL
           WHERE publisher=? AND objective=? AND identity=? AND url=? AND root_url=? AND token=?""",
           ("AVAILABLE" if result else "UNAVAILABLE",json.dumps(result,allow_nan=False) if result else None,reason,
            stamp+(timedelta(days=1) if result else delay).total_seconds(),*key(row),row["token"])).rowcount
        if changed!=1:return False
        db.execute("INSERT OR REPLACE INTO trusted_publisher_cooldown VALUES(?,?)",(row["publisher"],stamp+delay.total_seconds()))
        if result and row["kind"]=="INDEX":
            db.executemany("""INSERT OR IGNORE INTO trusted_publisher_work
               (publisher,objective,identity,url,root_url,kind,due,status) VALUES(?,?,?,?,?,'DOCUMENT',?,'PENDING')""",
               ((row["publisher"],row["objective"],row["identity"],u,row["root_url"],stamp) for u in leads))
            stale=[r[0] for r in db.execute("""SELECT url FROM trusted_publisher_work WHERE publisher=? AND objective=?
                 AND identity=? AND root_url=? AND kind='DOCUMENT' AND status<>'RUNNING'""",
                 (row["publisher"],row["objective"],row["identity"],row["root_url"])) if r[0] not in leads]
            db.executemany("""DELETE FROM trusted_publisher_work WHERE publisher=? AND objective=? AND identity=? AND root_url=? AND url=?""",
                           ((row["publisher"],row["objective"],row["identity"],row["root_url"],u) for u in stale))
    return result is not None

def current(connect,instant):
    grants=manifest(instant);out={"status":"DISABLED_OR_NOT_AUTHORIZED" if not grants else "AWAITING_EVIDENCE",
         "configured_sources":len(grants),"counts":{},"receipts":[],"qualified":False}
    if not grants:return out
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='trusted_publisher_work' AND type='table'").fetchone():return out
        keys=("publisher","objective","identity","url","root_url","kind","status","receipt","reason")
        rows=[dict(zip(keys,r)) for r in db.execute("""SELECT publisher,objective,identity,url,root_url,kind,status,receipt,reason
           FROM trusted_publisher_work ORDER BY attempted DESC LIMIT 4000""")]
    for row in rows:
        if not active(row,grants):continue
        state=row["reason"] or row["status"]
        out["counts"][state]=out["counts"].get(state,0)+1
        if row["status"]!="AVAILABLE" or not row["receipt"]:continue
        try:
            value=json.loads(row["receipt"]);captured=datetime.fromisoformat(value["retrieved_at"])
            if not instant-timedelta(hours=24)<=captured<=instant or value["qualified"] is not False:continue
            if row["kind"]=="DOCUMENT" and value.get("identity")==row["identity"] and value.get("url")==row["url"]:
                out["receipts"].append(value)
        except (ValueError,TypeError,KeyError):continue
    if out["receipts"]:out["status"]="RESEARCH_RECEIPTS_AVAILABLE"
    out["receipts"]=out["receipts"][:30]
    return out
