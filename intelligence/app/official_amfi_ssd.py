"""Exact identity extraction from operator-authorized AMFI Scheme Summary PDFs.

No guessing document URLs, AMC IDs, scheme names, or expense data. The existing
TER collector owns permissions and its shared publisher request budget. PDF
extraction runs in a bounded subprocess; unsupported layouts fail closed.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import csv,io,json,os,re,sqlite3,stat,subprocess,sys,time
import httpx
from . import nav_catalog, fund_local_evidence as local
from .entitlement_registry import within_source_grant
from .fund_categories import LABELS

MAX_BYTES=2_000_000
DIRECTORY_URL="https://raw.githubusercontent.com/captn3m0/india-mutual-funds-info/main/amfi_funds.csv"
CORE_CATEGORIES=("LARGE_CAP","MID_CAP","SMALL_CAP")
VERSION="AMFI-SSD-SOURCES-1"
DIRECT_GROWTH=r"Direct\s*(?:Plan\s*)?[-–:]\s*Growth(?:\s*Option)?"
FIELD_SEPARATOR=r"\s*[-–:]\s*"
PARSER_FAILURES=frozenset({"SSD_DIRECT_IDENTITY","SSD_SEBI_CODE","SSD_ISIN","SSD_PDF","SSD_PAGES"})
def valid_url(url):
    if not isinstance(url,str) or len(url)>200:return False
    p=urlsplit(url)
    return p.scheme=="https" and p.netloc=="portal.amfiindia.com" and not p.query and not p.fragment and bool(re.fullmatch(r"/spages/SSD_[0-9]{1,10}\.pdf",p.path))

def sources(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=250000:raise ValueError("SSD_MANIFEST")
        raw=f.read(250001);after=os.fstat(f.fileno())
        if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size:raise ValueError("SSD_MANIFEST_CHANGED")
    value=json.loads(raw,object_pairs_hook=local.unique)
    rows=value["sources"]
    if value.get("schema")!=VERSION or value.get("authorization_attested") is not True or not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError("SSD_MANIFEST_SCHEMA")
    out={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"amc_id","url"} or type(row["amc_id"]) is not int or not 1<=row["amc_id"]<=10000 or not valid_url(row["url"]) or row["url"] in out:raise ValueError("SSD_MANIFEST_IDENTITY")
        out[row["url"]]=row["amc_id"]
    return out

def parse_text(text,*,expected=()):
    if not isinstance(text,str) or not 0<len(text)<=250000:raise ValueError("SSD_TEXT_LIMIT")
    # Numbered summary tables and repeated labelled rows. Restrict values to
    # their explicitly named fields; never take arbitrary codes from prose.
    lines=text.splitlines()
    fields={"isin":[],"amfi":[],"sebi":[]}
    active=None
    labels=(("isin",r"ISINs?"),("amfi",r"AMFI Codes?(?:\s*\(To be phased out\))?"),("sebi",r"SEBI Codes?"))
    for line in lines:
        m=None
        for kind,label in labels:
            m=re.match(r"^\s*(?:\d{1,2}\s+)?"+label+r"\s*[:|]?\s+(.*)$",line,re.I)
            if m:
                active=kind;fields[kind].append(m[1]);break
            if re.fullmatch(r"\s*(?:\d{1,2}\s+)?"+label+r"\s*[:|]?\s*",line,re.I):
                active=kind;fields[kind].append("");m=True;break
        if m:continue
        if re.match(r"^\s*\d{1,2}\s+[A-Za-z]",line) or re.match(r"^\s*(?:Minimum|Maximum|SIP|Investment Amount)",line,re.I):
            active=None
        if active:
            fields[active][-1]+=" "+line.strip()
    def direct(field,pattern):
        # The publisher uses both label-first and identifier-first entries.
        # An identifier-first entry must be bounded by list delimiters.
        value=" ".join(fields[field])
        matches=set(re.findall(r"\b"+DIRECT_GROWTH+FIELD_SEPARATOR+"("+pattern+r")(?![A-Za-z0-9])",value,re.I))
        reverse=re.compile(r"\s*("+pattern+")"+FIELD_SEPARATOR+DIRECT_GROWTH+r"\s*",re.I)
        for entry in re.split(r"[,;]",value):
            if found:=reverse.fullmatch(entry):
                matches.add(found[1])
        if len(matches)>1:raise ValueError("SSD_DIRECT_IDENTITY")
        return next(iter(matches),None)
    isin_pattern=r"INF[A-Z0-9]{9}"
    code_pattern=r"[1-9][0-9]{5,8}"
    isin=direct("isin",isin_pattern)
    code=direct("amfi",code_pattern)
    if (not isin or not code) and len(expected)==1:
        # Some PDFs publish only the scheme's complete identifier lists.
        # Require the pair already established by exact official NAV identity.
        # List position alone cannot identify the Direct Growth plan.
        def listed(field,pattern):
            if len(fields[field])!=1:return set()
            tokens=[v.strip() for v in re.split(r"[,;]","".join(fields[field]).strip().rstrip(",;"))]
            return set(tokens) if len(tokens)==len(set(tokens)) and all(re.fullmatch(pattern,v) for v in tokens) else set()
        isins=listed("isin",isin_pattern)
        codes=listed("amfi",code_pattern)
        exact_code,exact_isin=next(iter(expected))
        # If one field is explicitly labelled, the other may be a complete
        # identifier list. Only the independently established exact NAV pair
        # can bridge the missing label; conflicting labelled values fail.
        if not isin and not code and len(isins)==len(codes) and exact_isin in isins and str(exact_code) in codes:
            isin,code=exact_isin,str(exact_code)
        elif isin==exact_isin and not code and str(exact_code) in codes:
            code=str(exact_code)
        elif code==str(exact_code) and not isin and exact_isin in isins:
            isin=exact_isin
    if not isin or not code:raise ValueError("SSD_DIRECT_IDENTITY")
    # The subprocess receives JSON arrays rather than Python tuples.
    if expected and not any(c==int(code) and i==isin for c,i in expected):
        raise ValueError("SSD_DIRECT_IDENTITY")
    codes={re.sub(r"\s*/\s*","/",value.strip()) for value in fields["sebi"]}
    if len(codes)!=1:raise ValueError("SSD_SEBI_CODE")
    sebi=next(iter(codes))
    if not re.fullmatch(r"[A-Z0-9]+(?:/[A-Z0-9]+){5,9}",sebi) or len(sebi)>120:raise ValueError("SSD_SEBI_CODE")
    if not re.fullmatch(r"INF[A-Z0-9]{9}",isin):raise ValueError("SSD_ISIN")
    return {"nsdl_scheme_code":sebi,"scheme_code":int(code),"isin_growth":isin,"plan":"DIRECT","option":"GROWTH"}

def _extract(raw,*,expected=()):
    from pypdf import PdfReader
    if not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):raise ValueError("SSD_PDF")
    pdf=PdfReader(io.BytesIO(raw),strict=True)
    if pdf.is_encrypted or not 1<=len(pdf.pages)<=12:raise ValueError("SSD_PAGES")
    # Some publisher PDFs encode the numbered table in reading order rather
    # than visual layout. Both extractions use the same exact identity parser,
    # and a disagreement is never resolved by picking the preferred result.
    results=[];failure="SSD_EXTRACTION_FAILED"
    for mode in ("layout","plain"):
        try:
            result=parse_text("\n".join(page.extract_text(extraction_mode=mode) for page in pdf.pages),expected=expected)
            results.append(result)
        except (ValueError,TypeError,AttributeError) as error:
            if str(error) in PARSER_FAILURES:failure=str(error)
    if not results:raise ValueError(failure)
    if any(result!=results[0] for result in results[1:]):raise ValueError("SSD_DIRECT_IDENTITY")
    return results[0]

def parse_pdf(raw,*,expected=()):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):raise ValueError("SSD_PDF")
    # One exact public scheme identity from the validated NAV crosswalk.
    identity=list(expected) if len(expected)==1 else []
    p=subprocess.run([sys.executable,"-m","app.official_amfi_ssd",json.dumps(identity)],input=raw,
                     stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15,check=False)
    if p.returncode or not 0<len(p.stdout)<=2048:raise ValueError("SSD_EXTRACTION_FAILED")
    result=json.loads(p.stdout,object_pairs_hook=local.unique)
    if isinstance(result,dict) and result.get("error") in PARSER_FAILURES and set(result)=={"error"}:
        raise ValueError(result["error"])
    if not isinstance(result,dict) or set(result)!={"nsdl_scheme_code","scheme_code","isin_growth","plan","option"}:
        raise ValueError("SSD_EXTRACTION_FAILED")
    return result

def fetch(url):
    if not valid_url(url):raise ValueError("SSD_URL")
    deadline=time.monotonic()+30;raw=bytearray()
    with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",url,headers={"Accept":"application/pdf","User-Agent":"ATLAS-Research/1.0"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if time.monotonic()>deadline or len(raw)+len(chunk)>MAX_BYTES:raise ValueError("SSD_DOWNLOAD_LIMIT")
                raw.extend(chunk)
    return bytes(raw)

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ssd(
      url TEXT PRIMARY KEY,amc_id INTEGER NOT NULL,attempted_at REAL NOT NULL,
      status TEXT NOT NULL,source_hash TEXT,payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_cooldown(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),until REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ter_attempt(
      amc_id INTEGER PRIMARY KEY,attempted_at REAL NOT NULL,next_due REAL NOT NULL,status TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ssd_rotation(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ssd_diagnostics(
      url TEXT PRIMARY KEY,attempted_at REAL NOT NULL,reason TEXT NOT NULL)""")

