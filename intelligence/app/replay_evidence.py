"""Fingerprint the shared recent daily evidence, not an assertion of point-in-time history."""
import hashlib
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

VERSION = "REPLAY-EVIDENCE-2"
WINDOW = 250

def exact_isin(value):
    return isinstance(value,str) and re.fullmatch(r"INE[A-Z0-9]{9}",value) is not None

def _canonical(rows,today,window=None):
    try:
        recent=[r for r in rows if date.fromisoformat(r["trade_date"])<today]
        if window is not None:
            recent=recent[-window:]
        if not recent:
            return None
        canonical=[]
        previous=None
        sources=set()
        for row in recent:
            day=date.fromisoformat(row["trade_date"])
            if previous is not None and (day<=previous or (day-previous).days>7):
                return None
            previous=day
            if row["adjustment_status"]!="ADJUSTED" or row["quality_status"]!="PROVIDER_VALIDATED":
                return None
            source=row["source_code"]
            revision=row["revision"]
            if not isinstance(source,str) or not source.strip() or type(revision) is not int or revision<1:
                return None
            sources.add(source)
            values=[Decimal(str(row[k])) for k in ("open","high","low","close","volume")]
            if not all(v.is_finite() for v in values):
                return None
            o,h,l,c,v=values
            if min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,c) or v<0 or v!=v.to_integral_value():
                return None
            canonical.append([day.isoformat(),*[format(x.normalize(),"f") for x in values],source,revision])
        if len(sources)!=1:
            return None
        return canonical
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError):
        return None

def _digest(value):
    return hashlib.sha256(json.dumps(value,separators=(",",":")).encode()).hexdigest()

def fingerprint(rows,today):
    canonical=_canonical(rows,today,WINDOW)
    return _digest([VERSION,canonical]) if canonical is not None else None

def full_manifest(rows,today):
    """Audit the actual bounded replay input, including older observations."""
    if not isinstance(rows,list) or len(rows)>500:
        return None
    canonical=_canonical(rows,today)
    if canonical is None:
        return None
    return {"version":"FULL-REPLAY-1","first_date":canonical[0][0],"last_date":canonical[-1][0],
            "digest":_digest(["FULL-REPLAY-1",canonical]),
            "observations":{row[0]:_digest(row) for row in canonical}}

def corporate_action_status(instrument,manifest,*,require_scope=False,today=None):
    """Do not certify adjustments from an empty or incomplete recorded action ledger."""
    try:
        raw=instrument.get("corporate_action_context")
        if not isinstance(raw,str) or len(raw)>40000:
            return "ACTION_CONTEXT_UNAVAILABLE"
        rows=json.loads(raw)
        if not isinstance(rows,list) or len(rows)>32 or "latest_action_date" not in instrument:
            return "ACTION_CONTEXT_UNAVAILABLE"
        first=date.fromisoformat(manifest["first_date"])
        last=date.fromisoformat(manifest["last_date"])
        scope=instrument.get("action_context_through")
        if require_scope or scope is not None:
            if today is None or date.fromisoformat(scope)!=today-timedelta(days=1) or last>date.fromisoformat(scope):
                return "ACTION_CONTEXT_UNAVAILABLE"
            through=date.fromisoformat(scope)
        else:
            through=last
        dates=[]
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get("action_type"),str) or not row["action_type"].strip():
                return "ACTION_CONTEXT_UNAVAILABLE"
            day=date.fromisoformat(row["ex_date"])
            if day>through:
                return "ACTION_CONTEXT_UNAVAILABLE"
            dates.append(day)
        latest=instrument["latest_action_date"]
        if latest!=(max(dates).isoformat() if dates else None):
            return "ACTION_CONTEXT_UNAVAILABLE"
        if any(first<d<=last for d in dates):
            return "RECORDED_ACTION_RECONCILIATION_REQUIRED"
        return "NO_RECORDED_CROSSING_ACTION"
    except (ValueError,TypeError,KeyError,AttributeError):
        return "ACTION_CONTEXT_UNAVAILABLE"

