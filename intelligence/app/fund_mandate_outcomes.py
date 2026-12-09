"""Separate prospective fund mandate comparison, not a category proxy.

The original decision binds a verified historical mandate and its last
document. Later evaluation requires independently supplied, document-bound
continuation through the actual NAV exit date. Late availability of TRI can
complete a descriptive comparison without rewriting the immutable NAV outcome.
No additional network access or qualification.
"""
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json,re,sqlite3
from . import fund_mandates as m,fund_local_evidence as local,fund_live_evidence as live

VERSION="FROZEN-FUND-MANDATE-OUTCOME-1"
NOTICE=("90-day observed NAV versus gross TRI under documented effective mandates. "
        "Original publication is frozen; later authorized evidence may complete this comparison. "
        "No assumed benchmark continuation, extra TER deduction, exit-load, tax or performance promotion.")

def digest(v):
    return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None

def freeze(item):
    """Only an already source-revalidated historical comparison is eligible."""
    try:
        b=item["fund_evidence"]["benchmark_context"]
        if b["basis"]!=m.BASIS or not m.valid_context(b,item["identifier"],item["nav_date"],item["isin_growth"]) or not digest(b["mandate_marks_sha256"]):return None
        tail=b["mandate_segments"][-1]
        return {"methodology":VERSION,"scheme_code":item["identifier"],"isin_growth":item["isin_growth"],
                "observed_date":item["nav_date"],"original_series_id":b["mandate_series_id"],
                "original_marks_sha256":b["mandate_marks_sha256"],
                "anchor":{k:tail[k] for k in ("benchmark","from_close","through_close","published_on","source_sha256")}}
    except (KeyError,ValueError,TypeError,AttributeError,IndexError):return None

def valid_frozen(e,row):
    try:
        a=e["anchor"]
        return (e["methodology"]==VERSION and e["scheme_code"]==row["scheme_code"]
            and e["isin_growth"]==row["isin"] and e["observed_date"]==row["observed_date"]
            and re.fullmatch(r"[1-9][0-9]{5,8}",e["scheme_code"]) is not None
            and re.fullmatch(r"INF[A-Z0-9]{9}",e["isin_growth"]) is not None
            and digest(e["original_series_id"]) and digest(e["original_marks_sha256"])
            and digest(a["source_sha256"]) and a["benchmark"] in local.INDEXES
            and local.day(a["published_on"])<=local.day(a["from_close"])<local.day(a["through_close"])
            and a["through_close"]==row["observed_date"])
    except (KeyError,ValueError,TypeError,AttributeError):return False