def permitted():
    return (within_source_grant("AMFI_TER")
            and os.getenv("ATLAS_MF_AMFI_TER_AUTO_ENABLED","false").lower()=="true"
            and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true")

def automatic_permitted():
    from . import fund_disclosures
    return permitted() and fund_disclosures.permitted()


def directory_rows(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError("SSD_DIRECTORY_SIZE")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    if reader.fieldnames!=["AMC_ID","MF_ID","MF_NAME"]:raise ValueError("SSD_DIRECTORY_SCHEMA")
    found={};conflict=set()
    for index,row in enumerate(reader,1):
        if index>30000 or None in row or any(v is None for v in row.values()):raise ValueError("SSD_DIRECTORY_ROWS")
        a,f=row["AMC_ID"],row["MF_ID"]
        if not re.fullmatch(r"[1-9][0-9]{0,3}",a) or not re.fullmatch(r"[1-9][0-9]{0,9}",f):raise ValueError("SSD_DIRECTORY_ID")
        if f in found and found[f]!=int(a):conflict.add(f)
        found[f]=int(a)
    if not found:raise ValueError("SSD_DIRECTORY_EMPTY")
    return {f:a for f,a in found.items() if f not in conflict}


def _directory_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ssd_directory(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),attempted_at REAL NOT NULL,
        status TEXT NOT NULL,source_hash TEXT,payload TEXT)""")


def fetch_directory():
    raw=bytearray();deadline=time.monotonic()+25
    with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",DIRECTORY_URL,headers={"Accept":"text/csv,text/plain","User-Agent":"ATLAS-Research/1.0"}) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if time.monotonic()>deadline or len(raw)+len(chunk)>MAX_BYTES:raise ValueError("SSD_DIRECTORY_LIMIT")
                raw.extend(chunk)
    return bytes(raw)


def refresh_directory(instant,loader=fetch_directory):
    if not automatic_permitted():return False
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db);_directory_table(db);db.execute("BEGIN IMMEDIATE")
        previous=db.execute("SELECT * FROM official_amfi_ssd_directory WHERE singleton=1").fetchone()
        if previous and previous["attempted_at"]>ts-(7*86400 if previous["status"]=="AVAILABLE" else 86400):return False
        # Share the existing official-document/TER interval even though this is
        # a secondary public lead. Do not amplify provider traffic.
        block=db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>ts:return False
        db.execute("INSERT OR REPLACE INTO official_amfi_ssd_directory VALUES(1,?,'RUNNING',NULL,NULL)",(ts,))
        db.execute("INSERT INTO official_amfi_ter_cooldown VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET until=MAX(until,excluded.until)",(ts+900,))
    found=None;digest=None;block=0
    try:
        raw=loader();found=directory_rows(raw);digest=sha256(raw).hexdigest()
    except (OSError,httpx.HTTPError,ValueError,TypeError,UnicodeError,csv.Error) as error:
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            block=ts+21600
            hint=error.response.headers.get("Retry-After","")
            try:
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:block=max(block,retry.timestamp())
            except (TypeError,ValueError,OverflowError):pass
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        db.execute("UPDATE official_amfi_ssd_directory SET status=?,source_hash=?,payload=? WHERE singleton=1 AND attempted_at=? AND status='RUNNING'",
            ("AVAILABLE" if found else "UNAVAILABLE",digest,json.dumps(found) if found else None,ts))
        if block:db.execute("UPDATE official_amfi_ter_cooldown SET until=MAX(until,?) WHERE singleton=1",(block,))
    return True


def _identity_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_ssd_identities(
        category TEXT PRIMARY KEY,attempted_at REAL NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL)""")


