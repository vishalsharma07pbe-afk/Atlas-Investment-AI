"""Opt-in independent issuer-reported quarterly promoter encumbrance research.

Direct NSE archive Table I HTML and scoped, explicitly reported XBRL facts.
The candidate website JSON index is not a documented API; never bypass a
denial, infer archive URLs, substitute another quarter or assume missing zero.
No individual shareholder names, PANs, raw HTML or provider prose retained.
"""
from contextlib import closing
from datetime import date,datetime,timedelta,timezone
from calendar import monthrange
from decimal import Decimal,InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urlsplit
from hashlib import sha256
from zoneinfo import ZoneInfo
import json
import os
import re
import xml.etree.ElementTree as ET
from io import StringIO
import httpx
from .replay_evidence import exact_isin
from .company_venues import collect
from .automatic_company_evidence import identify_priority, identify_sample

IST=ZoneInfo("Asia/Kolkata")
INDEX="https://www.nseindia.in/api/corporate-share-holdings-master"
ARCHIVE_HOSTS = {"nsearchives.nseindia.com", "nsearchives.nseindia.in"}
SOURCE="https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern"
INTERVAL=900
MAX_BYTES=5_000_000
NOTICE=("Issuer-reported Regulation 31 quarterly aggregate, separately sourced from NSE. "
        "Percentages use promoter shares held, not total company capital. This is a dated filing observation, "
        "not verified current encumbrance, independent audit, absence of later revisions or investment clearance.")

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("NSE_SHAREHOLDING") and os.getenv("ATLAS_NSE_PLEDGE_FILINGS_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def archive_url(url):
    if not isinstance(url,str) or len(url)>300:return None
    p=urlsplit(url)
    if p.scheme!="https" or p.netloc not in ARCHIVE_HOSTS or p.query or p.fragment:return None
    if not (re.fullmatch(r"/corporate/ixbrl/SHP_[A-Za-z0-9_]+_iXBRL_WEB\.html",p.path)
            or re.fullmatch(r"/corporate/xbrl/SHP_[0-9]+_[0-9]{14}_WEB\.xml",p.path)):return None
    return url

def quarter(value,today):
    d=datetime.strptime(value,"%d-%b-%Y").date()
    if d.month not in (3,6,9,12) or d.day!=monthrange(d.year,d.month)[1] or not 0<=(today-d).days<=150:
        raise ValueError("FILING_PERIOD")
    return d

def choose_index(rows,symbol,today):
    if not isinstance(rows,list) or not 1<=len(rows)<=200:raise ValueError("FILING_INDEX_SCHEMA")
    dated=[]
    for row in rows:
        if not isinstance(row,dict):raise ValueError("FILING_INDEX_SCHEMA")
        if row.get("symbol") not in (None,symbol):raise ValueError("FILING_INDEX_SYMBOL")
        try:d=datetime.strptime(row["date"],"%d-%b-%Y").date()
        except (KeyError,ValueError,TypeError):raise ValueError("FILING_INDEX_DATE")
        if d>today:raise ValueError("FUTURE_FILING")
        dated.append((d,row))
    latest=max(d for d,_ in dated)
    quarter(latest.strftime("%d-%b-%Y"),today)
    urls={r.get("xbrl") for d,r in dated if d==latest and isinstance(r.get("xbrl"),str)}
    if len(urls)!=1 or any(not r.get("xbrl") for d,r in dated if d==latest):raise ValueError("FILING_REVISION_AMBIGUOUS")
    url=archive_url(next(iter(urls)))
    if not url:raise ValueError("UNSUPPORTED_FILING_FORMAT")
    return latest,url

class Tables(HTMLParser):
    """Collect bounded cell text. No network, script evaluation or DOM rendering."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]
        self.tables=[]
        self.cells=0
    def handle_starttag(self,tag,attrs):
        if tag=="table":
            if len(self.stack)>=8:raise ValueError("FILING_TABLE_DEPTH")
            self.stack.append({"rows":[],"row":None,"cell":None})
        if not self.stack:return
        t=self.stack[-1]
        if tag=="tr":
            t["row"]=[]
        elif tag in ("td","th") and t["row"] is not None:
            self.cells+=1
            if self.cells>100000:raise ValueError("FILING_CELL_LIMIT")
            t["cell"]=[]
    def handle_data(self,data):
        if self.stack and self.stack[-1]["cell"] is not None:
            cell=self.stack[-1]["cell"]
            if sum(map(len,cell))+len(data)>20000:raise ValueError("FILING_CELL_SIZE")
            cell.append(data)
    def handle_endtag(self,tag):
        if not self.stack:return
        t=self.stack[-1]
        if tag in ("td","th") and t["cell"] is not None:
            t["row"].append(" ".join("".join(t["cell"]).split()))
            t["cell"]=None
        elif tag=="tr" and t["row"] is not None:
            t["rows"].append(t["row"]);t["row"]=None;t["cell"]=None
        elif tag=="table":
            self.tables.append(self.stack.pop()["rows"])

def shares(value):
    if not re.fullmatch(r"[0-9]{1,18}",value):raise ValueError("FILING_SHARE_COUNT")
    return int(value)
def percent(value,count,total):
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,8})?",value):raise ValueError("FILING_PERCENT")
    p=Decimal(value)
    if not 0<=p<=100:raise ValueError("FILING_PERCENT")
    if abs(p-Decimal(count)*100/Decimal(total))>Decimal("0.02"):raise ValueError("FILING_PERCENT_RECONCILIATION")
    return float(p)

def capital_summary(table,header):
    # The modern Table I leaf order is verified before reading aggregates.
    # No shareholder names, percentages inverted into counts, or rounded EPS.
    labels=("No. of fully paid up equity shares held (IV)","No. Of Partly paid-up equity shares held (V)",
            "No. Of shares underlying Depository Receipts (VI)","Total nos. shares held (VII)",
            "No. Of Shares Underlying Outstanding convertible securities (XA)","No. Of Shares Underlying Outstanding Warrants (XB)",
            "No. Of Outstanding ESOP Granted (XC)","Total No of shares on fully diluted basis")
    normalized=" ".join(header).casefold()
    if not all(label.casefold() in normalized for label in labels):return None
    wanted=(("A","Promoter & Promoter Group"),("B","Public"),("C","Non Promoter-Non Public"),("","Total"))
    try:
        rows=[]
        for prefix in wanted:
            matching=[r for r in table if tuple(r[:2])==prefix]
            if len(matching)!=1 or len(matching[0])!=32:return None
            r=matching[0];v={i:shares(r[i]) for i in (3,4,5,6,12,13,14,15,16)}
            if sum(v[i] for i in (3,4,5))!=v[6] or sum(v[i] for i in (12,13,14))!=v[15] or v[6]+v[15]!=v[16]:return None
            rows.append(v)
        t=rows[-1]
        if not 0<t[6]<=t[16]<=10**15 or any(sum(r[i] for r in rows[:3])!=t[i] for i in t):return None
        return {"status":"REPORTED_FULL_CONVERSION_CAPITAL","outstanding_shares":t[6],"fully_paid_shares":t[3],
            "partly_paid_shares":t[4],"depositary_receipt_shares":t[5],"convertible_shares":t[12],
            "warrant_shares":t[13],"esop_shares":t[14],"fully_diluted_shares":t[16]}
    except (ValueError,TypeError,IndexError):return None


def parse(payload,isin,expected,today):
    if not exact_isin(isin) or not 0<len(payload)<=MAX_BYTES:raise ValueError("FILING_BYTES_OR_IDENTITY")
    parser=Tables()
    parser.feed(payload.decode("utf-8-sig"));parser.close()
    metadata={}
    keys={"ISIN","Class of Security","Type of report","Quarter Ended / Half year ended/Date of Report (For Prelisting / Allotment)",
          "SEBI Regulation under which Shareholding pattern is filed"}
    for table in parser.tables:
        for row in table:
            if len(row)==2 and row[0] in keys:
                if row[0] in metadata:raise ValueError("FILING_DUPLICATE_METADATA")
                metadata[row[0]]=row[1]
    period_key="Quarter Ended / Half year ended/Date of Report (For Prelisting / Allotment)"
    if metadata.get("ISIN")!=isin or metadata.get("Class of Security")!="Equity" or metadata.get("Type of report")!="Quarterly" or metadata.get("SEBI Regulation under which Shareholding pattern is filed")!="Regulation 31 (1)(b)":
        raise ValueError("FILING_IDENTITY_SCOPE")
    if quarter(metadata.get(period_key,""),today)!=expected:raise ValueError("FILING_DATE_MISMATCH")
    candidates=[];capital=None
    for table in parser.tables:
        # This specific modern Table I summary has 32 leaf cells; verify
        # distinctive ordered headers before reading a single aggregate row.
        header=[r for r in table if len(r)>=20 and r[:2]==["Category (I)","Category of shareholder (II)"]]
        if not header:continue
        if len(header)!=1:raise ValueError("FILING_HEADER_AMBIGUOUS")
        text=header[0]
        labels=["Number of Locked in shares (XIII)","Number of Shares pledged (XIV)","Non-Disposal Undertaking (XV)","Other encumbrances, if any (XVI)"]
        indexes=[text.index(v) if v in text else -1 for v in labels]
        if min(indexes)<0 or indexes!=sorted(set(indexes)) or not any(v.startswith("Total Number of Shares encumbered (XVII)") for v in text):raise ValueError("FILING_HEADER_CHANGED")
        candidates.extend(r for r in table if r[:2]==["A","Promoter & Promoter Group"])
        capital=capital_summary(table,text)
    if len(candidates)!=1 or len(candidates[0])!=32:raise ValueError("FILING_SUMMARY_LAYOUT")
    r=candidates[0]
    total=shares(r[6])
    if total<=0 or sum(shares(r[i]) for i in (3,4,5))!=total:raise ValueError("FILING_TOTAL")
    values={}
    for key,i in (("pledged",20),("non_disposal",22),("other_encumbrance",24),("total_encumbered",26)):
        count=shares(r[i])
        if count>total:raise ValueError("FILING_COUNT_RANGE")
        values[key+"_shares"]=count
        values[key+"_percent_of_promoter_shares"]=percent(r[i+1],count,total)
    if sum(values[k+"_shares"] for k in ("pledged","non_disposal","other_encumbrance"))!=values["total_encumbered_shares"]:
        raise ValueError("FILING_ENCUMBRANCE_TOTAL")
    return {"isin":isin,"period":expected.isoformat(),"promoter_shares":total,**values,
        **({"share_capital":capital} if capital is not None else {})}

def fetch(client,url,params=None):
    data=bytearray()
    with client.stream("GET",url,params=params,headers={"User-Agent":"ATLAS-Research/2.0","Accept":"application/json,text/html"}) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data)>MAX_BYTES:raise ValueError("FILING_BYTES")
    return bytes(data)


def parse_native(raw,isin,symbol,period,today):
    if not exact_isin(isin) or not 0<len(raw)<=MAX_BYTES:raise ValueError("FILING_BYTES_OR_IDENTITY")
    content=raw.decode("utf-8-sig")
    if "\x00" in content or re.search(r"<!\s*(?:DOCTYPE|ENTITY)",content,re.I):raise ValueError("FILING_XML_DECLARATION")
    instance="http://www.xbrl.org/2003/instance"
    taxonomy="http://www.bseindia.com/xbrl/shp/2025-10-31/in-bse-shp"
    x="{"+instance+"}";t="{"+taxonomy+"}"
    try:
        parser=ET.iterparse(StringIO(content),events=("start-ns","end"))
        count=0;prefixes=set()
        for event,node in parser:
            if event=="start-ns":
                prefix,uri=node
                if prefix in ("in-bse-shp","xbrli") and uri!={"in-bse-shp":taxonomy,"xbrli":instance}[prefix]:
                    raise ValueError("FILING_XML_NAMESPACE")
                prefixes.add(prefix)
            else:
                count+=1
                if count>100000:raise ValueError("FILING_XML_SIZE")
        root=parser.root
    except ET.ParseError as error:raise ValueError("FILING_XML_SCHEMA") from error
    if root.tag!=x+"xbrl" or not {"xbrli","in-bse-shp"}<=prefixes:raise ValueError("FILING_XML_SCHEMA")
    def one(nodes):
        if len(nodes)!=1:raise ValueError("FILING_XML_SCOPE")
        return nodes[0]
    def fact(name,context):
        node=one([n for n in root.findall(t+name) if n.get("contextRef")==context])
        if len(node) or not node.text or node.get("{http://www.w3.org/2001/XMLSchema-instance}nil") in ("true","1"):raise ValueError("FILING_XML_SCOPE")
        return node
    def context(name):
        return one([n for n in root.findall(x+"context") if n.get("id")==name])
    def entity(ctx):
        return one(ctx.findall(x+"entity/"+x+"identifier"))
    duration=context("MainD");instant=context("MainI")
    if (any(len(c)!=2 or len(one(c.findall(x+"entity")))!=1 for c in (duration,instant))
            or not entity(duration).text or entity(duration).text!=entity(instant).text
            or entity(duration).get("scheme")!=entity(instant).get("scheme")
            or one(duration.findall(x+"period/"+x+"startDate")).text!=period.replace(month=period.month-2,day=1).isoformat()
            or one(duration.findall(x+"period/"+x+"endDate")).text!=period.isoformat()
            or one(instant.findall(x+"period/"+x+"instant")).text!=period.isoformat()
            or fact("DateOfReport","MainI").text!=period.isoformat() or fact("ISIN","MainD").text!=isin
            or fact("Symbol","MainD").text!=symbol or quarter(period.strftime("%d-%b-%Y"),today)!=period):raise ValueError("FILING_XML_SCOPE")
    scope=[fact(k,"MainD").text.strip() for k in ("ClassOfSecurity","TypeOfReport","ShareholdingPatternFiledUnder")]
    if any(re.fullmatch(r"\*+",value) for value in scope):raise ValueError("FILING_REQUIRED_FIELDS_MASKED")
    if scope!=["Equity","Quarterly","Regulation 31 (1)(b)"]:raise ValueError("FILING_XML_SCOPE")
    flags={"pledged":"WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged",
           "non_disposal":"WhetherAnySharesHeldByPromotersAreEncumberedUnderNonDisposalUndertaking",
           "other_encumbrance":"WhetherAnySharesHeldByPromotersAreEncumberedOtherThanByWayOfPledgeOrNDU"}
    declared={}
    for key,name in flags.items():
        value=fact(name,"MainI").text
        if value not in ("true","false"):raise ValueError("FILING_XML_SCOPE")
        declared[key]=value=="true"
    group="ShareholdingOfPromoterAndPromoterGroup_ContextI"
    ctx=context(group);member=one(ctx.findall(x+"scenario/{http://xbrl.org/2006/xbrldi}explicitMember"))
    if (len(ctx)!=3 or len(one(ctx.findall(x+"scenario")))!=1 or len(one(ctx.findall(x+"entity")))!=1
            or entity(ctx).text!=entity(duration).text or entity(ctx).get("scheme")!=entity(duration).get("scheme")
            or one(ctx.findall(x+"period/"+x+"instant")).text!=period.isoformat()
            or member.get("dimension")!="in-bse-shp:CategoryOfShareholdersAxis"
            or member.text!="in-bse-shp:ShareholdingOfPromoterAndPromoterGroupMember"):raise ValueError("FILING_XML_SCOPE")
    count=fact("NumberOfShares",group);unit=one([n for n in root.findall(x+"unit") if n.get("id")==count.get("unitRef")])
    if len(unit)!=1 or one(unit.findall(x+"measure")).text!="xbrli:shares":raise ValueError("FILING_XML_SCOPE")
    promoter=shares(count.text)
    if promoter<=0:raise ValueError("FILING_TOTAL")
    return {"isin":isin,"period":period.isoformat(),"promoter_shares":promoter,"reported_declarations":declared}

class MaskedShareholding(ValueError):
    """An independently selected current directory entry has masked required facts."""
    def __init__(self,period,url,index_sha256):
        super().__init__("FILING_REQUIRED_FIELDS_MASKED")
        self.lead={"period":period.isoformat(),"source_url":url,"index_sha256":index_sha256}

def load(symbol,isin,today):
    # No cookies, access-control bypass, redirects or arbitrary host requests.
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        index=fetch(client,INDEX,{"index":"equities","symbol":symbol})
        latest,url=choose_index(json.loads(index),symbol,today)
        raw=fetch(client,url)
    try:
        observation=parse_native(raw,isin,symbol,latest,today) if url.endswith(".xml") else parse(raw,isin,latest,today)
    except ValueError as error:
        if str(error)=="FILING_REQUIRED_FIELDS_MASKED":
            raise MaskedShareholding(latest,url,sha256(index).hexdigest()) from None
        raise
    return {**observation,"source_url":url,"source_sha256":sha256(raw).hexdigest()}

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS nse_pledge_filings(
      isin TEXT PRIMARY KEY,attempted_at TEXT NOT NULL,next_due TEXT NOT NULL,status TEXT NOT NULL,payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_pledge_filing_rotation(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_pledge_filing_cooldown(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),blocked_until TEXT NOT NULL)""")


