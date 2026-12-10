"""Independently signed source-bound historical prices, membership and actions.

Derive gross ex-date reinvested return marks, never mix venues or infer
listing termination, suspended execution, or a missing action from silence.
A signed review covers its declared corpus only, not the whole market.
"""
from datetime import date,timedelta
from decimal import Decimal,localcontext
from fractions import Fraction
from hashlib import sha256
from base64 import b64decode
from pathlib import Path
from math import isfinite
import json,os,re,stat
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from .independent_valuation import bounded_read
from .replay_evidence import exact_isin

VERSION="REVIEWED-RAW-MARKET-HISTORY-1"
PIN="ATLAS_HISTORICAL_REVIEW_TRUST_KEY_SHA256"
KEY="historical-review-public-key.bin"
MANIFEST="long-history-review.json"
MAX_BYTES=64_000_000
MAX_SOURCE_BYTES=256_000_000
ROLES={"RAW_PRICES","CORPORATE_ACTIONS","LISTING_EVENTS","MEMBERSHIP","CALENDAR","BENCHMARK_TRI","TERMINAL_EVENTS"}
VENUES={"NSE","BSE"}

def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def canonical(v):return json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def unique(pairs):
    out=dict(pairs)
    if len(out)!=len(pairs):raise ValueError("DUPLICATE_HISTORY_FIELD")
    return out
def file_key(p,limit=MAX_BYTES):
    s=p.stat(follow_symlinks=False)
    if not stat.S_ISREG(s.st_mode) or not 0<s.st_size<=limit:raise ValueError("HISTORY_FILE")
    return [s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]
def name(v):
    if not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}",v) or ".." in v:raise ValueError("HISTORY_FILE_NAME")
    return v

def manifest(directory,today):
    """Read the signed sidecar and fingerprint every exact local receipt."""
    path=directory/MANIFEST
    # A present but invalid/revoked sidecar must not fall back to legacy data.
    if not os.path.lexists(path):return None
    pin=os.getenv(PIN,"").strip()
    if (not digest(pin) or pin in (os.getenv("ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256","").strip(),
                                   os.getenv("ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256","").strip())):raise ValueError("HISTORY_REVIEW_KEY")
    key=bounded_read(directory/KEY,32)
    if len(key)!=32 or sha256(key).hexdigest()!=pin:raise ValueError("HISTORY_REVIEW_KEY")
    envelope=json.loads(bounded_read(path,128_000),object_pairs_hook=unique)
    if not isinstance(envelope,dict) or set(envelope)!={"payload","signature"} or not isinstance(envelope["payload"],dict):raise ValueError("HISTORY_ENVELOPE")
    body=envelope["payload"]
    try:Ed25519PublicKey.from_public_bytes(key).verify(b64decode(envelope["signature"],validate=True),canonical(body))
    except InvalidSignature as exc:raise ValueError("HISTORY_SIGNATURE") from exc
    required={"schema","reviewed_on","expires_on","scope","authorization_attested","coverage_reviewed","corpus","sources"}
    if (set(body)!=required or body["schema"]!=VERSION or body["scope"]!="DECLARED_HISTORICAL_UNIVERSE"
        or body["authorization_attested"] is not True or body["coverage_reviewed"] is not True):raise ValueError("HISTORY_SCOPE")
    reviewed=date.fromisoformat(body["reviewed_on"]);expires=date.fromisoformat(body["expires_on"])
    if not reviewed<=today<=expires<=reviewed+timedelta(days=90):raise ValueError("HISTORY_REVIEW_EXPIRED")
    corpus=body["corpus"];sources=body["sources"]
    if set(corpus)!={"file","sha256"} or not digest(corpus["sha256"]) or not isinstance(sources,list) or not 7<=len(sources)<=256:raise ValueError("HISTORY_SOURCES")
    keys={};files=set();total=0;roles=set();hashes=set()
    for item in [corpus,*sources]:
        fname=name(item["file"]);h=item["sha256"]
        if fname in files or h in hashes or not digest(h) or fname in (MANIFEST,KEY):raise ValueError("HISTORY_DUPLICATE_SOURCE")
        if item is not corpus:
            if set(item)!={"file","sha256","role","venue"} or item["role"] not in ROLES or item["venue"] not in (*VENUES,"INDIA"):raise ValueError("HISTORY_SOURCE_SCOPE")
            if item["role"] not in ("CALENDAR","BENCHMARK_TRI","MEMBERSHIP") and item["venue"] not in VENUES:raise ValueError("HISTORY_VENUE")
            roles.add(item["role"])
        files.add(fname);hashes.add(h);keys[fname]=file_key(directory/fname);total+=keys[fname][1]
        if total>MAX_SOURCE_BYTES:raise ValueError("HISTORY_SOURCE_BUDGET")
    if roles!=ROLES:raise ValueError("HISTORY_ROLE_COVERAGE")
    return body,sha256(canonical([body,pin,keys])).hexdigest()