def refresh_identities(instant,loader=None):
    """Reuse the exact AMFI identities already validated by fund research.
    Local backend calls only, in the scheduled job, never in status/GET reads.
    """
    if not automatic_permitted():return
    from .market_client import backend_json
    from .mutual_fund_recommendations import _official_history_candidates
    from zoneinfo import ZoneInfo
    loader=loader or backend_json
    ts=instant.timestamp();today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _identity_table(db)
        old={r["category"]:r for r in db.execute("SELECT category,attempted_at,status,payload FROM official_amfi_ssd_identities")}
    def due(category):
        previous=old.get(category)
        if not previous:return True
        if previous["status"]=="AVAILABLE":
            try:
                saved=json.loads(previous["payload"])
                if not isinstance(saved,list) or any(r.get("feed_source") not in
                        ("OFFICIAL_AMFI_EXACT_NAV","LEGACY_HISTORY_SAMPLE") for r in saved):return True
            except (ValueError,TypeError,AttributeError):return True
        return previous["attempted_at"]<=ts-(18000 if previous["status"]=="AVAILABLE" else 900)
    # Preserve core coverage and stage at most two additional local requests.
    extended=sorted((key for key in LABELS if key not in CORE_CATEGORIES and due(key)),
                    key=lambda key:(old[key]["attempted_at"] if key in old else 0,key))
    categories=[key for key in CORE_CATEGORIES if due(key)] + extended[:2]
    for category in categories:
        values=[]
        try:
            data=loader("/api/v1/mutual-funds/scheme-discovery?category="+category)
            if isinstance(data,dict) and data.get("category")==category:
                if data.get("source")=="OFFICIAL_AMFI_EXACT_NAV" and data.get("status")=="EXACT_CURRENT_IDENTITIES":
                    items=data.get("items")
                    if not isinstance(items,list) or len(items)>500:raise ValueError("DISCOVERY_LIMIT")
                    seen=set()
                    for row in items:
                        code=row.get("scheme_code")
                        if (type(code) is not int or not 100000<=code<=999999999 or code in seen
                                or not re.fullmatch(r"INF[A-Z0-9]{9}",str(row.get("isin_growth")))
                                or row.get("amfi_plan")!="DIRECT" or row.get("amfi_option")!="GROWTH"
                                or row.get("nav_date")!=row.get("amfi_metadata_date")):
                            raise ValueError("DISCOVERY_IDENTITY")
                        nav=date.fromisoformat(row["nav_date"])
                        if not 0<=(today-nav).days<=7:raise ValueError("DISCOVERY_DATE")
                        seen.add(code)
                        values.append({"scheme_code":code,"isin_growth":row["isin_growth"],
                            "feed_source":"OFFICIAL_AMFI_EXACT_NAV",
                            "nav_date":row["nav_date"],"category":LABELS[category]})
                elif "source" not in data:
                    # Older local research fixtures remain scoped to the same
                    # exact AMFI identity and dated history checks.
                    eligible=_official_history_candidates(data,category,today)
                    ids={f.identifier for f in eligible}
                    for row in data.get("research_candidates",data.get("items",[])):
                        code=str(row.get("scheme_code"))
                        if code not in ids or not re.fullmatch(r"INF[A-Z0-9]{9}",row.get("isin_growth") or ""):continue
                        values.append({"scheme_code":int(code),"isin_growth":row["isin_growth"],
                            "feed_source":"LEGACY_HISTORY_SAMPLE",
                            "nav_date":row["nav_date"],"category":LABELS[category]})
        except Exception:
            values=[]
        with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
            _identity_table(db)
            db.execute("""INSERT INTO official_amfi_ssd_identities VALUES(?,?,?,?)
                ON CONFLICT(category) DO UPDATE SET attempted_at=excluded.attempted_at,status=excluded.status,payload=excluded.payload
                WHERE excluded.attempted_at>=official_amfi_ssd_identities.attempted_at""",
                (category,ts,"AVAILABLE" if values else "UNAVAILABLE",json.dumps(values,separators=(",",":"))))


