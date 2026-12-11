"""Publisher-index discovery and typed alternate-source observations.

No broker or AI dependency. Source-specific expiring local declarations are
not independent verification. Alternate observations do not confer eligibility.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit,unquote
from uuid import uuid4
from zoneinfo import ZoneInfo
from decimal import Decimal
import csv,io,json,os,re,stat,time
import httpx
from . import fund_local_evidence as local,research_documents

PATH=Path("/app/filing-reports/publisher-recovery.json")
from .publisher_scope import (VERSION,IST,MAX_INDEX,MAX_DOCUMENT,OBJECTIVES,HOSTS,STOCK,ISSUERS,AMCS,FUNDS,
    WATCH_SCOPE,SUCCESS_PACE_SECONDS,MAX_WATCH_LINKS,group_scope,shared_deal_scope,compatible,valid_url,load_json,validate_manifest)

def enabled():
    return os.getenv("ATLAS_TRUSTED_PUBLISHER_RECOVERY_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

# MoSPI's 2026 Category A policy expressly permits reuse of its own CPI
# and national accounts publications, including commercial reuse with attribution.
# https://www.mospi.gov.in/CopyrightPolicy ; https://mospi.gov.in/faq
# Only these two observed direct publication URLs are included. No site-wide
# scraping authorization, synthetic expiry date, grant file, or login bypass.
OPEN_MACRO_DOCUMENTS=(
    "https://mospi.gov.in/uploads/latestreleasesfiles/1794480048335-Press%20Release%20of%20CPI%20for%20October%202026%20.pdf",
    "https://mospi.gov.in/uploads/release_calendar/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf",
)
OPEN_POLICY="https://www.mospi.gov.in/CopyrightPolicy"

def published_terms_sources(instant,env=None):
    env=os.environ if env is None else env
    if (env.get("ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED","true").lower()!="true"
            or env.get("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()!="true"):
        return []
    # Dated seed documents cease acquisition when they age out of the existing
    # macro-context observation horizon. No repeated stale document retrieval.
    today=instant.astimezone(IST).date()
    released=(date(2026,11,12),date(2026,11,30))
    return [{"publisher":"MOSPI","objective":"MACRO_NUMERIC","identity":"MOSPI","url":url,
             "kind":"DOCUMENT","access_basis":"MOSPI_CATEGORY_A_PUBLICATION",
             "policy_url":OPEN_POLICY}
            for url,day in zip(OPEN_MACRO_DOCUMENTS,released)
            if 0<=(today-day).days<=100 and valid_url(url,"MOSPI")]

def _manifest_state(instant,path=None,*,inspect_disabled=False):
    # A custom manifest is isolated (including test and explicit operator
    # scopes); published-terms documents are a separate default source lane.
    public=published_terms_sources(instant) if path is None else []
    if not enabled() and not inspect_disabled:
        return public,"PUBLISHED_TERMS_SOURCES" if public else "DISABLED_OR_RIGHTS_NOT_CONFIRMED",0
    try:declared,status,expired=validate_manifest(load_json(path or PATH),instant)
    except FileNotFoundError:declared,status,expired=[],"MANIFEST_MISSING",0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):return [],"MANIFEST_INVALID",0
    keys={(r["publisher"],r["objective"],r["identity"],r["url"]) for r in declared}
    available=[*declared,*[r for r in public if (r["publisher"],r["objective"],r["identity"],r["url"]) not in keys]]
    return available,"PUBLISHED_TERMS_SOURCES" if public and not declared else status,expired

def manifest(instant,path=None):
    return _manifest_state(instant,path)[0]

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

def link_candidates(raw,row):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_INDEX:raise ValueError("INDEX_LIMIT")
    parser=Links();parser.feed(raw.decode("utf-8"));parser.close()
    out=[]
    for href,label in parser.links:
        if not isinstance(href,str) or len(href)>1000:continue
        url=urljoin(row["url"],href.replace(" ","%20"))
        if not valid_url(url,row["publisher"]):continue
        path=unquote(urlsplit(url).path).lower()
        if not path.endswith((".pdf",".csv",".xlsx",".html",".htm",".xml",".xbrl",".rss",".aspx")):continue
        exact_fiscal=False
        if row["publisher"]=="RELIANCE" and row["objective"]=="ANNUAL_AUDITED" and row["identity"]=="INE002A01018":
            from .issuer_fiscal_pdf import URL as reviewed_fiscal_url
            exact_fiscal=url==reviewed_fiscal_url
        if not exact_fiscal and not any(word in (label+" "+path.replace("-"," ").replace("_"," ")).casefold() for word in OBJECTIVES[row["objective"]]):continue
        if url!=row["url"]:out.append((url,label,path))
    return out

def discover(raw,row):
    return list(dict.fromkeys(url for url,_,_ in link_candidates(raw,row)))[:12]

def group_targets(report,grant,today):
    """Expand only current public research identities; no guessed URLs or symbols."""
    from . import publisher_formats
    out={}
    if grant["objective"] in STOCK:
        for r in report.get("stocks",[])[:100]:
            if not isinstance(r,dict) or r.get("qualified") is not False:continue
            i=r.get("isin");symbol=r.get("symbol")
            if isinstance(i,str) and compatible(grant["publisher"],grant["objective"],i):
                tokens=[i]
                if isinstance(symbol,str) and re.fullmatch(r"[A-Z0-9._&-]{4,50}",symbol):tokens.append(symbol)
                out[i]=tokens
    elif grant["objective"] in FUNDS:
        for group in report.get("funds",[])[:20]:
            if not isinstance(group,dict):continue
            for row in group.get("items",[])[:10]:
                if not isinstance(row,dict) or row.get("qualified") is not False:continue
                i=row.get("identifier")
                if not isinstance(i,str) or not compatible(grant["publisher"],grant["objective"],i):continue
                if target:=publisher_formats.scheme_identity(i,grant["publisher"],today):
                    out[i]=[i,target["isin_growth"],target["base_name"],target["scheme_name"]]
    return out

def discover_group(raw,row,targets):
    """A shared index may seed multiple exact targets, never assign a generic link."""
    out=[];seen=set()
    for url,label,path in link_candidates(raw,row):
        text=" ".join((label+" "+path.replace("_"," ").replace("-"," ")).casefold().split())
        matches=[]
        for identity,tokens in targets.items():
            if any(re.search(r"(?<![a-z0-9])"+re.escape(" ".join(t.casefold().split()))+r"(?![a-z0-9])",text) for t in tokens):
                matches.append(identity)
        # Multiple matches are ambiguous, even if one name is longer.
        if len(matches)==1 and (matches[0],url) not in seen:
            seen.add((matches[0],url));out.append((matches[0],url))
        if len(out)>=MAX_WATCH_LINKS:break
    return out

def announcement_attachment_leads(raw,row,targets,instant):
    """An explicitly scoped NSE CSV index may seed exact PDF children only."""
    from . import official_announcement_leads,dated_source_identity
    today=instant.astimezone(IST).date()
    matches={}
    for identity in sorted(targets)[:100]:
        if not compatible("NSE","COMPANY_ANNOUNCEMENT",identity):continue
        result=official_announcement_leads.parse(raw,identity,instant,dated_source_identity.read(identity,today))
        for event in result["events"]:
            url=event.get("attachment")
            if (isinstance(url,str) and url!=row["url"] and valid_url(url,"NSE")
                    and urlsplit(url).path.lower().endswith(".pdf")):
                matches.setdefault(url,set()).add(identity)
    # A document attributed to two issuers is not an exact issuer attachment.
    return [(next(iter(ids)),url) for url,ids in sorted(matches.items()) if len(ids)==1][:MAX_WATCH_LINKS]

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
    for g in grants:
        if (row["publisher"]!=g["publisher"] or row["objective"]!=g["objective"] or row["root_url"]!=g["url"]
                or not valid_url(row["url"],g["publisher"])):continue
        if shared_deal_scope(g["publisher"],g["objective"],g["identity"],g["kind"],g["url"]):
            if row["identity"]==WATCH_SCOPE and row["kind"]=="DOCUMENT" and row["url"]==g["url"]:return True
        elif group_scope(g["publisher"],g["objective"],g["identity"],g["kind"]):
            if row["kind"]=="INDEX" and row["identity"]==WATCH_SCOPE and row["url"]==g["url"]:return True
            if row["kind"]=="DOCUMENT" and row["url"]!=g["url"] and compatible(g["publisher"],g["objective"],row["identity"]):return True
        elif g.get("access_basis")=="MOSPI_CATEGORY_A_PUBLICATION":
            if row["identity"]==g["identity"] and row["url"]==g["url"] and row["kind"]=="DOCUMENT":return True
        elif row["identity"]==g["identity"] and (row["url"]==g["url"] or g["kind"]=="INDEX"):return True
    return False

def eligible(report,grants,today=None):
    from . import analyst_source_discovery
    wanted=set(analyst_source_discovery.targets(report))
    for r in report.get("stocks",[]):
        if isinstance(r,dict) and r.get("qualified") is False and isinstance(r.get("isin"),str):
            wanted.add((r["isin"],"CORPORATE_ACTION"))
            wanted.add((r["isin"],"COMPANY_ANNOUNCEMENT"))
            for objective in ("INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS","GOVERNANCE_FILING"):wanted.add((r["isin"],objective))
            wanted.add((r["isin"],"VALUATION_CAPITAL"))
            wanted.add((r["isin"],"SHARE_CAPITAL"))
    for group in report.get("funds",[]):
        for r in group.get("items",[]):
            if isinstance(r,dict) and r.get("qualified") is False and isinstance(r.get("identifier"),str):
                wanted.add((r["identifier"],"SCHEME_HOLDINGS"))
    # Explicitly authorized work continues even without a market shortlist.
    chosen=[g for g in grants if g["identity"]!=WATCH_SCOPE or group_targets(report,g,today or datetime.now(IST).date())]
    return sorted(chosen,key=lambda g:((g["identity"],g["objective"]) not in wanted and g["identity"]!=WATCH_SCOPE,g["publisher"],g["identity"],g["objective"]))

def claim(connect,grants,instant):
    stamp=instant.timestamp()
    with closing(connect()) as db,db:
        table(db);db.execute("BEGIN IMMEDIATE")
        db.executemany("""INSERT OR IGNORE INTO trusted_publisher_work
          (publisher,objective,identity,url,root_url,kind,due,status) VALUES(?,?,?,?,?,?,?,'PENDING')""",
          ((g["publisher"],g["objective"],g["identity"],g["url"],g["url"],g["kind"],stamp) for g in grants))
        if db.execute("SELECT 1 FROM trusted_publisher_work WHERE status='RUNNING' AND due>? LIMIT 1",(stamp,)).fetchone():return None
        keys=("publisher","objective","identity","url","root_url","kind")
        # Scope the queue to current roots before ordering. An old, revoked
        # backlog must not hide an authorized root behind an arbitrary LIMIT.
        roots=sorted({(g["publisher"],g["objective"],g["url"]) for g in grants})
        if not roots:return None
        placeholders=",".join("(?,?,?)" for _ in roots)
        params=tuple(v for root in roots for v in root)
        cursor=db.execute("""WITH allowed(publisher,objective,root_url) AS (VALUES """+placeholders+""")
           SELECT w.publisher,w.objective,w.identity,w.url,w.root_url,w.kind
           FROM trusted_publisher_work w JOIN allowed a ON a.publisher=w.publisher
              AND a.objective=w.objective AND a.root_url=w.root_url
           LEFT JOIN trusted_publisher_cooldown c ON c.publisher=w.publisher
           WHERE w.due<=? AND coalesce(c.until_at,0)<=?
           ORDER BY coalesce(w.attempted,0),CASE w.kind WHEN 'DOCUMENT' THEN 0 ELSE 1 END,w.url""",
           (*params,stamp,stamp))
        chosen=next((row for row in (dict(zip(keys,r)) for r in cursor) if active(row,grants)),None)
        cursor.close()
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
        if o in ("ANNUAL_AUDITED","QUARTERLY_FILING") and u.lower().endswith((".html",".htm")):
            out.update(status="TYPED_STATEMENT_RESEARCH_ONLY",observation=statement(raw,i,o,today))
        elif o in ("ANNUAL_AUDITED","QUARTERLY_FILING") and p in ("NSE","BSE") and u.lower().endswith((".xml",".xbrl")):
            from . import qsa_xbrl_statement
            # Exact reviewed selectors can resolve additional taxonomy concepts
            # and issuer identifiers; unreviewed observations remain leads.
            out["structured_filing_lead"]=qsa_xbrl_statement.capture(raw,out,today)
        elif o=="ANNUAL_AUDITED" and p=="RELIANCE" and raw.startswith(b"%PDF-"):
            from . import publisher_formats,issuer_fiscal_pdf
            if u==issuer_fiscal_pdf.URL:
                out.update(status=issuer_fiscal_pdf.STATUS,observation=publisher_formats.extract_document(raw,"RELIANCE_FISCAL_CASH",today))
        elif o=="VALUATION_CAPITAL" and p in ISSUERS and raw.startswith(b"%PDF-"):
            from . import audited_capital,nse_financial_filings
            periods=[d for d in (date(today.year,3,31),date(today.year-1,3,31)) if nse_financial_filings.annual_period(d,today)]
            for period in periods:
                try:note=audited_capital.parse_pdf(raw,ISSUERS[p][1],period)
                except ValueError:continue
                out.update(status="AUDITED_CAPITAL_CANDIDATE",observation=note);break
        elif o=="SHARE_CAPITAL" and p=="RELIANCE" and raw.startswith(b"%PDF-"):
            from . import publisher_formats
            out.update(status="REPORTED_AGGREGATE_CAPITAL_RESEARCH_ONLY",observation=publisher_formats.extract_document(raw,"RELIANCE_SHARE_AGGREGATE",today))
        elif o=="SHARE_CAPITAL" and u.lower().endswith((".html",".htm")):
            from . import publisher_formats
            observation=publisher_formats.share_html(raw,i,today,require_capital=False)
            out.update(status="TYPED_SHARE_CAPITAL_CANDIDATE" if observation.get("share_capital") else "TYPED_OWNERSHIP_AGGREGATE_RESEARCH_ONLY",observation=observation)
        elif o=="QUARTERLY_FILING" and p=="INFOSYS" and raw.startswith(b"%PDF-"):
            from . import publisher_formats
            out.update(status="ISSUER_PDF_QUARTER_RESEARCH_ONLY",observation=publisher_formats.extract_document(raw,"INFOSYS_QUARTER",today))
        elif o=="EXPIRY_CONTEXT" and p=="NSE" and u.lower().endswith(".csv.zip"):
            from . import finsight_expiry
            out.update(status=finsight_expiry.STATUS,observation=finsight_expiry.parse(raw,u,today))
        elif o=="GOVERNANCE_FILING" and p in ("NSE","BSE") and u.lower().endswith((".html",".htm")):
            from . import finsight_governance as g
            out.update(status=g.STATUS,observation=g.parse(raw,i,today))
        elif o=="INSIDER_DISCLOSURE" and p=="NSE" and u.lower().endswith((".html",".htm")):
            from . import finsight_disclosures as d
            out.update(status=d.PIT,observation=d.pit_html(raw,i,today))
        elif o=="COMPANY_ANNOUNCEMENT" and p in ("BSE","NSE") and raw.startswith(b"%PDF-"):
            from . import finsight_disclosures as d,publisher_formats
            out.update(status=d.BSE if p=="BSE" else d.NSE_PDF,observation=publisher_formats.extract_document(raw,p+"_ANNOUNCEMENT",today,isin=i))
        elif o in ("BULK_DEALS","BLOCK_DEALS") and p=="NSE" and u.lower().endswith(".csv"):
            from . import finsight_disclosures as d
            from . import dated_source_identity
            if shared_deal_scope(p,o,i,row["kind"],u):
                # One authorized daily file, not a request for every company.
                targets=group_targets(report,row,today)
                from hashlib import sha256 as rank
                order=sorted(targets,key=lambda k:rank((today.isoformat()+k).encode()).hexdigest())[:12]
                values={k:d.deals_csv(raw,k,today,o.split("_")[0],dated_source_identity.read(k,today)) for k in order}
                out.update(status=d.SHARED_DEALS,observation={"by_isin":values,"qualified":False})
            else:
                out.update(status=d.DEALS,observation=d.deals_csv(raw,i,today,o.split("_")[0],dated_source_identity.read(i,today)))
        elif o=="COMPANY_ANNOUNCEMENT" and p=="NSE" and u.lower().endswith(".csv"):
            from . import official_announcement_leads
            from . import dated_source_identity
            out.update(status=official_announcement_leads.STATUS,observation=official_announcement_leads.parse(raw,i,instant,dated_source_identity.read(i,today)))
        elif o=="CORPORATE_ACTION" and p=="BSE" and u.lower().endswith(".csv"):
            from . import official_bse_actions
            out.update(status=official_bse_actions.STATUS,observation=official_bse_actions.parse(raw,i,today))
        elif o=="MACRO_NUMERIC":
            from . import publisher_formats
            if p=="RBI" and not raw.startswith(b"%PDF-"):
                values=publisher_formats.rbi_policy(raw,instant)
            elif p=="MOSPI" and raw.startswith(b"%PDF-"):
                values=publisher_formats.extract_document(raw,"MOSPI_MACRO",today)
                # Respect published 16:00 IST embargo; exact date is in the PDF.
                if any(v["published_on"]==today.isoformat() for v in values) and instant.astimezone(IST).hour<16:raise ValueError("RELEASE_EMBARGO")
            else:raise ValueError("MACRO_FORMAT")
            out.update(status="TYPED_MACRO_OBSERVATIONS",observation={"events":values})
        elif o=="MARKET_CONTEXT" and (u.lower().endswith((".xml",".rss")) or raw.lstrip().startswith(b"<?xml")):
            from . import publisher_integration
            out.update(status="DATED_PUBLISHER_RELEASES",observation={"events":publisher_integration.parse_rss(raw,p,instant)})
        elif o=="BENCHMARK_TRI" and u.lower().endswith(".csv"):
            out.update(status="GROSS_TRI_CANDIDATE",observation={"benchmark":i,"points":parse_tri(raw,today)})
        elif o in ("SCHEME_TER","SCHEME_HOLDINGS") and (u.lower().endswith((".csv",".xlsx")) or raw.startswith(b"PK\x03\x04")):
            from . import publisher_formats
            target=publisher_formats.scheme_identity(i,p,today)
            if target:
                if raw.startswith(b"PK\x03\x04"):
                    value=publisher_formats.extract_document(raw,"FUND_XLSX",today,objective=o,target=target)
                else:value=fund_csv(raw,o,i,target["isin_growth"],today)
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
    grants=eligible(report,manifest(instant),instant.astimezone(IST).date())
    if not grants:return False
    row=claim(connect,grants,instant)
    if not row:return False
    stamp=instant.timestamp();result=None;leads=[];reason=None;delay=timedelta(hours=6)
    publisher_delay=None
    shared=row["identity"]==WATCH_SCOPE and row["kind"]=="INDEX"
    try:
        if not active(row,manifest(instant)):raise ValueError("GRANT_EXPIRED")
        raw=loader(row["url"],row["publisher"],MAX_INDEX if row["kind"]=="INDEX" else MAX_DOCUMENT)
        if row["kind"]=="INDEX":
            if (row["publisher"]=="NSE" and row["objective"]=="COMPANY_ANNOUNCEMENT"
                    and urlsplit(row["url"]).path.lower().endswith(".csv")):
                targets=group_targets(report,row,instant.astimezone(IST).date()) if shared else {row["identity"]:[]}
                leads=announcement_attachment_leads(raw,row,targets,instant)
            else:
                leads=discover_group(raw,row,group_targets(report,row,instant.astimezone(IST).date())) if shared else [(row["identity"],u) for u in discover(raw,row)]
            result={"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"status":"INDEX_LEADS_ONLY" if leads else "INDEX_NO_EXACT_LEADS","links":[u for _,u in leads],
                     "qualified":False,"retrieved_at":instant.isoformat()}
        else:result=receipt(raw,row,instant,report)
    except httpx.HTTPStatusError as ex:
        _,reason,block=research_documents.retry(ex,instant,0)
        if block:
            delay=max(delay,block-instant);publisher_delay=delay
    except (httpx.HTTPError,OSError):reason="TRANSPORT_FAILED"
    except (ValueError,TypeError,KeyError,UnicodeError):reason="DOCUMENT_REJECTED"
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if not active(row,manifest(instant)):result=None;leads=[];reason="GRANT_EXPIRED"
        changed=db.execute("""UPDATE trusted_publisher_work SET status=?,receipt=?,reason=?,due=?,token=NULL
           WHERE publisher=? AND objective=? AND identity=? AND url=? AND root_url=? AND token=?""",
           ("AVAILABLE" if result else "UNAVAILABLE",json.dumps(result,allow_nan=False) if result else None,reason,
            stamp+(timedelta(hours=6 if row["kind"]=="INDEX" else 12) if result else delay).total_seconds(),*key(row),row["token"])).rowcount
        if changed!=1:return False
        if result and row["publisher"]=="BSE" and row["objective"]=="CORPORATE_ACTION":
            from . import official_bse_actions
            official_bse_actions.retain(db,row,result)
        # Unsupported document formats are row failures, not evidence of a
        # publisher-wide outage. Preserve normal pacing for other authorized
        # documents; transport failures and explicit denials retain cooldowns.
        pace=(SUCCESS_PACE_SECONDS if result or reason=="DOCUMENT_REJECTED"
              else (publisher_delay or delay).total_seconds())
        db.execute("INSERT OR REPLACE INTO trusted_publisher_cooldown VALUES(?,?)",(row["publisher"],stamp+pace))
        if result and row["kind"]=="INDEX":
            db.executemany("""INSERT OR IGNORE INTO trusted_publisher_work
               (publisher,objective,identity,url,root_url,kind,due,status) VALUES(?,?,?,?,?,'DOCUMENT',?,'PENDING')""",
               ((row["publisher"],row["objective"],identity,u,row["root_url"],stamp) for identity,u in leads))
            # Shared indexes route only exact links. Retain previously observed
            # children until they expire naturally; do not erase a different
            # explicit source grant that happens to use the same root URL.
            if shared:
                return result is not None
            stale=[r[0] for r in db.execute("""SELECT url FROM trusted_publisher_work WHERE publisher=? AND objective=?
                 AND identity=? AND root_url=? AND kind='DOCUMENT' AND status<>'RUNNING'""",
                 (row["publisher"],row["objective"],row["identity"],row["root_url"])) if r[0] not in {u for _,u in leads}]
            db.executemany("""DELETE FROM trusted_publisher_work WHERE publisher=? AND objective=? AND identity=? AND root_url=? AND url=?""",
                           ((row["publisher"],row["objective"],row["identity"],row["root_url"],u) for u in stale))
    return result is not None

def current(connect,instant,*,limit=30):
    grants=manifest(instant);out={"status":"DISABLED_OR_NOT_AUTHORIZED" if not grants else "AWAITING_EVIDENCE",
         "configured_sources":len(grants),"counts":{},"receipts":[],"qualified":False}
    _,manifest_status,expired=_manifest_state(instant)
    out.update(manifest_status=manifest_status,expired_declarations=expired)
    if not grants:return out
    coverage={o:{"configured_roots":0,"fresh_typed":0,"partial_typed":0,"receipt_only":0,"failed":0,"pending":0,"stale":0} for o in sorted(OBJECTIVES)}
    # A configured declaration with no worker row is pending, not a silent zero.
    roots={(g["publisher"],g["objective"],g["identity"],g["url"],g["url"]) for g in grants}
    for g in grants:coverage[g["objective"]]["configured_roots"]+=1
    for _,o,_,_,_ in roots:coverage[o]["pending"]+=1
    out["objective_coverage"]=coverage
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='trusted_publisher_work' AND type='table'").fetchone():return out
        keys=("publisher","objective","identity","url","root_url","kind","status","receipt","reason")
        # Match active root scope before the bounded receipt read. Revoked
        # documents must not displace fresh authorized issuer evidence.
        scopes=sorted({(g["publisher"],g["objective"],g["url"]) for g in grants})
        placeholders=",".join("(?,?,?)" for _ in scopes)
        params=tuple(v for scope in scopes for v in scope)
        rows=[dict(zip(keys,r)) for r in db.execute("""WITH allowed(publisher,objective,root_url) AS (VALUES """+placeholders+""")
           SELECT w.publisher,w.objective,w.identity,w.url,w.root_url,w.kind,w.status,w.receipt,w.reason
           FROM trusted_publisher_work w JOIN allowed a ON a.publisher=w.publisher
              AND a.objective=w.objective AND a.root_url=w.root_url
           ORDER BY w.attempted DESC LIMIT 4000""",params)]
    for row in rows:
        if not active(row,grants):continue
        if key(row) in roots:coverage[row["objective"]]["pending"]-=1
        state=row["reason"] or row["status"]
        out["counts"][state]=out["counts"].get(state,0)+1
        if row["status"]!="AVAILABLE" or not row["receipt"]:
            coverage[row["objective"]]["failed" if row["status"]=="UNAVAILABLE" else "pending"]+=1
            continue
        try:
            value=json.loads(row["receipt"]);captured=datetime.fromisoformat(value["retrieved_at"])
            if not instant-timedelta(hours=24)<=captured<=instant or value["qualified"] is not False:
                if row["kind"]=="DOCUMENT":coverage[row["objective"]]["stale"]+=1
                continue
            if row["kind"]=="DOCUMENT" and value.get("identity")==row["identity"] and value.get("url")==row["url"]:
                out["receipts"].append({**value,"root_url":row["root_url"]})
                accepted={"ANNUAL_AUDITED":{"TYPED_STATEMENT_RESEARCH_ONLY"},"QUARTERLY_FILING":{"TYPED_STATEMENT_RESEARCH_ONLY"},
                    "VALUATION_CAPITAL":{"AUDITED_CAPITAL_CANDIDATE"},"SHARE_CAPITAL":{"TYPED_SHARE_CAPITAL_CANDIDATE"},
                    "SCHEME_TER":{"TYPED_FUND_DISCLOSURE_CANDIDATE"},"SCHEME_HOLDINGS":{"TYPED_FUND_DISCLOSURE_CANDIDATE"},
                    "SCHEME_MANDATE":{"MANDATE_CHANGE_CANDIDATE"},"BENCHMARK_TRI":{"GROSS_TRI_CANDIDATE"},
                    "MARKET_CONTEXT":{"DATED_PUBLISHER_RELEASES"},"MACRO_NUMERIC":{"TYPED_MACRO_OBSERVATIONS"},
                     "CORPORATE_ACTION":{"BSE_EXACT_ACTION_OBSERVATIONS"}}
                from . import finsight_disclosures as fd, finsight_governance as fg, finsight_expiry as fe, official_announcement_leads as fa
                observation=value.get("observation") or {}
                # New typed lanes: require populated observations, not an empty response.
                if row["objective"]=="GOVERNANCE_FILING" and type((observation.get("declarations") or {}).get("compliance_report")) is bool:accepted["GOVERNANCE_FILING"]={fg.STATUS}
                if row["objective"]=="INSIDER_DISCLOSURE" and observation.get("rows"):accepted["INSIDER_DISCLOSURE"]={fd.PIT}
                if row["objective"] in ("BULK_DEALS","BLOCK_DEALS") and (observation.get("rows") or any(v.get("rows") for v in (observation.get("by_isin") or {}).values() if isinstance(v,dict))):accepted[row["objective"]]={fd.DEALS,fd.SHARED_DEALS}
                if row["objective"]=="COMPANY_ANNOUNCEMENT" and (observation.get("events") or observation.get("document_date") and observation.get("subject")):accepted["COMPANY_ANNOUNCEMENT"]={fa.STATUS,fd.BSE,fd.NSE_PDF}
                if row["objective"]=="EXPIRY_CONTEXT" and observation.get("observed_expiry") is True:accepted["EXPIRY_CONTEXT"]={fe.STATUS}
                kind="receipt_only"
                if isinstance(value.get("observation"),dict):
                    kind="fresh_typed" if value["status"] in accepted.get(row["objective"],set()) else "partial_typed"
                coverage[row["objective"]][kind]+=1
        except (ValueError,TypeError,KeyError):continue
    if out["receipts"]:out["status"]="RESEARCH_RECEIPTS_AVAILABLE"
    if limit is not None:out["receipts"]=out["receipts"][:limit]
    return out


def comparable(receipt):
    """Compare identical economic fields, not byte hashes across publishers."""
    from math import isfinite
    def number(v):
        return type(v) in (int,float) and isfinite(v) and abs(v)<=1e15
    try:
        v=receipt["observation"];o=receipt["objective"];i=receipt["identity"]
        if receipt.get("qualified") is not False or not isinstance(v,dict):return None
        if o in ("ANNUAL_AUDITED","QUARTERLY_FILING"):
            if v["isin"]!=i or v["scope"]!="CONSOLIDATED" or v["units"]!="INR_CRORE":return None
            block=v["year_to_date" if o=="ANNUAL_AUDITED" else "quarter"]
            fields={k:block[k] for k in ("revenue","total_income","profit_before_tax","total_tax","net_profit","owners_profit") if number(block.get(k))}
            tolerance=1.0 if receipt.get("status")=="ISSUER_PDF_QUARTER_RESEARCH_ONLY" else .02
            return (i,o,local.day(v["period"]).isoformat()),fields,tolerance
        if o=="SHARE_CAPITAL":
            from .integrated_valuation import capital_counts
            if v["isin"]!=i:return None
            fields=capital_counts(v["share_capital"])
            return (i,o,local.day(v["period"]).isoformat()),fields,0.0
        if o=="SCHEME_TER":
            if str(v["scheme_code"])!=i or not re.fullmatch(r"INF[A-Z0-9]{9}",v["isin_growth"]) or not number(v["ter_percent"]):return None
            return (i,o,local.day(v["ter_date"]).isoformat(),v["isin_growth"]),{"ter_percent":v["ter_percent"]},.0002
        if o=="SCHEME_HOLDINGS":
            if str(v["scheme_code"])!=i:return None
            fields={r["isin"]:r["weight_percent"] for r in v["holdings"] if number(r["weight_percent"])}
            return (i,o,local.day(v["portfolio_date"]).isoformat(),v["isin_growth"]),fields,.0002
        if o=="BENCHMARK_TRI" and v["benchmark"]==i:
            fields={r["date"]:r["tri"] for r in v["points"] if number(r["tri"])}
            return (i,o,"GROSS_TRI"),fields,.000001
    except (ValueError,TypeError,KeyError,AttributeError):return None
    return None

def reconcile(receipts,native=()):
    """Only matched identity, basis and dated fields are comparable.

    A matching subset is not a statement or portfolio completeness claim.
    Identical document hashes never count as independent corroboration.
    """
    groups={}
    for row in [*receipts,*native]:
        item=comparable(row)
        if item:
            key,fields,tolerance=item
            if fields:groups.setdefault(key,[]).append((row,fields,tolerance))
    out=[]
    for key,group in sorted(groups.items()):
        # At least one alternate receipt must be present; native-only groups
        # are already handled by the existing qualification pipeline.
        if not any(row.get("publisher")!="NATIVE" for row,_,_ in group):continue
        matched=set();conflicts=set();independent=set()
        for index,(a,first,tolerance) in enumerate(group):
            for b,second,other_tolerance in group[index+1:]:
                if a.get("sha256")==b.get("sha256"):continue
                for field in first.keys() & second.keys():
                    allowed=max(tolerance,max(abs(first[field]),abs(second[field]))*1e-8) if key[1]=="BENCHMARK_TRI" else max(tolerance,other_tolerance)
                    if abs(first[field]-second[field])>allowed:conflicts.add(field)
                    else:matched.add(field)
                    independent.update((a["sha256"],b["sha256"]))
        status="CONFLICT_REVIEW" if conflicts else "MATCHED_REPORTED_FIELDS" if matched else "AWAITING_COMPARABLE_SOURCE"
        out.append({"identity":key[0],"objective":key[1],"period":key[2],
                    "status":status,"matched_fields":len(matched-conflicts),
                    "conflicting_fields":sorted(conflicts)[:30],"distinct_comparable_document_hashes":len(independent),
                    "qualified":False,"notice":"Reported-field comparison only; not independent audit, complete coverage or approval."})
    return out

def native_observations(report,snapshot,instant):
    """Read existing already-authorized evidence, never initiate another fetch."""
    from . import company_reports,nse_financial_filings
    native=[]
    if nse_financial_filings.permitted():
        seen=set()
        for _,row in company_reports.entries(snapshot):
            for field,objective,age in (("independent_annual_financial_evidence","ANNUAL_AUDITED",30),
                                        ("independent_financial_evidence","QUARTERLY_FILING",7)):
                try:
                    v=row[field];digest=v["source_sha256"];stamp=datetime.fromisoformat(v["retrieved_at"])
                    if (v["isin"]!=row["isin"] or not re.fullmatch(r"[a-f0-9]{64}",digest)
                        or stamp.tzinfo is None or not instant-timedelta(days=age)<=stamp<=instant
                        or not nse_financial_filings.valid_url(v["source_url"])):continue
                    key=(v["isin"],objective,digest)
                    if key in seen:continue
                    seen.add(key);native.append({"publisher":"NATIVE","identity":v["isin"],"objective":objective,
                                              "sha256":digest,"qualified":False,"observation":v})
                except (KeyError,ValueError,TypeError,AttributeError):continue
    # Native fee evidence must retain an actual document hash before it can
    # participate in this document-level comparison.
    return native

def attach(report,snapshot,connect,instant):
    data=current(connect,instant,limit=None)
    observations=data["receipts"]
    data["reconciliation"]=reconcile(observations,native_observations(report,snapshot,instant)) if observations else []
    # Keep complete payloads in the evidence ledger. Expose bounded review
    # summaries rather than thousands of historical points or holdings rows.
    for value in observations:
        value.pop("root_url",None)
        lead=value.get("structured_filing_lead")
        if isinstance(lead,dict):
            value["structured_filing_lead"]={**lead,"concept_candidates":lead.get("concept_candidates",[])[:40],"display_truncated":len(lead.get("concept_candidates",[]))>40}
        v=value.get("observation")
        if not isinstance(v,dict):continue
        if value.get("status")=="BSE_EXACT_ACTION_OBSERVATIONS":
            value["observation"]={k:x for k,x in v.items() if k!="events"}
            value["observation"]["positive_event_count"]=len(v["events"])
        elif value.get("status")=="OFFICIAL_SHARED_DEAL_FILE":
            # Retain full typed observations only in the ledger, not overview.
            by_isin=v.get("by_isin",{})
            value["observation"]={"issuer_count":len(by_isin),"populated_issuer_count":sum(bool(x.get("rows")) for x in by_isin.values() if isinstance(x,dict)),"qualified":False}
        elif "points" in v:
            points=v["points"];value["observation"]={"benchmark":v["benchmark"],"point_count":len(points),
                "first_date":points[0]["date"],"last_date":points[-1]["date"]}
        elif "holdings" in v:
            value["observation"]={k:item for k,item in v.items() if k!="holdings"}
            value["observation"]["holding_count"]=len(v["holdings"])
    data["receipts"]=observations[:30]
    report["trusted_publisher_recovery"]=data
    for row in [*report.get("stocks",[]),*[r for g in report.get("funds",[]) for r in g.get("items",[])]]:
        if not isinstance(row,dict):continue
        identity=row.get("isin") or row.get("identifier")
        if not identity:continue
        rows=[v for v in data["reconciliation"] if v["identity"]==identity]
        if rows:
            prior=row.get("alternate_source_review") or {}
            conflict=prior.get("status")=="CONFLICT_REVIEW" or any(v["status"]=="CONFLICT_REVIEW" for v in rows)
            row["alternate_source_review"]={"status":"CONFLICT_REVIEW" if conflict else "RESEARCH_ONLY","findings":rows,"qualified":False}
    return data