def compare(row,outcome,sources,notices):
    """Reconstruct the exact benchmark wealth path on documented change closes."""
    try:
        from .fund_prospective import DAYS,nav
        e=json.loads(row["evidence"])["frozen_mandate"]
        if not valid_frozen(e,row) or notices is None or not local.permitted():return None
        observed=local.day(row["observed_date"]);published=local.day(row["published_date"])
        maturity=local.day(row["maturity_date"]);start=local.day(outcome["start_date"]);end=local.day(outcome["end_date"])
        if (outcome.get("status")!="OBSERVED_AMFI_NAV_CASE" or not 0<=(published-observed).days<=7
            or maturity!=published+timedelta(days=DAYS) or not published<start<=published+timedelta(days=7)
            or not maturity<=end<=maturity+timedelta(days=7) or end>sources.today):return None
        actual=float(100*(nav(outcome["end_nav"])/nav(outcome["start_nav"])-1))
        if not local.num(actual,-100,1e6) or not local.num(outcome.get("nav_change_percent"),-100,1e6) or abs(actual-outcome["nav_change_percent"])>.000001:return None
        # Recheck original identity, document basis and continuity from the
        # frozen anchor, not merely the current benchmark name.
        scheme=sources.scheme(row["scheme_code"],row["isin"])
        if not scheme:return None
        directory=sources.local().get("mandate_directory")
        if not directory:return None
        history=m.intervals(scheme.get("mandate_history"),local.INDEXES,sources.today)
        anchor=e["anchor"];origin=local.day(anchor["from_close"])
        candidates=[r for r in history if local.day(r["from_close"])<=origin and local.day(r["through_close"])>=observed
            and all(r[k]==anchor[k] for k in ("benchmark","published_on","source_sha256"))]
        if len(candidates)!=1:return None
        index=history.index(candidates[0]);cursor=observed;chain=[]
        # The original last interval may finish exactly on the frozen NAV day.
        # Its verified document remains an anchor even for a next-day change.
        for interval in history[index:]:
            a=max(observed,local.day(interval["from_close"]));b=min(end,local.day(interval["through_close"]))
            if b<a:continue
            if a!=cursor:return None
            h=interval["source_sha256"]
            if h not in sources._documents:sources._documents[h]=m.verify_document(directory,h)
            if not sources._documents[h]:return None
            chain.append({**interval,"from_close":a.isoformat(),"through_close":b.isoformat()})
            cursor=b
            if cursor==end:break
        if cursor!=end or not chain:return None
        # A matching notice is a veto check, not proof of mandate completeness.
        # Include the bridge between publication and the first investible NAV.
        for n in notices:
            if n.get("scheme_code")!=row["scheme_code"] or n.get("isin_growth")!=row["isin"]:continue
            d=local.day(n["effective_on"])
            if not observed<d<=end:continue
            if n.get("status")=="MANDATE_CHANGE_CONFLICT_REVIEW":return None
            matches=[a for a,b in zip(chain,chain[1:]) if a["benchmark"]==n["old_benchmark"] and b["benchmark"]==n["new_benchmark"]
                and 0<=(d-local.day(a["through_close"])).days<=7]
            if len(matches)!=1:return None
        loaded=sources.indices();segments=[];factor=Decimal(1);cursor=start
        for r in chain:
            a=max(start,local.day(r["from_close"]));b=min(end,local.day(r["through_close"]))
            if a>=b:continue
            if a!=cursor:return None
            name=r["benchmark"];values=loaded["indices"][name]
            v0,v1=nav(values[a]),nav(values[b])
            factor*=v1/v0
            p=loaded.get("downloaded_tri_provenance",{}).get(name)
            transport=("WEBSITE_JSON" if p.get("status")=="AUTHORIZED_WEBSITE_JSON" else "DIRECT_CSV") if p else "LOCAL_EXPORT"
            segments.append({**{k:r[k] for k in ("benchmark","published_on","source_sha256")},
                "from_close":a.isoformat(),"through_close":b.isoformat(),"transport":transport,
                "start_tri":str(v0),"end_tri":str(v1)})
            cursor=b
        if cursor!=end or not segments:return None
        marks=live.marks_digest(segments,loaded)
        change=float(100*(factor-1))
        if not marks or not local.num(change,-100,1e6):return None
        return {"methodology":VERSION,"qualified":False,"start_date":start.isoformat(),"end_date":end.isoformat(),
                "segments":segments,"marks_sha256":marks,"tri_change_percent":round(change,6),
                "nav_minus_tri_pp":round(actual-change,6)}
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,InvalidOperation,ArithmeticError,OSError,sqlite3.Error):return None

def pending_targets(connect,instant):
    """Prioritize exact originally frozen scheme identities, not category proxies."""
    from . import official_amc_factsheet
    if not local.permitted() or not official_amc_factsheet.permitted():return ()
    try:
        from contextlib import closing
        today=instant.astimezone(m.IST).date()
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mf_prospective_watch'").fetchone():return ()
            rows=db.execute("""SELECT * FROM mf_prospective_watch WHERE published_date>=?
                AND status IN ('PENDING','OBSERVED') ORDER BY published_date DESC,isin LIMIT 501""",
                ((today-timedelta(days=365)).isoformat(),)).fetchall()
        if len(rows)>500:return ()
        out=set()
        from .fund_categories import COMPARABLE
        for row in rows:
            e=json.loads(row["evidence"]).get("frozen_mandate")
            if row["category"] in COMPARABLE and isinstance(e,dict) and valid_frozen(e,row):
                out.add((row["category"],row["scheme_code"],row["isin"]))
        return tuple(sorted(out))
    except (ValueError,KeyError,TypeError,AttributeError,sqlite3.Error,OSError):return ()
