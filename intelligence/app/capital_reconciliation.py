"""Dated reported capital and known-action reconciliation; not an attestation."""
from datetime import date,datetime,timedelta
from fractions import Fraction
from hashlib import sha256
import json,re
from .replay_evidence import exact_isin

VERSION="DATED-CAPITAL-RECONCILIATION-1"
NOTICE=("Dated issuer capital and known action ratios only. Unexplained movements, financing effects "
        "and the price-date tail need independent review. No completeness or current share attestation.")
KINDS=("SPLIT","BONUS","RIGHTS","OTHER","DIVIDEND")

def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None

def multiplier(value):
    try:
        raw=str(value)
        if isinstance(value,bool) or len(raw)>80 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+|/[0-9]+)?",raw):return None
        r=Fraction(raw)
        return r if Fraction(1,1000)<=r<=1000 and r!=1 else None
    except (ValueError,TypeError,ZeroDivisionError,OverflowError):return None

def observation(receipt,instant):
    from . import nse_pledge_filings as p,integrated_valuation as v
    try:
        if instant.tzinfo is None or not exact_isin(receipt["isin"]) or not digest(receipt["source_sha256"]) or not p.archive_url(receipt["source_url"]) or receipt["source_url"].endswith(".xml"):return None
        period=date.fromisoformat(receipt["period"]);today=instant.astimezone(p.IST).date()
        if p.quarter(period.strftime("%d-%b-%Y"),today)!=period:return None
        cap=receipt["share_capital"]
        if cap["status"]!="REPORTED_FULL_CONVERSION_CAPITAL":return None
        counts=v.capital_counts(cap)
        if counts is None:return None
        return {"isin":receipt["isin"],"period":period.isoformat(),"source_sha256":receipt["source_sha256"],
                "source_url":receipt["source_url"],"observed_at":instant.isoformat(),"counts":counts,"qualified":False}
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError):return None

def retain(db,receipt,instant):
    item=observation(receipt,instant)
    if item is None:return False
    db.execute("""CREATE TABLE IF NOT EXISTS issuer_capital_observations(
        isin TEXT NOT NULL,period TEXT NOT NULL,source_sha256 TEXT NOT NULL,
        observed_at TEXT NOT NULL,payload TEXT NOT NULL,
        PRIMARY KEY(isin,period,source_sha256))""")
    cur=db.execute("INSERT OR IGNORE INTO issuer_capital_observations VALUES(?,?,?,?,?)",
        (item["isin"],item["period"],item["source_sha256"],item["observed_at"],json.dumps(item,sort_keys=True,allow_nan=False)))
    db.execute("DELETE FROM issuer_capital_observations WHERE period<?",((instant.date()-timedelta(days=550)).isoformat(),))
    return cur.rowcount==1

def history(db,receipt,instant):
    """Only expose retained checkpoints linked to the currently accepted receipt."""
    from . import integrated_valuation as v,nse_pledge_filings as p
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issuer_capital_observations'").fetchone():return []
        rows=db.execute("""SELECT payload,period,source_sha256,observed_at FROM issuer_capital_observations
            WHERE isin=? AND period<=? AND observed_at<=? ORDER BY period DESC,observed_at DESC LIMIT 33""",
            (receipt["isin"],receipt["period"],instant.isoformat())).fetchall()
        if len(rows)>32:return []
        out=[]
        for raw,period,h,observed in rows:
            value=json.loads(raw);stamp=datetime.fromisoformat(observed)
            if (value["isin"]!=receipt["isin"] or value["period"]!=period or value["source_sha256"]!=h
                or value["observed_at"]!=observed or value["qualified"] is not False or not digest(h)
                or not p.archive_url(value["source_url"]) or stamp.tzinfo is None or stamp>instant
                or date.fromisoformat(period)>stamp.astimezone(p.IST).date() or v.capital_counts(value["counts"])!=value["counts"]):return []
            out.append(value)
        if not any(x["period"]==receipt["period"] and x["source_sha256"]==receipt["source_sha256"]
                   and x["counts"]==v.capital_counts(receipt["share_capital"]) and x["source_url"]==receipt["source_url"] for x in out):return []
        return out
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return []

