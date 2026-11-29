"""Exact identity extraction from operator-authorized AMFI Scheme Summary PDFs.

No guessing document URLs, AMC IDs, scheme names, or expense data. The existing
TER collector owns permissions and its shared publisher request budget. PDF
extraction runs in a bounded subprocess; unsupported layouts fail closed.
"""
from contextlib import closing
from datetime import datetime,timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import io,json,os,re,sqlite3,stat,subprocess,sys,time
import httpx
from . import nav_catalog, fund_local_evidence as local

MAX_BYTES=2_000_000
VERSION="AMFI-SSD-SOURCES-1"
DIRECT=r"Direct\s*(?:Plan\s*)?[-–:]\s*Growth(?:\s*Option)?\s*[-–:]\s*"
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

def parse_text(text):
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
        # Each exact Direct Growth label must lead to one matching identifier.
        matches=re.findall(DIRECT+"("+pattern+r")(?![A-Za-z0-9])"," ".join(fields[field]),re.I)
        if len(matches)!=1:raise ValueError("SSD_DIRECT_IDENTITY")
        return matches[0]
    isin=direct("isin",r"INF[A-Z0-9]{9}")
    code=direct("amfi",r"[1-9][0-9]{5,8}")
    sebi=" ".join(fields["sebi"]).strip()
    sebi=re.sub(r"\s*/\s*","/",sebi)
    if not re.fullmatch(r"[A-Z0-9]+(?:/[A-Z0-9]+){5,9}",sebi) or len(sebi)>120:raise ValueError("SSD_SEBI_CODE")
    if not re.fullmatch(r"INF[A-Z0-9]{9}",isin):raise ValueError("SSD_ISIN")
    return {"nsdl_scheme_code":sebi,"scheme_code":int(code),"isin_growth":isin,"plan":"DIRECT","option":"GROWTH"}

def _extract(raw):
    from pypdf import PdfReader
    if not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):raise ValueError("SSD_PDF")
    pdf=PdfReader(io.BytesIO(raw),strict=True)
    if pdf.is_encrypted or not 1<=len(pdf.pages)<=12:raise ValueError("SSD_PAGES")
    return parse_text("\n".join(page.extract_text(extraction_mode="layout") for page in pdf.pages))

def parse_pdf(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):raise ValueError("SSD_PDF")
    p=subprocess.run([sys.executable,"-m","app.official_amfi_ssd"],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15,check=False)
    if p.returncode or not 0<len(p.stdout)<=2048:raise ValueError("SSD_EXTRACTION_FAILED")
    return json.loads(p.stdout,object_pairs_hook=local.unique)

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

def permitted():
    return os.getenv("ATLAS_MF_AMFI_TER_AUTO_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def mapping(sources,instant):
    if not permitted():return {},{}
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db)
        rows=db.execute("SELECT * FROM official_amfi_ssd WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",(ts-30*86400,ts)).fetchall()
    candidates=[]
    for row in rows:
        if sources.get(row["url"])!=row["amc_id"] or not re.fullmatch(r"[a-f0-9]{64}",row["source_hash"] or ""):continue
        try:
            p=json.loads(row["payload"]);key=(row["amc_id"],p["nsdl_scheme_code"])
            if not re.fullmatch(r"[A-Z0-9]+(?:/[A-Z0-9]+){5,9}",key[1]) or type(p["scheme_code"]) is not int or not 100000<=p["scheme_code"]<=999999999 or not re.fullmatch(r"INF[A-Z0-9]{9}",p["isin_growth"]) or p["plan"]!="DIRECT" or p["option"]!="GROWTH":continue
            identity={k:p[k] for k in ("scheme_code","isin_growth","plan","option")}
            candidates.append((key,identity,row["url"]))
        except (KeyError,ValueError,TypeError,AttributeError):continue
    # Duplicate document identities are ambiguous, not a name-based tie-break.
    from collections import Counter
    keys=Counter(k for k,p,u in candidates);codes=Counter(p["scheme_code"] for k,p,u in candidates);isins=Counter(p["isin_growth"] for k,p,u in candidates)
    valid=[(k,p,u) for k,p,u in candidates if keys[k]==codes[p["scheme_code"]]==isins[p["isin_growth"]]==1]
    result={k:p for k,p,u in valid}
    digest={a:sha256(json.dumps(sorted((k[1],p,u) for k,p,u in valid if k[0]==a),sort_keys=True,separators=(",",":")).encode()).hexdigest() for a in {k[0] for k in result}}
    return result,digest

