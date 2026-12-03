"""Publisher-specific public monthly factsheets, no guessed links.

PPFAS HTML factsheet layout observed November 2026. Exact scheme heading and
AMFI NAV date/value reconciliation required before any fund attachment.
Base expense ratio is not TER; named holdings are not ISIN-level evidence.
"""
from calendar import monthrange
from contextlib import closing
from datetime import date,datetime,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,urljoin
from zoneinfo import ZoneInfo
import json
import os
import re
import sqlite3
import stat
import time
import httpx
from fastapi import HTTPException
from . import iti_amc_factsheet,nav_catalog,official_amfi_nav_history as amfi_history,fund_local_evidence as local
from .market_client import backend_json

VERSION="PPFAS-FACTSHEET-1"
PATH=Path("/app/fund-evidence/amc-factsheet-sources.json")
INDEX="https://amc.ppfas.com/downloads/factsheet/"
IST=ZoneInfo("Asia/Kolkata")
MAX_BYTES=5_000_000
NAMES={"Parag Parikh Flexi Cap Fund":"FLEXI_CAP","Parag Parikh Large Cap Fund":"LARGE_CAP"}
BENCHMARKS={"NIFTY 500 (TRI)":"NIFTY 500 TRI","NIFTY 100 (TRI)":"NIFTY 100 TRI"}
NOTICE=("Publisher monthly factsheet observations reconciled to the exact AMFI Direct Growth NAV date and amount. "
        "Total expenses, exact security exposures and historical benchmark mandates require separate evidence.")

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("AMC_FACTSHEET") and os.getenv("ATLAS_MF_OFFICIAL_AMC_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def month(url,today):
    if not isinstance(url,str) or len(url)>250:raise ValueError("SOURCE_URL")
    p=urlsplit(url)
    m=re.fullmatch(r"/downloads/digital-factsheet/(20[0-9]{2})/([a-z]+)-(20[0-9]{2})/(?:index\.php)?",p.path)
    if p.scheme!="https" or p.netloc!="amc.ppfas.com" or p.query or p.fragment or not m or m[1]!=m[3]:raise ValueError("SOURCE_URL")
    year=int(m[1]);mon=datetime.strptime(m[2],"%B").month
    end=date(year,mon,monthrange(year,mon)[1])
    if not 0<=(today-end).days<=60:raise ValueError("SOURCE_MONTH")
    return end

def sources(today,path=PATH):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size>8000:raise ValueError("MANIFEST_SIZE")
        raw=stream.read(8001);after=os.fstat(stream.fileno())
        if len(raw)!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns:raise ValueError("MANIFEST_CHANGED")
    obj=json.loads(raw,object_pairs_hook=local.unique)
    if not isinstance(obj,dict) or obj.get("schema")!=VERSION or obj.get("authorization_attested") is not True:raise ValueError("MANIFEST_SCHEMA")
    urls=obj.get("sources")
    if not isinstance(urls,list) or len(urls)>2:raise ValueError("MANIFEST_LIMIT")
    result={}
    for url in urls:
        d=month(url,today)
        if d in result:raise ValueError("DUPLICATE_MONTH")
        result[d]=url
    return result,obj.get("discover_latest") is True

class Sections(HTMLParser):
    """Extract only exact scheme heading sections and table rows, no script execution."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active=None;self.head=None;self.rows={};self.row=None;self.cell=None;self.count=0;self.ignored=0;self.base_labels=set();self.allocation_labels=set()
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.ignored+=1
        if self.ignored:return
        if tag=="h2":self.head=[]
        if tag=="tr":self.row=[]
        if tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.ignored:return
        if self.active and " ".join(data.split())=="Base Expense Ratio (As on last business day of the month)":self.base_labels.add(self.active)
        if self.active and " ".join(data.split())=="Allocation of Net Asset by Asset Class":self.allocation_labels.add(self.active)
        for parts in (self.head,self.cell):
            if parts is not None:
                if sum(map(len,parts))+len(data)>20000:raise ValueError("CELL_LIMIT")
                parts.append(data)
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.ignored:self.ignored-=1;return
        if self.ignored:return
        if tag=="h2" and self.head is not None:
            name=" ".join("".join(self.head).split());self.head=None
            # Other scheme sections must terminate the active section, even
            # when their category is not supported.
            if name.startswith("Parag Parikh "):
                self.active=name if name in NAMES else None
                if self.active:
                    if name in self.rows:raise ValueError("DUPLICATE_SCHEME")
                    self.rows[name]=[]
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        if tag=="tr" and self.row is not None:
            self.count+=1
            if self.count>20000:raise ValueError("ROW_LIMIT")
            if self.active and self.row:self.rows[self.active].append(self.row)
            self.row=None;self.cell=None

def number(value,percent=False):
    if not isinstance(value,str):raise ValueError("NUMBER")
    value=value.strip()
    if percent:
        if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,6})?%\*?",value):raise ValueError("PERCENT")
        value=value.rstrip("*%")
    elif not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,8})?",value):raise ValueError("NUMBER")
    n=Decimal(value)
    if not n.is_finite() or not 0<=n<= (100 if percent else 1_000_000_000):raise ValueError("RANGE")
    return n

def risk(value):
    value=re.sub(r"[^A-Z]+","_",value.upper()).strip("_").removesuffix("_RISK")
    if value not in local.RISKOMETERS:raise ValueError("RISK")
    return value

ALLOCATION_LABELS={
    "Core Equity":"CORE_EQUITY","Arbitrage and Special Situations":"ARBITRAGE_SPECIAL_SITUATIONS",
    "Overseas Securities, IDRs and ADRs":"OVERSEAS_SECURITIES",
    "Units issued by REITs & InvITs":"REITS_INVITS","Certificate of Deposit":"CERTIFICATES_OF_DEPOSIT",
    "Commercial Paper":"COMMERCIAL_PAPER","Mutual Fund Units":"FUND_UNITS",
    "TREPS, Net receivables & Payables and Net Current Asset":"TREPS_NET_CURRENT_ASSETS","Treasury Bills":"TREASURY_BILLS"}
def allocation(rows):
    # Exact contiguous observed nine-row Flexi Cap table. No name-to-ISIN
    # mapping or inference from the separate list of named securities.
    blocks=[]
    for start in range(len(rows)):
        block={}
        for row in rows[start:start+len(ALLOCATION_LABELS)]:
            if len(row)!=2:break
            label=re.sub(r"^[\s^{}@]+","",row[0]).strip()
            key=ALLOCATION_LABELS.get(label)
            if key is None or key in block:break
            try:block[key]=number(row[1],True)
            except (ValueError,InvalidOperation):break
        if len(block)==len(ALLOCATION_LABELS) and Decimal("99.5")<=sum(block.values())<=Decimal("100.5"):
            blocks.append(block)
    if len(blocks)!=1:return None
    return {"status":"PUBLISHER_ASSET_ALLOCATION_ONLY","weights_percent":{k:float(n) for k,n in blocks[0].items()},
            "reported_total_percent":float(sum(blocks[0].values())),
            "notice":"Publisher category weights only; no independent exact-ISIN holding evidence or equity valuation."}

def parse(raw,url,today):
    end=month(url,today)
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("SIZE")
    p=Sections();p.feed(raw.decode("utf-8-sig"));p.close()
    output={}
    for name,rows in p.rows.items():
        def single(label,width):
            matches=[r[1:] for r in rows if len(r)==width+1 and r[0]==label]
            if len(matches)!=1:raise ValueError("AMBIGUOUS_FIELD")
            return matches[0]
        try:
            benchmark=BENCHMARKS[single("Benchmark Name:",1)[0].upper()]
            # NAV heading is a single row preceding exact plan rows.
            nav_headers=[i for i,r in enumerate(rows) if len(r)==1 and r[0].startswith("NAV as on ")]
            if len(nav_headers)!=1:raise ValueError("NAV_DATE")
            i=nav_headers[0];nav_date=datetime.strptime(rows[i][0].removeprefix("NAV as on ").rstrip(":"),"%B %d, %Y").date()
            if not 0<=(end-nav_date).days<=7:raise ValueError("NAV_DATE")
            navs=[r[1] for r in rows[i+1:i+6] if len(r)==2 and r[0]=="Direct Plan - Growth"]
            if len(navs)!=1 or number(navs[0])<=0:raise ValueError("NAV")
            # Current risk table must explicitly name both scheme and benchmark.
            risk_tables=[j for j,r in enumerate(rows) if r==["Change in","Previous Month","Current Month"] and j+2<len(rows) and rows[j+1][0]=="Scheme" and rows[j+2][0]=="Benchmark"]
            if len(risk_tables)!=1:raise ValueError("RISK_TABLE")
            j=risk_tables[0]
            if len(rows[j+1])!=3 or len(rows[j+2])!=3:raise ValueError("RISK_TABLE")
            scheme_risk=risk(rows[j+1][2]);benchmark_risk=risk(rows[j+2][2])
            # October 2026 publisher layout explicitly labels the three-column
            # expense change table as Base Expense Ratio. Verify both copies.
            fee=[r[1:] for r in rows if len(r)==3 and r[0]=="Direct Plan:"]
            displayed=[r[1] for r in rows if len(r)==2 and r[0]=="Direct Plan:"]
            base=None
            if name in p.base_labels and len(fee)==1 and len(displayed)==1 and number(fee[0][1],True)==number(displayed[0],True):
                base=float(number(fee[0][1],True))
            output[name]={"scheme_name":name,"category":NAMES[name],"portfolio_date":end.isoformat(),
                "nav_date":nav_date.isoformat(),"nav":str(number(navs[0])),"benchmark":benchmark,
                "riskometer":scheme_risk,"benchmark_riskometer":benchmark_risk,"base_expense_percent":base,
                "asset_allocation":allocation(rows) if name=="Parag Parikh Flexi Cap Fund" and name in p.allocation_labels else None,
                "ter_percent":None,"source_url":url,"source_sha256":sha256(raw).hexdigest(),"methodology":VERSION}
        except (ValueError,KeyError,TypeError,IndexError,InvalidOperation):continue
    if not output:raise ValueError("NO_SUPPORTED_SCHEMES")
    return output

def fetch(url,today):
    if url!=INDEX:month(url,today)
    data=bytearray();deadline=time.monotonic()+30
    with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",url,headers={"Accept":"text/html","User-Agent":"ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            for part in response.iter_bytes():
                if time.monotonic()>deadline or len(data)+len(part)>MAX_BYTES:raise ValueError("DOWNLOAD_LIMIT")
                data.extend(part)
    return bytes(data)

class IndexLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.hrefs=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            href=dict(attrs).get("href")
            if href and len(href)<=250:
                self.hrefs.append(href)
                if len(self.hrefs)>10000:raise ValueError("LINK_LIMIT")

def discover(raw,today):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("INDEX_SIZE")
    p=IndexLinks();p.feed(raw.decode("utf-8-sig"));p.close()
    links={}
    for href in p.hrefs:
        url=urljoin(INDEX,href)
        try:d=month(url,today)
        except (ValueError,TypeError):continue
        # index.php and directory refer to the same allowed document.
        canonical=url.removesuffix("index.php")
        links.setdefault(d,set()).add(canonical)
    if not links or len(links[max(links)])!=1:raise ValueError("LATEST_LINK_UNAVAILABLE")
    return next(iter(links[max(links)]))

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amc_factsheets(
      url TEXT PRIMARY KEY,attempted_at TEXT NOT NULL,status TEXT NOT NULL,payload TEXT)""")

