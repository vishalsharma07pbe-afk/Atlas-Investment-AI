"""Dated fund benchmark mandates in the authorized local scheme evidence export.

Each interval owns returns after its starting close through its ending close.
A change requires the old and new index marks at the same transition close.
The issuer's announcement must have been published by the starting close.
"""
import hashlib
import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

BASIS = "MATCHED_MANDATE_TRI"
SCOPE = "MANDATE_EFFECTIVE_HISTORY"
CONTEXT_FIELDS = ("mandate_isin", "mandate_scheme_code", "mandate_series_id", "mandate_segments")
NOTICE = "Exact NAV dates and gross TRI returns under the dated scheme mandate. Source mappings use operator-attested publisher documents."
MAX_INTERVALS = 32
TRANSPORTS = {"LOCAL_EXPORT", "DIRECT_CSV", "WEBSITE_JSON", "TRUSTED_PUBLISHER_CSV"}
PUBLISHER_SCHEMES = {
    "dspim.com": "DSP",
    "amc.ppfas.com": "Parag Parikh",
    "itiamc.com": "ITI",
}


def _publisher(url):
    try:
        source=urlsplit(url)
        valid=(source.scheme=="https" and source.hostname and not source.username
               and not source.password and source.port in (443,None) and not source.query
               and not source.fragment and source.path.lower().endswith(".pdf")
               and "%" not in source.path and ".." not in source.path.split("/"))
    except (TypeError,ValueError,AttributeError):return None
    if not valid:
        return None
    host=source.hostname.removeprefix("www.")
    if host=="dspim.com" and not re.fullmatch(r"/media/pages/downloads/[a-f0-9]{10}-[0-9]{10}/[a-z0-9.-]{1,180}\.pdf",source.path):
        return None
    return PUBLISHER_SCHEMES.get(host)


def _index_pattern():
    from .fund_local_evidence import INDEXES
    # Longest first prevents NIFTY 50 from consuming NIFTY 500.
    names=sorted((re.escape(v.removesuffix(" TRI")) for v in INDEXES),key=len,reverse=True)
    return r"(?:"+"|".join(names)+r")(?: Index)? TRI"


def _index(value):
    from .fund_local_evidence import INDEXES
    name=re.sub(r"\s+Index TRI$"," TRI",value.upper(),flags=re.I).upper()
    return name if name in INDEXES else None


def reported_change(text, url, digest):
    """Extract the dated publisher change as an unlinked research observation."""
    publisher=_publisher(url)
    if (not isinstance(text, str) or len(text) > 50000 or not publisher
            or not re.fullmatch(r"[a-f0-9]{64}", digest)):
        return None
    normalized = " ".join(text.split())
    calendar = r"([A-Z][a-z]+ [1-9][0-9]?, 20[0-9]{2})"
    name=re.escape(publisher)+r" [A-Za-z0-9 &-]{3,80} Fund"
    index=_index_pattern()
    match = re.search(r"Change in Benchmark:.*?with effect from "+calendar+r":.*?"
                      r"("+name+r")\s*(?:\(Ex\. [A-Za-z0-9 ]+ Fund\))?\s*"
                      r"("+index+r")\s+("+index+r")", normalized, re.I)
    signed = re.search(r"Date\s*:\s*"+calendar+r"\s+Authorised Signatory", normalized, re.I)
    if not match or not signed or len(re.findall(r"Change in Benchmark:",normalized,re.I)) != 1:
        return None
    try:
        effective=datetime.strptime(match[1],"%B %d, %Y").date()
        published=datetime.strptime(signed[1],"%B %d, %Y").date()
    except ValueError:return None
    if not published<=effective or (effective-published).days>90:return None
    old=_index(match[3]);new=_index(match[4])
    if not old or not new or old==new:return None
    return {"scheme_name":match[2],"published_on":published.isoformat(),
            "effective_on":effective.isoformat(),"old_benchmark":old,
            "new_benchmark":new,"source_url":url,"source_sha256":digest,
            "status":"PUBLISHER_REPORTED_CHANGE_UNLINKED","qualified":False}


