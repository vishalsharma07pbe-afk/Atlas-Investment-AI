"""Shared source scope contract. Standard library only; no acquisition."""
from datetime import datetime
from urllib.parse import urlsplit,unquote
from zoneinfo import ZoneInfo
import json,os,re,stat

VERSION="TRUSTED-PUBLISHER-RECOVERY-1"
IST=ZoneInfo("Asia/Kolkata")
MAX_INDEX=2_000_000
MAX_DOCUMENT=32_000_000
OBJECTIVES={
 "ANNUAL_AUDITED":("annual report","integrated report","audited"),
 "QUARTERLY_FILING":("quarterly","financial results","integrated filing"),
 "VALUATION_CAPITAL":("annual report","integrated report"),
 "SHARE_CAPITAL":("shareholding pattern","share capital","regulation 31"),
 "EXPIRY_CONTEXT":("f&o","derivatives","bhavcopy"),
 "GOVERNANCE_FILING":("integrated filing governance","integrated_filing_governance","corporate governance"),
 "INSIDER_DISCLOSURE":("insider trading","pit disclosure","regulation 7"),
 "BULK_DEALS":("bulk deal",),
 "BLOCK_DEALS":("block deal",),
 "COMPANY_ANNOUNCEMENT":("announcement","disclosure","regulation 30"),
 "CORPORATE_ACTION":("corporate action","dividend","bonus","split","rights"),
 "SCHEME_TER":("expense ratio","ter "),
 "SCHEME_HOLDINGS":("portfolio","holdings"),
 "SCHEME_MANDATE":("benchmark","addendum","scheme information document"),
 "BENCHMARK_TRI":("total return","tri "),
 "MARKET_CONTEXT":("release","circular","announcement"),
 "MACRO_NUMERIC":("monetary policy","consumer price index","cpi","inflation","gross domestic product","gdp"),
}
HOSTS={
 "RELIANCE":("ril.com","www.ril.com"),
 "TCS":("tcs.com","www.tcs.com"),
 "INFOSYS":("infosys.com","www.infosys.com"),
 "NSE":("nseindia.com","www.nseindia.com","nseindia.in","www.nseindia.in","nsearchives.nseindia.com","nsearchives.nseindia.in","archives.nseindia.com"),
 "BSE":("bseindia.com","www.bseindia.com"),
 "DSP":("dspim.com","www.dspim.com"),
 "ITI":("itiamc.com","www.itiamc.com"),
 "PPFAS":("amc.ppfas.com",),
 "HDFC_MF":("hdfcfund.com","www.hdfcfund.com","files.hdfcfund.com"),
 "AXIS_MF":("axisamc.com","www.axisamc.com"),
 "NIPPON_MF":("mf.nipponindiaim.com",),
 "AMFI":("amfiindia.com","www.amfiindia.com","portal.amfiindia.com"),
 "BSE_INDEX":("bseindices.com","www.bseindices.com"),
 "SEBI":("sebi.gov.in","www.sebi.gov.in"),
 "RBI":("rbi.org.in","www.rbi.org.in"),
 "MOSPI":("mospi.gov.in","www.mospi.gov.in"),
}
STOCK={"ANNUAL_AUDITED","QUARTERLY_FILING","VALUATION_CAPITAL","CORPORATE_ACTION","SHARE_CAPITAL","COMPANY_ANNOUNCEMENT","INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS","GOVERNANCE_FILING"}
ISSUERS={"RELIANCE":("INE002A01018","Reliance Industries Limited"),"TCS":("INE467B01029","Tata Consultancy Services Limited"),"INFOSYS":("INE009A01021","Infosys Limited")}
AMCS={"DSP":"DSP","ITI":"ITI","PPFAS":"Parag Parikh","HDFC_MF":"HDFC","AXIS_MF":"Axis","NIPPON_MF":"Nippon India"}
FUNDS={"SCHEME_TER","SCHEME_HOLDINGS","SCHEME_MANDATE"}
WATCH_SCOPE="PUBLIC_WATCH"
SUCCESS_PACE_SECONDS=300
MAX_WATCH_LINKS=60

def shared_deal_scope(p,o,i,k,url):
    return (p=="NSE" and i==WATCH_SCOPE and k=="DOCUMENT" and o in ("BULK_DEALS","BLOCK_DEALS")
        and url in ("https://nsearchives.nseindia.com/content/equities/"+o.split("_")[0].lower()+".csv",
                    "https://archives.nseindia.com/content/equities/"+o.split("_")[0].lower()+".csv"))