def identity_rows(db,instant):
    from . import fund_disclosures
    from zoneinfo import ZoneInfo
    ts=instant.timestamp();today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    _identity_table(db)
    out={}
    conflicts=set()
    for row in db.execute("SELECT * FROM official_amfi_ssd_identities WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",(ts-21600,ts)):
        if row["category"] not in LABELS:continue
        items=json.loads(row["payload"])
        if not isinstance(items,list) or len(items)>500:continue
        for item in items:
            try:
                code=item["scheme_code"];isin=item["isin_growth"]
                if (type(code) is not int or not 100000<=code<=999999999
                    or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)
                    or item["category"]!=LABELS[row["category"]]
                    or fund_disclosures._day(item["nav_date"],today,7) is None):continue
                value=(isin,item["category"])
                if code in out and out[code]!=value:conflicts.add(code)
                out[code]=value
            except (KeyError,TypeError,ValueError):continue
    return {k:v for k,v in out.items() if k not in conflicts}


SSD_DIAGNOSTIC_CODES={"DOCUMENT_NOT_FOUND","ACCESS_DENIED","RATE_LIMITED","HTTP_REJECTED",
                      "TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","PDF_RESPONSE_INVALID",
                      "IDENTITY_MISMATCH","EXTRACTION_FAILED","AVAILABLE"} | PARSER_FAILURES


