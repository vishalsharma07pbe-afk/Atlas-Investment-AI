"""Frozen public five-session challenger evaluation. No trade or calibration claim.

Scheduled worker samples bounded current public research identities. Freeze
before the outcome, compare the original full training digest on maturity,
and never rewrite observed results. No new external source or private inputs.
"""
from contextlib import closing
from datetime import datetime,date,timedelta
from math import isfinite
from statistics import mean
import json,sqlite3
from hashlib import sha256
from . import finsight_research as model,replay_evidence as evidence
from .publisher_scope import IST
from .market_client import backend_json
from fastapi import HTTPException

VERSION="FINSIGHT-PROSPECTIVE-1"
TRAIN=400
NOTICE="Frozen prospective five-session challenger outcomes on a bounded current research sample. Not independent calibration, investment qualification or a probability forecast. No automatic model promotion."
def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS finsight_prospective(
      version TEXT NOT NULL,isin TEXT NOT NULL,exchange TEXT NOT NULL,instrument_id INTEGER NOT NULL,
      anchor TEXT NOT NULL,issued TEXT NOT NULL,attempted TEXT,status TEXT NOT NULL,
      forecast TEXT NOT NULL,outcome TEXT,PRIMARY KEY(version,isin,exchange,anchor))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS finsight_prospective_frozen BEFORE UPDATE OF version,isin,exchange,instrument_id,anchor,issued,forecast ON finsight_prospective
      BEGIN SELECT RAISE(ABORT,'immutable prediction'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS finsight_prospective_observed BEFORE UPDATE ON finsight_prospective WHEN OLD.status='OBSERVED'
      BEGIN SELECT RAISE(ABORT,'immutable outcome'); END""")

def history_diagnostic(raw,calendar,today,requested,isin,exchange):
    try:
        i=raw["instrument"];rows=raw["candles"]
        if (type(i.get("id")) is not int or i["id"]!=requested or i.get("isin")!=isin or not evidence.exact_isin(isin)
            or i.get("exchange")!=exchange or exchange not in ("NSE","BSE") or i.get("active") is not True
            or i.get("listing_status")!="ACTIVE" or i.get("series")!="EQ" or i.get("instrument_type") not in ("EQ","EQUITY","STOCK")):return "IDENTITY_MISMATCH",None
        if not isinstance(rows,list) or not TRAIN<=len(rows)<=500:return "INSUFFICIENT_HISTORY",None
        manifest=evidence.full_manifest(rows,today)
        if not manifest or len(manifest["observations"])!=len(rows):return "ADJUSTED_SINGLE_SOURCE_HISTORY_REQUIRED",None
        if evidence.session_audit(manifest,calendar,exchange,today)["status"]!="STORED_SESSIONS_MATCHED":return "SESSION_RECONCILIATION_REQUIRED",None
        if evidence.corporate_action_status(i,manifest,require_scope=True,today=today)!="NO_RECORDED_CROSSING_ACTION":return "ACTION_RECONCILIATION_REQUIRED",None
        return "VERIFIED",rows
    except (ValueError,KeyError,TypeError,AttributeError,ArithmeticError):return "INVALID_HISTORY_RESPONSE",None

def verified(raw,calendar,today,requested,isin,exchange):
    return history_diagnostic(raw,calendar,today,requested,isin,exchange)[1]

DIAGNOSTICS=("IDENTITY_MISMATCH","INSUFFICIENT_HISTORY","ADJUSTED_SINGLE_SOURCE_HISTORY_REQUIRED","SESSION_RECONCILIATION_REQUIRED","ACTION_RECONCILIATION_REQUIRED","INVALID_HISTORY_RESPONSE","BACKEND_UNAVAILABLE","CURRENT_ANCHOR_REQUIRED","MODEL_SAMPLE_REQUIRED","VERIFIED")
def record_attempt(db,isin,exchange,instant,reason):
    if reason not in DIAGNOSTICS:return
    db.execute("CREATE TABLE IF NOT EXISTS finsight_sampling_attempts(isin TEXT,exchange TEXT,attempted TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(isin,exchange))")
    db.execute("INSERT INTO finsight_sampling_attempts VALUES(?,?,?,?) ON CONFLICT(isin,exchange) DO UPDATE SET attempted=excluded.attempted,reason=excluded.reason",(isin,exchange,instant.isoformat(),reason))

def freeze(rows,today):
    rows=rows[-TRAIN:]
    if len(rows)!=TRAIN:return None
    manifest=evidence.full_manifest(rows,today)
    if not manifest or len(manifest["observations"])!=TRAIN:return None
    try:
        prices=[float(r["close"]) for r in rows];volumes=[float(r["volume"]) for r in rows]
        if any(not isfinite(v) or not 0<v<=1e12 for v in prices) or any(not isfinite(v) or not 0<=v<=1e18 for v in volumes):return None
        if any(abs(b/a-1)>.8 for a,b in zip(prices,prices[1:])):return None
        t=len(rows)-1
        current=model._features(prices,volumes,t)
        if current is None:return None
        training=[]
        for j in range(60,t-model.HORIZON+1):
            f=model._features(prices,volumes,j)
            if f is not None:training.append((f,model._label(prices[j+model.HORIZON]/prices[j]-1)))
        fitted=model._fit_predict(training,current)
        if not fitted:return None
        p,b,n=fitted
        return {"version":VERSION,"anchor":manifest["last_date"],"history_digest":manifest["digest"],"first_date":manifest["first_date"],
                "regime":model._regime(current),"model_fractions":p,"baseline_fractions":b,"training_count":n}
    except (ValueError,KeyError,TypeError,ArithmeticError):return None

def mature(frozen,rows,today):
    dates=[r["trade_date"] for r in rows]
    if frozen.get("version")!=VERSION:return "INVALID",None
    try:
        start=dates.index(frozen["first_date"]);anchor=dates.index(frozen["anchor"])
    except ValueError:return "PENDING",None
    if anchor-start+1!=TRAIN:return "REVISED_HISTORY",None
    manifest=evidence.full_manifest(rows[start:anchor+1],today)
    if not manifest or manifest["digest"]!=frozen["history_digest"]:return "REVISED_HISTORY",None
    end=anchor+model.HORIZON
    if end>=len(rows):return "PENDING",None
    actual=model._label(float(rows[end]["close"])/float(rows[anchor]["close"])-1)
    return "OBSERVED",{"outcome_date":dates[end],"class":actual,"model_brier":model._brier(frozen["model_fractions"],actual),
        "baseline_brier":model._brier(frozen["baseline_fractions"],actual),"regime":frozen["regime"]}

def refresh(snapshot,connect,instant,loader=backend_json):
    from . import company_reports,company_venues
    if snapshot.get("enabled") is not True or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return
    today=instant.astimezone(IST).date()
    with closing(connect()) as db,db:
        table(db)
        db.execute("DELETE FROM finsight_prospective WHERE anchor<?",((today-timedelta(days=1100)).isoformat(),))
        db.execute("UPDATE finsight_prospective SET status='EXPIRED' WHERE status='PENDING' AND anchor<?",((today-timedelta(days=45)).isoformat(),))
        pending=db.execute("""SELECT isin,exchange,instrument_id,anchor,forecast FROM finsight_prospective WHERE version=? AND status='PENDING' AND anchor<=?
            AND (attempted IS NULL OR attempted<?) ORDER BY coalesce(attempted,issued),anchor LIMIT 2""",
            (VERSION,(today-timedelta(days=5)).isoformat(),(instant-timedelta(hours=6)).isoformat())).fetchall()
        recent=db.execute("""SELECT isin,exchange,anchor,status,outcome FROM finsight_prospective WHERE version=?
            AND anchor>=? ORDER BY anchor DESC""",(VERSION,(today-timedelta(days=45)).isoformat())).fetchall()
    cache={};calendars={};reasons={}
    def load(isin,exchange,n):
        key=(isin,exchange,n)
        if key not in cache:
            try:
                raw=loader(f"/api/v1/market-data/instruments/{n}/candles?limit=500")
                if exchange not in calendars:calendars[exchange]=loader("/api/v1/market-data/strategy-calendar?exchange="+exchange)
                reasons[key],cache[key]=history_diagnostic(raw,calendars[exchange],today,n,isin,exchange)
            except (HTTPException,OSError,ValueError,KeyError,TypeError):cache[key]=None;reasons[key]="BACKEND_UNAVAILABLE"
        return cache[key]
    for isin,exchange,n,anchor,payload in pending:
        rows=load(isin,exchange,n)
        status,outcome=mature(json.loads(payload),rows,today) if rows else ("PENDING",None)
        with closing(connect()) as db,db:
            db.execute("""UPDATE finsight_prospective SET attempted=?,status=?,outcome=?
                WHERE version=? AND isin=? AND exchange=? AND anchor=? AND status='PENDING'""",
                (instant.isoformat(),status,json.dumps(outcome,allow_nan=False) if outcome else None,VERSION,isin,exchange,anchor))
    # One new issuer/venue per pass, prioritizing the least recently sampled.
    latest={}
    for isin,exchange,anchor,status,outcome in recent:
        latest.setdefault((isin,exchange),(anchor,status,outcome))
    candidates={}
    for _,r in company_reports.entries(snapshot):
        key=(r["isin"],r["exchange"])
        if key not in candidates:candidates[key]=r
        elif candidates[key] is None or candidates[key]["id"]!=r["id"]:candidates[key]=None
    # Existing verified registry sample, not only top-ranked watch candidates.
    # Do not infer a price date from an undated listing observation.
    for isin,observations in company_venues.collect(snapshot,instant).items():
        for r in observations:
            key=(isin,r["exchange"])
            if not isinstance(r.get("as_of"),str):continue
            if key not in candidates:candidates[key]=r
            elif candidates[key] is None or candidates[key]["id"]!=r["id"]:candidates[key]=None
    eligible=[]
    for key,r in candidates.items():
        if r is None:continue
        prior=latest.get(key)
        if prior and (prior[1]=="PENDING" or prior[0]>=r["as_of"]):continue
        if prior and prior[1]=="OBSERVED" and json.loads(prior[2])["outcome_date"]>r["as_of"]:continue
        eligible.append((prior[0] if prior else "",key,r))
    # Rotate unresolved identities within the same last-sample bucket; a
    # missing series must not permanently starve every later ticker.
    rotation=instant.astimezone(IST).strftime("%Y-%m-%dT%H")
    for _,(isin,exchange),r in sorted(eligible,key=lambda v:(v[0],sha256((rotation+"|"+v[1][0]+"|"+v[1][1]).encode()).hexdigest()))[:1]:
        rows=load(isin,exchange,r["id"])
        reason=reasons[(isin,exchange,r["id"])]
        if rows and rows[-1]["trade_date"]!=r["as_of"]:reason="CURRENT_ANCHOR_REQUIRED"
        frozen=freeze(rows,today) if reason=="VERIFIED" else None
        if reason=="VERIFIED" and frozen is None:reason="MODEL_SAMPLE_REQUIRED"
        with closing(connect()) as db,db:record_attempt(db,isin,exchange,instant,reason)
        if frozen is None:continue
        with closing(connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            # Another worker cannot publish overlapping pending forecasts.
            prior=db.execute("SELECT anchor,status,outcome FROM finsight_prospective WHERE version=? AND isin=? AND exchange=? ORDER BY anchor DESC LIMIT 1",(VERSION,isin,exchange)).fetchone()
            if prior and (prior[1]=="PENDING" or prior[0]>=frozen["anchor"] or prior[1]=="OBSERVED" and json.loads(prior[2])["outcome_date"]>frozen["anchor"]):continue
            db.execute("""INSERT OR IGNORE INTO finsight_prospective VALUES(?,?,?,?,?,?,NULL,'PENDING',?,NULL)""",
                (VERSION,isin,exchange,r["id"],frozen["anchor"],instant.isoformat(),json.dumps(frozen,allow_nan=False)))

def summary(connect,isin=None,exchange=None):
    base={"status":"AWAITING_PROSPECTIVE_EVIDENCE","methodology":VERSION,"counts":{},"regimes":[],"qualified":False,"notice":NOTICE}
    if isin is not None and (not evidence.exact_isin(isin) or exchange not in ("NSE","BSE")):return base
    try:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='finsight_prospective' AND type='table'").fetchone():return base
            where="version=?"+(" AND isin=? AND exchange=?" if isin is not None else "")
            args=(VERSION,isin,exchange) if isin is not None else (VERSION,)
            base["counts"]={r[0]:r[1] for r in db.execute("SELECT status,count(*) FROM finsight_prospective WHERE "+where+" GROUP BY status",args)}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='finsight_sampling_attempts' AND type='table'").fetchone():
                clause=" WHERE isin=? AND exchange=?" if isin is not None else ""
                base["sampling_diagnostics"]={reason:n for reason,n in db.execute("SELECT reason,count(*) FROM finsight_sampling_attempts"+clause+" GROUP BY reason",(isin,exchange) if isin is not None else ()) if reason in DIAGNOSTICS}
            results=[json.loads(r[0]) for r in db.execute("SELECT outcome FROM finsight_prospective WHERE "+where+" AND status='OBSERVED' ORDER BY anchor DESC LIMIT 2000",args)]
        for regime in ("RISING","FALLING","SIDEWAYS"):
            sample=[r for r in results if r["regime"]==regime]
            if not sample:continue
            classes=[sum(r["class"]==k for r in sample) for k in range(3)]
            b=mean(r["baseline_brier"] for r in sample);m=mean(r["model_brier"] for r in sample)
            base["regimes"].append({"regime":regime,"observations":len(sample),"class_counts":classes,
                "model_brier":round(m,6),"baseline_brier":round(b,6),"status":"REVIEW_CANDIDATE" if len(sample)>=60 and min(classes)>=10 and m<b else "INSUFFICIENT_OR_WEAK_SAMPLE"})
        if results:base["status"]="PROSPECTIVE_OBSERVATIONS"
        return base
    except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):return base