def group_scope(p,o,i,k):
    return i==WATCH_SCOPE and k=="INDEX" and (p=="NSE" and o in STOCK or p=="BSE" and o in STOCK and o not in ("INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS") or (p in AMCS or p=="AMFI") and o in FUNDS)

def compatible(p,o,i):
    if o in ("INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS"):return p=="NSE" and bool(re.fullmatch(r"INE[A-Z0-9]{9}",i))
    if o=="COMPANY_ANNOUNCEMENT":return p in ("NSE","BSE") and bool(re.fullmatch(r"INE[A-Z0-9]{9}",i))
    if o in STOCK:
        return bool(re.fullmatch(r"INE[A-Z0-9]{9}",i)) and (p in ("NSE","BSE") or p in ISSUERS and i==ISSUERS[p][0])
    if o in FUNDS:
        return (p in AMCS or p=="AMFI") and bool(re.fullmatch(r"[1-9][0-9]{5,8}",i))
    if o=="EXPIRY_CONTEXT":return p=="NSE" and i=="NSE"
    if o=="BENCHMARK_TRI":return p=="BSE_INDEX" and i=="BSE 100 TRI"
    return i==p and (o=="MARKET_CONTEXT" and p in ("BSE","NSE","SEBI","RBI","MOSPI") or o=="MACRO_NUMERIC" and p in ("RBI","MOSPI"))

def valid_url(url,publisher):
    if not isinstance(url,str) or len(url)>1000 or re.search(r"[\s\\\x00-\x1f]",url):return False
    try:
        u=urlsplit(url)
        # Only harmless encoded filename characters; never encoded separators,
        # traversal, double decoding, or arbitrary query parameters.
        if re.search(r"%(?!20|2[cC]|28|29|2[dD])",u.path):return False
        path=unquote(u.path)
        query_ok=not u.query or (publisher=="RBI" and u.path.casefold() in ("/scripts/bs_pressreleasedisplay.aspx","/scripts/bs_pressreleasedisplay.aspx/bs_pressreleasedisplay.aspx") and re.fullmatch(r"prid=[1-9][0-9]{0,9}",u.query))
        return (u.scheme=="https" and u.netloc in HOSTS.get(publisher,()) and query_ok and not u.fragment
                and path.startswith("/") and not {".",".."}.intersection(path.split("/")))
    except ValueError:return False


FIELDS={"publisher","objective","identity","url","kind","valid_until","permission_reference"}

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError("DUPLICATE_FIELD")
        out[k]=v
    return out

def load_json(path,limit=128000):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=limit:raise ValueError("MANIFEST_SIZE")
        raw=f.read(limit+1);after=os.fstat(f.fileno())
        if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size:raise ValueError("MANIFEST_CHANGED")
    return json.loads(raw,object_pairs_hook=unique)

def validate_scope(row):
    if not isinstance(row,dict) or set(row)!=FIELDS:raise ValueError("MANIFEST_FIELDS")
    p,o,i,u,k=(row[key] for key in ("publisher","objective","identity","url","kind"))
    if (not all(isinstance(v,str) for v in (p,o,i,u,k)) or o not in OBJECTIVES or k not in ("INDEX","DOCUMENT")
        or not (compatible(p,o,i) or group_scope(p,o,i,k) or shared_deal_scope(p,o,i,k,u)) or not valid_url(u,p)):raise ValueError("MANIFEST_SCOPE")
    return p,o,i,u,k

def validate_manifest(obj,instant):
    if instant.tzinfo is None:raise ValueError("NAIVE_INSTANT")
    if not isinstance(obj,dict) or set(obj)!={"schema","sources"} or obj["schema"]!=VERSION or not isinstance(obj["sources"],list) or len(obj["sources"])>250:raise ValueError("MANIFEST_SCHEMA")
    out=[];seen=set();expired=0
    for row in obj["sources"]:
        p,o,i,u,k=validate_scope(row)
        expiry=datetime.fromisoformat(row["valid_until"])
        ref=row["permission_reference"]
        if expiry.tzinfo is None or not isinstance(ref,str) or not 8<=len(ref.strip())<=200:raise ValueError("MANIFEST_PERMISSION")
        key=(p,o,i,u)
        if key in seen:raise ValueError("MANIFEST_DUPLICATE")
        seen.add(key)
        if expiry>instant:out.append({"publisher":p,"objective":o,"identity":i,"url":u,"kind":k,"valid_until":expiry.isoformat()})
        else:expired+=1
    return out,"ACTIVE_DECLARATIONS" if out else "DECLARATIONS_EXPIRED" if expired else "NO_DECLARATIONS",expired