def revision_audit(manifest,previous):
    current=manifest["observations"]
    prior=previous.get("observations",{}) if isinstance(previous,dict) and previous.get("version")==manifest["version"] else {}
    if not isinstance(prior,dict) or len(prior)>500:
        prior={}
    overlap=current.keys()&prior.keys()
    changed=sorted(d for d in overlap if current[d]!=prior[d])
    # Compare overlapping dates only; a moving bounded history is not evidence
    # of deletion or newly listed securities.
    return {"status":"REVISIONS_DETECTED" if changed else "OVERLAP_UNCHANGED" if overlap else "NO_COMPARABLE_PRIOR_CAPTURE",
            "history_observations":len(current),"first_date":manifest["first_date"],"last_date":manifest["last_date"],
            "overlap_observations":len(overlap),"changed_observations":len(changed),
            "changed_dates":changed[:10],"history_fingerprint":manifest["digest"]}

# Dated, reviewed public capital-market circular facts, not inferred from
# provider candles. Historical-only exceptions; never drive live market hours.
NSE_LIVE_SPECIAL_DATES={
    "2024-01-20":"https://nsearchives.nseindia.com/content/circulars/MSD60340.pdf",
    "2024-03-02":"https://nsearchives.nseindia.com/content/circulars/MSD60677.pdf?f=08J3",
    "2024-05-18":"https://nsearchives.nseindia.com/content/circulars/MSD61893.pdf",
    "2024-11-01":"https://nsearchives.nseindia.com/content/circulars/CMTR64628.pdf",
    "2025-02-01":"https://nsearchives.nseindia.com/content/circulars/CMTR65729.pdf",
    "2025-10-21":"https://nsearchives.nseindia.com/content/circulars/CMTR70319.pdf",
    "2026-02-01":"https://nsearchives.nseindia.com/content/circulars/CMTR72349.pdf",
    "2026-11-08":"https://archives.nseindia.com/content/circulars/CMPT77037.pdf",
}
# Separate BSE documentary evidence; never infer BSE from NSE's dates.
# The NSDL circular explicitly covers both venues; the second is a copy of
# BSE equity notice 20260116-33, inspected on 10 Dec 2026.
BSE_LIVE_SPECIAL_DATES={
    "2025-02-01":"https://nsdl.co.in/downloadables/pdf/2025-0012-Policy-Change_in_Pay-in__Pay-out_time_for_NSE_and_BSE_settlements_.pdf",
    "2026-02-01":"https://bigul.co/pdf/BSE%20-%20Equity.pdf",
}
NSE_MOCK_REVIEW_DATES={
    "2025-04-26":"https://nsearchives.nseindia.com/content/circulars/CMTR67685.pdf",
}
DAILY_SPECIAL_MATCH="STORED_SESSIONS_MATCHED_WITH_OFFICIAL_SPECIAL"