def _refresh_ppfas(instant,*,path,loader,connect):
    if not permitted():return False
    connect=connect or nav_catalog._connect;today=instant.astimezone(IST).date()
    try:links,automatic=sources(today,path)
    except FileNotFoundError:
        # Explicit module and rights opt-in authorize the fixed publisher index.
        # A malformed existing manifest still fails closed; never guess URLs.
        links,automatic={},True
    except (OSError,ValueError,TypeError,KeyError):return False
    if automatic:
        # Cache the actual publisher link separately; no URL construction from date.
        with nav_catalog._LOCK,closing(connect()) as db:
            _table(db);index=db.execute("SELECT * FROM official_amc_factsheets WHERE url=?",(INDEX,)).fetchone()
        if not index or index["attempted_at"]<=(instant-timedelta(hours=24)).isoformat():
            selected=None
            try:selected=discover(loader(INDEX,today),today)
            except (ValueError,TypeError,OSError,httpx.HTTPError):pass
            with nav_catalog._LOCK,closing(connect()) as db,db:
                _table(db);db.execute("""INSERT INTO official_amc_factsheets VALUES(?,?,?,?) ON CONFLICT(url) DO UPDATE SET
                  attempted_at=excluded.attempted_at,status=excluded.status,payload=excluded.payload
                  WHERE excluded.attempted_at>=official_amc_factsheets.attempted_at""",
                  (INDEX,instant.isoformat(),"AVAILABLE" if selected else "UNAVAILABLE",json.dumps(selected) if selected else None))
            if not selected:return False
            links[month(selected,today)]=selected
        else:
            if index["status"]!="AVAILABLE":return False
            selected=json.loads(index["payload"]);links[month(selected,today)]=selected
    if not links:return False
    url=links[max(links)]
    with nav_catalog._LOCK,closing(connect()) as db,db:
        _table(db);old=db.execute("SELECT * FROM official_amc_factsheets WHERE url=?",(url,)).fetchone()
    if old and old["attempted_at"]>(instant-timedelta(hours=24)).isoformat():return old["status"]=="AVAILABLE"
    result=None
    try:result=parse(loader(url,today),url,today)
    except (ValueError,TypeError,KeyError,OSError,httpx.HTTPError):pass
    with nav_catalog._LOCK,closing(connect()) as db,db:
        _table(db)
        db.execute("""INSERT INTO official_amc_factsheets VALUES(?,?,?,?) ON CONFLICT(url) DO UPDATE SET
          attempted_at=excluded.attempted_at,status=excluded.status,payload=excluded.payload
          WHERE excluded.attempted_at>=official_amc_factsheets.attempted_at""",
          (url,instant.isoformat(),"AVAILABLE" if result else "UNAVAILABLE",json.dumps(result,allow_nan=False) if result else None))
        db.execute("DELETE FROM official_amc_factsheets WHERE attempted_at<?",((instant-timedelta(days=90)).isoformat(),))
    return bool(result)

