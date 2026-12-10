"""Retained issuer filing changes. No source fetch or release-time inference.

Only successful native consolidated receipts enter this ledger. Its latest
observation is never a substitute for the currently authorized filing cache.
A changed document is a review event, not automatically a restatement.
"""
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from math import isfinite
import json,re
from .replay_evidence import exact_isin

VERSION="ISSUER-FILING-LIFECYCLE-1"
NOTICE=("Observed official filing versions, not confirmed announcement times or predictions. "
        "A changed document requires review; parser differences and unreported facts are not assumed to be restatements.")
LANES=("ANNUAL","QUARTER")
METRICS=("revenue","total_income","profit_before_tax","total_tax","net_profit","owners_profit")
# Five-quarter seasonal anchors and prospective maturity require two years.
RETENTION_DAYS=800

def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS issuer_filing_versions(
        isin TEXT NOT NULL,lane TEXT NOT NULL,period TEXT NOT NULL,observed_at TEXT NOT NULL,
        source_sha256 TEXT NOT NULL,payload TEXT NOT NULL,
        PRIMARY KEY(isin,lane,period,observed_at))""")
    db.execute("""CREATE INDEX IF NOT EXISTS issuer_filing_versions_latest
        ON issuer_filing_versions(isin,lane,period DESC,observed_at DESC)""")

def _stamp(v):
    t=datetime.fromisoformat(v)
    if t.tzinfo is None:raise ValueError("TIMESTAMP")
    return t

def _number(v):
    return v if type(v) in (int,float) and isfinite(v) and abs(v)<=1e12 else None

def observation(receipt,lane,instant,*,historical=False):
    from . import nse_financial_filings as f
    try:
        if (lane not in LANES or not exact_isin(receipt["isin"]) or receipt["scope"]!="CONSOLIDATED"
            or receipt["units"]!="INR_CRORE" or not f.valid_url(receipt["source_url"])
            or not re.fullmatch(r"[a-f0-9]{64}",receipt["source_sha256"])):return None
        period=date.fromisoformat(receipt["period"]);approved=date.fromisoformat(receipt["board_approval_date"])
        today=instant.astimezone(f.IST).date()
        if not period<=approved<=today:return None
        if historical and lane!="QUARTER":return None
        if not (f.annual_period(period,today) if lane=="ANNUAL" else f.historical_period(period,today) if historical else f.fresh_period(period,today)):return None
        basis=receipt["year_to_date"] if lane=="ANNUAL" else receipt["quarter"]
        facts={k:_number(basis.get(k)) for k in METRICS}
        if facts["revenue"] is None or facts["net_profit"] is None:return None
        eps=receipt.get("reported_share_inputs",{}).get("diluted_eps_continuing_inr",{})
        facts["diluted_eps_inr"]=_number(eps.get("year_to_date" if lane=="ANNUAL" else "quarter"))
        return {"methodology":VERSION,"isin":receipt["isin"],"lane":lane,"period":period.isoformat(),
                "board_approval_date":approved.isoformat(),"source_url":receipt["source_url"],
                "source_sha256":receipt["source_sha256"],"observed_at":instant.isoformat(),
                "parser_revision":receipt.get("parser_revision"),"facts":facts,
                "audit_opinion":receipt.get("audit_opinion"),"qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None

def retain(db,receipt,lane,instant):
    """Record changed native content once; repeat fetches do not create events."""
    item=observation(receipt,lane,instant)
    if item is None:return False
    table(db)
    previous=db.execute("""SELECT payload FROM issuer_filing_versions
        WHERE isin=? AND lane=? ORDER BY period DESC,observed_at DESC LIMIT 1""",(item["isin"],lane)).fetchone()
    old=json.loads(previous[0]) if previous else None
    if old:
        if item["period"]<old["period"] or _stamp(old["observed_at"])>=instant:return False
        if (old["period"]==item["period"] and old["source_sha256"]==item["source_sha256"]
                and old.get("parser_revision")==item["parser_revision"]):return False
    item["status"]=("FIRST_OBSERVED_FILING" if old is None else "NEW_REPORTED_PERIOD" if item["period"]>old["period"]
        else "REPARSED_FILING_OBSERVATION" if old["source_sha256"]==item["source_sha256"] else "CHANGED_FILING_DOCUMENT")
    item["previous_source_sha256"]=old["source_sha256"] if old else None
    item["previous_period"]=old["period"] if old else None
    item["changes"]=[]
    if item["status"]=="CHANGED_FILING_DOCUMENT" and item["parser_revision"] is not None and item["parser_revision"]==old.get("parser_revision"):
        for key,value in item["facts"].items():
            prior=old["facts"].get(key)
            if prior is not None and value is not None and prior!=value:
                item["changes"].append({"metric":key,"previous":prior,"current":value})
        if old.get("audit_opinion")!=item.get("audit_opinion"):
            item["audit_opinion_changed"]=True
    item["event_id"]="filing-"+sha256(json.dumps([item["isin"],lane,item["period"],item["source_sha256"],item["previous_source_sha256"],item["observed_at"]],separators=(",",":")).encode()).hexdigest()[:40]
    db.execute("INSERT INTO issuer_filing_versions VALUES(?,?,?,?,?,?)",
        (item["isin"],lane,item["period"],item["observed_at"],item["source_sha256"],json.dumps(item,allow_nan=False,sort_keys=True)))
    # Preserve latest per issuer/lane even when a filing has aged out; it is
    # used only for comparing subsequent versions, never as a current fact.
    db.execute("""DELETE FROM issuer_filing_versions AS old WHERE observed_at<?
        AND EXISTS(SELECT 1 FROM issuer_filing_versions AS newer
        WHERE newer.isin=old.isin AND newer.lane=old.lane AND
        (newer.period>old.period OR (newer.period=old.period AND newer.observed_at>old.observed_at)))""",
        ((instant-timedelta(days=RETENTION_DAYS)).isoformat(),))
    return True

def retain_historical(db,receipt,instant,index_hash):
    """Record a newly acquired old anchor at its actual observation time.

    The historical lane does not alter the native current filing cache, create
    announcement alerts, or backdate evidence to the original reporting day.
    """
    from . import nse_financial_filings as f
    if not f.index_permitted() or not isinstance(index_hash,str) or not re.fullmatch(r"[a-f0-9]{64}",index_hash):return False
    item=observation(receipt,"QUARTER",instant,historical=True)
    if item is None:return False
    table(db)
    prior=db.execute("""SELECT payload FROM issuer_filing_versions WHERE isin=? AND lane='QUARTER'
        AND period=? ORDER BY observed_at DESC LIMIT 1""",(item["isin"],item["period"])).fetchone()
    old=json.loads(prior[0]) if prior else None
    if old:
        if _stamp(old["observed_at"])>=instant:return False
        if old["source_sha256"]==item["source_sha256"] and old.get("parser_revision")==item["parser_revision"]:
            return old.get("facts")==item["facts"] and old.get("source_url")==item["source_url"]
    item.update(status="HISTORICAL_ANCHOR_OBSERVED",historical_index_sha256=index_hash,changes=[],
                previous_source_sha256=old["source_sha256"] if old else None,
                previous_period=item["period"] if old else None)
    item["event_id"]="filing-"+sha256(json.dumps([item["isin"],item["period"],item["source_sha256"],
        item["observed_at"],index_hash],separators=(",",":")).encode()).hexdigest()[:40]
    db.execute("INSERT INTO issuer_filing_versions VALUES(?,?,?,?,?,?)",
        (item["isin"],"QUARTER",item["period"],item["observed_at"],item["source_sha256"],json.dumps(item,allow_nan=False,sort_keys=True)))
    return True


def current(db,receipt,lane,instant):
    """Project only a retained event matching the currently accepted receipt."""
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issuer_filing_versions'").fetchone():return None
        row=db.execute("""SELECT payload FROM issuer_filing_versions WHERE isin=? AND lane=?
            ORDER BY period DESC,observed_at DESC LIMIT 1""",(receipt["isin"],lane)).fetchone()
        if not row:return None
        item=json.loads(row[0])
        if (item["methodology"]!=VERSION or item["qualified"] is not False or item.get("status")=="HISTORICAL_ANCHOR_OBSERVED" or item["period"]!=receipt["period"]
            or item["source_sha256"]!=receipt["source_sha256"] or item["source_url"]!=receipt["source_url"]
            or item.get("parser_revision")!=receipt.get("parser_revision")
            or item["isin"]!=receipt["isin"] or item["lane"]!=lane
            or not timedelta(0)<=instant-_stamp(item["observed_at"])<=timedelta(days=30)):return None
        return {**item,"notice":NOTICE}
    except (ValueError,TypeError,KeyError,AttributeError):return None

def attach(snapshot,connect,instant,items):
    from . import nse_financial_filings as f
    if snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or not f.permitted():return
    with closing(connect()) as db:
        for row,_ in items:
            row.pop("issuer_filing_events",None)
            events=[]
            for lane,key in (("ANNUAL","independent_annual_financial_evidence"),("QUARTER","independent_financial_evidence")):
                receipt=row.get(key)
                if receipt and (event:=current(db,receipt,lane,instant)):events.append(event)
            if events:row["issuer_filing_events"]=events

def alerts(snapshot,connect,instant):
    from . import nse_financial_filings as f
    from .automatic_company_evidence import identify_priority
    if not snapshot.get("enabled") or not f.permitted():return []
    f.attach(snapshot,connect,instant)
    found={}
    for row,_ in identify_priority(snapshot):
        for e in row.get("issuer_filing_events",[]):
            if not timedelta(0)<=instant-_stamp(e["observed_at"])<=timedelta(days=7):continue
            revised=e["status"]=="CHANGED_FILING_DOCUMENT"
            description=(("Changed official filing document; compare prior version before relying on a valuation. "
                          if revised else "Official filing observed in the local cache. ")
                         +f"{e['lane'].title()} period {e['period']}; board approval {e['board_approval_date']}. "
                         +"Observation time is not the announcement time. Market impact unverified.")
            found[e["event_id"]]={"id":e["event_id"],"category":"RISK_WARNING" if revised else "RESEARCH_UPDATE",
                "title":(row["symbol"]+" · "+("filing revision review" if revised else "filing available"))[:160],
                "description":description,"event_date":e["period"],"published_at":e["observed_at"],
                "source_name":"ATLAS · NSE official filing observation","source_url":e["source_url"]}
    return sorted(found.values(),key=lambda e:(e["published_at"],e["id"]),reverse=True)[:30]