def acquisition_diagnostics(instant, sources=None):
    out={"identity_count":0,"directory_status":"NOT_ATTEMPTED","ssd_failure_counts":{},
         "ssd_attempt_counts":{},"publisher_cooldown_active":False}
    if not permitted():return out
    try:
        with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
            _table(db);_directory_table(db)
            out["identity_count"]=len(identity_rows(db,instant))
            row=db.execute("SELECT status FROM official_amfi_ssd_directory WHERE singleton=1").fetchone()
            if row and row["status"] in ("RUNNING","AVAILABLE","UNAVAILABLE"):out["directory_status"]=row["status"]
            block=db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
            out["publisher_cooldown_active"]=bool(block and block[0]>instant.timestamp())
            for doc in db.execute("""SELECT s.url,s.status,d.reason FROM official_amfi_ssd s
                    LEFT JOIN official_amfi_ssd_diagnostics d ON s.url=d.url AND s.attempted_at=d.attempted_at
                    WHERE s.attempted_at BETWEEN ? AND ?""", (instant.timestamp()-30*86400,instant.timestamp())):
                if sources is not None and doc["url"] not in sources:continue
                status=doc["status"]
                if status in ("RUNNING","AVAILABLE","UNAVAILABLE"):
                    out["ssd_attempt_counts"][status]=out["ssd_attempt_counts"].get(status,0)+1
                reason=doc["reason"]
                if status=="UNAVAILABLE" and reason in SSD_DIAGNOSTIC_CODES:
                    out["ssd_failure_counts"][reason]=out["ssd_failure_counts"].get(reason,0)+1
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError):pass
    return out