def targets_for(snapshot,instant,annual_receipts=()):
    if snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return {},set()
    observations=collect(snapshot,instant)
    targets={};priority=set()
    def add(isin,as_of):
        venues=[r for r in observations.get(isin,[]) if r["exchange"]=="NSE"]
        if len(venues)!=1 or venues[0].get("as_of")!=as_of or as_of is None:return
        symbol=venues[0].get("symbol")
        if isinstance(symbol,str) and re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol):targets[isin]=symbol
    for item,isin in identify_priority(snapshot):
        if not any(r.get("id")==item.get("id") and r.get("exchange")==item.get("exchange") and r.get("as_of")==item.get("as_of") for r in observations.get(isin,[])):continue
        add(isin,item.get("as_of"))
        if isin in targets:priority.add(isin)
    broad={isin for venue,isin in identify_sample(snapshot,instant) if venue=="NSE"}
    for isin in broad.union(annual_receipts):
        if isin in targets:continue
        rows=[r for r in observations.get(isin,[]) if r.get("exchange")=="NSE"]
        if len(rows)==1:add(isin,rows[0].get("as_of"))
    return targets,priority


def complementary_available(db,table,instant,max_age):
    """Scheduling hint only: never admits a filing into research or valuation."""
    if table not in ("nse_pledge_filings","nse_financial_filings","nse_annual_financial_filings"):
        raise ValueError("UNSUPPORTED_FILING_CACHE")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():return set()
    return {r["isin"] for r in db.execute(f"SELECT isin FROM {table} WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
        ((instant-max_age).isoformat(),instant.isoformat())) if exact_isin(r["isin"])}