def _automatic_scope(instant,path):
    try:
        _,automatic=sources(instant.astimezone(IST).date(),path)
        return automatic
    except FileNotFoundError:return True
    except (OSError,ValueError,TypeError,KeyError):return False

def refresh(instant,*,path=PATH,loader=fetch,connect=None,iti_loader=iti_amc_factsheet.fetch,history_loader=amfi_history.fetch):
    if not permitted():return False
    connect=connect or nav_catalog._connect
    iti=history=False
    if _automatic_scope(instant,path):
        try:iti=iti_amc_factsheet.refresh(instant,connect=connect,loader=iti_loader)
        except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):pass
    ppfas=_refresh_ppfas(instant,path=path,loader=loader,connect=connect)
    try:
        observed=_monthly_observations(instant,path,connect)
        dates={local.day(e["nav_date"]) for e,_ in observed.values()}
        history=amfi_history.refresh(instant,dates,connect=connect,loader=history_loader)
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):pass
    return ppfas or iti or history

def _cached_ppfas(instant,today,path,connect):
    try:
        try:links,automatic=sources(today,path)
        except FileNotFoundError:links,automatic={},True
        with nav_catalog._LOCK,closing(connect()) as db:
            _table(db)
            if automatic:
                index=db.execute("SELECT * FROM official_amc_factsheets WHERE url=? AND status='AVAILABLE'",(INDEX,)).fetchone()
                if not index or not timedelta(0)<=instant-datetime.fromisoformat(index["attempted_at"])<=timedelta(hours=48):return {}
                selected=json.loads(index["payload"]);links[month(selected,today)]=selected
            if not links:return {}
            url=links[max(links)]
            saved=db.execute("SELECT * FROM official_amc_factsheets WHERE url=? AND status='AVAILABLE'",(url,)).fetchone()
            if not saved:return {}
            stamp=datetime.fromisoformat(saved["attempted_at"])
            if not timedelta(0)<=instant-stamp<=timedelta(hours=48):return {}
            observed=json.loads(saved["payload"])
        period=month(url,today).isoformat()
        return {name:(e,saved["attempted_at"]) for name,e in observed.items() if name in NAMES
                and e.get("source_url")==url and e.get("methodology")==VERSION and e.get("portfolio_date")==period}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,InvalidOperation,sqlite3.Error):return {}