def load(directory,today,expected_key):
    reviewed,key=manifest(directory,today)
    if key!=expected_key:raise ValueError("HISTORY_REVISED")
    raw_corpus=None
    for item in [reviewed["corpus"],*reviewed["sources"]]:
        raw=bounded_read(directory/name(item["file"]),MAX_BYTES)
        if sha256(raw).hexdigest()!=item["sha256"]:raise ValueError("HISTORY_SOURCE_CHANGED")
        if item is reviewed["corpus"]:raw_corpus=raw
    if manifest(directory,today)[1]!=key:raise ValueError("HISTORY_REVISED")
    corpus=json.loads(raw_corpus,object_pairs_hook=unique)
    result=materialize(corpus,reviewed["sources"],today)
    result["_verified_history"]={"review_sha256":sha256(canonical(reviewed)).hexdigest(),
        "corpus_sha256":reviewed["corpus"]["sha256"],"source_count":len(reviewed["sources"]),
        "scope":reviewed["scope"],"expires_on":reviewed["expires_on"],
        "total_return_method":"GROSS_EX_DATE_REINVESTED_RAW_CLOSE","qualified":False}
    return result

def money(v,*,zero=False):
    if type(v) not in (int,float,str) or len(str(v))>60:raise ValueError("HISTORY_AMOUNT")
    x=Decimal(str(v))
    if not x.is_finite() or not (Decimal(0) if zero else Decimal(".00000001"))<=x<=Decimal("1e12"):raise ValueError("HISTORY_AMOUNT")
    return x