def session_audit(manifest,calendar,exchange,today,*,official_special=False):
    """Strict regular-session audit by default; reviewed historical exceptions
    are opt-in solely for descriptive daily replay, not benchmark or ranking gates.
    """
    result={"status":"HISTORICAL_CALENDAR_UNAVAILABLE","calendar_days":0,"regular_sessions":0,
            "missing_sessions":0,"unexpected_observations":0,"unknown_days":0,"special_days":0,
            "missing_dates":[],"unexpected_dates":[],"unknown_dates":[],"special_dates":[],
            "notice":"Comparison against locally stored regular sessions and closure policy only; not independent official calendar or point-in-time certification."}
    try:
        first=date.fromisoformat(manifest["first_date"])
        through=today-timedelta(days=1)
        span=(through-first).days+1
        if not 1<=span<=1100 or not isinstance(calendar,dict) or calendar.get("exchange")!=exchange or calendar.get("through")!=through.isoformat():
            return result
        rows=calendar["days"]
        if not isinstance(rows,list) or len(rows)>1100:
            return result
        states={}
        for row in rows:
            day=date.fromisoformat(row["trade_date"])
            state=row["state"]
            if day in states or day>through or day<today-timedelta(days=1100) or state not in ("REGULAR","CLOSED","UNKNOWN","SPECIAL_SESSION_UNSUPPORTED"):
                return result
            states[day]=state
        reviewed_live={"NSE":NSE_LIVE_SPECIAL_DATES,"BSE":BSE_LIVE_SPECIAL_DATES}.get(exchange,{})
        regular=set()
        unknown=[]
        special=[]
        closed=set()
        live_special={}
        mock_review={}
        for i in range(span):
            day=first+timedelta(days=i)
            key=day.isoformat()
            state=states.get(day,"UNKNOWN")
            if official_special and key in reviewed_live:
                # The exact dated exchange circular establishes a live day,
                # even when the local weekend/holiday policy misclassifies it.
                # It never establishes a normal-duration or executable session.
                live_special[key]=reviewed_live[key]
                continue
            if official_special and exchange=="NSE" and key in NSE_MOCK_REVIEW_DATES:
                mock_review[key]=NSE_MOCK_REVIEW_DATES[key]
                # Preserve a contradiction rather than silently discard candles
                # or declare a recorded trading session closed.
                if state=="CLOSED":closed.add(key)
                elif state=="REGULAR":special.append(key)
                elif state=="SPECIAL_SESSION_UNSUPPORTED":special.append(key)
                else:unknown.append(key)
                continue
            if state=="REGULAR":
                regular.add(key)
            elif state=="CLOSED":
                closed.add(key)
            elif state=="SPECIAL_SESSION_UNSUPPORTED":
                special.append(key)
            else:
                unknown.append(key)
        observed=set(manifest["observations"])
        missing=sorted((regular|set(live_special))-observed)
        unexpected=sorted(observed&closed)
        mock_observed=sorted(observed&set(mock_review))
        # A mock circular does not prove the origin of a provider candle.
        # Any observed mock-review date must be resolved at the source.
        result.update(calendar_days=span,regular_sessions=len(regular),missing_sessions=len(missing),
                      unexpected_observations=len(unexpected),unknown_days=len(unknown),special_days=len(special),
                      missing_dates=missing[:10],unexpected_dates=unexpected[:10],unknown_dates=unknown[:10],special_dates=special[:10])
        result.update(official_live_special_count=len(live_special),official_live_special_dates=sorted(live_special),
            official_session_sources=[{"date":d,"source_url":u,"kind":"LIVE_SPECIAL"} for d,u in sorted(live_special.items())]+
                [{"date":d,"source_url":u,"kind":"MOCK_REVIEW"} for d,u in sorted(mock_review.items())],
            mock_observation_dates=mock_observed,regular_session_qualification_eligible=not bool(live_special or unknown or special or missing or unexpected or mock_observed))
        result["status"]=("HISTORICAL_SESSION_MISMATCH" if missing or unexpected or mock_observed else
                          "HISTORICAL_CALENDAR_INCOMPLETE" if unknown or special else
                          DAILY_SPECIAL_MATCH if live_special else "STORED_SESSIONS_MATCHED")
        return result
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return result

def listing_audit(selected,identity,manifest,today):
    """Current registry consistency only; never infer historic universe membership."""
    result={"status":"LISTING_EVIDENCE_UNAVAILABLE","listed_on":None,"delisted_on":None,
            "registry_source":None,"registry_revision":None,"universe_basis":"CURRENT_ACTIVE_REGISTRY_SAMPLE",
            "historical_universe_verified":False,
            "notice":"Current registry dates and identity only. Historical membership, suspended/delisted securities and publication-time records are not verified. Survivorship and selection bias remain."}
    try:
        fields=("id","exchange","symbol","isin","series","instrument_type","active","listing_status",
                "listed_on","delisted_on","registry_source","registry_revision")
        if any(k not in selected or k not in identity for k in fields):
            return result
        if any(selected[k]!=identity[k] for k in fields):
            result["status"]="LISTING_CONTEXT_CHANGED"
            return result
        if (identity["active"] is not True or identity["listing_status"]!="ACTIVE" or
                identity["series"]!="EQ" or identity["instrument_type"] not in ("EQ","EQUITY","STOCK") or
                not exact_isin(identity["isin"])):
            result["status"]="LISTING_CONTEXT_CONTRADICTION"
            return result
        listed=identity["listed_on"]
        delisted=identity["delisted_on"]
        start=date.fromisoformat(listed) if listed is not None else None
        end=date.fromisoformat(delisted) if delisted is not None else None
        first=date.fromisoformat(manifest["first_date"])
        last=date.fromisoformat(manifest["last_date"])
        result.update(listed_on=start.isoformat() if start else None,delisted_on=end.isoformat() if end else None)
        if (start is not None and (start>first or start>today)) or (end is not None and
                (end<=today or end<=last or (start is not None and end<start))):
            result["status"]="LISTING_CONTEXT_CONTRADICTION"
            return result
        source=identity["registry_source"]
        revision=identity["registry_revision"]
        if not isinstance(source,str) or not source.strip() or not isinstance(revision,str) or not revision.strip():
            return result
        result.update(registry_source=source[:120],registry_revision=revision[:120])
        if start is not None:
            result["status"]="RECORDED_LISTING_DATES_CONSISTENT"
        return result
    except (ValueError,TypeError,KeyError,AttributeError):
        return result