def automatic_sources(instant):
    """Only exact secondary document IDs joined to a current official NAV
    code/ISIN. Directory IDs locate documents; official PDF + TER decides identity.
    No names, inferred AMC codes, fabricated documents, or arbitrary requests.
    """
    if not automatic_permitted():return {},{}
    from . import fund_disclosures
    from zoneinfo import ZoneInfo
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    ts=instant.timestamp()
    grouped={label:{} for label in LABELS.values()}
    try:
        with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
            _directory_table(db)
            d=db.execute("SELECT * FROM official_amfi_ssd_directory WHERE singleton=1 AND status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",(ts-14*86400,ts)).fetchone()
            if not d or not re.fullmatch(r"[a-f0-9]{64}",d["source_hash"] or ""):return {},{}
            directory=json.loads(d["payload"])
            if not isinstance(directory,dict) or len(directory)>30000:return {},{}
            for code,(isin,category) in identity_rows(db,instant).items():
                row=db.execute("SELECT payload,collected_at FROM fund_disclosure_snapshot WHERE scheme_code=?",(str(code),)).fetchone()
                if not row:continue
                try:
                    p=json.loads(row["payload"]);fund=p.get("fund_id");a=directory.get(fund)
                    if (p.get("source")!=fund_disclosures.SOURCE or p.get("scheme_code")!=str(code)
                        or p.get("plan")!="DIRECT" or not isinstance(p.get("category"),str)
                        or p["category"].strip().lower()!=category or category not in grouped
                        or not isinstance(fund,str) or not re.fullmatch(r"[1-9][0-9]{0,9}",fund)
                        or type(a) is not int or not 1<=a<=10000 or p.get("isin")!=isin
                        or fund_disclosures._day(row["collected_at"],today,2) is None):continue
                    url="https://portal.amfiindia.com/spages/SSD_"+fund+".pdf"
                    grouped[category].setdefault((url,a),set()).add((code,isin))
                except (ValueError,TypeError,KeyError,AttributeError):continue
        # Interleave categories; do not exhaust one category before starting another.
        # Every exact current NAV/disclosure match must remain eligible for
        # bounded one-document-at-a-time acquisition, including later schemes.
        queues=[sorted(g.items()) for g in grouped.values()]
        sources={};expected={};ambiguous=set()
        for i in range(max(map(len,queues),default=0)):
            for q in queues:
                if i>=len(q):continue
                (url,a),identities=q[i]
                if url in sources and (sources[url]!=a or expected[url]!=identities):ambiguous.add(url);continue
                sources[url]=a;expected[url]=identities
        return ({u:a for u,a in sources.items() if u not in ambiguous},{u:v for u,v in expected.items() if u not in ambiguous})
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError):return {},{}


def reusable_sources(instant):
    """Keep a parsed official SSD usable after its discovery lead expires.

    Recheck the current official NAV pair and the dated directory's AMC ID.
    A fresh but conflicting secondary disclosure must still fail closed.
    """
    sources,expected=automatic_sources(instant)
    if not automatic_permitted():return sources,expected
    from . import fund_disclosures
    from zoneinfo import ZoneInfo
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    ts=instant.timestamp()
    try:
        with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
            _table(db);_directory_table(db)
            directory_row=db.execute("""SELECT * FROM official_amfi_ssd_directory
                WHERE singleton=1 AND status='AVAILABLE' AND attempted_at BETWEEN ? AND ?""",
                (ts-14*86400,ts)).fetchone()
            if not directory_row or not re.fullmatch(r"[a-f0-9]{64}",directory_row["source_hash"] or ""):
                return sources,expected
            directory=json.loads(directory_row["payload"])
            if not isinstance(directory,dict) or len(directory)>30000:return sources,expected
            identities=identity_rows(db,instant)
            for row in db.execute("""SELECT url,amc_id,source_hash,payload FROM official_amfi_ssd
                    WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?""",
                    (ts-30*86400,ts)):
                url=row["url"]
                if not valid_url(url) or not re.fullmatch(r"[a-f0-9]{64}",row["source_hash"] or ""):continue
                fund=re.fullmatch(r"/spages/SSD_([0-9]{1,10})\.pdf",urlsplit(url).path)
                if not fund or directory.get(fund[1])!=row["amc_id"]:continue
                p=json.loads(row["payload"])
                code=p.get("scheme_code");isin=p.get("isin_growth")
                if type(code) is not int or code not in identities or identities[code][0]!=isin:
                    continue
                disclosure=db.execute("SELECT collected_at FROM fund_disclosure_snapshot WHERE scheme_code=?",(str(code),)).fetchone()
                if disclosure and fund_disclosures._day(disclosure["collected_at"],today,2) is not None:
                    # The current discovery path must resolve a fresh disclosure.
                    continue
                pair={(code,isin)}
                if url in sources:
                    if sources[url]!=row["amc_id"] or expected.get(url)!=pair:
                        sources.pop(url,None);expected.pop(url,None)
                    continue
                sources[url]=row["amc_id"]
                expected[url]=pair
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError):
        return sources,expected
    return sources,expected