def local_events(instrument):
    """Positive venue-bound actions; only explicit exact issuer ratios count."""
    try:
        raw=instrument.get("corporate_action_context")
        if not isinstance(raw,str) or len(raw)>40000 or not exact_isin(instrument.get("isin")):return []
        through=date.fromisoformat(instrument["action_context_through"])
        items=json.loads(raw)
        if not isinstance(items,list) or len(items)>33:return []
        out=[]
        for x in items:
            d=date.fromisoformat(x["ex_date"]);kind=x["action_type"]
            if d>through or kind not in KINDS or x.get("isin") not in (None,instrument["isin"]):continue
            row={"date":d.isoformat(),"action_type":kind}
            r=multiplier(x.get("ratio"));rev=x.get("source_revision")
            cash=x.get("cash_amount")
            if (kind in ("SPLIT","BONUS") and x.get("isin")==instrument["isin"]
                and x.get("ratio_basis")=="POST_SHARES_PER_PRE_SHARE" and r is not None
                and (kind!="BONUS" or r>1) and isinstance(rev,str) and 0<len(rev)<=120
                and (cash is None or re.fullmatch(r"0(?:\.0+)?",str(cash)))):
                row["multiplier_exact"]=str(r)
            out.append(row)
        return out
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return []

def merge_events(archived,venues,through):
    found={}
    for event in [*archived,*(e for venue in venues for e in venue.get("recorded_capital_actions",[]))]:
        try:
            day=date.fromisoformat(event["date"]);kind=event["action_type"]
            if day>through or kind not in KINDS:continue
            ratios=found.setdefault((day.isoformat(),kind),set())
            if event.get("multiplier_conflict") is True:ratios.add("CONFLICT")
            if event.get("multiplier_exact") is not None:
                ratio=multiplier(event["multiplier_exact"])
                if ratio is not None and kind in ("SPLIT","BONUS") and (kind!="BONUS" or ratio>1):
                    ratios.add(str(ratio))
                else:
                    ratios.add("CONFLICT")
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return [{"date":d,"action_type":k,**({"multiplier_conflict":True} if len(rs)>1 or "CONFLICT" in rs else
             {"multiplier_exact":next(iter(rs))} if rs else {})} for (d,k),rs in sorted(found.items())]

def matches_ratio(event,ratio):
    if event.get("multiplier_conflict") is True:return False
    raw=event.get("multiplier_exact")
    return raw is None or (multiplier(raw) is not None and multiplier(raw)==ratio)