def refresh_one(sources,instant,loader=fetch,extractor=parse_pdf):
    if not permitted():return False
    ts=instant.timestamp()
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        blocked=db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
        if blocked and blocked[0]>ts:return False
        rows={r["url"]:r for r in db.execute("SELECT * FROM official_amfi_ssd")}
        last_doc=max((r["attempted_at"] for r in rows.values()),default=0)
        last_ter=db.execute("SELECT max(attempted_at) FROM official_amfi_ter_attempt").fetchone()[0] or 0
        usable=any(r["status"]=="AVAILABLE" and r["attempted_at"]>=ts-30*86400 and sources.get(u)==r["amc_id"] for u,r in rows.items())
        # Alternate document acquisition and TER downloads once an identity
        # exists. Never hold an idle turn if there is no due TER request.
        mapped_amcs={r["amc_id"] for u,r in rows.items() if r["status"]=="AVAILABLE" and r["attempted_at"]>=ts-30*86400 and sources.get(u)==r["amc_id"]}
        ter_attempts={r["amc_id"]:r["next_due"] for r in db.execute("SELECT amc_id,next_due FROM official_amfi_ter_attempt")}
        due_ter=any(ter_attempts.get(a,0)<=ts for a in mapped_amcs)
        if usable and last_doc>last_ter and due_ter:return False
        due=[u for u,a in sources.items() if u not in rows or rows[u]["amc_id"]!=a or rows[u]["attempted_at"]<=ts-(7*86400 if rows[u]["status"]=="AVAILABLE" else 86400)]
        if not due:return False
        url=min(due,key=lambda u:(rows[u]["attempted_at"] if u in rows else 0,u));amc=sources[url]
        db.execute("INSERT OR REPLACE INTO official_amfi_ssd VALUES(?,?,?,'RUNNING',NULL,NULL)",(url,amc,ts))
        db.execute("INSERT INTO official_amfi_ter_cooldown VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET until=MAX(until,excluded.until)",(ts+900,))
    result=None;digest=None;cooldown=0
    try:
        raw=loader(url)
        if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES or not raw.startswith(b"%PDF-"):
            raise ValueError("SSD_PDF_RESPONSE")
    except (ValueError,TypeError,KeyError,AttributeError,OSError,httpx.HTTPError) as error:
        cooldown=ts+21600
        if isinstance(error,httpx.HTTPStatusError):
            from email.utils import parsedate_to_datetime
            hint=error.response.headers.get("Retry-After","")
            try:
                retry=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if retry.tzinfo is not None:cooldown=max(cooldown,retry.timestamp())
            except (ValueError,TypeError,OverflowError):pass
    else:
        # A valid PDF with an unsupported layout is not a publisher outage.
        # Retry that document tomorrow, leaving other authorized documents
        # eligible at the normal shared 15-minute interval.
        try:result=extractor(raw);digest=sha256(raw).hexdigest()
        except (ValueError,TypeError,KeyError,AttributeError,OSError,subprocess.SubprocessError):pass
    with nav_catalog._LOCK,closing(nav_catalog._connect()) as db,db:
        db.execute("UPDATE official_amfi_ssd SET status=?,source_hash=?,payload=? WHERE url=? AND attempted_at=? AND status='RUNNING'",
          ("AVAILABLE" if result else "UNAVAILABLE",digest,json.dumps(result) if result else None,url,ts))
        if cooldown:db.execute("UPDATE official_amfi_ter_cooldown SET until=MAX(until,?) WHERE singleton=1",(cooldown,))
    return True

if __name__=="__main__":
    # Isolated process; bound CPU/address space before opening untrusted PDF.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(10,10))
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        data=sys.stdin.buffer.read(MAX_BYTES+1)
        print(json.dumps(_extract(data),allow_nan=False))
    except Exception:
        sys.exit(1)