def mapping(sources,instant,*,expected=None):
    if not permitted():return {},{}
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db)
        rows=db.execute("SELECT * FROM official_amfi_ssd WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",(ts-30*86400,ts)).fetchall()
    return _match_documents(rows, sources, expected)


def _match_documents(rows, sources, expected):
    candidates=[]
    for row in rows:
        if sources.get(row["url"])!=row["amc_id"] or not re.fullmatch(r"[a-f0-9]{64}",row["source_hash"] or ""):continue
        try:
            p=json.loads(row["payload"]);key=(row["amc_id"],p["nsdl_scheme_code"])
            if not re.fullmatch(r"[A-Z0-9]+(?:/[A-Z0-9]+){5,9}",key[1]) or type(p["scheme_code"]) is not int or not 100000<=p["scheme_code"]<=999999999 or not re.fullmatch(r"INF[A-Z0-9]{9}",p["isin_growth"]) or p["plan"]!="DIRECT" or p["option"]!="GROWTH":continue
            identity={k:p[k] for k in ("scheme_code","isin_growth","plan","option")}
            if expected is not None and (p["scheme_code"],p["isin_growth"]) not in expected.get(row["url"],set()):continue
            candidates.append((key,identity,row["url"],row["source_hash"]))
        except (KeyError,ValueError,TypeError,AttributeError):continue
    # Duplicate document identities are ambiguous, not a name-based tie-break.
    from collections import Counter
    keys=Counter(row[0] for row in candidates)
    codes=Counter(row[1]["scheme_code"] for row in candidates)
    isins=Counter(row[1]["isin_growth"] for row in candidates)
    result={};digest={}
    for key,identity,url,source_hash in candidates:
        code=identity["scheme_code"]
        if keys[key]!=1 or codes[code]!=1 or isins[identity["isin_growth"]]!=1:continue
        result[key]=identity
        # Bind the fee to this exact scheme document, including its bytes.
        # Expanding the same AMC's coverage does not revise this scheme.
        evidence=json.dumps([key,identity,url,source_hash],sort_keys=True,separators=(",",":")).encode()
        digest[key[0],str(code)]=sha256(evidence).hexdigest()
    return result,digest