def worksheet(share,events,price):
    from . import integrated_valuation as v
    try:
        rows=share.get("capital_observations",[])
        if not isinstance(rows,list) or not 1<=len(rows)<=32 or not price or share["isin"]!=price["isin"]:return None
        ref=date.fromisoformat(price["price_date"]);groups={}
        for row in rows:
            if (row["isin"]!=share["isin"] or row["qualified"] is not False or not digest(row["source_sha256"])
                or v.capital_counts(row["counts"])!=row["counts"] or not date.fromisoformat(row["period"])<=ref):return None
            groups.setdefault(row["period"],[]).append(row)
        if not any(r["period"]==share["period"] and r["source_sha256"]==share["source_sha256"] and
                   r["counts"]==v.capital_counts(share["share_capital"]) for r in rows):return None
        periods=sorted(groups);conflicts=[];bridges=[]
        for day,observations in groups.items():
            if any(x["counts"]!=observations[0]["counts"] for x in observations):conflicts.append(day)
        for start,end in zip(periods,periods[1:]):
            if start in conflicts or end in conflicts:continue
            a,b=groups[start][0]["counts"],groups[end][0]["counts"]
            crossing=[e for e in events if start<e["date"]<=end and e["action_type"]!="DIVIDEND"]
            factor=Fraction(1)
            usable=(len({e["date"] for e in crossing})==len(crossing)
                and all(e["action_type"] in ("SPLIT","BONUS") and not e.get("multiplier_conflict")
                    and multiplier(e.get("multiplier_exact")) is not None for e in crossing))
            if usable:
                for e in crossing:factor*=multiplier(e["multiplier_exact"])
            residual={k:str(Fraction(b[k])-Fraction(a[k])*factor) for k in a} if usable else None
            bridges.append({"from_period":start,"to_period":end,"reported_component_changes":{k:b[k]-a[k] for k in a},
                "observed_actions":crossing,"known_action_multiplier":str(factor) if usable and crossing else None,
                "unexplained_component_changes":residual,
                "status":"ACTION_REVIEW_REQUIRED" if not usable or any(x!="0" for x in residual.values())
                    else "REPORTED_COUNTS_MATCH_KNOWN_ACTIONS" if crossing else "UNCHANGED_REPORTED_COUNTS"})
        result={"methodology":VERSION,"qualified":False,"periods":periods,"same_period_conflicts":sorted(conflicts),
                "bridges":bridges,"price_date":ref.isoformat(),"latest_reported_period":share["period"],
                "unreviewed_tail_days":(ref-date.fromisoformat(share["period"])).days,
                "tail_actions":[e for e in events if share["period"]<e["date"]<=ref.isoformat() and e["action_type"]!="DIVIDEND"],
                "source_hashes":sorted({r["source_sha256"] for r in rows}),"notice":NOTICE}
        result["status"]="REVIEW_REQUIRED" if conflicts or any(b["status"]=="ACTION_REVIEW_REQUIRED" for b in bridges) else "DATED_CHECKPOINTS_AVAILABLE"
        result["worksheet_sha256"]=sha256(json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return result
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,ArithmeticError):return None


def fiscal_bridge(capital,events):
    """Reconcile only fiscal-close outstanding shares and disclosed options.

    Weighted-average EPS shares never substitute for fiscal-close capital.
    Even a zero residual does not establish completeness or a price-date basis.
    """
    try:
        if (capital.get("status")!="DATED_REPORTED_CAPITAL_CHECKPOINTS"
                or capital.get("qualified") is not False or not exact_isin(capital["isin"])
                or len(capital["source_hashes"])!=2 or len(set(capital["source_hashes"]))!=2
                or not all(digest(h) for h in capital["source_hashes"])):return None
        start=date.fromisoformat(capital["audited_period"]);end=date.fromisoformat(capital["quarterly_period"])
        if end<start:return None
        before=capital["audited_fiscal_close_shares"];after=capital["quarterly_outstanding_shares"]
        if any(type(n) is not int or not 0<n<=10**15 for n in (before,after)):return None
        crossing=[e for e in events if start<date.fromisoformat(e["date"])<=end and e["action_type"]!="DIVIDEND"]
        usable=(len({e["date"] for e in crossing})==len(crossing)
                and all(e["action_type"] in ("SPLIT","BONUS") and not e.get("multiplier_conflict")
                    and multiplier(e.get("multiplier_exact")) is not None for e in crossing))
        factor=Fraction(1)
        if usable:
            for e in crossing:factor*=multiplier(e["multiplier_exact"])
        residual=Fraction(after)-before*factor if usable else None
        result={"methodology":"AUDITED-FISCAL-CAPITAL-BRIDGE-1","isin":capital["isin"],
                "from_period":start.isoformat(),"to_period":end.isoformat(),
                "source_hashes":capital["source_hashes"],"reported_fiscal_outstanding":before,
                "reported_quarterly_outstanding":after,"observed_actions":crossing,
                "known_action_multiplier":str(factor) if usable else None,
                "unexplained_outstanding_change":str(residual) if residual is not None else None,
                "status":"REPORTED_OUTSTANDING_MATCHED" if residual==0 else "CAPITAL_MOVEMENT_REVIEW_REQUIRED",
                "qualified":False,"notice":NOTICE}
        result["worksheet_sha256"]=sha256(json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return result
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,ArithmeticError):return None
