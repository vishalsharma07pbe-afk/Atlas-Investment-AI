"""Prospective native issuer filing forecast experiment.

Separate from the provider-based experiment; compare identical reported
consolidated revenue and total net profit definitions. Never infer EPS,
publication timestamps or analyst consensus. No provider calls or promotion.
"""
from contextlib import closing
from collections import defaultdict
from datetime import date,datetime,timedelta
from math import isfinite
from statistics import mean
import json,re,sqlite3
from . import forward_earnings as f,issuer_filing_lifecycle as life
from .replay_evidence import exact_isin
from .company_venues import collect

VERSION="OFFICIAL-QUARTER-PERSISTENCE-1"
NOTICE=("Prospective fixed amount scenarios from previously observed native consolidated quarterly filings. "
        "Revenue and total net profit, not EPS or consensus. Exact frozen source versions; amendments are withheld. "
        "Missing outcomes count against coverage. Descriptive errors only; no valuation or investment qualification.")
BAD_OPINIONS={"QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"}

def permitted():
    from . import nse_financial_filings as filings
    return filings.permitted()

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_earnings_experiment(
      isin TEXT NOT NULL,target_quarter TEXT NOT NULL,published_at TEXT NOT NULL,
      evidence TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'PENDING',outcome TEXT,
      PRIMARY KEY(isin,target_quarter))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS official_earnings_experiment_immutable BEFORE UPDATE ON official_earnings_experiment
      WHEN OLD.status<>'PENDING' OR NEW.isin<>OLD.isin OR NEW.target_quarter<>OLD.target_quarter
        OR NEW.published_at<>OLD.published_at OR NEW.evidence<>OLD.evidence
      BEGIN SELECT RAISE(ABORT,'immutable official earnings scenario'); END""")

def _exists(db,name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())

def _stamp(v):
    t=datetime.fromisoformat(v)
    if t.tzinfo is None:raise ValueError("TIMESTAMP")
    return t

def _digest(v):
    return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None

def _facts(row):
    raw=row.get("facts")
    if not isinstance(raw,dict):return None
    result={k:raw.get(k) for k in f.METRICS}
    return result if all(type(v) in (int,float) and isfinite(v) and abs(v)<=1e12 for v in result.values()) else None

def series(db,receipt,instant):
    """Use exact latest retained version per period; no stale fallback.

    A current receipt must be obtained through cached_current_quarters.
    Earlier versions are local observations, not new source attestations.
    """
    from . import nse_financial_filings as filings
    try:
        if not receipt or not _exists(db,"issuer_filing_versions"):return None
        isin=receipt["isin"];latest=date.fromisoformat(receipt["period"])
        stamp=_stamp(receipt["retrieved_at"])
        revision=receipt["parser_revision"]
        if (not exact_isin(isin) or not _digest(receipt["source_sha256"])
            or not (type(revision) is int and 1<=revision<=filings.PARSER_REVISION
                    or isinstance(revision,str) and bool(revision))
            or receipt["scope"]!="CONSOLIDATED" or receipt["units"]!="INR_CRORE"
            or not filings.valid_url(receipt["source_url"])
            or not timedelta(0)<=instant-stamp<=timedelta(days=7)
            or receipt.get("audit_opinion") in BAD_OPINIONS):return None
        rows=db.execute("""SELECT period,observed_at,source_sha256,payload FROM issuer_filing_versions
          WHERE isin=? AND lane='QUARTER' AND period BETWEEN ? AND ?
          ORDER BY period DESC,observed_at DESC LIMIT 129""",
          (isin,(latest-timedelta(days=650)).isoformat(),latest.isoformat())).fetchall()
        if len(rows)>128:return None
        selected={}
        for period,observed,h,payload in rows:
            observed_at=_stamp(observed)
            if observed_at>instant:continue
            d=date.fromisoformat(period)
            if d in selected:continue
            raw=json.loads(payload)
            # Keep the latest version even if incomparable: never pick an
            # earlier version to fill missing facts or avoid a qualification.
            selected[d]=None
            if (raw.get("methodology")!=life.VERSION or raw.get("qualified") is not False
                or raw.get("isin")!=isin or raw.get("lane")!="QUARTER" or raw.get("period")!=period
                or raw.get("observed_at")!=observed or raw.get("source_sha256")!=h or not _digest(h)
                or raw.get("parser_revision")!=revision or raw.get("audit_opinion") in BAD_OPINIONS
                or not filings.valid_url(raw.get("source_url"))
                or not d<=date.fromisoformat(raw["board_approval_date"])<=observed_at.astimezone(f.IST).date()):continue
            if raw.get("status")=="HISTORICAL_ANCHOR_OBSERVED":
                leads=receipt.get("historical_document_leads") or {}
                if (not filings.index_permitted() or not _digest(raw.get("historical_index_sha256"))
                        or not isinstance(leads,dict)
                        or period in leads and leads[period]!=raw["source_url"]):continue
            facts=_facts(raw)
            if facts is not None:selected[d]={"facts":facts,"sha256":h,"observed_at":observed}
        current=selected.get(latest)
        if (current is None or current["sha256"]!=receipt["source_sha256"]
            or any(current["facts"][k]!=receipt["quarter"].get(k) for k in f.METRICS)
            or _stamp(current["observed_at"])>stamp):return None
        values={k:{d:r["facts"][k] for d,r in selected.items() if r} for k in f.METRICS}
        hashes={d.isoformat():r["sha256"] for d,r in selected.items() if r}
        return stamp,latest,values,hashes,revision
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error):return None

def freeze(db,receipt,instant):
    data=series(db,receipt,instant)
    if data is None:return None
    stamp,latest,values,hashes,revision=data
    result=f.baseline_from_series(receipt["isin"],stamp,latest,values,instant)
    if not result:return None
    # Bind the original observations needed by every published model, not
    # unrelated periods that can legitimately fall outside later windows.
    target=f.q.shift(latest,3)
    anchors={latest,f.q.shift(latest,-12),f.q.shift(target,-12)}
    if any("DAMPED_ACCELERATION" in m for m in result["challengers"].values()):
        anchors.update((f.q.shift(latest,-3),f.q.shift(latest,-15)))
    result["official_basis"]=VERSION
    result["parser_revision"]=revision
    result["anchor_hashes"]={d.isoformat():hashes[d.isoformat()] for d in sorted(anchors)}
    return result

def quarter_comparisons(connect,receipt,instant):
    """Project accepted native same-quarter comparisons for descriptive review."""
    try:
        with closing(connect()) as db:
            observed=series(db,receipt,instant)
        if not observed:return None
        _,latest,values,hashes,_=observed
        prior=f.q.shift(latest,-12)
        if prior.isoformat() not in hashes:return None
        preceding=f.q.shift(latest,-3)
        preceding_year=f.q.shift(latest,-15)
        used={latest,prior}
        if all(d.isoformat() in hashes for d in (preceding,preceding_year)):
            used.update((preceding,preceding_year))
        rows=[]
        for metric in ("revenue","net_profit"):
            points=values[metric]
            current,prior_value=points[latest],points[prior]
            previous=points.get(preceding)
            previous_year=points.get(preceding_year)
            rows.append({"metric":metric,"latest_value":current,"previous_year_value":prior_value,
                "year_over_year_growth_percent":f.q.growth(current,prior_value),
                "prior_year_over_year_growth_percent":f.q.growth(previous,previous_year)})
        return {"basis":"NATIVE_MATCHED_CONSOLIDATED_INR_CRORE","latest_period":latest.isoformat(),
                "prior_period":prior.isoformat(),"source_hashes":{d.isoformat():hashes[d.isoformat()] for d in sorted(used)},"items":rows}
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError):
        return None

def current_baselines(snapshot,connect,instant):
    """Project only currently authorized, exact-version native observations."""
    from . import nse_financial_filings as filings
    if not permitted():return {}
    ids=f.current_identities(snapshot,instant)
    if not ids:return {}
    receipts=filings.cached_current_quarters(connect,instant,set(ids))
    result={}
    with closing(connect()) as db:
        for isin in ids:
            receipt=receipts.get(isin)
            if receipt and receipt.get("isin")==isin:
                value=freeze(db,receipt,instant)
                if value:result[isin]=value
    return result


def evaluate(db,row,receipt,instant):
    data=series(db,receipt,instant)
    if data is None:return None
    stamp,latest,values,hashes,revision=data
    try:
        evidence=json.loads(row["evidence"])
        target=date.fromisoformat(row["target_quarter"])
        published=_stamp(row["published_at"])
        if (evidence["official_basis"]!=VERSION or evidence["isin"]!=row["isin"]
            or receipt["isin"]!=row["isin"] or latest!=target or published>=stamp
            or evidence["parser_revision"]!=revision):return None
        anchors=evidence["anchor_hashes"]
        if not isinstance(anchors,dict) or not 3<=len(anchors)<=5 or not all(_digest(v) for v in anchors.values()):return None
        if any(d not in hashes for d in anchors):return None
        if any(hashes[d]!=h for d,h in anchors.items()):return {"status":"REVISED_BASE_EVIDENCE"}
        result=f.evaluate_series(row,stamp,latest,values,instant)
        if result and result["status"]=="OBSERVED_PROVIDER_QUARTER":
            return {**result,"status":"OBSERVED_OFFICIAL_QUARTER","source_sha256":receipt["source_sha256"],
                    "qualified":False}
        return result
    except (ValueError,TypeError,KeyError,AttributeError):return None

def due_identities(connect,instant):
    if not permitted():return []
    today=instant.astimezone(f.IST).date()
    try:
        with closing(connect()) as db:
            if not _exists(db,"official_earnings_experiment"):return []
            rows=db.execute("""SELECT isin FROM official_earnings_experiment WHERE status='PENDING'
                AND target_quarter>=? AND target_quarter<? ORDER BY target_quarter,isin LIMIT 100""",
                ((today-timedelta(days=150)).isoformat(),today.isoformat())).fetchall()
            return list(dict.fromkeys(r[0] for r in rows if exact_isin(r[0])))
    except (ValueError,TypeError,sqlite3.Error,OSError):return []

def refresh(snapshot,connect,instant):
    from . import nse_financial_filings as filings,automatic_company_evidence as company
    today=instant.astimezone(f.IST).date()
    if (snapshot.get("enabled") is not True or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY"
        or snapshot.get("research_date")!=today.isoformat() or not permitted()):return 0
    ids=f.current_identities(snapshot,instant)
    with closing(connect()) as db,db:
        _table(db)
        db.execute("UPDATE official_earnings_experiment SET status='EVIDENCE_GAP' WHERE status='PENDING' AND target_quarter<?",
                   ((today-timedelta(days=150)).isoformat(),))
        due=[dict(r) for r in db.execute("""SELECT * FROM official_earnings_experiment WHERE status='PENDING' AND target_quarter<?
          ORDER BY target_quarter,isin LIMIT 100""",(today.isoformat(),))]
    receipts=filings.cached_current_quarters(connect,instant,set(ids)|{r["isin"] for r in due})
    written=0
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        for isin in ids:
            receipt=receipts.get(isin)
            if receipt and receipt.get("isin")==isin and (e:=freeze(db,receipt,instant)):
                written+=db.execute("INSERT OR IGNORE INTO official_earnings_experiment(isin,target_quarter,published_at,evidence) VALUES(?,?,?,?)",
                    (isin,e["target_quarter"],instant.isoformat(),json.dumps(e,allow_nan=False))).rowcount
        for row in due:
            result=evaluate(db,row,receipts.get(row["isin"]),instant)
            if result and result["status"] in ("OBSERVED_OFFICIAL_QUARTER","REVISED_BASE_EVIDENCE"):
                db.execute("UPDATE official_earnings_experiment SET status=?,outcome=? WHERE isin=? AND target_quarter=? AND status='PENDING'",
                    ("OBSERVED" if result["status"]=="OBSERVED_OFFICIAL_QUARTER" else "REVISED_BASE_EVIDENCE",
                     json.dumps(result,allow_nan=False),row["isin"],row["target_quarter"]))
    return written

def summary(connect,instant):
    out={"methodology":VERSION,"status":"DISABLED_OR_NOT_AUTHORIZED","qualified":False,
         "notice":NOTICE,"quarter_cohorts":[]}
    if not permitted():return out
    today=instant.astimezone(f.IST).date()
    try:
        with closing(connect()) as db:
            rows=db.execute("SELECT * FROM official_earnings_experiment WHERE target_quarter>=? ORDER BY target_quarter,isin LIMIT 5001",
                ((today-timedelta(days=730)).isoformat(),)).fetchall() if _exists(db,"official_earnings_experiment") else []
        out.update(status="PROSPECTIVE_NATIVE_FILING_EXPERIMENT" if rows else "AWAITING_MATCHED_NATIVE_QUARTERS",
                   pending_count=sum(r["status"]=="PENDING" for r in rows),truncated=len(rows)>5000)
        groups=defaultdict(list)
        for r in rows[:5000]:groups[r["target_quarter"]].append(r)
        for quarter,items in sorted(groups.items(),reverse=True):
            if today<=date.fromisoformat(quarter)+timedelta(days=150):continue
            observed=[]
            for row in items:
                if row["status"]!="OBSERVED":continue
                try:
                    e=json.loads(row["outcome"])
                    if e["status"]!="OBSERVED_OFFICIAL_QUARTER" or e["qualified"] is not False or not _digest(e["source_sha256"]):continue
                    if not all(type(e["metrics"][k][m]) in (float,int) and isfinite(e["metrics"][k][m]) and 0<=e["metrics"][k][m]<=1e6
                        for k in f.METRICS for m in ("unchanged_absolute_error_pp","persistence_absolute_error_pp")):continue
                    observed.append(e["metrics"])
                except (ValueError,TypeError,KeyError,AttributeError):continue
            metrics=[{"metric":k,"unchanged_mean_error_pp":round(mean(r[k]["unchanged_absolute_error_pp"] for r in observed),4),
                      "persistence_mean_error_pp":round(mean(r[k]["persistence_absolute_error_pp"] for r in observed),4)}
                     for k in f.METRICS] if observed else []
            out["quarter_cohorts"].append({"target_quarter":quarter,"published_count":len(items),
                "observed_count":len(observed),"revised_count":sum(r["status"]=="REVISED_BASE_EVIDENCE" for r in items),
                "coverage_percent":round(100*len(observed)/len(items),2),"metrics":metrics,
                "matched_four_model_comparison":f.matched_model_comparison(observed,len(items)) if len(rows)<=5000 else {"status":"TRUNCATED","models":[]}})
        return out
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError):return {**out,"status":"UNAVAILABLE"}