def issuer_queue_key(identity,attempted_at,priority,streak,*complementary):
    """Complete existing packets on one reserved watch turn, not every turn.

    The first watch turn and every broad turn remain oldest-first. On the
    second watch turn only, favor a due issuer with more complementary fresh
    receipts. This is a scheduling hint; it neither admits a filing nor
    changes source permissions, retry times, or the publisher-wide budget.
    """
    missing=tuple(identity not in available for available in complementary)
    completion_turn=identity in priority and streak==1
    return ((sum(missing) if completion_turn else 0),attempted_at,*missing,identity)


FILING_TABLES=("nse_pledge_filings","nse_financial_filings","nse_annual_financial_filings")
FILING_FAILURES=("ACCESS_DENIED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED","TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","INDEX_INVALID_OR_INCOMPLETE","DOCUMENT_SCOPE_OR_RECONCILIATION_INVALID","FILING_REQUIRED_FIELDS_MASKED")


def filing_failure(error):
    if isinstance(error,ValueError) and str(error)=="FILING_REQUIRED_FIELDS_MASKED":return "FILING_REQUIRED_FIELDS_MASKED"
    if isinstance(error,httpx.HTTPStatusError):
        return {401:"ACCESS_DENIED",403:"ACCESS_DENIED",429:"RATE_LIMITED",503:"PUBLISHER_UNAVAILABLE"}.get(error.response.status_code,"HTTP_REJECTED")
    if isinstance(error,httpx.TimeoutException):return "TRANSPORT_TIMEOUT"
    if isinstance(error,(OSError,httpx.HTTPError)):return "TRANSPORT_UNAVAILABLE"
    if isinstance(error,ValueError) and str(error) in ("INDEX_SCHEMA","INDEX_INCOMPLETE","INDEX_IDENTITY_OR_SCOPE","INDEX_PERIOD","INDEX_STALE","INDEX_ARCHIVE","INDEX_AMBIGUOUS_REVISION","FILING_INDEX_SCHEMA","FILING_INDEX_SYMBOL","FILING_INDEX_DATE","FILING_REVISION_AMBIGUOUS","UNSUPPORTED_FILING_FORMAT"):
        return "INDEX_INVALID_OR_INCOMPLETE"
    return "DOCUMENT_SCOPE_OR_RECONCILIATION_INVALID"