def _document_source(url):
    try:
        source=urlsplit(url)
        valid=(source.scheme=="https" and source.hostname and not source.username
               and not source.password and source.port in (443,None) and not source.query
               and not source.fragment and source.path not in ("", "/"))
    except (TypeError,ValueError,AttributeError):return False
    if not valid:
        return False
    if _publisher(url):return True
    return any(source.hostname==host or source.hostname.endswith("."+host) for host in ("amfiindia.com","ppfas.com"))


def _observation_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fund_mandate_change_observations(
        scheme_code TEXT NOT NULL,isin_growth TEXT NOT NULL,effective_on TEXT NOT NULL,
        source_sha256 TEXT NOT NULL,source_url TEXT NOT NULL,payload TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        PRIMARY KEY(scheme_code,isin_growth,effective_on,source_sha256))""")


def _valid_observation(value, today):
    from .fund_local_evidence import INDEXES
    try:
        return (isinstance(value,dict) and value.get("qualified") is False
            and value.get("status")=="PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY"
            and re.fullmatch(r"[1-9][0-9]{5,8}",value["scheme_code"])
            and re.fullmatch(r"INF[A-Z0-9]{9}",value["isin_growth"])
            and _publisher(value["source_url"]) is not None
            and re.fullmatch(r"[a-f0-9]{64}",value["source_sha256"])
            and value["scheme_name"].startswith(_publisher(value["source_url"])+" ")
            and value["old_benchmark"] in INDEXES and value["new_benchmark"] in INDEXES
            and value["old_benchmark"]!=value["new_benchmark"]
            and date.fromisoformat(value["published_on"])<=today
            and date.fromisoformat(value["published_on"])<=date.fromisoformat(value["effective_on"])<=today+timedelta(days=90))
    except (KeyError,TypeError,ValueError,AttributeError):return False


def record_observation(connect, value, instant):
    """Retain exact linked public notices beyond the short document-work queue."""
    if instant.tzinfo is None or not _valid_observation(value,instant.astimezone(IST).date()):return False
    fields=("scheme_code","isin_growth","scheme_name","published_on","effective_on",
            "old_benchmark","new_benchmark","source_url","source_sha256","status","qualified")
    payload={key:value[key] for key in fields}
    try:
        with closing(connect()) as db,db:
            _observation_table(db)
            encoded=json.dumps(payload,sort_keys=True,allow_nan=False)
            identity=(payload["scheme_code"],payload["isin_growth"],payload["effective_on"],payload["source_sha256"])
            db.execute("""INSERT OR IGNORE INTO fund_mandate_change_observations
                VALUES(?,?,?,?,?,?,?)""",(*identity,payload["source_url"],encoded,instant.isoformat()))
            existing=db.execute("""SELECT source_url,payload FROM fund_mandate_change_observations
                WHERE scheme_code=? AND isin_growth=? AND effective_on=? AND source_sha256=?""",identity).fetchone()
            # A duplicate key with contradictory contents is not a successful
            # immutable receipt, even when INSERT OR IGNORE did not throw.
            return existing is not None and tuple(existing)==(payload["source_url"],encoded)
    except (sqlite3.Error,OSError,ValueError,TypeError):return False


def retained_observations(connect, codes, instant, *, strict=False):
    """Return exact observations; strict callers distinguish unavailable evidence."""
    unavailable=None if strict else []
    if instant.tzinfo is None:return unavailable
    selected=sorted(code for code in codes if isinstance(code,str) and re.fullmatch(r"[1-9][0-9]{5,8}",code))
    if len(selected)>1000:return unavailable
    if not selected:return []
    try:
        with closing(connect()) as db:
            _observation_table(db)
            rows=[]
            for start in range(0,len(selected),400):
                chunk=selected[start:start+400]
                marks=",".join("?" for _ in chunk)
                batch=db.execute(f"""SELECT payload,observed_at,scheme_code,isin_growth,effective_on,source_sha256,source_url FROM fund_mandate_change_observations
                    WHERE scheme_code IN ({marks})
                    ORDER BY effective_on DESC,scheme_code,source_sha256 LIMIT 1001""",chunk).fetchall()
                # Never silently truncate a notice history.
                if len(batch)>1000 or len(rows)+len(batch)>2000:return unavailable
                rows.extend(batch)
        found=[];by_event={}
        for raw,observed_at,code,isin,effective,source_hash,source_url in rows:
            value=json.loads(raw)
            observed=datetime.fromisoformat(observed_at)
            if observed.tzinfo is None:return unavailable
            if observed>instant:continue
            if not isinstance(value,dict) or value.get("scheme_code") not in codes or not _valid_observation(value,instant.astimezone(IST).date()):
                return unavailable
            if (value["scheme_code"],value["isin_growth"],value["effective_on"],value["source_sha256"],value["source_url"])!=(code,isin,effective,source_hash,source_url):
                return unavailable
            key=(value["scheme_code"],value["isin_growth"],value["effective_on"])
            by_event.setdefault(key,set()).add((value["old_benchmark"],value["new_benchmark"]))
            found.append(value)
        return [{**value,"status":"MANDATE_CHANGE_CONFLICT_REVIEW"} if len(by_event[
            (value["scheme_code"],value["isin_growth"],value["effective_on"])])>1 else value
            for value in found]
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,AttributeError):return unavailable


def reported_timeline(observations, today):
    """Diagnose consistency of known notice transitions, not mandate coverage.

    A sequence of notices cannot establish the original mandate, the exact
    trading-session close, or that every intervening change is represented.
    """
    if not observations:return None
    identities={(row["scheme_code"],row["isin_growth"]) for row in observations}
    by_date={}
    for row in observations:
        by_date.setdefault(row["effective_on"],[]).append(row)
    conflicts=[];gaps=[];transitions=[];upcoming=[]
    previous=None
    for effective, group in sorted(by_date.items()):
        pairs={(row["old_benchmark"],row["new_benchmark"]) for row in group}
        if len(pairs)!=1 or any(row["status"]=="MANDATE_CHANGE_CONFLICT_REVIEW" for row in group):
            conflicts.append(effective);previous=None
            continue
        old,new=next(iter(pairs))
        item={"effective_on":effective,"old_benchmark":old,"new_benchmark":new,
              "source_hashes":sorted({row["source_sha256"] for row in group})}
        if date.fromisoformat(effective)>today:
            upcoming.append(item);continue
        if previous and previous["new_benchmark"]!=old:
            gaps.append({"after":previous["effective_on"],"before":effective})
        transitions.append(item);previous=item
    status=("CONFLICT_REVIEW_REQUIRED" if conflicts or len(identities)!=1 else
            "INTERVENING_NOTICE_OR_REVIEW_REQUIRED" if gaps else
            "REPORTED_TRANSITIONS_ONLY" if transitions else "UPCOMING_NOTICE_ONLY")
    return {"status":status,"qualified":False,"transitions":transitions,"upcoming":upcoming,
            "conflicting_dates":conflicts,"continuity_gaps":gaps,
            "missing_evidence":["ORIGINAL_MANDATE_AND_COMPLETE_NOTICE_HISTORY_REQUIRED",
                                "EXACT_TRANSITION_CLOSE_AND_GROSS_TRI_REQUIRED"],
            "notice":"Observed notices only. Never a complete mandate history or benchmark qualification."}


def mark_unavailable(report, identities=None):
    """Withhold a positive TRI path when linked notice ingestion is incomplete."""
    for group in report.get("funds",[]):
        for row in group.get("items",[]):
            if identities is not None and (row.get("identifier"),row.get("isin_growth")) not in identities:continue
            context=row.get("fund_evidence")
            if not isinstance(context,dict):
                context={};row["fund_evidence"]=context
            context["mandate_notice_read_status"]="UNAVAILABLE"


def attach_reported_changes(report,connect,instant):
    """Carry dated public notice observations into exact fund detail, unqualified."""
    from .investment_analyst import rows
    funds=[row for group in rows(report.get("funds")) for row in rows(group.get("items"))]
    retained=retained_observations(connect,{r.get("identifier") for r in funds},instant,strict=True)
    linked=[]
    for row in funds:
        context=row.get("fund_evidence")
        if not isinstance(context,dict):
            context={};row["fund_evidence"]=context
        context.pop("reported_mandate_changes",None)
        context.pop("reported_mandate_timeline",None)
        # This lane is assembled from current scope-checked alternate receipts
        # in publisher_integration, not from a stored positive projection.
        # Retain it when reattaching the independent native notice ledger.
        alternate=context.get("alternate_reported_mandate_changes")
        if isinstance(alternate,list):
            context["reported_mandate_changes"]=[v for v in alternate if _valid_observation(v,instant.astimezone(IST).date())
                and v["scheme_code"]==row.get("identifier") and v["isin_growth"]==row.get("isin_growth")
                and row.get("qualified") is False and isinstance(row.get("name"),str)
                and re.fullmatch(re.escape(v["scheme_name"])+r"\s*[-–:]\s*Direct(?: Plan)?\s*[-–:]\s*Growth(?: Option)?",row["name"],re.I)]
        context["mandate_notice_read_status"]="UNAVAILABLE" if retained is None else "AVAILABLE"
    for value in retained or []:
        matches=[r for r in funds if r.get("identifier")==value["scheme_code"]
                 and r.get("isin_growth")==value["isin_growth"] and r.get("qualified") is False
                 and isinstance(r.get("name"),str) and re.fullmatch(
                     re.escape(value["scheme_name"])+r"\s*[-–:]\s*Direct(?: Plan)?\s*[-–:]\s*Growth(?: Option)?",
                     r["name"],re.I)]
        if len(matches)!=1:continue
        row=matches[0]
        context=row.get("fund_evidence")
        if not isinstance(context,dict):context={};row["fund_evidence"]=context
        combined=context.setdefault("reported_mandate_changes",[])
        # Identical bytes count once, but retain contradictory distinct
        # observations so the final decision policy can veto the comparison.
        if value not in combined:combined.append(value)
        linked.append(value)
    for row in funds:
        context=row.get("fund_evidence")
        if isinstance(context,dict) and context.get("reported_mandate_changes"):
            context["reported_mandate_timeline"]=reported_timeline(
                context["reported_mandate_changes"],instant.astimezone(IST).date())
    return linked[:6]


def intervals(rows, supported, today, *, include_url=True):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_INTERVALS:
        raise ValueError("MANDATE_HISTORY")
    result = []
    previous_end = None
    for row in rows:
        start = date.fromisoformat(row["from_close"])
        end = date.fromisoformat(row["through_close"])
        published = date.fromisoformat(row["published_on"])
        if include_url:
            if not _document_source(row["source_url"]):
                raise ValueError("MANDATE_DOCUMENT_SOURCE")
        if (start >= end or published > start or published > today
                or previous_end is not None and start < previous_end
                or row["benchmark"] not in supported
                or not re.fullmatch(r"[a-f0-9]{64}", row["source_sha256"])):
            raise ValueError("MANDATE_INTERVAL")
        fields = ("benchmark", "from_close", "through_close", "published_on", "source_sha256")
        if include_url:
            fields += ("source_url",)
        result.append({key: row[key] for key in fields})
        previous_end = end
    return result


def verify_document(directory, digest):
    """Read a local immutable original stored by SHA-256; never fetch supplied URLs."""
    if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):return False
    try:
        fd = os.open(Path(directory) / (digest + ".pdf"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 8_000_000:
                return False
            raw = source.read(info.st_size + 1)
        return raw.startswith(b"%PDF-") and len(raw) == info.st_size and hashlib.sha256(raw).hexdigest() == digest
    except OSError:
        return False


def series_id(segments):
    # Comparable histories share the same index schedule regardless of issuer document.
    schedule = [(s["from_close"], s["through_close"], s["benchmark"]) for s in segments]
    return hashlib.sha256(json.dumps(schedule, separators=(",", ":")).encode()).hexdigest()


def comparison(row, scheme, loaded, verified, compare):
    try:
        dates = [date.fromisoformat(point["date"]) for point in row["weekly_anchor_series"]]
        if len(dates) != 157:
            return None
        first, last = dates[0], dates[-1]
        linked = {first: 100.0}
        cursor, level = first, 100.0
        segments = []
        for interval in scheme["mandate_history"]:
            start = max(first, date.fromisoformat(interval["from_close"]))
            end = min(last, date.fromisoformat(interval["through_close"]))
            if end <= start:
                continue
            if start != cursor or interval["source_sha256"] not in verified:
                return None
            name = interval["benchmark"]
            series = loaded["indices"][name]
            base = series[start]
            for point in dates:
                if start < point <= end:
                    linked[point] = level * series[point] / base
            level *= series[end] / base
            cursor = end
            origin = loaded.get("downloaded_tri_provenance", {}).get(name)
            transport = "LOCAL_EXPORT"
            if origin:
                transport = "TRUSTED_PUBLISHER_CSV" if origin.get("status") == "AUTHORIZED_TRUSTED_PUBLISHER_CSV" else "WEBSITE_JSON" if origin.get("status") == "AUTHORIZED_WEBSITE_JSON" else "DIRECT_CSV"
            segments.append({"benchmark": name, "from_close": start.isoformat(), "through_close": end.isoformat(),
                             "transport": transport, "published_on": interval["published_on"], "source_sha256": interval["source_sha256"]})
        if cursor != last or not segments or segments[-1]["benchmark"] != scheme["benchmark"]:
            return None
        report = compare(row, linked)
        if report:
            from .fund_live_evidence import marks_digest
            fingerprint=marks_digest(segments,loaded)
            if not fingerprint:return None
            report.update(status=BASIS, benchmark_scope=SCOPE, benchmark=segments[-1]["benchmark"],
                          mandate_marks_sha256=fingerprint,
                          mandate_isin=scheme["isin_growth"], mandate_scheme_code=str(scheme["scheme_code"]),
                          mandate_series_id=series_id(segments), mandate_segments=segments)
        return report
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError):
        return None


def notice_conflicts(context, observations, identifier, isin, nav_date):
    """Veto contradictory positive notices; never establish a mandate from them.

    A notice's calendar effective date need not be a trading close. A nearby
    matching transition is only compatible, not proof of the correct close.
    Independently reviewed interval documents remain mandatory.
    """
    from .fund_local_evidence import day
    try:
        if not observations or not valid_context(context,identifier,nav_date,isin):return []
        segments=context["mandate_segments"]
        first=day(segments[0]["from_close"]);last=day(nav_date)
        conflicts=set()
        for notice in observations:
            if not isinstance(notice,dict) or notice.get("scheme_code")!=identifier or notice.get("isin_growth")!=isin:
                continue
            if notice.get("qualified") is not False or notice.get("status") not in (
                    "PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","MANDATE_CHANGE_CONFLICT_REVIEW"):
                continue
            # Revalidate a conflict marker using the underlying observation schema.
            if not _valid_observation({**notice,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY"},last):
                continue
            effective=day(notice["effective_on"])
            if not first<effective<=last:continue
            if notice["status"]=="MANDATE_CHANGE_CONFLICT_REVIEW":
                conflicts.add(effective.isoformat());continue
            matches=[a for a,b in zip(segments,segments[1:])
                     if a["benchmark"]==notice["old_benchmark"] and b["benchmark"]==notice["new_benchmark"]
                     and 0<=(effective-day(a["through_close"])).days<=7]
            if len(matches)!=1:conflicts.add(effective.isoformat())
        return sorted(conflicts)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        # No new qualification can be inferred from an invalid notice.
        return []


def valid_context(context, identifier, nav_date, isin=None):
    """Recheck the persisted scope, identity, interval chain and index transport."""
    from .fund_local_evidence import INDEXES, day
    if (context.get("benchmark_scope") != SCOPE or context.get("mandate_scheme_code") != identifier
            or not isinstance(identifier, str) or not re.fullmatch(r"[1-9][0-9]{5,8}", identifier)
            or not re.fullmatch(r"INF[A-Z0-9]{9}", str(context.get("mandate_isin", "")))
            or isin is not None and context.get("mandate_isin") != isin):
        return False
    try:
        rows = context["mandate_segments"]
        segments = intervals(rows, INDEXES, day(nav_date), include_url=False)
        return (rows[-1]["through_close"] == nav_date and rows[-1]["benchmark"] == context["benchmark"]
                and 156 * 4 <= (day(nav_date) - day(rows[0]["from_close"])).days <= 156 * 10
                and all(a["through_close"] == b["from_close"] for a, b in zip(segments, segments[1:]))
                and all(row["transport"] in TRANSPORTS for row in rows)
                and series_id(segments) == context["mandate_series_id"])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False