def materialize(root,sources,today):
    """Exact observed states and explicit event economics -> legacy replay marks.

    Returns only a research input. The cryptographic wrapper, not this pure
    arithmetic helper, authenticates the corpus and its source receipts.
    """
    if root.get("methodology")!=VERSION:raise ValueError("HISTORY_SCHEMA")
    receipts={s["sha256"]:(s["role"],s["venue"]) for s in sources}
    def receipt(h,role,venue):
        if receipts.get(h) not in ((role,venue),(role,"INDIA") if role in ("MEMBERSHIP","CALENDAR","BENCHMARK_TRI") else (role,venue)):raise ValueError("HISTORY_RECEIPT")
    def identity(row,day):
        i=row["isin"];v=row["exchange"];s=row["symbol"]
        if not exact_isin(i) or v not in VENUES or not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9.&_-]{1,50}",s) or date.fromisoformat(row["known_on"])>day:raise ValueError("HISTORY_IDENTITY")
        return i,v,s
    rows=root["sessions"];initial=root["initial_listings"]
    if not isinstance(rows,list) or not 1<=len(rows)<=3000 or not isinstance(initial,list) or len(initial)>800:raise ValueError("HISTORY_SIZE")
    if root.get("calendar_sessions")!=[r["date"] for r in rows]:raise ValueError("HISTORY_CALENDAR_GAP")
    first=date.fromisoformat(rows[0]["date"])
    states={};previous={};indices={};ended=set();out=[];nontradable={};counts={}
    for item in initial:
        i,v,s=identity(item,first);receipt(item["source_sha256"],"LISTING_EVENTS",v);receipt(item["membership_sha256"],"MEMBERSHIP",v)
        if i in states or date.fromisoformat(item["listed_on"])>first or item["status"] not in ("ACTIVE","SUSPENDED") or type(item["member"]) is not bool:raise ValueError("INITIAL_LISTING")
        states[i]=[v,s,item["status"],item["member"]]
    last=None
    for row in rows:
        day=date.fromisoformat(row["date"]);ds=day.isoformat()
        if day>=today or last is not None and not 0<(day-last).days<=7:raise ValueError("HISTORY_DATE")
        receipt(row["calendar_sha256"],"CALENDAR","INDIA");receipt(row["benchmark_sha256"],"BENCHMARK_TRI","INDIA")
        events=row["listing_events"];memberships=row["membership_events"];actions=row["corporate_actions"];obs=row["observations"]
        if any(not isinstance(x,list) or len(x)>250 for x in (events,memberships,actions)) or not isinstance(obs,dict) or len(obs)>800:raise ValueError("HISTORY_ROW")
        terminal=set();terminal_receipts={};seen=set()
        for e in events:
            i,v,s=identity(e,day);kind=e["kind"];receipt(e["source_sha256"],"LISTING_EVENTS",v)
            if i in seen or i in ended:raise ValueError("LISTING_DUPLICATE")
            seen.add(i);old=states.get(i)
            if kind=="LIST":
                if old is not None:raise ValueError("LISTING_DUPLICATE")
                states[i]=[v,s,"ACTIVE",False]
            elif old is None or old[:2]!=[v,s]:raise ValueError("LISTING_CONTEXT")
            elif kind=="SUSPEND" and old[2]=="ACTIVE":old[2]="SUSPENDED"
            elif kind=="RESUME" and old[2]=="SUSPENDED":old[2]="ACTIVE"
            elif kind=="SYMBOL_CHANGE":
                new=e["new_symbol"]
                if not isinstance(new,str) or not re.fullmatch(r"[A-Z0-9.&_-]{1,50}",new) or new==s:raise ValueError("SYMBOL_CHANGE")
                old[1]=new
            elif kind in ("DELIST","MERGER"):
                receipt(e["terminal_sha256"],"TERMINAL_EVENTS",v)
                if i not in previous:raise ValueError("TERMINAL_WITHOUT_PREVIOUS_MARK")
                old[2]="TERMINAL";old[3]=False;terminal.add(i);terminal_receipts[i]=e["terminal_sha256"]
            else:raise ValueError("LISTING_TRANSITION")
            counts[kind]=counts.get(kind,0)+1
        seen=set()
        for e in memberships:
            i,v,s=identity(e,day);receipt(e["source_sha256"],"MEMBERSHIP",v)
            state=states.get(i)
            if i in seen or not state or state[:2]!=[v,s] or state[2]=="TERMINAL" or type(e["included"]) is not bool or e["included"]==state[3]:raise ValueError("MEMBERSHIP_TRANSITION")
            state[3]=e["included"];seen.add(i)
        members=sorted(i for i,s in states.items() if s[2]=="ACTIVE" and s[3])
        if not isinstance(row["members"],list) or len(row["members"])!=len(set(row["members"])) or sorted(row["members"])!=members:raise ValueError("HISTORICAL_MEMBERSHIP_CONFLICT")
        terms={}
        for e in actions:
            i,v,s=identity(e,day);receipt(e["source_sha256"],"CORPORATE_ACTIONS",v)
            if i in terms or i not in previous or states.get(i,[])[:2]!=[v,s] or i in terminal:raise ValueError("ACTION_CONTEXT")
            if e["method"]!="REVIEWED_GROSS_EX_DATE_TERMS":raise ValueError("ACTION_TERMS")
            ratio=Fraction(str(e["post_shares_per_pre_share"]));cash=money(e["cash_per_pre_share"],zero=True)
            if not Fraction(1,1000)<=ratio<=1000 or ratio==1 and cash==0:raise ValueError("ACTION_TERMS")
            terms[i]=(ratio,cash)
        # Require a mark for every retained listing, including confirmed
        # suspensions and terminal receipts. No survivor-only reweighting.
        if set(obs)!=set(states):raise ValueError("MISSING_LISTING_MARK")
        marks={};blocked=[]
        with localcontext() as ctx:
            ctx.prec=40
            for i,bar in obs.items():
                v,s,status,_=states[i]
                if bar["exchange"]!=v or bar["symbol"]!=s:raise ValueError("MARK_IDENTITY")
                if status=="TERMINAL":
                    receipt(bar["source_sha256"],"TERMINAL_EVENTS",v)
                    if bar["source_sha256"]!=terminal_receipts[i] or bar["basis"]!="REVIEWED_TERMINAL_CASH_EQUIVALENT" or money(bar["turnover_cr"],zero=True)!=0:raise ValueError("TERMINAL_MARK")
                    close=money(bar["close"],zero=True);idx=indices[i]*close/previous[i]
                else:
                    receipt(bar["source_sha256"],"RAW_PRICES",v)
                    if bar["basis"]!=("RAW_CLOSE" if status=="ACTIVE" else "REVIEWED_SUSPENDED_MARK"):raise ValueError("MARK_BASIS")
                    close=money(bar["close"]);turnover=money(bar["turnover_cr"],zero=True)
                    if status=="SUSPENDED":
                        if turnover!=0:raise ValueError("SUSPENDED_TRADE")
                        blocked.append(i)
                    if i not in previous:idx=Decimal(100)
                    else:
                        ratio,cash=terms.get(i,(Fraction(1),Decimal(0)))
                        idx=indices[i]*(close*Decimal(ratio.numerator)/Decimal(ratio.denominator)+cash)/previous[i]
                    previous[i]=close;indices[i]=idx
                value=float(idx);turn=float(money(bar["turnover_cr"],zero=True))
                if not isfinite(value) or not 0<=value<=1e12 or status!="TERMINAL" and value<=0:raise ValueError("RETURN_MARK")
                marks[i]=[value,turn]
        out.append({"date":ds,"membership_known_on":ds,"members":members,"observations":marks,
                    "terminal":sorted(terminal),"benchmark_tri":float(money(row["benchmark_tri"]))})
        if blocked:nontradable[ds]=sorted(blocked)
        for i in terminal:
            ended.add(i);states.pop(i);previous.pop(i);indices.pop(i)
        last=day
    result={"methodology":"ATLAS-LONG-HISTORY-1","authorization_attested":True,"historical_membership_attested":True,
        "total_return_and_terminal_events_attested":True,"benchmark":root["benchmark"],"sessions":out,
        "_nontradable_by_date":nontradable,"_listing_event_counts":counts}
    if "fundamental_vintages" in root:result["fundamental_vintages"]=root["fundamental_vintages"]
    return result
