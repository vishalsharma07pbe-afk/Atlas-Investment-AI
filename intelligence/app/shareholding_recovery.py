"""Recover independently published official aggregate shareholding after masked native filings.

Only search-discovered, exact-identity, same-period NSE HTML receipts are admitted.
Never bypass a publisher denial, infer URL/revision equivalence, or qualify capital.
The normal native lane keeps its own retries; a recovery turn is bounded and paced.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
import json,re,sqlite3
import httpx
from . import nse_pledge_filings as pledge,research_documents

OBJECTIVE="SHAREHOLDING_ALTERNATIVE"
STATUS="RESEARCH_ONLY_ALTERNATIVE_SHAREHOLDING"

def _leads(snapshot,connect,instant):
    if not snapshot or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or snapshot.get("enabled") is not True or not pledge.permitted():return {}
    targets,_=pledge.targets_for(snapshot,instant)
    if not targets:return {}
    out={}
    try:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nse_pledge_filings'").fetchone():return {}
            for row in db.execute("SELECT isin,attempted_at,payload FROM nse_pledge_filings WHERE status='UNAVAILABLE' AND payload IS NOT NULL"):
                if row[0] not in targets:continue
                try:
                    value=json.loads(row[2]);lead=value["masked_directory_lead"];stamp=datetime.fromisoformat(row[1])
                    day=date.fromisoformat(lead["period"]);today=instant.astimezone(pledge.IST).date()
                    if (value["isin"]!=row[0] or stamp.tzinfo is None or not instant-timedelta(days=7)<=stamp<=instant
                        or pledge.quarter(day.strftime("%d-%b-%Y"),today)!=day
                        or not pledge.archive_url(lead["source_url"]) or not re.fullmatch(r"[a-f0-9]{64}",lead["index_sha256"])):continue
                    out[row[0]]=lead
                except (ValueError,TypeError,KeyError,AttributeError):continue
    except (sqlite3.Error,OSError):return {}
    return out

def pending_targets(snapshot,connect,instant):
    return {(isin,OBJECTIVE):2 for isin in _leads(snapshot,connect,instant)}

def _reserve(connect,instant):
    stamp=instant.isoformat()
    with closing(connect()) as db,db:
        pledge._table(db)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS nse_shareholding_recovery_turn(singleton INTEGER PRIMARY KEY CHECK(singleton=1),next_due TEXT NOT NULL)")
        old=db.execute("SELECT next_due FROM nse_shareholding_recovery_turn WHERE singleton=1").fetchone()
        blocked=db.execute("SELECT blocked_until FROM nse_pledge_filing_cooldown WHERE singleton=1").fetchone()
        if (old and old[0]>stamp) or (blocked and blocked[0]>stamp):return False
        if db.execute("SELECT 1 FROM nse_pledge_filings WHERE attempted_at>? OR (status='RUNNING' AND next_due>?) LIMIT 1",
                      ((instant-timedelta(seconds=pledge.INTERVAL)).isoformat(),stamp)).fetchone():return False
        db.execute("INSERT OR REPLACE INTO nse_shareholding_recovery_turn VALUES(1,?)",((instant+timedelta(hours=2)).isoformat(),))
        db.execute("INSERT OR REPLACE INTO nse_pledge_filing_cooldown VALUES(1,?)",((instant+timedelta(seconds=pledge.INTERVAL)).isoformat(),))
        return True

def _load(url):
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        return pledge.fetch(client,url)

def _alternate(url,lead):
    return bool(pledge.archive_url(url) and url.endswith(".html") and url!=lead["source_url"])

def extract(raw,isin,lead,url,today):
    if not _alternate(url,lead):raise ValueError("ALTERNATIVE_SOURCE")
    day=date.fromisoformat(lead["period"])
    value=pledge.parse(raw,isin,day,today)
    from .integrated_valuation import capital_counts
    if not capital_counts(value.get("share_capital")):raise ValueError("ALTERNATIVE_CAPITAL_REQUIRED")
    return {**value,"source_url":url,"source_sha256":sha256(raw).hexdigest(),
            "index_sha256":lead["index_sha256"],"native_source_url":lead["source_url"],
            "status":STATUS,"qualified":False}

def refresh(snapshot,connect,instant,loader=_load):
    from . import analyst_source_discovery
    if not analyst_source_discovery.enabled():return False,False
    leads=_leads(snapshot,connect,instant)
    if not leads:return False,False
    scopes={(i,OBJECTIVE):2 for i in leads}
    approved={}
    for identity,objective,status,urls,stamp,_ in research_documents.search_status(connect,scopes,instant):
        if identity not in leads or objective!=OBJECTIVE or status!="LEADS_FOUND" or not stamp or not 0<=instant.timestamp()-stamp<=86400:continue
        for url in analyst_source_discovery.links(json.loads(urls)):
            if _alternate(url,leads[identity]) and research_documents.targets_for_url(connect,url,instant)==[identity]:
                approved.setdefault(url,set()).add(identity)
    unique={url:next(iter(ids)) for url,ids in approved.items() if len(ids)==1}
    if not unique:return False,False
    work=research_documents.claim(connect,sorted(leads),instant,unique.__contains__)
    if not work:return False,False
    if not _reserve(connect,instant):
        research_documents.defer(connect,work,instant,timedelta(seconds=pledge.INTERVAL))
        return False,False
    url=work[0];isin=unique[url]
    try:
        raw=loader(url)
        value=extract(raw,isin,leads[isin],url,instant.astimezone(pledge.IST).date())
    except (ValueError,TypeError,KeyError,ArithmeticError,OSError,httpx.HTTPError) as error:
        _,_,blocked=research_documents.retry(error,instant,work[3])
        if blocked:
            with closing(connect()) as db,db:
                db.execute("UPDATE nse_pledge_filing_cooldown SET blocked_until=max(blocked_until,?) WHERE singleton=1",(blocked.isoformat(),))
        research_documents.finish(connect,work,instant,None,error)
        return True,False
    receipt={"url":url,"sha256":value["source_sha256"],"bytes":len(raw),"content_type":"text/html",
             "retrieved_at":instant.isoformat(),"status":STATUS,"financial_facts_verified":False,
             "valuation_grade":False,"normalized_shareholding":value}
    return True,research_documents.finish(connect,work,instant,receipt)

def current(snapshot,connect,instant):
    from . import analyst_source_discovery
    if not analyst_source_discovery.enabled():return {}
    leads=_leads(snapshot,connect,instant)
    if not leads:return {}
    accepted={};conflicts=set()
    from .integrated_valuation import capital_counts
    for url,_,status,_,_,raw,*_ in research_documents.current(connect,sorted(leads),instant,limit=None):
        if status!="RETRIEVED" or not raw:continue
        try:
            receipt=json.loads(raw);value=receipt["normalized_shareholding"];identity=value["isin"];lead=leads[identity]
            stamp=datetime.fromisoformat(receipt["retrieved_at"])
            if (receipt["status"]!=STATUS or receipt["valuation_grade"] is not False or receipt["financial_facts_verified"] is not False
                or value["status"]!=STATUS or value["qualified"] is not False or stamp.tzinfo is None
                or not instant-timedelta(hours=24)<=stamp<=instant or receipt["url"]!=url or value["source_url"]!=url
                or value["source_sha256"]!=receipt["sha256"] or not re.fullmatch(r"[a-f0-9]{64}",receipt["sha256"])
                or value["period"]!=lead["period"] or value["index_sha256"]!=lead["index_sha256"]
                or value["native_source_url"]!=lead["source_url"] or not _alternate(url,lead)
                or not capital_counts(value.get("share_capital")) or research_documents.targets_for_url(connect,url,instant)!=[identity]):continue
            if identity in accepted and accepted[identity]["source_sha256"]!=value["source_sha256"]:conflicts.add(identity)
            accepted[identity]={**value,"retrieved_at":stamp.isoformat()}
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return {k:v for k,v in accepted.items() if k not in conflicts}