def _amfi_nav_confirmed(loader,scheme,isin,e,today):
    try:
        payload=loader("/api/v1/mutual-funds/outcome-window?schemeCode="+scheme+"&from="+e["nav_date"]+"&through="+e["nav_date"])
        identity=payload.get("identity") or {}
        if payload.get("status")!="LOCAL_AMFI_OBSERVATIONS":return None
        if (str(identity.get("scheme_code"))!=scheme
                or identity.get("isin_growth")!=isin or identity.get("amfi_plan")!="DIRECT" or identity.get("amfi_option")!="GROWTH"
                or not 0<=(today-local.day(identity["amfi_metadata_date"])).days<=7):return False
        points=payload.get("rows")
        if points==[] or isinstance(points,list) and len(points)==1 and points[0].get("source_code")!="AMFI":return None
        return (isinstance(points,list) and len(points)==1 and points[0].get("nav_date")==e["nav_date"]
                and Decimal(str(points[0]["nav"]))==Decimal(e["nav"]))
    except (ValueError,TypeError,KeyError,AttributeError,InvalidOperation):return False
    except (OSError,httpx.HTTPError,HTTPException):return None

def _monthly_observations(instant,path,connect):
    observed=_cached_ppfas(instant,instant.astimezone(IST).date(),path,connect)
    if _automatic_scope(instant,path):
        observed.update(iti_amc_factsheet.cached(instant,connect))
    return observed