def refresh_one(sources,instant,loader=fetch,extractor=None,*,expected=None,preferred_codes=()):
    if not permitted():return False
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        blocked=db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
        if blocked and blocked[0]>ts:return False
        rows={r["url"]:r for r in db.execute("SELECT * FROM official_amfi_ssd")}
        last_doc=max((r["attempted_at"] for r in rows.values()),default=0)
        last_ter=db.execute("SELECT max(attempted_at) FROM official_amfi_ter_attempt").fetchone()[0] or 0
        # Yield only to an AMC the TER reader can actually use. Cached but
        # ambiguous documents and revoked identity mappings cannot justify a turn.
        available = [row for row in rows.values()
                     if row["status"] == "AVAILABLE" and ts - 30 * 86400 <= row["attempted_at"] <= ts]
        mapped, _ = _match_documents(available, sources, expected)
        mapped_amcs = {amc for amc, _ in mapped}
        ter_attempts={r["amc_id"]:r["next_due"] for r in db.execute("SELECT amc_id,next_due FROM official_amfi_ter_attempt")}
        due_ter=any(ter_attempts.get(a,0)<=ts for a in mapped_amcs)
        if last_doc>last_ter and due_ter:return False
        due=[u for u,a in sources.items() if u not in rows or rows[u]["amc_id"]!=a or rows[u]["attempted_at"]<=ts-(7*86400 if rows[u]["status"]=="AVAILABLE" else 86400)]
        if not due:return False
        rank={u:i for i,u in enumerate(sources)}
        preferred={str(code) for code in preferred_codes if re.fullmatch(r"[1-9][0-9]{5,8}",str(code))}
        # A stale failed broad document must not consume the next source slot
        # ahead of a due exact current-watch scheme. Once preferred documents
        # are attempted they leave this lane until their normal retry date.
        watch=[u for u in due if expected is not None and any(str(code) in preferred for code,_ in expected.get(u,()))]
        broad=[u for u in due if u not in watch]
        rotation=db.execute("SELECT priority_streak FROM official_amfi_ssd_rotation WHERE singleton=1").fetchone()
        streak=rotation[0] if rotation else 0
        pool=watch if watch and (not broad or streak<2) else broad
        url=min(pool,key=lambda u:(rows[u]["attempted_at"] if u in rows else 0,
            rank[u] if expected is not None else u));amc=sources[url]
        db.execute("INSERT OR REPLACE INTO official_amfi_ssd_rotation VALUES(1,?)",
                   (min(2,streak+1) if url in watch else 0,))
        db.execute("INSERT OR REPLACE INTO official_amfi_ssd VALUES(?,?,?,'RUNNING',NULL,NULL)",(url,amc,ts))
        db.execute("INSERT INTO official_amfi_ter_cooldown VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET until=MAX(until,excluded.until)",(ts+900,))
    result=None;digest=None;cooldown=0;reason=None
    try:
        raw=loader(url)
        if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):
            raise ValueError("SSD_PDF_RESPONSE")
    except (ValueError,TypeError,KeyError,AttributeError,OSError,httpx.HTTPError) as error:
        # Missing individual documents are not a publisher-wide outage.
        # Keep the normal shared 15-minute budget and per-document retry.
        cooldown=0 if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (404,410) else ts+21600
        if isinstance(error,httpx.HTTPStatusError):
            reason={401:"ACCESS_DENIED",403:"ACCESS_DENIED",404:"DOCUMENT_NOT_FOUND",
                    410:"DOCUMENT_NOT_FOUND",429:"RATE_LIMITED"}.get(error.response.status_code,"HTTP_REJECTED")
            from email.utils import parsedate_to_datetime
            hint=error.response.headers.get("Retry-After","")
            try:
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:cooldown=max(cooldown,retry.timestamp())
            except (ValueError,TypeError,OverflowError):pass
        elif isinstance(error,httpx.TimeoutException):reason="TRANSPORT_TIMEOUT"
        elif isinstance(error,(OSError,httpx.HTTPError)):reason="TRANSPORT_UNAVAILABLE"
        else:reason="PDF_RESPONSE_INVALID"
    else:
        # A valid PDF with an unsupported layout is not a publisher outage.
        # Retry that document tomorrow, leaving other authorized documents
        # eligible at the normal shared 15-minute interval.
        try:
            result=(parse_pdf(raw,expected=expected.get(url,()) if expected is not None else ())
                    if extractor is None else extractor(raw))
            if expected is not None and (result["scheme_code"],result["isin_growth"]) not in expected.get(url,set()):raise ValueError("SSD_OFFICIAL_IDENTITY_MISMATCH")
            digest=sha256(raw).hexdigest()
        except (ValueError,TypeError,KeyError,AttributeError,OSError,subprocess.SubprocessError) as error:
            reason=("IDENTITY_MISMATCH" if str(error)=="SSD_OFFICIAL_IDENTITY_MISMATCH" else
                    str(error) if str(error) in PARSER_FAILURES else "EXTRACTION_FAILED")
            result=None
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        updated=db.execute("UPDATE official_amfi_ssd SET status=?,source_hash=?,payload=? WHERE url=? AND attempted_at=? AND status='RUNNING'",
          ("AVAILABLE" if result else "UNAVAILABLE",digest,json.dumps(result) if result else None,url,ts)).rowcount
        if updated:
            db.execute("INSERT OR REPLACE INTO official_amfi_ssd_diagnostics VALUES(?,?,?)",(url,ts,reason or "AVAILABLE"))
        if cooldown:db.execute("UPDATE official_amfi_ter_cooldown SET until=MAX(until,?) WHERE singleton=1",(cooldown,))
    return True

if __name__=="__main__":
    # Isolated process; bound CPU/address space before opening untrusted PDF.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(10,10))
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        data=sys.stdin.buffer.read(MAX_BYTES+1)
        expected=json.loads(sys.argv[1]) if len(sys.argv)==2 else []
        print(json.dumps(_extract(data,expected=expected),allow_nan=False))
    except ValueError as error:
        # Only an internal fixed code crosses the process boundary. No PDF
        # text, URL, or exception detail enters logs or persisted diagnostics.
        if str(error) in PARSER_FAILURES:
            print(json.dumps({"error":str(error)}))
        else:
            sys.exit(1)
    except Exception:
        sys.exit(1)