def record_filing_attempt(db,table,isin,stamp,reason):
    if table not in FILING_TABLES:raise ValueError("UNSUPPORTED_FILING_CACHE")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_filing_diagnostics(
        lane TEXT NOT NULL,isin TEXT NOT NULL,attempted_at TEXT NOT NULL,reason TEXT NOT NULL,
        PRIMARY KEY(lane,isin))""")
    db.execute("INSERT OR REPLACE INTO nse_filing_diagnostics VALUES(?,?,?,?)",(table,isin,stamp,reason if reason in FILING_FAILURES else "AVAILABLE"))


def acquisition_diagnostics(connect,instant):
    """Aggregate cached receipts only, not eligibility or independent audit."""
    import sqlite3
    from . import nse_financial_filings
    from . import independent_valuation
    annual_links = (nse_financial_filings.annual_manifest(instant.astimezone(IST).date())
                    if nse_financial_filings.permitted() else {})
    out={"valuation_enabled":independent_valuation.permitted(),"lanes":{}}
    try:
        with closing(connect()) as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for lane,label,allowed,age in ((FILING_TABLES[0],"shareholding",permitted(),7),
                    (FILING_TABLES[1],"quarterly",nse_financial_filings.permitted(),1),
                    (FILING_TABLES[2],"annual",bool(annual_links) or nse_financial_filings.index_permitted(),30)):
                d={"enabled":allowed,"fresh_receipts":0,"attempt_counts":{},"failure_counts":{}}
                out["lanes"][label]=d
                if not allowed or lane not in tables:continue
                for r in db.execute(f"SELECT status,attempted_at FROM {lane}"):
                    if r["status"] in ("RUNNING","UNAVAILABLE","AVAILABLE"):
                        d["attempt_counts"][r["status"]]=d["attempt_counts"].get(r["status"],0)+1
                    if r["status"]=="AVAILABLE" and (instant-timedelta(days=age)).isoformat()<=r["attempted_at"]<=instant.isoformat():
                        d["fresh_receipts"]+=1
                if "nse_filing_diagnostics" in tables:
                    for r in db.execute(f"""SELECT d.reason FROM nse_filing_diagnostics d JOIN {lane} f
                        ON f.isin=d.isin AND f.attempted_at=d.attempted_at WHERE d.lane=? AND f.status='UNAVAILABLE'""",(lane,)):
                        if r[0] in FILING_FAILURES:d["failure_counts"][r[0]]=d["failure_counts"].get(r[0],0)+1
            return out
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,AttributeError):
        return {"status":"UNAVAILABLE","lanes":{}}


def refresh(snapshot,connect,instant,loader=load):
    if not snapshot.get("enabled") or not permitted():return False
    today=instant.astimezone(IST).date()
    from . import nse_financial_filings as financials
    with closing(connect()) as db:
        annual=(complementary_available(db,"nse_annual_financial_filings",instant,timedelta(days=7))
                if snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and financials.permitted() else set())
    targets,priority=targets_for(snapshot,instant,annual)
    stamp=instant.isoformat()
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        old={r["isin"]:r for r in db.execute("SELECT * FROM nse_pledge_filings")}
        blocked=db.execute("SELECT blocked_until FROM nse_pledge_filing_cooldown WHERE singleton=1").fetchone()
        if blocked and blocked[0]>stamp:return False
        # Publisher denials use the persisted global cooldown above. Individual
        # invalid documents keep their six-hour per-identity retry; do not stall
        # unrelated issuers. Preserve the normal 15-minute lane-wide cadence.
        if any(r["attempted_at"]>(instant-timedelta(seconds=INTERVAL)).isoformat() or
               r["status"]=="RUNNING" and r["attempted_at"]>(instant-timedelta(hours=1)).isoformat() for r in old.values()):return False
        due=sorted((i for i in targets if i not in old or old[i]["next_due"]<=stamp),key=lambda i:(old[i]["attempted_at"] if i in old else "",i))
        if not due:
            return any(i in old and old[i]["status"]=="AVAILABLE" and old[i]["attempted_at"]>=(instant-timedelta(hours=24)).isoformat() for i in targets)
        rotation=db.execute("SELECT priority_streak FROM nse_pledge_filing_rotation WHERE singleton=1").fetchone()
        streak=rotation[0] if rotation else 0
        preferred=[i for i in due if i in priority];broad=[i for i in due if i not in priority]
        pool=preferred if preferred and (not broad or streak<2) else broad
        quarterly=complementary_available(db,"nse_financial_filings",instant,timedelta(days=1))
        isin=min(pool,key=lambda i:issuer_queue_key(i,old[i]["attempted_at"] if i in old else "",
            priority,streak,annual,quarterly))
        db.execute("INSERT OR REPLACE INTO nse_pledge_filing_rotation VALUES(1,?)",(min(2,streak+1) if isin in priority else 0,))
        if snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and isin in old and old[isin]["status"]=="AVAILABLE":
            try:
                from . import capital_reconciliation
                prior=json.loads(old[isin]["payload"])
                prior_time=datetime.fromisoformat(old[isin]["attempted_at"])
                if prior.get("isin")==isin and prior_time.tzinfo is not None and prior_time<instant:
                    capital_reconciliation.retain(db,prior,prior_time)
            except (ValueError,TypeError,KeyError,AttributeError):pass
        db.execute("""INSERT INTO nse_pledge_filings VALUES(?,?,?,'RUNNING',NULL)
          ON CONFLICT(isin) DO UPDATE SET attempted_at=excluded.attempted_at,next_due=excluded.next_due,status='RUNNING',payload=NULL""",
          (isin,stamp,(instant+timedelta(hours=1)).isoformat()))
    result=None;publisher_block=None;reason=None;masked_lead=None
    try:
        result=loader(targets[isin],isin,today)
        if (result.get("isin")!=isin or not archive_url(result.get("source_url"))
            or not re.fullmatch(r"[a-f0-9]{64}",result.get("source_sha256","")) or not 0<=(today-date.fromisoformat(result["period"])).days<=150):
            raise ValueError("FILING_RESULT")
    except (ValueError,TypeError,KeyError,AttributeError,UnicodeError,httpx.HTTPError,OSError) as error:
        result=None;reason=filing_failure(error)
        if isinstance(error,MaskedShareholding):
            masked_lead={"isin":isin,"masked_directory_lead":error.lead}
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            deadline=instant+timedelta(hours=6)
            hint=error.response.headers.get("Retry-After","")
            try:
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:deadline=max(deadline,retry)
            except (ValueError,TypeError,OverflowError):pass
            publisher_block=deadline.isoformat()
    with closing(connect()) as db,db:
        _table(db)
        updated=db.execute("UPDATE nse_pledge_filings SET status=?,payload=?,next_due=? WHERE isin=? AND attempted_at=? AND status='RUNNING'",
           ("AVAILABLE" if result else "UNAVAILABLE",json.dumps(result or masked_lead,allow_nan=False) if result or masked_lead else None,
            (instant+timedelta(days=1) if result else instant+timedelta(hours=6)).isoformat(),isin,stamp)).rowcount
        if updated:
            record_filing_attempt(db,"nse_pledge_filings",isin,stamp,reason)
            if result and snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY":
                from . import capital_reconciliation
                capital_reconciliation.retain(db,result,instant)
        if publisher_block:
            db.execute("""INSERT INTO nse_pledge_filing_cooldown VALUES(1,?)
                ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(publisher_block,))
    return result is not None