def matched(candidates,source_rows,instant,*,path=PATH,connect=None,loader=backend_json):
    """Source-specific documents share one exact scheme and local official NAV reconciliation."""
    if not permitted():return {}
    connect=connect or nav_catalog._connect;today=instant.astimezone(IST).date()
    observed=_monthly_observations(instant,path,connect)
    exports=amfi_history.observations(instant,{e["nav_date"] for e,_ in observed.values()},connect)
    by_name={name.casefold()+" "+plan+" "+option:e for name,e in observed.items()
             for plan in ("direct plan","direct") for option in ("growth option","growth")}
    result={}
    for f in candidates[:40]:
        try:
            if f.plan!="DIRECT" or f.option!="GROWTH" or not re.fullmatch(r"[1-9][0-9]{0,8}",f.identifier):continue
            matches=[r for r in source_rows if isinstance(r,dict) and str(r.get("scheme_code"))==f.identifier]
            if len(matches)!=1:continue
            row=matches[0];isin=row.get("isin_growth")
            if not re.fullmatch(r"INF[A-Z0-9]{9}",isin or "") or row.get("amfi_plan")!="DIRECT" or row.get("amfi_option")!="GROWTH":continue
            name=" ".join(f.name.casefold().replace("-"," ").split())
            e,captured=by_name[name]
            if e.get("category")!=f.category or not re.fullmatch(r"[a-f0-9]{64}",e.get("source_sha256","")):continue
            if not 0<=(local.day(e["portfolio_date"])-local.day(e["nav_date"])).days<=7:continue
            native=_amfi_nav_confirmed(loader,f.identifier,isin,e,today)
            if native is False:continue
            nav_source={"status":"LOCAL_OFFICIAL_AMFI_OBSERVATION"}
            if native is None:
                if not 0<=(today-local.day(row["amfi_metadata_date"])).days<=7:continue
                digest,download=exports[e["nav_date"]]
                old_isin,nav=download[f.identifier]
                if old_isin!=isin or Decimal(nav)!=Decimal(e["nav"]):continue
                nav_source={"status":"OFFICIAL_AMFI_DATED_EXPORT","source_url":amfi_history.URL,"source_sha256":digest}
            result[f.identifier]={**e,"scheme_code":f.identifier,"isin_growth":isin,"retrieved_at":captured,
                "status":"PUBLISHER_FACTSHEET_NAV_RECONCILED","nav_reconciliation":nav_source,"qualified":False,"notice":NOTICE}
        except (ValueError,TypeError,KeyError,AttributeError,InvalidOperation):continue
    return result