def attach(snapshot,connect,instant):
    summary={"status":"DISABLED_OR_NOT_AUTHORIZED","notice":NOTICE,"matched_companies":0}
    snapshot["independent_pledge_filings"]=summary
    priority_items=list(identify_priority(snapshot)) if "sections" in snapshot else []
    for item,_ in priority_items:
        item.pop("independent_pledge_evidence",None)
        item.pop("recovered_shareholding_evidence",None)
    if not snapshot.get("enabled") or not permitted():return snapshot
    from . import shareholding_recovery
    recovered=shareholding_recovery.current(snapshot,connect,instant) if priority_items else {}
    for item,isin in priority_items:
        if isin in recovered:item["recovered_shareholding_evidence"]=recovered[isin]
    with closing(connect()) as db:
        _table(db)
        saved={r["isin"]:r for r in db.execute("SELECT * FROM nse_pledge_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
            ((instant-timedelta(days=7)).isoformat(),instant.isoformat()))}
    matched=set()
    retained={}
    today=instant.astimezone(IST).date()
    for item,isin in priority_items:
        if isin not in saved:continue
        try:
            row=saved[isin];e=json.loads(row["payload"])
            period=date.fromisoformat(e["period"])
            if (e["isin"]!=isin or not archive_url(e["source_url"])
                    or not re.fullmatch(r"[a-f0-9]{64}",e.get("source_sha256",""))
                    or quarter(period.strftime("%d-%b-%Y"),today)!=period):continue
        except (ValueError,TypeError,KeyError):continue
        status="REPORTED_QUARTERLY_DECLARATIONS" if e["source_url"].endswith(".xml") else "REPORTED_QUARTERLY_AGGREGATE"
        item["independent_pledge_evidence"]={**e,"retrieved_at":row["attempted_at"],"status":status,"notice":NOTICE}
        if snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY":
            from . import capital_reconciliation
            if isin not in retained:
                with closing(connect()) as db:
                    retained[isin]=capital_reconciliation.history(db,e,instant)
            if retained[isin]:item["independent_pledge_evidence"]["capital_observations"]=retained[isin]
        matched.add(isin)
    summary.update(status="REPORTED_FILINGS_AVAILABLE" if matched else "AWAITING_EVIDENCE",matched_companies=len(matched))
    return snapshot
